#!/usr/bin/env python3
"""Export observed PCB layout/routing data without modifying design inputs.

Run with KiCad's pcbnew Python after the XML export has finished. The only
file written is the requested JSON output. Part selections come from the
current XML. Annotations from the previous R3 export are retained only for
matching footprint, part value and candidate metadata.
Connectivity is observed in the loaded board; this is not a native DRC,
thermal/current qualification, or fabrication release.
"""
import argparse
from collections import defaultdict
import copy
import hashlib
import json
import re
from pathlib import Path
import xml.etree.ElementTree as ET
import pcbnew

HERE=Path(__file__).resolve().parent
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def mm(n):return round(pcbnew.ToMM(n),6)
def xy(p):return [mm(p.x),mm(p.y)]
def natural(s):return [int(x) if x.isdigit() else x for x in re.split(r'(\d+)',s)]
def ring(chain):return [xy(chain.CPoint(i)) for i in range(chain.PointCount())]
def polygon_outlines(poly):
    return [{'outer_mm':ring(poly.COutline(i)),
             'holes_mm':[ring(poly.CHole(i,j)) for j in range(poly.HoleCount(i))]}
            for i in range(poly.OutlineCount())]

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--board',type=Path,default=HERE/'pickup_power_draft.kicad_pcb')
    ap.add_argument('--xml',type=Path,default=HERE/'pickup_power_draft.xml')
    ap.add_argument('--output',type=Path,default=HERE/'layout_manifest.json')
    ap.add_argument('--preserve-from',type=Path,help='Previous manifest for placement comparison and compatible annotations')
    args=ap.parse_args()
    if args.output.suffix.lower()!='.json':
        raise SystemExit('Output must have a .json extension; design files cannot be overwritten.')
    preserve=args.preserve_from or args.output
    old=json.loads(preserve.read_text()) if preserve.exists() else {}
    old_placed={x['reference']:x for x in old.get('placed',[])}
    wire_ports={'J2','J303','J101','J201'}
    # Guard the PCB, project and XML. No design input is opened for writing.
    inputs=[args.board,args.xml]
    project=args.board.with_suffix('.kicad_pro')
    if project.exists():inputs.append(project)
    if args.output.resolve() in {p.resolve() for p in inputs}:
        raise SystemExit('Output must be a separate JSON file, not a design input.')
    before={p:sha(p) for p in inputs}
    xml=ET.parse(args.xml).getroot()
    comps={c.attrib['ref']:c for c in xml.findall('./components/comp')}
    if len(comps)!=len(xml.findall('./components/comp')):
        raise SystemExit('Duplicate XML references cannot be represented unambiguously.')
    xml_nets=xml.findall('./nets/net')
    b=pcbnew.LoadBoard(str(args.board))
    footprints={f.GetReference():f for f in b.GetFootprints()}
    if len(footprints)!=len(list(b.GetFootprints())):
        raise SystemExit('Duplicate board references cannot be represented unambiguously.')
    changed=[]

    def placement(f,previous=None):
        reference=f.GetReference();previous=previous or {}
        position=xy(f.GetPosition());rotation=round(f.GetOrientationDegrees(),6)
        result={}
        if reference in comps:
            comp=comps[reference]
            fields={p.get('name'):p.text for p in comp.findall('./fields/field')}
            source={'footprint':comp.findtext('footprint'),'basis':'current KiCad XML',
                    'status':fields.get('Selection_Status') or 'ENGINEERING CANDIDATE - NOT RELEASED'}
            if reference in wire_ports or reference.startswith('TP'):
                source['status']='Bare PCB termination; not a purchased part'
            elif fields.get('MPN_Candidate'):
                source['mpn']=fields['MPN_Candidate']
            if fields.get('Datasheet') not in [None,'','~']:
                source['datasheet']=fields['Datasheet']
            if (old.get('board_revision')=='R3' and previous.get('footprint')==f.GetFPIDAsString()
                    and previous.get('value')==f.GetValue() and previous.get('source')==source
                    and 'annotations' in previous):
                result['annotations']=copy.deepcopy(previous['annotations'])
            result['source']=source
        result.update({'reference':reference,'value':f.GetValue(),'footprint':f.GetFPIDAsString(),
                       'uuid':f.m_Uuid.AsString(),'symbol_path':f.GetPath().AsString(),
                       'position_mm':position,'rotation_deg':rotation,
                       'side':'bottom' if f.GetLayer()==pcbnew.B_Cu else 'top',
                       'included_in_bom':not f.IsExcludedFromBOM()})
        if previous and (any(abs(a-c)>1e-5 for a,c in zip(position,previous['position_mm'])) or abs((rotation-previous['rotation_deg']+180)%360-180)>1e-6):
            changed.append({'reference':reference,'previous_position_mm':previous['position_mm'],
                            'previous_rotation_deg':previous['rotation_deg'],
                            'position_mm':position,'rotation_deg':rotation})
        pads=[]
        for p in f.Pads():
            point=xy(p.GetPosition());attr=p.GetAttribute()
            pads.append({'number':p.GetNumber(),'net':p.GetNetname(),'x_mm':point[0],'y_mm':point[1],
                         'size_mm':xy(p.GetSize()),'drill_mm':xy(p.GetDrillSize()),
                         'rotation_deg':round(p.GetOrientationDegrees(),6),
                         'type':{pcbnew.PAD_ATTRIB_PTH:'plated_through_hole',pcbnew.PAD_ATTRIB_SMD:'smd',pcbnew.PAD_ATTRIB_NPTH:'non_plated_hole'}.get(attr,str(attr)),
                         'layers':[b.GetLayerName(layer) for layer in p.GetLayerSet().Seq()],
                         'uuid':p.m_Uuid.AsString()})
        result['pads']=sorted(pads,key=lambda p:(natural(p['number']),p['x_mm'],p['y_mm']))
        return result

    placed=[placement(footprints[ref],old_placed.get(ref)) for ref in sorted(comps,key=natural) if ref in footprints]
    board_only=[placement(footprints[ref]) for ref in sorted(set(footprints)-set(comps),key=natural)]
    pending=[{'reference':ref,'reason':'XML component has no board footprint'} for ref in sorted(set(comps)-set(footprints),key=natural)]
    tracks=[];vias=[]
    for t in b.GetTracks():
        if t.Type() in [pcbnew.PCB_TRACE_T,pcbnew.PCB_ARC_T]:
            d={'uuid':t.m_Uuid.AsString(),'net':t.GetNetname(),'layer':b.GetLayerName(t.GetLayer()),
               'start_mm':xy(t.GetStart()),'end_mm':xy(t.GetEnd()),'width_mm':mm(t.GetWidth()),
               'length_mm':mm(t.GetLength()),'type':'arc' if t.Type()==pcbnew.PCB_ARC_T else 'segment'}
            if t.Type()==pcbnew.PCB_ARC_T:d['mid_mm']=xy(t.GetMid())
            tracks.append(d)
        elif t.Type()==pcbnew.PCB_VIA_T:
            layers=[layer for layer in [pcbnew.F_Cu,pcbnew.B_Cu] if t.IsOnLayer(layer)]
            vias.append({'uuid':t.m_Uuid.AsString(),'net':t.GetNetname(),'position_mm':xy(t.GetPosition()),
                         'drill_mm':mm(t.GetDrill()),'layers':[b.GetLayerName(layer) for layer in layers],
                         'diameter_by_layer_mm':{b.GetLayerName(layer):mm(t.GetWidth(layer)) for layer in layers}})
    tracks.sort(key=lambda t:(t['net'],t['layer'],t['start_mm'],t['end_mm'],t['uuid']))
    vias.sort(key=lambda v:(v['net'],v['position_mm'],v['uuid']))
    zones=[]
    for z in b.Zones():
        layers=[b.GetLayerName(layer) for layer in z.GetLayerSet().Seq()]
        zones.append({'uuid':z.m_Uuid.AsString(),'name':z.GetZoneName(),'net':z.GetNetname(),'layers':layers,
                      'is_rule_area':z.GetIsRuleArea(),'filled':z.IsFilled(),
                      'priority':z.GetAssignedPriority(),'outline':polygon_outlines(z.Outline()),
                      'stored_filled_area_mm2':round(z.GetFilledArea()/1_000_000_000_000,6)})
    zones.sort(key=lambda z:(z['layers'],z['net'],z['uuid']))
    net_names={n.attrib['name'] for n in xml_nets}
    net_names.update(t['net'] for t in tracks);net_names.update(v['net'] for v in vias);net_names.discard('')
    net_data=[]
    for net in sorted(net_names):
        nt=[t for t in tracks if t['net']==net];nv=[v for v in vias if v['net']==net];nz=[z for z in zones if z['net']==net]
        width_groups=defaultdict(list);layer_groups=defaultdict(list)
        for t in nt:width_groups[t['width_mm']].append(t);layer_groups[t['layer']].append(t)
        net_data.append({'net':net,'tracks':len(nt),'vias':len(nv),'zones':len(nz),
                         'track_length_mm':round(sum(t['length_mm'] for t in nt),6),
                         'track_width_min_mm':min((t['width_mm'] for t in nt),default=None),
                         'track_width_max_mm':max((t['width_mm'] for t in nt),default=None),
                         'by_width':[{'width_mm':w,'tracks':len(ts),'length_mm':round(sum(t['length_mm'] for t in ts),6)} for w,ts in sorted(width_groups.items())],
                         'by_layer':[{'layer':layer,'tracks':len(ts),'length_mm':round(sum(t['length_mm'] for t in ts),6)} for layer,ts in sorted(layer_groups.items())],
                         'pad_instances':sum(p['net']==net for f in placed+board_only for p in f['pads'])})
    poly=pcbnew.SHAPE_POLY_SET();outline_valid=b.GetBoardPolygonOutlines(poly)
    outlines=polygon_outlines(poly)
    points=[p for o in outlines for p in o['outer_mm']]
    outline_min=[min(p[i] for p in points) for i in [0,1]] if points else None
    outline_max=[max(p[i] for p in points) for i in [0,1]] if points else None
    size=[round(outline_max[i]-outline_min[i],6) for i in [0,1]] if points else None
    b.BuildConnectivity();cn=b.GetConnectivity();cn.RecalculateRatsnest();unconnected=cn.GetUnconnectedCount(False)
    result={'board_revision':'R3'}
    result.update({'schema_version':3,'exporter':'export_layout_manifest.py','data_source':'Actual loaded KiCad board and current exported XML',
                   'source_xml':args.xml.name,'source_sha256':before[args.xml],
                   'source_components':len(comps),'source_nets':len(xml_nets),
                   'board_file':args.board.name,'board_sha256':before[args.board],
                   'placed_circuit_footprints':len(placed),'board_only_footprints':len(board_only),
                   'mechanical_holes':sum(x['footprint'].startswith('MountingHole:') for x in board_only),
                   'placed':placed,'mechanical_placed':board_only,'pending':pending,
                   'unresolved_footprints':len(pending)+sum(not p['footprint'] or p['footprint'].endswith(':') for p in placed),
                   'tracks':len(tracks),'vias':len(vias),'zones':len(zones),
                   'track_details':tracks,'via_details':vias,'zone_details':zones,'per_net_routing':net_data,
                   'total_track_length_mm':round(sum(t['length_mm'] for t in tracks),6),
                   'unconnected_items':unconnected,
                   'routing_status':'COPPER_CONNECTED' if unconnected==0 else 'INCOMPLETE_ROUTING',
                   'bottom_side_references':sorted((p['reference'] for p in placed if p['side']=='bottom'),key=natural),
                   'outline_mm':size,'outline_origin_mm':outline_min,'outline_valid':outline_valid,
                   'outline_details':outlines,'board_thickness_mm':mm(b.GetDesignSettings().GetBoardThickness()),
                   'copper_layers':b.GetCopperLayerCount(),
                   'bom_excluded_testpoints':sorted((p['reference'] for p in placed if p['reference'].startswith('TP') and not p['included_in_bom']),key=natural),
                   'bom_excluded_wire_ports':sorted((p['reference'] for p in placed if p['reference'] in wire_ports and not p['included_in_bom']),key=natural),
                   'bom_included_reference_count':sum(p['included_in_bom'] for p in placed),
                   'external_ubec_modules':[{'wire_port':'J101','fixed_output_V':5},{'wire_port':'J201','fixed_output_V':6}],
                   'fabrication_ready':False,'current_and_thermal_rating_verified':False,
                   'status':'ROUTED DRAFT; NOT QUALIFIED FOR FABRICATION' if unconnected==0 else 'ROUTING INCOMPLETE; NOT QUALIFIED FOR FABRICATION',
                   'label_placement_issues':None,'label_placement_status':'Not evaluated by this exporter; consult native PCB DRC.',
                   'measurement_notes':['Lengths are sums of drawn track centerlines; overlapping copper is not subtracted.',
                                        'Via counts and stored zone geometry are observations, not current-capacity calculations.',
                                        'Connectivity does not replace native DRC/schematic parity or hardware qualification.',
                                        'Candidate fields are from XML. External UBECs, harnesses and relay hardware are outside the board placement count.']})
    # No layout exporter may imply that reading the board qualified its stackup.
    result['copper_thickness_design_assumption_um']=70
    result['stackup_status']='2 oz design assumption only. Manufacturing stackup and copper-current rating are not qualified.'
    after={p:sha(p) for p in inputs}
    if before!=after:raise SystemExit('PCB/project/XML changed during export; output was not written. Run again after design export completes.')
    args.output.write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
    print(json.dumps({'output':args.output.name,'board_sha256':before[args.board],'xml_sha256':before[args.xml],
                      'placed':len(placed),'tracks':len(tracks),'vias':len(vias),'zones':len(zones),
                      'unconnected_items':unconnected,'changed_placements':changed,
                      'design_inputs_unchanged':True},indent=2))
if __name__=='__main__':main()

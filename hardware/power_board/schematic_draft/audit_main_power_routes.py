#!/usr/bin/env python3
"""Check explicit coarse-copper main-positive paths, independent of ratsnest.

Run with KiCad's pcbnew Python. No board is written. Tracks narrower than
2.0 mm, SMD lands smaller than 1.96 mm, signal vias, and all zones are excluded.
Edges are exact KiCad copper-shape intersections on a common copper layer.
This is a connectivity test, not a current, minimum cross-section or thermal
rating. In particular it does not size annuli, barrel plating or fuse contacts.
"""
import argparse
from collections import defaultdict, deque
import hashlib
import json
import math
from pathlib import Path
import pcbnew

H=Path(__file__).resolve().parent
REQUESTS=[
    ('J1','2','F1','1'), ('F1','2','J2','1'), ('J2','2','Q1','3'),
    ('Q1','2','F402','1'), ('Q1','2','J303','1'), ('Q1','2','F101','1'),
    ('J303','2','F403','1'), ('J303','2','F201','1'),
    ('F403','2','J3','1'), ('F402','2','J4','1'),
]
def mm(x):return round(pcbnew.ToMM(x),6)
def xy(p):return [mm(p.x),mm(p.y)]
def uid(x):return x.m_Uuid.AsString()
def default_board():
    local=H/'pickup_power_draft.kicad_pcb'
    return local

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--board',type=Path,default=default_board())
    ap.add_argument('--output',type=Path,default=H/'audit_main_power_routes.json')
    ap.add_argument('--minimum-track-width-mm',type=float,default=2.0)
    args=ap.parse_args()
    before=hashlib.sha256(args.board.read_bytes()).hexdigest()
    b=pcbnew.LoadBoard(str(args.board));minimum=args.minimum_track_width_mm
    if minimum<2.0:raise SystemExit('This audit does not permit weakening the 2.0 mm minimum.')
    checks=[]
    def check(name,ok,details=None):checks.append({'name':name,'pass':bool(ok),'details':details})
    endpoint_pads={}
    target_nets=set()
    for ref,pin in sorted({(a,c) for a,c,_,_ in REQUESTS}|{(a,c) for _,_,a,c in REQUESTS}):
        f=b.FindFootprintByReference(ref)
        pads=[] if f is None else [p for p in f.Pads() if p.GetNumber()==pin]
        check(f'endpoint {ref}.{pin} exists',bool(pads))
        endpoint_pads[ref,pin]=pads
        target_nets.update(p.GetNetname() for p in pads)
    objects={};by_net=defaultdict(list);excluded=[]
    def add(o,description):
        i=uid(o);layers=[layer for layer in [pcbnew.F_Cu,pcbnew.B_Cu] if o.IsOnLayer(layer)]
        objects[i]={'object':o,'net':o.GetNetname(),'layers':layers,'shapes':{layer:o.GetEffectiveShape(layer) for layer in layers},'description':description}
        by_net[o.GetNetname()].append(i)
    for t in b.GetTracks():
        if t.GetNetname() not in target_nets:continue
        if t.Type() in (pcbnew.PCB_TRACE_T,pcbnew.PCB_ARC_T):
            d={'kind':'track','uuid':uid(t),'net':t.GetNetname(),'layer':b.GetLayerName(t.GetLayer()),'start_mm':xy(t.GetStart()),'end_mm':xy(t.GetEnd()),'width_mm':mm(t.GetWidth()),'drawn_length_mm':mm(t.GetLength())}
            if mm(t.GetWidth())>=minimum-1e-6:add(t,d)
            else:excluded.append(d)
        elif t.Type()==pcbnew.PCB_VIA_T:
            d={'kind':'via','uuid':uid(t),'net':t.GetNetname(),'at_mm':xy(t.GetPosition()),'diameter_mm':mm(t.GetWidth(pcbnew.F_Cu)),'drill_mm':mm(t.GetDrill())}
            # Only the explicitly assigned 1.0/0.5 mm main-power vias qualify.
            if d['diameter_mm']>=1.0-1e-6 and d['drill_mm']>=0.5-1e-6:add(t,d)
            else:excluded.append(d)
    for f in b.GetFootprints():
        for p in f.Pads():
            if not p.GetNumber() or p.GetNetname() not in target_nets:continue
            d={'kind':'pad','uuid':uid(p),'net':p.GetNetname(),'ref':f.GetReference(),'pin':p.GetNumber(),'at_mm':xy(p.GetPosition()),'size_mm':xy(p.GetSize()),'drill_mm':xy(p.GetDrillSize())}
            if p.GetAttribute()==pcbnew.PAD_ATTRIB_PTH or min(d['size_mm'])>=1.96-1e-6:add(p,d)
            else:excluded.append(d)
    graph={i:set() for i in objects};edge_layers={}
    for ids in by_net.values():
        for k,i in enumerate(ids):
            a=objects[i]
            for j in ids[k+1:]:
                z=objects[j];layers=set(a['layers'])&set(z['layers'])
                contacts=[layer for layer in layers if a['shapes'][layer].Collide(z['shapes'][layer],0)]
                if contacts:
                    graph[i].add(j);graph[j].add(i)
                    edge_layers[frozenset([i,j])]=[b.GetLayerName(layer) for layer in contacts]
    routes=[]
    for sr,sp,dr,dp in REQUESTS:
        src=endpoint_pads[sr,sp];dst=endpoint_pads[dr,dp]
        label=f'{sr}.{sp} -> {dr}.{dp}'
        same_net=bool(src and dst and len({p.GetNetname() for p in src+dst})==1)
        check(f'{label}: same net',same_net)
        parents={};q=deque()
        if src and uid(src[0]) in graph:parents[uid(src[0])]=None;q.append(uid(src[0]))
        while q:
            i=q.popleft()
            for j in sorted(graph[i]):
                if j not in parents:parents[j]=i;q.append(j)
        missing=[objects[uid(p)]['description'] if uid(p) in objects else {'ref':p.GetParentFootprint().GetReference(),'pin':p.GetNumber(),'at_mm':xy(p.GetPosition())} for p in src+dst if uid(p) not in parents]
        ok=same_net and not missing
        check(f'{label}: coarse copper connects every source/destination pad instance',ok,{'missing':missing})
        path=[]
        if dst and uid(dst[0]) in parents:
            k=uid(dst[0])
            while k is not None:path.append(k);k=parents[k]
            path.reverse()
        witness=[objects[i]['description'] for i in path]
        routes.append({'route':label,'pass':ok,'net':src[0].GetNetname() if src else None,'source_pad_instances':len(src),'destination_pad_instances':len(dst),'missing':missing,'witness':witness,'contact_layers':[edge_layers[frozenset([i,j])] for i,j in zip(path,path[1:])],'witness_track_min_width_mm':min((d['width_mm'] for d in witness if d['kind']=='track'),default=None)})
    # Check every via in each assigned power bank touches qualifying copper
    # on both faces. Thus a path finding one via cannot hide missing bank vias.
    banks=[]
    for net,expected_bank_count in [('/VSAFE',2),('/ACT_BUS',0)]:
        pending={i for i in by_net[net] if objects[i]['description']['kind']=='via'}
        clusters=[]
        while pending:
            first=pending.pop();group={first};q=[first]
            while q:
                i=q.pop();p=objects[i]['description']['at_mm']
                close={j for j in pending if math.dist(p,objects[j]['description']['at_mm'])<=2.2}
                pending-=close;group|=close;q.extend(close)
            clusters.append(group)
        check(f'{net}: expected power via bank count',len(clusters)==expected_bank_count,{'actual':len(clusters),'expected':expected_bank_count})
        for number,group in enumerate(sorted(clusters,key=lambda g:min(objects[i]['description']['at_mm'] for i in g)),1):
            # F101 input transfer and the principal distribution bank, west to east.
            expected_count = [4,25][number-1] if number<=2 else -1
            details=[]
            for i in sorted(group,key=lambda i:objects[i]['description']['at_mm']):
                contacts={layer:any(objects[j]['description']['kind']=='track' and layer in objects[j]['layers'] and objects[i]['shapes'][layer].Collide(objects[j]['shapes'][layer],0) for j in graph[i]) for layer in [pcbnew.F_Cu,pcbnew.B_Cu]}
                details.append({**objects[i]['description'],'touches_main_track_F_Cu':contacts[pcbnew.F_Cu],'touches_main_track_B_Cu':contacts[pcbnew.B_Cu]})
            ok=len(group)==expected_count and all(d['touches_main_track_F_Cu'] and d['touches_main_track_B_Cu'] for d in details)
            check(f'{net}: bank {number} has all {expected_count} vias attached to wide copper on both faces',ok)
            banks.append({'net':net,'bank':number,'expected_vias':expected_count,'actual_vias':len(group),'pass':ok,'vias':details})
    necks=[o['description'] for o in objects.values() if o['description']['kind']=='track' and o['description']['width_mm']<2.0-1e-6]
    for ref, pin, width in [('Q1','3',2.4), ('Q1','2',2.4)]:
        pad=next(p for p in b.FindFootprintByReference(ref).Pads() if p.GetNumber()==pin)
        selected=[o['description'] for o in objects.values() if o['description']['kind']=='track' and o['net']==pad.GetNetname() and xy(pad.GetPosition()) in [o['description']['start_mm'],o['description']['end_mm']]]
        check(f'{ref}.{pin}: full-width power take-off',bool(selected) and max(x['width_mm'] for x in selected)>=width,selected)
    via_conflicts=[]
    pads=[p for f in b.GetFootprints() for p in f.Pads()]
    for v in b.GetTracks():
        if v.Type()!=pcbnew.PCB_VIA_T: continue
        for pad in pads:
            if any(pad.IsOnLayer(layer) and pad.GetEffectiveShape(layer).Collide(v.GetEffectiveHoleShape(),pcbnew.FromMM(.2)) for layer in (pcbnew.F_Cu,pcbnew.B_Cu)):
                via_conflicts.append([xy(v.GetPosition()),pad.GetParentFootprint().GetReference(),pad.GetNumber()])
    check('via drill edges clear all pad copper by at least 0.20 mm',not via_conflicts,via_conflicts)
    after=hashlib.sha256(args.board.read_bytes()).hexdigest();check('board remained unchanged during audit',before==after)
    failures=[c for c in checks if not c['pass']]
    result={'status':'COARSE_MAIN_POWER_PATHS_EXIST' if not failures else 'FAIL','board':args.board.name,'board_sha256':before,'minimum_track_width_mm':minimum,'geometry_method':'Same-net exact KiCad copper-shape intersections on a shared layer; PTH pads and qualified vias bridge faces. All zones and tracks below threshold excluded.','checks_passed':len(checks)-len(failures),'checks_failed':len(failures),'routes':routes,'power_via_banks':banks,'neck_segments_below_2mm':necks,'neck_drawn_length_total_mm':round(sum(d['drawn_length_mm'] for d in necks),6),'excluded_items':excluded,'eligible_objects':len(objects),'zones_used':False,'checks':checks,'failures':failures,'current_rating_verified':False,'limitations':['A path through qualifying-width objects is not a proof of minimum copper cross-section at intersections or around holes.','Track centerline lengths are drawn segment lengths; overlapping wider copper is not subtracted.','Via barrel plating, annular rings, component terminals, contact resistance, temperature and allowable load current require separate review and test.','This audit covers only the ten named positive PCB interconnections; external switch, relay, fuse and transistor conduction is not bridged or assumed by the graph.']}
    args.output.write_text(json.dumps(result,indent=2)+'\n')
    print(json.dumps({'status':result['status'],'checks_passed':result['checks_passed'],'checks_failed':result['checks_failed'],'passing_routes':sum(r['pass'] for r in routes),'routes':len(routes),'power_via_banks':[(r['net'],r['actual_vias'],r['pass']) for r in banks],'necks':necks},indent=2))
    raise SystemExit(bool(failures))
if __name__=='__main__':main()

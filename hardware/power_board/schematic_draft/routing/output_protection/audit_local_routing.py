#!/usr/bin/env python3
"""Read-only routing audit of the two local protection channels.

Checks pad connectivity using KiCad's physical copper connectivity graph. GND
plane quality and current/thermal capability remain a separate full-board audit.
R3 uses both ground zones. The separate ground audit inspects selected sections.
"""
import argparse
from collections import defaultdict
import hashlib
import json
import math
from pathlib import Path
import pcbnew

H=Path(__file__).resolve().parent
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def uid(item):return item.m_Uuid.AsString()
def xy(p):return tuple(round(pcbnew.ToMM(v),6) for v in [p.x,p.y])
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--board',type=Path,default=H.parents[1]/'pickup_power_draft.kicad_pcb');ap.add_argument('--output',type=Path,default=H/'routing_audit.json');a=ap.parse_args()
    b=pcbnew.LoadBoard(str(a.board)); b.BuildConnectivity();cn=b.GetConnectivity();cn.RecalculateRatsnest()
    delta=json.loads((H/'routing_delta.json').read_text());checks=[]
    def check(name,ok,detail=None):checks.append({'name':name,'pass':bool(ok),'detail':detail})
    refs=set(['C105','C205','Q501','Q601','U501','U601','F501','F601','SW501','SW601','J11','J7','J101','J201','TP501','TP502','TP601','TP602'])
    refs.update(f'{p}{n}' for p,nums in [('R',list(range(501,506))+list(range(601,606))),('C',list(range(501,505))+list(range(601,605)))] for n in nums)
    groups=defaultdict(list)
    for ref in sorted(refs):
        f=b.FindFootprintByReference(ref)
        check(f'{ref} present',f is not None)
        for p in f.Pads():
            if p.GetNumber() and p.GetNetname()!='/GND':groups[p.GetNetname()].append(p)
    connections=[]
    for net,pads in sorted(groups.items()):
        seen=set();stack=[pads[0]]
        while stack:
            x=stack.pop()
            if uid(x) in seen:continue
            seen.add(uid(x));stack.extend(cn.GetConnectedTracks(x));stack.extend(cn.GetConnectedPads(x))
        missing=[f'{p.GetParentFootprint().GetReference()}.{p.GetNumber()}@{xy(p.GetPosition())}' for p in pads if uid(p) not in seen]
        check(f'physical connectivity {net}',not missing,{'pad_instances':len(pads),'unreachable':missing})
        connections.append({'net':net,'pad_instances':len(pads),'connected':not missing})
    def key(t):return (t.GetNetname(),b.GetLayerName(t.GetLayer()),tuple(sorted([xy(t.GetStart()),xy(t.GetEnd())])),round(pcbnew.ToMM(t.GetWidth()),6))
    board_track_keys={key(t) for t in b.GetTracks() if t.Type()==pcbnew.PCB_TRACE_T}
    for i,t in enumerate(delta['tracks']):
        k=(t['net'],t['layer'],tuple(sorted([tuple(t['start']),tuple(t['end'])])),t['width_mm'])
        check(f'delta track {i}',k in board_track_keys)
        if t['net'].endswith('_COMP'):
            check(f'COMP width {i}',t['width_mm'] >= .30)
        if t['purpose'].startswith('3A'):
            check(f'power width/layer {i}',t['width_mm']>=2 and t['layer']=='F.Cu')
    board_vias={(t.GetNetname(),xy(t.GetPosition()),round(pcbnew.ToMM(t.GetWidth(pcbnew.F_Cu)),6),round(pcbnew.ToMM(t.GetDrill()),6)) for t in b.GetTracks() if t.Type()==pcbnew.PCB_VIA_T}
    for i,v in enumerate(delta['vias']):
        check(f'delta via {i}',(v['net'],tuple(v['at']),v['diameter_mm'],v['drill_mm']) in board_vias)
    for u in delta['width_updates']:
        t=next((x for x in b.GetTracks() if uid(x)==u['uuid']),None)
        check(f'COMP width {u["net"]}',t is not None and math.isclose(pcbnew.ToMM(t.GetWidth()),u['new_width_mm'],abs_tol=1e-6))
    for m in delta['moves']:
        f=b.FindFootprintByReference(m['ref']);ang=f.GetOrientationDegrees()%360
        check(f'approved move {m["ref"]}',xy(f.GetPosition())==tuple(m['to'][:2]) and math.isclose(ang,m['to'][2]%360,abs_tol=1e-6))
    # The 2 mm main current landing is outside each shunt pad, and the 0.3 mm
    # sense trace starts on the inner pad edge. The two external copper shapes
    # do not touch; their electrical connection is through the resistor pad.
    for ref,rawname,sensename in [('R501','/+5V_AUX_RAW','/protection_ra8/RA8_SENSE'),('R601','/+6V_SERVO_RAW','/protection_servo/SERVO_SENSE')]:
        f=b.FindFootprintByReference(ref)
        for number,net,purpose,direction in [('1',rawname,'upstream Kelvin sense',1),('2',sensename,'downstream Kelvin sense',-1)]:
            pad=next(p for p in f.Pads() if p.GetNumber()==number)
            center=xy(pad.GetPosition());edge=center[0]+direction*pcbnew.ToMM(pad.GetSize().x)/2
            s=next(t for t in delta['tracks'] if t['net']==net and t['purpose']==purpose and t['layer']=='F.Cu')
            check(f'{ref}.{number} Kelvin on inner pad edge',math.isclose(s['start'][0],edge,abs_tol=1e-6) and s['start'][1]==center[1],s['start'])
            sk=(net,'F.Cu',tuple(sorted([tuple(s['start']),tuple(s['end'])])),s['width_mm'])
            branch=next(t for t in b.GetTracks() if t.Type()==pcbnew.PCB_TRACE_T and key(t)==sk)
            power=[t for t in b.GetTracks() if t.Type()==pcbnew.PCB_TRACE_T and t.GetNetname()==net and t.GetLayer()==pcbnew.F_Cu and pcbnew.ToMM(t.GetWidth())>=2]
            touched=[xy(t.GetStart()) for t in power if branch.GetEffectiveShape().Collide(t.GetEffectiveShape(),0)]
            check(f'{ref}.{number} external Kelvin branch avoids main-current copper',not touched,touched)
    stats=defaultdict(lambda:{'length_mm':0,'widths_mm':set()})
    for t in delta['tracks']:
        stats[t['purpose']]['length_mm']+=math.dist(t['start'],t['end']);stats[t['purpose']]['widths_mm'].add(t['width_mm'])
    stats={k:{'length_mm':round(v['length_mm'],3),'widths_mm':sorted(v['widths_mm'])} for k,v in stats.items()}
    fail=[x for x in checks if not x['pass']]
    report={'status':'LOCAL_NON_GROUND_ROUTING_MATCHES' if not fail else 'FAIL','board':a.board.name,'board_sha256':sha(a.board),'delta_sha256':sha(H/'routing_delta.json'),'checks_passed':len(checks)-len(fail),'checks_failed':len(fail),'failures':fail,'new_tracks':len(delta['tracks']),'new_vias':len(delta['vias']),'updated_existing_tracks':len(delta['width_updates']),'local_net_connectivity':connections,'routing_statistics':stats,'whole_board_unconnected':cn.GetUnconnectedCount(False),'ground_plane_verified':False,'fabrication_ready':False,'limitations':['This graph check intentionally excludes GND pads because the integrator owns the final GND zones.','Zero local net disconnects do not prove current rating, voltage drop, short-circuit SOA, temperature or noise immunity.','Full-board native DRC and schematic parity remain mandatory.'],'checks':checks}
    a.output.write_text(json.dumps(report,indent=2)+'\n');print(json.dumps({k:report[k] for k in ['status','checks_passed','checks_failed','whole_board_unconnected']},indent=2))
    raise SystemExit(1 if fail else 0)
if __name__=='__main__':main()

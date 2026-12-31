#!/usr/bin/env python3
"""Conservative rectangle checks for real courtyard extents and reserved sink space."""
from pathlib import Path
import json,pcbnew,argparse,sys
BASE=Path(__file__).resolve().parent

def bounds(fp):
 poly=fp.GetCourtyard(pcbnew.B_Cu if fp.IsFlipped() else pcbnew.F_Cu)
 bb=poly.BBox() if poly.OutlineCount() else fp.GetBoundingBox(False,False)
 return [pcbnew.ToMM(bb.GetX()),pcbnew.ToMM(bb.GetY()),pcbnew.ToMM(bb.GetRight()),pcbnew.ToMM(bb.GetBottom())]
def intersects(a,b):return min(a[2],b[2])-max(a[0],b[0])>1e-5 and min(a[3],b[3])-max(a[1],b[1])>1e-5

def main():
 parser=argparse.ArgumentParser();parser.add_argument('--board',type=Path,default=BASE/'pickup_power_draft.kicad_pcb');parser.add_argument('--plan',type=Path,default=BASE/'placement_plan.json');parser.add_argument('--output',type=Path,default=BASE/'geometry_audit.json');args=parser.parse_args()
 board=pcbnew.LoadBoard(str(args.board));plan=json.loads(args.plan.read_text())
 parts={f.GetReference():bounds(f) for f in board.GetFootprints()}
 front_refs={f.GetReference() for f in board.GetFootprints() if not f.IsFlipped()}
 sinks=[{**r,'bbox_mm':[r['rect_mm'][0],r['rect_mm'][1],r['rect_mm'][0]+r['rect_mm'][2],r['rect_mm'][1]+r['rect_mm'][3]]} for r in plan['heatsink_reservations']]
 collisions=[]
 for s in sinks:
  for ref,box in parts.items():
   if ref in front_refs and ref!=s['owner'] and intersects(box,s['bbox_mm']):collisions.append({'reservation_owner':s['owner'],'other_component':ref,'component_courtyard_bbox_mm':box,'reservation_bbox_mm':s['bbox_mm']})
 sink_collisions=[]
 for i,a in enumerate(sinks):
  for b in sinks[i+1:]:
   if intersects(a['bbox_mm'],b['bbox_mm']):sink_collisions.append([a['owner'],b['owner']])
 x,y,w,h=plan['outline_mm'];outside=[ref for ref,b in parts.items() if b[0]<x or b[1]<y or b[2]>x+w or b[3]>y+h]
 result={'method':'Axis-aligned bounding rectangles of actual same-side courtyards; front sink reservations tested only against front components; conservative around curved outlines. Excludes owner from its own reserved sink box.','heatsink_other_component_collisions':collisions,'heatsink_box_collisions':sink_collisions,'courtyards_outside_outline':outside,'courtyard_bounds_mm':parts,'not_validated':'Actual sink fit, 3D height, electrical insulation, thermal capability, cable extraction and chassis constraints'}
 args.output.write_text(json.dumps(result,indent=2)+'\n')
 print(json.dumps({k:v for k,v in result.items() if k!='courtyard_bounds_mm'},indent=2))
 return 1 if collisions or sink_collisions or outside else 0
if __name__=='__main__':sys.exit(main())

#!/usr/bin/env python3
"""Read-only, bounded GND geometry review using native filled KiCad polygons.
Not a global bottleneck solver, current-density analysis, or thermal qualification.
"""
from pathlib import Path
import sys,json,hashlib,pcbnew
BASE=Path(__file__).resolve().parent
RECTANGLES=[('upper_load_return',[115,70,169,89]),('input_return_below_fuse',[52,86.7,139,104.6]),('input_left_return',[52,80,74,104]),('ra8_output_return_band',[132,150,140,175]),('servo_output_return_band',[211.5,153,220,169]),('ra8_lower_return',[115,158,139,163])]
SLICES=[('x',142.25),('y',73),('y',76.15),('y',90),('y',160)]
POWER_REFS=['J1','J3','J4','J7','J11','C105','C205','D101','D201','U101','U201','C101','C102','C201','C202','C504','C604','C103','C203']
def contours(poly):
 for i in range(poly.OutlineCount()):
  for c in [poly.COutline(i)]+[poly.CHole(i,j) for j in range(poly.HoleCount(i))]:
   yield [(c.CPoint(k).x,c.CPoint(k).y) for k in range(c.PointCount())]
def merge(pairs):
 out=[]
 for a,b in sorted(pairs):
  if out and a<=out[-1][1]+1e-6:out[-1][1]=max(out[-1][1],b)
  else:out.append([a,b])
 return [{'start_mm':round(a,4),'end_mm':round(b,4),'span_mm':round(b-a,4)} for a,b in out if b-a>.1]
def intervals(polys,axis,pos):
 result=[]
 for poly in polys:
  xs=[]
  for chain in contours(poly):
   pts=[(pcbnew.ToMM(x),pcbnew.ToMM(y)) for x,y in chain]
   for a,c in zip(pts,pts[1:]+pts[:1]):
    i=0 if axis=='x' else 1;j=1-i
    if (a[i]<=pos<c[i])or(c[i]<=pos<a[i]):xs.append(a[j]+(pos-a[i])*(c[j]-a[j])/(c[i]-a[i]))
  xs.sort();result.extend(zip(xs[::2],xs[1::2]))
 return merge(result)
def main():
 p=Path(sys.argv[1]);raw=p.read_bytes();sha=hashlib.sha256(raw).hexdigest();b=pcbnew.LoadBoard(str(p));g=pcbnew.SHAPE_POLY_SET();back=[];polys=[]
 for z in b.Zones():
  for layer,name in [(pcbnew.F_Cu,'F.Cu'),(pcbnew.B_Cu,'B.Cu')]:
   if not z.IsOnLayer(layer):continue
   poly=z.GetFilledPolysList(layer);polys.append([z.GetNetname(),name,list(contours(poly))])
   if z.GetNetname()=='/GND' and layer==pcbnew.B_Cu:g.BooleanAdd(poly);back.append(poly)
 rects=[]
 for label,a in RECTANGLES:
  r=pcbnew.SHAPE_POLY_SET();r.NewOutline();x1,y1,x2,y2=a
  for x,y in [(x1,y1),(x2,y1),(x2,y2),(x1,y2)]:r.Append(pcbnew.FromMM(x),pcbnew.FromMM(y))
  r.BooleanSubtract(g);rects.append({'name':label,'rectangle_xyxy_mm':a,'uncovered_area_mm2':r.Area()/1e12,'fully_in_native_B_GND_zone':r.OutlineCount()==0})
 pads=[];solid=[]
 for f in b.GetFootprints():
  for q in f.Pads():
   row=[f.GetReference(),q.GetNumber(),q.GetNetname(),q.GetPosition().x,q.GetPosition().y,q.GetSize().x,q.GetSize().y,q.GetDrillSize().x,q.GetDrillSize().y,q.GetShape(),q.GetOrientationDegrees(),q.GetLocalZoneConnection(),q.IsOnLayer(pcbnew.F_Cu),q.IsOnLayer(pcbnew.B_Cu)];pads.append(row)
   if f.GetReference() in POWER_REFS and q.GetNetname()=='/GND':solid.append({'reference':f.GetReference(),'pad':q.GetNumber(),'solid':q.GetLocalZoneConnection()==pcbnew.ZONE_CONNECTION_FULL})
 tracks=[];gndvias=[]
 for t in b.GetTracks():
  if isinstance(t,pcbnew.PCB_VIA):
   tracks.append(['via',t.GetNetname(),t.GetPosition().x,t.GetPosition().y,t.GetWidth(pcbnew.F_Cu),t.GetWidth(pcbnew.B_Cu),t.GetDrillValue()])
   if t.GetNetname()=='/GND':gndvias.append([pcbnew.ToMM(t.GetPosition().x),pcbnew.ToMM(t.GetPosition().y)])
  else:tracks.append(['track',t.GetNetname(),t.GetLayer(),t.GetStart().x,t.GetStart().y,t.GetEnd().x,t.GetEnd().y,t.GetWidth()])
 fingerprint={'pads':sorted(pads,key=repr),'tracks':sorted(tracks,key=repr),'filled_copper':sorted(polys,key=repr)}
 geomhash=hashlib.sha256(json.dumps(fingerprint,sort_keys=True,separators=(',',':')).encode()).hexdigest()
 unchanged=raw==p.read_bytes()
 result={'scope':'Native B.GND polygon subtraction for selected complete rectangular corridors; selected cross-sections; solid power-GND pads. Not a global minimum-width, current sharing, field, thermal or safety validation. Via/drill holes and pad copper are not subtracted from the selected zone corridor areas; high-current pad fanouts are reviewed separately.','board_path':str(p),'board_sha256':sha,'copper_geometry_sha256':geomhash,'read_unchanged':unchanged,'rectangle_checks':rects,'selected_B_GND_sections':[{'axis':a,'position_mm':v,'filled_intervals':intervals(back,a,v)} for a,v in SLICES],'power_GND_pad_connections':solid,'GND_via_count':len(gndvias),'selected_corridors_present':all(r['fully_in_native_B_GND_zone'] for r in rects),'missing_power_GND_refs':sorted(set(POWER_REFS)-{r['reference'] for r in solid}),'all_checked_power_GND_pads_solid':bool(solid) and all(r['solid'] for r in solid) and not (set(POWER_REFS)-{r['reference'] for r in solid})}
 out=BASE/'ground_sections_review.json';out.write_text(json.dumps(result,indent=2)+'\n');print(json.dumps({k:v for k,v in result.items() if k not in ['selected_B_GND_sections','power_GND_pad_connections']},indent=2));print(out)
 if not unchanged:raise SystemExit(2)
 if not result['selected_corridors_present'] or not result['all_checked_power_GND_pads_solid']:raise SystemExit(1)
if __name__=='__main__':main()

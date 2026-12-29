#!/usr/bin/env python3
"""Export review tables from KiCad's real XML netlist; not a production BOM."""
from pathlib import Path
import xml.etree.ElementTree as E
import csv,json
base=Path(__file__).resolve().parent
root=E.parse(base/'pickup_power_draft.xml').getroot()
components={c.get('ref'):c for c in root.find('components')}
nodes={}
for net in root.find('nets'):
 for node in net.findall('node'):nodes[(node.get('ref'),node.get('pin'))]=net.get('name')
with (base/'components-candidate-review.csv').open('w',newline='') as stream:
 out=csv.writer(stream,lineterminator="\n");out.writerow(['Reference','Included in purchasing BOM','Value (DRAFT candidate)','MPN candidate','Selection status','Footprint (candidate)','Datasheet'])
 for ref,c in components.items():
  fields={f.get('name'):f.text or '' for f in c.findall('./fields/field')}
  out.writerow([ref,'no' if c.find("property[@name='exclude_from_bom']") is not None else 'yes',c.findtext('value',''),fields.get('MPN_Candidate',''),fields.get('Selection_Status','PLACEMENT CANDIDATE - NOT RELEASED'),c.findtext('footprint',''),c.findtext('datasheet','')])
with (base/'connector-net-map.csv').open('w',newline='') as stream:
 out=csv.writer(stream,lineterminator="\n");out.writerow(['Board connector','Board pin (NOT mating device pin)','Net','Description'])
 for ref,c in components.items():
  if not ref.startswith('J'):continue
  for (r,pin),net in sorted(nodes.items()):
   if r==ref:out.writerow([ref,pin,net,c.findtext('value','')])
report=json.load((base/'erc.json').open())
violations=[v for s in report['sheets'] for v in s.get('violations',[])]
(base/'erc-summary.json').write_text(json.dumps({'tool':'KiCad CLI 9.0.9 sch erc','errors':sum(v['severity']=='error' for v in violations),'warnings':sum(v['severity']=='warning' for v in violations),'violations':len(violations),'scope':'Electrical-rule connectivity only. Does not validate PCB routing, manufacturing, thermals, transients or safety behavior.'},indent=2)+'\n')

# KiCad SVG whitespace is cosmetic; normalize exports for clean Git diffs.
for path in (base/"svg").glob("*.svg"):
 path.write_text("\n".join(line.rstrip() for line in path.read_text().splitlines())+"\n")

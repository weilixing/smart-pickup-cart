#!/usr/bin/env python3
"""Read the frozen XML and actual library pad numbers; never infer missing footprints."""
from pathlib import Path
import csv,json,hashlib,os,xml.etree.ElementTree as E
import pcbnew
BASE=Path(__file__).resolve().parent
SOURCE=Path(os.environ.get('PICKUP_SCHEMATIC_DIR',str(BASE)))
LIB=Path(os.environ.get('KICAD9_FOOTPRINT_DIR','/usr/share/kicad/footprints'))
XML=SOURCE/'pickup_power_draft.xml'

def resolve_footprint(fpname):
 lib,name=fpname.split(':',1)
 for root in [BASE,BASE/'libraries',SOURCE,SOURCE/'libraries',LIB]:
  candidate=root/(lib+'.pretty')/(name+'.kicad_mod')
  if candidate.exists():return candidate
 return LIB/(lib+'.pretty')/(name+'.kicad_mod')

def read_source():
 root=E.parse(XML).getroot();node_nets={}
 for net in root.find('nets'):
  for n in net.findall('node'):node_nets[(n.get('ref'),n.get('pin'))]=net.get('name')
 parts=[]
 for c in root.find('components'):
  ref=c.get('ref');fp=c.findtext('footprint') or ''
  pins=sorted(pin for rr,pin in node_nets if rr==ref)
  p={'reference':ref,'value':c.findtext('value'),'footprint':fp,'source_sheet':c.find('sheetpath').get('names'),
     'sheet_uuid_path':c.find('sheetpath').get('tstamps'),'symbol_uuid':c.findtext('tstamps'),
     'symbol_pins':pins,'pin_nets':{pin:node_nets[(ref,pin)] for pin in pins},'status':'missing_footprint'}
  if fp:
   lib,name=fp.split(':',1);filename=resolve_footprint(fp)
   if not filename.exists():p['status']='assigned_library_file_missing'
   else:
    footprint=pcbnew.FootprintLoad(str(filename.parent),name)
    numbers=sorted(set(pad.GetNumber() for pad in footprint.Pads() if pad.GetNumber()))
    p.update({'status':'assigned_pad_numbers_match' if set(numbers)==set(pins) else 'assigned_pad_number_mismatch',
              'footprint_pad_numbers':numbers,'library_file':str(Path('libraries')/(lib+'.pretty')/filename.name),'library_sha256':hashlib.sha256(filename.read_bytes()).hexdigest()})
  parts.append(p)
 return root,parts

def main():
 root,parts=read_source()
 report={'source_xml':XML.name,'source_sha256':hashlib.sha256(XML.read_bytes()).hexdigest(),'components':len(parts),
         'nets':len(root.find('nets')),'assigned_footprints':sum(bool(p['footprint']) for p in parts),
         'missing_footprints':sum(not p['footprint'] for p in parts),'parts':parts,
         'scope':'Pad-number match only. Package dimensions, manufacturer orientation and exact assembly MPN are not newly qualified by this inventory.'}
 (BASE/'footprint_inventory.json').write_text(json.dumps(report,indent=2)+'\n')
 with (BASE/'footprint_inventory.csv').open('w',newline='') as f:
  writer=csv.writer(f,lineterminator="\n");writer.writerow(['Reference','Value','Source sheet','Assigned footprint','Status','Symbol pin numbers','Actual footprint pad numbers'])
  for p in parts:writer.writerow([p['reference'],p['value'],p['source_sheet'],p['footprint'],p['status'],','.join(p['symbol_pins']),','.join(p.get('footprint_pad_numbers',[]))])
 print(json.dumps({k:v for k,v in report.items() if k!='parts'},indent=2))
 print('Mismatch references:',[p['reference'] for p in parts if 'mismatch' in p['status'] or 'file_missing' in p['status']])
if __name__=='__main__':main()

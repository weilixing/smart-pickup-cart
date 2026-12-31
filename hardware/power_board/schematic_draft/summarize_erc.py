#!/usr/bin/env python3
"""Summarize the native ERC and bind it to the current source schematics."""
import hashlib
import json
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent
report = json.loads((BASE / 'erc.json').read_text())
root = BASE / 'pickup_power_draft.kicad_sch'
schematic = root.read_text(encoding='utf-8')
# This project has one level of sheets. Use the root declarations, so a
# missing child cannot disappear from both the report and the hash list.
names = re.findall(r'\(property\s+"Sheetname"\s+"([^"]+)"', schematic, re.I)
files = re.findall(r'\(property\s+"Sheetfile"\s+"([^"]+)"', schematic, re.I)
expected = {'/', *(f'/{name}/' for name in names)}
if not files or len(files) != len(names) or len(expected) != len(names) + 1:
    raise SystemExit('Missing or duplicate project sheet declarations')
sources = [root, *(BASE / path for path in files)]
if not (isinstance(report, dict)
        and report.get('$schema') == 'https://schemas.kicad.org/erc.v1.json'
        and report.get('source') == root.name
        and isinstance(report.get('kicad_version'), str) and report['kicad_version'].strip()
        and isinstance(report.get('included_severities'), list)
        and {'error', 'warning'}.issubset(report['included_severities'])
        and isinstance(report.get('sheets'), list)
        and len(report['sheets']) == len(expected)
        and all(isinstance(sheet, dict) and isinstance(sheet.get('violations'), list)
                for sheet in report['sheets'])
        and {sheet.get('path') for sheet in report['sheets']} == expected):
    raise SystemExit('Invalid or incomplete KiCad ERC report. Run verify.sh again.')
violations = [item for sheet in report['sheets'] for item in sheet['violations']]
summary = {
    'tool': 'KiCad CLI ' + report['kicad_version'] + ' sch erc',
    'errors': sum(item['severity'] == 'error' for item in violations),
    'warnings': sum(item['severity'] == 'warning' for item in violations),
    'violations': len(violations),
    'source_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                      for p in sorted(sources)},
    'scope': 'Electrical-rule connectivity only; not load, thermal or fault qualification.',
}
(BASE / 'erc-summary.json').write_text(json.dumps(summary, indent=2) + '\n')
print(f"ERC: {summary['errors']} errors, {summary['warnings']} warnings")
raise SystemExit(1 if violations else 0)

#!/usr/bin/env python3
"""Summarize the native ERC and bind it to the current source schematics."""
import hashlib
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent
report = json.loads((BASE / 'erc.json').read_text())
violations = [item for sheet in report['sheets'] for item in sheet['violations']]
summary = {
    'tool': 'KiCad CLI ' + report['kicad_version'] + ' sch erc',
    'errors': sum(item['severity'] == 'error' for item in violations),
    'warnings': sum(item['severity'] == 'warning' for item in violations),
    'violations': len(violations),
    'source_sha256': {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                      for p in sorted(BASE.glob('*.kicad_sch'))},
    'scope': 'Electrical-rule connectivity only; not load, thermal or fault qualification.',
}
(BASE / 'erc-summary.json').write_text(json.dumps(summary, indent=2) + '\n')
print(f"ERC: {summary['errors']} errors, {summary['warnings']} warnings")
raise SystemExit(1 if violations else 0)

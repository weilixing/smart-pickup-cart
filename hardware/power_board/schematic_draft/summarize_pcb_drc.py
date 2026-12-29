#!/usr/bin/env python3
"""Report draft DRC honestly; default fails for any outstanding DRC item."""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

BASE = Path(__file__).resolve().parent

def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--placement-only', action='store_true', help='Permit unresolved airwires, explicitly without fabrication approval')
    args = ap.parse_args()
    drc = json.loads((BASE / 'pcb_drc.json').read_text())
    groups = {key: drc.get(key, []) for key in ('violations', 'schematic_parity', 'unconnected_items')}
    result = {
        'status': 'UNROUTED_DRAFT' if groups['unconnected_items'] else 'DRC_REVIEW_ONLY',
        'fabrication_ready': False,
        'scope': 'DRC and schematic parity only; component ratings, thermals, cable clearances, load behavior and chassis remain unqualified.',
        'mode': 'placement-only' if args.placement_only else 'strict',
        'kicad_version': drc.get('kicad_version'),
        'counts': {key: len(items) for key, items in groups.items()},
        'rule_counts': dict(Counter(x['type'] for items in groups.values() for x in items)),
        'source_sha256': {name: hashlib.sha256((BASE / name).read_bytes()).hexdigest() for name in ('pickup_power_draft.kicad_pcb', 'pickup_power_draft.kicad_sch', 'pickup_power_draft.xml')},
        'remaining_work': 'Complete and review routing, return paths, Kelvin sensing, mechanical fit, power/thermal and functional qualification before any manufacturing release.'
    }
    (BASE / 'pcb_drc_summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print(json.dumps({k: v for k, v in result.items() if k != 'source_sha256'}, indent=2))
    failure = bool(groups['violations'] or groups['schematic_parity'] or (groups['unconnected_items'] and not args.placement_only))
    raise SystemExit(1 if failure else 0)

if __name__ == '__main__':
    main()

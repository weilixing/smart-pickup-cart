#!/usr/bin/env bash
# Verify editable source schematics; never regenerate or overwrite them.
set -euo pipefail
POWER_REVIEW_DIR="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
POWER_REVIEW_CLI="${KICAD_CLI:-kicad-cli}"
"$POWER_REVIEW_CLI" sch erc --format json --exit-code-violations \
  -o "$POWER_REVIEW_DIR/erc.json" "$POWER_REVIEW_DIR/pickup_power_draft.kicad_sch"
python3 "$POWER_REVIEW_DIR/summarize_erc.py"
"$POWER_REVIEW_CLI" sch export netlist --format kicadxml \
  -o "$POWER_REVIEW_DIR/pickup_power_draft.xml" "$POWER_REVIEW_DIR/pickup_power_draft.kicad_sch"
# Make the review XML portable before any report records its hash.
python3 - "$POWER_REVIEW_DIR/pickup_power_draft.xml" <<'PYTHON'
from pathlib import Path
import re, sys
netlist = Path(sys.argv[1])
def normalize(match):
    tag, value = match.groups()
    name = re.split(r"[/\\]", value)[-1]
    if tag == 'uri':
        name = ('${KIPRJMOD}/' if name == 'PickupPowerDraft.kicad_sym'
                else '${KICAD9_SYMBOL_DIR}/') + name
    return f"<{tag}>{name}</{tag}>"
netlist.write_text(re.sub(r"<(source|uri)>([^<]+)</\1>", normalize, netlist.read_text()))
PYTHON
"$POWER_REVIEW_CLI" sch export svg \
  -o "$POWER_REVIEW_DIR/svg/" "$POWER_REVIEW_DIR/pickup_power_draft.kicad_sch"
"$POWER_REVIEW_CLI" sch export pdf \
  -o "$POWER_REVIEW_DIR/pickup_power_draft.pdf" "$POWER_REVIEW_DIR/pickup_power_draft.kicad_sch"
python3 "$POWER_REVIEW_DIR/audit_power_topology.py"
python3 "$POWER_REVIEW_DIR/audit_output_protection.py"
python3 "$POWER_REVIEW_DIR/export_review_tables.py"
python3 "$POWER_REVIEW_DIR/calculate_design_bounds.py"
printf '%s\n' 'Review checks passed. Electrical, thermal and fabrication qualification remains open.'

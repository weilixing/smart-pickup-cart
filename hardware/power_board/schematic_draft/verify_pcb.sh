#!/usr/bin/env bash
# Never creates manufacturing files or changes the editable board.
set -euo pipefail
POWER_PCB_DIR="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
POWER_PCB_CLI="${KICAD_CLI:-kicad-cli}"
POWER_PCB_PYTHON="${PCBNEW_PYTHON:-python3}"
if [[ $# -gt 1 || ( $# -eq 1 && $1 != --placement-only ) ]]; then
  printf '%s\n' 'Usage: ./verify_pcb.sh [--placement-only]' >&2
  exit 2
fi
"$POWER_PCB_PYTHON" "$POWER_PCB_DIR/inventory_footprints.py"
"$POWER_PCB_PYTHON" "$POWER_PCB_DIR/export_layout_manifest.py"
"$POWER_PCB_PYTHON" "$POWER_PCB_DIR/audit_pcb_netlist.py"
"$POWER_PCB_PYTHON" "$POWER_PCB_DIR/audit_layout_geometry.py"
"$POWER_PCB_PYTHON" "$POWER_PCB_DIR/audit_main_power_routes.py"
"$POWER_PCB_PYTHON" "$POWER_PCB_DIR/audit_ground_sections.py" "$POWER_PCB_DIR/pickup_power_draft.kicad_pcb"
"$POWER_PCB_PYTHON" "$POWER_PCB_DIR/routing/output_protection/audit_local_routing.py" \
  --board "$POWER_PCB_DIR/pickup_power_draft.kicad_pcb" \
  --output "$POWER_PCB_DIR/routing/output_protection/routing_audit.json"
"$POWER_PCB_CLI" pcb drc --format json --all-track-errors --schematic-parity \
  -o "$POWER_PCB_DIR/pcb_drc.json" "$POWER_PCB_DIR/pickup_power_draft.kicad_pcb"
python3 "$POWER_PCB_DIR/summarize_pcb_drc.py" "$@"
printf '%s\n' 'PCB CAD checks passed. Hardware load, thermal and mechanical qualification remains open.'

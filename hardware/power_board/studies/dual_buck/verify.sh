#!/usr/bin/env bash
set -euo pipefail
study_dir="$(CDPATH= cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
study_cli="${KICAD_CLI:-kicad-cli}"
"$study_cli" sch erc --format json --exit-code-violations -o "$study_dir/erc.json" "$study_dir/dual_buck_study.kicad_sch"
"$study_cli" sch export netlist --format kicadxml -o "$study_dir/dual_buck_study.xml" "$study_dir/dual_buck_study.kicad_sch"
"$study_cli" sch export svg -o "$study_dir/svg/" "$study_dir/dual_buck_study.kicad_sch"
python3 "$study_dir/screen_buck_corners.py"

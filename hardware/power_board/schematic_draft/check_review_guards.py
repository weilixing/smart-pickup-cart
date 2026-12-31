#!/usr/bin/env python3
"""Exercise the R3 review scripts in an isolated copy. No design files are changed."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

BASE = Path(__file__).resolve().parent


class ReviewGuards(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="pickup-r3-")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for pattern in ("*.kicad_sch", "*.py", "pickup_power_draft.*", "erc.json", "pcb_drc.json"):
            for path in BASE.glob(pattern):
                if path.is_file():
                    shutil.copyfile(path, self.root / path.name)
        shutil.copytree(BASE / "libraries", self.root / "libraries")
        self.env = os.environ.copy()
        self.env.pop("PICKUP_SCHEMATIC_DIR", None)
        self.env["KICAD9_FOOTPRINT_DIR"] = str(BASE / "libraries")

    def run_check(self, script, *args, success=True, contains=""):
        interpreter = sys.executable
        if script == "inventory_footprints.py":
            interpreter = self.env.get("PCBNEW_PYTHON", interpreter)
        result = subprocess.run(
            [interpreter, str(self.root / script), *args], env=self.env, cwd=self.root,
            capture_output=True, text=True, timeout=30, check=False,
        )
        log = result.stdout + result.stderr
        self.assertEqual(result.returncode == 0, success, log)
        self.assertIn(contains, log)

    def test_clean_reports_and_footprints(self):
        self.run_check("summarize_erc.py")
        self.run_check("summarize_pcb_drc.py")
        self.run_check("inventory_footprints.py")
        for name in ("erc-summary.json", "pcb_drc_summary.json", "footprint_inventory.json"):
            self.assertEqual(json.loads((self.root / name).read_text()),
                             json.loads((BASE / name).read_text()), name)

    def test_bad_drc_reports(self):
        path = self.root / "pcb_drc.json"
        good = json.loads(path.read_text())
        parity_missing = dict(good)
        parity_missing.pop("schematic_parity")
        for report in ({}, parity_missing, dict(good, violations={}),
                       dict(good, included_severities=["error"]),
                       dict(good, source="different.kicad_pcb")):
            with self.subTest(report=report):
                path.write_text(json.dumps(report))
                self.run_check("summarize_pcb_drc.py", success=False, contains="incomplete KiCad DRC")

    def test_placement_only_does_not_bypass_parity(self):
        path = self.root / "pcb_drc.json"
        drc = json.loads(path.read_text())
        drc["unconnected_items"] = [{"type": "unconnected_items"}]
        path.write_text(json.dumps(drc))
        self.run_check("summarize_pcb_drc.py", success=False, contains="DRC_ITEMS_OPEN")
        self.run_check("summarize_pcb_drc.py", "--placement-only", contains="DRC_ITEMS_OPEN")
        drc["schematic_parity"] = [{"type": "missing_footprint"}]
        path.write_text(json.dumps(drc))
        self.run_check("summarize_pcb_drc.py", "--placement-only",
                       success=False, contains="DRC_ITEMS_OPEN")

    def test_bad_erc_reports(self):
        path = self.root / "erc.json"
        good = json.loads(path.read_text())
        sheets = good["sheets"]
        for report in (dict(good, sheets=[]), dict(good, sheets=sheets[1:]),
                       dict(good, sheets=sheets[:-1] + [sheets[0]]),
                       dict(good, included_severities=["warning"]),
                       dict(good, source="another.kicad_sch")):
            with self.subTest(report=report):
                path.write_text(json.dumps(report))
                self.run_check("summarize_erc.py", success=False, contains="incomplete KiCad ERC")

    def test_missing_sheet(self):
        (self.root / "buck_5V.kicad_sch").rename(self.root / "unrelated.kicad_sch")
        self.run_check("summarize_erc.py", success=False, contains="buck_5V.kicad_sch")

    def test_missing_local_library_even_with_system_fallback(self):
        cap = self.root / "libraries/Capacitor_SMD.pretty/C_1206_3216Metric.kicad_mod"
        cap.rename(cap.with_suffix(".absent"))
        self.run_check("inventory_footprints.py", success=False, contains="Mismatch references:")
        inventory = json.loads((self.root / "footprint_inventory.json").read_text())
        self.assertGreater(inventory["missing_footprints"], 0)
        self.assertIn("assigned_library_file_missing", {p["status"] for p in inventory["parts"]})

    def test_wrong_pad_numbers(self):
        cap = self.root / "libraries/Capacitor_SMD.pretty/C_1206_3216Metric.kicad_mod"
        cap.write_text(cap.read_text().replace('(pad "2"', '(pad "9"'))
        self.run_check("inventory_footprints.py", success=False, contains="Mismatch references:")
        inventory = json.loads((self.root / "footprint_inventory.json").read_text())
        self.assertIn("assigned_pad_number_mismatch", {p["status"] for p in inventory["parts"]})

    def test_missing_mechanical_footprint(self):
        hole = self.root / "libraries/MountingHole.pretty/MountingHole_3.2mm_M3.kicad_mod"
        hole.rename(hole.with_suffix(".absent"))
        self.run_check("inventory_footprints.py", success=False, contains="H1-H4")


if __name__ == "__main__":
    unittest.main(verbosity=2)

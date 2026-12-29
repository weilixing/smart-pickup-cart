#!/usr/bin/env python3
"""Audit the input, buck, relay and direct-feed topology of a KiCad XML export.

Uses only the Python standard library. Defaults to pickup_power_draft.xml next
to this script. A different XML can be supplied as the positional argument;
--output selects the JSON report path. Exit status is 0 for pass, 1 for failed
checks and 2 for an unreadable or invalid export.

This is a connectivity audit, not an electrical simulation or a fabrication
approval. OCP internal behavior, footprints, ratings, thermal performance,
transients and external relay/contact wiring require separate verification.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
import sys
import xml.etree.ElementTree as ET


class Topology:
    def __init__(self, root: ET.Element):
        self.pin_nets: dict[tuple[str, str], str] = {}
        self.net_names: set[str] = set()
        for net in root.findall("./nets/net"):
            name = net.attrib["name"]
            if name in self.net_names:
                raise ValueError(f"Duplicate net name: {name}")
            self.net_names.add(name)
            for node in net.findall("node"):
                pin = node.attrib["ref"], node.attrib["pin"]
                if pin in self.pin_nets:
                    raise ValueError(f"Duplicate component pin in export: {pin}")
                self.pin_nets[pin] = name

    def same(self, *pins: tuple[str, str]) -> None:
        connected = {self.pin_nets[pin] for pin in pins}
        if len(connected) != 1:
            raise ValueError(f"Expected common net for {pins}; found {sorted(connected)}")

    def exact(self, net: str, *pins: tuple[str, str]) -> None:
        for pin in pins:
            actual = self.pin_nets[pin]
            if actual != net:
                raise ValueError(f"{pin}: expected {net}, found {actual}")

    def distinct_rails(self) -> None:
        # Check real pin membership, rather than comparing literal net names.
        rails = {
            "/VSAFE": ("Q1", "2"),
            "/ACT_BUS": ("J303", "2"),
            "/+5V_AUX_RAW": ("L101", "2"),
            "/+5V_RA8": ("J11", "1"),
            "/+6V_SERVO_RAW": ("L201", "2"),
            "/+6V_SERVO": ("J7", "1"),
            "/GND": ("J1", "2"),
        }
        for net, pin in rails.items():
            self.exact(net, pin)
        actual = [self.pin_nets[pin] for pin in rails.values()]
        if len(set(actual)) != len(actual):
            raise ValueError(f"Unexpected short between supply rails: {actual}")


def run_checks(topology: Topology) -> list[dict[str, str]]:
    checks: list[dict[str, str]] = []

    def check(check_id: str, description: str, action) -> None:
        try:
            action()
        except (KeyError, ValueError) as exc:
            checks.append({"id": check_id, "description": description,
                           "status": "fail", "error": str(exc)})
        else:
            checks.append({"id": check_id, "description": description,
                           "status": "pass"})

    same, exact = topology.same, topology.exact
    check("input_source_enable", "Input MOS source and LM74500 EN/SOURCE share VIN",
          lambda: same(("U1", "1"), ("U1", "5"), ("Q1", "3"),
                       ("J2", "2"), ("C1", "1"), ("C2", "2")))
    check("input_gate", "LM74500 GATE drives input MOS gate",
          lambda: same(("U1", "6"), ("Q1", "1")))
    check("input_vcap", "Charge-pump capacitor connects to VCAP; its return is VIN",
          lambda: (same(("U1", "4"), ("C2", "1")),
                   same(("C2", "2"), ("U1", "5"))))
    check("input_series_fuse_switch", "BMS positive passes through F1 and external J2 switch",
          lambda: (same(("J1", "1"), ("F1", "1")),
                   same(("F1", "2"), ("J2", "1"))))
    check("controllers_before_estop", "5V and OrangePi branches receive pre-estop VSAFE",
          lambda: exact("/VSAFE", ("Q1", "2"), ("F101", "1"),
                        ("F402", "1"), ("J303", "1")))
    check("actuators_after_estop", "Motor and servo input branches receive post-relay ACT_BUS",
          lambda: exact("/ACT_BUS", ("J303", "2"), ("F201", "1"), ("F403", "1")))

    for base, rail in ((100, "5V"), (200, "6V")):
        check(f"buck_{rail}_bootstrap_diode",
              f"{rail} bootstrap spans CB-SW; catch diode cathode is SW and anode is GND",
              lambda b=base: (
                  same((f"U{b + 1}", "3"), (f"C{b + 4}", "1")),
                  same((f"C{b + 4}", "2"), (f"U{b + 1}", "1"),
                       (f"D{b + 1}", "1"), (f"L{b + 1}", "1")),
                  exact("/GND", (f"D{b + 1}", "2"))))
        check(f"buck_{rail}_feedback",
              f"{rail} feedback divider and output capacitor connect after the inductor",
              lambda b=base: (
                  same((f"L{b + 1}", "2"), (f"C{b + 5}", "1"),
                       (f"R{b + 1}", "1")),
                  same((f"R{b + 1}", "2"), (f"R{b + 2}", "1"),
                       (f"U{b + 1}", "6")),
                  exact("/GND", (f"R{b + 2}", "2"), (f"C{b + 5}", "2"),
                        (f"U{b + 1}", "4"))))

    check("estop_upstream_of_start_hold", "NC estop port precedes both START and HOLD branches",
          lambda: (same(("F301", "2"), ("J301", "1")),
                   same(("J301", "2"), ("J302", "1"), ("J305", "1"))))
    check("parallel_start_hold", "START and HOLD outputs supply both relay coils",
          lambda: same(("J302", "2"), ("J305", "2"), ("J304", "1"),
                       ("J306", "1"), ("D301", "1"), ("D302", "1")))
    check("coil_ground_and_diodes", "Both coil returns and flyback diode anodes are grounded",
          lambda: exact("/GND", ("J304", "2"), ("J306", "2"),
                        ("D301", "2"), ("D302", "2")))
    check("direct_feed_branch_fuses", "Motor and OrangePi connectors follow their branch fuses",
          lambda: (same(("F402", "2"), ("J4", "1")),
                   same(("F403", "2"), ("J3", "1"))))
    check("all_output_ground_returns", "All four output returns share the BMS P-minus net",
          lambda: exact("/GND", ("J1", "2"), ("J3", "2"), ("J4", "2"),
                        ("J7", "2"), ("J11", "2")))
    check("distinct_supply_rails", "Protected, actuator, raw and delivered rails remain separate",
          topology.distinct_rails)
    return checks


def main() -> int:
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("xml", nargs="?", type=Path,
                        default=here / "pickup_power_draft.xml")
    parser.add_argument("--output", type=Path,
                        default=here / "audit_power_topology.json")
    args = parser.parse_args()
    report = {
        "audit": "power-board input/buck/relay/direct-feed connectivity",
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_xml": str(args.xml.resolve()),
        "scope": ["input_protection", "buck_5V", "buck_6V",
                  "estop_and_actuator_bus", "battery_voltage_branches"],
        "limitations": [
            "Does not verify OCP internal circuitry or behavior.",
            "Does not verify footprints, external relay wiring, ratings, thermal performance or transients.",
            "Passing connectivity checks is not fabrication approval.",
        ],
    }
    try:
        data = args.xml.read_bytes()
        root = ET.fromstring(data)
        if root.tag != "export":
            raise ValueError("Expected a KiCad XML export root")
        topology = Topology(root)
        components = root.findall("./components/comp")
        checks = run_checks(topology)
        failed = sum(item["status"] != "pass" for item in checks)
        report.update({
            "source_sha256": hashlib.sha256(data).hexdigest(),
            "export_date": root.findtext("design/date"),
            "component_count": len(components),
            "net_count": len(topology.net_names),
            "output_fuses": {c.attrib["ref"]: c.findtext("value")
                             for c in components
                             if c.attrib["ref"] in ("F501", "F601")},
            "status": "fail" if failed else "pass",
            "check_count": len(checks),
            "passed": len(checks) - failed,
            "failed": failed,
            "checks": checks,
        })
        exit_code = 1 if failed else 0
    except (OSError, ET.ParseError, KeyError, ValueError) as exc:
        report.update({"status": "error", "error": str(exc)})
        exit_code = 2
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n",
                           encoding="utf-8")
    print(f"{report['status'].upper()}: {report.get('passed', 0)}/"
          f"{report.get('check_count', 0)} topology checks; "
          f"{report.get('component_count', 0)} components; report: {args.output}")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())

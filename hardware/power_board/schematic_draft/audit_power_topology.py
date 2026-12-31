#!/usr/bin/env python3
"""Audit the input, external UBEC ports, relay and direct-feed topology of a KiCad XML export.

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
        self.components = {c.attrib["ref"]: c for c in root.findall("./components/comp")}
        if len(self.components) != len(root.findall("./components/comp")):
            raise ValueError("Duplicate component references in XML")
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

    def only(self, net: str, *pins: tuple[str, str]) -> None:
        self.exact(net, *pins)
        unexpected = {pin for pin, name in self.pin_nets.items() if name == net} - set(pins)
        if unexpected:
            raise ValueError(f"Unexpected pins on {net}: {sorted(unexpected)}")

    def check_fuse(self, ref: str, current: int, footprint: str) -> None:
        c = self.components[ref]
        if c.findtext("footprint") != footprint or c.findtext("value") != f"{current} A PROVISIONAL":
            raise ValueError(f"{ref}: review fuse value and package")

    def check_page(self, name: str, expected: set[str]) -> None:
        actual = {ref for ref, c in self.components.items()
                  if c.find("sheetpath") is not None and c.find("sheetpath").get("names") == name}
        if actual != expected:
            raise ValueError(f"{name}: missing {sorted(expected-actual)}, extra {sorted(actual-expected)}")

    def distinct_rails(self) -> None:
        # Check real pin membership, rather than comparing literal net names.
        rails = {
            "/input_protection/BMS_PPLUS": ("J1", "2"),
            "/input_protection/FUSED_BAT": ("J2", "1"),
            "/input_protection/VIN": ("J2", "2"),
            "/buck_5V/5V_VIN_FUSED": ("J101", "1"),
            "/buck_6V/6V_VIN_FUSED": ("J201", "1"),
            "/VSAFE": ("Q1", "2"),
            "/ACT_BUS": ("J303", "2"),
            "/+5V_AUX_RAW": ("J101", "3"),
            "/+5V_RA8": ("J11", "1"),
            "/+6V_SERVO_RAW": ("J201", "3"),
            "/+6V_SERVO": ("J7", "1"),
            "/GND": ("J1", "1"),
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

    same, exact, only = topology.same, topology.exact, topology.only
    check("r3_input_components", "Input protection page contains the intended devices",
          lambda: topology.check_page("/input_protection/", {"C1", "C2", "F1", "J1", "J2", "Q1", "U1"}))
    check("r3_direct_components", "Direct battery branches each have a fuse and a dedicated outlet",
          lambda: topology.check_page("/battery_voltage_branches/", {"F402", "F403", "J3", "J4"}))
    check("r3_estop_components", "J301 replaces the five two-pin control connectors, J303 remains separate",
          lambda: topology.check_page("/estop_and_actuator_bus/", {"D301", "D302", "F301", "J301", "J303"}))
    blade = "Fuse:FuseHolder_Blade_ATO_Littelfuse_FLR_178.6165"
    nano = "Fuse:Fuse_Littelfuse-NANO2-451_453"
    for ref, amps, fp in [("F1", 20, blade), ("F402", 10, blade), ("F403", 15, blade),
                          ("F101", 5, nano), ("F201", 5, nano), ("F301", 1, nano),
                          ("F501", 3, nano), ("F601", 5, nano)]:
        check(f"fuse_{ref}", f"{ref} has the provisional {amps} A value and specified package",
              lambda r=ref, a=amps, f=fp: topology.check_fuse(r, a, f))
    check("input_source_enable", "Input MOS source and LM74500 EN/SOURCE share VIN",
          lambda: only("/input_protection/VIN", ("U1", "1"), ("U1", "5"), ("Q1", "3"),
                       ("J2", "2"), ("C1", "1"), ("C2", "2")))
    check("input_gate", "LM74500 GATE drives input MOS gate",
          lambda: only("/input_protection/REV_GATE", ("U1", "6"), ("Q1", "1")))
    check("input_vcap", "Charge-pump capacitor connects to VCAP; its return is VIN",
          lambda: (only("/input_protection/VCAP", ("U1", "4"), ("C2", "1")),
                   same(("C2", "2"), ("U1", "5"))))
    check("input_series_fuse_switch", "BMS positive passes through F1 and external J2 switch",
          lambda: (only("/input_protection/BMS_PPLUS", ("J1", "2"), ("F1", "1")),
                   only("/input_protection/FUSED_BAT", ("F1", "2"), ("J2", "1"))))
    check("controllers_before_estop", "5V and OrangePi branches receive pre-estop VSAFE",
          lambda: only("/VSAFE", ("Q1", "2"), ("F101", "1"),
                        ("F402", "1"), ("J303", "1")))
    check("actuators_after_estop", "Motor and servo input branches receive post-relay ACT_BUS",
          lambda: only("/ACT_BUS", ("J303", "2"), ("F201", "1"), ("F403", "1")))

    check("input_common_return", "Controller and decoupling capacitor return to BMS P-minus",
          lambda: exact("/GND", ("C1", "2"), ("U1", "2")))
    for base, rail, raw in ((100, "5V", "/+5V_AUX_RAW"), (200, "6V", "/+6V_SERVO_RAW")):
        page = f"/buck_{rail}/"
        supply = f"{page}{rail}_VIN_FUSED"
        j, fuse = f"J{base+1}", f"F{base+1}"
        cin, cout = f"C{base+1}", f"C{base+5}"
        t1, t2, t3 = (f"TP{base+i}" for i in (1, 2, 3))
        check(f"ubec_{rail}_components", f"{rail}: external module port, fuse, two bulk capacitors and three test pads",
              lambda: topology.check_page(page, {j, fuse, cin, cout, t1, t2, t3}))
        check(f"ubec_{rail}_input", f"{j}.1 feeds the external module from its fused 3S rail",
              lambda: only(supply, (j, "1"), (fuse, "2"), (cin, "1"), (t1, "1")))
        check(f"ubec_{rail}_returns", f"{j}.2 and .4 return to board GND with both capacitors and ground test pad",
              lambda: exact("/GND", (j, "2"), (j, "4"), (cin, "2"), (cout, "2"), (t3, "1")))
        control = [("F301", "1")] if base == 100 else []
        check(f"ubec_{rail}_raw", f"{j}.3 returns {rail} to its own protection circuit. Only 5V feeds F301.",
              lambda: only(raw, (j, "3"), (cout, "1"), (t2, "1"), (f"U{base+401}", "6"),
                           (f"R{base+401}", "1"), (f"R{base+404}", "1"), (f"C{base+401}", "1"), *control))

    ctrl = "/estop_and_actuator_bus/"
    check("estop_upstream_of_start_hold", "J301.1/6 is the NC stop before the parallel START and HOLD contacts",
          lambda: (only(ctrl+"CTRL_FUSED", ("F301", "2"), ("J301", "1")),
                   only(ctrl+"E_STOP_OK", ("J301", "6"), ("J301", "2"), ("J301", "3"))))
    check("parallel_start_hold", "START and HOLD outputs supply both relay coils and clamp cathodes",
          lambda: only(ctrl+"RUN_COIL", ("J301", "7"), ("J301", "8"), ("J301", "4"),
                       ("J301", "5"), ("D301", "1"), ("D302", "1")))
    check("coil_ground_and_diodes", "Both coil returns and flyback diode anodes are grounded",
          lambda: exact("/GND", ("J301", "9"), ("J301", "10"), ("D301", "2"), ("D302", "2")))
    check("direct_feed_branch_fuses", "Motor and OrangePi connectors follow their branch fuses",
          lambda: (only("/battery_voltage_branches/PI_3S", ("F402", "2"), ("J4", "1")),
                   only("/battery_voltage_branches/MOTOR_3S", ("F403", "2"), ("J3", "1"))))
    check("all_output_ground_returns", "All four output returns share the BMS P-minus net",
          lambda: exact("/GND", ("J1", "1"), ("J3", "2"), ("J4", "2"),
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
        "audit": "power-board input/external-UBEC/relay/direct-feed connectivity",
        "checked_at_utc": datetime.now(timezone.utc).isoformat(),
        "source_xml": args.xml.name,
        "scope": ["input_protection", "buck_5V", "buck_6V",
                  "estop_and_actuator_bus", "battery_voltage_branches"],
        "limitations": [
            "Does not verify the external UBECs, jumper settings, wiring, OCP internals or behavior.",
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

#!/usr/bin/env python3
"""Audit the two draft LTC4210 protection pages in a real KiCad XML netlist.

This checks topology and explicit component selections only. It does not
validate load capability, physical layout, component SOA or production safety.
"""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import xml.etree.ElementTree as ET


def audit(netlist: Path) -> dict:
    root = ET.parse(netlist).getroot()
    errors = []
    checks = []

    def require(ok, description):
        (checks if ok else errors).append(description)

    components = {c.get("ref"): c for c in root.findall("./components/comp")}
    nets = {
        n.get("name"): {(p.get("ref"), p.get("pin")) for p in n.findall("node")}
        for n in root.findall("./nets/net")
    }
    pin_nets = {}
    for name, pins in nets.items():
        for pin in pins:
            pin_nets.setdefault(pin, set()).add(name)
    libparts = {p.get("part"): p for p in root.findall("./libparts/libpart")}

    for part, expected in [
        ("LTC4210-2IS6", {"1": "TIMER", "2": "GND", "3": "ON", "4": "GATE", "5": "SENSE", "6": "VCC"}),
        ("Q_NMOS_GDS", {"1": "G", "2": "D", "3": "S"}),
    ]:
        actual = {p.get("num"): p.get("name") for p in libparts.get(part, ET.Element("missing")).findall("./pins/pin")}
        require(actual == expected, f"{part}: physical pin numbering matches reviewed datasheet mapping")

    require(len(nets) == len(root.findall("./nets/net")), "Each XML net name is unique")
    require(len(components) == len(root.findall("./components/comp")), "Each XML reference is unique")
    for net in root.findall("./nets/net"):
        require(len(nets[net.get("name")]) == len(net.findall("node")), f"{net.get('name')}: no duplicate pins")
    for base, load, raw, out, header in [
        (500, "RA8", "/+5V_AUX_RAW", "/+5V_RA8", "J11"),
        (600, "SERVO", "/+6V_SERVO_RAW", "/+6V_SERVO", "J7"),
    ]:
        def ref(kind, offset):
            return f"{kind}{base + offset}"

        u, q = ref("U", 1), ref("Q", 1)
        page = f"/protection_{load.lower()}/"
        local = page + load + "_"
        pre_fuse = page + out.lstrip("/") + "_PRE_FUSE"
        expected_nets = {
            raw: {(u, "6"), (ref("R", 1), "1"), (ref("R", 4), "1"), (ref("C", 1), "1")},
            "/GND": {(u, "2"), (ref("C", 1), "2"), (ref("C", 2), "2"), (ref("C", 3), "2"), (ref("C", 4), "2"), (ref("R", 5), "2"), (ref("SW", 1), "2"), (header, "2"), (ref("TP", 2), "1")},
            local + "SENSE": {(u, "5"), (ref("R", 1), "2"), (q, "2")},
            local + "GATE_DRIVE": {(u, "4"), (ref("R", 2), "1"), (ref("R", 3), "1")},
            local + "GATE": {(q, "1"), (ref("R", 2), "2")},
            local + "COMP": {(ref("R", 3), "2"), (ref("C", 3), "1")},
            local + "TIMER": {(u, "1"), (ref("C", 2), "1")},
            local + "ON": {(u, "3"), (ref("R", 4), "2"), (ref("R", 5), "1"), (ref("SW", 1), "1")},
            pre_fuse: {(q, "3"), (ref("C", 4), "1"), (ref("F", 1), "1")},
            out: {(ref("F", 1), "2"), (header, "1"), (ref("TP", 1), "1")},
        }
        expected_refs = {p[0] for pins in expected_nets.values() for p in pins}
        actual_refs = {r for r, c in components.items() if c.find("sheetpath").get("names") == page}
        require(actual_refs == expected_refs, f"{load}: exactly the reviewed protection-page components")
        for name, expected in expected_nets.items():
            actual = nets.get(name, set())
            require(expected <= actual, f"{load}: required pins connect on {name}")
            if name not in (raw, "/GND"):
                require(actual == expected, f"{load}: no unexpected pins on {name}")
            for pin in sorted(expected):
                require(pin_nets.get(pin) == {name}, f"{pin[0]}.{pin[1]}: assigned to only the intended net")

        module = 101 if base == 500 else 201
        expected_raw = expected_nets[raw] | {(f"J{module}", "3"), (f"C{module+4}", "1"), (f"TP{module+1}", "1")}
        if base == 500:
            expected_raw.add(("F301", "1"))
        require(nets.get(raw, set()) == expected_raw, f"{load}: exact UBEC raw supply and protection circuit membership")
        require(pin_nets.get((f"J{module}", "3")) == {raw}, f"{load}: the correct external module output feeds the shunt")
        values = {
            u: "LTC4210-2IS6#TRMPBF",
            q: "CSD18536KCS CANDIDATE",
            ref("R", 1): "14 mOhm / 1% / >=1 W CANDIDATE",
            ref("R", 2): "100 Ohm GATE",
            ref("R", 3): "100 Ohm COMP",
            ref("R", 4): "20.0 k / 1%",
            ref("R", 5): "10.0 k / 1%",
            ref("C", 1): "100 nF / 50 V X7R",
            ref("C", 2): "47 nF / 5% / 50 V C0G",
            ref("C", 3): "10 nF / 50 V C0G CANDIDATE",
            ref("C", 4): "22 uF / 50 V CANDIDATE",
            ref("SW", 1): "MANUAL RESET (NO)",
            ref("F", 1): ("3 A PROVISIONAL" if base == 500 else "5 A PROVISIONAL"),
        }
        for component, value in values.items():
            require(component in components and components[component].findtext("value") == value, f"{component}: reviewed value {value}")
        for component, footprint in [
            (u, "Package_TO_SOT_SMD:TSOT-23-6_HandSoldering"),
            (q, "PickupPowerDraft:CSD18536KCS_TO2203_Drill1p2"),
            (ref("R", 1), "Resistor_SMD:R_2512_6332Metric"),
            (ref("F", 1), "Fuse:Fuse_Littelfuse-NANO2-451_453"),
            (header, "Connector_Molex:Molex_Mini-Fit_Jr_5566-02A_2x01_P4.20mm_Vertical" if base == 500
             else "Connector_JST:JST_VH_B2P-VH_1x02_P3.96mm_Vertical"),
        ]:
            require(component in components and components[component].findtext("footprint") == footprint, f"{component}: candidate footprint matches selected package")

    require(pin_nets.get(("J11", "1")) != pin_nets.get(("J7", "1")), "RA8 and servo final outputs are separate nets")
    require(pin_nets.get(("U501", "6")) != pin_nets.get(("U601", "6")), "5 V and 6 V raw supplies are separate nets")
    return {
        "status": "PASS" if not errors else "FAIL",
        "scope": "Electrical connectivity, symbol pin numbering, declared component values and candidate footprint names only",
        "netlist": netlist.name,
        "netlist_sha256": hashlib.sha256(netlist.read_bytes()).hexdigest(),
        "netlist_date": root.findtext("./design/date"),
        "netlist_tool": root.findtext("./design/tool"),
        "component_count_all_pages": len(components),
        "passed_check_count": len(checks),
        "errors": errors,
        "passed_checks": checks,
        "limitations": [
            "This audit does not rerun ERC; use the real KiCad ERC command separately.",
            "The single MOSFET does not block output-to-input backfeed.",
            "Fault latch memory is not retained across loss of supply.",
            "Current-limit and timing tolerances are calculated separately; 6 V behavior, hot SOA, startup and current-limit stability need bench validation.",
            "F501 3 A and F601 5 A are provisional; continuous-load fuse derating, voltage drop and interruption rating remain unverified.",
            "Kelvin sense routing, effective output capacitance, footprints and actual board thermal/clearance requirements need physical-layout review.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    base = Path(__file__).resolve().parent
    parser.add_argument("--netlist", type=Path, default=base / "pickup_power_draft.xml")
    parser.add_argument("--output", type=Path, default=base / "output_protection_audit.json")
    args = parser.parse_args()
    report = audit(args.netlist)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(f"{report['status']}: {report['passed_check_count']} passed checks, {len(report['errors'])} errors; {args.output}")
    if report["errors"]:
        print("\n".join(report["errors"]), file=sys.stderr)
    return int(bool(report["errors"]))


if __name__ == "__main__":
    raise SystemExit(main())

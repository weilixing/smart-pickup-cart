#!/usr/bin/env python3
"""Independently compare the draft PCB's pad assignments with KiCad XML.

Run with KiCad's Python environment (pcbnew). By default the board and XML are
beside this script, named pickup_power_draft.kicad_pcb / pickup_power_draft.xml.
During development, pass --board and --netlist explicitly. A successful audit
establishes matching pad assignments, not routed connectivity or fabrication
readiness. This script never writes the board.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
import math
from pathlib import Path
import re
import sys
import xml.etree.ElementTree as ET

try:
    import pcbnew
except ImportError:
    raise SystemExit("pcbnew is required; run with KiCad's Python environment or its pcbnew-python launcher")


MECHANICAL_REFS = {"H1", "H2", "H3", "H4"}
NON_PURCHASING_TESTPOINT_REFS = {
    "TP101", "TP102", "TP103", "TP201", "TP202", "TP203",
    "TP501", "TP502", "TP601", "TP602",
}
WIRE_PORTS = {"J2", "J303", "J101", "J201"}
PCB_ONLY_PADS = NON_PURCHASING_TESTPOINT_REFS | WIRE_PORTS
CONNECTOR_PACKAGES = {
    "J3": "Connector_Molex:Molex_Mega-Fit_76829-0002_2x01_P5.70mm_Vertical",
    "J4": "PickupPowerDraft:XT30UPB-F_Pin1Positive",
    "J7": "Connector_JST:JST_VH_B2P-VH_1x02_P3.96mm_Vertical",
    "J11": "Connector_Molex:Molex_Mini-Fit_Jr_5566-02A_2x01_P4.20mm_Vertical",
    "J301": "Connector_Molex:Molex_Micro-Fit_3.0_43045-1012_2x05_P3.00mm_Vertical",
}
CTRL_PATH = "/estop_and_actuator_bus/"
CONNECTOR_NETS = {
    "J2": ["/input_protection/FUSED_BAT", "/input_protection/VIN"],
    "J3": ["/battery_voltage_branches/MOTOR_3S", "/GND"],
    "J4": ["/battery_voltage_branches/PI_3S", "/GND"],
    "J7": ["/+6V_SERVO", "/GND"],
    "J11": ["/+5V_RA8", "/GND"],
    "J101": ["/buck_5V/5V_VIN_FUSED", "/GND", "/+5V_AUX_RAW", "/GND"],
    "J201": ["/buck_6V/6V_VIN_FUSED", "/GND", "/+6V_SERVO_RAW", "/GND"],
    "J301": [CTRL_PATH + n for n in ("CTRL_FUSED", "E_STOP_OK", "E_STOP_OK", "RUN_COIL",
                                      "RUN_COIL", "E_STOP_OK", "RUN_COIL", "RUN_COIL")] + ["/GND", "/GND"],
    "J303": ["/VSAFE", "/ACT_BUS"],
}
CAPACITOR_POSITIVE_NETS = {
    "C101": "/buck_5V/5V_VIN_FUSED",
    "C201": "/buck_6V/6V_VIN_FUSED",
    "C105": "/+5V_AUX_RAW", "C205": "/+6V_SERVO_RAW",
    "C504": "/protection_ra8/+5V_RA8_PRE_FUSE",
    "C604": "/protection_servo/+6V_SERVO_PRE_FUSE",
}
CUSTOM_PACKAGES = {
    "PickupPowerDraft:WirePair_2p5mm2_P7p2_CableTie": {
        "refs": {"J2", "J303"}, "drill_mm": 3.0, "size_mm": [5.0, 5.0],
        "positions_mm": {"1": [0, 0], "2": [7.2, 0]},
    },
    "PickupPowerDraft:UBEC_Wire_4": {
        "refs": {"J101", "J201"}, "drill_mm": 1.8, "size_mm": [3.3, 3.3],
        "positions_mm": {"1": [0, 0], "2": [-5, 0], "3": [0, 6], "4": [-5, 6]},
    },
    "PickupPowerDraft:XT30UPB-F_Pin1Positive": {
        "refs": {"J4"}, "drill_mm": 1.8, "size_mm": [3.0, 3.0],
        "positions_mm": {"1": [0, 0], "2": [-5, 0]},
    },
    "PickupPowerDraft:CSD18536KCS_TO2203_Drill1p2": {
        "refs": {"Q1", "Q501", "Q601"}, "drill_mm": 1.2, "size_mm": [1.905, 2.0],
        "positions_mm": {"1": [0, 0], "2": [2.54, 0], "3": [5.08, 0]},
    },
}


def mm_xy(vector):
    return [pcbnew.ToMM(vector.x), pcbnew.ToMM(vector.y)]


def close_pair(actual, expected, tolerance=0.00001):
    return all(abs(a - b) <= tolerance for a, b in zip(actual, expected))


def audit(board_path, xml_path, expected_components=62, schematic_path=None):
    xml_bytes = xml_path.read_bytes()
    board_bytes = board_path.read_bytes()
    root = ET.fromstring(xml_bytes)
    board = pcbnew.LoadBoard(str(board_path))
    errors, passed = [], []

    def require(ok, description):
        (passed if ok else errors).append(description)

    schematic_path = schematic_path or xml_path.with_suffix(".kicad_sch")
    schematic_text = schematic_path.read_text() if schematic_path.exists() else ""
    root_match = re.search(r'\(uuid\s+"?([0-9a-fA-F-]{36})"?\)', schematic_text)
    require(root_match is not None, "Native root schematic UUID is available for PCB association checks")
    root_uuid = root_match.group(1) if root_match else None

    xml_components = root.findall("./components/comp")
    components = {c.get("ref"): c for c in xml_components}
    require(len(components) == len(xml_components), "XML component references are unique")
    require(len(components) == expected_components, f"XML contains exactly {expected_components} circuit components")
    libpins = {
        (p.get("lib"), p.get("part")): {x.get("num") for x in p.findall("./pins/pin")}
        for p in root.findall("./libparts/libpart")
    }
    xml_pin_nets = defaultdict(set)
    for net in root.findall("./nets/net"):
        for node in net.findall("node"):
            xml_pin_nets[(node.get("ref"), node.get("pin"))].add(net.get("name"))

    require(len(root.findall("./nets/net")) == 36 and len({n.attrib["name"] for n in root.findall("./nets/net")}) == 36,
            "R3 XML contains 36 distinct named nets, including intentionally unconnected device pins")
    require({c.get("ref") for c in xml_components if c.find("property[@name='exclude_from_bom']") is not None} == PCB_ONLY_PADS,
            "XML excludes precisely ten test pads and four wire termination groups from purchasing")
    require({ref for ref in components if ref.startswith("J")} == set(CONNECTOR_NETS) | {"J1"},
            "Only R3 connector references exist; five separate stop-control headers are not present")
    outline = pcbnew.SHAPE_POLY_SET()
    require(board.GetBoardPolygonOutlines(outline) and outline.OutlineCount() == 1,
            "Board has one closed exterior profile")
    if outline.OutlineCount() == 1:
        bounds = outline.BBox()
        require(close_pair(mm_xy(bounds.GetPosition()), [50, 50]) and close_pair(mm_xy(bounds.GetSize()), [99, 99]),
                "External profile occupies 99 x 99 mm from (50, 50)")
    require(board.GetCopperLayerCount() == 2, "Two-layer layout")
    board_footprints = list(board.GetFootprints())
    require(all(fp.GetLayer() == pcbnew.F_Cu and not fp.IsFlipped() for fp in board_footprints),
            "All R3 parts are on the front side")
    ref_counts = Counter(fp.GetReference() for fp in board_footprints)
    duplicates = sorted(ref for ref, count in ref_counts.items() if count != 1)
    require(not duplicates, "PCB references are unique: " + (", ".join(duplicates) or "no duplicates"))
    footprints = {fp.GetReference(): fp for fp in board_footprints}
    xml_refs = set(components)
    pcb_refs = set(footprints)
    missing = sorted(xml_refs - pcb_refs)
    extra = sorted(pcb_refs - xml_refs - MECHANICAL_REFS)
    require(not missing, "All XML circuit components are placed: " + (", ".join(missing) or "complete"))
    require(not extra, "No unexpected PCB-only components: " + (", ".join(extra) or "none"))
    require(pcb_refs - xml_refs == MECHANICAL_REFS, "Exactly H1-H4 are board-only mechanical footprints")
    require(len(board_footprints) == expected_components + 4, f"PCB contains exactly {expected_components} circuit footprints and 4 mechanical holes")

    electrical_pads = defaultdict(list)
    pad_records = []
    bom_records = []
    for ref in sorted(xml_refs & pcb_refs):
        comp, fp = components[ref], footprints[ref]
        src = comp.find("libsource")
        expected_pins = libpins.get((src.get("lib"), src.get("part")), set())
        require(bool(expected_pins), f"{ref}: XML symbol pin set is present")
        pads = list(fp.Pads())
        actual_pins = {pad.GetNumber() for pad in pads if pad.GetNumber()}
        require(actual_pins == expected_pins, f"{ref}: numbered PCB pad set equals symbol pin set ({sorted(expected_pins)})")
        require(fp.GetFPIDAsString() == comp.findtext("footprint"), f"{ref}: footprint ID equals XML assignment")
        require(fp.GetValue() == comp.findtext("value"), f"{ref}: value equals XML value")
        # KiCad XML represents this flag by presence of an empty property,
        # not by a boolean text value. The PCB footprint stores a separate flag.
        xml_excluded_from_bom = any(prop.get("name") == "exclude_from_bom" for prop in comp.findall("property"))
        pcb_excluded_from_bom = bool(fp.IsExcludedFromBOM())
        require(xml_excluded_from_bom == pcb_excluded_from_bom, f"{ref}: XML and PCB exclude_from_bom attributes agree")
        require(xml_excluded_from_bom == (ref in PCB_ONLY_PADS),
                f"{ref}: only bare test pads and four direct-wire ports are excluded from the circuit purchasing BOM")
        bom_records.append({"reference": ref, "xml_excluded_from_bom": xml_excluded_from_bom,
                            "pcb_excluded_from_bom": pcb_excluded_from_bom,
                            "included_in_purchasing_bom": not xml_excluded_from_bom})
        if root_uuid is not None:
            expected_path = "/" + root_uuid + comp.find("sheetpath").get("tstamps") + comp.findtext("tstamps")
            require(fp.GetPath().AsString() == expected_path, f"{ref}: hierarchical UUID path matches native schematic and XML")
        anchor_positions = []
        slot_positions = []
        for pad in pads:
            num = pad.GetNumber()
            if not num:
                if ref == "J1" and fp.GetFPIDAsString() == "Connector_AMASS:AMASS_XT60PW-M_1x02_P7.20mm_Horizontal":
                    # The official XT60PW-M footprint has two unnumbered plated
                    # retaining slots. They are not electrical connector pins.
                    require(pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH and pad.GetNetCode() == 0,
                            "J1: unnumbered retaining slot is plated and has no assigned electrical net")
                    require(close_pair(mm_xy(pad.GetDrillSize()), [.6, 1.7]) and close_pair(mm_xy(pad.GetSize()), [.9, 2.0]),
                            "J1: retaining-slot drill and copper size match reviewed KiCad footprint")
                    anchor_positions.append(mm_xy(pad.GetFPRelativePosition()))
                else:
                    require(pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH and pad.GetNetCode() == 0,
                            f"{ref}: unnumbered pad is a non-electrical NPTH mounting feature")
                    if ref in {"J2", "J303"}:
                        slot_positions.append(mm_xy(pad.GetFPRelativePosition()))
                        require(close_pair(mm_xy(pad.GetDrillSize()), [1.6, 3.6]) and
                                pad.GetDrillShape() == pcbnew.PAD_DRILL_SHAPE_OBLONG,
                                f"{ref}: oblong 1.6 x 3.6 mm NPTH lacing slot")
                continue
            electrical_pads[(ref, num)].append(pad)
            expected_nets = xml_pin_nets.get((ref, num), set())
            require(len(expected_nets) == 1, f"{ref}.{num}: XML pin has exactly one net, including intentional unconnected nets")
            require(expected_nets == {pad.GetNetname()}, f"{ref}.{num}: PCB net equals XML net ({sorted(expected_nets)})")
            pad_records.append({"reference": ref, "pad": num, "net": pad.GetNetname(),
                                "position_mm": mm_xy(pad.GetPosition()), "drill_mm": mm_xy(pad.GetDrillSize())})
        if ref in {"J2", "J303"}:
            require(len(slot_positions) == 2 and all(close_pair(a, b) for a, b in
                    zip(sorted(slot_positions), [[-2.8, -6.5], [10.0, -6.5]])),
                    f"{ref}: correct pair of unplated wire-retention slots")
        if ref == "J1":
            require(len(anchor_positions) == 2 and all(close_pair(a, b) for a, b in zip(sorted(anchor_positions), [[-3.15, -6.0], [10.35, -6.0]])),
                    "J1: exactly two official retaining slots at reviewed local coordinates")

    for ref in sorted(MECHANICAL_REFS & pcb_refs):
        fp = footprints[ref]
        require(fp.GetFPIDAsString() == "MountingHole:MountingHole_3.2mm_M3", f"{ref}: provisional M3 mounting-hole footprint")
        pads = list(fp.Pads())
        require(len(pads) == 1, f"{ref}: one mechanical mounting hole")
        for pad in pads:
            require(pad.GetAttribute() == pcbnew.PAD_ATTRIB_NPTH and pad.GetNetCode() == 0,
                    f"{ref}: mounting hole is NPTH with no electrical net")
            require(close_pair(mm_xy(pad.GetDrillSize()), [3.2, 3.2]), f"{ref}: mounting-hole diameter is 3.2 mm")

    centers = sorted(mm_xy(footprints[ref].GetPosition()) for ref in MECHANICAL_REFS & pcb_refs)
    expected_centers = [[x, y] for x in (54.5, 144.5) for y in (54.5, 144.5)]
    require(len(centers) == 4 and all(close_pair(a, b) for a, b in zip(centers, expected_centers)),
            "Four M3 holes are 4.5 mm from adjacent board edges on the 90 mm square pattern")

    def require_pin_net(ref, pin, expected):
        require(xml_pin_nets.get((ref, pin)) == {expected}, f"{ref}.{pin}: independent expected XML polarity net {expected}")
        pads = electrical_pads.get((ref, pin), [])
        require(bool(pads) and all(p.GetNetname() == expected for p in pads), f"{ref}.{pin}: independent expected PCB polarity net {expected}")

    for ref, positive in CAPACITOR_POSITIVE_NETS.items():
        comp = components.get(ref)
        require(comp is not None and comp.find("libsource").get("part") == "C_Polarized", f"{ref}: polarized capacitor symbol")
        require_pin_net(ref, "1", positive)
        require_pin_net(ref, "2", "/GND")
    require_pin_net("J1", "1", "/GND")
    require_pin_net("J1", "2", "/input_protection/BMS_PPLUS")
    require("J1" in footprints and footprints["J1"].GetFPIDAsString() == "Connector_AMASS:AMASS_XT60PW-M_1x02_P7.20mm_Horizontal",
            "J1: reviewed XT60PW-M footprint, pin 1 negative / pin 2 positive")

    for ref, expected_nets in CONNECTOR_NETS.items():
        for pin, expected in enumerate(expected_nets, start=1):
            require_pin_net(ref, str(pin), expected)
    for ref, expected in CONNECTOR_PACKAGES.items():
        require(ref in footprints and footprints[ref].GetFPIDAsString() == expected,
                f"{ref}: distinct reviewed connector footprint {expected}")
    for ref in ("F101", "F201", "F301", "F501", "F601"):
        require(ref in footprints and footprints[ref].GetFPIDAsString() == "Fuse:Fuse_Littelfuse-NANO2-451_453",
                f"{ref}: reviewed NANO2 package")
    for fpid, expected in CUSTOM_PACKAGES.items():
        for ref in sorted(expected["refs"]):
            fp = footprints.get(ref)
            require(fp is not None and fp.GetFPIDAsString() == fpid, f"{ref}: reviewed project-specific footprint ID")
            if fp is None:
                continue
            require(Counter(p.GetNumber() for p in fp.Pads() if p.GetNumber()) == Counter(expected["positions_mm"].keys()),
                    f"{ref}: one plated hole per numbered location")
            for pad in fp.Pads():
                num = pad.GetNumber()
                if not num:
                    continue
                require(pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH, f"{ref}.{num}: plated through-hole pad")
                require(close_pair(mm_xy(pad.GetDrillSize()), [expected["drill_mm"]] * 2), f"{ref}.{num}: reviewed nominal drill {expected['drill_mm']} mm")
                require(close_pair(mm_xy(pad.GetSize()), expected["size_mm"]), f"{ref}.{num}: original copper pad size retained")
                require(num in expected["positions_mm"] and close_pair(mm_xy(pad.GetFPRelativePosition()), expected["positions_mm"][num]),
                        f"{ref}.{num}: original local pad position retained")

    # These are straight-line pad separations, not copper paths or validated loop lengths.
    def pad_distance(a, b):
        pa, pb = electrical_pads.get(a), electrical_pads.get(b)
        if not pa or not pb:
            return None
        x, y = mm_xy(pa[0].GetPosition()), mm_xy(pb[0].GetPosition())
        return round(math.dist(x, y), 4)

    ubec_distances = {}
    for base in (100, 200):
        j = f"J{base+1}"
        cin, cout = f"C{base+1}", f"C{base+5}"
        pairs = {"fuse_to_module_input": ((f"F{base+1}", "2"), (j, "1")),
                 "input_to_CIN_positive": ((j, "1"), (cin, "1")),
                 "input_GND_to_CIN_negative": ((j, "2"), (cin, "2")),
                 "raw_to_COUT_positive": ((j, "3"), (cout, "1")),
                 "output_GND_to_COUT_negative": ((j, "4"), (cout, "2")),
                 "raw_to_OCP_shunt": ((j, "3"), (f"R{base+401}", "1"))}
        ubec_distances[j] = {name: {"pads": [".".join(a), ".".join(b)], "straight_line_mm": pad_distance(a, b)}
                             for name, (a, b) in pairs.items()}

    tracks = list(board.GetTracks())
    vias = sum(isinstance(track, pcbnew.PCB_VIA) for track in tracks)
    board.BuildConnectivity()
    connectivity = board.GetConnectivity()
    connectivity.RecalculateRatsnest()
    unconnected = int(connectivity.GetUnconnectedCount(False))
    routing = {
        "track_segment_count": len(tracks) - vias,
        "via_count": vias,
        "zone_count": len(list(board.Zones())),
        "unconnected_airwire_count": unconnected,
        "status": "UNROUTED" if not tracks and not list(board.Zones()) else "INCOMPLETE_ROUTING" if unconnected else "ROUTING_NOT_VALIDATED",
        "interpretation": "Matching net labels on pads do not connect those pads. This audit does not validate copper paths, shorts, clearances, current capacity or thermals.",
    }
    require(board_path.read_bytes() == board_bytes, "PCB file remained unchanged while audited")
    require(xml_path.read_bytes() == xml_bytes, "XML file remained unchanged while audited")
    require(schematic_path.exists() and schematic_path.read_text() == schematic_text, "Root schematic remained unchanged while audited")
    return {
        "status": "PAD_NET_ASSIGNMENTS_MATCH" if not errors else "FAIL",
        "release_status": "NOT_FOR_FABRICATION",
        "scope": "XML component/pad/net parity, pad polarity, connector and custom-hole geometry, board extents and assembly side",
        "board_file": board_path.name, "board_sha256": hashlib.sha256(board_bytes).hexdigest(),
        "xml_file": xml_path.name, "xml_sha256": hashlib.sha256(xml_bytes).hexdigest(),
        "schematic_file": schematic_path.name,
        "schematic_sha256": hashlib.sha256(schematic_text.encode()).hexdigest() if schematic_text else None,
        "xml_export_date": root.findtext("./design/date"), "kicad_version": pcbnew.GetBuildVersion(),
        "counts": {"xml_components": len(components), "pcb_electrical_footprints": len(pcb_refs & xml_refs),
                   "pcb_mechanical_footprints": len(pcb_refs & MECHANICAL_REFS), "pcb_all_footprints": len(board_footprints),
                   "electrical_pad_instances": len(pad_records), "passed_checks": len(passed), "failed_checks": len(errors)},
        "missing_components": missing, "unexpected_components": extra, "duplicate_references": duplicates,
        "errors": errors, "passed_checks": passed, "routing": routing,
        "ubec_pad_straight_line_distances_mm": ubec_distances,
        "backside_components": sorted(fp.GetReference() for fp in board_footprints if fp.IsFlipped()),
        "pad_assignments": pad_records,
        "bom_attribute_parity": {
            "scope": f"All {expected_components} circuit components; H1-H4 are separately checked board-only mechanical holes.",
            "xml_excluded_references": sorted(item["reference"] for item in bom_records if item["xml_excluded_from_bom"]),
            "pcb_excluded_references": sorted(item["reference"] for item in bom_records if item["pcb_excluded_from_bom"]),
            "components": bom_records,
        },
        "remaining_reviews": [
            "Board outline, mounting holes, enclosure and connector access are provisional.",
            "Actual copper routes and placement loops, hot-component clearances, heatsinks and temperature rise require separate review.",
            "Nominal custom drills do not establish guaranteed finished plated-hole tolerances.",
            "No DRC, fabrication release or closed-loop functional qualification is claimed by this report.",
        ],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    base = Path(__file__).resolve().parent
    parser.add_argument("--board", type=Path, default=base / "pickup_power_draft.kicad_pcb")
    parser.add_argument("--netlist", type=Path, default=base / "pickup_power_draft.xml")
    parser.add_argument("--schematic", type=Path, help="Native root schematic; defaults to the XML basename with .kicad_sch")
    parser.add_argument("--output", type=Path, default=base / "pcb_netlist_audit.json")
    parser.add_argument("--expected-components", type=int, default=62)
    args = parser.parse_args()
    report = audit(args.board, args.netlist, args.expected_components, args.schematic)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(f"{report['status']}: {report['counts']['passed_checks']} checks passed, {len(report['errors'])} failed; routing={report['routing']['status']}, airwires={report['routing']['unconnected_airwire_count']}")
    print(args.output)
    for error in report["errors"][:15]:
        print(error, file=sys.stderr)
    return int(bool(report["errors"]))


if __name__ == "__main__":
    raise SystemExit(main())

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
CAPACITOR_POSITIVE_NETS = {
    "C101": "/buck_5V/5V_VIN_FUSED", "C102": "/buck_5V/5V_VIN_FUSED",
    "C201": "/buck_6V/6V_VIN_FUSED", "C202": "/buck_6V/6V_VIN_FUSED",
    "C105": "/+5V_AUX_RAW", "C205": "/+6V_SERVO_RAW",
    "C504": "/protection_ra8/+5V_RA8_PRE_FUSE",
    "C604": "/protection_servo/+6V_SERVO_PRE_FUSE",
}
CUSTOM_PACKAGES = {
    "PickupPowerDraft:LM2678_NDZ_TO2207_Drill1p2": {
        "refs": {"U101", "U201"}, "drill_mm": 1.2, "size_mm": [1.8, 1.8],
        "positions_mm": {str(i + 1): [1.27 * i, 0 if i % 2 == 0 else -5.08] for i in range(7)},
    },
    "PickupPowerDraft:STPS10L60D_TO220AC_Drill1p3": {
        "refs": {"D101", "D201"}, "drill_mm": 1.3, "size_mm": [2.0, 2.0],
        "positions_mm": {"1": [0, 0], "2": [5.08, 0]},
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


def shape_gap_bounds_mm(shape_a, shape_b):
    """Bound actual copper-shape edge distance to 0.001 mm using KiCad geometry."""
    if shape_a.Collide(shape_b, 0):
        return [0.0, 0.0]
    lo, hi = 0, pcbnew.FromMM(1)
    while not shape_a.Collide(shape_b, hi):
        hi *= 2
        if hi > pcbnew.FromMM(1000):
            raise ValueError("Shape separation exceeds the supported audit extent")
    while hi - lo > pcbnew.FromMM(0.001):
        mid = (lo + hi) // 2
        if shape_a.Collide(shape_b, mid):
            hi = mid
        else:
            lo = mid
    return [round(pcbnew.ToMM(lo), 6), round(pcbnew.ToMM(hi), 6)]


def backside_capacitor_clearances(board, footprints):
    pth_pads = [(fp, pad) for fp in board.GetFootprints() for pad in fp.Pads()
                if pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH and pad.IsOnLayer(pcbnew.B_Cu)]
    drilled_pads = [(fp, pad) for fp in board.GetFootprints() for pad in fp.Pads()
                    if pad.GetDrillSize().x > 0 and pad.GetDrillSize().y > 0]

    def closest_record(source_pad, candidates, hole=False, different_net=False):
        source_shape = source_pad.GetEffectiveShape(pcbnew.B_Cu)
        records = []
        for fp, pad in candidates:
            if different_net and pad.GetNetname() == source_pad.GetNetname():
                continue
            shape = pad.GetEffectiveHoleShape() if hole else pad.GetEffectiveShape(pcbnew.B_Cu)
            bounds = shape_gap_bounds_mm(source_shape, shape)
            records.append({"reference": fp.GetReference(), "pad": pad.GetNumber() or "unnumbered mechanical",
                            "net": pad.GetNetname(), "edge_gap_bounds_mm": bounds,
                            "overlapping_or_touching": bounds == [0.0, 0.0]})
        return min(records, key=lambda record: record["edge_gap_bounds_mm"][1]) if records else None

    result = {"method": "KiCad effective B.Cu pad shapes (including rounded corners) against PTH copper and actual drill shapes; collision-clearance binary search bounds to 0.001 mm. This is not a centre-distance estimate.",
              "scope": "Geometric distance only; no fabrication clearance, soldering-access or assembly-process approval is implied.",
              "capacitors": {}}
    for ref in ["C103", "C104", "C203", "C204"]:
        fp = footprints.get(ref)
        if fp is None:
            result["capacitors"][ref] = {"status": "MISSING"}
            continue
        if fp.GetLayer() != pcbnew.B_Cu:
            result["capacitors"][ref] = {"status": "NOT_ON_BACK", "layer": fp.GetLayerName()}
            continue
        pads = {}
        for pad in fp.Pads():
            pads[pad.GetNumber()] = {"net": pad.GetNetname(),
                                    "closest_pth_copper": closest_record(pad, pth_pads),
                                    "closest_different_net_pth_copper": closest_record(pad, pth_pads, different_net=True),
                                    "closest_drill_edge": closest_record(pad, drilled_pads, hole=True)}
        result["capacitors"][ref] = {"status": "GEOMETRY_MEASURED", "layer": fp.GetLayerName(), "pads": pads}
    return result


def audit(board_path, xml_path, expected_components=82, schematic_path=None):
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

    board_footprints = list(board.GetFootprints())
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
        require(xml_excluded_from_bom == (ref in NON_PURCHASING_TESTPOINT_REFS),
                f"{ref}: only the ten bare test pads are excluded from the circuit purchasing BOM")
        bom_records.append({"reference": ref, "xml_excluded_from_bom": xml_excluded_from_bom,
                            "pcb_excluded_from_bom": pcb_excluded_from_bom,
                            "included_in_purchasing_bom": not xml_excluded_from_bom})
        if root_uuid is not None:
            expected_path = "/" + root_uuid + comp.find("sheetpath").get("tstamps") + comp.findtext("tstamps")
            require(fp.GetPath().AsString() == expected_path, f"{ref}: hierarchical UUID path matches native schematic and XML")
        anchor_positions = []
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
                continue
            electrical_pads[(ref, num)].append(pad)
            expected_nets = xml_pin_nets.get((ref, num), set())
            require(len(expected_nets) == 1, f"{ref}.{num}: XML pin has exactly one net, including intentional unconnected nets")
            require(expected_nets == {pad.GetNetname()}, f"{ref}.{num}: PCB net equals XML net ({sorted(expected_nets)})")
            pad_records.append({"reference": ref, "pad": num, "net": pad.GetNetname(),
                                "position_mm": mm_xy(pad.GetPosition()), "drill_mm": mm_xy(pad.GetDrillSize())})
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

    for fpid, expected in CUSTOM_PACKAGES.items():
        for ref in sorted(expected["refs"]):
            fp = footprints.get(ref)
            require(fp is not None and fp.GetFPIDAsString() == fpid, f"{ref}: reviewed project-specific footprint ID")
            if fp is None:
                continue
            for pad in fp.Pads():
                num = pad.GetNumber()
                if not num:
                    continue
                require(pad.GetAttribute() == pcbnew.PAD_ATTRIB_PTH, f"{ref}.{num}: plated through-hole pad")
                require(close_pair(mm_xy(pad.GetDrillSize()), [expected["drill_mm"]] * 2), f"{ref}.{num}: approved nominal drill {expected['drill_mm']} mm")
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

    buck_distances = {}
    for base in [100, 200]:
        u, diode = f"U{base + 1}", f"D{base + 1}"
        hf, boot, output = f"C{base + 3}", f"C{base + 4}", f"C{base + 5}"
        ind, top, bottom = f"L{base + 1}", f"R{base + 1}", f"R{base + 2}"
        pairs = {"VIN_to_HF_CIN_positive": ((u, "2"), (hf, "1")),
                 "IC_GND_to_HF_CIN_negative": ((u, "4"), (hf, "2")),
                 "SW_to_diode_cathode": ((u, "1"), (diode, "1")),
                 "diode_anode_to_HF_CIN_negative": ((diode, "2"), (hf, "2")),
                 "CB_to_boot_cap": ((u, "3"), (boot, "1")),
                 "SW_to_boot_cap": ((u, "1"), (boot, "2")),
                 "SW_to_inductor_input": ((u, "1"), (ind, "1")),
                 "inductor_output_to_COUT_positive": ((ind, "2"), (output, "1")),
                 "FB_to_upper_divider": ((u, "6"), (top, "2")),
                 "FB_to_lower_divider": ((u, "6"), (bottom, "1"))}
        buck_distances[u] = {name: {"pads": [".".join(a), ".".join(b)], "straight_line_mm": pad_distance(a, b)} for name, (a, b) in pairs.items()}

    backside_clearances = backside_capacitor_clearances(board, footprints)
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
        "scope": "XML component/pad/net parity, reviewed polarity and custom-hole geometry only",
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
        "buck_pad_straight_line_distances_mm": buck_distances,
        "backside_capacitor_through_hole_clearances": backside_clearances,
        "pad_assignments": pad_records,
        "bom_attribute_parity": {
            "scope": "All 82 circuit components; H1-H4 are separately checked board-only mechanical holes.",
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
    parser.add_argument("--expected-components", type=int, default=82)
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

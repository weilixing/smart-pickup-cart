#!/usr/bin/env python3
"""Read the saved R3 zone fills without refilling or modifying the PCB.

The return paths are sampled geometric regression checks. They do not measure
current sharing, current density, ampacity, voltage drop or temperature.
"""
import hashlib
import json
from pathlib import Path
import sys

import pcbnew as k

BASE = Path(__file__).resolve().parent
LAYERS = {"F.Cu": k.F_Cu, "B.Cu": k.B_Cu}
# Absolute KiCad coordinates in mm. Board edges run from (50,50) to (149,149).
RECTANGLES = [
    ("battery_pad", [66, 66.8, 94, 80]),
    ("battery_bridge", [56, 67, 130, 69.5]),
    ("computing_pad", [97.5, 54, 102, 69]),
    ("motor_return", [115, 63.5, 130, 73]),
    ("motor_pad", [128.6, 56, 136.8, 61]),
    ("motor_link", [127, 60, 130, 70]),
    ("input_left", [51, 68, 57, 86]),
    ("left_edge", [51, 85, 53.25, 116]),
    ("module_5v", [51, 108, 57.5, 130]),
    ("input_center", [108, 66, 118, 95]),
    ("center_neck", [115.5, 92, 119, 104]),
    ("module_bridge", [101, 101, 119, 105]),
    ("module_6v", [102, 101, 107, 130]),
    ("5v_return", [54, 127, 86, 134]),
    ("5v_pad", [79, 129, 85, 143]),
    ("6v_return", [103.5, 127, 135.5, 134]),
    ("6v_pad", [128.5, 129, 134.5, 143]),
]
SLICES = [("x", x) for x in (52, 68, 100, 104.5, 117, 132.6)] + [
    ("y", y) for y in (58, 67, 71.2, 94, 115, 121, 131, 141)
]
POWER_PADS = {
    "J1.1", "J3.2", "J4.2", "J7.2", "J11.2", "J301.9", "J301.10",
    "J101.2", "J101.4", "J201.2", "J201.4",
    "C101.2", "C105.2", "C201.2", "C205.2", "C504.2", "C604.2",
}
# Baseline test diameters in mm for this layout, NOT required trace widths.
PATHS = [
    ("J1.1", "J3.2", 1.5, 2.5),
    ("J1.1", "J4.2", 1.0, 3.0),
    ("J1.1", "J101.2", 2.5, 3.0),
    ("J1.1", "J201.2", 2.5, 3.0),
    ("J101.4", "J11.2", 3.0, 3.0),
    ("J201.4", "J7.2", 3.0, 3.0),
    ("J101.2", "J101.4", 6.0, 6.0),
    ("J201.2", "J201.4", 6.0, 6.0),
]
DIAMETERS = (0, .5, 1, 1.5, 2, 2.5, 3, 3.5, 4, 5, 6, 7, 8, 9, 10)
ARC_ERROR = k.FromMM(.002)
MARGIN_MM = .01


def contours(poly):
    for i in range(poly.OutlineCount()):
        for ring in [poly.COutline(i)] + [poly.CHole(i, j) for j in range(poly.HoleCount(i))]:
            yield [(ring.CPoint(n).x, ring.CPoint(n).y) for n in range(ring.PointCount())]


def intervals(poly, axis, position):
    pairs = []
    i = 0 if axis == "x" else 1
    j = 1 - i
    crosses = []
    for ring in contours(poly):
        points = [(k.ToMM(x), k.ToMM(y)) for x, y in ring]
        for a, b in zip(points, points[1:] + points[:1]):
            if a[i] <= position < b[i] or b[i] <= position < a[i]:
                crosses.append(a[j] + (position - a[i]) * (b[j] - a[j]) / (b[i] - a[i]))
    crosses.sort()
    for a, b in zip(crosses[::2], crosses[1::2]):
        if pairs and a <= pairs[-1][1] + 1e-6:
            pairs[-1][1] = max(pairs[-1][1], b)
        else:
            pairs.append([a, b])
    return [
        {"start_mm": round(a, 4), "end_mm": round(b, 4), "span_mm": round(b - a, 4)}
        for a, b in pairs if b - a > .1
    ]


def rectangle_checks(back):
    result = []
    for name, bounds in RECTANGLES:
        x1, y1, x2, y2 = bounds
        r = k.SHAPE_POLY_SET()
        r.NewOutline()
        for x, y in ((x1, y1), (x2, y1), (x2, y2), (x1, y2)):
            r.Append(k.FromMM(x), k.FromMM(y))
        r.BooleanSubtract(back)
        result.append({
            "name": name, "rectangle_xyxy_mm": bounds, "uncovered_area_mm2": r.Area() / 1e12,
            "fully_in_native_B_GND_zone": r.OutlineCount() == 0,
        })
    return result


def hole(item):
    poly = k.SHAPE_POLY_SET()
    item.GetEffectiveHoleShape().TransformToPolygon(poly, ARC_ERROR, k.ERROR_OUTSIDE)
    return poly


def path_check(ground, holes, centers, start, end, baseline):
    # Keep the two contacts as ideal disks. Subtract every other drilled hole,
    # including GND vias, then test each outer layer independently.
    other_holes = k.SHAPE_POLY_SET()
    for name, shape in holes:
        if name not in (start, end):
            other_holes.Append(shape)
    candidate = k.SHAPE_POLY_SET()
    candidate.BooleanSubtract(ground, other_holes)
    steps = []
    if start in centers and end in centers and candidate.OutlineCount():
        for diameter in DIAMETERS:
            test = candidate.Subset(0, candidate.OutlineCount())
            if diameter:
                test.Deflate(k.FromMM(diameter / 2 + MARGIN_MM),
                             k.CORNER_STRATEGY_ROUND_ALL_CORNERS, ARC_ERROR)
            if not any(test.Contains(centers[start], i) and test.Contains(centers[end], i)
                       for i in range(test.OutlineCount())):
                break
            steps.append(diameter)
    return {"baseline_diameter_mm": baseline, "passed_diameters_mm": steps,
            "baseline_met": baseline in steps}


def review(board):
    grounds = {name: k.SHAPE_POLY_SET() for name in LAYERS}
    polys, pads, tracks = [], [], []
    for zone in board.Zones():
        for name, layer in LAYERS.items():
            if zone.IsOnLayer(layer):
                poly = zone.GetFilledPolysList(layer)
                polys.append([zone.GetNetname(), name, list(contours(poly))])
                if zone.GetNetname() == "/GND":
                    grounds[name].BooleanAdd(poly)

    holes, solid, centers = [], [], {}
    for footprint in board.GetFootprints():
        ref = footprint.GetReference()
        for pad in footprint.Pads():
            number = pad.GetNumber()
            pin = f"{ref}.{number}"
            pos, size, drill = pad.GetPosition(), pad.GetSize(), pad.GetDrillSize()
            pads.append([ref, number, pad.GetNetname(), pos.x, pos.y, size.x, size.y,
                         drill.x, drill.y, pad.GetShape(), pad.GetOrientationDegrees(),
                         pad.GetLocalZoneConnection(), pad.IsOnLayer(k.F_Cu), pad.IsOnLayer(k.B_Cu)])
            if drill.x:
                holes.append((pin, hole(pad)))
            if pin in POWER_PADS and pad.GetNetname() == "/GND":
                centers[pin] = pos
                solid.append({
                    "reference": ref, "pad": number,
                    "solid": pad.GetLocalZoneConnection() == k.ZONE_CONNECTION_FULL,
                    "through_hole": pad.GetAttribute() == k.PAD_ATTRIB_PTH and drill.x > 0,
                    "both_fills_at_center": all(pad.IsOnLayer(layer) and grounds[name].Contains(pos)
                                                for name, layer in LAYERS.items()),
                })

    via_count = 0
    for item in board.GetTracks():
        if isinstance(item, k.PCB_VIA):
            holes.append((None, hole(item)))
            pos = item.GetPosition()
            tracks.append(["via", item.GetNetname(), pos.x, pos.y, item.GetWidth(k.F_Cu),
                           item.GetWidth(k.B_Cu), item.GetDrillValue()])
            if item.GetNetname() == "/GND":
                via_count += 1
        else:
            tracks.append(["track", item.GetNetname(), item.GetLayer(), item.GetStart().x,
                           item.GetStart().y, item.GetEnd().x, item.GetEnd().y, item.GetWidth()])

    fingerprint = {"pads": sorted(pads, key=repr), "tracks": sorted(tracks, key=repr),
                   "filled_copper": sorted(polys, key=repr)}
    geometry = json.dumps(fingerprint, sort_keys=True, separators=(",", ":")).encode()
    back = grounds["B.Cu"]
    rects = rectangle_checks(back)
    paths = [
        {"from": a, "to": b,
         "F.Cu": path_check(grounds["F.Cu"], holes, centers, a, b, front_limit),
         "B.Cu": path_check(back, holes, centers, a, b, back_limit)}
        for a, b, front_limit, back_limit in PATHS
    ]
    missing = sorted(POWER_PADS - centers.keys())
    return {
        "scope": "R3 native filled polygons only. Sections and rectangles do not deduct drill "
                 "holes. The independent single-layer path tests deduct all drill holes except the "
                 "two idealized endpoints, exclude separate pads and tracks, and erode each fill "
                 "by half the nonzero test diameter plus a numerical margin. Connectivity is "
                 "tested at pad centers up to the first failure. No global minimum width, current "
                 "sharing, ampacity, voltage drop, thermal or safety qualification is implied.",
        "copper_geometry_sha256": hashlib.sha256(geometry).hexdigest(),
        "zone_area_mm2": {name: round(poly.Area() / 1e12, 6) for name, poly in grounds.items()},
        "GND_via_count": via_count,
        "rectangle_checks": rects,
        "selected_corridors_present": all(r["fully_in_native_B_GND_zone"] for r in rects),
        "selected_B_GND_sections": [
            {"axis": a, "position_mm": v, "filled_intervals": intervals(back, a, v)}
            for a, v in SLICES
        ],
        "power_GND_pad_connections": sorted(solid, key=lambda row: (row["reference"], row["pad"])),
        "missing_power_GND_pads": missing,
        "missing_power_GND_refs": sorted({key.split(".")[0] for key in missing}),
        "all_checked_power_GND_pads_solid": (
            not missing and len(solid) == len(POWER_PADS)
            and all(row["solid"] and row["through_hole"] and row["both_fills_at_center"] for row in solid)
        ),
        "test_diameters_mm": DIAMETERS,
        "erosion_margin_mm": MARGIN_MM,
        "arc_tolerance_mm": k.ToMM(ARC_ERROR),
        "return_paths": paths,
        "all_return_paths_present": all(row[layer]["baseline_met"] for row in paths for layer in LAYERS),
    }


def main():
    p = Path(sys.argv[1])
    raw = p.read_bytes()
    result = {"board_path": p.name, "board_sha256": hashlib.sha256(raw).hexdigest()}
    result.update(review(k.LoadBoard(str(p))))
    result["read_unchanged"] = raw == p.read_bytes()
    out = BASE / "ground_sections_review.json"
    out.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: val for key, val in result.items()
                      if key not in ("selected_B_GND_sections", "power_GND_pad_connections",
                                     "return_paths", "rectangle_checks")}, indent=2))
    print(out)
    if not result["read_unchanged"]:
        raise SystemExit(2)
    if not all(result[key] for key in ("selected_corridors_present", "all_checked_power_GND_pads_solid",
                                       "all_return_paths_present")):
        raise SystemExit(1)


if __name__ == "__main__":
    main()

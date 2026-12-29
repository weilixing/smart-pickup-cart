# R2 local buck routing review

Scope: two LM2678 regions, from each input-fuse terminal to the local output capacitor and test points. This is a routing study, not fabrication or thermal approval. Component placement, pad numbers, nets and schematic UUID paths remain unchanged. The source is R1 board SHA-256 `e9598e9f6bbeef6cbfe6ee229f7cc8d4c483a2dc8cb3587c5e8020279b9a8e4b`.

## Merge interface

Run `pcbnew-python apply_buck_delta.py --board INPUT.kicad_pcb --output OUTPUT.kicad_pcb` using the prepared KiCad Python wrapper. The script checks the 30 owned components' numbered-pad positions and net names before changing copper. Apply once. It adds 121 track segments and four through vias, updates the four existing FB segments from 0.25 to 0.30 mm by UUID, and leaves the two existing OCP COMP tracks alone. No footprint moves, zones or rules are merged. `routing_delta.json` is the authoritative merge payload; all coordinates are in the unchanged board coordinate frame.

Root owns main VSAFE/ACT_BUS feeds and final ground-plane construction. Four-hole fuse terminal 1 clusters are fully strapped locally; attach the upstream feed to F101.1 (x55/57.5, y115.5/119) and F201.1 (x146/148.5, y115.5/119). The output protection author owns C105.1 (109,136) to R501.1 and C205.1 (201,136) to R601.1. No duplicate RAW feed is present here.

## Copper details

| Function | Width / layer | Qualification |
| --- | --- | --- |
| Fuse straps, fused feed, input bulk positive, SW to diode/inductor, inductor to Cout | 2.0 mm, F.Cu | Provisional 70 µm copper assumption; no thermal qualification |
| VIN staggered-pin escape | 1.6 mm, F.Cu; 3.565 mm per channel | Short neck retained for neighbouring-pad clearance |
| HF input ceramic VIN and GND branches | 1.2 mm, B.Cu | Approx. 2.548 mm each, directly to U.VIN/U.GND |
| U.GND to diode anode explicit pulse-current return | 2.0 mm, F.Cu | 18.61 mm via the free side of the staggered pin row |
| Cout negative to diode anode | 2.0 mm, B.Cu | 55.615 mm; y139.5 corridor avoids OCP Kelvin wiring, final continuous GND pour must provide parallel return and be independently reviewed |
| Bulk input capacitor ground bus | 2.0 mm, B.Cu | Explicit local copper, joins the diode-anode return |
| Bootstrap CB / SW branches | 0.5 / 1.0 mm, B.Cu | Bootstrap branches only, not load current paths |
| Feedback and sense-return branches | 0.30 mm | Output sense at Cout+, separate return landing at U.GND; not intended as a power-current path |
| Test-point spurs / output ceramic branches | 0.50 mm | Measurement or small-capacitor branches, never load takeoff paths |
| Output ceramic via-return approach | 0.80 mm, B.Cu | Small local branch |
| Four vias | 1.2 mm pad / 0.6 mm drill | Two feedback GND transitions and two small output ceramic GND stitches; none used for full load transfer |

Feedback RAW sense runs on B.Cu at y126.5 above the SW pad row and beneath the upper part of the inductor body; the divided FB node itself stays local. Noise coupling remains a bring-up check. The continuous final GND plane will electrically merge all GND copper, so actual current distribution and signal return noise remain review items after fill; a separate trace alone does not guarantee zero power current. The long Cout return should be assessed as a parallel path with the filled plane, not assumed to be an ideal reference or validated 3 A conductor. Power component pad/annular-ring constrictions and plated-through-hole current distribution remain unqualified.

## Verification at local freeze

- Exact footprint/pad-net/UUID snapshot comparison to baseline: unchanged.
- Real KiCad DRC with a global 0.30 mm copper rule: six U1 adjacent-pad clearance violations (intrinsic 0.24/0.26 mm pad spacing); no other new route violations. No ignore or exclusion is used in this local project. Root is reviewing an explicit U1 pad-to-pad-only rule in the integrated project.
- 127 whole-board unconnected items remain in this isolated buck-only board. No `/buck_5V/` or `/buck_6V/` private net appears in the unconnected report.
- The merged-baseline smoke test compares the complete track/via geometry and net multiset to this local board.
- `buck-front.png` and `buck-back.png` are copper inspection views cropped to the lower board, both viewed from the top coordinate frame; the back image is intentionally not mirrored and is not a bottom assembly instruction.

Re-run full-board DRC, schematic parity, pad/net audit and ground-plane connectivity after all routing deltas are merged and copper zones filled. No Gerber is generated.

## Integrated intersection verification

A snapshot of the root integrated board was copied locally, the previous buck delta removed, and this updated delta added. Zones were refilled with the integrated rules. Real DRC reports **0 electrical violations and 0 unconnected items**. Seven existing silk warnings remain in that snapshot (six overlaps and one silk-over-copper), owned by root for correction. See `integrated_check_drc.json`; this does not substitute for the final integrated board checks. Both RAW-sense top corridors now use y126.5 to avoid the main VSAFE/control buses, and the servo probe spur uses x195 to avoid the moved SW601 reset switch.

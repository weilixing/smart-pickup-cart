# R2 local output-protection routing

This directory is a scratch routing contribution, not a fabrication release.
It does not alter the canonical schematic or PCB.

## Merge artifact

`routing_delta.json` is the frozen electrical delta, SHA-256:
`69e7508aca7cd3f39afaf3a3d8ecf7b4489a9a8196eab15b2f4b24a7a229559c`.

Baseline: canonical `pickup_power_draft.kicad_pcb`, SHA-256
`e9598e9f6bbeef6cbfe6ee229f7cc8d4c483a2dc8cb3587c5e8020279b9a8e4b`.

- 139 new tracks, 28 signal/ground vias, no zones.
- Existing RA8/SERVO COMP links widened from 0.25 to 0.3 mm by UUID.
- Approved moves: SW601 to `(197.5, 161.5, 0°)`; F501 to
  `(145.5, 145.2, 270°)`; F601 to `(227.5, 144.2, 270°)`.
  The fuse rotations retain every physical hole position and the envelope;
  their upstream numbered pins now occupy the upper group of holes.
- The generator is `route_output_protection.py`; it accepts `--base` and
  `--output`. It loads a board, applies only the listed moves/COMP widths,
  and adds the delta. It is not idempotent and must not be run twice on an
  already-integrated board.

Coordinates are millimetres. New tracks use `net`, `start`, `end`,
`width_mm`, `layer`, `purpose`. Vias use `net`, `at`, `diameter_mm`,
`drill_mm`, `layers`, `purpose`. `width_updates` use the existing track
`uuid`, `net`, `old_width_mm`, `new_width_mm`.

## Electrical and routing boundaries

Both load paths use F.Cu without power vias. RAW input, shunt-to-drain,
MOS source-to-fuse and the fuse pin groups are 2 mm wide. The long fused
output legs are 3 mm. Signal lines are 0.3 mm; signal vias are 0.6 mm
diameter with 0.3 mm drill. The actual component lands remain their
manufacturer-derived sizes; track width is not a current-rating test.

The R501/R601 main-current contacts land at the outside of each shunt pad.
The Kelvin traces start at the inner pad edges:

| Channel | RAW sense start | SENSE start | Main current outside contacts |
|---|---|---|---|
| RA8 | (110.65, 144) | (115.35, 144) | (109.4, 144), (116.6, 144) |
| Servo | (204.65, 144) | (209.35, 144) | (203.4, 144), (210.6, 144) |

The external Kelvin copper does not touch the wide main-current copper;
the connection is through the shunt's own pad. SENSE is not sampled at
the MOS drain. The 14 mΩ shunt and electronic protection values are
unchanged.

The main return must use the integrator's broad B.Cu ground plane from
J11.2 `(139.04,172)` to C105.2 `(114,136)`, and J7.2 `(214.54,171)` to
C205.2 `(206,136)`. The local 0.3 mm ground stubs and ten 0.6/0.3 mm
ground vias only serve controller/RC decoupling; they are not load-return
paths. Ground pads of C504/C604 and the output connectors need broad
plane connection, not a thin control-return connection.

The 2 mm positive capacitor branches land on the left edge of C504.1 and
C604.1 to preserve clearance from the adjacent ground pad on their 2 mm
pitch footprints.

## Verification

`audit_local_routing.py` independently walks KiCad's physical copper graph
and confirms 18 local non-ground net groups, all specified delta tracks
and vias, approved moves, COMP widths and the Kelvin contact geometry.
Current result: **255 checks pass, zero fail**. It deliberately does not
claim the final ground plane is verified.

The canonical pad/net audit was run against this PCB and the current XML:
**1248 checks pass, zero fail**. The scratch board itself has 133 remaining
airwires because the other board areas and shared ground plane are outside
this contribution.

`validate_local_plane.py` adds a **test-only**, full-connection B.Cu ground
zone to a separate `local_plane_test.kicad_pcb`. With 0.3 mm clearance and
the root-approved 0.2 mm exception limited strictly to U1's own pad-to-pad
pitch, KiCad reports **zero violations, 91 whole-board unconnected items**.
There are no DRC exclusions. The temporary zone is not in the merge delta
and does not demonstrate the final return-path cross-section.

`check_buck_interface.py` is a separate scratch integration check with the
current buck delta. Its output is not a substitute for root's final native
schematic-parity/DRC, filled-plane topology and complete connectivity checks.

Unverified: load voltage margin after copper/shunt/fuse/wiring drops,
hot-copper and terminal temperature, MOS short-circuit SOA, OCP timer and
threshold behavior, regulator stability, EMI and production tolerances.
The single output MOSFET does not provide reverse-current isolation.

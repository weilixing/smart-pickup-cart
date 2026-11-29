#!/usr/bin/env python3
"""协议编解码自测（不需要 ROS / 串口）。"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ros2_ws/src/motor_bridge"))

from motor_bridge.protocol import (  # noqa: E402
    CMD_ACK,
    CMD_SET_VEL,
    FrameParser,
    pack_heartbeat,
    pack_set_mode,
    pack_set_vel,
)


def main() -> None:
    hb = pack_heartbeat()
    assert hb.hex() == "aa55030003", hb.hex()

    vel = pack_set_vel(150, 120, -800)
    parser = FrameParser()
    frames = parser.feed(vel)
    assert len(frames) == 1
    cmd, payload = frames[0]
    assert cmd == CMD_SET_VEL
    assert payload == bytes([150 & 0xFF, 0, 120, 0, (-800) & 0xFF, ((-800) >> 8) & 0xFF])

    mixed = pack_set_mode(1) + vel + pack_heartbeat()
    frames = FrameParser().feed(mixed)
    assert [c for c, _ in frames] == [0x01, 0x02, 0x03]

    ack = bytes.fromhex("aa5590010392")
    frames = FrameParser().feed(ack)
    assert frames == [(CMD_ACK, b"\x03")]

    print("protocol ok")


if __name__ == "__main__":
    main()

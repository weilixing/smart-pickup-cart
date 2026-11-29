#!/usr/bin/env python3
"""向 RA8 发送 SET_MODE + SET_VEL（含横移），检查 ACK 回显。

用法：
  python3 scripts/uart_cmdvel_test.py /dev/ttyAMA2
"""

from __future__ import annotations

import struct
import sys
import time

try:
    import serial
except ImportError:
    print("请先: sudo apt install -y python3-serial")
    sys.exit(1)


def crc8(data: bytes) -> int:
    c = 0
    for b in data:
        c ^= b
    return c


def pack(cmd: int, payload: bytes = b"") -> bytes:
    body = bytes([cmd, len(payload)]) + payload
    return b"\xaa\x55" + body + bytes([crc8(body)])


def pack_vel(vx: int, vy: int, wz: int) -> bytes:
    return pack(0x02, struct.pack("<hhh", vx, vy, wz))


def read_frames(ser, timeout=0.4) -> list[bytes]:
    deadline = time.time() + timeout
    buf = bytearray()
    while time.time() < deadline:
        chunk = ser.read(64)
        if chunk:
            buf.extend(chunk)
        else:
            time.sleep(0.01)
    return bytes(buf)


def main() -> None:
    port = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyAMA2"
    ser = serial.Serial(port, 115200, timeout=0.05)
    print(f"打开 {port} @ 115200")

    ser.write(pack(0x01, b"\x01"))
    time.sleep(0.05)
    print("SET_MODE=1 rx=", read_frames(ser, 0.2).hex() or "(空)")

    cases = [
        ("前进 vx=150", 150, 0, 0),
        ("横移 vy=120", 0, 120, 0),
        ("旋转 wz=800", 0, 0, 800),
        ("斜走", 100, 80, 0),
        ("停止", 0, 0, 0),
    ]
    ok = 0
    for name, vx, vy, wz in cases:
        frame = pack_vel(vx, vy, wz)
        ser.reset_input_buffer()
        ser.write(frame)
        ser.flush()
        raw = read_frames(ser, 0.35)
        echo = struct.pack("<hhh", vx, vy, wz)
        hit = (b"\xaa\x55\x90" in raw) and (echo in raw or raw)
        if b"\x90" in raw and echo in raw:
            ok += 1
            status = "ACK 回显匹配"
        elif raw:
            status = "有回复但未匹配回显"
        else:
            status = "空"
        print(f"{name:12} tx={frame.hex()} rx={raw.hex() or '(空)'}  -> {status}")
        time.sleep(0.15)

    ser.write(pack_vel(0, 0, 0))
    ser.close()
    print(f"回显匹配 {ok}/{len(cases)}")
    if ok == 0:
        sys.exit(1)


if __name__ == "__main__":
    main()

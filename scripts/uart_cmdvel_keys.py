#!/usr/bin/env python3
"""无 ROS 的麦轮遥控：WASD 平移，QE 旋转，空格停车。

  python3 scripts/uart_cmdvel_keys.py /dev/ttyAMA2
"""

from __future__ import annotations

import select
import struct
import sys
import termios
import time
import tty

try:
    import serial
except ImportError:
    print("请先: sudo apt install -y python3-serial")
    sys.exit(1)

VX = 180  # mm/s
VY = 180
WZ = 900  # mrad/s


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


def main() -> None:
    port = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyAMA2"
    ser = serial.Serial(port, 115200, timeout=0.0)
    ser.write(pack(0x01, b"\x01"))
    vx = vy = wz = 0
    last_hb = 0.0
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    print("WASD 平移  QE 旋转  空格停  Ctrl+C 退出")
    try:
        tty.setcbreak(fd)
        while True:
            if select.select([sys.stdin], [], [], 0)[0]:
                ch = sys.stdin.read(1)
                if ch in ("w", "W"):
                    vx, vy, wz = VX, 0, 0
                elif ch in ("s", "S"):
                    vx, vy, wz = -VX, 0, 0
                elif ch in ("a", "A"):
                    vx, vy, wz = 0, VY, 0
                elif ch in ("d", "D"):
                    vx, vy, wz = 0, -VY, 0
                elif ch in ("q", "Q"):
                    vx, vy, wz = 0, 0, WZ
                elif ch in ("e", "E"):
                    vx, vy, wz = 0, 0, -WZ
                elif ch == " ":
                    vx = vy = wz = 0
                print(f"\rvx={vx:4d}  vy={vy:4d}  wz={wz:4d}   ", end="", flush=True)
            ser.write(pack_vel(vx, vy, wz))
            now = time.time()
            if now - last_hb > 1.0:
                ser.write(pack(0x03))
                last_hb = now
            echo = ser.read(64)
            if echo:
                print(f"  rx={echo.hex()}", end="", flush=True)
            time.sleep(0.05)
    except KeyboardInterrupt:
        ser.write(pack_vel(0, 0, 0))
        print("\n已停车")
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
        ser.close()


if __name__ == "__main__":
    main()

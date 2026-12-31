#!/usr/bin/env python3
"""无 ROS 控制。按住或重复按方向键，超过 250 ms 没有新按键即发零速度。"""

import os
import select
import sys
import termios
import time
import tty

from uart_link import motion_session, protocol, send

STOP = (0, 0, 0)
DIRECTIONS = {
    "w": (180, 0, 0), "s": (-180, 0, 0),
    "a": (0, 180, 0), "d": (0, -180, 0),
    "q": (0, 0, 900), "e": (0, 0, -900),
}
KEY_TIMEOUT = 0.25


def control_loop(fd, ser):
    send(ser, protocol.pack_set_mode(1))
    target = STOP
    valid_until = next_heartbeat = 0.0
    while True:
        now = time.monotonic()
        if select.select([fd], [], [], 0)[0]:
            keys = os.read(fd, 64)
            if not keys:
                return
            # A pasted string, escape sequence or space must not become motion.
            key = keys.decode("ascii", errors="replace").lower()
            target = DIRECTIONS.get(key[-1], STOP) if len(set(key)) == 1 else STOP
            valid_until = now + KEY_TIMEOUT
        if now >= valid_until:
            target = STOP
        send(ser, protocol.pack_set_vel(*target))
        if now >= next_heartbeat:
            send(ser, protocol.pack_heartbeat())
            next_heartbeat = now + 0.1
        # Drain telemetry without blocking the next stop frame on terminal output.
        if ser.in_waiting:
            ser.read(min(ser.in_waiting, 512))
        time.sleep(0.05)


def main():
    port = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyAMA2"
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    print("WASD 平移，QE 旋转，空格停车，Ctrl+C 退出。需持续按键，250 ms 无更新停车。")
    try:
        tty.setcbreak(fd)
        with motion_session(port) as ser:
            control_loop(fd, ser)
    except KeyboardInterrupt:
        print("\n已请求停车，确认实车停止后再离开。")
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


if __name__ == "__main__":
    main()

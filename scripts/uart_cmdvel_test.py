#!/usr/bin/env python3
"""只用于 uart_cmdvel.c 无电机示例。断开动力后运行速度回显检查。"""

import sys
from uart_link import check_echo, motion_session, protocol


def main():
    port = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyAMA2"
    cases = [
        ("前进", 150, 0, 0),
        ("横移", 0, 120, 0),
        ("旋转", 0, 0, 800),
        ("斜走", 100, 80, 0),
        ("停止", 0, 0, 0),
    ]
    with motion_session(port) as ser:
        # The integrated control firmware emits telemetry, not demo ACKs.
        if not check_echo(ser, protocol.pack_heartbeat()):
            raise SystemExit("未收到心跳 ACK，跳过速度测试")
        if not check_echo(ser, protocol.pack_set_mode(1)):
            raise SystemExit("遥控模式回显不匹配，跳过速度测试")
        for name, vx, vy, wz in cases:
            if not check_echo(ser, protocol.pack_set_vel(vx, vy, wz)):
                raise SystemExit(f"{name}回显失败，终止测试")
            print(f"{name} ACK 匹配")
    print(f"回显匹配 {len(cases)}/{len(cases)}")


if __name__ == "__main__":
    main()

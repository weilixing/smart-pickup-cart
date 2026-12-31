#!/usr/bin/env python3
"""对 uart_led_ping.c 或 uart_cmdvel.c 示例检查 10 次心跳应答。"""

import sys
import time
from uart_link import check_echo, open_uart, protocol


def main():
    port = sys.argv[1] if len(sys.argv) > 1 else "/dev/ttyAMA2"
    count = 0
    with open_uart(port) as ser:
        for i in range(10):
            matched = check_echo(ser, protocol.pack_heartbeat())
            count += matched
            print(f"[{i+1}/10] {'ACK 匹配' if matched else '无有效 ACK'}")
            time.sleep(0.1)
    if count != 10:
        raise SystemExit(f"心跳应答不完整，匹配 {count}/10")


if __name__ == "__main__":
    main()

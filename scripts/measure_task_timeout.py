#!/usr/bin/env python3
"""Offline ROS clock experiment. Pass a new CSV path as the sole argument. No UART or delivery nodes."""
import csv
import os
from pathlib import Path
import sys
import time

if os.environ.get("ROS_DISTRO") == "jazzy":
    os.environ.pop("ROS_LOCALHOST_ONLY", None)
    os.environ["ROS_AUTOMATIC_DISCOVERY_RANGE"] = "OFF"
else:
    os.environ["ROS_LOCALHOST_ONLY"] = "1"
os.environ.setdefault("ROS_DOMAIN_ID", "223")
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ros2_ws/src/motor_bridge"))

import rclpy
from rclpy.executors import SingleThreadedExecutor
from std_msgs.msg import Empty, UInt8
from motor_bridge import motor_bridge_node as bridge


def measure(stream):
    # Disable the driver even if the parameter override fails.
    bridge.serial = None
    rclpy.init(args=["--ros-args", "-r", f"__ns:=/timeout_trial_{os.getpid()}",
                      "-p", "port:=mock", "--log-level", "fatal"])
    executor = SingleThreadedExecutor()
    node = bridge.MotorBridge()
    try:
        if not node._mock:
            raise RuntimeError("mock mode required")
        executor.add_node(node)
        heartbeat = next(timer for timer in node.timers if timer.callback == node._send_heartbeat)
        out = csv.writer(stream, lineterminator="\n")
        out.writerow(["round", "target_phase_ms", "phase_ms", "mode_3_delay_ms"])
        for trial in (1, 2):
            for target in range(5, 100, 10):
                # Start each sample at a known offset after a real timer callback.
                calls = heartbeat.time_since_last_call()
                limit = time.monotonic() + 2.0
                while time.monotonic() < limit:
                    executor.spin_once(timeout_sec=0.01)
                    elapsed = heartbeat.time_since_last_call()
                    if elapsed < calls:
                        break
                    calls = elapsed
                else:
                    raise RuntimeError("heartbeat timer unavailable")
                node._on_mode(UInt8(data=2))
                time.sleep(target / 1000)
                node._on_task_tick(Empty())
                phase_ms = heartbeat.time_since_last_call() / 1e6
                tick = node._last_task_tick
                if tick is None:
                    raise RuntimeError("task already expired before trial")
                while node._mode == 2 and time.monotonic() - tick < 2.0:
                    executor.spin_once(timeout_sec=0.01)
                delay = (time.monotonic() - tick) * 1000
                if node._mode != 3 or delay < node.TASK_TIMEOUT * 1000 or delay >= 2000:
                    raise RuntimeError(f"unexpected mode {node._mode} after {delay} ms")
                out.writerow([trial, target, f"{phase_ms:.3f}", f"{delay:.3f}"])
    finally:
        executor.shutdown()
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python3 scripts/measure_task_timeout.py NEW_FILE.csv")
    with Path(sys.argv[1]).open("x", encoding="utf-8", newline="") as stream:
        measure(stream)

"""Shared 115200 UART helpers for the standalone diagnostics. No ROS import."""

from contextlib import contextmanager
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ros2_ws/src/motor_bridge"))
from motor_bridge import protocol  # noqa: E402


def open_uart(port):
    try:
        import serial
    except ImportError as exc:
        raise SystemExit("需要安装 python3-serial") from exc
    return serial.Serial(port, 115200, timeout=0.02, write_timeout=0.1, exclusive=True)


def send(ser, frame):
    if ser.write(frame) != len(frame):
        raise OSError("UART 帧未完整写入")


@contextmanager
def motion_session(port):
    """Stop on normal return, EOF, Ctrl+C, a failed check or a serial exception."""
    with open_uart(port) as ser:
        try:
            send(ser, protocol.pack_set_vel(0, 0, 0))
            yield ser
        finally:
            # Attempt both frames, even if the port went away during the first.
            try:
                send(ser, protocol.pack_set_mode(3))
            finally:
                send(ser, protocol.pack_set_vel(0, 0, 0))


def check_echo(ser, request, timeout=0.35):
    """Match one complete checked ACK, including the original command and data."""
    expected = (protocol.CMD_ACK, request[2:3] + request[4:-1])
    parser = protocol.FrameParser(mcu_feedback=True)
    ser.reset_input_buffer()
    send(ser, request)
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if expected in parser.feed(ser.read(64)):
            return True
    return False

"""Standalone UART tests with memory endpoints only. No ROS or hardware."""
from pathlib import Path
import sys
from unittest.mock import Mock, patch

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import uart_cmdvel_keys as keys
import uart_cmdvel_test as demo
import uart_link as link
import uart_ping_test as ping
from uart_link import protocol as p


class MemoryPort:
    in_waiting = 0

    def __init__(self):
        self.frames = []
        self.closed = False

    def write(self, frame):
        self.frames.append(frame)
        return len(frame)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.closed = True


def test_ack_requires_exact_cmd_checksum_and_velocity_across_reads():
    ser = Mock()
    request = p.pack_set_vel(150, 0, 0)
    ser.write.return_value = len(request)
    good = p.pack_frame(p.CMD_ACK, b"\x02" + request[4:-1])
    bad = good[:-1] + bytes([good[-1] ^ 1])
    wrong = p.pack_frame(p.CMD_ACK, b"\x03" + request[4:-1])
    ser.read.side_effect = [b"\x90" + request[4:-1], bad, wrong, good[:3], good[3:]]
    with patch.object(link.time, "monotonic", return_value=0.0):
        assert link.check_echo(ser, request)
    assert ser.read.call_count == 5


def test_unmatched_echo_times_out_and_short_write_fails():
    ser = Mock()
    ser.write.return_value = len(p.pack_heartbeat())
    ser.read.return_value = p.pack_frame(p.CMD_ACK, b"\x01")
    with patch.object(link.time, "monotonic", side_effect=[0.0, 0.1, 0.5]):
        assert not link.check_echo(ser, p.pack_heartbeat())
    ser.write.return_value = 1
    with pytest.raises(OSError):
        link.send(ser, p.pack_heartbeat())


@pytest.mark.parametrize("failure", [OSError, KeyboardInterrupt, EOFError])
def test_motion_tool_always_requests_stop_and_closes(failure):
    port = MemoryPort()
    with patch.object(link, "open_uart", return_value=port), pytest.raises(failure):
        with link.motion_session("memory"):
            raise failure()
    assert port.frames == [p.pack_set_vel(0, 0, 0), p.pack_set_mode(3), p.pack_set_vel(0, 0, 0)]
    assert port.closed


def test_key_release_and_end_of_input_stop_motion():
    port = MemoryPort()
    with patch.object(keys.time, "monotonic", side_effect=[1.0, 1.1, 1.25, 1.4]), \
            patch.object(keys.time, "sleep"), \
            patch.object(keys.select, "select", side_effect=[([1],), ([],), ([],), ([1],)]), \
            patch.object(keys.os, "read", side_effect=[b"w", b""]):
        keys.control_loop(1, port)
    assert [f for f in port.frames if f[2] == p.CMD_SET_VEL] == [
        p.pack_set_vel(180, 0, 0), p.pack_set_vel(180, 0, 0), p.pack_set_vel(0, 0, 0)
    ]


def test_demo_stops_at_first_bad_echo():
    port = MemoryPort()
    with patch.object(link, "open_uart", return_value=port), \
            patch.object(demo, "check_echo", side_effect=[True, True, True, False]) as echo, \
            pytest.raises(SystemExit):
        demo.main()
    assert echo.call_count == 4
    assert port.frames[-2:] == [p.pack_set_mode(3), p.pack_set_vel(0, 0, 0)]
    assert port.closed


def test_ping_reports_failure_on_partial_success():
    port = MemoryPort()
    with patch.object(ping, "open_uart", return_value=port), \
            patch.object(ping, "check_echo", side_effect=[True] * 9 + [False]), \
            patch.object(ping.time, "sleep"), pytest.raises(SystemExit):
        ping.main()
    assert port.closed

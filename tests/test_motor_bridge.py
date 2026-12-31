"""Exercise real ROS messages and bridge callbacks with an in-memory UART.

No serial device is opened, no executor is spun, and time advances by patching
the monotonic clock. ROS discovery is limited to localhost in a test domain.
"""

import math
import os
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ros2_ws/src/motor_bridge"))

from builtin_interfaces.msg import Time
from geometry_msgs.msg import Twist
from rclpy.context import Context
from rclpy.parameter import Parameter
from std_msgs.msg import UInt8

from motor_bridge import motor_bridge_node as bridge
from motor_bridge import protocol


class RecordingSerial:
    def __init__(self):
        self.frames = []
        self.is_open = True

    def write(self, data):
        self.frames.append(bytes(data))
        return len(data)

    def close(self):
        self.is_open = False


class RecordingPublisher:
    def __init__(self):
        self.messages = []

    def publish(self, message):
        self.messages.append(message)


def velocity(x=0.0, y=0.0, yaw=0.0):
    message = Twist()
    message.linear.x = float(x)
    message.linear.y = float(y)
    message.angular.z = float(yaw)
    return message


class MotorBridgeTests(unittest.TestCase):
    def setUp(self):
        self.logs = tempfile.TemporaryDirectory(prefix="pickup-bridge-test-")
        self.environment = patch.dict(
            os.environ,
            {"ROS_LOG_DIR": self.logs.name, "ROS_LOCALHOST_ONLY": "1"},
        )
        self.environment.start()
        self.context = Context()
        self.context.init(args=[], initialize_logging=False, domain_id=231)
        self.nodes = []

    def tearDown(self):
        for node in reversed(self.nodes):
            node.destroy_node()
        self.context.shutdown()
        self.environment.stop()
        self.logs.cleanup()

    def make_node(self, publish_tf=True):
        original_init = bridge.Node.__init__

        def init_node(node, *args, **kwargs):
            kwargs.update(
                context=self.context,
                use_global_arguments=False,
                parameter_overrides=[
                    Parameter("port", value="mock"),
                    Parameter("publish_odom_tf", value=publish_tf),
                ],
            )
            return original_init(node, *args, **kwargs)

        serial_factory = Mock(side_effect=AssertionError("tests must not open UART"))
        with patch.object(bridge.Node, "__init__", new=init_node), patch.object(
            bridge, "serial", SimpleNamespace(Serial=serial_factory)
        ):
            node = bridge.MotorBridge()
        serial_factory.assert_not_called()
        self.nodes.append(node)
        # Mock construction never starts the reader. Only the output endpoint
        # is swapped so the production _write and frame encoder are exercised.
        node._ser = RecordingSerial()
        node._mock = False
        return node

    def commands(self, node):
        commands = []
        for frame in node._ser.frames:
            parsed = protocol.FrameParser().feed(frame)
            self.assertEqual(len(parsed), 1, frame.hex())
            commands.extend(parsed)
        return commands

    def velocities(self, node):
        return [
            protocol.VEL_STRUCT.unpack(payload)
            for command, payload in self.commands(node)
            if command == protocol.CMD_SET_VEL
        ]

    def test_fresh_velocity_then_timeout_stays_stopped(self):
        node = self.make_node()
        with patch.object(bridge.time, "monotonic", return_value=100.0) as clock:
            node._on_cmd_vel(velocity(0.15, -0.12, 0.8))
            clock.return_value = 100.01
            node._send_velocity()
            for now in (100.25, 100.30, 101.0, 110.0):
                clock.return_value = now
                node._send_velocity()
        self.assertEqual(
            self.velocities(node),
            [(150, -120, 800), (0, 0, 0), (0, 0, 0), (0, 0, 0), (0, 0, 0)],
        )

    def test_mode_round_trip_cannot_revive_previous_velocity(self):
        node = self.make_node()
        with patch.object(bridge.time, "monotonic", return_value=100.0):
            node._on_cmd_vel(velocity(0.2, 0.1, -0.3))
            node._send_velocity()
            node._on_mode(UInt8(data=2))
            node._on_mode(UInt8(data=1))
            node._send_velocity()
        self.assertEqual(self.velocities(node), [(200, 100, -300)] + [(0, 0, 0)] * 3)

    def test_non_teleop_commands_are_not_cached(self):
        for mode in (0, 2, 3):
            with self.subTest(mode=mode):
                node = self.make_node()
                with patch.object(bridge.time, "monotonic", return_value=100.0):
                    node._on_mode(UInt8(data=mode))
                    node._on_cmd_vel(velocity(0.3, 0.2, 1.0))
                    node._on_mode(UInt8(data=1))
                    node._ser.frames.clear()
                    node._send_velocity()
                self.assertEqual(self.velocities(node), [(0, 0, 0)])

    def test_nonfinite_command_immediately_clears_motion(self):
        node = self.make_node()
        with patch.object(bridge.time, "monotonic", return_value=100.0):
            for axis in range(3):
                for invalid in (math.nan, math.inf, -math.inf):
                    with self.subTest(axis=axis, invalid=invalid):
                        node._on_cmd_vel(velocity(0.2, 0.1, 0.3))
                        node._ser.frames.clear()
                        components = [0.2, 0.1, 0.3]
                        components[axis] = invalid
                        node._on_cmd_vel(velocity(*components))
                        node._send_velocity()
                        self.assertEqual(self.velocities(node), [(0, 0, 0), (0, 0, 0)])

    def test_extreme_finite_velocity_saturates_without_overflow(self):
        node = self.make_node()
        with patch.object(bridge.time, "monotonic", return_value=100.0):
            node._on_cmd_vel(velocity(1e308, -1e308, 1e308))
            node._send_velocity()
            node._on_cmd_vel(velocity(-1e308, 1e308, -1e308))
            node._send_velocity()
        self.assertEqual(
            self.velocities(node),
            [(32767, -32768, 32767), (-32768, 32767, -32768)],
        )

    def test_task_mode_retains_fast_heartbeat_without_velocity_stream(self):
        node = self.make_node()
        heartbeat_timers = [
            timer for timer in node.timers if timer.callback == node._send_heartbeat
        ]
        self.assertEqual(len(heartbeat_timers), 1)
        self.assertEqual(heartbeat_timers[0].timer_period_ns, 100_000_000)
        node._on_mode(UInt8(data=2))
        node._ser.frames.clear()
        for _ in range(4):
            node._send_velocity()
            node._send_heartbeat()
        self.assertEqual(self.commands(node), [(protocol.CMD_HEARTBEAT, b"")] * 4)

    def test_arm_state_keeps_sequence_and_result_in_one_message(self):
        node = self.make_node()
        node._arm_state_pub = RecordingPublisher()
        node._arm_busy_pub = RecordingPublisher()
        node._arm_ok_pub = RecordingPublisher()
        for state in ((1, 2, 0), (0, 2, 1)):
            node._dispatch(protocol.CMD_ARM_STATE, protocol.ARM_STATE_STRUCT.pack(*state))
        self.assertEqual(
            [list(message.data) for message in node._arm_state_pub.messages],
            [[1, 2, 0], [0, 2, 1]],
        )

    def test_odometry_and_tf_share_timestamp_frames_and_pose(self):
        node = self.make_node()
        node._odom_pub = RecordingPublisher()
        node._tf_broadcaster.sendTransform = Mock()
        stamp = Time(sec=123, nanosec=456)
        clock = Mock()
        clock.now.return_value.to_msg.return_value = stamp
        payload = protocol.ODOM_STRUCT.pack(1250, -500, 1570, 200, -100, 300)
        with patch.object(node, "get_clock", return_value=clock):
            node._dispatch(protocol.CMD_ODOM, payload)
        clock.now.assert_called_once()
        self.assertEqual(len(node._odom_pub.messages), 1)
        odom = node._odom_pub.messages[0]
        node._tf_broadcaster.sendTransform.assert_called_once()
        transform = node._tf_broadcaster.sendTransform.call_args.args[0]
        self.assertEqual(odom.header.stamp, stamp)
        self.assertEqual(transform.header, odom.header)
        self.assertEqual(odom.header.frame_id, "odom")
        self.assertEqual(odom.child_frame_id, "base_footprint")
        self.assertEqual(transform.child_frame_id, odom.child_frame_id)
        self.assertAlmostEqual(odom.pose.pose.position.x, 1.25)
        self.assertAlmostEqual(odom.pose.pose.position.y, -0.5)
        self.assertAlmostEqual(odom.pose.pose.orientation.z, math.sin(1.57 / 2))
        self.assertAlmostEqual(odom.pose.pose.orientation.w, math.cos(1.57 / 2))
        self.assertEqual(transform.transform.translation.x, odom.pose.pose.position.x)
        self.assertEqual(transform.transform.translation.y, odom.pose.pose.position.y)
        self.assertEqual(transform.transform.rotation, odom.pose.pose.orientation)
        self.assertAlmostEqual(odom.twist.twist.linear.x, 0.2)
        self.assertAlmostEqual(odom.twist.twist.linear.y, -0.1)
        self.assertAlmostEqual(odom.twist.twist.angular.z, 0.3)

    def test_disabling_tf_preserves_odometry_publication(self):
        node = self.make_node(publish_tf=False)
        self.assertIsNone(node._tf_broadcaster)
        node._odom_pub = RecordingPublisher()
        payload = protocol.ODOM_STRUCT.pack(100, 200, 0, 50, 25, -100)
        node._dispatch(protocol.CMD_ODOM, payload)
        self.assertEqual(len(node._odom_pub.messages), 1)
        self.assertAlmostEqual(node._odom_pub.messages[0].pose.pose.position.x, 0.1)


    def test_lost_task_heartbeat_stops_without_rearming_on_late_tick(self):
        node = self.make_node()
        node._task_fault = RecordingPublisher()
        with patch.object(bridge.time, "monotonic", return_value=10.0) as clock:
            node._on_mode(UInt8(data=2))
            clock.return_value = 10.2
            node._on_task_tick(bridge.Empty())
            clock.return_value = 10.499
            node._send_heartbeat()
            self.assertEqual(node._mode, 2)
            clock.return_value = 10.5
            node._send_heartbeat()
            node._on_task_tick(bridge.Empty())
        self.assertEqual(node._mode, 3)
        self.assertEqual(len(node._task_fault.messages), 1)
        self.assertEqual(node._ser.frames[-2:], [
            protocol.pack_set_mode(3), protocol.pack_set_vel(0, 0, 0),
        ])
        node._on_arm_seq(UInt8(data=1))
        self.assertNotIn(protocol.CMD_ARM_SEQ, [cmd for cmd, _ in self.commands(node)])

    def test_late_tick_cannot_revive_expired_task_before_timer_fires(self):
        node = self.make_node()
        with patch.object(bridge.time, "monotonic", return_value=10.0) as clock:
            node._on_mode(UInt8(data=2))
            clock.return_value = 10.3
            node._on_task_tick(bridge.Empty())
            self.assertEqual(node._mode, 3)

    def test_task_deadline_is_inclusive_before_next_heartbeat(self):
        node = self.make_node()
        with patch.object(bridge.time, "monotonic", return_value=2.0) as clock:
            node._on_mode(UInt8(data=2))
            clock.return_value = 2.299
            node._send_heartbeat()
            self.assertEqual(node._mode, 2)
            clock.return_value = 2.300
            node._send_heartbeat()
            self.assertEqual(node._mode, 3)

    def test_only_complete_feedback_renews_return_deadline(self):
        node = self.make_node()
        ser = node._ser
        feedback = protocol.pack_frame(protocol.CMD_LINE, protocol.LINE_STRUCT.pack(0, 1, 0))
        with patch.object(bridge.time, "monotonic", return_value=0.0) as clock:
            samples = iter([(0.25, feedback), (0.549, feedback[:-1]), (0.55, b"")])

            def receive(_size):
                clock.return_value, data = next(samples)
                return data

            ser.read = Mock(side_effect=receive)
            node._read_loop()
        self.assertEqual(ser.read.call_count, 3)
        self.assertFalse(ser.is_open)
        self.assertEqual(ser.frames, [protocol.pack_set_mode(3), protocol.pack_set_vel(0, 0, 0)])

    def test_read_failure_stops_both_directions(self):
        node = self.make_node()
        node._task_fault = RecordingPublisher()
        ser = node._ser
        ser.read = Mock(side_effect=OSError("lost UART"))
        node._read_loop()
        node._send_heartbeat()
        self.assertFalse(ser.is_open)
        self.assertIsNone(node._ser)
        self.assertEqual(len(node._task_fault.messages), 1)
        self.assertEqual(ser.frames, [protocol.pack_set_mode(3), protocol.pack_set_vel(0, 0, 0)])

    def test_noise_cannot_keep_broken_return_channel_alive(self):
        node = self.make_node()
        ser = node._ser
        ser.read = Mock(side_effect=[b"noise", b"noise", b"noise"])
        with patch.object(bridge.time, "monotonic", return_value=0.0) as clock:
            def receive(_size):
                clock.return_value += 0.15
                return b"noise"
            ser.read.side_effect = receive
            node._read_loop()
        self.assertEqual(ser.read.call_count, 2)
        self.assertFalse(ser.is_open)
        self.assertFalse(node._running)

    def test_write_error_or_short_write_latches_link_off(self):
        for failure in (OSError("timeout"), 1):
            with self.subTest(failure=failure):
                node = self.make_node()
                ser = node._ser
                node._task_fault = RecordingPublisher()
                ser.write = Mock(side_effect=[failure, OSError("bad link"), 11])
                node._send_heartbeat()
                node._on_cmd_vel(velocity(0.2))
                node._send_velocity()
                self.assertFalse(ser.is_open)
                self.assertEqual(len(node._task_fault.messages), 1)
                self.assertEqual([c.args[0] for c in ser.write.call_args_list], [
                    protocol.pack_heartbeat(), protocol.pack_set_mode(3),
                    protocol.pack_set_vel(0, 0, 0),
                ])

    def test_invalid_feedback_does_not_complete_actions(self):
        node = self.make_node()
        node._arm_state_pub = RecordingPublisher()
        node._voice_done_pub = RecordingPublisher()
        for raw in (b"\x02\x01\x01", b"\x01\x01\x02", b"\x00\x07\x01"):
            node._dispatch(protocol.CMD_ARM_STATE, raw)
        for raw in (b"", b"\xff", b"\x01\x01"):
            node._dispatch(protocol.CMD_VOICE_DONE, raw)
        self.assertFalse(node._arm_state_pub.messages)
        self.assertFalse(node._voice_done_pub.messages)


if __name__ == "__main__":
    unittest.main()

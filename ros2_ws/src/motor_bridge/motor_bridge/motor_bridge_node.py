import math
import threading
import time

import rclpy
from geometry_msgs.msg import Quaternion, TransformStamped, Twist
from nav_msgs.msg import Odometry
from rclpy.clock import Clock, ClockType
from rclpy.node import Node
from std_msgs.msg import Bool, Empty, Float32, String, UInt8, UInt8MultiArray
from tf2_ros import TransformBroadcaster

from . import protocol

try:
    import serial
    from serial import SerialException
except ImportError:  # pragma: no cover
    serial = None
    SerialException = OSError  # type: ignore[misc, assignment]


def yaw_to_quat(yaw: float) -> Quaternion:
    quat = Quaternion()
    quat.z = math.sin(yaw / 2.0)
    quat.w = math.cos(yaw / 2.0)
    return quat


def to_i16_milli(value: float) -> int:
    # 先限制缩放结果再转整数，避免有限但极大的输入在 *1000 后溢出。
    return int(max(-32768.0, min(32767.0, value * 1000.0)))


class MotorBridge(Node):
    """串口桥：cmd_vel（含横移 linear.y）下行；里程计等上行。"""

    # 为 500 ms 设计目标预留轮询和通信时间。主机调度和实际制动还需单独测量。
    HEARTBEAT_PERIOD = 0.1
    TASK_TIMEOUT = 0.3
    RX_TIMEOUT = 0.3
    UART_TIMEOUT = 0.05

    def __init__(self) -> None:
        super().__init__("motor_bridge")
        self.declare_parameter("port", "/dev/ttyAMA2")
        self.declare_parameter("baud", 115200)
        self.declare_parameter("cmd_rate", 20.0)
        self.declare_parameter("cmd_timeout", 0.25)
        self.declare_parameter("publish_odom_tf", True)

        rate = float(self.get_parameter("cmd_rate").value)
        self._cmd_timeout = float(self.get_parameter("cmd_timeout").value)
        if not math.isfinite(rate) or rate <= 0:
            raise ValueError("cmd_rate 必须是有限正数")
        if not math.isfinite(self._cmd_timeout) or self._cmd_timeout <= 0:
            raise ValueError("cmd_timeout 必须是有限正数")

        port = str(self.get_parameter("port").value)
        baud = int(self.get_parameter("baud").value)
        self._mock = port.lower() in ("mock", "none", "")
        self._write_lock = threading.Lock()
        self._parser = protocol.FrameParser(mcu_feedback=True)
        self._last_task_tick = None
        self._last_cmd = Twist()
        self._last_cmd_at = None
        self._mode = 1
        self._ser = None
        self._reader = None
        self._running = True

        self._odom_pub = self.create_publisher(Odometry, "odom", 10)
        self._tf_broadcaster = (
            TransformBroadcaster(self)
            if self.get_parameter("publish_odom_tf").value
            else None
        )
        self._line_err_pub = self.create_publisher(Float32, "line/error_mm", 10)
        self._on_line_pub = self.create_publisher(Bool, "line/on_line", 10)
        self._station_pub = self.create_publisher(UInt8, "line/station", 10)
        self._obstacle_pub = self.create_publisher(String, "obstacle/status", 10)
        self._arm_busy_pub = self.create_publisher(Bool, "arm/busy", 10)
        self._arm_ok_pub = self.create_publisher(Bool, "arm/ok", 10)
        # 单条消息保留序列号与结果，避免分开话题的到达顺序导致误判。
        self._arm_state_pub = self.create_publisher(UInt8MultiArray, "arm/state", 10)
        self._voice_done_pub = self.create_publisher(UInt8, "voice/done", 10)
        self._ack_pub = self.create_publisher(String, "mcu/ack", 10)

        self._task_fault = self.create_publisher(Empty, "mcu/task_fault", 10)
        self.create_subscription(Empty, "mcu/task_keepalive", self._on_task_tick, 1)
        # Do not replay a queue of old velocities after an executor delay.
        self.create_subscription(Twist, "cmd_vel", self._on_cmd_vel, 1)
        self.create_subscription(UInt8, "mcu/mode", self._on_mode, 10)
        self.create_subscription(UInt8, "arm/seq", self._on_arm_seq, 10)
        self.create_subscription(UInt8, "voice/play", self._on_voice, 10)

        steady = Clock(clock_type=ClockType.STEADY_TIME)
        self.create_timer(1.0 / rate, self._send_velocity, clock=steady)
        self.create_timer(self.HEARTBEAT_PERIOD, self._send_heartbeat, clock=steady)

        if self._mock:
            self.get_logger().warn("mock 模式不打开串口，只记录 cmd_vel")
            return
        if serial is None:
            raise RuntimeError("缺少 pyserial，请安装 python3-serial")
        self._ser = serial.Serial(
            port, baud, timeout=self.UART_TIMEOUT, write_timeout=self.UART_TIMEOUT, exclusive=True
        )
        try:
            self._write(protocol.pack_set_vel(0, 0, 0))
            self._write(protocol.pack_set_mode(1))
            if not self._running:
                raise RuntimeError("初始停车或模式写入失败")
            self._reader = threading.Thread(target=self._read_loop, daemon=True)
            self._reader.start()
        except BaseException:
            self._close_link()
            raise
        self.get_logger().info(f"串口已打开 {port} @ {baud}")

    def _close_link(self) -> bool:
        """Detach exactly once and try both stop frames even if one fails."""
        with self._write_lock:
            if not self._running:
                return False
            self._running = False
            ser, self._ser = self._ser, None
            if ser is not None:
                for frame in (protocol.pack_set_mode(3), protocol.pack_set_vel(0, 0, 0)):
                    try:
                        ser.write(frame)
                    except (SerialException, OSError, TypeError, ValueError):
                        # A closed wire cannot guarantee delivery. Stop heartbeats.
                        continue
                try:
                    ser.close()
                except (SerialException, OSError, TypeError, ValueError):
                    pass
        return True

    def _link_failed(self, reason: str) -> None:
        if not self._close_link():
            return
        if self.context.ok():
            self.get_logger().error(f"串口通信故障，已停止下发。检查设备后重启桥接器。{reason}")
            self._task_fault.publish(Empty())

    def destroy_node(self):
        self._close_link()
        if self._reader is not None and self._reader.is_alive():
            self._reader.join(timeout=0.5)
        return super().destroy_node()

    def _task_expired(self, now: float) -> bool:
        if self._mode != 2 or (self._last_task_tick is not None
                               and now < self._last_task_tick + self.TASK_TIMEOUT):
            return False
        self._on_mode(UInt8(data=3))
        self.get_logger().error("循迹任务保活超时，已请求急停")
        return True

    def _on_task_tick(self, _msg: Empty) -> None:
        now = time.monotonic()
        # A late heartbeat must never restart motion or override a stop.
        if self._mode == 2 and not self._task_expired(now):
            self._last_task_tick = now

    def _on_cmd_vel(self, msg: Twist) -> None:
        if self._mode != 1:
            return
        if not all(math.isfinite(value) for value in (
            msg.linear.x, msg.linear.y, msg.angular.z
        )):
            self._clear_velocity()
            self._write(protocol.pack_set_vel(0, 0, 0))
            self.get_logger().warning("忽略非有限 cmd_vel，已清零速度")
            return
        self._last_cmd = msg
        # 不使用可暂停/回退的 ROS 仿真时钟来判断指令新鲜度。
        self._last_cmd_at = time.monotonic()

    def _clear_velocity(self) -> None:
        self._last_cmd = Twist()
        self._last_cmd_at = None

    def _on_mode(self, msg: UInt8) -> None:
        mode = int(msg.data)
        if mode not in (0, 1, 2, 3):
            self.get_logger().warning(f"忽略未知模式 {mode}")
            return
        previous = self._mode
        if mode != previous:
            self._last_task_tick = time.monotonic() if mode == 2 else None
            self._clear_velocity()
            if mode != 3:
                self._write(protocol.pack_set_vel(0, 0, 0))
        self._mode = mode
        # 循迹时 RA8 忽略速度帧。先发模式 3，避免急停等待额外一次串口写。
        self._write(protocol.pack_set_mode(self._mode))
        if mode == 3 and previous != 3:
            self._write(protocol.pack_set_vel(0, 0, 0))
            if self._running:
                self._task_fault.publish(Empty())

    def _on_arm_seq(self, msg: UInt8) -> None:
        if self._mode != 3 and msg.data in (0, 1, 2):
            self._write(protocol.pack_arm_seq(int(msg.data)))

    def _on_voice(self, msg: UInt8) -> None:
        if msg.data != 0xFF:
            self._write(protocol.pack_voice_index(int(msg.data)))

    def _send_velocity(self) -> None:
        if self._mode != 1:
            return
        if (
            self._last_cmd_at is None
            or time.monotonic() - self._last_cmd_at >= self._cmd_timeout
        ):
            self._clear_velocity()
        vx = to_i16_milli(self._last_cmd.linear.x)
        vy = to_i16_milli(self._last_cmd.linear.y)
        wz = to_i16_milli(self._last_cmd.angular.z)
        frame = protocol.pack_set_vel(vx, vy, wz)
        if self._mock:
            self.get_logger().info(f"mock SET_VEL vx={vx} vy={vy} wz={wz} {frame.hex()}")
            return
        self._write(frame)

    def _send_heartbeat(self) -> None:
        if not self._task_expired(time.monotonic()):
            self._write(protocol.pack_heartbeat())

    def _write(self, frame: bytes) -> None:
        try:
            with self._write_lock:
                if self._ser is None or not self._running:
                    return
                if self._ser.write(frame) != len(frame):
                    raise OSError("串口帧未完整写入")
        except (SerialException, OSError, TypeError, ValueError) as exc:
            self._link_failed(str(exc))

    def _read_loop(self) -> None:
        last_rx = time.monotonic()
        try:
            while self._running:
                ser = self._ser
                if ser is None:
                    break
                data = ser.read(256)
                if not self._running:
                    return
                now = time.monotonic()
                if now >= last_rx + self.RX_TIMEOUT:
                    self._link_failed(f"{self.RX_TIMEOUT * 1000:g} ms 内没有收到完整遥测或 ACK")
                    return
                for cmd, payload in self._parser.feed(data):
                    if not self._running:
                        return
                    self._dispatch(cmd, payload)
                    last_rx = now
        except Exception as exc:
            # Losing the reader (including a publisher error) must also stop TX.
            self._link_failed(str(exc))

    def _dispatch(self, cmd: int, payload: bytes) -> None:
        if cmd == protocol.CMD_ACK:
            msg = String()
            msg.data = payload.hex()
            self._ack_pub.publish(msg)
        elif cmd == protocol.CMD_ODOM and len(payload) == protocol.ODOM_STRUCT.size:
            self._publish_odom(payload, legacy=False)
        elif cmd == protocol.CMD_ODOM and len(payload) == protocol.ODOM_STRUCT_LEGACY.size:
            self._publish_odom(payload, legacy=True)
        elif cmd == protocol.CMD_LINE and len(payload) == protocol.LINE_STRUCT.size:
            err, on_line, station = protocol.LINE_STRUCT.unpack(payload)
            self._line_err_pub.publish(Float32(data=float(err)))
            self._on_line_pub.publish(Bool(data=bool(on_line)))
            self._station_pub.publish(UInt8(data=station))
        elif cmd == protocol.CMD_OBSTACLE and len(payload) == protocol.OBSTACLE_STRUCT.size:
            front, left, right, state = protocol.OBSTACLE_STRUCT.unpack(payload)
            msg = String()
            msg.data = f"front={front},left={left},right={right},state={state}"
            self._obstacle_pub.publish(msg)
        elif cmd == protocol.CMD_ARM_STATE and len(payload) == protocol.ARM_STATE_STRUCT.size:
            busy, last_seq, ok = protocol.ARM_STATE_STRUCT.unpack(payload)
            if busy > 1 or ok > 1 or last_seq not in (0, 1, 2, 0xFF):
                return
            self._arm_state_pub.publish(UInt8MultiArray(data=[busy, last_seq, ok]))
            self._arm_busy_pub.publish(Bool(data=bool(busy)))
            self._arm_ok_pub.publish(Bool(data=bool(ok)))
        elif cmd == protocol.CMD_VOICE_DONE and len(payload) == 1 and payload[0] != 0xFF:
            self._voice_done_pub.publish(UInt8(data=payload[0]))

    def _publish_odom(self, payload: bytes, legacy: bool) -> None:
        if legacy:
            x_mm, y_mm, theta_mrad, vx_mm_s, w_mrad_s = protocol.ODOM_STRUCT_LEGACY.unpack(
                payload
            )
            vy_mm_s = 0
        else:
            x_mm, y_mm, theta_mrad, vx_mm_s, vy_mm_s, w_mrad_s = protocol.ODOM_STRUCT.unpack(
                payload
            )
        msg = Odometry()
        msg.header.stamp = self.get_clock().now().to_msg()
        msg.header.frame_id = "odom"
        msg.child_frame_id = "base_footprint"
        msg.pose.pose.position.x = x_mm / 1000.0
        msg.pose.pose.position.y = y_mm / 1000.0
        msg.pose.pose.orientation = yaw_to_quat(theta_mrad / 1000.0)
        msg.twist.twist.linear.x = vx_mm_s / 1000.0
        msg.twist.twist.linear.y = vy_mm_s / 1000.0
        msg.twist.twist.angular.z = w_mrad_s / 1000.0
        self._odom_pub.publish(msg)
        if self._tf_broadcaster is not None:
            transform = TransformStamped()
            transform.header = msg.header
            transform.child_frame_id = msg.child_frame_id
            transform.transform.translation.x = msg.pose.pose.position.x
            transform.transform.translation.y = msg.pose.pose.position.y
            transform.transform.rotation = msg.pose.pose.orientation
            self._tf_broadcaster.sendTransform(transform)


def main(args=None) -> None:
    rclpy.init(args=args)
    node = None
    try:
        node = MotorBridge()
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            if node is not None:
                node.destroy_node()
        finally:
            if rclpy.ok():
                rclpy.shutdown()


if __name__ == "__main__":
    main()

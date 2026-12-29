import math
import threading
import time

import rclpy
from geometry_msgs.msg import Quaternion, TransformStamped, Twist
from nav_msgs.msg import Odometry
from rclpy.node import Node
from std_msgs.msg import Bool, Float32, String, UInt8, UInt8MultiArray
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

    # MCU 的通信超时为 500 ms；任务模式也必须保持足够频率的心跳。
    HEARTBEAT_PERIOD = 0.1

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
        self._parser = protocol.FrameParser()
        self._last_cmd = Twist()
        self._last_cmd_at = None
        self._mode = 1
        self._ser = None
        self._reader = None
        self._running = True

        if not self._mock:
            if serial is None:
                raise RuntimeError("缺少 pyserial：sudo apt install python3-serial")
            self._ser = serial.Serial(port, baud, timeout=0.1)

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

        self.create_subscription(Twist, "cmd_vel", self._on_cmd_vel, 10)
        self.create_subscription(UInt8, "mcu/mode", self._on_mode, 10)
        self.create_subscription(UInt8, "arm/seq", self._on_arm_seq, 10)
        self.create_subscription(UInt8, "voice/play", self._on_voice, 10)

        self.create_timer(1.0 / rate, self._send_velocity)
        self.create_timer(self.HEARTBEAT_PERIOD, self._send_heartbeat)

        if not self._mock:
            self._reader = threading.Thread(target=self._read_loop, daemon=True)
            self._reader.start()
            # 清除 MCU 中上一会话可能留下的速度，再进入遥控模式。
            self._write(protocol.pack_set_vel(0, 0, 0))
            self._write(protocol.pack_set_mode(1))
            self.get_logger().info(f"串口已打开 {port} @ {baud}（麦轮 SET_VEL=vx,vy,wz）")
        else:
            self.get_logger().warn("mock 模式：不打开串口，只记录 cmd_vel")

    def destroy_node(self):
        self._running = False
        ser = self._ser
        self._ser = None
        try:
            if ser is not None and ser.is_open:
                with self._write_lock:
                    ser.write(protocol.pack_set_mode(0))
                    ser.write(protocol.pack_set_vel(0, 0, 0))
        except Exception:
            pass
        try:
            if ser is not None and ser.is_open:
                ser.close()
        except Exception:
            pass
        if self._reader is not None and self._reader.is_alive():
            self._reader.join(timeout=0.5)
        super().destroy_node()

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
        if mode != self._mode:
            self._clear_velocity()
            self._write(protocol.pack_set_vel(0, 0, 0))
        self._mode = mode
        self._write(protocol.pack_set_mode(self._mode))

    def _on_arm_seq(self, msg: UInt8) -> None:
        self._write(protocol.pack_arm_seq(int(msg.data)))

    def _on_voice(self, msg: UInt8) -> None:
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
        self._write(protocol.pack_heartbeat())

    def _write(self, frame: bytes) -> None:
        ser = self._ser
        if ser is None or not self._running:
            return
        try:
            with self._write_lock:
                if self._ser is None:
                    return
                ser.write(frame)
        except (SerialException, OSError, TypeError, ValueError):
            pass

    def _read_loop(self) -> None:
        while self._running:
            ser = self._ser
            if ser is None:
                break
            try:
                data = ser.read(256)
            except (SerialException, OSError, TypeError, ValueError):
                break
            if not data:
                continue
            for cmd, payload in self._parser.feed(data):
                if not self._running:
                    break
                self._dispatch(cmd, payload)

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
            self._arm_state_pub.publish(UInt8MultiArray(data=[busy, last_seq, ok]))
            self._arm_busy_pub.publish(Bool(data=bool(busy)))
            self._arm_ok_pub.publish(Bool(data=bool(ok)))
        elif cmd == protocol.CMD_VOICE_DONE and len(payload) >= 1:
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
    node = MotorBridge()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            node.destroy_node()
        except Exception:
            pass
        try:
            if rclpy.ok():
                rclpy.shutdown()
        except Exception:
            pass


if __name__ == "__main__":
    main()

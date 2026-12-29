import math
import time
from enum import Enum, auto

import rclpy
from rclpy.node import Node
from std_msgs.msg import Bool, String, UInt8
from std_srvs.srv import Trigger


class State(Enum):
    IDLE = auto()
    LINE_TO_PICKUP = auto()
    WAIT_ANNOUNCE = auto()
    PICK = auto()
    LINE_TO_DROP = auto()
    PLACE = auto()
    LINE_HOME = auto()
    DONE = auto()
    FAILED = auto()


class Orchestrator(Node):
    """循迹取货 → 播报 → 抓取 → 投放 → 返航，所有外部等待均有期限。"""

    STATION_PICKUP = 1
    STATION_DROP = 2
    STATION_HOME = 3
    ANNOUNCE_INDEX = {"arrive_pickup": 1, "arrive_drop": 3}

    def __init__(self) -> None:
        super().__init__("orchestrator")
        self.declare_parameter("voice_timeout", 20.0)
        self.declare_parameter("arm_timeout", 20.0)
        self.declare_parameter("service_timeout", 2.0)
        self._mode_pub = self.create_publisher(UInt8, "mcu/mode", 10)
        self._voice_pub = self.create_publisher(String, "voice/say", 10)
        self.create_subscription(Bool, "start_delivery", self._on_start, 10)
        self.create_subscription(UInt8, "line/station", self._on_station, 10)
        self.create_subscription(UInt8, "voice/done", self._on_voice_done, 10)
        self._arm_pick = self.create_client(Trigger, "arm/pick")
        self._arm_place = self.create_client(Trigger, "arm/place")
        self._state = State.IDLE
        self._station = 0
        self._pending_after_voice = None
        self._expected_voice = None
        self._voice_deadline = None
        self._arm_future = None
        self._arm_client = None
        self._arm_service_deadline = None
        self._arm_deadline = None
        self.create_timer(0.05, self._tick)
        self.get_logger().info("就绪：向 /start_delivery 发 true 开始取货闭环")

    def _timeout(self, name: str) -> float:
        value = float(self.get_parameter(name).value)
        if not math.isfinite(value) or value <= 0:
            raise ValueError(f"{name} 必须为有限正数")
        return value

    def _on_start(self, msg: Bool) -> None:
        if msg.data and self._state in (State.IDLE, State.FAILED):
            self._clear_pending()
            self.get_logger().info("出发：循迹前往取货点")
            self._station = 0
            self._mode_pub.publish(UInt8(data=2))
            self._state = State.LINE_TO_PICKUP

    def _on_station(self, msg: UInt8) -> None:
        self._station = int(msg.data)

    def _on_voice_done(self, msg: UInt8) -> None:
        if (self._state != State.WAIT_ANNOUNCE
                or msg.data != self._expected_voice
                or self._pending_after_voice is None):
            return
        if time.monotonic() >= self._voice_deadline:
            self._fail("等待到站播报超时")
            return
        nxt = self._pending_after_voice
        self._pending_after_voice = None
        self._expected_voice = None
        self._voice_deadline = None
        nxt()

    def _say(self, key: str) -> None:
        self._voice_pub.publish(String(data=key))

    def _wait_for_announcement(self, key: str, callback) -> None:
        try:
            deadline = time.monotonic() + self._timeout("voice_timeout")
        except ValueError as exc:
            self._fail(str(exc))
            return
        self._pending_after_voice = callback
        self._expected_voice = self.ANNOUNCE_INDEX[key]
        self._voice_deadline = deadline
        self._state = State.WAIT_ANNOUNCE
        self._say(key)

    def _call_arm(self, client) -> None:
        try:
            self._arm_service_deadline = time.monotonic() + self._timeout("service_timeout")
        except ValueError as exc:
            self._fail(str(exc))
            return
        self._arm_client = client
        self._try_call_arm()

    def _try_call_arm(self) -> None:
        if self._arm_client is None:
            return
        try:
            if time.monotonic() >= self._arm_service_deadline:
                self._fail("机械臂服务不可用")
                return
            if not self._arm_client.service_is_ready():
                return
            timeout = self._timeout("arm_timeout")
            self._arm_future = self._arm_client.call_async(Trigger.Request())
            self._arm_deadline = time.monotonic() + timeout
            self._arm_client = None
            self._arm_service_deadline = None
        except Exception as exc:
            self._fail(f"调用机械臂服务失败：{exc}")

    def _arm_done(self) -> bool:
        self._try_call_arm()
        future = self._arm_future
        if future is None:
            return False
        if time.monotonic() >= self._arm_deadline:
            self._fail("等待机械臂服务响应超时")
            return False
        if not future.done():
            return False
        self._arm_future = None
        self._arm_deadline = None
        try:
            if future.cancelled():
                self._fail("机械臂服务请求已取消")
                return False
            result = future.result()
            if result is None or not result.success:
                self._fail(result.message if result is not None else "机械臂服务返回空响应")
                return False
        except Exception as exc:
            self._fail(f"机械臂服务响应异常：{exc}")
            return False
        return True

    def _clear_pending(self) -> None:
        self._pending_after_voice = None
        self._expected_voice = None
        self._voice_deadline = None
        future = self._arm_future
        self._arm_future = None
        self._arm_client = None
        self._arm_service_deadline = None
        self._arm_deadline = None
        if future is not None and not future.done():
            # Local cancellation does not claim to cancel physical arm motion.
            future.cancel()

    def _fail(self, reason: str = "任务失败") -> None:
        self._clear_pending()
        self._mode_pub.publish(UInt8(data=3))
        self._state = State.FAILED
        self.get_logger().error(f"{reason}，已急停；排查后可重新发送 start_delivery")

    def _start_pick(self) -> None:
        self.get_logger().info("开始抓取")
        self._state = State.PICK
        self._call_arm(self._arm_pick)

    def _start_place(self) -> None:
        self.get_logger().info("开始投放")
        self._state = State.PLACE
        self._call_arm(self._arm_place)

    def _tick(self) -> None:
        if self._state == State.WAIT_ANNOUNCE:
            if self._voice_deadline is not None and time.monotonic() >= self._voice_deadline:
                self._fail("等待到站播报超时")
            return

        if self._state == State.LINE_TO_PICKUP and self._station == self.STATION_PICKUP:
            self._mode_pub.publish(UInt8(data=0))
            self._wait_for_announcement("arrive_pickup", self._start_pick)

        elif self._state == State.PICK and self._arm_done():
            self._say("pick_done")
            self.get_logger().info("抓取完成，前往投放点")
            self._station = 0
            self._mode_pub.publish(UInt8(data=2))
            self._state = State.LINE_TO_DROP

        elif self._state == State.LINE_TO_DROP and self._station == self.STATION_DROP:
            self._mode_pub.publish(UInt8(data=0))
            self._wait_for_announcement("arrive_drop", self._start_place)

        elif self._state == State.PLACE and self._arm_done():
            self._say("place_done")
            self._say("returning")
            self.get_logger().info("投放完成，返航")
            self._station = 0
            self._mode_pub.publish(UInt8(data=2))
            self._state = State.LINE_HOME

        elif self._state == State.LINE_HOME and self._station == self.STATION_HOME:
            self._mode_pub.publish(UInt8(data=0))
            self._say("home")
            self._state = State.DONE

        if self._state == State.DONE:
            self.get_logger().info("一次取货闭环完成")
            self._state = State.IDLE

    def destroy_node(self):
        self._clear_pending()
        return super().destroy_node()


def main(args=None) -> None:
    rclpy.init(args=args)
    node = Orchestrator()
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == "__main__":
    main()

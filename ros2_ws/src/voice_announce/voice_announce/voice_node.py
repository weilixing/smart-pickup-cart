"""Non-blocking FIFO speech requests with Trigger service compatibility."""

import math
import time
from collections import deque
from dataclasses import dataclass

import rclpy
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.clock import Clock, ClockType
from rclpy.node import Node
from rclpy.task import Future
from std_msgs.msg import Empty, String, UInt8
from std_srvs.srv import Trigger

# 与 RA8 / SYN6288 预置语编号约定一致
PHRASES = {
    "arrive_pickup": 1,
    "pick_done": 2,
    "arrive_drop": 3,
    "place_done": 4,
    "returning": 5,
    "home": 6,
}


@dataclass
class _Speech:
    index: int
    future: Future
    deadline: float = 0.0


class VoiceAnnounce(Node):
    def __init__(self) -> None:
        super().__init__("voice_announce")
        self.declare_parameter("timeout", 8.0)
        self.declare_parameter("queue_size", 16)
        self._pub = self.create_publisher(UInt8, "voice/play", 10)
        self.create_subscription(UInt8, "voice/done", self._on_done, 10)
        self.create_subscription(String, "voice/say", self._on_say, 10)
        self.create_subscription(Empty, "mcu/task_fault", self._on_task_fault, 1)
        self._service_group = ReentrantCallbackGroup()
        self.create_service(
            Trigger, "voice/test", self._on_test, callback_group=self._service_group,
        )
        self._queue = deque()
        self._active = None
        self._faulted = False
        # Watchdog callbacks must still run if /clock pauses or rolls back.
        self.create_timer(0.02, self._tick, clock=Clock(clock_type=ClockType.STEADY_TIME))

    def _on_done(self, msg: UInt8) -> None:
        speech = self._active
        if speech is not None and time.monotonic() >= speech.deadline:
            self._tick()
            return
        if speech is None or msg.data != speech.index:
            return
        self._active = None
        if not speech.future.done():
            speech.future.set_result((True, "播报完成"))
        # The next item starts on a later timer tick, not inside this callback.
        # DONE contains only an index: arbitrary duplicate old DONE frames
        # cannot be distinguished from a later playback of the same index.

    def _on_say(self, msg: String) -> None:
        key = msg.data.strip()
        if key not in PHRASES:
            self.get_logger().warn(f"未知提示语键：{key}")
            return
        self.play(key)

    async def _on_test(self, _req, response):
        response.success, response.message = await self.play("arrive_pickup")
        return response

    def play(self, key: str) -> Future:
        """Queue exactly one playback; completion never blocks a ROS callback."""
        future = Future()
        if self._faulted:
            message = "语音节点已锁定。检查 RA8/语音模块后重启 voice_announce"
        elif key not in PHRASES:
            message = f"未知提示语键：{key}"
        elif len(self._queue) + int(self._active is not None) >= int(self.get_parameter("queue_size").value):
            message = "语音队列已满，未接受此次播报"
        else:
            self._queue.append(_Speech(PHRASES[key], future))
            return future
        self.get_logger().warn(message)
        future.set_result((False, message))
        return future

    def _fail_all(self, message: str) -> None:
        items = list(self._queue)
        self._queue.clear()
        if self._active is not None:
            items.insert(0, self._active)
            self._active = None
        for speech in items:
            if not speech.future.done():
                speech.future.set_result((False, message))

    def _on_task_fault(self, _msg: Empty) -> None:
        # An in-flight utterance has no remote cancellation acknowledgement.
        if self._active is not None:
            self._faulted = True
        self._fail_all("任务故障或急停，已清空语音队列")

    def _tick(self) -> None:
        now = time.monotonic()
        if self._active is not None and now >= self._active.deadline:
            self._faulted = True
            message = "播报超时；完成状态未知，已清空队列并锁定。检查 RA8/语音模块后重启 voice_announce"
            self.get_logger().error(message)
            self._fail_all(message)
        if self._faulted or self._active is not None or not self._queue:
            return
        timeout = float(self.get_parameter("timeout").value)
        if not math.isfinite(timeout) or timeout <= 0:
            self._fail_all("timeout 必须为有限正数")
            return
        self._active = self._queue.popleft()
        self._active.deadline = now + timeout
        try:
            self._pub.publish(UInt8(data=self._active.index))
        except Exception as exc:
            self._faulted = True
            self._fail_all(f"发布语音请求失败，{exc}")

    def destroy_node(self):
        self._fail_all("语音节点已停止")
        return super().destroy_node()


def main(args=None) -> None:
    rclpy.init(args=args)
    node = VoiceAnnounce()
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()

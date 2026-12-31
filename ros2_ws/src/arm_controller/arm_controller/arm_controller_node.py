"""Trigger-compatible, non-blocking arm sequence services."""

import math
import time
from dataclasses import dataclass

import rclpy
from rclpy.callback_groups import ReentrantCallbackGroup
from rclpy.clock import Clock, ClockType
from rclpy.node import Node
from rclpy.task import Future
from std_msgs.msg import Empty, UInt8, UInt8MultiArray
from std_srvs.srv import Trigger


@dataclass
class _Action:
    seq_id: int
    label: str
    future: Future
    deadline: float
    status_timeout: float
    seen_busy: bool = False


class ArmController(Node):
    """Services → /arm/seq; consume atomic [busy, last_seq, ok] feedback."""

    SEQ_HOME = 0
    SEQ_PICK = 1
    SEQ_PLACE = 2

    def __init__(self) -> None:
        super().__init__("arm_controller")
        self.declare_parameter("timeout", 15.0)
        self.declare_parameter("status_timeout", 1.0)
        self._seq_pub = self.create_publisher(UInt8, "arm/seq", 10)
        self.create_subscription(UInt8MultiArray, "arm/state", self._on_state, 10)
        self.create_subscription(Empty, "mcu/task_fault", self._on_task_fault, 1)
        # Awaiting a Future yields the executor. Services must not hold the
        # mutually exclusive group used by the feedback subscription/timer.
        self._service_group = ReentrantCallbackGroup()
        for name, seq_id, label in (
            ("pick", self.SEQ_PICK, "抓取"),
            ("place", self.SEQ_PLACE, "投放"),
            ("home", self.SEQ_HOME, "回零"),
        ):
            self.create_service(
                Trigger, f"arm/{name}", self._make_handler(seq_id, label),
                callback_group=self._service_group,
            )
        self._pending = None
        self._busy = False
        self._last_state_at = None
        self._faulted = False
        # Watchdog callbacks must still run if /clock pauses or rolls back.
        self.create_timer(0.02, self._check_timeout, clock=Clock(clock_type=ClockType.STEADY_TIME))

    def _on_state(self, msg: UInt8MultiArray) -> None:
        if (len(msg.data) != 3 or msg.data[0] not in (0, 1)
                or msg.data[1] not in (self.SEQ_HOME, self.SEQ_PICK, self.SEQ_PLACE)
                or msg.data[2] not in (0, 1)):
            self.get_logger().warn("忽略无效 arm/state，期望 [busy,last_seq,ok]")
            return
        busy, last_seq, ok = msg.data
        # A new sample must not silently erase a preceding gap in feedback.
        self._check_timeout()
        self._busy = bool(busy)
        self._last_state_at = time.monotonic()
        action = self._pending
        if action is None or last_seq != action.seq_id:
            return
        if busy:
            action.seen_busy = True
        elif action.seen_busy:
            self._finish(bool(ok), f"{action.label}{'完成' if ok else '失败'}")

    def _finish(self, success: bool, message: str) -> None:
        action = self._pending
        self._pending = None
        if action is not None and not action.future.done():
            action.future.set_result((success, message))

    def _fault(self, reason: str) -> None:
        # No request ID or cancellation ACK. Never reuse a late result.
        self._faulted = True
        message = f"{reason}，动作结果未知，已锁定。检查 RA8/机械臂后重启 arm_controller"
        self.get_logger().error(message)
        self._finish(False, message)

    def _on_task_fault(self, _msg: Empty) -> None:
        if self._pending is not None:
            self._fault("任务故障或急停")
        self._last_state_at = None

    def _check_timeout(self) -> None:
        action = self._pending
        if action is None:
            return
        now = time.monotonic()
        if now >= action.deadline:
            self._fault(f"{action.label}超时")
        elif now - self._last_state_at >= action.status_timeout:
            self._fault("机械臂状态反馈超时")

    def _make_handler(self, seq_id: int, label: str):
        async def _handler(_request, response):
            if self._faulted:
                response.success = False
                response.message = "机械臂已锁定。检查 RA8/机械臂后重启 arm_controller"
                return response
            if self._pending is not None or self._busy:
                response.success = False
                response.message = "机械臂忙，拒绝并发动作"
                return response
            timeout = float(self.get_parameter("timeout").value)
            status_timeout = float(self.get_parameter("status_timeout").value)
            if not all(math.isfinite(value) and value > 0 for value in (timeout, status_timeout)):
                response.success = False
                response.message = "timeout/status_timeout 必须为有限正数"
                return response
            now = time.monotonic()
            if self._last_state_at is None or now - self._last_state_at >= status_timeout:
                response.success = False
                response.message = "机械臂状态不可用或已过期，请检查 arm/state 与 RA8 通信"
                return response
            future = Future()
            self._pending = _Action(seq_id, label, future, now + timeout, status_timeout)
            try:
                self._seq_pub.publish(UInt8(data=seq_id))
            except Exception as exc:
                self._fault(f"发布动作失败，{exc}")
            response.success, response.message = await future
            return response

        return _handler

    def destroy_node(self):
        self._finish(False, "机械臂控制节点已停止")
        return super().destroy_node()


def main(args=None) -> None:
    rclpy.init(args=args)
    node = ArmController()
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()

"""Offline ROS executor regressions; no serial port or physical actuator is used.

Run with the project's ROS environment sourced:
    PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -q tests/test_action_nodes.py
"""

import os
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
for package in ("arm_controller", "voice_announce", "task_orchestrator", "motor_bridge"):
    sys.path.insert(0, str(ROOT / "ros2_ws" / "src" / package))

rclpy = pytest.importorskip("rclpy")
from rclpy.executors import SingleThreadedExecutor
from rclpy.node import Node
from rclpy.parameter import Parameter
from rclpy.task import Future
from std_msgs.msg import Bool, Empty, String, UInt8, UInt8MultiArray
from std_srvs.srv import Trigger

from arm_controller.arm_controller_node import ArmController
from task_orchestrator.orchestrator_node import Orchestrator, State
from voice_announce.voice_node import VoiceAnnounce


class _Harness:
    def __init__(self):
        self.executor = SingleThreadedExecutor()
        self.nodes = []
        self.probe = self.add(Node("action_test_probe"))

    def add(self, node):
        self.nodes.append(node)
        self.executor.add_node(node)
        return node

    def until(self, predicate, timeout=2.0):
        deadline = time.monotonic() + timeout
        while not predicate() and time.monotonic() < deadline:
            self.executor.spin_once(timeout_sec=0.01)
        assert predicate(), "ROS condition did not complete within timeout"

    def spin(self, duration=0.06):
        deadline = time.monotonic() + duration
        while time.monotonic() < deadline:
            self.executor.spin_once(timeout_sec=0.01)

    def client(self, name):
        client = self.probe.create_client(Trigger, name)
        self.until(client.service_is_ready)
        return client

    def publisher(self, msg_type, topic):
        publisher = self.probe.create_publisher(msg_type, topic, 10)
        self.until(lambda: publisher.get_subscription_count() > 0)
        return publisher

    def close(self):
        for node in reversed(self.nodes):
            self.executor.remove_node(node)
            node.destroy_node()
        self.executor.shutdown()


@pytest.fixture
def ros(tmp_path, monkeypatch):
    monkeypatch.setenv("ROS_LOG_DIR", str(tmp_path / "ros_logs"))
    if os.environ.get("ROS_DISTRO") == "humble":
        monkeypatch.setenv("ROS_LOCALHOST_ONLY", "1")
    else:
        monkeypatch.setenv("ROS_AUTOMATIC_DISCOVERY_RANGE", "LOCALHOST")
    monkeypatch.setenv("ROS_DOMAIN_ID", str(100 + os.getpid() % 80))
    # A unique namespace keeps these tests away from normal robot topics.
    rclpy.init(args=["--ros-args", "-r", f"__ns:=/action_test_{os.getpid()}",
                     "-p", "port:=mock"])
    harness = _Harness()
    try:
        yield harness
    finally:
        harness.close()
        rclpy.shutdown()


def _set(node, **values):
    results = node.set_parameters([Parameter(name, value=value) for name, value in values.items()])
    assert all(result.successful for result in results)


def _arm(ros, timeout=1.0):
    node = ros.add(ArmController())
    _set(node, timeout=timeout)
    commands = []
    ros.probe.create_subscription(UInt8, "arm/seq", lambda msg: commands.append(msg.data), 10)
    states = ros.publisher(UInt8MultiArray, "arm/state")
    states.publish(UInt8MultiArray(data=[0, 0, 1]))
    ros.until(lambda: node._last_state_at is not None)
    return node, states, commands


@pytest.mark.parametrize("name,seq", [("pick", 1), ("place", 2), ("home", 0)])
def test_arm_completes_with_atomic_matching_busy_then_idle(ros, name, seq):
    _, states, commands = _arm(ros)
    client = ros.client(f"arm/{name}")
    result = client.call_async(Trigger.Request())
    ros.until(lambda: commands == [seq])
    # Previous idle, another sequence and old split topics cannot complete it.
    states.publish(UInt8MultiArray(data=[0, seq, 1]))
    wrong_seq = (seq + 1) % 3
    states.publish(UInt8MultiArray(data=[1, wrong_seq, 1]))
    states.publish(UInt8MultiArray(data=[0, wrong_seq, 1]))
    ros.spin()
    assert not result.done()
    states.publish(UInt8MultiArray(data=[1, seq, 1]))
    states.publish(UInt8MultiArray(data=[0, seq, 1]))
    ros.until(result.done)
    assert result.result().success


def test_arm_rejects_concurrent_request_and_reports_hardware_failure(ros):
    node, states, commands = _arm(ros)
    pick = ros.client("arm/pick").call_async(Trigger.Request())
    ros.until(lambda: commands == [1])
    place = ros.client("arm/place").call_async(Trigger.Request())
    ros.until(place.done)
    assert not place.result().success
    assert "忙" in place.result().message
    assert commands == [1]
    states.publish(UInt8MultiArray(data=[1, 1, 1]))
    states.publish(UInt8MultiArray(data=[0, 1, 0]))
    ros.until(pick.done)
    assert not pick.result().success
    assert not node._faulted


def test_arm_requires_fresh_idle_status(ros):
    node = ros.add(ArmController())
    client = ros.client("arm/pick")
    result = client.call_async(Trigger.Request())
    ros.until(result.done)
    assert not result.result().success
    assert "状态" in result.result().message
    states = ros.publisher(UInt8MultiArray, "arm/state")
    states.publish(UInt8MultiArray(data=[1, 2, 1]))
    ros.until(lambda: node._busy)
    result = client.call_async(Trigger.Request())
    ros.until(result.done)
    assert not result.result().success and "忙" in result.result().message
    _set(node, status_timeout=0.03)
    states.publish(UInt8MultiArray(data=[0, 2, 1]))
    ros.until(lambda: not node._busy)
    ros.spin(0.05)
    result = client.call_async(Trigger.Request())
    ros.until(result.done)
    assert not result.result().success and "过期" in result.result().message


def test_arm_timeout_locks_new_actions_even_after_late_feedback(ros):
    node, states, commands = _arm(ros, timeout=0.12)
    client = ros.client("arm/pick")
    result = client.call_async(Trigger.Request())
    ros.until(lambda: commands == [1])
    ros.until(result.done)
    assert not result.result().success and "超时" in result.result().message
    states.publish(UInt8MultiArray(data=[1, 1, 1]))
    states.publish(UInt8MultiArray(data=[0, 1, 1]))
    ros.spin()
    retry = client.call_async(Trigger.Request())
    ros.until(retry.done)
    assert not retry.result().success and "锁定" in retry.result().message
    assert commands == [1]
    assert node._pending is None


def _voice(ros, timeout=1.0, queue_size=16):
    node = ros.add(VoiceAnnounce())
    _set(node, timeout=timeout, queue_size=queue_size)
    plays = []
    ros.probe.create_subscription(UInt8, "voice/play", lambda msg: plays.append(msg.data), 10)
    done = ros.publisher(UInt8, "voice/done")
    return node, plays, done


def test_voice_test_service_yields_executor_and_ignores_wrong_index(ros):
    _, plays, done = _voice(ros)
    ticks = []
    ros.probe.create_timer(0.01, lambda: ticks.append(True))
    result = ros.client("voice/test").call_async(Trigger.Request())
    ros.until(lambda: plays == [1])
    done.publish(UInt8(data=2))
    ros.spin()
    assert not result.done() and len(ticks) >= 2
    done.publish(UInt8(data=1))
    ros.until(result.done)
    assert result.result().success


def test_voice_say_is_fifo_and_repeated_indices_are_not_merged(ros):
    node, plays, done = _voice(ros)
    say = ros.publisher(String, "voice/say")
    for key in ("pick_done", "pick_done", "arrive_drop"):
        say.publish(String(data=key))
    ros.until(lambda: plays == [2])
    ros.until(lambda: len(node._queue) == 2)
    test_result = ros.client("voice/test").call_async(Trigger.Request())
    ros.until(lambda: len(node._queue) == 3)
    for position, index in enumerate([2, 2, 3, 1]):
        ros.until(lambda: len(plays) == position + 1)
        assert plays[-1] == index
        done.publish(UInt8(data=index))
    ros.until(test_result.done)
    assert test_result.result().success
    assert plays == [2, 2, 3, 1]


def test_voice_queue_overflow_timeout_and_late_done_resolve_all_services(ros):
    node, plays, done = _voice(ros, timeout=0.18, queue_size=2)
    client = ros.client("voice/test")
    first = client.call_async(Trigger.Request())
    ros.until(lambda: plays == [1])
    second = client.call_async(Trigger.Request())
    ros.until(lambda: len(node._queue) == 1)
    overflow = client.call_async(Trigger.Request())
    ros.until(overflow.done)
    assert not overflow.result().success and "队列已满" in overflow.result().message
    ros.until(lambda: first.done() and second.done())
    assert not first.result().success and not second.result().success
    assert node._active is None and not node._queue
    done.publish(UInt8(data=1))
    ros.spin()
    retry = client.call_async(Trigger.Request())
    ros.until(retry.done)
    assert not retry.result().success and "锁定" in retry.result().message
    assert plays == [1]


def test_orchestrator_missing_service_preserves_failed_and_clears_pending(ros):
    node = ros.add(Orchestrator())
    _set(node, service_timeout=0.08)
    modes = []
    ros.probe.create_subscription(UInt8, "mcu/mode", lambda msg: modes.append(msg.data), 10)
    node._start_pick()
    ros.until(lambda: node._state == State.FAILED)
    ros.until(lambda: modes == [3])
    ros.spin()
    assert node._state == State.FAILED
    assert node._arm_future is None and node._arm_client is None


def test_orchestrator_voice_filter_and_timeout(ros):
    node = ros.add(Orchestrator())
    _set(node, voice_timeout=0.13)
    done = ros.publisher(UInt8, "voice/done")
    called = []
    node._wait_for_announcement("arrive_pickup", lambda: called.append(True))
    done.publish(UInt8(data=3))
    ros.spin(0.04)
    assert not called and node._state == State.WAIT_ANNOUNCE
    ros.until(lambda: node._state == State.FAILED)
    assert node._pending_after_voice is None and node._expected_voice is None
    done.publish(UInt8(data=1))
    ros.spin()
    assert not called


def test_orchestrator_matching_voice_and_successful_service_advance(ros):
    node = ros.add(Orchestrator())
    def success(_request, response):
        response.success = True
        response.message = "完成"
        return response
    ros.probe.create_service(Trigger, "arm/pick", success)
    ros.until(node._arm_pick.service_is_ready)
    done = ros.publisher(UInt8, "voice/done")
    node._wait_for_announcement("arrive_pickup", node._start_pick)
    done.publish(UInt8(data=1))
    ros.until(lambda: node._state == State.LINE_TO_DROP)
    assert node._arm_future is None and node._pending_after_voice is None


@pytest.mark.parametrize("failure", ["call", "response", "timeout", "late_success"])
def test_orchestrator_service_errors_and_timeout_finish_cleanly(ros, failure):
    node = ros.add(Orchestrator())
    _set(node, arm_timeout=0.08)
    future = Future()
    def call(_request):
        if failure == "call":
            raise RuntimeError("test service unavailable")
        return future
    node._arm_pick = SimpleNamespace(service_is_ready=lambda: True, call_async=call)
    node._start_pick()
    if failure == "response":
        future.set_exception(RuntimeError("test failed response"))
    elif failure == "late_success":
        # Even an already-done success cannot be accepted after its deadline.
        time.sleep(0.09)
        future.set_result(Trigger.Response(success=True, message="late completion"))
    ros.until(lambda: node._state == State.FAILED)
    assert node._arm_future is None and node._arm_client is None
    if failure == "timeout":
        assert future.cancelled()


def _task(ros):
    node = ros.add(Orchestrator())
    modes, heartbeats = [], []
    ros.probe.create_subscription(UInt8, "mcu/mode", lambda m: modes.append(m.data), 10)
    ros.probe.create_subscription(Empty, "mcu/task_keepalive", heartbeats.append, 1)
    ros.until(lambda: node._mode_pub.get_subscription_count() > 0
              and node._keepalive_pub.get_subscription_count() > 0)
    return node, modes, heartbeats


def test_task_lost_station_stream_stops_even_if_simulation_clock_paused(ros):
    node, modes, heartbeats = _task(ros)
    _set(node, use_sim_time=True, line_status_timeout=0.25)
    node._on_start(Bool(data=True))
    ros.until(lambda: len(heartbeats) >= 2)
    ros.until(lambda: modes == [2, 3])
    assert node._state == State.FAILED
    ros.spin()
    last = len(heartbeats)
    ros.spin()
    assert len(heartbeats) == last


@pytest.mark.parametrize("state", list(Orchestrator.LINE_TARGETS))
def test_line_deadline_rejects_late_arrival_despite_regular_telemetry(ros, state):
    node, modes, _ = _task(ros)
    node._begin_line(state)
    end = node._line_deadline
    node._on_station(UInt8(data=0))
    assert node._line_deadline == end
    # Delayed arrival is processed before the next timer tick.
    node._line_deadline = time.monotonic()
    node._on_station(UInt8(data=node.LINE_TARGETS[state]))
    ros.until(lambda: modes == [2, 3])
    assert node._state == State.FAILED and node._pending_after_voice is None


def test_task_captures_short_station_pulse_and_cancels_announcement(ros):
    node, modes, _ = _task(ros)
    start = ros.publisher(Bool, "start_delivery")
    start.publish(Bool(data=True))
    ros.until(lambda: modes == [2])
    node._on_station(UInt8(data=1))
    node._on_station(UInt8(data=0))
    assert node._state == State.WAIT_ANNOUNCE
    start.publish(Bool(data=False))
    ros.until(lambda: modes == [2, 0, 3])
    node._on_voice_done(UInt8(data=1))
    assert node._state == State.FAILED and node._arm_future is None


def test_task_rejects_bad_line_timeout_before_motion(ros):
    node, modes, _ = _task(ros)
    _set(node, line_timeout=0.0)
    node._on_start(Bool(data=True))
    ros.until(lambda: modes == [3])
    assert node._state == State.FAILED


def test_task_fault_cancels_pending_arm_service_without_stop_loop(ros):
    node, modes, _ = _task(ros)
    fault = ros.publisher(Empty, "mcu/task_fault")
    future = Future()
    node._arm_pick = SimpleNamespace(service_is_ready=lambda: True, call_async=lambda _: future)
    node._start_pick()
    fault.publish(Empty())
    ros.until(lambda: modes == [3])
    assert future.cancelled() and node._state == State.FAILED
    fault.publish(Empty())
    ros.spin()
    assert modes == [3]


def test_cancelled_arm_request_is_detected_without_waiting_full_timeout(ros):
    node, modes, _ = _task(ros)
    future = Future()
    node._arm_pick = SimpleNamespace(service_is_ready=lambda: True, call_async=lambda _: future)
    node._start_pick()
    future.cancel()
    node._tick()
    assert node._state == State.FAILED and node._arm_future is None
    ros.until(lambda: modes == [3])


def test_arm_feedback_gap_cannot_be_hidden_by_late_success(ros):
    arm, _, commands = _arm(ros)
    result = ros.client("arm/pick").call_async(Trigger.Request())
    ros.until(lambda: commands == [1])
    arm._on_state(UInt8MultiArray(data=[1, 1, 1]))
    arm._last_state_at -= 1.5
    arm._on_state(UInt8MultiArray(data=[0, 1, 1]))
    ros.until(result.done)
    assert not result.result().success and arm._faulted


def test_arm_and_voice_watchdogs_survive_paused_ros_time(ros):
    arm, _, commands = _arm(ros)
    voice, plays, _ = _voice(ros, timeout=0.20)
    client = ros.client("arm/pick")
    _set(arm, use_sim_time=True, status_timeout=0.25)
    _set(voice, use_sim_time=True)
    arm._on_state(UInt8MultiArray(data=[0, 0, 1]))
    result = client.call_async(Trigger.Request())
    speech = voice.play("home")
    ros.until(lambda: commands == [1] and plays == [6])
    ros.until(lambda: result.done() and speech.done())
    assert not result.result().success and not speech.result()[0]
    assert arm._faulted and voice._faulted


def test_task_fault_flushes_voice_and_invalidates_active_arm(ros):
    arm, states, commands = _arm(ros)
    voice, plays, done = _voice(ros)
    fault = ros.publisher(Empty, "mcu/task_fault")
    ros.until(lambda: fault.get_subscription_count() == 2)
    result = ros.client("arm/place").call_async(Trigger.Request())
    active = voice.play("place_done")
    queued = voice.play("returning")
    ros.until(lambda: commands == [2] and plays == [4])
    fault.publish(Empty())
    ros.until(lambda: result.done() and active.done() and queued.done())
    assert not result.result().success
    assert not active.result()[0] and not queued.result()[0]
    states.publish(UInt8MultiArray(data=[0, 2, 1]))
    done.publish(UInt8(data=4))
    ros.spin()
    assert arm._faulted and voice._faulted
    assert plays == [4]


def test_bridge_stops_when_task_executor_stalls(ros, monkeypatch):
    from motor_bridge import motor_bridge_node
    # Fail construction rather than ever opening a UART if mock config is lost.
    monkeypatch.setattr(motor_bridge_node, "serial", None)
    bridge = ros.add(motor_bridge_node.MotorBridge())
    assert bridge._mock
    node, modes, _ = _task(ros)
    ros.until(lambda: node._keepalive_pub.get_subscription_count() == 2
              and bridge._task_fault.get_subscription_count() > 0)
    node._on_start(Bool(data=True))
    ros.until(lambda: bridge._mode == 2)
    first = bridge._last_task_tick
    ros.until(lambda: bridge._last_task_tick is not None and bridge._last_task_tick > first)
    # Leave the bridge executor and its serial heartbeat alive without the task.
    ros.executor.remove_node(node)
    ros.until(lambda: bridge._mode == 3)
    ros.executor.add_node(node)
    ros.until(lambda: node._state == State.FAILED and modes == [2, 3])
    ros.spin()
    assert bridge._mode == 3 and modes == [2, 3]


def test_delivery_round_trip_with_arm_and_voice_feedback(ros):
    node, modes, _ = _task(ros)
    _, states, commands = _arm(ros)
    _, plays, done = _voice(ros)
    stations = ros.publisher(UInt8, "line/station")
    ros.until(lambda: node._arm_pick.service_is_ready() and node._arm_place.service_is_ready()
              and node._voice_pub.get_subscription_count() > 0)
    node._on_start(Bool(data=True))

    def finish_speech(index):
        ros.until(lambda: plays == list(range(1, index + 1)))
        done.publish(UInt8(data=index))

    def finish_arm(seq):
        ros.until(lambda: commands == list(range(1, seq + 1)))
        states.publish(UInt8MultiArray(data=[1, seq, 1]))
        states.publish(UInt8MultiArray(data=[0, seq, 1]))

    stations.publish(UInt8(data=1))
    finish_speech(1)
    finish_arm(1)
    ros.until(lambda: node._state == State.LINE_TO_DROP)
    stations.publish(UInt8(data=2))
    finish_speech(2)
    finish_speech(3)
    finish_arm(2)
    ros.until(lambda: node._state == State.LINE_HOME)
    stations.publish(UInt8(data=3))
    for index in (4, 5, 6):
        finish_speech(index)
    ros.until(lambda: modes == [2, 0, 2, 0, 2, 0] and node._state == State.IDLE)

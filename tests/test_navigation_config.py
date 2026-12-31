"""Navigation configuration regression checks; no ROS nodes or hardware start."""

import importlib.util
import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

import yaml

try:
    from nav2_common.launch import RewrittenYaml
except ImportError:
    RewrittenYaml = None


try:
    from launch import LaunchContext
    from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, Shutdown
except ImportError:
    LaunchContext = None


ROOT = Path(__file__).resolve().parents[1]
NAV2_PARAMS = ROOT / "ros2_ws/src/pickup_bringup/config/nav2_params.yaml"


def load_launch(name, package="pickup_bringup"):
    path = ROOT / "ros2_ws/src" / package / "launch" / f"{name}.launch.py"
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class NavigationConfigTests(unittest.TestCase):
    def setUp(self):
        self.params = yaml.safe_load(NAV2_PARAMS.read_text(encoding="utf-8"))

    def test_map_server_declares_map_override_placeholder(self):
        # Humble's RewrittenYaml only replaces keys already in the input YAML.
        # A missing node block silently drops map:=... before MapServer starts.
        server = self.params["map_server"]["ros__parameters"]
        self.assertEqual(server["yaml_filename"], "")
        self.assertIs(server["use_sim_time"], False)

    def test_humble_controller_and_localization(self):
        controller = self.params["controller_server"]["ros__parameters"]
        checker = controller["progress_checker_plugin"]
        self.assertEqual(controller[checker]["plugin"], "nav2_controller::SimpleProgressChecker")
        self.assertFalse(self.params["amcl"]["ros__parameters"]["set_initial_pose"])
        smoother = self.params["velocity_smoother"]["ros__parameters"]
        self.assertLessEqual(smoother["velocity_timeout"], 0.25)
        self.assertGreater(smoother["velocity_timeout"], 1 / controller["controller_frequency"])

    def test_mapping_and_navigation_use_matching_frames(self):
        slam = yaml.safe_load(NAV2_PARAMS.with_name("slam_toolbox.yaml").read_text())
        mapping = slam["slam_toolbox"]["ros__parameters"]
        amcl = self.params["amcl"]["ros__parameters"]
        self.assertEqual(mapping["mode"], "mapping")
        self.assertEqual(mapping["map_frame"], amcl["global_frame_id"])
        self.assertEqual(mapping["odom_frame"], amcl["odom_frame_id"])
        self.assertEqual(mapping["base_frame"], amcl["base_frame_id"])
        for node in ("behavior_server", "bt_navigator"):
            frame = self.params[node]["ros__parameters"]["robot_base_frame"]
            self.assertEqual(frame, mapping["base_frame"])
        for node in ("local_costmap", "global_costmap"):
            params = self.params[node][node]["ros__parameters"]
            self.assertEqual(params["robot_base_frame"], mapping["base_frame"])
            self.assertEqual(params["obstacle_layer"]["scan"]["topic"], mapping["scan_topic"])

    @unittest.skipIf(RewrittenYaml is None, "Nav2 is not installed")
    def test_nav2_map_override_reaches_map_server(self):
        # Exercise Nav2's real substitution implementation without launch,
        # networking, a map file, or any robot hardware.
        rewrite = RewrittenYaml(
            source_file=str(NAV2_PARAMS),
            param_rewrites={},
            convert_types=True,
        )
        requested_map = "/tmp/pickup maps/warehouse.yaml"
        rewrite.substitute_params(
            self.params,
            {"yaml_filename": requested_map, "use_sim_time": "true"},
        )
        server = self.params["map_server"]["ros__parameters"]
        self.assertEqual(server["yaml_filename"], requested_map)
        self.assertIs(server["use_sim_time"], True)


@unittest.skipIf(LaunchContext is None, "ROS launch is not installed")
class LaunchTests(unittest.TestCase):
    def test_map_checked_before_nav2_and_preserves_spaces(self):
        actions = load_launch("nav_bringup").generate_launch_description().entities
        context = LaunchContext()
        with tempfile.TemporaryDirectory(prefix="pickup maps ") as temp:
            path = Path(temp) / "test map.yaml"
            for invalid in ("", temp, str(path)):
                context.launch_configurations["map"] = invalid
                with self.assertRaisesRegex(RuntimeError, "map:="):
                    for action in actions:
                        if isinstance(action, IncludeLaunchDescription):
                            self.fail("Nav2 included without a map")
                        action.execute(context)
            path.write_text("image: warehouse.pgm\n", encoding="utf8")
            context.launch_configurations["map"] = str(path)
            for action in actions:
                if isinstance(action, IncludeLaunchDescription):
                    argument = dict(action.launch_arguments)["map"]
                    self.assertEqual(argument.perform(context), str(path))
                    break
                for update in action.execute(context) or []:
                    update.execute(context)
            else:
                self.fail("No Nav2 launch included")

    def test_bridge_parameters_and_shutdown(self):
        for name in ("bringup", "teleop"):
            module = load_launch(name)
            context = LaunchContext()
            with patch.object(module, "Node", wraps=module.Node) as node:
                actions = module.generate_launch_description().entities
            for action in actions:
                if isinstance(action, DeclareLaunchArgument):
                    action.execute(context)
            self.assertEqual(context.launch_configurations["publish_odom_tf"], "true")
            context.launch_configurations.update(serial_port="null", publish_odom_tf="false")
            nodes = {call.kwargs["package"]: call.kwargs for call in node.call_args_list}
            params = nodes["motor_bridge"]["parameters"][0]
            self.assertEqual(params["port"].evaluate(context), "null")
            self.assertIs(params["publish_odom_tf"].evaluate(context), False)
            if name == "bringup":
                for item in nodes.values():
                    self.assertIsInstance(item["on_exit"][0], Shutdown)

    def test_slam_clock_override(self):
        module = load_launch("slam")
        context = LaunchContext()
        context.launch_configurations["use_sim_time"] = "true"
        with patch.object(module, "Node", wraps=module.Node) as node:
            module.generate_launch_description()
        clock = node.call_args.kwargs["parameters"][-1]["use_sim_time"]
        self.assertIs(clock.evaluate(context), True)

    @unittest.skipUnless(importlib.util.find_spec("xacro"), "xacro is not installed")
    def test_model_expands_from_a_path_with_spaces(self):
        module = load_launch("description", "pickup_description")
        context = LaunchContext()
        with tempfile.TemporaryDirectory(prefix="pickup robot ") as temp:
            source = ROOT / "ros2_ws/src/pickup_description/urdf"
            shutil.copytree(source, Path(temp) / "urdf")
            with patch.object(module, "FindPackageShare", return_value=temp), \
                    patch.object(module, "Node", wraps=module.Node) as node:
                module.generate_launch_description().entities[0].execute(context)
            desc = node.call_args.kwargs["parameters"][0]["robot_description"]
            robot = ET.fromstring(desc.evaluate(context))
        self.assertEqual(robot.find("joint[@name='base_footprint_joint']/parent").get("link"),
                         "base_footprint")
        self.assertEqual(len(robot.findall("joint[@type='continuous']")), 4)
        self.assertEqual(len(robot.findall("joint[@type='revolute']")), 4)


if __name__ == "__main__":
    unittest.main()

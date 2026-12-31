"""Navigation configuration regression checks; no ROS nodes or hardware start."""

import unittest
from pathlib import Path

import yaml

try:
    from nav2_common.launch import RewrittenYaml
except ImportError:
    RewrittenYaml = None


ROOT = Path(__file__).resolve().parents[1]
NAV2_PARAMS = ROOT / "ros2_ws/src/pickup_bringup/config/nav2_params.yaml"


class NavigationConfigTests(unittest.TestCase):
    def setUp(self):
        self.params = yaml.safe_load(NAV2_PARAMS.read_text(encoding="utf-8"))

    def test_map_server_declares_map_override_placeholder(self):
        # Humble's RewrittenYaml only replaces keys already in the input YAML.
        # A missing node block silently drops map:=... before MapServer starts.
        server = self.params["map_server"]["ros__parameters"]
        self.assertEqual(server["yaml_filename"], "")
        self.assertIs(server["use_sim_time"], False)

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


if __name__ == "__main__":
    unittest.main()

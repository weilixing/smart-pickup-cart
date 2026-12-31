"""SLAM Toolbox 建图骨架。需要 /scan + /odom（雷达 + motor_bridge）。"""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    params = PathJoinSubstitution(
        [FindPackageShare("pickup_bringup"), "config", "slam_toolbox.yaml"]
    )
    use_sim = DeclareLaunchArgument("use_sim_time", default_value="false")

    slam = Node(
        package="slam_toolbox",
        executable="async_slam_toolbox_node",
        name="slam_toolbox",
        output="screen",
        parameters=[
            params,
            {"use_sim_time": ParameterValue(LaunchConfiguration("use_sim_time"), value_type=bool)},
        ],
    )

    return LaunchDescription([use_sim, slam])

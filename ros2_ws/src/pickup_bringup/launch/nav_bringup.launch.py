"""Nav2 导航 bringup 骨架。

雷达到货并发布 /scan、motor_bridge 发布 /odom 后再长时间运行。
无雷达时可用：ros2 launch pickup_bringup nav_bringup.launch.py --show-args
"""

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    params = PathJoinSubstitution(
        [FindPackageShare("pickup_bringup"), "config", "nav2_params.yaml"]
    )
    map_arg = DeclareLaunchArgument(
        "map",
        default_value="",
        description="已保存地图 yaml 路径；空则需先建图",
    )
    use_sim = DeclareLaunchArgument("use_sim_time", default_value="false")

    nav2 = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution(
                [FindPackageShare("nav2_bringup"), "launch", "bringup_launch.py"]
            )
        ),
        launch_arguments={
            "params_file": params,
            "map": LaunchConfiguration("map"),
            "use_sim_time": LaunchConfiguration("use_sim_time"),
            "autostart": "true",
        }.items(),
    )

    return LaunchDescription([map_arg, use_sim, nav2])

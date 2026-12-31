"""Nav2 导航 bringup 骨架。

雷达到货并发布 /scan、motor_bridge 发布 /odom 后再长时间运行。
无雷达时可用：ros2 launch pickup_bringup nav_bringup.launch.py --show-args
"""

from pathlib import Path

from launch import LaunchDescription
from launch.actions import (
    DeclareLaunchArgument, IncludeLaunchDescription, OpaqueFunction, SetLaunchConfiguration,
)
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.substitutions import FindPackageShare


def _check_map(context):
    # 在启动 Nav2 进程前检查文件，避免其余节点在地图缺失时继续启动。
    value = LaunchConfiguration("map").perform(context)
    path = Path(value).expanduser()
    if not value.strip() or not path.is_file():
        raise RuntimeError(f"请用 map:=... 指定已保存的地图 YAML 文件，收到 {value!r}")
    return [SetLaunchConfiguration("map", str(path.absolute()))]


def generate_launch_description():
    params = PathJoinSubstitution(
        [FindPackageShare("pickup_bringup"), "config", "nav2_params.yaml"]
    )
    map_arg = DeclareLaunchArgument(
        "map",
        description="已保存地图 YAML 路径。无地图时先用 slam.launch.py 建图。",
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

    return LaunchDescription([map_arg, use_sim, OpaqueFunction(function=_check_map), nav2])

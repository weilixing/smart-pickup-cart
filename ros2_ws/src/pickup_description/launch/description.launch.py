from launch import LaunchDescription
from launch.actions import OpaqueFunction, Shutdown
from launch.substitutions import PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
from launch_ros.substitutions import FindPackageShare


def _robot_state_publisher(context):
    import xacro

    path = PathJoinSubstitution(
        [FindPackageShare("pickup_description"), "urdf", "pickup_bot.urdf.xacro"]
    ).perform(context)
    # 直接传入路径，避免命令行拆开带空格的目录或把模型文本当成 YAML。
    urdf = xacro.process_file(path).toxml()
    return [
        Node(
            package="robot_state_publisher",
            executable="robot_state_publisher",
            on_exit=[Shutdown(reason="robot_state_publisher 已退出")],
            parameters=[{"robot_description": ParameterValue(urdf, value_type=str)}],
        )
    ]


def generate_launch_description():
    return LaunchDescription([OpaqueFunction(function=_robot_state_publisher)])

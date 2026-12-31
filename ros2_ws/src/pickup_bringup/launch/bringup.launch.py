from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, IncludeLaunchDescription, Shutdown
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch.substitutions import LaunchConfiguration, PathJoinSubstitution
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue
from launch_ros.substitutions import FindPackageShare


def generate_launch_description():
    tf_arg = DeclareLaunchArgument(
        "publish_odom_tf",
        default_value="true",
        description="已有 EKF 发布 odom 到 base_footprint 时设为 false",
    )
    port_arg = DeclareLaunchArgument(
        "serial_port",
        default_value="/dev/ttyAMA2",
        description="RA8 串口（香橙派 UART7）",
    )

    description = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            PathJoinSubstitution(
                [FindPackageShare("pickup_description"), "launch", "description.launch.py"]
            )
        )
    )

    return LaunchDescription(
        [
            port_arg,
            tf_arg,
            description,
            Node(
                package="motor_bridge",
                executable="motor_bridge_node",
                on_exit=[Shutdown(reason="motor_bridge 已退出")],
                parameters=[{
                    "port": ParameterValue(LaunchConfiguration("serial_port"), value_type=str),
                    "publish_odom_tf": ParameterValue(
                        LaunchConfiguration("publish_odom_tf"), value_type=bool
                    ),
                }],
            ),
            Node(
                package="arm_controller",
                executable="arm_controller_node",
                on_exit=[Shutdown(reason="arm_controller 已退出")],
            ),
            Node(
                package="voice_announce",
                executable="voice_node",
                on_exit=[Shutdown(reason="voice_announce 已退出")],
            ),
            Node(
                package="task_orchestrator",
                executable="orchestrator_node",
                on_exit=[Shutdown(reason="task_orchestrator 已退出")],
            ),
        ]
    )

from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    tf_arg = DeclareLaunchArgument(
        "publish_odom_tf",
        default_value="true",
        description="已有 EKF 发布 odom 到 base_footprint 时设为 false",
    )
    port_arg = DeclareLaunchArgument(
        "serial_port",
        default_value="/dev/ttyAMA2",
        description="RA8 串口：香橙派 UART7 为 /dev/ttyAMA2；无板用 mock",
    )
    return LaunchDescription(
        [
            port_arg,
            tf_arg,
            Node(
                package="motor_bridge",
                executable="motor_bridge_node",
                name="motor_bridge",
                parameters=[{
                    "baud": 115200,
                    "port": ParameterValue(LaunchConfiguration("serial_port"), value_type=str),
                    "publish_odom_tf": ParameterValue(
                        LaunchConfiguration("publish_odom_tf"), value_type=bool
                    ),
                }],
                output="screen",
            ),
        ]
    )

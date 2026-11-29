from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.substitutions import LaunchConfiguration
from launch_ros.actions import Node


def generate_launch_description():
    port_arg = DeclareLaunchArgument(
        "serial_port",
        default_value="/dev/ttyAMA2",
        description="RA8 串口：香橙派 UART7 为 /dev/ttyAMA2；无板用 mock",
    )
    return LaunchDescription(
        [
            port_arg,
            Node(
                package="motor_bridge",
                executable="motor_bridge_node",
                name="motor_bridge",
                parameters=[{"port": LaunchConfiguration("serial_port"), "baud": 115200}],
                output="screen",
            ),
        ]
    )

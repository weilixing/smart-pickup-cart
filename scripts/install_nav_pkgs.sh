#!/usr/bin/env bash
# 在香橙派上执行：安装 Nav2 / SLAM（不需要雷达硬件）
set -euo pipefail

if [[ -f /opt/ros/humble/setup.bash ]]; then
  set +u
  # shellcheck disable=SC1091
  source /opt/ros/humble/setup.bash
  set -u
else
  echo "未找到 ROS2 Humble，先按 docs/orangepi_ros2_setup.md 安装。"
  exit 1
fi

echo "==> apt 安装导航相关包"
sudo apt update
sudo apt install -y \
  ros-humble-navigation2 \
  ros-humble-nav2-bringup \
  ros-humble-slam-toolbox \
  ros-humble-teleop-twist-keyboard \
  ros-humble-pointcloud-to-laserscan \
  ros-humble-laser-filters

echo "==> 自检"
ros2 pkg prefix nav2_bringup
ros2 pkg prefix slam_toolbox
ros2 pkg list | grep -E 'nav2_bringup|slam_toolbox|teleop_twist_keyboard' || true
echo "安装完成。详见 docs/orangepi_nav_install.md"

# 香橙派安装导航软件（无需雷达）

先装软件与仓库骨架；YDLIDAR X3 到货后再接驱动与建图。

## 1. 安装（约 1～2 GB）

```bash
sudo apt update
sudo apt install -y \
  ros-humble-navigation2 \
  ros-humble-nav2-bringup \
  ros-humble-slam-toolbox \
  ros-humble-teleop-twist-keyboard \
  ros-humble-pointcloud-to-laserscan \
  ros-humble-laser-filters
```

可选（有显示器 / 远程桌面时）：

```bash
sudo apt install -y ros-humble-rviz2 ros-humble-nav2-rviz-plugins
```

磁盘紧可先不装 `rviz2`。

## 2. 自检（不插雷达）

```bash
source /opt/ros/humble/setup.bash
ros2 pkg prefix nav2_bringup
ros2 pkg prefix slam_toolbox
ros2 pkg list | grep -E 'nav2_|slam_toolbox'
```

能打出路径和包名即安装成功。

## 3. 拉仓库配置并编译

```bash
cd ~/smart-pickup-cart
git pull
cd ros2_ws
source /opt/ros/humble/setup.bash
colcon build --packages-up-to pickup_bringup
source install/setup.bash
```

查看导航 launch（雷达到货前只检查能否解析，不必长时间跑）：

```bash
ros2 launch pickup_bringup nav_bringup.launch.py --show-args
```

## 4. 到货后接什么

| 步骤 | 内容 |
| --- | --- |
| 雷达驱动 | 装 YDLIDAR X3 的 ROS2 驱动，话题一般为 `/scan` |
| 建图 | `ros2 launch pickup_bringup slam.launch.py` |
| 导航 | 有地图后 `ros2 launch pickup_bringup nav_bringup.launch.py map:=/绝对路径/地图.yaml`，在 RViz 中标出实测初始位姿 |
| 底盘 | `motor_bridge` 订阅 `/cmd_vel`，发布 `/odom`，默认同时发布 odom 到 base_footprint 的 TF |

先启动单个桥接器、车体模型和雷达驱动，核对真实安装位置与扫描坐标系的 TF。避免同时运行多个桥接器或让多个节点发布同一变换。建图结束并保存地图后，退出建图程序再运行定位导航。

雷达到前也可继续用 `teleop.launch.py` + 键盘练串口。

## 5. 常见问题

- **空间不够**：`df -h /`；可卸不用的桌面包，优先保留 `navigation2` / `slam_toolbox`。  
- **找不到包**：确认 `source /opt/ros/humble/setup.bash`，`apt` 源为 jammy + ROS2。  
- **arm64**：AIpro 用官方 aarch64 源即可，不要装 amd64 deb。

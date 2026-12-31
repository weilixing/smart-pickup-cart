# 基于 ROS2 的智能取货小车

双板 ROS2 取货小车：**麦轮底盘遥控（含横移）→ 雷达导航 → 取货投放 → 语音**。  
当前已打通 OrangePi UART7 ↔ RA8 SCI1；底盘采购期间先跑 `/cmd_vel` 协议。

双板架构：

| 角色 | 硬件 | 职责 |
| --- | --- | --- |
| 上层决策 | OrangePi AIpro（20T，用户已确认） | Ubuntu 22.04 + ROS2 Humble：任务状态机、语音播报调度 |
| 下层实时 | 瑞萨 RA8（Cortex-M85） | 循迹、避障、电机 PID、机械臂舵机、SYN6288 语音驱动 |

## 功能清单

1. **循迹**：8 路灰度传感器阵列，沿黑色引导线行进  
2. **避障**：前方与两侧超声波，近距红外补充；策略为减速 → 绕行 → 回线  
3. **机械臂**：四自由度舵机（底座回转、大臂、小臂、夹爪）抓取与投放  
4. **返航**：投放后沿引导线返回出发点  
5. **语音**：SYN6288 在到达取货点、抓取完成、投放完成、开始返航等节点播报  
6. **双板协调**：自定义 UART 协议 + 通信中断急停  

## 仓库结构

```
ros2_ws/src/
  pickup_description/   # URDF/xacro（底盘 + 4DOF 臂）
  motor_bridge/         # OrangePi ↔ RA8 串口桥
  voice_announce/       # 语音播报调度（经串口下发文本/索引）
  arm_controller/       # 抓取 / 投放动作序列
  task_orchestrator/    # 状态机：循迹→取货→投放→返航
  pickup_bringup/       # 整车 bringup
firmware/ra8/           # RA8 固件（循迹/避障/电机/舵机/语音/协议）
docs/                   # 机械规格、串口协议、接线表、开题底稿
开题报告.doc / .docx    # 正式提交稿（以卫立星填写版为准）
```

## 开发顺序（对齐开题计划）

1. OrangePi 刷机 + ROS2 Humble；RA8 e2 studio 工程  
2. RA8：编码器 + 轮速 PID + 串口协议 → 底盘遥控  
3. 灰度阵列循迹 + 超声波避障协同  
4. 四自由度臂装配、舵机标定与抓取路径；接入 SYN6288  
5. 上层状态机联调完整闭环  
6. 连续演示与指标测试  

## 采购与供电（从零开始先看这里）

1. **[docs/power_design.md](docs/power_design.md)** — 供电设计（先买、先测）  
2. **[docs/bom.md](docs/bom.md)** — 整车采购清单（YDLIDAR X3 等）  

算力先摸底：**[docs/orangepi_compute_check.md](docs/orangepi_compute_check.md)**（`scripts/orangepi_bench.sh`）。

当前硬件方向倾向：**YDLIDAR X3 雷达导航**；取货机构（臂/吸盘等）可后定。

## 快速开始（OrangePi）

刷机与安装 ROS2 的完整步骤见 **[docs/orangepi_ros2_setup.md](docs/orangepi_ros2_setup.md)**。

```bash
cd ros2_ws && colcon build && source install/setup.bash
ros2 launch pickup_bringup teleop.launch.py serial_port:=/dev/ttyAMA2
```

**先断开电机和舵机动力。** 以下命令分别独占串口使用，先退出 ROS 桥接器。速度回显测试只配合无电机的示例固件。键盘遥控要持续按键，250 ms 无方向键更新会请求停车。

```bash
python3 scripts/uart_cmdvel_test.py /dev/ttyAMA2
python3 scripts/uart_cmdvel_keys.py /dev/ttyAMA2   # WASD 平移，QE 旋转
```

RA8 烧 `firmware/ra8/examples/uart_cmdvel.c`（替换 `new_thread0_entry.c`）。  
协议与接线：`docs/serial_protocol.md`、`docs/wiring.md`。

导航软件（无雷达可先装）：**[docs/orangepi_nav_install.md](docs/orangepi_nav_install.md)**  
`bash scripts/install_nav_pkgs.sh`

## 控制与故障处理

[全项目复核和测试记录](docs/code_review.md) · [串口协议与恢复步骤](docs/serial_protocol.md)

**桥接器、任务节点和固件配套更新。** 任务模式要求编排器每 50 ms 发送 `/mcu/task_keepalive`，桥接器在 100 ms 周期检查时若已连续 300 ms 未收到便请求模式 3。活动任务接受 `/start_delivery=false` 取消。单段循迹默认不超过 60 秒，站点消息中断 1 秒也会失败。桥接器收不到有效上行帧达 300 ms、串口断开或写入不完整时会尝试发送停车帧并关闭串口。排除故障后重启桥接器，切勿把软件信号当作实际制动确认。

FSP 主应用未配置系统时钟时拒收动作。仅在核实 1 kHz、32 位 FreeRTOS 时基后才可启用 `PICKUP_FSP_FREERTOS_TICK=1`。[固件接入说明](firmware/ra8/README.md)

- `motor_bridge` 的 `cmd_timeout` 默认 **0.25 秒**。超过该时间未收到新的 `/cmd_vel`，下一个发送周期会下发零速度；默认发送周期为 50 ms。模式切换会清空旧速度，返回遥控模式后必须发送新指令。遥控/导航程序应持续发布指令，例如 20 Hz。
- 心跳固定 **10 Hz**，在任务模式下仍发送；RA8 在有效控制帧间隔达到 400 ms 时进入模式 3。速度指令过期与通信断开是两种独立的停车条件。
- 桥接器默认同步发布 `/odom` 和 `odom → base_footprint` 动态 TF。若由 EKF 等其他节点负责这段 TF，在桥接器启动时设置 `publish_odom_tf:=false`，避免重复发布。
- 机械臂使用 `/arm/state` 的 `UInt8MultiArray [busy, last_seq, ok]` 原子反馈。桥接器仍保留旧的 `/arm/busy`、`/arm/ok` 话题；升级时应一起更新桥接器与机械臂节点。执行新动作前必须有最近 1 秒内的空闲状态，完成判定要求匹配序列经历 busy → idle。
- `/arm/pick`、`/arm/place`、`/arm/home`、`/voice/test` 仍使用 `std_srvs/Trigger`，等待反馈不会阻塞 executor。语音请求进入有界 FIFO，默认最多 16 条（含正在播报的一条）。
- 机械臂或语音动作超时后，对应节点会拒绝新动作。当前串口协议没有请求 ID/动作取消确认，无法可靠判断迟到反馈属于哪次请求；请先确认硬件停止、排查通信，再重启对应节点。任务编排器会保留 FAILED 状态并发送底盘急停，排查后可明确发送新的 `/start_delivery=true` 重试。

## 离线验证

先加载 ROS2 环境（目标版本为 Humble），安装 `pytest`、PyYAML 和 GCC 后，在仓库根目录运行：

```bash
source /opt/ros/humble/setup.bash
bash scripts/verify_offline.sh
```

回归测试使用内存串口、ROS 消息/单线程执行器和可控 FSP/HAL，不打开硬件串口。覆盖速度超时、回调反馈、状态机异常、TF、导航参数和固件发送队列；Nav2 未安装时，依赖它的参数重写测试会明确跳过。

无板启动桥接器可用 `ros2 launch pickup_bringup teleop.launch.py serial_port:=mock`。这里的 `mock` 只跳过串口并记录速度，**不模拟 RA8 的里程计、机械臂或语音反馈**，不能据此宣称完成整车仿真。

目前 FSP 的系统计时、电机/编码器、传感器及舵机 HAL、站点识别、实际 SYN6288 协议仍需按实物补齐。离线测试和包构建通过不等于上板验证通过；仓库也不包含线上网页控制台代码。

## R3 四路共地电源板

[99 × 99 mm 电源板](hardware/power_board/README.md)保留双开发板。单组 3S 电池向电机、香橙派主电池口及两块板外降压模块供电。舵机使用 6 V，RA8 预留 5 V。四路输出用四种插头，元件都在正面。

[KiCad 工程](hardware/power_board/schematic_draft/README.md) · [供电与验证](docs/power_design.md) · [接线表](docs/wiring.md) · [电池与 BMS](hardware/power_board/battery_spec.md)

**工程样板设计，尚未完成带载和温升验证。** RA8 的 3V3 排针禁止接 5 V。核实受电入口前，J11 留空。

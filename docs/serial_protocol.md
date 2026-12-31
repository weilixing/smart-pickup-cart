# OrangePi ↔ RA8 串口协议

- 链路：UART **115200 8N1**，3.3V，**必须共地**
- 香橙派设备：**`/dev/ttyAMA2`**（UART7：Pin7 TX → P706，Pin29 RX ← P707）
- 整数：小端
- 帧：`[0xAA, 0x55, CMD, LEN, PAYLOAD..., CRC]`
- `CRC` = 从 CMD 到 PAYLOAD 末尾逐字节 XOR

## 下行（OrangePi → RA8）

| CMD | 名称 | PAYLOAD | 说明 |
| --- | --- | --- | --- |
| 0x01 | SET_MODE | uint8 mode | 0=停止，1=遥控，2=任务，3=急停 |
| 0x02 | SET_VEL | int16 **vx_mm_s** + int16 **vy_mm_s** + int16 **wz_mrad_s** | 麦轮目标速度，遥控模式 20 Hz。`vy` 为横移 |
| 0x03 | HEARTBEAT | 空 | ROS 桥接器 10 Hz，正常连接时各模式均发送。有效控制帧间隔达到 400 ms 时 RA8 进入模式 3 |
| 0x10 | ARM_SEQ | uint8 seq_id | 0=回零，1=抓取，2=投放 |
| 0x11 | ARM_JOINT | 预留 | 尚未实现，不接受下发 |
| 0x20 | VOICE_PLAY | uint8 index，0–254 | 仅词条号，255 保留，未实现文本帧 |

旧 4 字节 SET_VEL（vx+wz）固件仍可解析，`vy` 视为 0。

## 上行（RA8 → OrangePi）

| CMD | 名称 | PAYLOAD | 说明 |
| --- | --- | --- | --- |
| 0x81 | ODOM | int32 x_mm + int32 y_mm + int32 theta_mrad + int16 vx + int16 **vy** + int16 wz | 50 Hz |
| 0x82 | LINE_STATUS | int16 error_mm + uint8 on_line + uint8 station | 可选 |
| 0x83 | OBSTACLE | uint16 front/left/right_mm + uint8 state | 0 正常，1 减速，2 绕行，3 停车 |
| 0x84 | ARM_STATE | uint8 busy + last_seq + ok | |
| 0x85 | VOICE_DONE | uint8 index | |
| 0x90 | ACK | 原命令字加对应回显 | 仅串口示例应答，主应用上报遥测 |

对应：`firmware/ra8/include/protocol.h`、`ros2_ws/src/motor_bridge/motor_bridge/protocol.py`。

## 失联和恢复

| 位置 | 触发条件 | 处理 |
| --- | --- | --- |
| 键盘脚本和桥接器 | 键盘无新方向键或桥接无新速度，默认 250 ms | 后续发送零速度。空格、输入结束和退出也会请求停车 |
| 循迹编排 | 每段 60 s，或 1 s 未收到站点消息 | 进入 FAILED 并请求模式 3。活动任务收到 `start_delivery=false` 也会取消 |
| 桥接器 | 模式 2 至少 300 ms 未收到 `mcu/task_keepalive` | 到期检查时请求模式 3。保活只续期，不能切换模式 |
| 串口 | 300 ms 没有完整有效上行帧，或读写失败、短写 | 尝试模式 3 和零速度，关闭链路，停止发心跳，排故后重启桥接器 |
| RA8 主应用 | 有效控制帧间隔达到 400 ms，或接收队列溢出 | 进入模式 3，清空速度，取消机械臂后续姿态。重选模式后才能恢复 |
| RA8 遥控 | 单独的速度帧间隔达到 400 ms | 旧速度过期，即使仍有心跳也不能沿用 |

`mcu/task_keepalive` 和 `mcu/task_fault` 均为 `std_msgs/Empty`。编排器在循迹时每 50 ms 发保活。桥接器在进入模式 3 或串口异常时发出故障通知。桥接器按单调时钟检查，收到保活和每次 100 ms 心跳回调都会校验截止时间。上行读循环在每次返回时检查完整帧超时，串口单次读写超时均为 50 ms。进入模式 3 时先发急停再发零速度，循迹模式下仅发零速度不能打断任务。实际响应还取决于调度与读写周期，详见[时序复测](code_review.md#时序复测)。故障通知和停车帧都可能因断线无法送达，须另设硬件急停。

RA8 主应用只允许合法 SET_MODE、遥控模式下长度为 4 或 6 的 SET_VEL、空载荷 HEARTBEAT 刷新通信时间。迟到心跳无法恢复之前的模式。排故后主动选择模式 1 并发送新速度，或由新版编排器启动新任务。模式 0 停底盘但允许机械臂动作，模式 3 停止推进姿态序列并保留当前舵机输出。接收端对固定命令核对长度，XOR 仅用于检查传输错误。

`ARM_STATE` 在 ROS 中同时发布为 `/arm/state`（`UInt8MultiArray`，顺序为 `[busy,last_seq,ok]`）及兼容旧节点的 `/arm/busy`、`/arm/ok`。动作服务使用原子状态，必须观察到本次序列的 busy 再接受 idle 完成。`last_seq` 是动作类型而非请求 ID；`VOICE_DONE` 也只有词条编号，不能用于区分任意重复或跨会话迟到事件。超时后对应动作节点锁定，需排查后重启。

FSP Host UART 发送使用 16 个、每个最多 64 字节的队列槽位。HAL 在调用返回前复制帧，直到 `TX_COMPLETE` 才释放槽位；驱动忙或报错时主循环稍后重试。队列满时新帧返回拒绝并计数，周期性遥测由后续周期补充，语音完成事件保留重试。

## 联调（无电机）

断开动力后按顺序单独运行。键盘、回显脚本和 ROS 桥接器需要独占同一串口，用完一个先退出再运行下一个。示例固件只回显，不驱动电机。主应用不发送示例 ACK，不用速度回显脚本测试主应用。

1. RA8 烧 `firmware/ra8/examples/uart_cmdvel.c`（替换 `new_thread0_entry.c`）
2. `python3 scripts/uart_cmdvel_test.py /dev/ttyAMA2`
3. 键盘：`python3 scripts/uart_cmdvel_keys.py /dev/ttyAMA2`（WASD / QE / 空格）
4. ROS：`ros2 launch pickup_bringup teleop.launch.py` 后另开终端 `ros2 run teleop_twist_keyboard teleop_twist_keyboard`（Shift 为横移）

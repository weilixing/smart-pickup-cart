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
| 0x03 | HEARTBEAT | 空 | ROS 桥接器 10 Hz，所有模式均发送；RA8 连续 500 ms 无下行帧则急停 |
| 0x10 | ARM_SEQ | uint8 seq_id | 0=回零，1=抓取，2=投放 |
| 0x11 | ARM_JOINT | uint8 joint + uint16 angle_deg×10 | 单关节调试 |
| 0x20 | VOICE_PLAY | uint8 index 或 UTF-8 | 语音 |

旧 4 字节 SET_VEL（vx+wz）固件仍可解析，`vy` 视为 0。

## 上行（RA8 → OrangePi）

| CMD | 名称 | PAYLOAD | 说明 |
| --- | --- | --- | --- |
| 0x81 | ODOM | int32 x_mm + int32 y_mm + int32 theta_mrad + int16 vx + int16 **vy** + int16 wz | 50 Hz |
| 0x82 | LINE_STATUS | int16 error_mm + uint8 on_line + uint8 station | 可选 |
| 0x83 | OBSTACLE | uint16 front/left/right_mm + uint8 state | 可选 |
| 0x84 | ARM_STATE | uint8 busy + last_seq + ok | |
| 0x85 | VOICE_DONE | uint8 index | |
| 0x90 | ACK | uint8 原CMD；SET_VEL 时再跟 6 字节速度回显 | 联调用 |

对应：`firmware/ra8/include/protocol.h`、`ros2_ws/src/motor_bridge/motor_bridge/protocol.py`。

ROS 桥接器还独立检查速度指令新鲜度：`cmd_timeout` 默认 0.25 秒，过期后下发零速度，避免持续重发上游遗留指令。该机制不依赖下位机的通信超时。独立串口键盘脚本在遥控期间持续以 20 Hz 发送速度帧，因此其 1 Hz 附加心跳不用于任务模式保活。

`ARM_STATE` 在 ROS 中同时发布为 `/arm/state`（`UInt8MultiArray`，顺序为 `[busy,last_seq,ok]`）及兼容旧节点的 `/arm/busy`、`/arm/ok`。动作服务使用原子状态，必须观察到本次序列的 busy 再接受 idle 完成。`last_seq` 是动作类型而非请求 ID；`VOICE_DONE` 也只有词条编号，不能用于区分任意重复或跨会话迟到事件。超时后对应动作节点锁定，需排查后重启。

FSP Host UART 发送使用 16 个、每个最多 64 字节的队列槽位。HAL 在调用返回前复制帧，直到 `TX_COMPLETE` 才释放槽位；驱动忙或报错时主循环稍后重试。队列满时新帧返回拒绝并计数，周期性遥测由后续周期补充，语音完成事件保留重试。

## 联调（无电机）

1. RA8 烧 `firmware/ra8/examples/uart_cmdvel.c`（替换 `new_thread0_entry.c`）
2. `python3 scripts/uart_cmdvel_test.py /dev/ttyAMA2`
3. 键盘：`python3 scripts/uart_cmdvel_keys.py /dev/ttyAMA2`（WASD / QE / 空格）
4. ROS：`ros2 launch pickup_bringup teleop.launch.py` 后另开终端 `ros2 run teleop_twist_keyboard teleop_twist_keyboard`（Shift 为横移）

# RA8 下位机固件框架

与开题方案一致：电机 PID、灰度循迹、超声波避障、四自由度舵机臂、SYN6288 语音、与 OrangePi 的串口协议。

上层 ROS2 协议见 `docs/serial_protocol.md`，头文件 `include/protocol.h` 与 `ros2_ws/.../protocol.py` 对应。

## 目录

```
firmware/ra8/
  include/          公共头文件（protocol / HAL / 各模块）
  src/
    main.c          入口：app_init + app_loop
    app.c           模式调度与时间片
    comm.c          帧解析与上报
    motor.c         麦轮目标解算 + 速度环；当前里程计仍使用左右两编码器
    line_follow.c   8 路灰度 PD 循迹
    obstacle.c      超声波减速 / 绕行
    arm.c           抓取 / 投放角度序列（示教值待改）
    voice.c         SYN6288 播报占位
    board_hal_stub.c          无板冒烟用
    board_hal_fsp.c           逐飞板 SCI1、可选 FreeRTOS 时基及待实现的硬件接口
    board_hal_fsp.c.example   另写 HAL 时的空白模板
```

## 接入 e2 studio

1. 新建对应板型的 FSP 工程。先按两个独立串口示例进行无负载联调，示例不能与主程序同时编译。
2. 将 `include/` 加入头文件路径。编译 `app.c`、`comm.c`、`motor.c`、`line_follow.c`、`obstacle.c`、`arm.c`、`voice.c`，再选择唯一的 HAL。逐飞板用 `board_hal_fsp.c`，无板构建用 `board_hal_stub.c`。自行移植时另有 `.example` 模板。
3. FreeRTOS 下排除 `main.c`。确认使用 1 kHz、32 位 tick 后，为 FSP HAL 设置编译宏 `PICKUP_FSP_FREERTOS_TICK=1`。由调度器启动后的同一个任务调用一次 `app_init()`，再以 1 ms 周期调用 `app_loop()`。核对任务优先级、执行时间和抖动。裸机需要独立适配毫秒计数和接收使能。
4. 默认未启用时基时，FSP HAL 禁止下行命令进入主应用。定义宏为 1 会启用时钟和命令接收。**PWM、编码器、传感器、真实语音帧及示教角度仍未适配**，严禁据此直接带动力运行。电机驱动只调用 `board_motor_set_duty4`，两路底盘由 HAL 折算为左右轮。

## 运行模式（下行 SET_MODE）

| mode | 含义 |
| --- | --- |
| 0 | 停车 |
| 1 | 遥控（跟 SET_VEL：vx / **vy 横移** / wz） |
| 2 | 循迹任务（内部循迹 + 避障） |
| 3 | 急停 |

- 仅合法模式、当前遥控模式的有效速度或空载荷心跳刷新链路。ROS 桥接器按 10 Hz 发送心跳。下位机在主循环中先检查超时，再处理新帧。距最近一次有效控制帧或心跳达到 400 ms，或检测到 UART 接收溢出时进入模式 3。此时新到的心跳和速度帧都不能恢复运动。恢复后要显式重发模式，遥控还需新的速度帧。
- 遥控速度单独计时。即使心跳正常，旧速度在 400 ms 时也会失效，底盘输出清零而遥控模式保持。未收全的帧若连续 400 ms 未收到后续字节，丢弃旧片段。各项均用 32 位毫秒计数的无符号差比较，支持计数回绕。
- 400 ms 是程序阈值。相对 500 ms 急停目标，其余 100 ms 用于调度、传输与执行等环节的时间预算。固件依据主循环处理帧的时刻计时，尚未测定实车最坏响应时间和制动距离。
- 模式 0 保留机械臂动作。模式 3 取消待执行动作并停止推进正在执行的序列，保留当前舵机输出，不能代替物理断电。上电不主动移动机械臂。任务模式丢线、前向测距失败或绕行方向无法确认时停底盘，传感器恢复并满足条件后可继续循迹。
- 零占空比不能保证机械制动。当前时间检查依赖主循环和系统时钟正常运行。仍需独立急停、硬件看门狗及受控台架验证。

Host UART 的 `board_host_uart_write()` 现在返回 `bool`：`true` 表示整帧已复制入队，`false` 表示串口未初始化、长度无效或队列已满。`board_host_uart_poll()` 由 `app_loop()` 调用，非阻塞地处理发送完成与重试。两者只能从同一个主循环调用，不能从 ISR 或多个任务并发调用。发送完成 ISR 仅设置标志；活动缓冲区在 `TX_COMPLETE` 前不会复用。

队列容量为 16 帧，每帧最多 64 字节。驱动错误不会丢掉队首；`board_host_uart_tx_stats()` 返回拒收帧数和驱动写错误次数，供调试查看。队列满时，周期遥测允许由下一周期替代；一次性语音完成事件由 app 保留并优先重试。已有自定义 HAL 需同步适配新的 write 返回值、poll 和统计接口。

## 建议调试顺序

1. 只接串口：心跳 + SET_MODE/SET_VEL，用 stub 或实机看回环  
2. 电机开环 duty → 编码器方向 → 调 `TICKS_PER_METER` 与 PID  
3. 灰度循迹  
4. 超声波避障  
5. 改 `arm.c` 里示教角度  
6. 按 SYN6288 手册改 `voice.c` 帧格式  

## 本地冒烟（可选）

无板时可在 Linux 上粗编译检查符号（不能链真实 FSP）：

```bash
cd firmware/ra8
gcc -std=c11 -Wall -Wextra -Iinclude \
  src/{main,app,comm,motor,line_follow,obstacle,arm,voice,board_hal_stub}.c \
  -lm -o /tmp/pickup_firmware_stub
```

上面只构建无板程序，不包含需要生成的 `hal_data.h` 的 FSP 实现。在仓库根目录运行 `python3 -m pytest -q tests/test_firmware.py` 可检查实际 FSP HAL 的队列生命周期、顺序、忙后重试、容量边界，以及实际 app 的心跳停车和语音完成重试；测试也覆盖两份独立串口示例、RX 溢出、时基启用与禁用、计数回绕、无效帧及急停后的恢复。测试使用可控驱动替身，不访问实车。

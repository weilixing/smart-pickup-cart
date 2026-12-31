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
    board_hal_fsp.c.example   上板时改成 FSP 实现
```

## 接入 e2 studio

1. 新建 RA8 FSP 工程（按你的板型选 BSP）。  
2. 配置：电机 PWM、编码器、ADC、超声波测宽、舵机 PWM、双 UART、系统滴答。  
3. 把本目录 `include/` 加到头文件路径，把 `src/*.c` 加入工程。  
4. 复制 `board_hal_fsp.c.example` → `board_hal.c`，用 FSP API 填空；**不要**同时编译 `board_hal_stub.c`。  
5. 若工程已有 `hal_entry()`，可在其中调用 `app_init()` / `app_loop()`，不必用 `main.c`。

## 运行模式（下行 SET_MODE）

| mode | 含义 |
| --- | --- |
| 0 | 停车 |
| 1 | 遥控（跟 SET_VEL：vx / **vy 横移** / wz） |
| 2 | 循迹任务（内部循迹 + 避障） |
| 3 | 急停 |

心跳：500 ms 无任何下行帧 → 电机急停。

ROS 桥接器以 10 Hz 发送心跳，避免任务模式在两次心跳之间触发超时。

Host UART 的 `board_host_uart_write()` 现在返回 `bool`：`true` 表示整帧已复制入队，`false` 表示长度无效或队列已满。`board_host_uart_poll()` 由 `app_loop()` 调用，非阻塞地处理发送完成与重试。两者只能从同一个主循环调用，不能从 ISR 或多个任务并发调用。ISR 仅设置完成标志；活动缓冲区在 `TX_COMPLETE` 前不会复用。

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

上面只构建无板程序，不包含需要生成的 `hal_data.h` 的 FSP 实现。在仓库根目录运行 `python3 -m pytest -q tests/test_firmware.py` 可检查实际 FSP HAL 的队列生命周期、顺序、忙后重试、容量边界，以及实际 app 的心跳停车和语音完成重试；测试使用可控驱动替身，不访问实车。

# 接线表

## R3 电源板

**接线前先断开电池和 USB 供电。** 下表针号均指电源板。J1 的 1 脚接地，四路输出则都是 1 脚正、2 脚地。按壳体、板面丝印和断电导通结果核对两端，插头正面与线尾视角相反。

| 接口 | 板端 | 线束去向与注意事项 |
| --- | --- | --- |
| J1 · 输入 | XT60，1 接 P−、2 接 P+ | 只接独立 3S BMS 的受保护输出。各路负线回电源板，禁止另接裸电池负极 |
| J3 · 动力 | Mega-Fit，3S | 电机驱动 VM 与 GND。核对驱动器输入范围、堵转电流与制动回灌 |
| J4 · 常供 | XT30，3S | OrangePi AIpro 20T 两针主电池口。先核实针序与载流，禁接 RTC，禁同时接入 Type-C 供电。雷达、相机接香橙派 USB |
| J7 · 动力 | JST VH，6 V | 仅接额定电压兼容的舵机，信号另接。合计峰值超过 3 A 时先停用并复核容量，不能从香橙派 USB 补电 |
| J11 · 常供 | Mini-Fit Jr.，5 V | 预留给 RA8P1。**禁止接 3V3 排针**。未确认同版 5 V 受电入口前留空，电脑 USB 供电烧录时断开 J11 |

J2 总开关和 J303 动力继电器主触点都使用两根直焊线。**两脚均在正极回路，严禁接地。** J2.1 经总开关回 J2.2，J303.1 经 K301 的 COM、NO 回 J303.2。J301 为单独的十针控制插座。

J101、J201 分别接板外 5 V 和 6 V 模块。方盘 1 接 IN+，2 接 IN−，3 接 OUT+，4 接 OUT−。两根负线都要接，禁止短接 1 和 3。调好档位后先空载测压，负载只能接保护后的 J11 和 J7。普通杜邦线仅用于符合其额定条件的信号，供电线束按实际电流、压降和温升选择。

[板端逐针表](../hardware/power_board/schematic_draft/connector-net-map.csv) · [配对插头与装配](../hardware/power_board/schematic_draft/connector_assembly.md) · [控制线束](../hardware/power_board/schematic_draft/control_wiring.md) · [模块接线](../hardware/power_board/schematic_draft/ubec_wiring.md) · [上电检查](power_design.md)

## OrangePi AIpro ↔ 逐飞 RA8P1（用户 UART1 / SCI1）

实测本机 **UART2（ttyAMA1 / Pin11·36）环回不通**，请用 **UART7**：

| OrangePi 侧 | 40Pin | RA8P1 侧 | 说明 |
| --- | --- | --- | --- |
| UART7 TX | **Pin7** UTXD7 | → **P706**（SCI1 RX） | 交叉 |
| UART7 RX | **Pin29** URXD7 | ← **P707**（SCI1 TX） | 交叉 |
| GND | Pin6/9/14… | → GND | **必须共地** |
| — | 8 / 10 | 勿接 | 调试 UART0 |
| — | — | P208/P209 | RA8 调试口，勿接 Pi |

电平 **3.3V TTL**，**115200 8N1**。设备节点：`/dev/ttyAMA2`。  
冒烟：`python3 scripts/uart_ping_test.py /dev/ttyAMA2`  
固件：`firmware/ra8/examples/uart_led_ping.c`（替换 `new_thread0_entry.c`）。

## RA8 ↔ 底盘（后续）

| RA8 | 外设 | 说明 |
| --- | --- | --- |
| GPT PWM ×2 + GPIO 方向 | TB6612 / AT8236 | 左右侧电机 |
| 输入捕获 / 外部中断 | 编码器 A/B | 里程计与速度闭环 |

## RA8 ↔ 执行机构（后续，方案未最终锁定）

| 外设 | 接口 | 说明 |
| --- | --- | --- |
| 取货机构 | PWM / GPIO | 臂或吸盘等，待定 |
| SYN6288 | 建议独立 UART | 若 UART1 已给 Pi，勿占用 |

## OrangePi 其它

| 外设 | 接口 | 说明 |
| --- | --- | --- |
| YDLIDAR X3 | USB | 官方 ROS2 驱动 |
| USB 相机（可选） | USB | 免驱，v4l2 |

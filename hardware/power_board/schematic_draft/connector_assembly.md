# R3 电源板接头与装配

四路输出采用四种不同插头。电机和舵机接在急停控制的动力侧，香橙派和 RA8 在正常供电时可跨急停保持。表中针号均指电源板，配对端按壳体标记与逐线导通核对，不能照搬俯视图的左右顺序。电机和控制板的实际配对端子、针序与允许输入仍需单独确认。

| 位置 | 板端与针序 | 线束建议 |
|---|---|---|
| J1 · 电池 | [AMASS XT60PW-M](https://www.bto.pl/pdf/08040/XT60PW-M.pdf) 横插，1 接 BMS P−，2 接 P+ | [XT60-F](https://datasheet.lcsc.com/datasheet/pdf/b416c9b07e714c598b1984875eeef08b.pdf?productCode=C99863#page=9)，电池端用母头。断电时核对正端连到 F1，负端连到 GND |
| J3 · 电机 | [Molex Mega-Fit 76829-0002](https://www.molex.com/en-us/products/part-detail/0768290002)，1 接动力 3S，2 接地 | [170001-0102 壳](https://www.molex.com/content/dam/molex/molex-dot-com/products/automated/en-us/salesdrawingpdf/170/170001/1700010102_sd.pdf)或 [45136-0201 预制线](https://www.molex.com/en-us/products/part-detail/451360201)，后者为 150 mm 双头、12 AWG，需另核电机驱动端 |
| J4 · 香橙派 | AMASS XT30UPB-F 立式母座，1 接常供 3S，2 接地 | [XT30U-M](https://datasheet.lcsc.com/datasheet/pdf/b416c9b07e714c598b1984875eeef08b.pdf?productCode=C99863#page=7) 线端公头接经核实的主电池口，禁接 RTC，禁与 Type-C 供电并用 |
| J7 · 舵机 | [JST B2P-VH](https://www.jst-mfg.com/product/pdf/eng/eVH.pdf)，1 接 6 V，2 接地 | VHR-2N 壳配 SVH-41T-P1.1 端子，可选 18 AWG 预压线。仅供电，舵机信号另接 |
| J11 · RA8 | [Molex Mini-Fit Jr. 39-28-1023](https://www.molex.com/en-us/products/part-detail/0039281023)，1 接 5 V，2 接地 | [39-01-2020 壳](https://www.molex.com/en-us/products/part-detail/0039012020)配 [21534-12114 红线、21534-11114 黑线](https://www.molex.com/content/dam/molex/molex-dot-com/products/automated/en-us/salesdrawingpdf/215/215341/2153411115_sd.pdf)，各 300 mm、18 AWG。未确认 5 V 受电端前留空，禁接 3V3 或并联电脑 USB 电源 |
| J301 · 控制 | [Molex Micro-Fit 3.0 43045-1012](https://www.molex.com/en-us/products/part-detail/430451012)，2 × 5 针 | [43025-1000 壳](https://www.molex.com/en-us/products/part-detail/430251000)。按急停控制线束图逐针核对，只接控制回路 |

## 直焊线与固定

- **J2 和 J303 两组均为正极回路，无地线。** J2 的 1、2 分别到总开关输入和输出，J303 的 1、2 分别到 K301 主触点 COM、NO。两组均用固定线束直焊，在两端分别标线号，不做可换插的 2 针引线。每个焊孔成品孔径 3.0 mm，铜盘 5.0 mm，按 2.5 mm² 多股铜线预留。先核实线芯外径、绝缘厚度、弯曲半径和温升。每组线向板边引出，小扎带穿过两侧 1.6 × 3.6 mm 非金属化槽，固定在绝缘层上，背面留出扎带空间，车架另设线夹。
- J101、J201 采用 1.8 mm 成孔、3.3 mm 铜盘，方盘为 1 脚。另见降压模块接线说明。
- J4 使用项目封装 `PickupPowerDraft:XT30UPB-F_Pin1Positive`，源自 [KiCad Connector_AMASS](https://gitlab.com/kicad/libraries/kicad-footprints/-/blob/master/Connector_AMASS.pretty/AMASS_XT30UPB-F_1x02_P5.0mm_Vertical.kicad_mod)，沿用其 [CC BY-SA 4.0 与 KiCad 库例外](https://www.kicad.org/libraries/license/)。壳体与正负标记不变，原点移到正极，换编号和 1 脚焊盘形状，同时修正模型偏移。原库的 1 脚接负，**不可直接换回原封装**。实物 5 mm 脚距，核实 1.8 mm 成孔和壳体极性。

## 上板前检查

1. 按 [Mega-Fit 图纸第 2、4 页](https://www.molex.com/content/dam/molex/molex-dot-com/products/automated/en-us/salesdrawingpdf/768/76829/768290002_sd.pdf?inline=) 核对 J3 的 1.8 mm 电源孔、3.0 mm 定位孔和 16.4 × 17.28 mm 保留区。按 [Mini-Fit Jr. 图纸第 1、2 页](https://www.molex.com/content/dam/molex/molex-dot-com/products/automated/en-us/salesdrawingpdf/556/5566/039288160_sd.pdf?inline=) 核对 J11。其插合节距为 4.2 mm，两排板孔中心距为 5.5 mm，孔径 1.4 mm。
2. [Mega-Fit 规格表第 7 页](https://www.molex.com/content/dam/molex/molex-dot-com/products/automated/en-us/productspecificationpdf/768/76823/PS-76823-100-001.pdf#page=7) 给出两芯 12 AWG 镀锡铜线条件下的 23 A 参考值。J4 所列型号的板端与线端规格均为 15 A。J7 系列的 10 A 对应 16 AWG，J11 板端单触点上限为 9 A。实际能力由配对件、线径、压接、长度、保险和温升共同限制。
3. 断电检查插头能锁定，线束无交叉错位。先用限流电源、不接负载，测极性及各端口电压。验证急停后 J3、J7 失电，J4、J11 保电，释放后动力不自动恢复。插头分型仍需实物试插和逐线核对，禁止带电试错。

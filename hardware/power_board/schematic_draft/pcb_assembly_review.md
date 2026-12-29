# 候选 PCB 装配审查

审查日期：2026-12-29。对象为 180 × 130 mm、双面候选布局。本次只读检查封装、插接方向、网络用途、装配空间及安装孔；未修改 PCB 或原理图。

**结论：当前版本未发现确定的连接器壳体碰撞、封装越板边或安装孔保留区重叠，可继续完成布线与实物装配核对。它仍是候选布局，不是制造批准。** 当前仅有 6 段低电流 FB/COMP 走线，真实 DRC 为 0 条 violations，仍有 181 项未连接；不能由此推导整板电气、热或机械验证已经完成。

## 可复查版本

| 字段 | 内容 |
|---|---|
| PCB | `pickup_power_draft.kicad_pcb` |
| PCB SHA256 | `e9598e9f6bbeef6cbfe6ee229f7cc8d4c483a2dc8cb3587c5e8020279b9a8e4b` |
| manifest.source_xml | `pickup_power_draft.xml` |
| manifest.source_sha256 | `bdeb0472d8d84007474cf991508bb36310bcbeffd348787367627f5dd90a6d99` |
| 实际读取的 XML | `work/smart-pickup-cart-power-review/hardware/power_board/schematic_draft/pickup_power_draft.xml` |
| XML design/date | `2026-12-29T18:53:05+0800` |
| XML design/source | `work/smart-pickup-cart-power-review/hardware/power_board/schematic_draft/pickup_power_draft.kicad_sch`（省略工作区绝对路径） |
| 元件/网络 | 82 个电路元件、46 个网络、4 个安装孔 |
| 目视文件 | `pcb_preview/assembly-top.png`、`pcb_preview/assembly-bottom.png` |

检查使用 KiCad 9 pcbnew 直接读取实际板文件，对照原生封装焊盘、F.Fab 与 courtyard 边界；目视检查正反面装配图。另读取 `geometry_audit.json` 与 `pcb_drc.json`。旧文件 `pickup_power_layout_draft.kicad_pcb` 是中间版，不属于本结论。

## 接口方向与线束用途

| 接口 | pin 1 | pin 2 | 装配/接线用途 |
|---|---|---|---|
| J1，XT60PW-M | GND | BMS_PPLUS | 3S BMS 输出 |
| J2，Mega-Fit | FUSED_BAT | VIN | 外接总开关两端；两根均为正极回路导线 |
| J303，Mega-Fit | VSAFE | ACT_BUS | 外接 K301 主触点 COM/NO 两端；两根均为正极回路导线 |
| J3，Mega-Fit | MOTOR_3S | GND | 电机电池电压输出 |
| J4，Mega-Fit | PI_3S | GND | OrangePi 3S 输出 |
| J7，JST VH | +6V_SERVO | GND | 舵机 6 V 输出 |
| J11，JST VH | +5V_RA8 | GND | RA8 5 V 输出 |
| J301，JST VH | CTRL_FUSED | E_STOP_OK | 外接急停常闭触点 |
| J302/J305，JST VH | E_STOP_OK | RUN_COIL | 分别外接启动常开、保持常开触点 |
| J304/J306，JST VH | RUN_COIL | GND | 分别外接 K301/K302 线圈 |

以上是 PCB 接口针号，不是外部继电器本体的端子编号。板上 J2 标为 `MAIN SW IN/OUT`，J303 标为 `K301 CONTACT`，没有错误加上成对正负标记。

J1 使用原生 `Connector_AMASS:AMASS_XT60PW-M_1x02_P7.20mm_Horizontal`，保留 pin 1 为负、pin 2 为正。当前旋转 90°，插接面朝板左侧：pin 2 位于 (68, 65.8) mm，pin 1 位于 (68, 73) mm。PCB 正面朝上、从板左侧正对插接口看，为右正；在俯视图中则为上正下负。原生封装自带的正负丝印与网络一致。

AMASS V1.2 原图安装几何与当前封装相符：电源脚间距 7.2 mm、孔径 2.7 mm，两个固定槽为 0.6 × 1.7 mm、中心距 13.5 mm。两个无编号固定槽在库中是无网络 PTH 焊盘，不是 NPTH。该核对限于 XT60PW-M 原版，不能自动替代 XT60PW-M30 的机械核定。

J1 F.Fab 插接前缘约 x=51.65 mm，距左板边 x=50 mm 内缩 1.65 mm；courtyard 距板边 1.105 mm。板上前方没有另一元件挡住插接方向。实际配对插头、线缆转弯、机壳开口和应力释放尚未建模。其余 Mega-Fit/JST VH 均为竖直插接封装，需要板上方拔插空间，不是朝板边水平出线。

## 装配空间与主要候选风险

1. **线束功能防误插仍需落地。** J2/J303/J3/J4 使用相同 Mega-Fit；开关短接线束若误插到电机或 Pi 输出，会把输出正极短接至 GND。J7/J11 和控制端口使用相同 JST VH，存在 5 V、6 V 与控制线束混插可能。功能丝印已具备；采购线束前仍需确定不同键位/不同壳体方案，或固定线束布置、清楚的两端编号和逐针检查。板端 pin 1/2 不能代替确认对端针序。

2. **J7 与右下安装孔较近。** J7 与 H3 的 courtyard 最小轴向间距约 0.513 mm；当前约 7 mm 直径的 M3 头部保留区没有碰撞。实际螺钉头、垫圈、套筒工具若超出该保留区，需重新核对，不能默认可用更大垫片。J7 与 F601 的 courtyard 间距已约 4.82 mm，与 TP602 约 2.00 mm；其配对壳体、锁扣操作和手指空间仍需试装。

3. **背面 8 只无源器件可以按现几何放入，但手焊空间较紧。** C103/C203 的 courtyard 距最近 LM2678 通孔焊盘边缘约 0.445 mm；C104/C204 距最近 STPS 焊盘约 0.805 mm；R102/R202 最近约 0.755 mm；R101/R201 最近约 2.025 mm。本次未发现这些 courtyard 与通孔焊盘相交。上述数值是二维余量，不代表烙铁、突出引脚、焊锡堆或清洗工具已经验证。

4. **散热器仍只是矩形空间预留。** 7 个预留矩形未与其它正面元件或彼此相交，所有元件 courtyard 在板框内。实际散热器的后背贴合位置、紧固孔、总高度、绝缘件与线束走向尚未确定。LM2678 的金属片为 GND，STPS 为开关节点，MOSFET 为漏极，不能直接共用一个未绝缘的金属散热器。候选安装孔位置和板尺寸也未与机箱冻结。

5. **封装候选与实物版本仍需一致。** XT60 原版与 ALPS 按钮已对照原厂安装图；Mega-Fit 76829-0002 和 Littelfuse 178.6165 的本地封装来自具体 KiCad 库型号，但原厂对应机械图的完整实物核对尚未收齐。配对壳体、压接端子、线径及压接工具仍要选定。不能以库中有同系列名字替代完整料号核定，也不能用 AC 额定值替代本项目 DC 载流确认。

## 候选手焊顺序

1. 在未装散热器和高器件前，先装并检查背面 C103/C104/C203/C204、R101/R102/R201/R202；对照镜像背面图核对位号与阻值。
2. 装正面小型 SMD、控制器和取样电阻，保留探针和检查焊点的通道；随后装低矮通孔器件、按钮及 TO-220 器件。TO-220 引脚焊接和剪脚时保护邻近背面陶瓷电容，检查残余引脚与焊锡没有碰到背面元件。
3. 再装电解电容、接插件、保险座等高器件。电解极性、XT60 极性与每条线束逐针按网络表核对；建议先用原尺寸打印图或孔位样板进行器件试插和接头拔插试验。
4. 最后安装经核对的独立散热器、绝缘件及机架，确认其不挤压电容、锁扣、线束和测试点；再执行单独的电气调试流程。本审查不涉及带电操作或实车连接。

## 资料索引

- AMASS《XT60PW-M 规格书》V1.2，第 1 页，原厂文件镜像：<https://www.bto.pl/pdf/08040/XT60PW-M.pdf>；本地 `work/review-power/datasheets/xt60pw-m-original.pdf`。
- JST VH 原厂目录，安装及配对件资料：<https://www.jst-mfg.com/product/pdf/eng/eVH.pdf>。
- Molex 768290002 原厂产品页：<https://www.molex.com/en-us/products/part-detail/768290002>。
- ALPS SKHH 原厂目录，第 4 页 Drawing 2：<https://tech.alpsalpine.com/cms.media/product_catalog_ta_01_skhh_en_bf15276fa8.pdf>。
- 其它候选的原厂来源、未核定项及具体 footprint ID 见 `connectors_candidate.json`、`power_components_candidate.json`、`custom_footprint_modifications.json`。这些记录保持候选状态。

集成时将 10 个裸测试孔的原理图属性改为不计入采购 BOM，与 PCB 保持一致；PCB、焊盘、网络、位置和预览未变化。此处 XML 哈希已更新为该元数据修正版本。

# R2 PCB 布局与布线审查

日期：2026-12-29。状态：**整板布线与工程规则检查已完成，尚未批准制造。** 最终板 SHA256 为 `430591040aa7fa169689ee8b414d071eae4806992f2a795f381767120840eeb8`；实际 424 段走线、263 个过孔、2 个 GND 铺铜区，完整 DRC 为 0 违规、0 未连接。

本版把八页原理图的 82 个电气器件和 46 个网络映射到真实 KiCad PCB，另外增加 4 个仅用于机械安装的 M3 非金属化孔。原理图、PCB 和库一并交付，可从 KiCad 继续编辑；不是一张示意图片。最新几何、走线数量及未连接项以同目录 `layout_manifest.json`、`pcb_drc.json` 和 `pcb_netlist_audit.json` 为准。

## 外形与线束

工作外形暂定 180 × 130 mm，双层、1.6 mm 板厚，后续按底盘调整。2 oz 铜是布线阶段的预算假设，不代表这块板已经具备 20 A 连续载流能力。四个安装孔的位置尚未与底盘核对。

两块开发板通过线束连接，不做直接对插。板端接口不必与开发板排针位置对齐，但仍需确认开发板允许从哪个接口受电。RA8 的 3V3 丝印不能作为输入许可，本板 J11 的约 5 V 不可接上去。普通杜邦线及其接触件没有统一的 3 A 保证，供电线束须按端子额定、线长、温升和压降选取。

## 已落实到工程的封装选择

| 位号 | 候选和落实事项 |
| --- | --- |
| J1 | AMASS XT60PW-M 横插；本项目封装 pad 1 负、pad 2 正。原理图已同步为 1=GND、2=BMS_PPLUS，不再沿用通用连接器的 1 正假定 |
| J2、J3、J4、J303 | Molex Mega-Fit 76829-0002 立式候选；具体配对壳体、端子、线径和防误插措施待定 |
| J7、J11、J301/302/304/305/306 | JST B2P-VH 候选；相同壳体的不同电压/用途接口仍需防误插方案 |
| F1、F101/201/301/402/403/501/601 | Littelfuse 178.6165.0001 ATO 通孔保险座候选；熔芯具体料号及曲线尚未冻结 |
| U101/U201 | LM2678T-ADJ，TO-220-7、两排错位 5.08 mm；项目孔径 1.2 mm |
| D101/D201 | STPS10L60D，TO-220AC，1=K、2=A；项目孔径 1.3 mm |
| Q1/Q501/Q601 | CSD18536KCS，1=G、2=D/金属片、3=S；采用 TI 推荐的 1.2 mm 孔 |
| L101/L201 | Würth 74435583300，33 µH，HCI-2212；大体积电感的铜焊盘可手焊，实际焊接需足够热量 |
| C101/102/201/202 | Panasonic EEUFR1V471L，470 µF / 35 V，D8、脚距 3.5 mm |
| C105/C205 | Panasonic EEUFR1V561，560 µF / 35 V，D10、脚距 5 mm |
| C504/C604 | Panasonic EEUFR1H220，22 µF / 50 V，D5、脚距 2 mm；符号改为有极性电解 |
| SW501/SW601 | ALPS SKHHAMA010，6 × 6 × 5 mm，常开；项目孔径 1.0 mm，避免把四实体脚当四个独立触点 |

所有表项均已落实到当前布线工程，但仍保持采购与实物验证候选状态。厂家数据与选型证据保存在 `footprint_assignments.json`、`power_components_candidate.json`、`connectors_candidate.json` 和 `footprint_modifications.json` 中；完整逐件表由原理图网表生成。库中的三维模型引用可能需要另装 KiCad 3D 库，不影响本版二维编辑。

J2 是总开关回路的两个正极端，J303 是动力继电器常开触点回路的两个正极端；**两者不是正负电源口，不得接 GND。** J3/J4/J7/J11 才是对应输出的电源与 GND。线束应逐针按 `connector-net-map.csv` 制作，开发板端的针序不能从本板编号推导。

J1 的插接面朝板左侧。以 PCB 正面朝上、从板左侧正对插接口观察，右触点为正；在 PCB 俯视图中表现为上正下负，不能把两个观察方向混用。

XT60 核对使用原版 XT60PW-M V1.2 机械图；不能混用新 XT60PW-M30 的额定值并假定同脚位。Molex 的原厂产品额定已核对，但正式配对图纸、配对端子与插拔空间仍须采购前核准。JST 公布的 10 A 条件包含 AWG16 导线，不能直接当作任意杜邦线的能力。ATO 保险座的 22.5 A 连续额定也不构成整板 20 A 热验证。

## 布局与验证范围

输入、分配、急停端口、两路降压和两路输出保护分别布置。降压的高频输入陶瓷与自举电容靠近芯片相应引脚，C103/C104/C203/C204 和反馈电阻 R101/R102/R201/R202 位于背面，以缩短引脚附近的回路；装配需同时查看正面和背面图。先焊背面无源器件，再插装 TO-220 并按装配空间修剪引脚。

TO-220 散热预留框仅代表占地预算，还没有选定散热器。LM2678 金属片为 GND、续流二极管金属片为 SW、MOS 金属片为漏极；不能把不同网络裸装到同一导电散热器。散热器的三维高度、螺钉和绝缘件仍需机械验证。

R2 已布通主输入、常供/动力母线、两路 buck、两路 OCP、急停控制及各测试点。F.Cu/B.Cu 两面 GND 铺铜和 182 个 GND 过孔（其中 166 个为本轮筛选补充的 stitching）保留功率回流；功率地焊盘采用实心连接。四路输出 J3/J4/J7/J11 均已标明 `1 + / 2 GND`，J1 标 `1 GND / 2 +`，J2/J303 标 `1 IN / 2 OUT`；五控制口标识已跟随实际位置。

检查分三层保存：

1. KiCad ERC 和原理图连接断言检查电气定义；它们不验证实物额定或布线。
2. `audit_pcb_netlist.py` 逐个比较原理图导出的元件、焊盘编号、焊盘网络、层级关联、极性和关键孔径；通过仅表示焊盘定义一致。
3. KiCad PCB DRC 检查实际几何、原理图一致性及未连接项。本版要求默认严格模式下违规与未连接均为零；当前完整板达到 0/0，不依赖 placement-only 模式。一般铜间距 0.30 mm，最小线宽 0.25 mm；仅 U1 自身封装 pad-to-pad 间距例外为 0.20 mm，外部走线和过孔仍受一般规则约束。

主电流铜、显式 buck 回流、OCP Kelvin 取样及信号/功率交界均已合并检查；独立审查确认所选 B.Cu 回流区域连续，高电流 GND 焊盘不依赖细控制线。详细证据和短颈预算见 `pcb_routing_review.md`。尚需实测闭环稳定性、端到端压降、铜箔/端子温升、短路 SOA 及电机回灌；在这些制造条件闭合前，不导出 Gerber 或钻孔生产包。

## 关键原厂依据

- [TI LM2678](https://www.ti.com/lit/ds/symlink/lm2678.pdf)：NDZ 封装、输入旁路、短开关回路、反馈与热布局。
- [TI CSD18536KCS](https://www.ti.com/lit/ds/symlink/csd18536kcs.pdf)：引脚、KCS 封装及 1.2 mm 推荐孔。
- [ST STPS10L60](https://www.st.com/resource/en/datasheet/stps10l60.pdf)：TO-220AC 引脚截面及极性。
- [AMASS XT60PW-M V1.2 原厂图纸（经销商镜像）](https://www.bto.pl/pdf/08040/XT60PW-M.pdf)：外形、孔位与极性。
- [Molex 76829-0002](https://www.molex.com/en-us/products/part-detail/768290002)、[JST VH](https://www.jst-mfg.com/product/pdf/eng/eVH.pdf)：板端连接器候选。
- [Littelfuse ATO/FLR](https://www.littelfuse.com/assetdocs/ato-flr-datasheet?assetguid=bef6771d-7ae2-4b18-8f55-8cde6402100a)：保险座直流额定。
- [Würth 74435583300](https://www.we-online.com/components/products/datasheet/74435583300.pdf)、[Panasonic FR](https://industrial.panasonic.com/cdbs/www-data/pdf/RDF0000/ABA0000C1259.pdf)：磁件、电解候选尺寸及条件。
- [ALPS SKHHAMA010](https://tech.alpsalpine.com/e/products/detail/SKHHAMA010/)、[SKHH 原厂图纸](https://tech.alpsalpine.com/cms.media/product_catalog_ta_01_skhh_en_bf15276fa8.pdf)：最低额定、孔位及触点组。

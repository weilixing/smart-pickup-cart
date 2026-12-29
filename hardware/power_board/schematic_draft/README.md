# pickup_power_draft：八页原理图与 R2 布线工程

**R2 / 2026-12-29：整板布线完成，工程审查版，尚未批准制造。** 本目录提供可编辑 KiCad 原理图和 PCB。82 个电气器件、46 个网络、4 个机械安装孔已落实；实际包含 **424 段走线、263 个过孔和 2 个 GND 铺铜区，KiCad DRC 为 0 违规、0 未连接**。板尺寸暂为 180 × 130 mm，双层、1.6 mm，2 oz 铜为设计假设；没有 Gerber、经实测确认的整板连续额定值或采购冻结 BOM。

用 KiCad 9 打开 `pickup_power_draft.kicad_pro`，可编辑同名根原理图和 PCB；其余七张子页必须一起保留。`PickupPowerDraft.kicad_sym`、`sym-lib-table`、`fp-lib-table` 和 `libraries/` 是项目本地库，不要遗漏。原理图是电气编辑入口，校验脚本不会重新生成或覆盖源图。

| 页 | 内容 |
| --- | --- |
| 1 | 四路供电连接总览 |
| 2 | 总保险、外接总开关、LM74500-Q1 + N-MOS 防反接 |
| 3 | 常供 5 V LM2678 降压，额外预留继电器控制用电 |
| 4 | 动力母线后的 6 V LM2678 降压 |
| 5 | 外接急停、启动、动力与保持继电器端口 |
| 6 | OrangePi 三串电池输出及电机输出 |
| 7 | RA8 约 5 V 支路的限流、锁断、人工复位与保险 |
| 8 | 舵机约 6 V 支路的限流、锁断、人工复位与保险 |

两路输出保护为 LTC4210-2 锁断型。设计目标是持续承受 3 A，名义限流约 3.57 A 后延时锁断，**不是精确 3 A 钳位**。6 V 门限、温升、短路 SOA 及实际负载仍未验证。

RA8 的 `J11` 是电源板输出端，**不是 RA8 排针编号**。用户提供的 3V3 丝印不能证明可从该脚供电，因此图中没有连接 RA8 的 3V3。最终接线待同版电源资料核实；不能把本板 5 V 与电脑 USB VBUS 直接并联。

## 文件用途

- `*.kicad_sch`、`pickup_power_draft.kicad_pcb`、`*.kicad_pro`、本地符号及封装库：可编辑源工程。
- `pickup_power_draft.pdf`、`svg/`：对应本版的阅读预览。
- `pickup_power_draft.xml`：KiCad 实际导出的网表。
- `components-candidate-review.csv`：从网表逐元件导出的 82 件候选清单，含候选料号、封装、选型状态和采购 BOM 是否包含该项；10 个裸测试孔不需另购元件；还不是采购冻结表。
- `connector-net-map.csv`：本板端口针号与网络的对应表，不代表配对设备的针序。
- `erc.json`、`erc-summary.json`、`audit_*.json`：规则检查及独立连接审查记录；不替代电路、机械、热或制造验证。
- `design_review.md`、`design_bounds.json`、`output_protection_calculations.json`：器件依据、参数预算及未闭合事项。
- `pcb_layout_review.md`、`layout_manifest.json`、`pcb_netlist_audit.json`、`pcb_drc.json`：本版放置/布线状态、几何信息、独立焊盘核对及真实 DRC。
- `pcb_routing_review.md`、`routing/`：R2 主电流路径、buck、OCP、回流与合并记录；区分已完成的铜连接审查和仍需实测的载流/热条件。
- `pcb_assembly_review.md`：独立装配审查，包含 XT60 观察方向、线束接口、手焊顺序和安装孔限制。
- `pcb_preview/`：同一最终板的高对比正面装配图、镜像背面装配图和红/蓝双层铜图。散热框及 owner 位号仅为 User.Drawings 预留说明，不是已选定散热器或丝印安装件。

## 复核方法

在本目录运行 `./verify.sh`，需要系统中有 KiCad 9 的 `kicad-cli` 与 Python 3；也可设置 `KICAD_CLI=/完整路径/kicad-cli`。脚本从原理图重新导出 ERC、网表、预览和候选清单，再检查关键连接及参数预算。原理图改动后，独立连接断言可能需要随已审查的新设计更新，不能为让检查变绿而删除断言。

PCB 复核运行 `./verify_pcb.sh`，另需可导入 KiCad `pcbnew` 的 Python（可设置 `PCBNEW_PYTHON`）。**本版按默认严格模式复核，要求违规和未连接均为零**；不依赖 `--placement-only`。规则为最小线宽 0.25 mm、一般铜间距 0.30 mm；仅 U1 自身封装焊盘之间设 0.20 mm 间距例外，以容纳其 0.24/0.26 mm 固有焊盘间距。该例外不适用于外部走线、过孔或其它器件，也没有忽略 DRC 项。检查成功仍保留 `fabrication_ready=false`，因为它不验证电机回灌、热、短路 SOA 或实物装配。

## 原理图以外仍需采购或选定

| 器件 | 本版候选/要求 |
| --- | --- |
| 动力继电器 K301 | 宏发 HF105F-5，5 V 线圈、单常开，20 A / 28 VDC 阻性候选；具体订货编码、快接端子和电机开断能力待核 |
| 保持继电器 K302 | Omron G5LE-1A DC5 候选；外接保持触点与线圈分别接图中接口 |
| 急停与启动按钮 | 分别为常闭、常开触点，承担两只线圈的总电流，直流额定及实际机械形式待选 |
| 总开关、保险座、端子与线束 | 板端候选已分配封装，见布局说明；配对端子、线径、开关及熔断配合仍待核定 |
| 电池与 BMS | 独立 3S2P 电池包及 3S BMS 建议见上级 `battery_spec.md`，不在本板上实现逐串保护或充电 |
| 散热器 | LM2678、二极管和 MOS 按实测选定；不同金属片网络不得未经绝缘共用散热器 |

R2 已完成布线及连接审查；制造/装车前仍需确认电机与驱动、制动回灌、开发板接口、底盘孔位及温升条件。现有丝印明确 J1 为 1 GND / 2 正，J3/J4/J7/J11 为 1 正 / 2 GND，J2/J303 为 1 IN / 2 OUT。相同壳体仍可能误插，丝印不等于机械防错。详细边界见 `design_review.md` 和 `pcb_assembly_review.md`。

# pickup_power_draft：八页原理图与 PCB 布局草稿

**R1 / 2026-12-29 / 不能投板。** 本目录提供实际可编辑 KiCad 原理图与 PCB 器件放置草稿。82 个电气器件、46 个网络和 4 个机械安装孔已建立；板尺寸暂为 180 × 130 mm，主功率布线未完成，没有 Gerber、已验证的连续额定值或生产 BOM。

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
- `pcb_layout_review.md`、`layout_manifest.json`、`pcb_netlist_audit.json`、`pcb_drc.json`：本版布局状态、几何信息、独立焊盘核对及真实 DRC。
- `pcb_assembly_review.md`：独立装配审查，包含 XT60 观察方向、线束接口、手焊顺序和安装孔限制。
- `pcb_preview/`：由同一块板导出的正反面装配预览；散热框为预留空间，不是已选定散热器。

## 复核方法

在本目录运行 `./verify.sh`，需要系统中有 KiCad 9 的 `kicad-cli` 与 Python 3；也可设置 `KICAD_CLI=/完整路径/kicad-cli`。脚本从原理图重新导出 ERC、网表、预览和候选清单，再检查关键连接及参数预算。原理图改动后，独立连接断言可能需要随已审查的新设计更新，不能为让检查变绿而删除断言。

PCB 复核运行 `./verify_pcb.sh`，另需可导入 KiCad `pcbnew` 的 Python（可设置 `PCBNEW_PYTHON`）。默认模式遇到未连接也返回失败；本版预期尚有未连接。仅审查放置时可显式使用 `./verify_pcb.sh --placement-only`，报告仍保留未连接数量并标记 `fabrication_ready=false`，不能把该模式成功当作布线通过。

## 原理图以外仍需采购或选定

| 器件 | 本版候选/要求 |
| --- | --- |
| 动力继电器 K301 | 宏发 HF105F-5，5 V 线圈、单常开，20 A / 28 VDC 阻性候选；具体订货编码、快接端子和电机开断能力待核 |
| 保持继电器 K302 | Omron G5LE-1A DC5 候选；外接保持触点与线圈分别接图中接口 |
| 急停与启动按钮 | 分别为常闭、常开触点，承担两只线圈的总电流，直流额定及实际机械形式待选 |
| 总开关、保险座、端子与线束 | 板端候选已分配封装，见布局说明；配对端子、线径、开关及熔断配合仍待核定 |
| 电池与 BMS | 独立 3S2P 电池包及 3S BMS 建议见上级 `battery_spec.md`，不在本板上实现逐串保护或充电 |
| 散热器 | LM2678、二极管和 MOS 按实测选定；不同金属片网络不得未经绝缘共用散热器 |

后续布板还需要电机/驱动、制动回灌、开发板接口、底盘孔位和温升条件。材料可审查不等于可以装车；详细边界见 `design_review.md`。

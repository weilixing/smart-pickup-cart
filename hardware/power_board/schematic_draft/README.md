# R3 四路共地电源板 · KiCad 9

打开 [pickup_power_draft.kicad_pro](pickup_power_draft.kicad_pro)。请下载整个目录，保留原理图各子页、工程库、库表和自定义规则。沿用工程文件名，修订版可从图框和板上 R3 丝印辨认。

[原理图 PDF](pickup_power_draft.pdf) · [可编辑原理图](pickup_power_draft.kicad_sch) · [可编辑 PCB](pickup_power_draft.kicad_pcb) · [打印装配图](pcb_preview/assembly-1to1.pdf) · [双层铜图](pcb_preview/copper-two-layer.png)

| 正面 · 元件面 | 背面 · 从焊接面看 |
| --- | --- |
| ![R3 正面](pcb_preview/board-top.png) | ![R3 背面](pcb_preview/board-bottom.png) |

图中为裸板。PCB 为 99 × 99 mm，四孔中心距 90 × 90 mm。开关、两个降压模块、两只继电器和电池包均需另行固定。**本版供装配与电气评审，未生成生产文件，尚未实测载流或温升。**

## 查图与接线

八页原理图按供电顺序阅读。板外元件通过 J 位号接入，继电器与按钮的外接线见控制线束表。

| 图纸 | 用途 |
| --- | --- |
| [总图](svg/pickup_power_draft.svg) · [输入](svg/pickup_power_draft-input_protection.svg) | 3S 电池、主保险、总开关与防反接 |
| [5 V 模块](svg/pickup_power_draft-buck_5V.svg) · [6 V 模块](svg/pickup_power_draft-buck_6V.svg) | 常供和动力各一块外置降压模块，经 J101、J201 进出 |
| [启停](svg/pickup_power_draft-estop_and_actuator_bus.svg) · [3S 支路](svg/pickup_power_draft-battery_voltage_branches.svg) | J301 控制、J303 动力触点、J3 电机和 J4 香橙派 |
| [5 V 保护](svg/pickup_power_draft-protection_ra8.svg) · [6 V 保护](svg/pickup_power_draft-protection_servo.svg) | 过流保护、手动复位、J11 和 J7 |

- [装配顺序与测试点](pcb_assembly_review.md) · [板上候选物料](components-candidate-review.csv) · [板外采购清单](../../../docs/bom.md) · [逐针网络](connector-net-map.csv)
- [接口和线束](connector_assembly.md) · [降压模块](ubec_wiring.md) · [启动和急停](control_wiring.md) · [电池与独立 BMS](../battery_spec.md)
- [电路边界](design_review.md) · [布局](pcb_layout_review.md) · [布线](pcb_routing_review.md) · [主电流与回流](main_power_routing_review.md) · [带载前检查](../../../docs/power_design.md)

**J2、J303 均为正极回路，两个孔都不能接地。** J4 只接香橙派三串电池口，断开 Type-C 电源。J11 预留 5 V，RA8P1 的 3V3 排针禁止接入。受电入口核实前留空，继续单独使用电脑 USB 供电烧录。

## 复核方法

用 KiCad 9.0.9、标准符号库、Bash、Python 3 和同版本的 pcbnew Python 绑定。在此目录依次执行，必要时用 KICAD_CLI 和 PCBNEW_PYTHON 指定程序路径。

```bash
./verify.sh
./verify_pcb.sh
```

第一步刷新 [ERC](erc-summary.json)、网表、原理图预览、清单、[拓扑](audit_power_topology.json)和[保护电路](output_protection_audit.json)。第二步核查封装和铜连接，执行包含网表一致性检查的完整 [DRC](pcb_drc_summary.json)。改板后先在 KiCad 中重新铺铜并保存。两步均不改写设计源文件。新版铜皮、孔位或布线变更后应逐项复核[回归检查基准](routing/README.md)，另行导出板图预览。现有[预览清单](pcb_preview/preview_manifest.json)记录对应板文件及各图的 SHA-256。

[检查脚本复核记录](verification_review.md)列出 8 组正常和异常回归，以及重新运行的方法。

# R3 四路共地电源板

**99 × 99 mm，元件全部在正面。** 一组带独立 BMS 的 3S 电池给电机驱动、OrangePi AIpro 20T、机械臂舵机和 RA8P1 供电。两块预接线降压模块、总开关、启停按钮和两只继电器在板外固定，装车时需另留空间。

[打开 KiCad 工程](schematic_draft/pickup_power_draft.kicad_pro) · [查看原理图](schematic_draft/pickup_power_draft.pdf) · [PCB 源文件](schematic_draft/pickup_power_draft.kicad_pcb) · [板图预览](schematic_draft/pcb_preview/)

| 正面 · 元件面 | 背面 · 焊接面 |
| --- | --- |
| ![R3 正面](schematic_draft/pcb_preview/board-top.png) | ![R3 背面](schematic_draft/pcb_preview/board-bottom.png) |

[1∶1 装配图](schematic_draft/pcb_preview/assembly-1to1.pdf)按实际大小打印，先确认横纵孔距均为 90 mm。图中为裸板，两块模块与外置继电器单独布置。

## 四路输出

| 接口 | 板端插头 | 用途 | 按下急停后的设计行为 |
| --- | --- | --- | --- |
| J3 | Mega-Fit | 受保护 3S → 电机驱动 | 切断 |
| J4 | XT30 | 受保护 3S → 香橙派主电池口 | 保电 |
| J7 | JST VH | 固定 6 V → 舵机，目标连续 3 A | 切断 |
| J11 | Mini-Fit Jr. | 5 V → RA8，目标连续 3 A | 保电 |

J1 为 XT60 输入，1 脚接地、2 脚接正。四路负载输出均为 1 脚正、2 脚地。各负载回线接电源板，禁止绕过 BMS。J2 和 J303 接开关与动力继电器触点，**两根线均在正极回路**。急停保电以总开关、BMS 与常供支路正常为前提。

**香橙派仅接三串主电池口，不与 Type-C 同时供电。RA8 的 3V3 排针禁止接 5 V。** RA8 受电入口确认前保持 J11 空置。

## 装车与手焊

- 板厚暂按 1.6 mm，双层、每面 2 oz 成品铜为设计预算。四个 Ø3.2 mm M3 安装孔的中心距相邻两条板边各 4.5 mm，孔距 90 × 90 mm。先核对底盘、柱高、插头拔插和扎带空间。H2 靠近 J3，H3 靠近 J7，需用实物检查螺钉头、垫圈和套筒间隙。
- 小阻容以 0805 和 1206 为主，接口和功率管采用通孔件。U1 的 TSOT-23-8 引脚间距约 0.65 mm，手焊时先装小贴片并放大检查，再装通孔件和线束。
- J101、J201 各四个焊孔，分别连接板外的 5 V、6 V 模块。按引线功能接线，不要求模块插针孔距。J301 将启停按钮、保持触点和两组线圈集中到一条控制线束。

[接口与装配](schematic_draft/connector_assembly.md) · [降压模块](schematic_draft/ubec_wiring.md) · [启动和急停控制](schematic_draft/control_wiring.md) · [整车接线](../../docs/wiring.md)

## 工程资料与检查

- [供电路径](architecture.md) · [电池与 BMS 建议](battery_spec.md) · [整车功率预算和上电验证](../../docs/power_design.md)
- [板上候选元件](schematic_draft/components-candidate-review.csv) · [板外采购项](../../docs/bom.md) · [逐针连接](schematic_draft/connector-net-map.csv)
- 按[工程说明](schematic_draft/README.md)用 KiCad 9 打开 `pickup_power_draft.kicad_pro`，保留各子页、设计规则、工程库及库表。当前网表含 62 个电气位号、36 个网络。具体放置和布线统计见 [布局清单](schematic_draft/layout_manifest.json)，检查结果见 [ERC](schematic_draft/erc.json) 和 [PCB 规则检查摘要](schematic_draft/pcb_drc_summary.json)。

从仓库根目录复核，需 KiCad 9 的命令行程序和可导入 `pcbnew` 的 Python。脚本会刷新导出文件与报告。

```bash
cd hardware/power_board/schematic_draft
./verify.sh
./verify_pcb.sh
```

**制造和带载验证尚未完成。** 20 A 总保险属于候选值。电机回灌、主电流温升、端子载流、短路保护、急停时间及开发板受电条件都要实测或核定。不要用历史 Gerber 下单。旧版仅供 [Git 历史对照](https://github.com/weilixing/smart-pickup-cart/tree/5f0a085e34be0b80c2b5c13bbf9c3c76948505ba/hardware/power_board)。

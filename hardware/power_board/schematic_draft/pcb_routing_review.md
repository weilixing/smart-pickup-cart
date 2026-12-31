# R3 布线与检查结果

[两层叠图](pcb_preview/copper-two-layer.png)按元件面坐标对齐，红色为 [F.Cu](pcb_preview/copper-front.svg)，蓝色为 [B.Cu](pcb_preview/copper-back.svg)。背面接线请改用[背面图](pcb_preview/board-bottom.png)。

- 36 个网络，285 段走线、169 个过孔，其中 117 个接地。两面各一片 GND 区。底层地铜检查和主电流路径见[详细记录](main_power_routing_review.md)。
- 默认铜间距 0.30 mm，最小线宽 0.25 mm，丝印间距 0.16 mm。[局部规则](pickup_power_draft.kicad_dru)仅允许 U1 自身焊盘之间按 0.20 mm 检查，不放宽焊盘与外部铜的距离。无 DRC 排除项。
- [网表与焊盘核对](pcb_netlist_audit.json)检查位号、封装、针号和网络。[输出保护布线检查](routing/output_protection/routing_audit.json)独立检查两路非地铜连接和分流器取样点。两个报告各自只覆盖列明的范围。
- [KiCad 原生 DRC](pcb_drc.json)采用全部走线错误和原理图一致性检查。[严格模式摘要](pcb_drc_summary.json)记录本次零违规、零未连、零一致性差异及文件哈希。制板厂工艺、连接器和实测载流仍需核定。

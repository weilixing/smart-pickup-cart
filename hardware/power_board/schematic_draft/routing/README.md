# R3 布线复核

布线源文件是上级目录的 [KiCad PCB](../pickup_power_draft.kicad_pcb)。在该目录先运行 `./verify.sh` 再运行 `./verify_pcb.sh`，无需执行布线生成器。脚本只读取设计源文件并更新派生报告。

- [主路](../audit_main_power_routes.py)按 VSAFE、ACT_BUS 和保险前后各段端点检查正极路径。
- [地铜](../audit_ground_sections.py)逐层检查已保存的实际填充区，测试截面和端点说明见[回流核对](../main_power_routing_review.md)。
- [局部布线](output_protection/audit_local_routing.py)用 pcbnew 读取真实铜连接，按[坐标基准](output_protection/routing_delta.json)核对两路模块和输出保护的走线、过孔和 Kelvin 取样。基准使用绝对 mm 坐标，移动电路后需结合实际网表独立复核。

新布局若导致旧检查点失效，先查明电流路径、采样点和地铜的变化，再更新坐标和验收条件。检查通过仅表示满足所列几何和连接条件。

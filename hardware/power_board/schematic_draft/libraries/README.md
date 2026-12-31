# R3 project footprint libraries

The project includes 2D footprints from the [KiCad 9 community libraries](https://gitlab.com/kicad/libraries/kicad-footprints). See [upstream packages](source_packages.json) and the [CC BY-SA 4.0 license with the KiCad electronic-design exception](KICAD_LIBRARY_LICENSE.md). No 3D models are bundled.

The project-specific library contains five footprints.

| Footprint | Changes or purpose |
| --- | --- |
| CSD18536KCS_TO2203_Drill1p2 | KiCad TO-220-3_Vertical with 1.2 mm holes |
| SW_ALPS_SKHHAMA010 | KiCad SW_PUSH_6mm_H5mm with 1.0 mm holes |
| XT30UPB-F_Pin1Positive | Based on the KiCad AMASS XT30UPB-F. Positive pad renumbered to 1 with updated origin, pad shape and model offset. Do not replace it with a negative-first footprint. |
| UBEC_Wire_4 | Four direct wire pads for an external regulator |
| WirePair_2p5mm2_P7p2_CableTie | Two direct wire pads and two strain-relief slots |

Check finished hole sizes, terminals, cable fit and polarity against physical samples. See [assembly details](../connector_assembly.md).

"""Ideal-CCM screening, not a simulation or a continuous-current qualification.
Source: TI LMR51430 SLUSEF4A, electrical characteristics.
The input window is a provisional calculation assumption, not a BMS setting.
"""
import itertools
import json
from pathlib import Path

FREQ = (450e3, 560e3)
VIN = (9.0, 12.6)
VREF = (0.591, 0.609)
R_TOL = 0.001
L_TOL = 0.20
I_HS_MIN = 3.67
I_LS_MIN = 2.75
LOAD = 3.0

rails = {'logic_5v': (73200, 10000), 'servo_6v': (90900, 10100)}
result = {'model': 'ideal CCM steady-state; no parasitics, transient, stability or thermal validation',
          'input_assumption_v': VIN, 'frequency_hz': FREQ,
          'inductance_tolerance': L_TOL,
          'current_limit_note': 'Open-loop datasheet limits; closed-loop values can differ. A failing corner does not prove the converter cannot deliver 3 A, but cannot justify a fixed-frequency, no-limit 3 A guarantee. TI section 8.3.6 states valley limiting extends low-side conduction and changes the effective switching period; these screened boundaries are not maximum output-current ratings and must not alone reject a part.',
          'rails': {}}
for name,(rt,rb) in rails.items():
    vnom=0.6*(1+rt/rb)
    vlo=VREF[0]*(1+(rt*(1-R_TOL))/(rb*(1+R_TOL)))
    vhi=VREF[1]*(1+(rt*(1+R_TOL))/(rb*(1-R_TOL)))
    candidates=[]
    for lu in (5.6,6.8,8.2,10.0):
        corners=[]
        for vi,vo,fr,lf in itertools.product(VIN,(vlo,vhi),FREQ,(1-L_TOL,1+L_TOL)):
            ind=lu*1e-6*lf
            ripple=vo*(1-vo/vi)/(fr*ind)
            peak=LOAD+ripple/2
            valley=LOAD-ripple/2
            bound=min(I_HS_MIN-ripple/2,I_LS_MIN+ripple/2)
            corners.append({'vin_v':vi,'vout_v':vo,'frequency_hz':fr,'inductance_uH':ind*1e6,'ripple_a':ripple,'peak_a':peak,'valley_a':valley,'no_limit_average_bound_a':bound})
        worst=min(corners,key=lambda c:c['no_limit_average_bound_a'])
        candidates.append({'nominal_inductance_uH':lu,
                           'max_peak_a':max(c['peak_a'] for c in corners),
                           'max_valley_a':max(c['valley_a'] for c in corners),
                           'all_screened_corners_under_min_limits':all(c['peak_a']<=I_HS_MIN and c['valley_a']<=I_LS_MIN for c in corners),
                           'worst_corner':worst})
    result['rails'][name]={'resistor_top_ohm':rt,'resistor_bottom_ohm':rb,
                           'nominal_vout_v':vnom,'reference_and_resistor_only_range_v':[vlo,vhi],
                           'range_excludes':['feedback leakage','temperature coefficient of resistors','ripple','line/load regulation','trace drop','transient overshoot'],
                           'inductor_screen':candidates}
out=Path(__file__).with_name('buck_corner_screen.json')
out.write_text(json.dumps(result,indent=2)+'\n')
for name,rail in result['rails'].items():
 print(name,'nominal',round(rail['nominal_vout_v'],4),'V; limited tolerance range',*[round(x,4) for x in rail['reference_and_resistor_only_range_v']])
 for item in rail['inductor_screen']:
  print(' L',item['nominal_inductance_uH'],'uH, all 3A fixed-frequency corners pass:',item['all_screened_corners_under_min_limits'], 'worst screening bound',round(item['worst_corner']['no_limit_average_bound_a'],3),'A')
print('Saved',out)

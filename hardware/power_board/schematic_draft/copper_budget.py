#!/usr/bin/env python3
"""DC copper-resistance estimates only; not an ampacity/temperature-rise model."""
from pathlib import Path
import json,math
rho20=1.724e-8
alpha=0.00393
copper_temp_C=80
rho=rho20*(1+alpha*(copper_temp_C-20))
def strip(name,length_mm,width_mm,current_A,layers=1):
 r=rho*(length_mm/1000)/((width_mm/1000)*70e-6*layers)
 return dict(name=name,length_mm=length_mm,width_mm_per_layer=width_mm,current_A=current_A,parallel_layers_ideal=layers,R_mohm=r*1000,drop_mV=current_A*r*1000,loss_W=current_A**2*r)
rows=[strip('main_20A_single',100,10,20),strip('main_20A_dual_ideal',100,10,20,2),strip('motor_15A_single',100,8,15),strip('pi_10A_single',100,6,10),strip('return_20A_single',100,20,20),strip('output_3A_single_2mm',100,2,3),strip('output_3A_single_4mm',100,4,3),strip('aux_3p5A_single_3mm',100,3,3.5),strip('q1_short_neck_single',2,1.9,20),strip('q1_bad_narrow_neck',5,0.5,20)]
vias=[]
for plating_um in [20,25]:
 rv=rho*1.6e-3/(math.pi*0.4e-3*plating_um*1e-6)
 for count in [1,16,20,24]:
  rt=rv/count;vias.append(dict(hole_finished_mm=.4,pad_mm=.8,barrel_length_mm=1.6,assumed_min_plating_um=plating_um,count=count,total_current_A=20,ideal_current_per_via_A=20/count,ideal_R_mohm=rt*1000,ideal_drop_mV=20*rt*1000,ideal_loss_W=400*rt))
result=dict(scope='Ohmic estimates only; excludes contacts, fuses, MOSFETs, current crowding, actual via sharing and thermal environment. Not a validated current rating.',assumptions=dict(rho20_ohm_m=rho20,alpha_per_C=alpha,copper_temperature_C=copper_temp_C,rhoT_ohm_m=rho,minimum_finished_outer_copper_um=70),strips=rows,vias=vias,load_budget=dict(Vin_V=9,assumed_efficiency=.85,aux_W=5*3.5,servo_W=6*3,buck_input_A=(5*3.5+6*3)/(.85*9),pi_remaining_A_at_motor15_total20=20-15-(5*3.5+6*3)/(.85*9)))
out=Path(__file__).with_suffix('.json');out.write_text(json.dumps(result,indent=2)+'\n')
print(json.dumps(result,indent=2))

#!/usr/bin/env python3
"""Reproducible arithmetic for the R0 review, not a circuit or thermal simulation."""
import itertools
import json
from pathlib import Path


def divider_bounds(top, bottom, tolerance=0.001):
    return {
        "nominal_V": 1.21 * (1 + top / bottom),
        "minimum_V": 1.174 * (1 + top * (1-tolerance) / (bottom * (1+tolerance))),
        "maximum_V": 1.246 * (1 + top * (1+tolerance) / (bottom * (1-tolerance))),
        "scope": "LM2678 ADJ table VFB bounds plus resistor initial tolerance only; excludes ripple, transients, temperature coefficient, feedback bias, protection and wiring drop",
    }


def buck_screen(voltage_bounds, current):
    corners = []
    for vin, vout, diode, resistance, inductance, frequency in itertools.product(
        (9.0, 12.6),
        (voltage_bounds["minimum_V"], voltage_bounds["maximum_V"]),
        (0.4, 0.6), (0.12, 0.225), (33e-6 * 0.8, 33e-6 * 1.2), (225e3, 280e3)
    ):
        duty = (vout + diode) / (vin + diode - current * resistance)
        ripple = (vin - current * resistance - vout) * duty / (inductance * frequency)
        corners.append({
            "input_V": vin, "output_V": vout, "duty": duty,
            "ripple_pp_A": ripple, "peak_A": current + ripple / 2,
            "switch_conduction_W": resistance * duty * (current**2 + ripple**2/12),
            "diode_conduction_W": diode * current * (1-duty),
        })
    return {
        "assumed_load_A": current,
        "maximum_duty": max(corners, key=lambda c:c["duty"]),
        "maximum_peak_current": max(corners, key=lambda c:c["peak_A"]),
        "maximum_switch_conduction_loss": max(corners, key=lambda c:c["switch_conduction_W"]),
        "scope": "Approximate CCM volt-second balance, 9-12.6 V, L +/-20%, f=225-280 kHz; diode drop 0.4-0.6 V is an assumption, RDS up to 0.225 ohm; not a guaranteed converter envelope. Omits switching, gate-drive, inductor, capacitor and PCB losses and fault behavior.",
    }


def main():
    v5 = divider_bounds(3130, 1000)
    v6 = divider_bounds(3960, 1000)
    # LTC4210 electrical table default VCC is 5 V; do not generalize to 6 V qualification.
    shunt = 0.014
    drift = 75e-6 * 100
    rs_low = shunt * (1-0.01) * (1-drift)
    rs_high = shunt * (1+0.01) * (1+drift)
    efficiency = 0.8
    regulated_load_w = 5.0 * 3.5 + 6.0 * 3.0
    budgets = []
    for vin in (9.0, 11.1, 12.6):
        regulated_a = regulated_load_w / (efficiency * vin)
        budgets.append({
            "battery_V": vin,
            "regulated_input_A": regulated_a,
            "motor_15A_plus_pi_10A_plus_regulators_A": 25 + regulated_a,
            "remaining_motor_plus_pi_A_at_20A_total": 20 - regulated_a,
        })
    result = {
        "status": "SCHEMATIC REVIEW ONLY; NOT FABRICATION OR RATING APPROVAL",
        "feedback_5V": v5, "feedback_6V": v6,
        "buck_5V": buck_screen(v5, 3.5), "buck_6V": buck_screen(v6, 3.0),
        "output_protection": {
            "nominal_limit_A": 0.05/shunt,
            "initial_only_min_A": 0.044/(shunt*1.01),
            "initial_only_max_A": 0.056/(shunt*0.99),
            "with_shunt_temperature_min_A": 0.044/rs_high,
            "with_shunt_temperature_max_A": 0.056/rs_low,
            "shunt_loss_at_3A_W": 3**2*shunt,
            "shunt_drop_at_3A_V": 3*shunt,
            "scope": "44-56 mV controller table; 14 milliohm +/-1% and assumed shunt temp -40..125 C, TCR <=75 ppm/C; actual resistor self-heating/MPN and 6 V controller behavior need validation. Not a guarantee of exactly 3 A current limiting.",
        },
        "input_mos_cold_loss_20A_W": 20**2 * 0.0016,
        "power_budget": {
            "assumed_each_converter_efficiency": efficiency,
            "regulated_output_load_W": regulated_load_w,
            "cases": budgets,
            "scope": "Budget example only; 20 A is a provisional design target, not a precise fuse trip current or proven PCB rating; excludes other input/control losses.",
        },
        "references": [
            "https://www.ti.com/lit/ds/symlink/lm2678.pdf",
            "https://www.analog.com/media/en/technical-documentation/data-sheets/421012fa.pdf",
            "https://www.ti.com/lit/ds/symlink/csd18536kcs.pdf",
        ],
    }
    target = Path(__file__).with_name("design_bounds.json")
    target.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({"output":target.name, "feedback_5V":v5, "feedback_6V":v6, "output_protection":result["output_protection"], "power_budget":budgets}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

"""Known-answer and failure fixtures for the device and historical DC metrics."""

import tempfile
import unittest
from pathlib import Path

from research.instaequilizer import device, legacy_op
from research.instaequilizer.spice import EvidenceError


class DeviceTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.path = Path(self.temporary.name) / "raw.tsv"

    def write_rows(self, rows, columns):
        self.path.write_text("\n".join([" ".join(columns), *(
            " ".join(str(row[column]) for column in columns) for row in rows
        )]) + "\n")

    def device_rows(self, axis="gate", version=1):
        """Synthetic linear-current fixture for sign, derivative and coverage checks."""
        rows = []
        for index in range(device.ROW_COUNT):
            coordinate = index * device.STEP_V
            row = {"v-sweep": coordinate}
            for number, profile in enumerate(device.PROFILES):
                polarity = profile.polarity
                vs = polarity * profile.body_bias_v
                gate = coordinate if axis == "gate" else device.FIXED_GATE_V
                drain = coordinate if axis == "drain" else device.FIXED_DRAIN_V
                weak_pmos = version == 2 and axis == "drain" and polarity == -1
                slope = 2e-7 if weak_pmos else 2e-5
                current = polarity * coordinate * slope
                values = {
                    "d_v": vs + polarity * drain, "g_v": vs + polarity * gate,
                    "s_v": vs, "b_v": 0, "d_a": current, "g_a": 0, "s_a": -current,
                    "b_a": 0, "model_id_a": current, "gm_s": slope, "gds_s": slope,
                    "gmbs_s": 0, "model_vdsat_v": polarity * 0.2,
                    "model_vth_v": polarity * (1.0 if weak_pmos else 0.5),
                    "cgg_f": 1e-15, "cdd_f": 1e-15, "model_w_m": profile.width_um * 1e-6,
                    "model_l_m": profile.length_um * 1e-6, "model_nf": 1,
                }
                if version == 2:
                    values.update(dict.fromkeys(device.CHARGE_VECTORS, 0.0))
                    values.update(cgg_f=1e-15, cgb_f=-1e-15, cbg_f=-1e-15, cbb_f=1e-15,
                                  cdd_f=-1e-15, cds_f=1e-15, csd_f=1e-15, css_f=-1e-15)
                row.update({f"p{number}_{key}": value for key, value in values.items()})
            rows.append(row)
        return rows

    def test_device_reports_positive_normalized_pmos_current(self):
        self.write_rows(self.device_rows(), device.COLUMNS)
        result = device.measure(self.path, "gate")
        self.assertEqual(result["verification_status"], "passed")
        point = result["profiles"]["pmos-bias"]["selected_points"]["1.2"]
        self.assertAlmostEqual(point["d_a"], -24e-6)
        self.assertAlmostEqual(point["normalized_drain_a"], 24e-6)
        self.assertAlmostEqual(point["normalized_vds_minus_abs_vdsat_v"], 0.4)
        self.assertAlmostEqual(point["gm_over_abs_drain_a_per_v"], 2e-5 / 24e-6)

    def test_device_rejects_incorrect_geometry_even_with_valid_current(self):
        rows = self.device_rows()
        rows[120]["p0_model_w_m"] = 4.0
        self.write_rows(rows, device.COLUMNS)
        result = device.measure(self.path, "gate")
        self.assertEqual(result["verification_status"], "failed")
        self.assertIn("intrinsic model geometry differs from declared geometry",
                      result["profiles"]["nmos-bias"]["validation_failures"])

    def test_device_rejects_incomplete_or_nonuniform_grid(self):
        rows = self.device_rows()
        self.write_rows(rows[:-1], device.COLUMNS)
        with self.assertRaisesRegex(EvidenceError, "151 DC sweep rows"):
            device.measure(self.path, "gate")
        rows[100]["v-sweep"] = 1.001
        self.write_rows(rows, device.COLUMNS)
        with self.assertRaisesRegex(EvidenceError, "incompatible or incomplete DC sweep grid"):
            device.measure(self.path, "gate")

    def test_charge_conservation_is_independent_of_positive_cdd_and_weak_gate_bias(self):
        rows = self.device_rows(axis="drain", version=2)
        self.write_rows(rows, device.COLUMNS_V2)
        result = device.measure(self.path, "drain", version=2)
        self.assertEqual(result["verification_status"], "passed")
        pmos = result["profiles"]["pmos-bias"]
        self.assertFalse(pmos["on_current_guard_applied"])
        self.assertLess(pmos["max_cdd_f"], 0.0)
        self.assertAlmostEqual(pmos["selected_points"]["1.5"]["normalized_drain_a"], 0.3e-6)
        rows[41]["p0_cdb_f"] = 1e-18
        self.write_rows(rows, device.COLUMNS_V2)
        result = device.measure(self.path, "drain", version=2)
        self.assertEqual(result["verification_status"], "failed")
        self.assertIn("intrinsic charge matrix failed reference invariance or charge conservation",
                      result["profiles"]["nmos-bias"]["validation_failures"])

    def test_negative_tail_fails_physical_checks_despite_current_and_power_balance(self):
        # Synthetic symmetric 2 mA branches with 0.9 V drops on each 450 Ω resistor.
        row = dict.fromkeys(legacy_op.COLUMNS, 0.0)
        row.update(vdd_v=1.2, tail_v=-1.0, vdd_supply_a=0.004)
        for branch in legacy_op.BRANCHES:
            values = {"raw_v": 0.66, "ch_v": 0.66, "d_v": 0.3, "g_v": 0.66, "s_v": -0.1,
                      "d_a": 0.002, "s_a": -0.002, "model_vdsat": 0.2}
            row.update({f"{branch}_{key}": value for key, value in values.items()})
        self.write_rows([row], legacy_op.COLUMNS)
        result = legacy_op.measure(
            self.path, {"rd_ohm": 450.0, "rs_ohm": 450.0, "ibias_amp": 0.004}, {"nominal_vdd": 1.2}
        )
        self.assertEqual(result["measurement_status"], "valid")
        self.assertEqual(result["physical_feasibility_status"], "failed")
        self.assertIn("tail node outside supply rails", result["physical_failure_reasons"])
        self.assertAlmostEqual(result["balanced_resistor_burden_v"], 1.8)
        self.assertAlmostEqual(result["ideal_tail_sink_delivered_power_w"], 0.004)
        self.assertAlmostEqual(result["power_balance_residual_w"], 0.0)


if __name__ == "__main__":
    unittest.main()

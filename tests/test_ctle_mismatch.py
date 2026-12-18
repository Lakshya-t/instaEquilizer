"""Known-answer fixtures for the nominal operating-point mismatch probe."""

import tempfile
import unittest
from pathlib import Path

from research.instaequilizer import ctle, ctle_mismatch as probe, spice


def write_fixture(path, *, values=None, device=None, missing_last=False):
    """Write a synthetic self-consistent asymmetric DC operating point."""
    vdd, bias, sp, sn = 1.8, 0.8, 0.4, 0.405
    dp, dn = 0.0009, 0.00089
    bridge = (sp - sn) / probe.REVISED.rs_ohm
    ref = (vdd - bias) / probe.REVISED.rb_ohm
    drains = {"qp": dp, "qn": dn, "kp": dp - bridge, "kn": dn + bridge, "ref": ref}
    operating_point = {
        "vdd_v": vdd, "bias_v": bias, "sp_v": sp, "sn_v": sn, "inp_v": 1.3, "inn_v": 1.3,
        "outp_v": vdd - dp * probe.REVISED.rd_ohm, "outn_v": vdd - dn * probe.REVISED.rd_ohm,
        "supply_a": dp + dn + ref, "mm_switch": 1, "pr_switch": 0,
        **{key: 0 for key in probe.CIRCUIT_FIELDS if key.endswith(("_body_a", "_gate_a"))},
        **{f"{bank}_drain_a": current for bank, current in drains.items()},
        **(values or {}),
    }
    lines = [" ".join(probe.COLUMNS)]
    units = probe.UNITS[:-1] if missing_last else probe.UNITS
    for index, (bank, unit) in enumerate(units):
        readout = {"vdsat_v": 0.2, "id_a": drains[bank] / probe.REVISED.units(bank),
                   "gm_s": 0.0004, "gds_s": 0.00002, "vth_v": 0.6,
                   "w_m": 4e-6, "l_m": ctle.BANKS[bank][3] * 1e-6, "nf": 1}
        readout.update((device or {}).get((bank, unit), {}))
        row = {"device_index": index, **operating_point, **readout}
        lines.append(" ".join(str(row[name]) for name in probe.COLUMNS))
    path.write_text("\n".join(lines) + "\n")


class TestCTLEMismatch(unittest.TestCase):
    def test_decks_use_identical_canonical_circuits_and_every_device(self):
        entrypoint = Path("/authenticated/library.spice")
        tt = probe.build_deck(entrypoint, "tt", 104729)
        mm = probe.build_deck(entrypoint, "tt_mm", 169087)
        self.assertEqual(tt.replace("seed=104729", "seed=169087").replace('" tt\n', '" tt_mm\n'), mm)
        canonical = ctle.core(probe.REVISED, probe.CORNER, entrypoint).splitlines()[2:]
        self.assertEqual(tt.splitlines()[3:3 + len(canonical)], canonical)
        self.assertIn(ctle.drive(probe.REVISED), tt)
        self.assertEqual(probe.SEEDS, (104729, 130363, 169087, 104729))
        self.assertEqual(len(probe.UNITS), 68)
        for index, (bank, unit) in enumerate(probe.UNITS):
            for field in ("vdsat_v", "id_a", "gm_s", "gds_s"):
                parameter = probe.MODEL_FIELDS[field]
                self.assertIn(f"let {field}[{index}] = @m.x{bank}{unit}.m{probe.MODEL}[{parameter}]\n", mm)
        with self.assertRaises(spice.EvidenceError):
            probe.build_deck(entrypoint, "mc", 104729)

    def test_offset_is_recorded_and_nonrepresentative_device_can_fail(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "raw.tsv"
            write_fixture(path)
            result = probe.measure(path, "tt_mm")
            self.assertEqual(result["physical_status"], "passed")
            self.assertAlmostEqual(result["output_offset_v"], -0.0036)
            self.assertAlmostEqual(result["max_kcl_error_a"], 0)
            self.assertAlmostEqual(result["supply_power_w"], result["resistor_inferred_supply_power_w"])
            write_fixture(path, device={ ("kp", 23): {"vdsat_v": 0.39, "id_a": 0}})
            result = probe.measure(path, "tt_mm")
            self.assertEqual(result["physical_status"], "failed")
            self.assertEqual(result["minima"]["vds_minus_vdsat_v"]["device"], "kp23")
            self.assertIn("kp23: insufficient VDS-VDSAT", result["physical_reasons"])
            self.assertIn("kp23: nonpositive VDSAT, ID, gm or gds", result["physical_reasons"])

    def test_invalid_capture_and_inconsistent_circuit_are_detected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "raw.tsv"
            write_fixture(path, missing_last=True)
            with self.assertRaisesRegex(spice.EvidenceError, "device index"):
                probe.measure(path, "tt_mm")
            write_fixture(path, device={("ref", 3): {"gds_s": probe.UNASSIGNED}})
            with self.assertRaisesRegex(spice.EvidenceError, "missing model readout for ref3"):
                probe.measure(path, "tt_mm")
            write_fixture(path, values={"mm_switch": 0})
            with self.assertRaisesRegex(spice.EvidenceError, "model switches"):
                probe.measure(path, "tt_mm")
            write_fixture(path, values={"supply_a": 0.001, "kp_drain_a": 0.0004})
            result = probe.measure(path, "tt_mm")
            self.assertIn("nonpositive or inconsistent supply power", result["physical_reasons"])
            self.assertIn("DC KCL residual", result["physical_reasons"])

    def test_behavior_requires_complete_valid_schedule_and_exact_repeat(self):
        runs = [{"attempt": index, "seed": seed, "measurement_status": "valid",
                 "raw_sha256": str(seed), "output_offset_v": offset, "imbalance_v": abs(offset)}
                for (index, seed), offset in zip(enumerate(probe.SEEDS, 1), (0, 0.001, -0.002, 0), strict=True)]
        self.assertEqual(probe.assess_section("tt_mm", runs)["status"], "verified")
        self.assertEqual(probe.assess_section("tt", runs)["status"], "failed")
        runs[-1]["raw_sha256"] = "different"
        self.assertEqual(probe.assess_section("tt_mm", runs)["status"], "failed")
        runs[1]["measurement_status"] = "invalid"
        self.assertEqual(probe.assess_section("tt_mm", runs)["status"], "unverified")
        with self.assertRaisesRegex(spice.EvidenceError, "seed schedule"):
            probe.assess_section("tt_mm", runs[:-1])

"""Synthetic known-answer and fault-injection tests. No circuit evidence here."""

import math
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from research.instaequilizer import ctle
from research.instaequilizer.spice import EvidenceError


class BridgeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "raw.tsv"
        self.design = ctle.REFERENCE

    def test_design_rejects_invalid_types_and_ranges(self):
        for name, value in (("rs_ohm", False), ("rb_ohm", "1k"), ("rd_ohm", math.nan),
                            ("cs_f", -1e-12), ("cl_f", math.inf), ("pair_units", 1.0)):
            with self.subTest(name=name), self.assertRaisesRegex(ValueError, name):
                replace(self.design, **{name: value})
        with self.assertRaisesRegex(ValueError, "corner"):
            ctle.Corner(process="tt\n.control")

    def test_single_bridge_and_physical_mirrors(self):
        body = ctle.core(self.design, ctle.Corner(), Path("/library"))
        self.assertEqual(body.count("Rs sp sn "), 1)
        self.assertEqual(body.count("Cs sp sn "), 1)
        self.assertIn("Vgref bias gref 0", body)
        self.assertIn("Vdref bias dref 0", body)
        self.assertIn("Vgkp bias gkp 0", body)
        self.assertIn("Vgkn bias gkn 0", body)
        self.assertEqual(body.count("sky130_fd_pr__nfet_01v8"), 68)
        self.assertFalse(any(line.lower().startswith("i") for line in body.splitlines()))

    def test_t15_analytic_ideal_loaded_gain(self):
        gm = 0.01
        for cs in (0, self.design.cs_f):
            d = replace(self.design, cs_f=cs)
            self.assertEqual("Cs sp sn" in ctle.core(d, ctle.Corner(), Path("/lib")), bool(cs))
            gain = []
            for f in (1e6, 1e9, 2e9, 1e10):
                s = 2j * math.pi * f
                term = 1 + s * d.rs_ohm * cs
                expected = -gm * d.rd_ohm * term / ((term + gm * d.rs_ohm / 2)
                                                      * (1 + s * d.rd_ohm * d.cl_f))
                actual = ctle.half_circuit(d, f, gm)
                self.assertAlmostEqual(actual, expected, places=12)
                gain.append(abs(actual))
            if cs:
                self.assertGreater(gain[2], gain[0])
            else:
                self.assertEqual(sorted(gain, reverse=True), gain)

    def synthetic_ac(self, *, plus=0.5, boundary=False):
        rows = [" ".join(ctle.AC_COLUMNS)]
        for j in range(501):
            f = 10 ** (6 + j / 100)
            # Inverting reference with known log-parabola peak exactly on the grid.
            db = 3 - (math.log10(f) - (11 if boundary else 9)) ** 2
            rows.append(f"{f} {plus} 0 -0.5 0 {-10 ** (db / 20)} 0")
        self.path.write_text("\n".join(rows) + "\n")

    def test_ac_absolute_gain_and_boost(self):
        self.synthetic_ac()
        values = ctle.measure_ac(self.path, self.design)
        self.assertAlmostEqual(values["peak_db"], 3)
        self.assertAlmostEqual(values["boost_db"], 9)
        self.assertEqual(values["peak_hz"], 1e9)
        self.assertAlmostEqual(values["nyquist_db"], 3 - math.log10(2.5)**2, delta=0.0001)

    def test_ac_faults(self):
        self.synthetic_ac(plus=0.4)
        with self.assertRaisesRegex(EvidenceError, "excitation"):
            ctle.measure_ac(self.path, self.design)
        self.synthetic_ac(boundary=True)
        with self.assertRaisesRegex(EvidenceError, "boundary"):
            ctle.measure_ac(self.path, self.design)

    def synthetic_op(self, **faults):
        # Linear fixture with exactly balanced KCL. Synthetic model fields exercise the screen.
        row = dict.fromkeys(ctle._vectors("op"), 0.0)
        row.update(vdd_v=1.8, bias_v=0.72, inp_v=1.2, inn_v=1.2,
                   sp_v=0.3, sn_v=0.3, outp_v=1.44, outn_v=1.44, supply_a=0.0022)
        for bank in ctle.BANKS:
            amps = 0.0002 if bank == "ref" else 0.001
            row[bank + "_drain_a"] = amps
            row[bank + "_id"] = amps / self.design.units(bank)
            row[bank + "_vdsat"] = 0.15
            row[bank + "_gm"] = 0.001
            row[bank + "_gds"] = 0.0001
        row.update(faults)
        self.path.write_text("scale_v " + " ".join(row) + "\n1.8 " +
                             " ".join(map(str, row.values())) + "\n")
        return ctle.measure_bias(self.path, self.design, ctle.Corner(), "op")

    def test_t24_physical_status_independent_of_clean_numbers(self):
        values = self.synthetic_op()
        self.assertEqual(values["physical_status"], "passed")
        self.assertAlmostEqual(values["supply_power_w"], 0.00396)
        for fault, reason in (({"kp_vdsat": 0.32}, "kp: insufficient VDS-VDSAT"),
                              ({"sp_v": -0.2}, "sp: outside supply rails"),
                              ({"kp_drain_a": 0.002}, "DC KCL residual"),
                              ({"qp_body_a": 0.0001}, "qp: excessive body current"),
                              ({"supply_a": -0.0022}, "nonpositive or inconsistent supply power")):
            with self.subTest(fault=fault):
                measured = self.synthetic_op(**fault)
                self.assertEqual(measured["physical_status"], "failed")
                self.assertIn(reason, measured["physical_reasons"])

    def test_transient_rejects_incomplete_trace(self):
        fields = ctle.tran_columns()
        self.path.write_text(" ".join(fields) + "\n" + " ".join("0" for _ in fields) + "\n")
        with self.assertRaisesRegex(EvidenceError, "coverage"):
            ctle.measure_bias(self.path, self.design, ctle.Corner(), "tran")

    def test_screen_grid(self):
        self.assertEqual(len(ctle.screen_grid()), 45)
        self.assertEqual(len(set(ctle.screen_grid())), 45)
        self.assertIn(ctle.Corner(), ctle.screen_grid())

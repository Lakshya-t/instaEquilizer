"""Developer replay of selected v2 raw measurements, without CTLE evaluator calls."""

import argparse
import hashlib
import json
from pathlib import Path

import numpy as np

from .check_new_evidence import LOCK, SCREEN_SHA, ac, physical, read_run, require, sha

EXPERIMENT = "bridge-bias-v2-67cac16f393549a0a9b9791d8d03c94c"
REPORT_SHA = "ab697bda1d94dbeb29fce9c3a5459df353c131aac27d65f86914c086f052e790"
TOOL_SHA = "5854f6506e3e54e0553b687401a5d82aec82229c2c28a93b7eb37b6e079dda84"
# Original nominal decks ctle-op-76973a0e…, ctle-ac-30393f1d…, ctle-tran-c59363b9…
NOMINAL_DECKS = {
    "op": "c301cccc76bb3d6aa85668f6ab455b35eb858846c917b0f5fdfc0caafdc5e9c5",
    "ac": "4dc37641d9eca79c41ba6126603c07fb0613fed10468774d0d0d3dcebad677ca",
    "tran": "538ab1fb5f91a7c413fdb7b5b5505d60cab730a25a1b1b5e4607124d2f0dcadd",
}
POINTS = (("tt", 1.8, 27), ("ss", 1.8, 125), ("ss", 1.89, 125),
          ("fs", 1.71, 125), ("fs", 1.8, 125), ("fs", 1.89, 125))


def headroom(raw, logged, vdd):
    """Rebuild both sides' terminal reserves and power from the resistor drops."""
    t = raw.get("time")
    if t is not None:
        require(t[0] == 0 and abs(t[-1] - 6.4e-9) < 1e-15 and
                np.diff(t).max() <= 2e-12 * (1 + 1e-8), "tone coverage")
    half = 0 if t is None else 0.05 * np.sin(2 * np.pi * 2.5e9 * t)
    require(np.max(abs(raw["inp_v"] - 1.3 - half)) <= 1e-6 and
            np.max(abs(raw["inn_v"] - 1.3 + half)) <= 1e-6, "input bias")
    margins = {"ref": np.min(raw["bias_v"] - raw["ref_vdsat"])}
    for side in "pn":
        source = raw[f"s{side}_v"]
        margins["k" + side] = np.min(source - raw[f"k{side}_vdsat"])
        margins["q" + side] = np.min(raw[f"out{side}_v"] - source - raw[f"q{side}_vdsat"])
    reported = logged["operating_point" if t is None else "minima"]
    for key, value in margins.items():
        require(abs(reported[key + "_margin_v"] - value) < 1e-10, "mismatched reserve")
    if min(margins.values()) < 0.05:
        require(logged["physical_status"] == "failed", "missed reserve failure")
    cm = (raw["outp_v"] + raw["outn_v"]) / 2
    power = vdd * (2 * (vdd - cm) / 360 + (vdd - raw["bias_v"]) / 5400)
    watts = power.item() if t is None else np.average((power[1:] + power[:-1]) / 2,
                                                      weights=np.diff(t))
    require(abs(watts - logged["supply_power_w"]) < 1e-9, "power")
    return {"power_mw": watts * 1e3, "output_cm_v": [min(cm), max(cm)],
            "sink_mv": min(margins["kp"], margins["kn"]) * 1e3,
            "pair_mv": min(margins["qp"], margins["qn"]) * 1e3,
            "reference_mv": margins["ref"] * 1e3, "physical_status": logged["physical_status"]}


def replay(root, row, point, *, op_ac_source=None, expect_dynamic_gmin=False):
    """Replay the original three records or an explicitly sourced OP/AC pair."""
    kinds = tuple(NOMINAL_DECKS) if op_ac_source is None else ("op", "ac")
    source = EXPERIMENT if op_ac_source is None else op_ac_source
    process, vdd, temp = point
    corner = {"process": process, "vdd_v": vdd, "temp_c": temp}
    require(row["corner"] == corner and set(row["analyses"]) == set(kinds), "subset")
    result = {"corner": corner}
    op = row["analyses"]["op"]
    for kind in kinds:
        reference = NOMINAL_DECKS[kind]
        record = row["analyses"][kind]
        folder = root / record["run_id"]
        require(sha(folder / "manifest.json") == record["manifest_sha256"], "manifest")
        manifest, raw, metrics = read_run(folder, TOOL_SHA, temp,
                                          expect_dynamic_gmin=expect_dynamic_gmin)
        inputs = manifest["inputs"]
        require(inputs["experiment_id"] == source and inputs["corner"] == corner and
                manifest["analysis"] == "ctle-" + kind and metrics["measurement_status"] == "valid"
                and all(record[k] == v for k, v in metrics.items()), "run identity or metrics")
        require(inputs["pdk"]["lock_sha256"] == sha(LOCK) and
                inputs["pdk"]["closure_sha256"] ==
                json.loads(LOCK.read_text())["corners"][process]["sha256"], "model identity")
        if kind != "op":
            require(inputs["op_run_id"] == op["run_id"] and
                    inputs["op_manifest_sha256"] == op["manifest_sha256"], "OP parent")
        deck = (folder / "deck.cir").read_text()
        for actual, old in ((f'.spice" {process}', '.spice" tt'), (f".temp {temp}", ".temp 27"),
                            (f"Vdd vdd 0 {vdd}", "Vdd vdd 0 1.8"),
                            ("Vcm cm 0 DC 1.3", "Vcm cm 0 DC 1.2")):
            require(deck.count(actual + "\n") == 1, "fixture")
            deck = deck.replace(actual + "\n", old + "\n")
        require(hashlib.sha256(deck.encode()).hexdigest() == reference, "v1 deck mismatch")
        if kind == "op":
            physical(raw, metrics, vdd, screen=True)
            require(metrics["points"] == 1 and raw["scale_v"].item() == raw["vdd_v"].item() and
                    all(metrics["operating_point"][k] == v.item()
                        for k, v in raw.items() if k != "scale_v"),
                    "reported OP data")
        if kind == "ac":
            require(metrics["physical_status"] == "not_run" and metrics["points"] == 501,
                    "AC scope or length")
        result[kind] = ac(raw, metrics) if kind == "ac" else headroom(raw, metrics, vdd)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, default=Path("results/research"))
    root = parser.parse_args().runs
    path = root / f"{EXPERIMENT}.json"
    require(sha(path) == REPORT_SHA, "unexpected aggregate digest")
    report = json.loads(path.read_text())
    require(report["protocol_sha256"] == sha(LOCK.with_name("bias-revision.md")) and
            report["prior_screen_sha256"] == SCREEN_SHA, "experiment lineage")
    rows = [replay(root, row, point) for row, point in zip(report["runs"], POINTS, strict=True)]
    print(json.dumps(rows, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

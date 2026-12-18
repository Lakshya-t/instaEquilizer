"""Read-only cross-check of the frozen TT and OP/AC evidence in independent-review.md.

No production module imports and no execution of input decks. The manifest
digest pins the ordered run IDs and file hashes, independent of their location.
This is a selected-data review, not a generic attestation or a simulator.
"""

import argparse
import hashlib
from itertools import product
import json
import math
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import numpy as np
from scipy.interpolate import CubicSpline, PchipInterpolator

RUNS = {
    "legacy": "legacy-op-2076e61ba25c40e0bcc45162ab9c1079",
    "op": "ctle-op-76973a0edf174241a8702015cbdcfa48",
    "ac": "ctle-ac-30393f1d164f46d886ed06310222a44d",
    "tran": "ctle-tran-c59363b9c29846d4849f80a281d11e5a",
    "low": "ctle-op-638114f6e9a04d7195c8e0bf9cc531c4",
    "h128": "ctle-hd3-128-339c78b9eec742faac7111bf4145a097",
    "h256": "ctle-hd3-256-a2046e7caca044a89c4dc92bac6235e3",
    "cal": "ctle-noise-ac-096a373be0e64d39b7f3d2a4c3905fa9",
    "noise": "ctle-noise-e52cfea739ea4b128c6d96d2c976710c",
}
ANCHOR = "201f4e377fa7beb86a197ccd191f5c6df134dafd55514c98208e9a6e21ea4efc"
SCREEN = "bridge-v1-8e516c1c1fca4d258358b1f98e2567f1"
SCREEN_SHA = "a08600375fc3736a215b5c6ad534c4f021ba94b5fa882c9cda69cdda84ba06d0"
LOCK = Path(__file__).resolve().parents[1] / "pdk-lock.json"
SPINIT = "Warning: can't find the initialization file spinit.\n"
DYNAMIC_GMIN = "Note: Starting dynamic gmin stepping\nNote: Dynamic gmin stepping completed\n"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    require(path.is_file() and not path.is_symlink(), f"missing or linked file {path}")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def model_check(pdk, tools, corner="tt"):
    """Trace this specific library's quoted includes and compare installed bytes."""
    require(sha(LOCK) == pdk["lock_sha256"], "model lock")
    lock = json.loads(LOCK.read_text())
    require(lock["source"] == pdk["source"] and pdk["corner"] == corner, "release or corner")
    for name, desc in lock["source"]["ciel_release"]["assets"].items():
        require(sha(tools / name) == desc["sha256"], name)
    root = tools / "sky130A"
    require(sha(root / ".config/nodeinfo.json") == pdk["nodeinfo_sha256"], "metadata")
    library = {name: sha(root / name) for name in lock["files"]}
    require(library == pdk["library_files"] == lock["files"], "model bytes")
    active = {}

    def visit(name):
        if name in active:
            return
        active[name] = library[name]
        text = (root / name).read_text()
        if name == lock["entrypoint"]:
            text = text.split(f".lib {corner}\n")[1].split(f".endl {corner}")[0]
        for line in text.splitlines():
            if re.match(r"^\s*\.(include|inc|lib)\s", line, re.I):
                include = re.fullmatch(r'\s*\.include\s+"([^"]+)"\s*', line, re.I)
                require(include, "unsupported directive")
                visit(os.path.normpath(Path(name).parent / include[1]))

    visit(lock["entrypoint"])
    require(active == pdk["files"] and len(active) == 170, f"{corner} model graph")
    for label, files, digest in (("closure", active, lock["corners"][corner]["sha256"]),
                                 ("library", library, lock["library_sha256"])):
        encoded = json.dumps(files, sort_keys=True, separators=(",", ":")).encode()
        require(hashlib.sha256(encoded).hexdigest() == digest == pdk[label + "_sha256"],
                f"{corner} {label} digest")
    return {"library": len(library), corner: len(active)}


def read_table(path, columns):
    with path.open() as stream:
        require(stream.readline().split() == columns, "raw schema")
        rows = np.loadtxt(stream, comments=None, ndmin=2)
    require(len(rows) and rows.shape[1] == len(columns), "raw dimensions")
    require(np.isfinite(rows).all() and (np.diff(rows[:, 0]) > 0).all(), "invalid data")
    return dict(zip(columns, rows.T, strict=True))


def read_run(folder, tool, temperature, *, expect_dynamic_gmin=False):
    manifest = json.loads((folder / "manifest.json").read_text())
    require(manifest["run_id"] == folder.name and manifest["execution_status"] == "completed"
            and manifest["exit_code"] == 0 and manifest["tool_sha256"] == tool
            and manifest["analysis_subprocess_attempted"] is True
            and manifest["args"][1:] == ["-n", "-b", "deck.cir"]
            and "ngspice-44.2" in manifest["version"], folder.name)
    for file in ("deck.cir", "raw.tsv", "stderr.txt", "stdout.txt", "metrics.json"):
        require(sha(folder / file) == manifest["sha256"][file], f"{folder.name}/{file}")
    data = read_table(folder / "raw.tsv", manifest["inputs"]["columns"])
    log = (folder / "stdout.txt").read_text()
    require(f"TEMP = {temperature:.6f} " in log and log.strip().endswith("ngspice-44.2 done")
            and f"No. of Data Rows : {len(next(iter(data.values())))}\n" in log, "log mismatch")
    expected = SPINIT + (DYNAMIC_GMIN if expect_dynamic_gmin else "")
    require((folder / "stderr.txt").read_bytes() == expected.encode(),
            f"{folder.name}: unexpected diagnostic")
    return manifest, data, json.loads((folder / "metrics.json").read_text())


def read_all(root, tools):
    digests = {key: sha(root / name / "manifest.json") for key, name in RUNS.items()}
    listing = "".join(f"{digests[k]}  {name}/manifest.json\n" for k, name in RUNS.items())
    require(hashlib.sha256(listing.encode()).hexdigest() == ANCHOR, "unreviewed manifest")
    tool = sha(tools / "ngspice/usr/bin/ngspice")
    data, reported, circuits = {}, {}, {}
    identity = None
    for key, name in RUNS.items():
        folder = root / name
        manifest, data[key], reported[key] = read_run(folder, tool, 27)
        params = manifest["inputs"]
        if identity is None:
            identity = params["pdk"]
        require(params["pdk"] == identity, "different PDKs")
        circuit = (folder / "deck.cir").read_text().split(".control")[0].strip()
        require('sky130.lib.spice" tt' in circuit, "library selector")
        circuits[key] = circuit
        if key in ("ac", "tran"):
            require(params["op_manifest_sha256"] == digests["op"], "OP linkage")
        if key in ("h128", "h256", "cal", "noise"):
            for role in ("ac", "op", "tran"):
                link = params["ctle_parent_runs"][role]
                require(link["run_id"] == RUNS[role] and link["manifest_sha256"] == digests[role],
                        "bridge linkage")
        if key == "noise":
            require(params["ac_calibration_manifest_sha256"] == digests["cal"], "noise linkage")
    for key in ("ac", "tran", "h128", "h256", "cal", "noise"):
        require(circuits[key] == circuits["op"], f"circuit mismatch {key}")
    require(circuits["low"] == circuits["op"].replace("Vdd vdd 0 1.8", "Vdd vdd 0 1.2"),
            "1.2 V control changed other components")
    return data, reported, model_check(identity, tools)


def legacy(raw, reported):
    ib = 0.0034138213
    tail = raw["tail_v"].item()
    supply = 0
    for side in ("p", "n"):
        drain, source = (raw[f"{side}_{node}_v"].item() for node in "ds")
        current = (1.2 - drain) / 450.72444
        require(abs(current - raw[f"{side}_d_a"].item()) < 1e-9, "legacy drain")
        require(abs((source - tail) / 441.42817 - ib / 2) < 1e-9, "legacy source")
        require(source < 0 and tail < 0, "expected negative source and tail")
        supply += current
    require(reported["physical_feasibility_status"] == "failed", "legacy should fail")
    require(abs(-ib * tail - reported["ideal_tail_sink_delivered_power_w"]) < 1e-10,
            "legacy sink power")
    return {"tail_v": tail, "p_source_v": raw["p_s_v"].item(),
            "supplied_by_sink_w": -ib * tail, "supplied_by_vdd_w": 1.2 * supply}


def physical(raw, reported, supply, screen=False, *, common_mode=1.2):
    v, b = raw["vdd_v"], raw["bias_v"]
    require(np.allclose(v, supply, rtol=0, atol=1e-9), "VDD")
    devices = {"ref": (b, b, 0)}
    current = (v - b) / 5400
    for side in "pn":
        gate, drain, source = (raw[f"{n}{side}_v"] for n in ("in", "out", "s"))
        current += (v - drain) / 360
        devices["q" + side] = (gate, drain, source)
        devices["k" + side] = (b, source, 0)
    margins = {}
    for key, (g, d, s) in devices.items():
        for node in (g, d, s):
            require(np.all((node >= 0) & (node <= v + 1e-6)), "node outside rails")
        require(np.all(g >= s) and np.all(raw[key + "_id"] > 0), "device bias")
        sat = raw[key + "_vdsat"]
        require(np.all(sat > 0), "VDSAT")
        margins[key] = np.min(d - s - sat)
        if "time" not in raw:
            require(raw[key + "_gm"].item() > 0 and raw[key + "_gds"].item() > 0, "OP slope")
            require(abs(raw[key + "_body_a"].item()) <= 0.01 * raw[key + "_drain_a"].item(),
                    "OP body current")
    failed = {k for k, margin in margins.items() if margin < 0.05}
    require(not failed or (screen and failed == {"kn", "kp"}), "headroom")
    require(reported["physical_status"] == ("failed" if failed else "passed"), "OP verdict")
    require(set(reported["physical_reasons"]) ==
            {f"{k}: insufficient VDS-VDSAT" for k in failed}, "failure reason")
    require(np.max(abs(raw["supply_a"] - current)) < 1e-9, "supply KCL")
    if "time" in raw:
        t = raw["time"]
        require(t[0] == 0 and abs(t[-1] - reported["duration_s"]) < 1e-15, "transient coverage")
        tone = 0.05 * np.sin(2 * math.pi * 2.5e9 * t)
        require(np.max(abs(raw["inp_v"] - common_mode - tone)) <= 1e-6 and
                np.max(abs(raw["inn_v"] - common_mode + tone)) <= 1e-6, "tone stimulus")
        avg = np.average((current[1:] + current[:-1]) / 2, weights=np.diff(t))
    else:
        tolerance = 0.001 * min(raw[key + "_drain_a"].item() for key in devices)
        require(tolerance > 0, "bank current")
        for side, other in (("p", "n"), ("n", "p")):
            q, k = "q" + side, "k" + side
            d, s = devices[q][1:]
            require(abs(d - devices["q" + other][1]) <= 1e-5 and
                    abs(s - devices["q" + other][2]) <= 1e-5, "OP balance")
            load = raw[q + "_drain_a"]
            require(abs(v - d - load * 360) <= 1e-3 and
                    abs((v - d) / 360 - load) <= tolerance, "drain balance")
            delivered = load + raw[q + "_body_a"] + raw[q + "_gate_a"]
            drawn = raw[k + "_drain_a"] + (s - devices["q" + other][2]) / 510
            require(abs(delivered - drawn) <= tolerance, "source balance")
        reference = raw["ref_drain_a"] + sum(raw[k + "_gate_a"] for k in ("ref", "kp", "kn"))
        require(abs(v - b - reference * 5400) <= 1e-3 and
                abs((v - b) / 5400 - reference) <= tolerance, "bias balance")
        avg = current.item()
    watts = supply * avg
    require(abs(watts - reported["supply_power_w"]) < 1e-9, "core power")
    return {"power_w": watts, "min_margin_v": min(margins.values()), "rows": len(v)}


def ac(raw, reported):
    f = raw["frequency"]
    require(np.allclose(f, np.logspace(6, 11, 501), rtol=1e-8), "AC grid")
    vi = raw["pr"] - raw["nr"] + 1j * (raw["pi_in"] - raw["ni"])
    require(np.max(abs(vi - 1)) < 1e-9, "AC input")
    require(np.max(abs(raw["pr"] + 1j * raw["pi_in"] - 0.5)) <= 1e-9 and
            np.max(abs(raw["nr"] + 1j * raw["ni"] + 0.5)) <= 1e-9 and raw["yr"][0] < 0,
            "AC drive or polarity")
    ratio = np.hypot(raw["yr"], raw["yi"]) / abs(vi)
    require(np.isfinite(ratio).all() and (ratio > 0).all(), "zero or invalid AC gain")
    gain = 20 * np.log10(ratio)
    k = np.argmax(gain)
    require(0 < k < len(f)-1 and sum(gain == gain[k]) == 1, "AC peak")
    results = {"low_frequency_db": gain[0], "peak_hz": f[k], "peak_db": gain[k],
               "boost_db": gain[k] - gain[0],
               "nyquist_db": np.interp(math.log(2.5e9), np.log(f), gain)}
    for key, value in results.items():
        require(abs(value - reported[key]) < 1e-8, key)
    return results


def harmonics(raw, reported, resolution):
    cycles = raw["time"] * 2.5e9
    require(abs(cycles[-1] - 32) < 1e-6 and np.max(np.diff(cycles)) <= 1.00001 / resolution,
            "HD3 coverage")
    spline = CubicSpline(cycles, raw["outp_v"] - raw["outn_v"], extrapolate=False)
    db = []
    for start in (16, 24):
        y = spline(start + np.arange(8192) / 1024)
        amplitudes = 2 * abs(np.fft.rfft(y)) / len(y)
        db.append(20 * math.log10(amplitudes[24] / amplitudes[8]))
    require(abs(db[1] - reported["hd3_dbc"]) < 0.05 and abs(db[0] - db[1]) < 0.05,
            "HD3 mismatch")
    return {"fft_dbc": db, "fundamental_peak_v": amplitudes[8]}


def noise(raw, cal, reported):
    f = raw["frequency"]
    require(np.array_equal(f, cal["frequency"]) and
            np.allclose(f, np.logspace(5, 10, 501), rtol=1e-8), "noise grid")
    require(np.max(abs(cal["in_r"] + 1j * cal["in_i"] - 1)) < 1e-9, "noise calibration")
    gain2 = cal["out_r"]**2 + cal["out_i"]**2
    require(np.all(raw["psd_in"] > 0) and np.all(raw["psd_out"] > 0), "noise sign")
    require(np.max(abs(raw["psd_out"] / raw["psd_in"] / gain2 - 1)) < 0.005, "PSD transfer")
    results = {}
    for name, key in (("psd_in", "input_noise_v_rms"), ("psd_out", "output_noise_v_rms")):
        fit = PchipInterpolator(f, raw[name], extrapolate=False)
        results[key] = math.sqrt(fit.integrate(1e5, 2.5e9))
        require(abs(results[key] / reported[key] - 1) < 0.005, key)
    return results


def grid(rows):
    expected = set(product(("tt", "ss", "ff", "sf", "fs"), (1.71, 1.8, 1.89), (0, 27, 125)))
    indexed = {}
    for row in rows:
        c = row["corner"]
        key = c["process"], c["vdd_v"], c["temp_c"]
        require(key in expected and key not in indexed, "unexpected or duplicate corner")
        require(set(row["analyses"]) == {"op", "ac"}, "analysis set")
        indexed[key] = row
    require(indexed.keys() == expected, "incomplete grid")
    return indexed


def check_screen(root, tools):
    summary = root / f"{SCREEN}.json"
    require(sha(summary) == SCREEN_SHA, "screen digest")
    experiment = json.loads(summary.read_text())
    require(experiment["experiment_id"] == SCREEN and experiment["spec_status"] == "not_assessed"
            and experiment["scope"] == "partial_op_ac_screen", "screen scope")
    records = grid(experiment["runs"])
    journal = (root / f"{SCREEN}.jsonl").read_text().splitlines()
    require(records == grid(map(json.loads, journal)), "journal disagreement")
    tool = sha(tools / "ngspice/usr/bin/ngspice")
    templates = {a: (root / RUNS[a] / "deck.cir").read_text() for a in ("op", "ac")}
    identities, ids, failures, values = {}, set(), [], []
    for (process, vdd, temperature), row in records.items():
        pair = row["analyses"]
        for analysis in ("op", "ac"):
            item = pair[analysis]
            name = item["run_id"]
            require(name not in ids and re.fullmatch(f"ctle-{analysis}-[0-9a-f]{{32}}", name), name)
            ids.add(name)
            folder = root / name
            require(sha(folder / "manifest.json") == item["manifest_sha256"], name)
            manifest, data, metrics = read_run(folder, tool, temperature)
            inputs = manifest["inputs"]
            require(manifest["analysis"] == "ctle-" + analysis and inputs["experiment_id"] == SCREEN
                    and inputs["corner"] == row["corner"] and inputs["design"] == experiment["design"],
                    "screen lineage")
            require(item["execution_status"] == "completed" and metrics["measurement_status"] == "valid"
                    and metrics["spec_status"] == "not_assessed" and
                    all(item[k] == v for k, v in metrics.items()), "reported measures")
            if process not in identities:
                model_check(inputs["pdk"], tools, process)
                identities[process] = inputs["pdk"]
            require(inputs["pdk"] == identities[process], "different model")
            deck = (templates[analysis].replace('spice" tt', f'spice" {process}')
                    .replace(".temp 27", f".temp {temperature}")
                    .replace("Vdd vdd 0 1.8", f"Vdd vdd 0 {vdd}"))
            require((folder / "deck.cir").read_text() == deck, "screen deck differs")
            if analysis == "op":
                dc = physical(data, metrics, vdd, screen=True)
                if dc["min_margin_v"] < 0.05:
                    failures.append({"corner": row["corner"], "run": name, **dc})
            else:
                require(inputs["op_run_id"] == pair["op"]["run_id"] and
                        inputs["op_manifest_sha256"] == pair["op"]["manifest_sha256"], "OP parent")
                require(metrics["physical_status"] == "not_run", "AC cannot assert compliance")
                values.append({**dc, **ac(data, metrics)})
    return {"corners": len(records), "runs": len(ids), "failed_op": failures,
            "ranges_including_failed_op": {k: [min(v[k] for v in values), max(v[k] for v in values)]
                                           for k in values[0] if k != "rows"}}


def check_demo(path, root, tools):
    """Compare the separately rerun demonstration and both embedded plots."""
    require(sha(path) == "122cc3c3d7b0d6cb21187d7c9d38e7ba28fda1f575b3eb21f15553ba78e2008b",
            "unreviewed demo archive")
    with TemporaryDirectory() as workspace, ZipFile(path) as archive:
        archive.extractall(workspace)
        directory = Path(workspace)
        report = json.loads((directory / "report.json").read_text())
        html = (directory / "report.html").read_text()
        plots = json.loads(html.split('id="plot-data">')[1].split("</script>")[0])
        require(len(archive.namelist()) == 26 and len(plots) == 2 and
                report["status"] == "expected_outcomes_observed", "demo inventory")
        cases = {case["case"]: case for case in report["cases"]}
        require(set(cases) == {"op", "ac", "tran", "legacy"}, "demo cases")
        for key, case in cases.items():
            folder = directory / "runs" / case["run_id"]
            previous = root / RUNS[key]
            manifest, data, _ = read_run(folder, sha(tools / "ngspice/usr/bin/ngspice"), 27)
            require(sha(folder / "manifest.json") == case["manifest_sha256"], "demo manifest")
            require(manifest["source"] == {
                "commit": "16be471e7a67a25fd6ec08668b29f0359f4ab093",
                "tracked_diff_sha256": None, "untracked_sha256": {}}, "demo source")
            inputs = manifest["inputs"]
            old = json.loads((previous / "manifest.json").read_text())
            require(inputs["pdk"] == old["inputs"]["pdk"], "demo models")
            deck = (previous / "deck.cir").read_text().replace(
                ".ciel/ff08c23db8359afce3f134c454e7930586d0641c/", "results/pinned-tools/")
            require(deck == (folder / "deck.cir").read_text(), "demo deck")
            for name in ("raw.tsv", "metrics.json"):
                require(sha(previous / name) == sha(folder / name), f"demo differs: {key}/{name}")
            if key in ("ac", "tran"):
                require(inputs["op_run_id"] == cases["op"]["run_id"] and
                        inputs["op_manifest_sha256"] == cases["op"]["manifest_sha256"], "demo link")
                require(plots[folder.name] == case["curve"], "HTML/JSON curve mismatch")
                series = case["curve"]["series"]
                if key == "ac":
                    gain = 20 * np.log10(np.hypot(data["yr"], data["yi"]))
                    np.testing.assert_allclose(series["Output / input"],
                                               np.c_[np.log10(data["frequency"]), gain], atol=1e-10)
                else:
                    for label, node in (("Input", "in"), ("Output", "out")):
                        mv = 1e3 * (data[node + "p_v"] - data[node + "n_v"])
                        np.testing.assert_allclose(series[label], np.c_[data["time"] * 1e9, mv],
                                                   atol=1e-10)
        return {key: c["run_id"] for key, c in cases.items()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--runs", type=Path, default=Path("results/research"))
    parser.add_argument("--tools", type=Path, default=Path("results/pinned-tools"))
    parser.add_argument("--demo", type=Path, help="also compare the archived 16be471 demo ZIP")
    args = parser.parse_args()
    raw, reported, models = read_all(args.runs, args.tools)
    result = {"models": models, "legacy": legacy(raw["legacy"], reported["legacy"]),
              "ac": ac(raw["ac"], reported["ac"]),
              "noise": noise(raw["noise"], raw["cal"], reported["noise"])}
    for key in ("op", "low", "tran", "h128", "h256"):
        result[key] = physical(raw[key], reported[key], 1.2 if key == "low" else 1.8)
    require(abs(raw["tran"]["time"][-1] - 6.4e-9) <= 1e-15 and
            np.diff(raw["tran"]["time"]).max() <= 2.00001e-12, "nominal coverage")
    for key in ("h128", "h256"):
        result[key].update(harmonics(raw[key], reported[key], int(key[1:])))
    result["partial_op_ac_screen"] = check_screen(args.runs, args.tools)
    if args.demo:
        result["demo_byte_matches"] = check_demo(args.demo, args.runs, args.tools)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

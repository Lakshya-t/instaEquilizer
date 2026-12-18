"""Reconcile a conventional-method pilot against its ledger and sealed raw data."""

from __future__ import annotations

import argparse
from collections import Counter
import json
import math
from pathlib import Path

from .check_new_evidence import read_table, require, sha

METHODS = {"analytical", "random", "lhs", "de", "bo"}
REGISTRATION = Path(__file__).resolve().parents[1] / "experiments" / "bias-screen-pilot.json"


def _json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _close(measured, recorded, unit):
    require(math.isclose(measured, recorded, rel_tol=1e-9, abs_tol=1e-11), unit)


def _remeasure(run, kind, design, supply, metrics, columns, nyquist_hz):
    raw = read_table(run / "raw.tsv", columns)
    if kind == "op":
        require(len(raw["vdd_v"]) == 1, "expected one operating point")
        voltage = raw["vdd_v"].item()
        _close(voltage, supply, "supply differs from the requested corner")
        loads = (voltage - raw["outp_v"].item()) + (voltage - raw["outn_v"].item())
        reference = (voltage - raw["bias_v"].item()) / design["rb_ohm"]
        _close(voltage * (loads / design["rd_ohm"] + reference), metrics["op_power_w"],
               "sealed power differs from the independent supply balance")
    elif kind == "ac":
        frequency = raw["frequency"]
        gains = []
        for pr, pi, nr, ni, yr, yi in zip(*(raw[key] for key in
                                          ("pr", "pi_in", "nr", "ni", "yr", "yi")), strict=True):
            drive = complex(pr - nr, pi - ni)
            _close(abs(drive - 1), 0, "differential AC normalization")
            gains.append(20 * math.log10(abs(complex(yr, yi) / drive)))
        peak = max(range(len(gains)), key=gains.__getitem__)
        require(0 < peak < len(gains) - 1, "invalid AC peak")
        _close(gains[peak] - gains[0], metrics["boost_db"], "relative boost")
        _close(frequency[peak], metrics["peak_hz"], "peak frequency")
        upper = int(frequency.searchsorted(nyquist_hz))
        require(0 < upper < len(frequency), "Nyquist frequency is outside the AC sweep")
        fraction = math.log(nyquist_hz / frequency[upper - 1]) / math.log(frequency[upper] / frequency[upper - 1])
        nyquist = (1 - fraction) * gains[upper - 1] + fraction * gains[upper]
        _close(nyquist, metrics["nyquist_db"], "gain at Nyquist")


def review(directory: Path) -> dict:
    registration = _json(directory / "registration.json")
    report = _json(directory / "report.json")
    plan = _json(REGISTRATION)
    ledger = directory / "ledger.jsonl"
    require(registration["config"] == plan
            and registration["preregistered_config_sha256"] == sha(REGISTRATION)
            and report["registration_sha256"] == sha(directory / "registration.json")
            and report["ledger_sha256"] == sha(ledger), "preregistration or ledger digest mismatch")
    method = report["method"]
    require(method in METHODS and method == registration["method"], "wrong method")
    caps = {"search": plan["search_requests"][method], "validation": plan["validation_requests"], "training": 0}
    return review_ledger(directory, registration, report, plan, caps)


def review_ledger(directory: Path, registration: dict, report: dict, plan: dict, caps: dict) -> dict:
    """Reconcile the shared simulator and ledger format for either pilot."""
    from research.instaequilizer.spice import verify_evidence

    rows = [json.loads(line) for line in (directory / "ledger.jsonl").read_text().splitlines()]
    header, *events = rows
    method = report["method"]
    require(header["method"] == method and header["seed"] == plan["seed"]
            and "authenticated_ngspice" in header["evidence_class"], "incorrect ledger header")
    counts = Counter((row["phase"], row["event"]) for row in events)
    requests = {row["request"]: row for row in events if row["event"] == "request"}
    assessments = {row["request"]: row["assessment"] for row in events
                   if row["event"] in ("assessment", "cache_hit")}
    expected_cases = {(corner["process"], float(corner["vdd_v"]), float(corner["temp_c"]), analysis)
                      for corner in plan["spec"]["corners"] for analysis in plan["spec"]["analyses"]}
    cases = {}
    captured = set()
    for row in events:
        if row["event"] == "cache_hit":
            previous = row["cached_request"]
            require(previous < row["request"]
                    and requests[previous]["physical_key"] == requests[row["request"]]["physical_key"],
                    "cache source is missing or a different design")
        if row["event"] != "analysis_result":
            continue
        number = row["request"]
        request = requests[number]
        outcome = row["outcome"]
        analysis = outcome["analysis"]
        corner = outcome["corner"]
        # JSON integers and floats represent the same physical corner.
        case = (corner["process"], float(corner["vdd_v"]), float(corner["temp_c"]), analysis)
        observed = cases.setdefault(number, set())
        require(case not in observed, "duplicate case for a candidate")
        observed.add(case)
        name = outcome["run_id"]
        if name is None:
            require(outcome["analysis_subprocesses"] == 0, "process attempt lost its run identity")
            continue
        require(name not in captured, "reused run identity in a paid candidate")
        captured.add(name)
        run = directory / "runs" / name
        manifest = verify_evidence(run)
        inputs = manifest["inputs"]
        require(sha(run / "manifest.json") == outcome["manifest_sha256"]
                and inputs["evaluator_request"] == {"request": number, "phase": row["phase"],
                                                    "physical_key": request["physical_key"]}
                and inputs["design"] == request["proposal"]["design"]
                and inputs["corner"] == corner
                and manifest["analysis"] == f"ctle-{analysis}"
                and manifest["tool_sha256"] == registration["ngspice_sha256"]
                and inputs["pdk"]["lock_sha256"] == registration["pdk_lock_sha256"],
                "run lineage mismatch")
        for event_key, manifest_key in (("analysis_subprocesses", "analysis_subprocess_started"),
                                        ("version_subprocesses", "version_subprocess_started")):
            require(outcome[event_key] == int(manifest[manifest_key]), "subprocess count mismatch")
        if outcome["measurement_status"] == "valid":
            _remeasure(run, analysis, inputs["design"], corner["vdd_v"],
                       outcome["metrics"], inputs["columns"], plan["spec"]["data_rate_bps"] / 2)
    require(all(observed == expected_cases for observed in cases.values()), "candidate coverage mismatch")
    require(captured == {path.name for path in (directory / "runs").glob("*")}, "orphan run directory")
    for phase, capacity in caps.items():
        runs = counts[phase, "analysis_result"]
        spent = report["costs"][phase]
        require(counts[phase, "request"] <= capacity
                and counts[phase, "analysis_attempt"] == runs == spent.get("analysis_attempts", 0)
                and runs <= capacity * len(expected_cases), "budget reconciliation failed")
        for counter in ("analysis_subprocesses", "version_subprocesses"):
            recorded = sum(row["outcome"][counter] for row in events
                           if row["event"] == "analysis_result" and row["phase"] == phase)
            require(recorded == spent.get(counter, 0), "reported subprocess cost mismatch")
    best = report["search"]["best"]
    candidates = [assessment["worst_objective"] for number, assessment in assessments.items()
                  if requests[number]["phase"] == "search" and assessment["status"] == "feasible"]
    selected = (best["receipt"]["assessment"]["worst_objective"] if best is not None else None)
    require(selected == min(candidates, default=None), "reported optimum differs from feasible candidates")
    return {"method": method, "verified_runs": len(captured), "selected_worst_power_w": selected,
            "training_attempts": counts["training", "analysis_result"],
            "search_attempts": counts["search", "analysis_result"],
            "validation_attempts": counts["validation", "analysis_result"],
            "validation_status": (report["simulator_validation"]["assessment"]["status"]
                                  if report["simulator_validation"] else "not_run")}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="+")
    args = parser.parse_args()
    results = [review(directory) for directory in args.directory]
    methods = {item["method"] for item in results}
    require(len(results) == len(methods), "more than one result for the same method")
    print(json.dumps({"complete_method_set": methods == METHODS, "methods": results},
                     sort_keys=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

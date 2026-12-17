"""Probe the seeded behavior of individual SKY130A statistical sections."""

from __future__ import annotations

import argparse
import json
import math
import re
from dataclasses import dataclass
from pathlib import Path
from uuid import uuid4

from .pdk import PdkValidationError, verify, verify_statistical
from .spice import EvidenceError, execute, read_wrdata, seal, sha256, verify_evidence, write_json

SEEDS = (104729, 130363, 169087, 104729)
SECTIONS = {"tt": (0, 0), "tt_mm": (1, 0), "mc": (0, 1)}
LOCK_SHA256 = "9ffef488091d428fc4b81e376f9e2ef8fa67b9545f95358d956c00974f8b0532"
TOOL_SHA256 = "5854f6506e3e54e0553b687401a5d82aec82229c2c28a93b7eb37b6e079dda84"
PAIR_EQUAL_A = 1e-12
DETECTION_A = 1e-8
MODEL = "sky130_fd_pr__nfet_01v8"
MODEL_VECTORS = {"vth_v": "vth", "w_m": "w", "l_m": "l", "nf": "nf"}
DEVICES = ("a", "b")
COLUMNS = ("point", "gate_v", "drain_a_v", "drain_b_v", "mm_switch", "pr_switch",
           "id_a", "id_b", *(f"{name}_{device}" for device in DEVICES for name in MODEL_VECTORS))
SEED_DIAGNOSTIC = re.compile(r"^Seed value for random number generator is set to (\d+)\s*$", re.MULTILINE)


@dataclass(frozen=True)
class ProbeProfile:
    version: str
    width_um: float
    sections: tuple[str, ...]
    protocol_name: str

    @property
    def experiment(self) -> str:
        return f"statistical-model-support-{self.version}"


PROFILES = {
    "v1": ProbeProfile("v1", 4, ("tt", "tt_mm", "mc"), "statistical-protocol.md"),
    "v2": ProbeProfile("v2", 5, ("tt", "mc"), "statistical-protocol-v2.md"),
}


def build_deck(entrypoint: Path, section: str, seed: int, profile: ProbeProfile = PROFILES["v1"]) -> str:
    """Build the fixed paired-device operating-point deck for one case."""
    if section not in profile.sections or seed not in SEEDS:
        raise EvidenceError("section or seed absent from the preregistration")
    if any(char in entrypoint.as_posix() for char in ('"', "\n", "\r", "\\")):
        raise EvidenceError("unsupported PDK entrypoint path for a quoted .lib directive")
    model_reads = {
        f"{name}_{device}": f"@m.x{device}.m{MODEL}[{vector}]"
        for device in DEVICES for name, vector in MODEL_VECTORS.items()
    }
    wrdata = {
        "gate_v": "v(g)", "drain_a_v": "v(da)", "drain_b_v": "v(db)",
        "mm_switch": "v(mm)", "pr_switch": "v(pr)", "id_a": "-i(vda)", "id_b": "-i(vdb)",
        **model_reads,
    }
    diffusion_extension = 0.29
    area = profile.width_um * diffusion_extension
    perimeter = 2 * (profile.width_um + diffusion_extension)
    squares = diffusion_extension / profile.width_um
    return "\n".join([
        f"SKY130A paired NFET statistical support probe {profile.version}: {section}, seed {seed}",
        f".option seed={seed} seedinfo",
        f'.lib "{entrypoint.as_posix()}" {section}',
        ".temp 27",
        ".options scale=1.0u reltol=1e-5 abstol=1e-13",
        "Vg g 0 DC 0.90",
        "Vda da 0 DC 0.60",
        "Vdb db 0 DC 0.60",
        "Vmm mm 0 DC {mc_mm_switch}",
        "Vpr pr 0 DC {mc_pr_switch}",
        *(f"X{device} d{device} g 0 0 {MODEL} w={profile.width_um:g} l=0.5 nf=1 mult=1 "
          f"ad={area:g} as={area:g} pd={perimeter:g} ps={perimeter:g} nrd={squares:g} nrs={squares:g}"
          for device in DEVICES),
        ".control",
        "set wr_singlescale",
        "set wr_vecnames",
        "set numdgt=16",
        "set num_threads=1",
        f"save all {' '.join(model_reads.values())}",
        "op",
        "let point = 0",
        "setscale point",
        *(f"let {name} = {expression}" for name, expression in wrdata.items()),
        f"wrdata raw.tsv {' '.join(COLUMNS[1:])}",
        "quit",
        ".endc",
        ".end",
        "",
    ])


def measure(path: Path, section: str, profile: ProbeProfile = PROFILES["v1"]) -> dict:
    """Validate the raw operating point and calculate the declared endpoints."""
    rows = read_wrdata(path, COLUMNS)
    if len(rows) != 1 or rows[0][0] != 0:
        raise EvidenceError("expected exactly one operating-point row at index zero")
    row = dict(zip(COLUMNS, rows[0]))
    if (row["mm_switch"], row["pr_switch"]) != SECTIONS[section]:
        raise EvidenceError("evaluated model switches differ from the selected section")
    for name, expected in (("gate_v", 0.90), ("drain_a_v", 0.60), ("drain_b_v", 0.60)):
        if abs(row[name] - expected) > 1e-9:
            raise EvidenceError(f"operating-point voltage differs at {name}")
    for device in DEVICES:
        if row[f"id_{device}"] <= 1e-6:
            raise EvidenceError(f"device {device} drain current below conduction bound")
        if (not math.isclose(row[f"w_m_{device}"], profile.width_um * 1e-6, rel_tol=1e-8)
                or not math.isclose(row[f"l_m_{device}"], 0.5e-6, rel_tol=1e-8)
                or row[f"nf_{device}"] != 1):
            raise EvidenceError(f"device {device} model geometry differs from the deck")
    return {
        "measurement_status": "valid",
        "operating_point": row,
        "pair_difference_a": row["id_a"] - row["id_b"],
        "pair_mean_a": (row["id_a"] + row["id_b"]) / 2,
        "pair_threshold_difference_v": row["vth_v_a"] - row["vth_v_b"],
    }


def _check_log(path: Path, seed: int) -> None:
    stdout = (path / "stdout.txt").read_text(errors="replace")
    stderr = (path / "stderr.txt").read_text(errors="replace")
    if set(SEED_DIAGNOSTIC.findall(stdout + "\n" + stderr)) != {str(seed)}:
        raise EvidenceError("Ngspice did not report the requested random seed exclusively")
    if ("TEMP = 27.000000 " not in stdout or "No. of Data Rows : 1\n" not in stdout
            or not stdout.rstrip().endswith("ngspice-44.2 done")):
        raise EvidenceError("Ngspice did not report the expected operating-point completion")


def assess_section(section: str, runs: list[dict]) -> dict:
    """Evaluate all coverage and known-answer requirements for one section."""
    if tuple(run.get("seed") for run in runs) != SEEDS:
        raise EvidenceError("incomplete or unexpected seed schedule")
    if any(run.get("measurement_status") != "valid" for run in runs):
        return {"status": "unverified", "reason": "one or more runs had invalid measurements"}

    pair_differences = [run["pair_difference_a"] for run in runs]
    pair_means = [run["pair_mean_a"] for run in runs[:-1]]
    difference_range = max(pair_differences[:-1]) - min(pair_differences[:-1])
    mean_range = max(pair_means) - min(pair_means)
    replay = runs[0]["raw_sha256"] == runs[-1]["raw_sha256"]
    if section == "tt_mm":
        pair_check = all(abs(delta) > DETECTION_A for delta in pair_differences)
        spread_check = difference_range > DETECTION_A
    else:
        pair_check = all(abs(delta) <= PAIR_EQUAL_A for delta in pair_differences)
        spread_check = mean_range > DETECTION_A if section == "mc" else mean_range <= PAIR_EQUAL_A
    checks = {"expected_pair_difference": pair_check, "expected_distinct_seed_spread": spread_check,
              "same_seed_raw_replay": replay}
    return {
        "status": "verified" if all(checks.values()) else "failed",
        "checks": checks,
        "distinct_seed_difference_range_a": difference_range,
        "distinct_seed_mean_range_a": mean_range,
        "max_abs_pair_difference_a": max(map(abs, pair_differences)),
    }


def _run_case(suite: Path, executable: str, pdk_root: Path, section: str, seed: int,
              attempt: int, protocol_hash: str, profile: ProbeProfile) -> dict:
    case = {"section": section, "seed": seed, "attempt": attempt}
    try:
        authenticate = verify if section == "tt" else verify_statistical
        identity, entrypoint = authenticate(pdk_root, section)
        if identity["lock_sha256"] != LOCK_SHA256:
            raise EvidenceError("archive model lock identity differs from the preregistration")
        deck = build_deck(entrypoint, section, seed, profile)
    except (EvidenceError, PdkValidationError) as error:
        return {**case, "measurement_status": "unverified", "execution_status": "blocked",
                "failure_reason": str(error), "analysis_subprocess_attempted": False}

    inputs = {**case, "experiment": profile.experiment, "experiment_id": suite.name,
              "protocol_sha256": protocol_hash, "model": identity}
    path, execution = execute(suite, "paired-nfet", deck, executable, inputs)
    try:
        if execution["execution_status"] != "completed":
            raise EvidenceError(execution["failure_reason"])
        if execution["tool_sha256"] != TOOL_SHA256:
            raise EvidenceError("Ngspice binary differs from the preregistration")
        _check_log(path, seed)
        metrics = measure(path / "raw.tsv", section, profile)
    except EvidenceError as error:
        metrics = {"measurement_status": "invalid", "failure_reason": str(error)}

    seal(path, execution, metrics)
    manifest = verify_evidence(path)
    return {
        **case, **metrics, "run_id": path.name, "manifest_sha256": sha256(path / "manifest.json"),
        "execution_status": execution["execution_status"],
        "analysis_subprocess_attempted": execution["analysis_subprocess_attempted"],
        "raw_sha256": manifest["sha256"].get("raw.tsv"),
    }


def run(root: Path, executable: str, pdk_root: Path,
        profile: ProbeProfile = PROFILES["v1"]) -> tuple[Path, dict]:
    """Run the full preregistered schedule and retain every available artifact."""
    suite = root.resolve() / f"{profile.experiment}-{uuid4().hex}"
    suite.mkdir(parents=True)
    protocol = suite / profile.protocol_name
    protocol.write_bytes(Path(__file__).resolve().parents[1].joinpath(profile.protocol_name).read_bytes())
    protocol_hash = sha256(protocol)
    by_section = {}
    for section in profile.sections:
        runs = [_run_case(suite, executable, pdk_root, section, seed, index, protocol_hash, profile)
                for index, seed in enumerate(SEEDS, 1)]
        by_section[section] = {**assess_section(section, runs), "runs": runs}
    summary = {
        "schema": 1, "experiment": profile.experiment, "experiment_id": suite.name,
        "protocol_sha256": protocol_hash, "sections": by_section,
        "planned_analyses": len(profile.sections) * len(SEEDS),
        "analysis_subprocesses": sum(row["analysis_subprocess_attempted"]
                                     for section in by_section.values() for row in section["runs"]),
        "support_status": "verified" if all(section["status"] == "verified"
                                            for section in by_section.values()) else "unverified",
    }
    write_json(suite / "summary.json", summary)
    return suite, summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", choices=PROFILES, default="v1")
    parser.add_argument("--output", type=Path, default=Path("results/research"))
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--pdk-root", type=Path, required=True)
    args = parser.parse_args()
    path, summary = run(args.output, args.ngspice, args.pdk_root, PROFILES[args.profile])
    print(json.dumps({"path": str(path), "support_status": summary["support_status"],
                      "sections": {name: result["status"] for name, result in summary["sections"].items()},
                      "analysis_subprocesses": summary["analysis_subprocesses"]}, indent=2))
    return 0 if summary["support_status"] == "verified" else 1


if __name__ == "__main__":
    raise SystemExit(main())

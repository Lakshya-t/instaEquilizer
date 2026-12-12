"""Run and validate the independently derived differential RC reference."""

from __future__ import annotations

import argparse
import cmath
import json
import math
from pathlib import Path

from .spice import EvidenceError, execute, read_log_sweep, seal

F_START, F_END, POINTS_PER_DECADE = 1e6, 1e10, 100
R_OHM, C_F = 1000, 1e-12
COLUMNS = ("frequency", "in_r", "in_i", "out_r", "out_i")
DECK = f"""Differential RC known-answer case v1
Vp p 0 DC 0 AC 0.5 0
Vn n 0 DC 0 AC 0.5 180
Cp p op {C_F}
Cn n on {C_F}
Rp op 0 {R_OHM}
Rn on 0 {R_OHM}
.control
set wr_singlescale
set wr_vecnames
set numdgt=16
ac dec {POINTS_PER_DECADE} {F_START} {F_END}
let in_r = real(v(p)-v(n))
let in_i = imag(v(p)-v(n))
let out_r = real(v(op)-v(on))
let out_i = imag(v(op)-v(on))
wrdata raw.tsv in_r in_i out_r out_i
quit
.endc
.end
"""


def measure(path: Path) -> dict:
    rows = read_log_sweep(path, COLUMNS, F_START, F_END, POINTS_PER_DECADE)
    input_error, db_error, phase_error = 0.0, 0.0, 0.0
    points = []
    for frequency, in_r, in_i, out_r, out_i in rows:
        source = complex(in_r, in_i)
        input_error = max(input_error, abs(source - 1))
        if input_error >= 1e-9:
            raise EvidenceError("differential input differs from 1 + 0j V")
        measured = complex(out_r, out_i) / source
        if not measured:
            raise EvidenceError("zero gain in known-answer sweep")
        x = 2j * math.pi * frequency * R_OHM * C_F
        expected = x / (1 + x)
        ratio = measured / expected
        if not math.isfinite(abs(ratio)) or not ratio:
            raise EvidenceError("invalid complex gain ratio")
        db_error = max(db_error, abs(20 * math.log10(abs(ratio))))
        phase_error = max(phase_error, abs(math.degrees(cmath.phase(ratio))))
        points.append((math.log(frequency), 20 * math.log10(abs(measured))))
    cutoff_db = -10 * math.log10(2)
    brackets = [
        (x0, y0, x1, y1)
        for (x0, y0), (x1, y1) in zip(points, points[1:])
        if y0 <= cutoff_db < y1
    ]
    if len(brackets) != 1:
        raise EvidenceError("expected one rising cutoff crossing")
    x0, y0, x1, y1 = brackets[0]
    cutoff = math.exp(x0 + (cutoff_db - y0) * (x1 - x0) / (y1 - y0))
    expected_cutoff = 1 / (2 * math.pi * R_OHM * C_F)
    return {
        "points": len(rows),
        "max_input_error_v": input_error,
        "max_magnitude_error_db": db_error,
        "max_phase_error_deg": phase_error,
        "cutoff_hz": cutoff,
        "cutoff_relative_error": abs(cutoff / expected_cutoff - 1),
    }


def run(root: Path, executable: str) -> tuple[Path, dict]:
    inputs = {
        "resistance_ohm": R_OHM,
        "capacitance_f": C_F,
        "sweep_start_hz": F_START,
        "sweep_end_hz": F_END,
        "points_per_decade": POINTS_PER_DECADE,
        "columns": COLUMNS,
        "protocol_version": 1,
        "evidence_class": "ideal_rc_known_answer",
    }
    directory, metadata = execute(root, "rc", DECK, executable, inputs)
    if metadata["execution_status"] != "completed":
        metrics = {"measurement_status": "not_run", "verification_status": "not_run"}
    else:
        try:
            values = measure(directory / "raw.tsv")
        except EvidenceError as error:
            metrics = {
                "measurement_status": "invalid",
                "verification_status": "not_run",
                "reason": str(error),
            }
        else:
            passed = (
                values["max_magnitude_error_db"] < 0.1
                and values["max_phase_error_deg"] < 1
                and values["cutoff_relative_error"] < 0.01
            )
            metrics = {
                "measurement_status": "valid",
                "verification_status": "passed" if passed else "failed",
                **values,
            }
    seal(directory, metadata, metrics)
    return directory, {**metrics, "execution_status": metadata["execution_status"],
                       "execution_failure_reason": metadata["failure_reason"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--output", type=Path, default=Path("results/research"))
    options = parser.parse_args()
    directory, result = run(options.output, options.ngspice)
    print(json.dumps({"evidence": str(directory), **result}, indent=2))
    return 0 if result["verification_status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())

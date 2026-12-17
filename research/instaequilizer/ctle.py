"""Manual SKY130 bridge CTLE, with isolated OP, AC and transient checks."""

from __future__ import annotations

import argparse
import json
import math
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import asdict, dataclass
from pathlib import Path
from uuid import uuid4

from .pdk import verify
from .spice import (EvidenceError, execute, read_log_sweep, read_wrdata, seal, sha256,
                    verify_evidence, write_json)

PROCESSES = ("tt", "ss", "ff", "sf", "fs")
F_START, F_END, PER_DECADE = 1e6, 1e11, 100
NYQUIST, AMPLITUDE = 2.5e9, 0.1
STEP, STOP = 2e-12, 16 / NYQUIST
BANKS = {
    # drain, gate, source and length in micrometres
    "qp": ("outp", "inp", "sp", 0.15),
    "qn": ("outn", "inn", "sn", 0.15),
    "kp": ("sp", "bias", "0", 0.5),
    "kn": ("sn", "bias", "0", 0.5),
    "ref": ("bias", "bias", "0", 0.5),
}
NODES = ("vdd", "bias", "inp", "inn", "outp", "outn", "sp", "sn")
AC_COLUMNS = ("frequency", "pr", "pi_in", "nr", "ni", "yr", "yi")


def _number(name: str, value: float, low: float, high: float) -> None:
    if type(value) not in (float, int) or not low <= value <= high:
        raise ValueError(f"{name} must be finite in [{low}, {high}]")


@dataclass(frozen=True)
class Design:
    """Unit banks share terminals. Resistance in ohms and capacitance in farads."""

    pair_units: int
    sink_units: int
    ref_units: int
    rb_ohm: float
    rd_ohm: float
    rs_ohm: float
    cs_f: float
    cl_f: float = 250e-15
    vcm_v: float = 1.2

    def __post_init__(self):
        for name in ("pair_units", "sink_units", "ref_units"):
            count = getattr(self, name)
            if type(count) is not int or not 1 <= count <= 256:
                raise ValueError(f"{name} must be an integer in [1,256]")
        for name in ("rb_ohm", "rd_ohm", "rs_ohm"):
            _number(name, getattr(self, name), 1, 1e7)
        _number("cs_f", self.cs_f, 0, 1e-9)
        _number("cl_f", self.cl_f, 1e-18, 1e-9)
        _number("vcm_v", self.vcm_v, 0, 1.95)

    def units(self, bank: str) -> int:
        return {"q": self.pair_units, "k": self.sink_units, "r": self.ref_units}[bank[0]]


REFERENCE = Design(pair_units=8, sink_units=24, ref_units=4, rb_ohm=5400,
                   rd_ohm=360, rs_ohm=510, cs_f=470e-15)


@dataclass(frozen=True)
class Corner:
    process: str = "tt"
    vdd_v: float = 1.8
    temp_c: float = 27

    def __post_init__(self):
        if self.process not in PROCESSES:
            raise ValueError("unsupported corner")
        _number("vdd_v", self.vdd_v, 0.1, 1.95)
        _number("temp_c", self.temp_c, 0, 125)


def core(design: Design, corner: Corner, entrypoint: Path) -> str:
    """Canonical circuit without stimulus or .control. Use an authenticated path."""
    if not entrypoint.is_absolute() or any(c in str(entrypoint) for c in '"\r\n$'):
        raise ValueError("unsafe model path")
    lines = [
        "SKY130 manual bridge CTLE v1",
        f'.lib "{entrypoint}" {corner.process}',
        f".temp {corner.temp_c}",
        ".options scale=1u reltol=1e-5",
        f"Vdd vdd 0 {corner.vdd_v}",
        f"Rb vdd bias {design.rb_ohm}",
        f"Rs sp sn {design.rs_ohm}",
    ]
    if design.cs_f:
        lines.append(f"Cs sp sn {design.cs_f}")
    for side in "pn":
        lines.extend([f"Rd{side} vdd out{side} {design.rd_ohm}",
                      f"Cl{side} out{side} 0 {design.cl_f}"])
    for name, (drain, gate, source, length) in BANKS.items():
        lines.extend([f"Vd{name} {drain} d{name} 0", f"Vb{name} 0 b{name} 0",
                      f"Vg{name} {gate} g{name} 0"])
        for unit in range(design.units(name)):
            lines.append(
                f"X{name}{unit} d{name} g{name} {source} b{name} sky130_fd_pr__nfet_01v8"
                f" w=4 l={length} nf=1 ad=1.16 as=1.16 pd=8.58 ps=8.58 nrd=.0725 nrs=.0725"
            )
    return "\n".join(lines) + "\n"


def drive(design: Design, amplitude_v: float = AMPLITUDE, tone_hz: float = NYQUIST) -> str:
    """Direct drive. Vdrive is the full differential input for .noise as well."""
    _number("amplitude_v", amplitude_v, 0, 1.95)
    _number("tone_hz", tone_hz, 1, 1e11)
    return (
        f"Vdrive vid 0 DC 0 AC 1 SIN(0 {amplitude_v} {tone_hz})\n"
        f"Vcm cm 0 DC {design.vcm_v}\n"
        "Ep inp cm vid 0 0.5\nEn inn cm vid 0 -0.5\n"
    )


def _vectors(analysis: str) -> dict[str, str]:
    if analysis == "ac":
        return dict(zip(AC_COLUMNS[1:], (
            "real(v(inp))", "imag(v(inp))", "real(v(inn))", "imag(v(inn))",
            "real(v(outp)-v(outn))", "imag(v(outp)-v(outn))",
        ), strict=True))
    if analysis not in ("op", "tran"):
        raise ValueError("unsupported analysis")
    vectors = {f"{node}_v": f"v({node})" for node in NODES}
    vectors["supply_a"] = "-i(vdd)"
    for name in BANKS:
        vectors[f"{name}_drain_a"] = f"i(vd{name})"
        vectors[f"{name}_body_a"] = f"i(vb{name})"
        vectors[f"{name}_gate_a"] = f"i(vg{name})"
        params = ("vdsat", "id", "gm", "gmbs", "gds") if analysis == "op" else ("vdsat", "id")
        for param in params:
            vectors[f"{name}_{param}"] = f"@m.x{name}0.msky130_fd_pr__nfet_01v8[{param}]"
    return vectors


def tran_columns() -> tuple[str, ...]:
    """Native time, then each real-valued voltage, current and model vector."""
    return ("time", *_vectors("tran"))


def _timing(step_s: float, stop_s: float) -> None:
    _number("step_s", step_s, 1e-15, 1 / (128 * NYQUIST))
    _number("stop_s", stop_s, STOP, 1e-6)


def deck(
    design: Design, corner: Corner, entrypoint: Path, analysis: str, *,
    step_s: float = STEP, stop_s: float = STOP,
) -> str:
    vectors = _vectors(analysis)
    commands = [".control", "set wr_singlescale", "set wr_vecnames", "set numdgt=16"]
    if analysis == "op":
        commands.extend(["op", "let scale_v = v(vdd)", "setscale scale_v"])
    elif analysis == "ac":
        commands.append(f"ac dec {PER_DECADE} {F_START} {F_END}")
    else:
        _timing(step_s, stop_s)
        commands.append("save all " + " ".join(v for v in vectors.values() if v.startswith("@")))
        commands.append(f"tran {step_s} {stop_s} 0 {step_s}")
    commands.extend(f"let {key} = {value}" for key, value in vectors.items())
    commands.extend(["wrdata raw.tsv " + " ".join(vectors), "quit", ".endc", ".end", ""])
    return core(design, corner, entrypoint) + drive(design) + "\n".join(commands)


def _balance(row: dict, design: Design) -> dict:
    """DC KCL/KVL. Drain, gate and bulk ammeters point into each bank."""
    kcl, kvl = [], []
    for side, other in (("p", "n"), ("n", "p")):
        q, k = "q" + side, "k" + side
        drain = row[q + "_drain_a"]
        source = drain + row[q + "_body_a"] + row[q + "_gate_a"]
        drop = row["vdd_v"] - row["out" + side + "_v"]
        bridge = (row["s" + side + "_v"] - row["s" + other + "_v"]) / design.rs_ohm
        kcl.append(abs(drop / design.rd_ohm - drain))
        kcl.append(abs(source - bridge - row[k + "_drain_a"]))
        kvl.append(abs(drop - drain * design.rd_ohm))
    drop = row["vdd_v"] - row["bias_v"]
    bias = row["ref_drain_a"] + sum(row[n + "_gate_a"] for n in ("ref", "kp", "kn"))
    kcl.append(abs(drop / design.rb_ohm - bias))
    kvl.append(abs(drop - bias * design.rb_ohm))
    return {
        "max_kcl_error_a": max(kcl),
        "max_kvl_error_v": max(kvl),
        "imbalance_v": max(abs(row["sp_v"] - row["sn_v"]), abs(row["outp_v"] - row["outn_v"])),
    }


def _mean(times: list[float], values: list[float]) -> float:
    if len(values) == 1:
        return values[0]
    areas = ((b - a) * (x + y) * 0.5
             for a, b, x, y in zip(times, times[1:], values, values[1:]))
    return math.fsum(areas) / (times[-1] - times[0])


def measure_bias(
    path: Path, design: Design, corner: Corner, analysis: str, *,
    step_s: float = STEP, stop_s: float = STOP,
) -> dict:
    """Screen a single OP or all native transient points, including startup."""
    if analysis not in ("op", "tran"):
        raise ValueError("expected op or tran")
    dc = analysis == "op"
    if not dc:
        _timing(step_s, stop_s)
    vectors = _vectors(analysis)
    raw = read_wrdata(path, ("scale_v" if dc else "time", *vectors))
    times = [r[0] for r in raw]
    if dc:
        if len(raw) != 1 or abs(times[0] - corner.vdd_v) > 1e-6:
            raise EvidenceError("expected one operating point at declared supply")
    elif (abs(times[0]) > 1e-15 or abs(times[-1] - stop_s) > 1e-15 or
          any(b - a > step_s * (1 + 1e-8) for a, b in zip(times, times[1:]))):
        raise EvidenceError("insufficient transient coverage or time resolution")
    samples = [dict(zip(vectors, r[1:], strict=True)) for r in raw]
    failures = set()
    power, check_power = [], []
    for t, row in zip(times, samples):
        vdd = row["vdd_v"]
        half = 0 if dc else 0.5 * AMPLITUDE * math.sin(2 * math.pi * NYQUIST * t)
        if max(abs(vdd - corner.vdd_v), abs(row["inp_v"] - design.vcm_v - half),
               abs(row["inn_v"] - design.vcm_v + half)) > 1e-6:
            raise EvidenceError("supply or input waveform mismatch")
        for node in NODES:
            if not -1e-6 <= row[node + "_v"] <= vdd + 1e-6:
                failures.add(f"{node}: outside supply rails")
        power.append(vdd * row["supply_a"])
        check_power.append(vdd * ((vdd - row["bias_v"]) / design.rb_ohm +
                                  (2 * vdd - row["outp_v"] - row["outn_v"]) / design.rd_ohm))
        for name, (d, g, s, _) in BANKS.items():
            vd, vg, vs = row[d + "_v"], row[g + "_v"], 0 if s == "0" else row[s + "_v"]
            vgs, vds = vg - vs, vd - vs
            margin = vds - row[name + "_vdsat"]
            row.update({name + "_margin_v": margin, name + "_vgs_v": vgs, name + "_vds_v": vds,
                        name + "_vbs_v": -vs, name + "_vgd_v": vg - vd})
            if min(vd, vs, vds, vgs) < -1e-6 or max(vds, vgs, abs(vs), abs(vg - vd)) > 1.95:
                failures.add(f"{name}: terminal stress or forward body bias")
            if min(row[name + "_vdsat"], row[name + "_id"]) <= 0:
                failures.add(f"{name}: nonpositive VDSAT or ID")
            if margin < 0.05:
                failures.add(f"{name}: insufficient VDS-VDSAT")
            if dc:
                if min(row[name + "_gm"], row[name + "_gds"], row[name + "_drain_a"]) <= 0:
                    failures.add(f"{name}: invalid DC conduction")
                if abs(row[name + "_body_a"]) > 0.01 * row[name + "_drain_a"]:
                    failures.add(f"{name}: excessive body current")
    p, p_check = _mean(times, power), _mean(times, check_power)
    if p <= 0 or abs(p - p_check) > p * 0.001:
        failures.add("nonpositive or inconsistent supply power")
    result = {"points": len(raw), "supply_power_w": p, "resistor_inferred_supply_power_w": p_check}
    if dc:
        row = samples[0]
        residuals = _balance(row, design)
        if residuals["imbalance_v"] > 10e-6:
            failures.add("DC imbalance")
        if residuals["max_kvl_error_v"] > 1e-3:
            failures.add("DC KVL residual")
        if residuals["max_kcl_error_a"] > 0.001 * min(row[n + "_drain_a"] for n in BANKS):
            failures.add("DC KCL residual")
        result.update(operating_point=row, **residuals)
    else:
        result.update(duration_s=times[-1] - times[0],
                      minima={k: min(r[k] for r in samples) for k in samples[0]},
                      maxima={k: max(r[k] for r in samples) for k in samples[0]})
    return {**result, "physical_status": "failed" if failures else "passed",
            "physical_reasons": sorted(failures)}


def half_circuit(
    design: Design, frequency_hz: float, gm: float, gmbs: float = 0,
    gds: float = 0, sink_gds: float = 0,
) -> complex:
    """Loaded inverting differential gain. Conductances apply to whole banks."""
    s = 2j * math.pi * frequency_hz
    ys = 2 / design.rs_ohm + 2 * s * design.cs_f + sink_gds
    yd = 1 / design.rd_ohm + s * design.cl_f
    return -gm * ys / ((yd + gds) * ys + (gm + gmbs + gds) * yd)


def _gain_summary(points: list[tuple[float, float]], measured: bool) -> dict:
    peak = max(y for _, y in points)
    peaks = [i for i, (_, y) in enumerate(points) if y == peak]
    interior = len(peaks) == 1 and 0 < peaks[0] < len(points) - 1
    if measured and not interior:
        raise EvidenceError("ambiguous or boundary AC peak")
    for (f0, y0), (f1, y1) in zip(points, points[1:]):
        if f0 <= NYQUIST <= f1:
            nyquist = y0 + (y1 - y0) * math.log(NYQUIST / f0) / math.log(f1 / f0)
            break
    else:
        raise EvidenceError("Nyquist frequency outside AC sweep")
    return {"low_frequency_db": points[0][1], "nyquist_db": nyquist,
            "peak_hz": points[peaks[0]][0] if interior else None,
            "peak_db": peak, "boost_db": peak - points[0][1]}


def _db(gain: complex) -> float:
    if not gain or not math.isfinite(abs(gain)):
        raise EvidenceError("invalid AC gain")
    return 20 * math.log10(abs(gain))


def measure_ac(path: Path, design: Design, op: dict | None = None) -> dict:
    """Measure the differential transfer. Optionally compare against the OP model."""
    raw = read_log_sweep(path, AC_COLUMNS, F_START, F_END, PER_DECADE)
    points = []
    for f, pr, pi, nr, ni, yr, yi in raw:
        p, n = complex(pr, pi), complex(nr, ni)
        if max(abs(p - 0.5), abs(n + 0.5)) > 1e-9:
            raise EvidenceError("incorrect differential AC excitation")
        gain = complex(yr, yi) / (p - n)
        if not points and gain.real >= 0:
            raise EvidenceError("incorrect low-frequency polarity")
        points.append((f, _db(gain)))
    result = {"points": len(points), **_gain_summary(points, measured=True)}
    if op is not None:
        gm = design.pair_units * op["qp_gm"]
        corrected = (design.pair_units * op["qp_gmbs"], design.pair_units * op["qp_gds"],
                     design.sink_units * op["kp_gds"])
        for name, parasitics in (("ideal_loaded", ()), ("finite_conductance", corrected)):
            curve = [(f, _db(half_circuit(design, f, gm, *parasitics))) for f, _ in points]
            prediction = _gain_summary(curve, measured=False)
            differences = {k: result[k] - v for k, v in prediction.items() if v is not None}
            result[name] = {**prediction, "measured_minus_model": differences}
    return result


def analysis_inputs(design: Design, corner: Corner, analysis: str,
                    experiment_id: str, identity: dict) -> dict:
    """Canonical declaration for the direct-drive CTLE analyses."""
    columns = AC_COLUMNS if analysis == "ac" else (
        "scale_v" if analysis == "op" else "time", *_vectors(analysis),
    )
    return {
        "experiment_id": experiment_id, "protocol_version": 1,
        "evidence_class": "schematic_manual_bridge", "design": asdict(design),
        "corner": asdict(corner), "pdk": identity, "columns": list(columns),
    }


def measure_analysis(path: Path, design: Design, corner: Corner, analysis: str,
                     execution_status: str, op: dict | None = None) -> dict:
    """Measure raw data using the same routines in live execution and evidence checks."""
    result = {"physical_status": "not_run", "spec_status": "not_assessed",
              "measurement_status": "not_run"}
    if execution_status == "completed":
        try:
            measured = measure_ac(path, design, op) if analysis == "ac" else measure_bias(path, design, corner, analysis)
            json.dumps(measured, allow_nan=False)
        except (ArithmeticError, ValueError) as error:
            result.update(measurement_status="invalid", reason=str(error))
        else:
            result.update(measurement_status="valid", **measured)
    return result


def run(
    root: Path, executable: str, pdk_root: Path, design: Design, corner: Corner,
    analysis: str, experiment_id: str, op_run: Path | None = None,
) -> tuple[Path, dict]:
    """One isolated analysis. Link comparisons only to the same experiment and OP."""
    identity, model = verify(pdk_root, corner.process)
    inputs = analysis_inputs(design, corner, analysis, experiment_id, identity)
    op = None
    if op_run is not None:
        parent = verify_evidence(op_run)
        if (analysis == "op" or parent["analysis"] != "ctle-op" or
                any(parent["inputs"].get(k) != v for k, v in inputs.items() if k != "columns") or
                (op_run / "deck.cir").read_text() != deck(design, corner, model, "op")):
            raise EvidenceError("incompatible OP evidence")
        inputs.update(op_run_id=op_run.name, op_manifest_sha256=sha256(op_run / "manifest.json"))
        parent_metrics = json.loads((op_run / "metrics.json").read_text())
        if (parent["execution_status"] == "completed" and
                parent_metrics.get("measurement_status") == "valid" and
                parent_metrics.get("physical_status") == "passed"):
            checked = measure_bias(op_run / "raw.tsv", design, corner, "op")
            if checked["physical_status"] != "passed":
                raise EvidenceError("inconsistent OP evidence")
            op = checked["operating_point"]
    directory, metadata = execute(
        root, "ctle-" + analysis, deck(design, corner, model, analysis), executable, inputs,
        timeout=120,
    )
    result = measure_analysis(directory / "raw.tsv", design, corner, analysis,
                              metadata["execution_status"], op)
    seal(directory, metadata, result)
    return directory, {**result, "execution_status": metadata["execution_status"],
                       "execution_failure_reason": metadata["failure_reason"]}


def run_corner(
    root: Path, executable: str, pdk_root: Path, corner: Corner, experiment_id: str,
    analyses: tuple[str, ...],
) -> dict:
    """Retain every attempted analysis, including those after a failed OP."""
    records = {}
    parent = None
    for analysis in analyses:
        path, result = run(root, executable, pdk_root, REFERENCE, corner, analysis,
                           experiment_id, parent)
        if analysis == "op":
            parent = path
        records[analysis] = {"run_id": path.name, "manifest_sha256": sha256(path / "manifest.json"),
                             **result}
    return {"corner": asdict(corner), "analyses": records}


def screen_grid() -> tuple[Corner, ...]:
    return tuple(Corner(p, v, t) for p in PROCESSES for v in (1.71, 1.8, 1.89) for t in (0, 27, 125))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--pdk-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("results/research"))
    parser.add_argument("--screen", action="store_true", help="OP and AC only at 45 triples")
    parser.add_argument("--workers", type=int, choices=(1, 2), default=1)
    args = parser.parse_args()
    experiment_id = "bridge-v1-" + uuid4().hex
    if args.screen:
        requests = [(corner, ("op", "ac")) for corner in screen_grid()]
    else:
        requests = [(Corner(), ("op", "ac", "tran")), (Corner(vdd_v=1.2), ("op",))]
    report = {"experiment_id": experiment_id, "design": asdict(REFERENCE),
              "scope": "partial_op_ac_screen" if args.screen else "nominal_and_control",
              "spec_status": "not_assessed", "runs": []}
    ok = True
    args.output.mkdir(parents=True, exist_ok=True)
    journal = args.output / f"{experiment_id}.jsonl"
    with journal.open("x", encoding="utf-8") as log, ThreadPoolExecutor(args.workers) as pool:
        pending = {
            pool.submit(run_corner, args.output, args.ngspice, args.pdk_root,
                        corner, experiment_id, analyses): index
            for index, (corner, analyses) in enumerate(requests)
        }
        completed = {}
        for future in as_completed(pending):
            index = pending[future]
            corner, analyses = requests[index]
            record = future.result()
            completed[index] = record
            print(json.dumps(record, allow_nan=False), file=log, flush=True)
            for analysis in analyses:
                result = record["analyses"][analysis]
                if result["measurement_status"] != "valid":
                    ok = False
                if corner.vdd_v != 1.2 and analysis != "ac" and result["physical_status"] != "passed":
                    ok = False
    report["runs"] = [completed[i] for i in range(len(requests))]
    write_json(args.output / f"{experiment_id}.json", report)
    print(json.dumps(report, indent=2, allow_nan=False))
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

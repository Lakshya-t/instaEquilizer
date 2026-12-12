"""Run and export the live SKY130A CTLE nominal and A01 examples."""

from __future__ import annotations

import argparse
import hashlib
import html
import json
import math
import subprocess
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from . import ctle, legacy_op, pdk
from .spice import EvidenceError, read_log_sweep, read_wrdata, sha256, verify_evidence, write_json

LABELS = {
    "op": "Nominal operating point",
    "ac": "Nominal AC response",
    "tran": "Nominal 2.5 GHz transient",
    "legacy": "Legacy A01 operating point",
}
NOMINAL = ctle.Corner()
NGSPICE_SHA256 = "5854f6506e3e54e0553b687401a5d82aec82229c2c28a93b7eb37b6e079dda84"


def _curve(run: Path, analysis: str, metrics: dict) -> dict:
    path = run / "raw.tsv"
    if analysis == "ac":
        raw = read_log_sweep(path, ctle.AC_COLUMNS, ctle.F_START, ctle.F_END, ctle.PER_DECADE)
        points = []
        for f, pr, pi, nr, ni, yr, yi in raw:
            gain = abs(complex(yr, yi) / (complex(pr, pi) - complex(nr, ni)))
            points.append((math.log10(f), 20 * math.log10(gain)))
        if not math.isclose(max(point[1] for point in points), metrics["peak_db"], abs_tol=1e-10):
            raise EvidenceError("displayed response peak disagrees with the sealed AC measure")
        return {"title": "Measured differential gain", "x_label": "Frequency (Hz, log scale)",
                "y_label": "Gain (dB)", "log_x": True, "series": {"Output / input": points}}
    columns = ctle.tran_columns()
    raw = read_wrdata(path, columns)
    if len(raw) != metrics["points"]:
        raise EvidenceError("displayed transient row count disagrees with the sealed measure")
    series = {}
    for name, positive, negative in (("Input", "inp_v", "inn_v"), ("Output", "outp_v", "outn_v")):
        pos, neg = columns.index(positive), columns.index(negative)
        series[name] = [(row[0] * 1e9, (row[pos] - row[neg]) * 1e3) for row in raw]
    return {"title": "Measured differential transient", "x_label": "Time (ns)",
            "y_label": "Voltage (mV)", "log_x": False, "series": series}


def _measurements(analysis: str, metrics: dict) -> dict:
    if analysis == "legacy":
        return {"Supply (V)": metrics["vdd_v"], "Tail node (V)": metrics["tail_v"],
                "Balanced resistor drop (V)": metrics["balanced_resistor_burden_v"],
                "Power delivered by ideal tail sink (mW)": 1e3 * metrics["ideal_tail_sink_delivered_power_w"]}
    if analysis == "ac":
        return {"Gain at 1 MHz (dB)": metrics["low_frequency_db"],
                "Peak gain (dB)": metrics["peak_db"], "Peak frequency (GHz)": 1e-9 * metrics["peak_hz"],
                "Gain at 2.5 GHz (dB)": metrics["nyquist_db"]}
    result = {"Supply power (mW)": 1e3 * metrics["supply_power_w"], "Rows": metrics["points"]}
    values = metrics["operating_point" if analysis == "op" else "minima"]
    margins = [value for name, value in values.items() if name.endswith("_margin_v")]
    if margins:
        result["Minimum VDS − VDSAT (V)"] = min(margins)
    return result


def _capture(run: Path, analysis: str, identity: dict, demo_id: str, op: dict | None) -> tuple[dict, dict]:
    """Bind a display record to the sealed live run and the declared experiment."""
    metadata = verify_evidence(run)
    inputs = metadata["inputs"]
    nominal = analysis != "legacy"
    expected_class = "schematic_manual_bridge" if nominal else "new_a01_simulation_using_historical_design"
    expected_analysis = f"ctle-{analysis}" if nominal else "legacy-op"
    if (metadata["analysis"] != expected_analysis or inputs.get("evidence_class") != expected_class or
            inputs.get("pdk") != identity):
        raise EvidenceError("run is outside the authenticated live demonstration")
    if nominal and (inputs.get("experiment_id") != demo_id or inputs.get("corner") != asdict(NOMINAL) or
                    inputs.get("design") != asdict(ctle.REFERENCE)):
        raise EvidenceError("nominal run has a different experiment, corner or design")
    if op and (inputs.get("op_run_id") != op["run_id"] or
               inputs.get("op_manifest_sha256") != op["manifest_sha256"]):
        raise EvidenceError("run does not link to this demonstration's operating point")
    if not nominal and inputs.get("historical_commit") != legacy_op.HISTORICAL:
        raise EvidenceError("A01 run uses a different historical design snapshot")
    metrics = json.loads((run / "metrics.json").read_text(encoding="utf-8"))
    status = metrics["measurement_status"]
    physical_key = "physical_status" if nominal else "physical_feasibility_status"
    physical = metrics[physical_key]
    execution = metadata["execution_status"]
    if status == "valid" and (execution != "completed" or metadata["exit_code"] != 0 or
                              not metadata["analysis_subprocess_attempted"] or "raw.tsv" not in metadata["sha256"]):
        raise EvidenceError("valid measurement lacks a completed Ngspice execution and raw data")
    if status == "valid" and metadata.get("tool_sha256") != NGSPICE_SHA256:
        raise EvidenceError("valid measurement did not use the pinned Ngspice executable")
    if physical in ("passed", "failed") and status != "valid":
        raise EvidenceError("physical status lacks a valid measurement")
    reasons = metrics.get("physical_reasons" if nominal else "physical_failure_reasons", [])
    if analysis == "legacy" and physical == "failed" and not {
        "tail node outside supply rails", "ideal tail sink delivers power",
    } <= set(reasons):
        raise EvidenceError("legacy operating point did not reproduce the A01 observations")
    reasons = [message for message in (metadata["failure_reason"], metrics.get("reason"), *reasons) if message]
    record = {"case": analysis, "title": LABELS[analysis], "run_id": run.name,
              "manifest_sha256": sha256(run / "manifest.json"), "source_commit": metadata["source"]["commit"],
              "execution_status": execution, "measurement_status": status,
              "physical_status": "not_applicable" if analysis == "ac" else physical,
              "spec_status": "not_assessed", "reasons": reasons,
              "measurements": _measurements(analysis, metrics) if status == "valid" else {}}
    if status == "valid" and analysis in ("ac", "tran"):
        record["curve"] = {**_curve(run, analysis, metrics), "run_id": run.name}
    return record, metadata


def _unavailable(analysis: str, error: Exception) -> dict:
    return {"case": analysis, "title": LABELS[analysis], "run_id": None, "execution_status": "not_run",
            "measurement_status": "not_run", "physical_status": "not_run", "spec_status": "not_assessed",
            "reasons": [str(error)], "measurements": {}}


def _demo_status(cases: list[dict]) -> str:
    expected = {"op": "passed", "ac": "not_applicable", "tran": "passed", "legacy": "failed"}
    if len(cases) != len(expected) or {case["case"] for case in cases} != set(expected):
        return "incomplete"
    for case in cases:
        if (case["execution_status"] != "completed" or case["measurement_status"] != "valid" or
                case["physical_status"] != expected[case["case"]]):
            return "incomplete"
    return "expected_outcomes_observed"


PAGE_STYLE = """
*{box-sizing:border-box} body{margin:0;background:#eef2f3;color:#172c34;font:16px/1.55 system-ui,sans-serif}
main{max-width:1080px;margin:auto;padding:48px 24px} header{margin-bottom:32px} h1{font-size:clamp(2rem,6vw,3.4rem);line-height:1.08;letter-spacing:-.045em;margin:0 0 12px}
h2{font-size:1.32rem;margin:0 0 10px} p{margin:8px 0} a{color:#075963} li{margin-bottom:5px}
.case{background:white;border:1px solid #c9d7d9;border-radius:14px;padding:22px;margin:16px 0;break-inside:avoid}
.status{display:flex;flex-wrap:wrap;gap:10px 24px;margin:8px 0 12px}
.status div{min-width:120px}.status dt{font-size:.8rem;color:#47636a}.status dd{font-weight:650;margin:0}
.runid{overflow-wrap:anywhere;color:#47636a;font-size:.88rem} .failure{border-left:4px solid #a64c39}
.figure{margin:20px 0 0} canvas{width:100%;height:290px;display:block} figcaption{font-size:.9rem;color:#47636a}
@media print{body{background:white} main{padding:0}} @media(max-width:560px){main{padding:32px 14px}.case{padding:15px}}
"""


PLOT_SCRIPT = """
const figures = JSON.parse(document.getElementById('plot-data').textContent);
document.querySelectorAll('canvas').forEach(canvas => {
  const plot = figures[canvas.dataset.run];
  const ctx = canvas.getContext('2d');
  const sets = Object.entries(plot.series);
  const points = sets.flatMap(([, values]) => values);
  const limits = index => points.reduce(([lo, hi], point) =>
    [Math.min(lo, point[index]), Math.max(hi, point[index])], [Infinity, -Infinity]);
  const [xmin, xmax] = limits(0);
  const [ymin, ymax] = limits(1);
  const pad = (ymax - ymin || 1) * .06;
  const colors = ['#076c7d', '#a64c39'];
  function draw() {
    const width = canvas.clientWidth, height = canvas.clientHeight;
    const ratio = window.devicePixelRatio || 1;
    canvas.width = width * ratio; canvas.height = height * ratio;
    ctx.scale(ratio, ratio);
    const left = 64, right = width - 24, top = 35, bottom = height - 52;
    const x = v => left + (v - xmin) / (xmax - xmin || 1) * (right - left);
    const y = v => bottom - (v - ymin + pad) / (ymax - ymin + 2 * pad) * (bottom - top);
    const line = (x1,y1,x2,y2) => { ctx.beginPath();ctx.moveTo(x1,y1);ctx.lineTo(x2,y2);ctx.stroke(); };
    ctx.font = '12px system-ui'; ctx.fillStyle = '#304951';
    for (let i=0; i<=5; i++) {
      const xv = xmin + (xmax - xmin) * i / 5;
      const yv = ymin + (ymax - ymin) * i / 5;
      ctx.strokeStyle = '#d9e3e5';
      line(x(xv),top,x(xv),bottom);line(left,y(yv),right,y(yv));
      ctx.textAlign = 'center';ctx.fillText(plot.log_x ? (10**xv).toExponential(0) : xv.toFixed(1),x(xv),bottom+18);
      ctx.textAlign = 'right';ctx.fillText(yv.toFixed(1),left-8,y(yv)+4);
    }
    ctx.strokeStyle = '#71878d';line(left,top,left,bottom);line(left,bottom,right,bottom);
    ctx.textAlign = 'center';ctx.fillText(plot.x_label,(left+right)/2,height-7);
    ctx.save();ctx.translate(14,(top+bottom)/2);ctx.rotate(-Math.PI/2);ctx.fillText(plot.y_label,0,0);ctx.restore();
    sets.forEach(([name, values], index) => {
      ctx.strokeStyle = colors[index];ctx.lineWidth = 1.6;ctx.beginPath();
      values.forEach(([vx,vy], i) => { if(i)ctx.lineTo(x(vx),y(vy));else ctx.moveTo(x(vx),y(vy)); });
      ctx.stroke();ctx.fillStyle = colors[index];ctx.textAlign = 'left';ctx.fillText(name,left+index*115,19);
    });
  }
  draw();window.addEventListener('resize',draw);
});
"""


def _html(report: dict) -> str:
    sections = []
    figures = {}
    for case in report["cases"]:
        run_id = case["run_id"]
        title = html.escape(case["title"])
        css = " failure" if case["physical_status"] == "failed" or not run_id else ""
        statuses = "".join(f"<div><dt>{label}</dt><dd>{case[key].replace('_', ' ')}</dd></div>" for label, key in (
            ("Execution", "execution_status"), ("Measurement", "measurement_status"),
            ("Physical screen", "physical_status"), ("Electrical spec", "spec_status")))
        events = "".join(f"<li>{html.escape(reason)}</li>" for reason in case["reasons"])
        measured = "".join(f"<li>{html.escape(name)}: {value:.6g}</li>" for name, value in case["measurements"].items())
        figures_html = ""
        if "curve" in case:
            plot = case["curve"]
            figures[run_id] = plot
            plot_title = html.escape(plot["title"])
            figures_html = (f'<figure class="figure"><canvas data-run="{run_id}" role="img" '
                            f'aria-label="{plot_title}"></canvas><figcaption>{plot_title}</figcaption></figure>')
        links = ""
        if run_id:
            files = ("deck.cir", "stdout.txt", "stderr.txt", "metrics.json", "manifest.json")
            if case["measurement_status"] == "valid":
                files += ("raw.tsv",)
            links = " · ".join(f'<a href="runs/{run_id}/{name}">{name}</a>' for name in files)
            links = f'<p class="runid">Run {run_id}</p><nav aria-label="Run files">{links}</nav>'
        sections.append(f'<section class="case{css}"><h2>{title}</h2><dl class="status">{statuses}</dl>'
                        f'{"<ul>" + events + "</ul>" if events else ""}'
                        f'{"<ul>" + measured + "</ul>" if measured else ""}{figures_html}{links}</section>')
    plots = json.dumps(figures, allow_nan=False).replace("<", "\\u003c")
    outcome = report["status"].replace("_", " ")
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SKY130A CTLE demonstration</title><style>{PAGE_STYLE}</style><main>
<header><h1>SKY130A CTLE demonstration</h1><p>Fresh Ngspice runs of the nominal bridge CTLE and the legacy A01 bias counterexample.</p>
<p>Demonstration status: {outcome}. The scope is nominal schematic behavior and one reproduced physical failure.</p>
<p><a href="report.json">Report data and run hashes</a></p></header>{''.join(sections)}</main>
<script type="application/json" id="plot-data">{plots}</script><script>{PLOT_SCRIPT}</script></html>
"""


def _export(directory: Path, expected: dict[str, str]) -> Path:
    """Verify every archived byte before publishing the ZIP."""
    destination = directory / f"{directory.name}.zip"
    temporary = directory / ".archive.tmp"
    try:
        with ZipFile(temporary, "x", compression=ZIP_DEFLATED) as archive:
            for name in sorted(expected):
                archive.write(directory / name, arcname=name)
        with ZipFile(temporary) as archive:
            if set(archive.namelist()) != set(expected):
                raise EvidenceError("demonstration archive inventory mismatch")
            for name, digest in expected.items():
                with archive.open(name) as member:
                    actual = hashlib.file_digest(member, "sha256").hexdigest()
                if actual != digest:
                    raise EvidenceError(f"demonstration archive hash mismatch: {name}")
        temporary.rename(destination)
    finally:
        temporary.unlink(missing_ok=True)
    return destination


def run(output: Path, executable: str, pdk_root: Path, *, progress=print) -> tuple[Path, dict]:
    demo_id = "ctle-demo-" + uuid4().hex
    directory = output.resolve() / demo_id
    runs = directory / "runs"
    runs.mkdir(parents=True)
    cases = []
    expected = {}
    provenance = {"status": "verified"}
    try:
        identity, _ = pdk.verify(pdk_root, NOMINAL.process)
    except pdk.PdkValidationError as error:
        provenance = {"status": "failed", "reason": str(error)}
        cases = [_unavailable(analysis, error) for analysis in LABELS]
    else:
        provenance.update(lock_sha256=identity["lock_sha256"], library_sha256=identity["library_sha256"])
        parent = None
        for analysis, title in LABELS.items():
            progress(f"Running {title}…")
            sealed = None
            try:
                if analysis == "legacy":
                    path, _ = legacy_op.run(runs, executable, pdk_root)
                else:
                    path, _ = ctle.run(runs, executable, pdk_root, ctle.REFERENCE, NOMINAL, analysis,
                                       demo_id, parent)
                sealed = verify_evidence(path)
                manifest_digest = sha256(path / "manifest.json")
                run_files = {**sealed["sha256"], "manifest.json": manifest_digest}
                expected.update({f"runs/{path.name}/{name}": digest for name, digest in run_files.items()})
                op_record = cases[0] if parent is not None and analysis != "legacy" else None
                record, _ = _capture(path, analysis, identity, demo_id, op_record)
                if analysis == "op":
                    parent = path
            except (OSError, ValueError, ArithmeticError, KeyError, subprocess.SubprocessError) as error:
                record = _unavailable(analysis, error)
                if sealed is not None:
                    record.update(run_id=path.name, execution_status=sealed["execution_status"],
                                  manifest_sha256=manifest_digest, measurement_status="invalid")
            cases.append(record)
            progress(f"  {record['execution_status']} / {record['measurement_status']} / {record['physical_status']}")
    report = {"schema": 1, "demo_id": demo_id, "scope": "nominal_schematic_and_legacy_a01",
              "provenance": provenance, "status": _demo_status(cases), "cases": cases}
    write_json(directory / "report.json", report)
    (directory / "report.html").write_text(_html(report), encoding="utf-8")
    expected.update({name: sha256(directory / name) for name in ("report.json", "report.html")})
    archive = _export(directory, expected)
    return archive, report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--pdk-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, default=Path("results/research"))
    args = parser.parse_args()
    try:
        archive, report = run(args.output, args.ngspice, args.pdk_root, progress=lambda text: print(text, flush=True))
        print(json.dumps({"archive": str(archive), "archive_sha256": sha256(archive), "status": report["status"],
                          "run_ids": {case["case"]: case["run_id"] for case in report["cases"]}}, indent=2))
    except (EvidenceError, OSError) as error:
        parser.exit(1, f"Demonstration export failed: {error}\n")
    return 0 if report["status"] == "expected_outcomes_observed" else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Natural-language wrapper for the Nebula CTLE/DFE optimizer.

The wrapper is deliberately conservative:

* Natural language is converted into a validated TargetSpecs JSON object.
* An optional OpenAI-compatible endpoint may provide the interpretation.
* Without an API key, a deterministic offline parser is used for demos.
* The wrapper never decides whether a circuit passes; Ngspice metrics do that.
* Optimizer execution is optional and uses the existing PPO runner unchanged.

Examples:
    python3 src/llm_wrapper.py --text "Use 5 dB peaking at 2.1 GHz and keep power below 8 mW"
    python3 src/llm_wrapper.py --serve --port 8765
"""
from __future__ import annotations

import argparse
import shutil
import json
import math
import os
import re
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from dataclasses import asdict
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from fast_pvt_engine import TargetSpecs


PROJECT_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = PROJECT_ROOT / "results" / "llm_wrapper"
WRAPPER_RUNS_DIR = RESULTS_DIR / "runs"
SIGNOFF_RESULT = PROJECT_ROOT / "results" / "rl_optimization" / "signoff_45_recovered" / "signoff_validation.json"
DEFAULT_CONFIG = PROJECT_ROOT / "configs" / "pcie_gen2.json"
ALLOWED_FIELDS = set(asdict(TargetSpecs()).keys())


def _finite_number(value: Any, field: str) -> float:
    """Convert a proposed value to a finite float or reject it."""
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{field} must be numeric") from exc
    if not math.isfinite(number):
        raise ValueError(f"{field} must be finite")
    return number


def _load_base_specs(path: Optional[Path] = None) -> Dict[str, float]:
    config_path = path or DEFAULT_CONFIG
    if config_path.exists():
        with config_path.open("r", encoding="utf-8") as handle:
            values = json.load(handle)
    else:
        values = asdict(TargetSpecs())
    return asdict(TargetSpecs.from_mapping(values))


def _validate_specs(values: Dict[str, Any]) -> Dict[str, float]:
    """Validate every specification before it reaches the optimizer."""
    unknown = sorted(set(values) - ALLOWED_FIELDS)
    if unknown:
        raise ValueError(f"Unknown specification fields: {', '.join(unknown)}")

    merged = _load_base_specs()
    for key, value in values.items():
        merged[key] = _finite_number(value, key)
    TargetSpecs.from_mapping(merged)

    positive = (
        "data_rate_bps", "ui_seconds", "nyquist_hz", "max_power_mw",
        "max_area_mm2", "max_input_noise_vrms", "min_eye_width_ui",
        "min_eye_height_v", "nominal_vdd", "output_load_farad",
    )
    for key in positive:
        if merged[key] <= 0:
            raise ValueError(f"{key} must be greater than zero")
    if merged["min_peaking_db"] > merged["max_peaking_db"]:
        raise ValueError("min_peaking_db cannot exceed max_peaking_db")
    if not merged["min_peaking_db"] <= merged["target_peaking_db"] <= merged["max_peaking_db"]:
        raise ValueError("target_peaking_db must lie within the peaking range")
    if merged["min_peak_freq_hz"] > merged["max_peak_freq_hz"]:
        raise ValueError("min_peak_freq_hz cannot exceed max_peak_freq_hz")
    return merged


def _unit_value(number: str, unit: str, quantity: str) -> float:
    value = float(number)
    unit = unit.lower().replace("μ", "u")
    scales = {
        "hz": 1.0, "khz": 1e3, "mhz": 1e6, "ghz": 1e9,
        "bps": 1.0, "kbps": 1e3, "mbps": 1e6, "gbps": 1e9,
        "v": 1.0, "vrms": 1.0, "mv": 1e-3, "mvrms": 1e-3,
        "uv": 1e-6, "uvrms": 1e-6,
        "w": 1.0, "mw": 1e-3, "uw": 1e-6,
        "db": 1.0, "ui": 1.0,
    }
    if unit not in scales:
        raise ValueError(f"Unsupported unit {unit} for {quantity}")
    return value * scales[unit]


def _find_number(text: str, labels: Iterable[str], units: Iterable[str]) -> Optional[float]:
    label_pattern = "(?:" + "|".join(labels) + ")"
    unit_pattern = "(?:" + "|".join(units) + ")"
    pattern = rf"{label_pattern}[^\d<>-]{{0,18}}(-?\d+(?:\.\d+)?)\s*({unit_pattern})\b"
    match = re.search(pattern, text, flags=re.IGNORECASE)
    if not match:
        return None
    return _unit_value(match.group(1), match.group(2), "natural-language request")


def _find_number_before(text: str, labels: Iterable[str], units: Iterable[str]) -> Optional[float]:
    """Find phrases such as `5 dB peaking`, where the value comes first."""
    label_pattern = "(?:" + "|".join(labels) + ")"
    unit_pattern = "(?:" + "|".join(units) + ")"
    pattern = rf"(-?\d+(?:\.\d+)?)\s*({unit_pattern})\s*(?:of|for)?\s*{label_pattern}\b"
    match = re.search(pattern, text, flags=re.IGNORECASE)
    if not match:
        return None
    return _unit_value(match.group(1), match.group(2), "natural-language request")


def _find_range(text: str, labels: Iterable[str], units: Iterable[str]) -> Optional[Tuple[float, float]]:
    label_pattern = "(?:" + "|".join(labels) + ")"
    unit_pattern = "(?:" + "|".join(units) + ")"
    pattern = rf"{label_pattern}[^\d<>-]{{0,18}}(-?\d+(?:\.\d+)?)\s*({unit_pattern})\s*(?:to|[-–])\s*(-?\d+(?:\.\d+)?)\s*({unit_pattern})?\b"
    match = re.search(pattern, text, flags=re.IGNORECASE)
    if not match:
        return None
    second_unit = match.group(4) or match.group(2)
    return (
        _unit_value(match.group(1), match.group(2), "natural-language request"),
        _unit_value(match.group(3), second_unit, "natural-language request"),
    )


def _offline_interpret(text: str, base: Dict[str, float]) -> Tuple[Dict[str, float], str, List[str]]:
    """Interpret common design language without network access.

    This is intentionally narrow. Unknown requests are reported instead of
    being guessed, which is safer for an analog design flow.
    """
    lowered = text.lower()
    overrides: Dict[str, float] = {}
    notes: List[str] = []

    data_rate = _find_number(lowered, (r"data\s*rate", r"bit\s*rate", r"speed"),
                             ("bps", "kbps", "mbps", "gbps"))
    explicit_nyquist = bool(re.search(r"nyquist|nyquist\s*frequency", lowered))
    nyquist = _find_number(lowered, (r"nyquist(?:\s*frequency)?",),
                           ("hz", "khz", "mhz", "ghz"))
    if data_rate is not None:
        overrides["data_rate_bps"] = data_rate
        overrides["ui_seconds"] = 1.0 / data_rate
        if not explicit_nyquist:
            overrides["nyquist_hz"] = data_rate / 2.0
            notes.append("Nyquist frequency was derived as half the data rate.")
    if nyquist is not None:
        overrides["nyquist_hz"] = nyquist

    peaking_range = _find_range(lowered, (r"peaking", r"boost", r"hf\s*boost"), ("db",))
    peaking = _find_number(lowered, (r"peaking", r"boost", r"hf\s*boost"), ("db",))
    if peaking is None:
        peaking = _find_number_before(lowered, (r"peaking", r"boost", r"hf\s*boost"), ("db",))
    if peaking_range is not None:
        low, high = sorted(peaking_range)
        overrides.update(min_peaking_db=low, max_peaking_db=high,
                         target_peaking_db=(low + high) / 2.0)
    elif peaking is not None:
        overrides["target_peaking_db"] = peaking
        notes.append("A single peaking value sets the target; the allowed 3-12 dB range remains active.")

    peak_frequency = _find_number(
        lowered,
        (r"peak(?:ing)?\s*(?:frequency|freq)", r"peaking\s+at", r"center(?:ed)?\s+(?:at|near)"),
        ("hz", "khz", "mhz", "ghz"),
    )
    if peak_frequency is not None:
        span = max(0.05 * peak_frequency, 25e6)
        overrides["min_peak_freq_hz"] = max(1.0e6, peak_frequency - span)
        overrides["max_peak_freq_hz"] = peak_frequency + span
        notes.append("The requested peak frequency was converted to a narrow acceptance band.")

    power = _find_number(lowered, (r"power", r"dissipation"), ("w", "mw", "uw"))
    if power is not None:
        overrides["max_power_mw"] = power * 1e3
    area = _find_number(lowered, (r"area",), ("mm2", "mm²"))
    if area is not None:
        overrides["max_area_mm2"] = area

    noise = _find_number(lowered, (r"noise", r"input[- ]?referred\s+noise"), ("vrms", "mvrms", "uvrms", "v", "mv", "uv"))
    if noise is not None:
        overrides["max_input_noise_vrms"] = noise
    hd3 = _find_number(lowered, (r"hd3", r"linearity", r"distortion"), ("db",))
    if hd3 is not None:
        overrides["max_hd3_db"] = hd3
    eye_width = _find_number(lowered, (r"eye\s*(?:width|opening)\s*(?:horizontal)?",), ("ui",))
    if eye_width is not None:
        overrides["min_eye_width_ui"] = eye_width
    eye_height = _find_number(lowered, (r"eye\s*(?:height|opening)\s*(?:vertical)?",), ("v", "mv", "uv"))
    if eye_height is not None:
        overrides["min_eye_height_v"] = eye_height

    if not overrides:
        notes.append("No supported numeric specification was found. Try naming a value with its unit, such as 5 dB or 8 mW.")
    merged = dict(base)
    merged.update(overrides)
    return _validate_specs(merged), "offline parser", notes


LLM_SYSTEM_PROMPT = """You are a careful analog-circuit specification parser.
Return JSON only with this exact shape:
{"spec_overrides": {"field": number}, "intent": "short text", "explanation": "short text"}
Allowed fields are:
data_rate_bps, ui_seconds, nyquist_hz, min_peaking_db, target_peaking_db,
max_peaking_db, min_peak_freq_hz, max_peak_freq_hz, target_gain_at_nyquist_db,
max_power_mw, max_area_mm2, max_hd3_db, max_input_noise_vrms,
min_eye_width_ui, min_eye_height_v, nominal_vdd, output_load_farad.
Use SI units except max_power_mw, max_area_mm2, and min_eye_width_ui.
Only include fields explicitly requested or directly derived from them.
Never invent a circuit result, pass/fail result, or device parameter.
"""


def _call_llm(text: str, base: Dict[str, float]) -> Tuple[Dict[str, float], str, List[str]]:
    api_key = os.environ.get("LLM_API_KEY") or os.environ.get("OPENAI_API_KEY")
    if not api_key:
        return _offline_interpret(text, base)
    endpoint = os.environ.get("LLM_API_URL", "https://api.openai.com/v1/chat/completions")
    model = os.environ.get("LLM_MODEL", "gpt-4o-mini")
    payload = {
        "model": model,
        "temperature": 0,
        "response_format": {"type": "json_object"},
        "messages": [
            {"role": "system", "content": LLM_SYSTEM_PROMPT},
            {"role": "user", "content": json.dumps({"base_specs": base, "request": text})},
        ],
    }
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=45) as response:
            body = json.loads(response.read().decode("utf-8"))
        content = body["choices"][0]["message"]["content"]
        parsed = json.loads(content)
        overrides = parsed.get("spec_overrides", {})
        if not isinstance(overrides, dict):
            raise ValueError("LLM returned a non-object spec_overrides")
        merged = dict(base)
        for key, value in overrides.items():
            if key not in ALLOWED_FIELDS:
                raise ValueError(f"LLM proposed unsupported field {key}")
            merged[key] = _finite_number(value, key)
        return _validate_specs(merged), "LLM API", [str(parsed.get("explanation", ""))]
    except (OSError, KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        offline_specs, mode, notes = _offline_interpret(text, base)
        notes.insert(0, f"LLM request failed safely ({exc}); deterministic parser used instead.")
        return offline_specs, mode, notes


def interpret_request(text: str, offline: bool = False,
                      base_path: Optional[Path] = None) -> Dict[str, Any]:
    base = _load_base_specs(base_path)
    if offline:
        specs, mode, notes = _offline_interpret(text, base)
    else:
        specs, mode, notes = _call_llm(text, base)
    changes = {
        key: {"old": base[key], "new": specs[key]}
        for key in specs if specs[key] != base[key]
    }
    return {
        "source_text": text,
        "interpretation_mode": mode,
        "intent": "Design specification update",
        "changes": changes,
        "specs": specs,
        "notes": [note for note in notes if note],
        "simulator_is_authoritative": True,
    }


def _write_request(result: Dict[str, Any]) -> Path:
    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    latest = RESULTS_DIR / "latest_request.json"
    latest.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    (RESULTS_DIR / f"request_{stamp}.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8"
    )
    specs_path = RESULTS_DIR / "latest_specs.json"
    specs_path.write_text(json.dumps(result["specs"], indent=2) + "\n", encoding="utf-8")
    return specs_path


def explain_saved_result(path: Path) -> str:
    """Create a plain-language explanation from measured JSON only."""
    data = json.loads(path.read_text(encoding="utf-8"))
    # Different historical runs used either ``nominal`` or ``nominal_metrics``.
    # Keep the reader tolerant, but never manufacture missing measurements.
    nominal = data.get("nominal_metrics") or data.get("nominal") or data
    pvt = data.get("pvt_passed", "not reported")
    if isinstance(pvt, int):
        total = data.get("pvt_corners")
        if total is None and isinstance(data.get("pvt_metrics"), list):
            total = len(data["pvt_metrics"])
        pvt = f"{pvt}/{total if total is not None else '?'}"
    request_text = None
    request_path = path.parent / "request.json"
    if request_path.exists():
        try:
            request_data = json.loads(request_path.read_text(encoding="utf-8"))
            request_text = request_data.get("source_text")
        except (OSError, TypeError, ValueError, json.JSONDecodeError):
            request_text = None
    def value(key: str, suffix: str = "") -> str:
        item = nominal.get(key)
        return "not measured" if item is None else f"{item}{suffix}"
    lines = [
        "Measured result summary",
        f"Source file: {path}",
        f"Algorithm: {data.get('algorithm', 'not reported')}",
        f"Validation scope: {data.get('pvt_mode', 'not reported')} mode, "
        f"{data.get('pvt_corners', 'unknown')} PVT corner(s)",
        f"PVT result: {pvt}",
        f"Peaking: {value('peaking_db', ' dB')}",
        f"Peak frequency: {value('peak_freq_hz', ' Hz')}",
        f"Gain at Nyquist: {value('gain_at_nyquist_db', ' dB')}",
        f"HD3: {value('hd3_db', ' dB')}",
        f"Input-referred noise: {value('input_referred_noise_vrms', ' V rms')}",
        f"Equalized eye: {value('equalized_eye_width_ui', ' UI')} wide, {value('equalized_eye_height_mv', ' mV')} high",
        f"Power: {value('power_mw', ' mW')}",
        f"Area: {value('area_mm2', ' mm^2')} ({nominal.get('area_basis', 'basis not reported')})",
        "The simulator and metric checker, not the language model, determine pass/fail.",
    ]
    if request_text:
        lines.insert(2, f"Request: {request_text}")
    if not nominal.get("full_metrics", False):
        lines.append("Warning: this file is not a full transient/HD3/noise validation result.")
    if nominal.get("physical_signoff") is False:
        lines.append("Warning: area is a pre-layout proxy; this is not physical signoff.")
    return "\n".join(lines)


def _latest_saved_result() -> Path:
    """Choose the latest archived wrapper result, falling back to the main file."""
    archived = sorted(WRAPPER_RUNS_DIR.glob("*/final_validation.json"),
                      key=lambda item: item.stat().st_mtime, reverse=True)
    if archived:
        return archived[0]
    return PROJECT_ROOT / "results" / "rl_optimization" / "final_validation.json"


def _optimizer_command(specs_path: Path, episodes: int, steps: int,
                       pvt_mode: str, pvt_corners: int) -> List[str]:
    return [
        sys.executable, str(PROJECT_ROOT / "src" / "run_rl_optimization.py"),
        "--specs-json", str(specs_path), "--episodes", str(episodes),
        "--steps", str(steps), "--validate-top-k", "1",
        "--pvt-mode", pvt_mode, "--pvt-corners", str(pvt_corners),
        "--pvt-workers", "2", "--seed", "7",
    ]


RUN_STATE: Dict[str, Any] = {"status": "idle", "lines": [], "returncode": None}
RUN_LOCK = threading.Lock()


def _run_optimizer(specs_path: Path, episodes: int, steps: int,
                   pvt_mode: str, pvt_corners: int,
                   request_result: Dict[str, Any]) -> None:
    command = _optimizer_command(specs_path, episodes, steps, pvt_mode, pvt_corners)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    run_dir = WRAPPER_RUNS_DIR / run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "request.json").write_text(
        json.dumps(request_result, indent=2) + "\n", encoding="utf-8"
    )
    (run_dir / "specs.json").write_text(
        json.dumps(request_result["specs"], indent=2) + "\n", encoding="utf-8"
    )
    started = time.time()
    with RUN_LOCK:
        RUN_STATE.update(status="running", lines=[], returncode=None,
                         command=" ".join(command), started=started,
                         result_path=None, run_dir=str(run_dir))
    try:
        process = subprocess.Popen(
            command, cwd=PROJECT_ROOT, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, bufsize=1,
        )
        assert process.stdout is not None
        for line in process.stdout:
            with RUN_LOCK:
                RUN_STATE["lines"] = (RUN_STATE["lines"] + [line.rstrip()])[-200:]
        returncode = process.wait()
        source_result = PROJECT_ROOT / "results" / "rl_optimization" / "final_validation.json"
        archived_result = run_dir / "final_validation.json"
        # Do not archive an old result when the optimizer failed before writing
        # a new validation file. This keeps the browser explanation auditable.
        result_is_new = source_result.exists() and source_result.stat().st_mtime >= started
        if returncode == 0 and result_is_new:
            shutil.copy2(source_result, archived_result)
            (run_dir / "run_manifest.json").write_text(
                json.dumps({
                    "request": request_result,
                    "command": command,
                    "returncode": returncode,
                    "started_epoch": started,
                    "finished_epoch": time.time(),
                    "archived_result": str(archived_result),
                }, indent=2) + "\n", encoding="utf-8"
            )
        with RUN_LOCK:
            RUN_STATE.update(status="complete" if returncode == 0 else "failed",
                             returncode=returncode, finished=time.time(),
                             result_path=str(archived_result) if archived_result.exists() else None)
    except Exception as exc:  # Keep the browser informed instead of crashing it.
        with RUN_LOCK:
            RUN_STATE.update(status="failed", returncode=-1,
                             lines=RUN_STATE["lines"] + [f"wrapper error: {exc}"])


def _clamp_int(value: Any, low: int, high: int, default: int) -> int:
    try:
        return max(low, min(high, int(value)))
    except (TypeError, ValueError):
        return default


def _html() -> str:
    return r'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Nebula Analog Design Assistant</title>
<style>
:root{color-scheme:dark;font-family:Inter,Segoe UI,Arial,sans-serif;background:#0b1220;color:#e8eef7}
body{margin:0;background:#0b1220}.wrap{max-width:1120px;margin:0 auto;padding:28px}
header{border-bottom:1px solid #263750;padding-bottom:22px;margin-bottom:22px}h1{margin:0 0 8px;font-size:32px;letter-spacing:0}p{color:#9fb0c6;line-height:1.5}
.eyebrow{color:#49d3c6;font-size:12px;font-weight:700;letter-spacing:1.4px;text-transform:uppercase}.grid{display:grid;grid-template-columns:1fr 1fr;gap:18px}
section{border:1px solid #2b3d58;background:#111c2e;border-radius:8px;padding:20px}label{display:block;color:#c3d1e4;font-size:13px;font-weight:600;margin:14px 0 7px}
textarea,input,select{width:100%;box-sizing:border-box;background:#0a1322;color:#edf4ff;border:1px solid #385071;border-radius:6px;padding:11px;font:inherit}textarea{min-height:132px;resize:vertical}
button{border:0;border-radius:6px;padding:11px 15px;font-weight:700;cursor:pointer;margin:12px 8px 0 0;background:#27c8bb;color:#07151a}button.secondary{background:#e3a84a;color:#171007}button.ghost{background:#253754;color:#d9e7f8}
pre{white-space:pre-wrap;word-break:break-word;background:#09111e;border:1px solid #263750;border-radius:6px;padding:14px;min-height:120px;color:#cfe2f7;line-height:1.45;overflow:auto}.status{color:#49d3c6;font-weight:700}.warning{color:#f2c36d}.full{grid-column:1/-1}.small{font-size:12px;color:#8ea3bc}.metrics{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}.metric{background:#0b1626;border-left:3px solid #49d3c6;padding:10px}.metric b{display:block;color:#fff;font-size:17px;margin-top:4px}
@media(max-width:760px){.grid{grid-template-columns:1fr}.full{grid-column:auto}.metrics{grid-template-columns:1fr 1fr}}
</style></head><body><main class="wrap">
<header><div class="eyebrow">Nebula · AI for Analog Circuit Design</div><h1>Specification-to-CTLE Assistant</h1><p>Describe the equalizer target in plain language. The wrapper validates the request, sends it to the existing PPO/Ngspice flow, and explains measured results. The simulator remains authoritative.</p></header>
<div class="grid">
<section><h2>1. Describe a target</h2><label for="request">Natural-language request</label><textarea id="request">Design a PCIe Gen2 equalizer with about 5 dB peaking centered near 2.1 GHz, power below 8 mW, noise below 1 mVrms, and eye height above 100 mV.</textarea><label><input id="offline" type="checkbox" style="width:auto"> Use deterministic offline parser</label><button onclick="interpret()">Interpret request</button><button class="ghost" onclick="loadExample()">Load example</button></section>
<section><h2>2. Review validated specs</h2><div id="mode" class="status">Waiting for request</div><pre id="specs">No request interpreted yet.</pre><div id="notes" class="small"></div><button class="secondary" onclick="runFlow()">Run quick PPO validation</button><button class="ghost" onclick="explain('latest')">Explain latest saved run</button><button class="ghost" onclick="explain('signoff')">Explain 45-corner signoff</button><p class="small">The first explanation uses the latest archived wrapper run. The second uses the preserved 45-corner evidence bundle when available.</p></section>
<section class="full"><h2>Run controls</h2><div class="grid"><div><label>Episodes (1–12)</label><input id="episodes" type="number" min="1" max="12" value="1"><label>Steps per episode (1–12)</label><input id="steps" type="number" min="1" max="12" value="1"></div><div><label>PVT mode</label><select id="pvtmode"><option value="screen">Screen: selected corners</option><option value="signoff">Signoff: full corners</option></select><label>PVT corners</label><input id="corners" type="number" min="1" max="45" value="1"><p class="small">Use 1–11 for a quick demo. Use 45 only for final validation.</p></div></div><div id="runstatus" class="status">Idle</div><pre id="log">No optimizer run started.</pre></section>
<section class="full"><h2>Measured result explanation</h2><pre id="explanation">Run or load a saved validation result to see a plain-language explanation.</pre></section>
</div></main><script>
let currentSpecs=null;
const $=id=>document.getElementById(id);
function loadExample(){ $('request').value='Design a PCIe Gen2 equalizer with 5 dB peaking centered near 2.1 GHz, power below 8 mW, noise below 1 mVrms, and eye height above 100 mV.'; }
async function interpret(){
  $('mode').textContent='Interpreting and validating...';
  const r=await fetch('/api/interpret',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:$('request').value,offline:$('offline').checked})});
  const d=await r.json(); if(!r.ok){$('mode').textContent='Error';$('specs').textContent=d.error;return;}
  currentSpecs=d.specs;$('mode').textContent=d.interpretation_mode;$('specs').textContent=JSON.stringify(d.specs,null,2);$('notes').textContent=d.notes.join(' ');
}
async function runFlow(){
  if(!currentSpecs){await interpret();} if(!currentSpecs)return;
  const payload={specs:currentSpecs,episodes:$('episodes').value,steps:$('steps').value,pvt_mode:$('pvtmode').value,pvt_corners:$('corners').value};
  const r=await fetch('/api/run',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});const d=await r.json();if(!r.ok){$('runstatus').textContent=d.error;return;} $('runstatus').textContent='Started';poll();
}
async function poll(){const r=await fetch('/api/status');const d=await r.json();$('runstatus').textContent=d.status+ (d.returncode===null?'':' · exit '+d.returncode);$('log').textContent=(d.lines||[]).join('\n');if(d.status==='running')setTimeout(poll,1200);}
async function explain(scope='latest'){const r=await fetch('/api/explain',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({scope})});const d=await r.json();$('explanation').textContent=d.text||d.error;}
</script></body></html>'''


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:
        return

    def _send(self, status: int, payload: Any, content_type: str = "application/json") -> None:
        body = payload if isinstance(payload, bytes) else (
            json.dumps(payload).encode("utf-8") if content_type == "application/json" else str(payload).encode("utf-8")
        )
        self.send_response(status)
        self.send_header("Content-Type", f"{content_type}; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _body(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        return json.loads(self.rfile.read(length).decode("utf-8")) if length else {}

    def do_GET(self) -> None:
        if self.path == "/":
            self._send(200, _html(), "text/html")
        elif self.path == "/api/status":
            with RUN_LOCK:
                self._send(200, dict(RUN_STATE))
        elif self.path == "/api/health":
            self._send(200, {"ok": True, "project": str(PROJECT_ROOT)})
        else:
            self._send(404, {"error": "Not found"})

    def do_POST(self) -> None:
        try:
            body = self._body()
            if self.path == "/api/interpret":
                text = str(body.get("text", "")).strip()
                if not text:
                    raise ValueError("Enter a natural-language request first")
                result = interpret_request(text, bool(body.get("offline", False)))
                _write_request(result)
                self._send(200, result)
                return
            if self.path == "/api/run":
                with RUN_LOCK:
                    if RUN_STATE.get("status") == "running":
                        self._send(409, {"error": "An optimizer run is already active"})
                        return
                specs = _validate_specs(dict(body.get("specs", {})))
                request = {"source_text": "web wrapper run", "specs": specs}
                specs_path = _write_request(request)
                episodes = _clamp_int(body.get("episodes"), 1, 12, 1)
                steps = _clamp_int(body.get("steps"), 1, 12, 1)
                mode = body.get("pvt_mode", "screen")
                if mode not in ("screen", "signoff"):
                    raise ValueError("pvt_mode must be screen or signoff")
                default_corners = 45 if mode == "signoff" else 1
                corners = _clamp_int(body.get("pvt_corners"), 1, 45, default_corners)
                threading.Thread(
                    target=_run_optimizer,
                    args=(specs_path, episodes, steps, mode, corners, request),
                    daemon=True,
                ).start()
                self._send(202, {"status": "started", "specs_path": str(specs_path)})
                return
            if self.path == "/api/explain":
                scope = str(body.get("scope", "latest"))
                if scope == "signoff":
                    requested = SIGNOFF_RESULT
                else:
                    requested = Path(str(body.get("path", ""))) if body.get("path") else Path(
                        RUN_STATE.get("result_path") or _latest_saved_result()
                    )
                if not requested.is_absolute():
                    requested = PROJECT_ROOT / requested
                requested = requested.resolve()
                if PROJECT_ROOT not in requested.parents or not requested.exists():
                    raise ValueError("Result path must be an existing file inside the project")
                self._send(200, {"text": explain_saved_result(requested), "path": str(requested)})
                return
            self._send(404, {"error": "Not found"})
        except Exception as exc:
            self._send(400, {"error": str(exc)})


def serve(port: int) -> None:
    server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    print(f"Nebula assistant running at http://127.0.0.1:{port}")
    print("Close with Ctrl+C. API keys are read only from environment variables.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped")
    finally:
        server.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Natural-language wrapper for the Nebula PPO analog optimizer")
    parser.add_argument("--text", help="Natural-language specification request")
    parser.add_argument("--offline", action="store_true", help="Use the deterministic parser even if an API key exists")
    parser.add_argument("--serve", action="store_true", help="Launch the local browser demo")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--explain", type=Path, help="Explain a saved final_validation.json")
    args = parser.parse_args()

    if args.serve:
        serve(args.port)
        return
    if args.explain:
        print(explain_saved_result(args.explain))
        return
    text = args.text or input("Describe the equalizer target: ").strip()
    result = interpret_request(text, args.offline)
    specs_path = _write_request(result)
    print(json.dumps(result, indent=2))
    print(f"\nValidated specs saved to: {specs_path}")
    print("No simulation was started. Review the specs before running PPO.")


if __name__ == "__main__":
    main()

"""Shared, apples-to-apples AC search scoring for demo comparisons.

The optimizer reward and the historical pre-RL scorer have changed over time.
This module deliberately ignores both reward columns and recomputes one common
score from measured AC fields so that a comparison cannot mix score systems.
The score is 100 for an ideal AC target and decreases for measured deviations.
It is a visualization metric, not a replacement for full validation.
"""
from __future__ import annotations

import math
from typing import Dict, Optional


DEFAULT_AC_TARGETS = {
    "min_peaking_db": 3.0,
    "target_peaking_db": 6.0,
    "max_peaking_db": 12.0,
    "min_peak_freq_hz": 1.25e9,
    "max_peak_freq_hz": 2.5e9,
    "target_gain_at_nyquist_db": 0.0,
    "max_power_mw": 15.0,
    "max_area_mm2": 0.05,
}


def _number(row: Dict[str, str], *keys: str) -> Optional[float]:
    for key in keys:
        try:
            value = float(row.get(key, ""))
            if math.isfinite(value):
                return value
        except (TypeError, ValueError):
            continue
    return None


def _boolean(row: Dict[str, str], *keys: str) -> bool:
    for key in keys:
        value = str(row.get(key, "")).strip().lower()
        if value:
            return value in {"1", "true", "yes", "y"}
    return False


def common_ac_quality_score(row: Dict[str, str], targets: Optional[Dict[str, float]] = None) -> float:
    """Compute one common AC-only quality score from measured row fields.

    The score starts at 100 and subtracts penalties. Missing or failed AC
    measurements receive -100. It never reads ``reward`` or ``rl_reward``.
    """
    spec = dict(DEFAULT_AC_TARGETS)
    if targets:
        spec.update(targets)
    simulation_ok = str(row.get("simulation_ok", "true")).strip().lower()
    if simulation_ok in {"0", "false", "no"}:
        return -100.0

    peaking = _number(row, "peaking_db")
    peak_freq = _number(row, "peak_freq_hz")
    if peak_freq is None:
        peak_freq_ghz = _number(row, "peak_freq_ghz")
        peak_freq = None if peak_freq_ghz is None else peak_freq_ghz * 1e9
    gain = _number(row, "gain_at_nyquist_db", "gain_nyquist_db")
    if peaking is None or peak_freq is None or gain is None or peak_freq <= 0:
        return -100.0

    score = 100.0
    score -= 2.0 * abs(peaking - spec["target_peaking_db"])
    if not spec["min_peaking_db"] <= peaking <= spec["max_peaking_db"]:
        score -= 25.0

    # Frequency is judged against the allowed band. A small center preference
    # makes two in-band candidates comparable without inventing a new spec.
    center = math.sqrt(spec["min_peak_freq_hz"] * spec["max_peak_freq_hz"])
    score -= 8.0 * abs(math.log10(peak_freq / center))
    if peak_freq < spec["min_peak_freq_hz"]:
        score -= 25.0 + 20.0 * math.log10(spec["min_peak_freq_hz"] / peak_freq)
    elif peak_freq > spec["max_peak_freq_hz"]:
        score -= 25.0 + 20.0 * math.log10(peak_freq / spec["max_peak_freq_hz"])
    if _boolean(row, "peak_at_sweep_boundary"):
        score -= 30.0

    score -= abs(gain - spec["target_gain_at_nyquist_db"])
    power = _number(row, "power_mw")
    if power is not None and power > spec["max_power_mw"]:
        score -= 5.0 * (power - spec["max_power_mw"])
    area = _number(row, "area_mm2")
    if area is not None and area > spec["max_area_mm2"]:
        score -= 500.0 * (area - spec["max_area_mm2"])
    return float(score)

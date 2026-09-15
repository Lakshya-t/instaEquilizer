"""
circuit_rl_env.py

Gymnasium-compatible analog circuit design environment for PCIe Gen2 Equalizer sizing.
Exposes CTLE + 1-Tap DFE circuit optimization as a continuous-control Markov Decision Process (MDP).
"""

from __future__ import annotations

import math
import os
import tempfile
from copy import deepcopy
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from fast_pvt_engine import (
    CTLEDesign,
    DesignMetrics,
    PVTCorner,
    TargetSpecs,
    evaluate_parallel_pvt,
    evaluate_single_corner,
    get_critical_corners_4,
    get_pvt_corners_45,
)


class CircuitOptimizationEnv:
    """
    Continuous-action RL environment for automated analog circuit sizing.
    Navigates the non-linear high-dimensional parameter space of a 5 Gbps PCIe CTLE + 1-tap DFE.
    """

    # Parameter bounds: carefully constrained to guarantee headroom and bandwidth
    PARAM_BOUNDS = {
        "rd_ohm": (200.0, 600.0),          # Load resistance (prevents RC choking & triode collapse)
        "rs_ohm": (100.0, 600.0),          # Degeneration resistance
        "cs_farad": (100e-15, 800e-15),     # Degeneration capacitance (targets 1.25-2.5 GHz peaking)
        "ibias_amp": (1.0e-3, 4.5e-3),      # Tail current (guarantees power < 15 mW)
        "w_meter": (15e-6, 60e-6),          # NMOS width
        "l_meter": (150e-9, 250e-9),        # NMOS length
        "dfe_tap": (0.00, 0.25),            # 1-tap DFE feedback voltage
    }

    def __init__(
        self,
        specs: Optional[TargetSpecs] = None,
        max_steps_per_episode: int = 20,
        work_dir: Optional[Path] = None,
    ):
        self.specs = specs or TargetSpecs()
        self.max_steps = max_steps_per_episode
        self.work_dir = work_dir or (Path(tempfile.gettempdir()) / "rl_circuit_env")
        self.work_dir.mkdir(parents=True, exist_ok=True)
        
        self.nominal_corner = PVTCorner("tt", self.specs.nominal_vdd, 27.0)
        
        # Action space: 7 continuous actions in [-1.0, 1.0] representing relative parameter updates
        self.action_dim = 7
        # Observation contains measured circuit state, current parameters,
        # and normalized target specifications.  This makes the policy
        # specification-conditioned instead of hard-coded to one PCIe target.
        self.obs_dim = 7 + 15 + 7 + 2
        
        self.current_step = 0
        self.current_design: Optional[CTLEDesign] = None
        self.current_metrics: Optional[DesignMetrics] = None
        self.best_design: Optional[CTLEDesign] = None
        self.best_reward: float = -1e9
        self.best_metrics: Optional[DesignMetrics] = None
        self.history: List[Dict[str, Any]] = []
        self._evaluation_cache: Dict[tuple, DesignMetrics] = {}
        self.simulation_calls = 0
        self.cache_hits = 0

    def _design_key(self, design: CTLEDesign) -> tuple:
        """Quantized key prevents repeated boundary candidates rerunning SPICE."""
        return (
            round(design.rd_ohm, 4), round(design.rs_ohm, 4),
            f"{design.cs_farad:.8e}", f"{design.ibias_amp:.8e}",
            f"{design.w_meter:.8e}", f"{design.l_meter:.8e}",
            round(design.dfe_tap, 6),
        )

    def _evaluate(self, design: CTLEDesign, trial_id: int) -> DesignMetrics:
        key = self._design_key(design)
        cached = self._evaluation_cache.get(key)
        if cached is not None:
            self.cache_hits += 1
            return deepcopy(cached)
        self.simulation_calls += 1
        metrics = evaluate_single_corner(
            design, self.specs, self.nominal_corner,
            self.work_dir / f"step_{self.current_step}", trial_id=trial_id,
        )
        self._evaluation_cache[key] = deepcopy(metrics)
        return metrics

    def evaluate_critical_ac(self, design: CTLEDesign, check_id: int,
                             max_workers: int = 4) -> Tuple[float, List[DesignMetrics], float]:
        """Evaluate one candidate on four critical AC-only corners.

        This is an optional middle fidelity level between nominal AC training
        and the expensive full 45-corner sign-off.  It gives PPO a real
        robustness signal without running transient, HD3, or noise tests for
        every action.
        """
        corners = get_critical_corners_4(self.specs)
        results, elapsed = evaluate_parallel_pvt(
            design, self.specs, corners,
            self.work_dir / "critical_ac" / f"check_{check_id:04d}",
            max_workers=min(max_workers, len(corners)),
            full_metrics=False,
            progress_label="AC-ROBUST",
        )
        rewards = [metric.reward for metric in results if metric.simulation_ok]
        if len(rewards) != len(corners):
            return -1.0e9, results, elapsed
        return float(np.mean(rewards)), results, elapsed

    def _target_features(self) -> List[float]:
        """Scale target specifications into stable policy inputs."""
        s = self.specs
        values = [
            s.data_rate_bps / 5.0e9, s.nyquist_hz / 2.5e9,
            s.min_peaking_db / 6.0, s.max_peaking_db / 12.0,
            s.min_peak_freq_hz / 1.25e9, s.max_peak_freq_hz / 2.5e9,
            s.target_gain_at_nyquist_db / 5.0, s.max_power_mw / 15.0,
            s.max_area_mm2 / 0.05, abs(s.max_hd3_db) / 30.0,
            s.max_input_noise_vrms / 1.5e-3,
            s.min_eye_width_ui / 0.4, s.min_eye_height_v / 0.1,
            s.nominal_vdd / 1.2, s.output_load_farad / 250e-15,
        ]
        return [float(np.clip(value, -4.0, 4.0)) for value in values]

    def _get_random_design(self) -> CTLEDesign:
        """Initialize design within realistic analog engineering bounds."""
        rd = np.random.uniform(*self.PARAM_BOUNDS["rd_ohm"])
        rs = np.random.uniform(*self.PARAM_BOUNDS["rs_ohm"])
        cs = 10 ** np.random.uniform(math.log10(self.PARAM_BOUNDS["cs_farad"][0]), math.log10(self.PARAM_BOUNDS["cs_farad"][1]))
        ibias = np.random.uniform(*self.PARAM_BOUNDS["ibias_amp"])
        w = np.random.uniform(*self.PARAM_BOUNDS["w_meter"])
        l = np.random.uniform(*self.PARAM_BOUNDS["l_meter"])
        dfe = np.random.uniform(*self.PARAM_BOUNDS["dfe_tap"])
        
        return CTLEDesign(
            rd_ohm=float(rd),
            rs_ohm=float(rs),
            cs_farad=float(cs),
            ibias_amp=float(ibias),
            w_meter=float(w),
            l_meter=float(l),
            dfe_tap=float(dfe),
        )

    def _normalize_param(self, val: float, key: str) -> float:
        low, high = self.PARAM_BOUNDS[key]
        if key == "cs_farad":
            # Log scale
            log_val = math.log10(max(1e-18, val))
            log_low = math.log10(low)
            log_high = math.log10(high)
            return float(2.0 * (log_val - log_low) / (log_high - log_low) - 1.0)
        return float(2.0 * (val - low) / (high - low) - 1.0)

    def _denormalize_param(self, norm_val: float, key: str) -> float:
        low, high = self.PARAM_BOUNDS[key]
        norm_val = np.clip(norm_val, -1.0, 1.0)
        if key == "cs_farad":
            log_low = math.log10(low)
            log_high = math.log10(high)
            log_val = log_low + 0.5 * (norm_val + 1.0) * (log_high - log_low)
            return float(10 ** log_val)
        return float(low + 0.5 * (norm_val + 1.0) * (high - low))

    def _build_observation(self) -> np.ndarray:
        """Construct normalized observation vector."""
        m = self.current_metrics
        d = self.current_design
        assert m is not None and d is not None

        # Normalized metrics
        # AC-only RL screening leaves transient metrics unavailable.  Missing
        # values are represented as neutral zero features, never as passes.
        norm_peaking = np.clip(((m.peaking_db or 0.0) - 6.0) / 6.0, -2.0, 2.0)
        norm_peak_freq = np.clip(((m.peak_freq_hz or 0.0) - 1.875e9) / 1.0e9, -2.0, 2.0)
        norm_gain_nyquist = np.clip((m.gain_at_nyquist_db or 0.0) / 5.0, -2.0, 2.0)
        norm_power = np.clip(((m.power_mw or 0.0) - 7.5) / 7.5, -1.0, 2.0)
        norm_eye_h = np.clip(((m.equalized_eye_height_mv or 0.0) - 100.0) / 100.0, -1.0, 3.0)
        norm_eye_w = np.clip(((m.equalized_eye_width_ui or 0.0) - 0.40) / 0.40, -1.0, 2.0)
        norm_vds = np.clip((m.vds_margin_v or 0.0) / 0.30, -1.0, 2.0)
        
        # Normalized parameter settings
        p_norm = [
            self._normalize_param(d.rd_ohm, "rd_ohm"),
            self._normalize_param(d.rs_ohm, "rs_ohm"),
            self._normalize_param(d.cs_farad, "cs_farad"),
            self._normalize_param(d.ibias_amp, "ibias_amp"),
            self._normalize_param(d.w_meter, "w_meter"),
            self._normalize_param(d.l_meter, "l_meter"),
            self._normalize_param(d.dfe_tap, "dfe_tap"),
        ]
        
        step_ratio = self.current_step / float(self.max_steps)
        passed_flag = 1.0 if m.pass_fail else 0.0

        obs = np.array([
            norm_peaking,
            norm_peak_freq,
            norm_gain_nyquist,
            norm_power,
            norm_eye_h,
            norm_eye_w,
            norm_vds,
            *self._target_features(),
            p_norm[0], p_norm[1], p_norm[2], p_norm[3], p_norm[4], p_norm[5], p_norm[6],
            step_ratio,
            passed_flag,
        ], dtype=np.float32)

        if obs.shape != (self.obs_dim,):
            raise RuntimeError(
                f"Observation dimension mismatch: built {obs.shape[0]}, expected {self.obs_dim}"
            )

        return obs

    def reset(self, initial_design: Optional[CTLEDesign] = None) -> Tuple[np.ndarray, Dict[str, Any]]:
        """Reset environment to a new candidate design."""
        self.current_step = 0
        self.current_design = initial_design or self._get_random_design()
        
        # Evaluate initial design on nominal corner
        self.current_metrics = self._evaluate(self.current_design, trial_id=0)
        
        if self.current_metrics.reward > self.best_reward:
            self.best_reward = self.current_metrics.reward
            self.best_design = self.current_design
            self.best_metrics = self.current_metrics

        obs = self._build_observation()
        info = {
            "design": asdict(self.current_design),
            "metrics": asdict(self.current_metrics),
            "step": self.current_step,
        }
        return obs, info

    def step(self, action: np.ndarray) -> Tuple[np.ndarray, float, bool, bool, Dict[str, Any]]:
        """
        Execute continuous action to modify circuit sizing.
        action: array of 7 values in [-1.0, 1.0].
        Relative perturbation: p_new = p_old * (1 + delta_scale * action)
        """
        self.current_step += 1
        action = np.clip(action, -1.0, 1.0)
        scale = 0.20  # Max +/- 20% adjustment per step
        
        d = self.current_design
        assert d is not None

        def update_val(current_val: float, act: float, key: str) -> float:
            low, high = self.PARAM_BOUNDS[key]
            if key == "cs_farad":
                # Multiplicative log update
                multiplier = 10 ** (act * 0.25)
                new_val = current_val * multiplier
            else:
                new_val = current_val * (1.0 + scale * act)
            return float(np.clip(new_val, low, high))

        new_rd = update_val(d.rd_ohm, action[0], "rd_ohm")
        new_rs = update_val(d.rs_ohm, action[1], "rs_ohm")
        new_cs = update_val(d.cs_farad, action[2], "cs_farad")
        new_ibias = update_val(d.ibias_amp, action[3], "ibias_amp")
        new_w = update_val(d.w_meter, action[4], "w_meter")
        new_l = update_val(d.l_meter, action[5], "l_meter")
        new_dfe = float(np.clip(d.dfe_tap + scale * action[6] * 0.10, *self.PARAM_BOUNDS["dfe_tap"]))

        self.current_design = CTLEDesign(
            rd_ohm=new_rd,
            rs_ohm=new_rs,
            cs_farad=new_cs,
            ibias_amp=new_ibias,
            w_meter=new_w,
            l_meter=new_l,
            dfe_tap=new_dfe,
        )

        # Fast screening evaluation on nominal corner
        step_dir = self.work_dir / f"step_{self.current_step}"
        self.current_metrics = self._evaluate(self.current_design, trial_id=self.current_step)

        reward = self.current_metrics.reward

        # Track global best
        if reward > self.best_reward:
            self.best_reward = reward
            self.best_design = self.current_design
            self.best_metrics = self.current_metrics

        # Terminate if all specs met with high confidence or max steps reached
        terminated = bool(self.current_metrics.pass_fail and self.current_metrics.reward >= 75.0)
        truncated = bool(self.current_step >= self.max_steps)

        obs = self._build_observation()
        info = {
            "design": asdict(self.current_design),
            "metrics": asdict(self.current_metrics),
            "step": self.current_step,
            "pass_fail": self.current_metrics.pass_fail,
            "best_reward": self.best_reward,
        }

        self.history.append(info)
        return obs, reward, terminated, truncated, info


if __name__ == "__main__":
    env = CircuitOptimizationEnv()
    obs, info = env.reset()
    print("Environment Reset:")
    print(f"Observation shape: {obs.shape}")
    print(f"Initial reward: {info['metrics']['reward']:.2f}")
    
    # Take 5 random steps
    for step_num in range(1, 6):
        random_action = np.random.uniform(-0.5, 0.5, size=(7,))
        obs, reward, terminated, truncated, info = env.step(random_action)
        print(f"Step {step_num}: Reward = {reward:.2f}, Eye Height = {info['metrics']['equalized_eye_height_mv']:.1f} mV, Eye Width = {info['metrics']['equalized_eye_width_ui']:.2f} UI, Pass = {info['pass_fail']}")

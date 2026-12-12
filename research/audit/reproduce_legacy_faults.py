"""Run isolated synthetic and analytical checks against the original source."""

import ast
from dataclasses import replace
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from textwrap import dedent
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from check_historical import must, original_file, reconcile


def historical_lines(source, start, end):
    return dedent("\n".join(source.splitlines()[start - 1:end]))


def check_legacy(engine, environment, scratch):
    source = original_file("source/src/run_rl_optimization.py").decode()
    report = {}

    retained = 1024
    bin_width = 9.81e6
    times = np.r_[0.0, 100e-9 + np.arange(retained) / (retained * bin_width)]
    signal = np.sin(2 * np.pi * 100e6 * times) + 0.1 * np.sin(2 * np.pi * 300e6 * times)
    frequencies = np.fft.rfftfreq(retained, times[2] - times[1])
    must(np.any(abs(frequencies - 100e6) <= 2e6), "Fixture omitted fundamental")
    must(not np.any(abs(frequencies - 300e6) <= 3e6), "Fixture had a third-harmonic bin")
    hd3 = engine._hd3_db(times, signal)
    must(hd3 < -600.0, "Legacy HD3 did not reproduce its missing-band false pass")
    report["A04"] = {"fixture_hd3_dbc": -20.0, "legacy_hd3_dbc": hd3,
                     "retained_samples": retained, "frequency_bin_spacing_hz": bin_width}

    noise_file = scratch / "synthetic_nan_noise.txt"
    noise_file.write_text("1e7 1e7 nan\n1e8 1e8 nan\n5e9 5e9 nan\n")
    legacy_noise = engine._integrated_noise(noise_file)
    must(legacy_noise == 0.0, "Legacy invalid-noise clamp did not reproduce")
    report["A05"] = {"fixture_noise_payload": "NaN", "legacy_noise_vrms": legacy_noise}

    specs = engine.TargetSpecs()
    invalid = engine.DesignMetrics(
        simulation_ok=True, full_metrics=True, peaking_db=6, peak_freq_hz=2e9,
        power_mw=-1, area_mm2=-1, hd3_db=float("-inf"), input_referred_noise_vrms=-1,
        equalized_eye_width_ui=float("inf"), equalized_eye_height_mv=float("inf"),
        vds_margin_v=-0.1,
    )
    must(engine._score(invalid, specs).pass_fail, "Legacy typed-metric false pass did not reproduce")
    must(not engine._score(replace(invalid, full_metrics=False), specs).pass_fail,
         "Legacy AC-only safeguard did not reproduce")
    must(not engine._score(replace(invalid, peak_at_sweep_boundary=True), specs).pass_fail,
         "Legacy boundary safeguard did not reproduce")
    report["A06"] = {"legacy_invalid_full_metrics_pass": True,
                     "legacy_ac_only_pass": False, "legacy_boundary_peak_pass": False}

    spoof = scratch / "libs.tech" / "ngspice" / "sky130.lib.spice"
    spoof.parent.mkdir(parents=True)
    spoof.write_bytes(original_file("source/models/sky130/sky130.lib.spice"))
    with patch.dict(engine.os.environ, {"SKY130_MODEL_FILE": str(spoof), "ALLOW_SIMPLIFIED_MODEL": "0"}):
        with patch.object(engine, "NGSPICE_EXE", "synthetic-no-process-started"):
            must(engine.require_simulator_and_pdk() == spoof, "Expected path-only PDK acceptance")
            design = engine.CTLEDesign(**json.loads(original_file(
                "docs/evidence/selected_design.json"))["selected_design"])
            corner = engine.PVTCorner("tt", 1.2, 27.0)
            both = engine.build_simulation_netlist(design, specs, corner, "both")
            ac = engine.build_simulation_netlist(design, specs, corner, "ac")
            changed_tap = replace(design, dfe_tap=0.25)
            identical_ac = ac == engine.build_simulation_netlist(changed_tap, specs, corner, "ac")
    report["A03"] = {"synthetic_educational_model_accepted_in_official_path": True,
                     "simulator_started": False}
    must("ac dec" in both and "PWL" in both and " AC 0.5" not in both,
         "Legacy combined deck excitation mismatch did not reproduce")
    report["A12"] = {"combined_deck_contains_ac_sweep": True,
                     "combined_deck_contains_ac_excitation": False}

    circuit_env = environment.CircuitOptimizationEnv(specs, work_dir=scratch / "env")
    different_key = circuit_env._design_key(design) != circuit_env._design_key(changed_tap)
    must(identical_ac and different_key, "Legacy irrelevant cache dimension did not reproduce")
    report["A18"] = {"ac_decks_equal": identical_ac, "legacy_cache_keys_differ": different_key}

    supplied = engine.TargetSpecs.from_mapping({"data_rate_bps": "malformed", "ui_seconds": -1})
    must(supplied.data_rate_bps == "malformed" and supplied.ui_seconds == -1,
         "Legacy spec accepted-invalid-input issue did not reproduce")
    report["A16"] = {"accepted_string_bitrate": True, "accepted_negative_ui": True}

    # Execute the exact assignments in the original reranker with explicit mock corner states.
    rank_source = historical_lines(source, 692, 694) + "\n" + historical_lines(source, 705, 706)
    rank_code = compile(rank_source, "<historical reranker lines 692–706>", "exec")
    mixed = [SimpleNamespace(simulation_ok=True, reward=99.0)] + [
        SimpleNamespace(simulation_ok=False, reward=-1e9) for _ in range(3)
    ]
    complete = [SimpleNamespace(simulation_ok=True, reward=80.0) for _ in range(4)]
    ranking = {}
    training_code = compile(historical_lines(source, 622, 623), "<historical training reward>", "exec")
    for name, outcomes in (("incomplete", mixed), ("complete", complete)):
        with patch.object(environment, "evaluate_parallel_pvt", return_value=(outcomes, 0.0)):
            robust_reward, actual_outcomes, _ = circuit_env.evaluate_critical_ac(design, 1)
        rank_scope = {"np": np, "corner_metrics": actual_outcomes, "nominal_score": 90.0}
        exec(rank_code, rank_scope)
        training_scope = {"robust_reward": robust_reward, "effective_reward": 90.0}
        exec(training_code, training_scope)
        ranking[name] = {"robust_reward": robust_reward, "legacy_rerank_score": rank_scope["selection"],
                         "legacy_effective_training_reward": training_scope["effective_reward"]}
    must(ranking["incomplete"]["robust_reward"] == -1e9
         and ranking["incomplete"]["legacy_rerank_score"] > ranking["complete"]["legacy_rerank_score"]
         and ranking["incomplete"]["legacy_effective_training_reward"] == 90.0,
         "Legacy failure filtering did not reproduce")
    report["A20"] = ranking

    tree = ast.parse(source)
    corner_selector = next(node for node in tree.body
                           if isinstance(node, ast.FunctionDef) and node.name == "_choose_corners")
    namespace = {"__name__": "legacy_fragment", "get_pvt_corners_45": engine.get_pvt_corners_45,
                 "get_pvt_corners_screen": engine.get_pvt_corners_screen}
    selector = "from __future__ import annotations\n" + ast.get_source_segment(source, corner_selector)
    exec(compile(selector, "<historical corner selector>", "exec"), namespace)
    single = namespace["_choose_corners"](specs, "signoff", 1)
    must(len(single) == 1, "Legacy signoff accepted truncation did not reproduce")
    report["A21"] = {"requested_mode": "signoff", "requested_corners": 1, "actual_corner_count": 1}

    imported = {alias.asname or alias.name for node in tree.body if isinstance(node, (ast.Import, ast.ImportFrom))
                for alias in node.names}
    must("shutil" not in imported, "Legacy archive unexpectedly imports shutil")
    archive_code = compile(historical_lines(source, 784, 786), "<historical archiver>", "exec")
    try:
        exec(archive_code, {"destination": scratch / "nonexistent_archive", "candidate_dir": scratch})
    except NameError as error:
        must(error.name == "shutil", "Unrelated legacy archive failure")
    else:
        raise ValueError("Legacy missing import did not reproduce")
    report["A24"] = {"legacy_archive_exception": "NameError: shutil"}

    history = reconcile()
    drop = history["balanced_assumption_resistor_drop_v"]
    must(drop > 1.26, "Legacy balanced headroom problem did not reproduce")
    report["A01"] = {"analytical_balanced_resistor_drop_v": drop,
                     "maximum_legacy_supply_v": 1.26, "minimum_forward_vds_assumed_v": 0.0}
    return report


def check_offline_limits(wrapper, scratch):
    config = scratch / "pcie_gen2.json"
    config.write_bytes(original_file("source/configs/pcie_gen2.json"))
    comparator = wrapper.interpret_request(
        "Use 5 dB peaking with power < 8 mW and noise < 1 mVrms",
        offline=True, base_path=config,
    )
    words = wrapper.interpret_request(
        "Use 5 dB peaking with power below 8 mW and noise below 1 mVrms",
        offline=True, base_path=config,
    )
    keys = ("target_peaking_db", "max_power_mw", "max_input_noise_vrms")
    result = {name: {key: output["specs"][key] for key in keys}
              for name, output in (("comparator", comparator), ("words", words))}
    must(result["comparator"] == dict(zip(keys, (5.0, 15.0, 0.0015)))
         and result["words"] == dict(zip(keys, (5.0, 8.0, 0.001))),
         "Legacy mixed comparator constraint defect did not reproduce")
    must(len(comparator["notes"]) == 1 and "peaking" in comparator["notes"][0].lower(),
         "Legacy parser unexpectedly warned about the omitted constraints")
    return result


def main():
    with TemporaryDirectory(prefix="insta-legacy-fixtures-") as location:
        scratch = Path(location)
        module_names = ("fast_pvt_engine", "circuit_rl_env", "llm_wrapper")
        for name in module_names:
            (scratch / f"{name}.py").write_bytes(original_file(f"source/src/{name}.py"))
        sys.path.insert(0, str(scratch))
        import circuit_rl_env
        import fast_pvt_engine
        import llm_wrapper

        report = check_legacy(fast_pvt_engine, circuit_rl_env, scratch)
        report["A36"] = check_offline_limits(llm_wrapper, scratch)
        print(json.dumps({"classification": "synthetic_and_analytical_legacy_fault_checks",
                          "results": dict(sorted(report.items()))}, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()

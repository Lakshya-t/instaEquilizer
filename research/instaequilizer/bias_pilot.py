"""Run one preregistered method in the two-corner OP/AC integration pilot."""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

from .bias_revision import REVISED
from .ctle import Design
from .demo import NGSPICE_SHA256
from .evaluator import Budget, Evaluator, Proposal
from .link import measure_capture
from .pdk import verify
from .proposals import SearchSpace, analytical_reference, sampled_proposals
from .search import Observation, SearchResult, bayesian_optimization, differential_evolution
from .spec import EvaluationSpec
from .spice import EvidenceError, sha256, source_identity, write_json

CONFIG_PATH = Path(__file__).resolve().parents[1] / "experiments" / "bias-screen-pilot.json"
METHODS = ("analytical", "random", "lhs", "de", "bo")


def verified_receiver(path: Path, expected_sha256: str, lock_sha256: str) -> dict:
    """Require both independently replayable v2 profiles and the same model pin."""
    if sha256(path) != expected_sha256:
        raise EvidenceError("linked receiver result digest mismatch")
    report = json.loads(path.read_text())
    if report.get("manual_design_version") != "v2":
        raise EvidenceError("the pilot requires the revised-bias linked receiver experiment")
    registration = json.loads((path.parent / "preregistration.json").read_text())
    if registration["pdk"]["lock_sha256"] != lock_sha256:
        raise EvidenceError("linked receiver used a different model lock")
    current = measure_capture(path.parent)
    archived_measurement = {key: value for key, value in report.items() if key != "scoring_source"}
    replayed_measurement = {key: value for key, value in current.items() if key != "scoring_source"}
    if replayed_measurement != archived_measurement:
        raise EvidenceError("linked receiver remeasurement differs from the recorded result")
    if (set(report["profiles"]) != {"lower-loss", "higher-loss"}
            or any(profile.get("receiver_status") != "valid" for profile in report["profiles"].values())):
        raise EvidenceError("both v2 linked receiver profiles must be valid")
    return {"result_sha256": expected_sha256, "experiment_id": report["experiment_id"],
            "manual_design_version": report["manual_design_version"]}


def search_method(evaluator: Evaluator, space: SearchSpace, config: dict) -> SearchResult:
    method = evaluator.method
    if method == "de":
        return differential_evolution(evaluator, space, **config["de"])
    if method == "bo":
        return bayesian_optimization(evaluator, space, **config["bo"])
    seed = evaluator.seed
    limit = evaluator.budget("search").requests
    if method == "analytical":
        proposals = (analytical_reference(space, seed, reference=REVISED),)
    elif method in {"lhs", "random"}:
        proposals = sampled_proposals(space, limit, seed, latin_hypercube=method == "lhs")
    else:
        raise ValueError(f"method is outside this pilot: {method}")
    observations = []
    for proposal in proposals:
        receipt = evaluator.submit(proposal, "search")
        observations.append(Observation(proposal, receipt))
        if receipt.assessment.status == "budget_rejected":
            break
    feasible = (obs for obs in observations if obs.receipt.assessment.status == "feasible")
    best = min(feasible, key=lambda item: item.receipt.assessment.rank(evaluator.spec), default=None)
    return SearchResult(tuple(observations), best)


def run(output: Path, method: str, executable: str, pdk_root: Path,
        receiver_report: Path, receiver_sha256: str) -> tuple[Path, dict]:
    from .ctle_adapter import CTLEAdapter

    config = json.loads(CONFIG_PATH.read_text())
    spec = EvaluationSpec.from_mapping(config["spec"])
    identity, _ = verify(pdk_root, "tt")
    lock_sha256 = identity["lock_sha256"]
    qualifying = verified_receiver(receiver_report, receiver_sha256, lock_sha256)
    directory = output.resolve() / f"{config['id']}-{method}-{uuid4().hex}"
    directory.mkdir(parents=True)
    write_json(directory / "registration.json", {
        "preregistered_config_sha256": sha256(CONFIG_PATH), "config": config, "method": method,
        "source": source_identity(), "ngspice_sha256": NGSPICE_SHA256,
        "pdk_lock_sha256": lock_sha256, "qualifying_receiver": qualifying,
    })
    cap = config["search_requests"][method]
    validation_cap = config["validation_requests"]
    cost = len(spec.analyses) * len(spec.corners)
    evaluator = Evaluator(
        directory / "ledger.jsonl", spec,
        {"training": Budget(0, 0), "search": Budget(cap, cost * cap),
         "validation": Budget(validation_cap, cost * validation_cap)},
        method=method, seed=config["seed"], pdk_sha256=lock_sha256, tool_sha256=NGSPICE_SHA256,
        authenticated_adapter=CTLEAdapter(directory / "runs", executable, pdk_root,
                                          pdk_sha256=lock_sha256, tool_sha256=NGSPICE_SHA256),
    )
    start = time.monotonic()
    space = SearchSpace(Design(**config["lower"]), Design(**config["upper"]))
    result = search_method(evaluator, space, config)
    validation = None
    if result.best:
        proposal = Proposal(
            result.best.proposal.design, "validation", evaluator.seed,
            parent_request=result.best.receipt.request, action=result.best.proposal.action,
        )
        validation = evaluator.submit(proposal, "validation")
    report = {
        "registration_sha256": sha256(directory / "registration.json"),
        "ledger_sha256": sha256(directory / "ledger.jsonl"), "method": method,
        "scope": config["scope"], "spec_status": "not_assessed",
        "search_status": "feasible_candidate_found" if result.best else "no_feasible_candidate_observed",
        "simulator_validation": asdict(validation) if validation else None,
        "search": asdict(result), "costs": evaluator.costs(),
        "elapsed_search_and_validation_seconds": time.monotonic() - start,
    }
    write_json(directory / "report.json", report)
    return directory, report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--method", choices=METHODS, required=True)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--pdk-root", type=Path, required=True)
    parser.add_argument("--receiver-report", type=Path, required=True)
    parser.add_argument("--receiver-sha256", required=True)
    parser.add_argument("--output", type=Path, default=Path("results/research"))
    opts = parser.parse_args()
    directory, result = run(opts.output, opts.method, opts.ngspice, opts.pdk_root,
                            opts.receiver_report, opts.receiver_sha256)
    print(json.dumps({"evidence": str(directory), "method": result["method"],
                      "search_status": result["search_status"], "costs": result["costs"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

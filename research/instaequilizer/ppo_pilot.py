"""Run one arm of the preregistered real CTLE PPO integration pilot."""

from __future__ import annotations

import argparse
import json
import time
from dataclasses import asdict
from pathlib import Path
from uuid import uuid4

from . import bias_pilot
from .ctle import Design
from .ctle_adapter import CTLEAdapter
from .demo import NGSPICE_SHA256
from .evaluator import Assessment, Budget, Evaluator, Proposal
from .pdk import verify
from .ppo import PPO, PPOConfig, RolloutStep
from .proposals import SearchSpace
from .search import Observation, SearchResult
from .spec import EvaluationSpec
from .spice import EvidenceError, resolve_executable, sha256, source_identity, write_json

CONFIG_PATH = Path(__file__).resolve().parents[1] / "experiments" / "ppo-bias-screen-pilot.json"
METHODS = ("ppo", "untrained")


def load_pilot(method: str) -> tuple[dict, dict, EvaluationSpec, SearchSpace, dict[str, Budget]]:
    if method not in METHODS:
        raise ValueError(f"method is outside this pilot: {method}")
    config = json.loads(CONFIG_PATH.read_text())
    if sha256(bias_pilot.CONFIG_PATH) != config["baseline_config_sha256"]:
        raise EvidenceError("the frozen conventional pilot configuration digest changed")
    baseline = json.loads(bias_pilot.CONFIG_PATH.read_text())
    spec = EvaluationSpec.from_mapping(baseline["spec"])
    if (config["reward_version"] != "feasible-worst-power-v1"
            or (spec.objective_metric, spec.objective_direction) != ("op_power_w", "minimize")):
        raise EvidenceError("the registered PPO reward requires minimization of worst-case OP power")
    if (config["validation_requests"] != baseline["validation_requests"]
            or any(config["search_requests"] != baseline["search_requests"][name]
                   for name in ("random", "lhs", "de", "bo"))):
        raise EvidenceError("PPO deployment budgets differ from the frozen conventional pilot")
    space = SearchSpace(Design(**baseline["lower"]), Design(**baseline["upper"]))
    cost = len(spec.analyses) * len(spec.corners)
    budgets = {phase: Budget(cap, cost * cap) for phase, cap in (
        ("training", config["training_requests"][method]),
        ("search", config["search_requests"]),
        ("validation", config["validation_requests"]),
    )}
    return config, baseline, spec, space, budgets


def training_reward(assessment: Assessment, power_scale_w: float) -> float:
    """Map the canonical evaluator's assessment to the frozen terminal reward."""
    if assessment.status == "feasible" and assessment.worst_objective is not None:
        return 1.0 + 1.0 / (1.0 + assessment.worst_objective / power_scale_w)
    if assessment.status == "infeasible":
        return 0.0
    if assessment.status == "invalid":
        return -1.0
    raise EvidenceError(f"unexpected PPO training assessment: {assessment.status}")


def save_checkpoint(directory: Path, label: str, policy: PPO) -> dict:
    filename = f"checkpoint-{label}.json"
    with (directory / filename).open("xb") as stream:
        stream.write(policy.checkpoint_bytes)
    return {"path": filename, "sha256": policy.checkpoint_sha256}


def run_policy(directory: Path, evaluator: Evaluator, space: SearchSpace, config: dict) -> dict:
    """Train at most one update, then sample frozen deployment and validate its best."""
    observation = tuple(config["observation"])
    policy = PPO(len(observation), len(space.coordinates), evaluator.seed, config=PPOConfig(**config["policy"]))
    initial = save_checkpoint(directory, "initial", policy)

    start, cpu_start = time.monotonic(), time.process_time()
    rollout = []
    records = []
    for _ in range(evaluator.budget("training").requests):
        sample = policy.sample(observation)
        receipt = evaluator.submit(policy.proposal(space, sample), "training")
        step = RolloutStep(sample, training_reward(receipt.assessment, config["power_scale_w"]),
                           observation, terminated=True)
        rollout.append(step)
        records.append({"request": receipt.request, "transition": asdict(step)})
    if rollout:
        policy.update(rollout)
    training_wall, training_cpu = time.monotonic() - start, time.process_time() - cpu_start
    deployment = save_checkpoint(directory, "deployment", policy)
    write_json(directory / "training.json", records)
    policy = PPO.from_checkpoint(policy.checkpoint_bytes, sampling_seed=config["deployment_seed"])

    start = time.monotonic()
    search = []
    for _ in range(evaluator.budget("search").requests):
        proposal = policy.proposal(space, policy.sample(observation))
        receipt = evaluator.submit(proposal, "search")
        if receipt.assessment.status == "budget_rejected":
            raise EvidenceError("search request exceeded the frozen PPO budget")
        search.append(Observation(proposal, receipt))
    feasible = (row for row in search if row.receipt.assessment.status == "feasible")
    best = min(feasible, key=lambda row: row.receipt.assessment.rank(evaluator.spec), default=None)
    validation = None
    if best is not None:
        proposal = Proposal(
            best.proposal.design, "validation", evaluator.seed, parent_request=best.receipt.request,
            checkpoint_sha256=best.proposal.checkpoint_sha256, action=best.proposal.action,
        )
        validation = evaluator.submit(proposal, "validation")
        if validation.assessment.status == "budget_rejected":
            raise EvidenceError("validation request exceeded the frozen PPO budget")

    return {
        "checkpoints": {"initial": initial, "deployment": deployment},
        "training_sha256": sha256(directory / "training.json"),
        "training_updates": int(bool(rollout)),
        "training_wall_seconds": training_wall,
        "training_caller_cpu_seconds": training_cpu,
        "elapsed_search_and_validation_seconds": time.monotonic() - start,
        "search_status": "feasible_candidate_found" if best else "no_feasible_candidate_observed",
        "search": asdict(SearchResult(tuple(search), best)),
        "simulator_validation": asdict(validation) if validation else None,
        "costs": evaluator.costs(),
    }


def run(output: Path, method: str, executable: str, pdk_root: Path,
        receiver_report: Path, receiver_sha256: str) -> tuple[Path, dict]:
    config, baseline, spec, space, budgets = load_pilot(method)
    executable = str(resolve_executable(executable))
    if sha256(Path(executable)) != NGSPICE_SHA256:
        raise EvidenceError("Ngspice binary digest differs from the authenticated pilot pin")
    identity, _ = verify(pdk_root, "tt")
    lock = identity["lock_sha256"]
    receiver = bias_pilot.verified_receiver(receiver_report, receiver_sha256, lock)

    directory = output.resolve() / f"{config['id']}-{method}-{uuid4().hex}"
    directory.mkdir(parents=True)
    write_json(directory / "registration.json", {
        "preregistered_config_sha256": sha256(CONFIG_PATH), "config": config,
        "baseline": baseline, "method": method, "source": source_identity(),
        "ngspice_sha256": NGSPICE_SHA256, "pdk_lock_sha256": lock,
        "qualifying_receiver": receiver,
    })
    evaluator = Evaluator(
        directory / "ledger.jsonl", spec, budgets, method=method, seed=baseline["seed"],
        pdk_sha256=lock, tool_sha256=NGSPICE_SHA256,
        authenticated_adapter=CTLEAdapter(directory / "runs", executable, pdk_root,
                                          pdk_sha256=lock, tool_sha256=NGSPICE_SHA256),
    )
    report = run_policy(directory, evaluator, space, config)
    report.update({
        "registration_sha256": sha256(directory / "registration.json"),
        "ledger_sha256": sha256(directory / "ledger.jsonl"), "method": method,
        "scope": config["scope"], "spec_status": "not_assessed",
    })
    write_json(directory / "report.json", report)
    return directory, report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--method", choices=METHODS, required=True)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--pdk-root", type=Path, required=True)
    parser.add_argument("--receiver-report", type=Path, required=True)
    parser.add_argument("--receiver-sha256", required=True)
    parser.add_argument("--output", type=Path, default=Path("results/ppo-pilot"))
    args = parser.parse_args()
    directory, report = run(args.output, args.method, args.ngspice, args.pdk_root,
                            args.receiver_report, args.receiver_sha256)
    print(json.dumps({"evidence": str(directory), "method": report["method"],
                      "search_status": report["search_status"], "costs": report["costs"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

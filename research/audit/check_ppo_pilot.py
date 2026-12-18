"""Reconcile real PPO pilot evidence and replay both policy streams."""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from dataclasses import asdict
from pathlib import Path

from research.instaequilizer.ctle import Corner
from research.instaequilizer.evaluator import AnalysisOutcome, Proposal, assess, physical_key
from research.instaequilizer.ppo import PPO, PPOConfig, RolloutStep
from research.instaequilizer.ppo_pilot import CONFIG_PATH, METHODS, load_pilot
from research.instaequilizer.spec import EvaluationSpec

from .check_bias_pilot import _json, review_ledger
from .check_new_evidence import require, sha


def _json_equal(a, b):
    return json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(b, sort_keys=True, allow_nan=False)


def replay_policy(directory: Path, report: dict, rows: list[dict]) -> dict:
    """Use the ledger measurements to replay rewards, updates, actions and selection."""
    method = report["method"]
    config, baseline, spec, space, budgets = load_pilot(method)
    spec = EvaluationSpec.from_mapping(spec.as_mapping())
    header, *events = rows
    require(header["seed"] == baseline["seed"] and header["method"] == method
            and header["spec"] == spec.as_mapping()
            and header["budgets"] == {phase: asdict(budget) for phase, budget in budgets.items()},
            "ledger header differs from the frozen screen and budget")
    requests = [row for row in events if row["event"] == "request"]
    require([row["request"] for row in requests] == list(range(1, len(requests) + 1)),
            "request numbers must be unique and contiguous")
    training_count, search_count = (budgets[phase].requests for phase in ("training", "search"))
    prefix = ["training"] * training_count + ["search"] * search_count
    require([row["phase"] for row in requests] in [prefix, prefix + ["validation"]],
            "request phase order or budget mismatch")
    completions = defaultdict(list)
    outcomes = defaultdict(list)
    for row in events:
        if row["event"] in ("assessment", "cache_hit"):
            completions[row["request"]].append(row)
        elif row["event"] == "analysis_result":
            data = row["outcome"].copy()
            data["corner"] = Corner(**data["corner"])
            outcomes[row["request"]].append(AnalysisOutcome(**data))
    require(set(completions) == set(range(1, len(requests) + 1))
            and all(len(value) == 1 for value in completions.values()), "incomplete or duplicated outcomes")
    receipts = {}
    for number, request in enumerate(requests, 1):
        status = completions[number][0]
        phase = request["phase"]
        require(status["phase"] == phase, "assessment phase differs from its request")
        prior = status.get("cached_request")
        if prior is not None:
            require(phase != "validation" and type(prior) is int and 0 < prior < number
                    and requests[prior - 1]["phase"] == phase
                    and receipts[prior]["physical_key"] == request["physical_key"]
                    and not outcomes[number], "invalid cache lineage")
            expected = receipts[prior]["assessment"]
            require(expected["status"] in {"feasible", "infeasible"}, "cache used an invalid assessment")
        else:
            expected = asdict(assess(spec, outcomes[number]))
        require(_json_equal(status["assessment"], expected), "ledger assessment differs from scored cases")
        receipts[number] = {"request": number, "physical_key": request["physical_key"],
                            "assessment": status["assessment"], "cached_request": prior}

    def check_proposal(request, proposal):
        require(_json_equal(request["proposal"], asdict(proposal)), "policy proposal did not replay")
        calculated = physical_key(proposal.design, spec, header["pdk_sha256"], header["tool_sha256"])
        require(request["physical_key"] == calculated, "physical design key did not replay")

    def check_checkpoint(label, policy):
        filename = f"checkpoint-{label}.json"
        file = directory / filename
        require(report["checkpoints"][label] == {"path": filename, "sha256": sha(file)}
                and file.read_bytes() == policy.checkpoint_bytes, f"{label} checkpoint did not replay")

    observation = tuple(config["observation"])
    policy = PPO(len(observation), len(space.coordinates), baseline["seed"], config=PPOConfig(**config["policy"]))
    check_checkpoint("initial", policy)
    transitions = []
    for request in requests[:training_count]:
        number = request["request"]
        sample = policy.sample(observation)
        check_proposal(request, policy.proposal(space, sample))
        assessment = receipts[number]["assessment"]
        reward = {"infeasible": 0.0, "invalid": -1.0}.get(assessment["status"])
        if assessment["status"] == "feasible":
            reward = 1.0 + 1.0 / (1.0 + assessment["worst_objective"] / config["power_scale_w"])
        require(reward is not None, "unexpected training outcome")
        transitions.append(RolloutStep(sample, reward, observation, terminated=True))
    records = [{"request": request["request"], "transition": asdict(step)}
               for request, step in zip(requests[:training_count], transitions, strict=True)]
    training = directory / "training.json"
    require(report["training_sha256"] == sha(training) and _json_equal(_json(training), records)
            and report["training_updates"] == int(bool(transitions)), "training transitions did not replay")
    if transitions:
        policy.update(transitions)
    check_checkpoint("deployment", policy)
    policy = PPO.from_checkpoint(policy.checkpoint_bytes, sampling_seed=config["deployment_seed"])

    observations = []
    for request in requests[training_count:training_count + search_count]:
        proposal = policy.proposal(space, policy.sample(observation))
        check_proposal(request, proposal)
        observations.append({"proposal": request["proposal"], "receipt": receipts[request["request"]]})
    selected = min((row for row in observations if row["receipt"]["assessment"]["status"] == "feasible"),
                   key=lambda row: row["receipt"]["assessment"]["worst_objective"], default=None)
    require(_json_equal(report["search"], {"observations": observations, "best": selected}), "search report did not replay")
    require(report["search_status"] == ("feasible_candidate_found" if selected else "no_feasible_candidate_observed")
            and bool(selected) == (len(requests) == len(prefix) + 1), "incorrect winner or validation presence")
    if selected:
        chosen = selected["proposal"]
        design = space.decode(tuple(chosen["action"]))
        validation = Proposal(design, "validation", baseline["seed"], parent_request=selected["receipt"]["request"],
                              checkpoint_sha256=chosen["checkpoint_sha256"], action=tuple(chosen["action"]))
        check_proposal(requests[-1], validation)
        require(_json_equal(report["simulator_validation"], receipts[requests[-1]["request"]]), "incorrect validation receipt")
    else:
        require(report["simulator_validation"] is None, "validation reported without a feasible selection")
    return {"initial": report["checkpoints"]["initial"]["sha256"],
            "deployment": report["checkpoints"]["deployment"]["sha256"], "deployment_seed": config["deployment_seed"]}


def review(directory: Path) -> dict:
    registration, report = (_json(directory / name) for name in ("registration.json", "report.json"))
    method = report["method"]
    config, baseline, _, _, budgets = load_pilot(method)
    ledger = directory / "ledger.jsonl"
    require(registration["config"] == config and registration["baseline"] == baseline
            and registration["method"] == method
            and registration["preregistered_config_sha256"] == sha(CONFIG_PATH)
            and report["registration_sha256"] == sha(directory / "registration.json")
            and report["ledger_sha256"] == sha(ledger) and report["scope"] == config["scope"]
            and report["spec_status"] == "not_assessed", "preregistration or artifact digest mismatch")
    header, *events = [json.loads(line) for line in ledger.read_text().splitlines()]
    require(header["mode"] == "authenticated" and header["pdk_sha256"] == registration["pdk_lock_sha256"]
            and header["tool_sha256"] == registration["ngspice_sha256"], "ledger provenance differs from registration")
    measurements = review_ledger(directory, registration, report, baseline,
                                 {phase: budget.requests for phase, budget in budgets.items()})
    checkpoints = replay_policy(directory, report, [header, *events])
    return {**measurements, "checkpoints": checkpoints, "source": registration["source"],
            "qualifying_receiver": registration["qualifying_receiver"]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, nargs="+")
    args = parser.parse_args()
    results = [review(directory) for directory in args.directory]
    methods = {result["method"] for result in results}
    require(len(results) == len(methods), "more than one result for the same method")
    complete = methods == set(METHODS)
    if complete:
        a, b = results
        require(a["source"] == b["source"] and a["qualifying_receiver"] == b["qualifying_receiver"]
                and a["checkpoints"]["initial"] == b["checkpoints"]["initial"]
                and a["checkpoints"]["deployment_seed"] == b["checkpoints"]["deployment_seed"],
                "the two audited arms have different paired starting conditions")
    print(json.dumps({"complete_method_set": complete, "methods": results}, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()

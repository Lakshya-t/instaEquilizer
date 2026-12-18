"""Independent PPO math checks and a budgeted synthetic learning fixture."""

import hashlib
import json
import math
import tempfile
import unittest
from dataclasses import asdict, replace
from pathlib import Path
from statistics import NormalDist

import numpy as np

from research.instaequilizer.ctle import REFERENCE, Corner
from research.instaequilizer.evaluator import AnalysisOutcome, Budget, Evaluator
from research.instaequilizer.ppo import PPO, PPOConfig, RolloutStep, clipped_surrogate, generalized_advantage, squashed_log_prob
from research.instaequilizer.proposals import SearchSpace
from research.instaequilizer.spec import EvaluationSpec


def known_transition(policy, context):
    sample = policy.sample((context,))
    target = {-1: 0.25, 1: 0.75}[context]
    target_latent = math.atanh(2 * target - 1)
    action_latent = math.atanh(2 * sample.point[0] - 1)
    return RolloutStep(sample, 1 - (action_latent - target_latent) ** 2, (context,), terminated=True)


class PPOMathTests(unittest.TestCase):
    def test_squashed_density_matches_change_of_variables_and_integrates(self):
        latent = np.array([[0.0, -0.75], [1.25, -2.0]])
        mean = np.array([[0.25, -0.4], [0.1, -0.65]])
        sigma = 0.8
        expected = [
            sum(math.log(NormalDist(m, sigma).pdf(z) * 2 / (1 - math.tanh(z) ** 2))
                for z, m in zip(latent_row, mean_row, strict=True))
            for latent_row, mean_row in zip(latent, mean, strict=True)
        ]
        np.testing.assert_allclose(squashed_log_prob(latent, mean, sigma), expected, rtol=1e-13)

        # Integrate p(u) over a midpoint grid in action space, independent of the Jacobian code.
        u = (np.arange(20_000) + 0.5) / 20_000
        inverse = np.arctanh(2 * u - 1)[:, None]
        density = np.exp(squashed_log_prob(inverse, np.full_like(inverse, 0.2), 0.5))
        self.assertAlmostEqual(float(density.mean()), 1.0, places=7)

    def test_log_density_stays_finite_when_tanh_rounds_to_endpoint(self):
        latent = np.array([100.0, -100.0])
        self.assertEqual(np.tanh(latent).tolist(), [1.0, -1.0])
        gaussian_log = -math.log(2 * math.pi)  # Each latent is at its Gaussian mean.
        expected = gaussian_log - 2 * (math.log(2) - 200)
        self.assertAlmostEqual(float(squashed_log_prob(latent, latent, 1.0)), expected, places=12)

    def test_gae_bootstraps_cutoffs_stops_traces_and_ignores_terminal_value(self):
        # Row 1 is a time limit. Row 3 genuinely terminates at a time limit.
        # Row 4 ends the batch while its underlying episode still continues.
        advantages, targets = generalized_advantage(
            [1, 2, 3, 4, 5], [2, 3, 7, 8, 9], [3, 6, 8, 99, 10],
            [False, False, False, True, False], [False, True, False, True, False],
            discount=0.5, trace_decay=0.4,
        )
        # Hand calculations: residuals [0.5, 2, 0, -4, 1].
        # Only rows 0 and 2 add 0.2 times the next residual/advantage.
        np.testing.assert_allclose(advantages, [0.9, 2, -0.8, -4, 1], atol=1e-14)
        np.testing.assert_allclose(targets, [2.9, 5, 6.2, 4, 10], atol=1e-14)

    def test_clipping_signs_and_log_ratio_gradient_match_finite_difference(self):
        ratios = np.array([0.7, 1.0, 1.3, 0.7, 1.0, 1.3, 1.0])
        advantages = np.array([2.0, 2.0, 2.0, -3.0, -3.0, -3.0, 0.0])
        log_ratios = np.log(ratios)
        objective, gradient = clipped_surrogate(log_ratios, advantages, 0.2)
        self.assertAlmostEqual(objective, (1.4 + 2 + 2.4 - 2.4 - 3 - 3.9) / 7)
        np.testing.assert_allclose(gradient, np.array([1.4, 2, 0, 0, -3, -3.9, 0]) / 7)
        delta = 1e-6
        for index, axis in enumerate(np.eye(ratios.size)):
            above = clipped_surrogate(log_ratios + axis * delta, advantages, 0.2)[0]
            below = clipped_surrogate(log_ratios - axis * delta, advantages, 0.2)[0]
            self.assertAlmostEqual(gradient[index], (above - below) / (2 * delta), places=9)

    def test_actor_parameter_update_matches_independent_finite_difference(self):
        config = PPOConfig(stddev=0.7, actor_rate=0.13, epochs=2)
        policy = PPO(2, 2, seed=71, config=config)
        observations = [(-1.0, 0.4), (0.2, 1.0), (0.7, -1.0), (1.0, 0.5)]
        rewards = [1.2, -0.3, 0.75, -0.6]
        rollout = [RolloutStep(policy.sample(obs), reward, obs, terminated=True)
                   for obs, reward in zip(observations, rewards, strict=True)]
        latent = np.array([step.sample.latent for step in rollout])
        features = np.column_stack([np.ones(len(rollout)), observations])

        def independent_objective(actor):
            # The Jacobian is fixed for each logged action and cancels out of the ratio.
            log_ratios = (((latent ** 2) - ((latent - features @ actor) ** 2))
                          .sum(axis=1)) / (2 * config.stddev ** 2)
            ratios = np.exp(log_ratios)
            return float(np.minimum(ratios * rewards,
                                    np.clip(ratios, 1 - config.clip, 1 + config.clip) * rewards).mean())

        actor = np.zeros((3, 2))
        difference = 1e-6
        for _ in range(config.epochs):
            gradient = np.zeros_like(actor)
            for index in np.ndindex(actor.shape):
                direction = np.zeros_like(actor)
                direction[index] = difference
                gradient[index] = (independent_objective(actor + direction)
                                   - independent_objective(actor - direction)) / (2 * difference)
            actor += config.actor_rate * gradient
        policy.update(rollout)
        for row in features:
            np.testing.assert_allclose(policy.mean_action(row[1:]), (1 + np.tanh(row @ actor)) / 2,
                                       rtol=0, atol=1e-10)


class PPOPolicyTests(unittest.TestCase):
    def test_checkpoint_loads_policy_and_reseeds_without_resuming_rollout(self):
        policy = PPO(1, 1, 2201)
        policy.update([known_transition(policy, -1)])
        checkpoint = policy.checkpoint_bytes
        a = PPO.from_checkpoint(checkpoint, sampling_seed=2222)
        b = PPO.from_checkpoint(checkpoint, sampling_seed=2222)
        self.assertEqual(a.checkpoint_bytes, checkpoint)
        self.assertEqual(a.mean_action((-1,)), policy.mean_action((-1,)))
        self.assertEqual(a.sample((-1,)), b.sample((-1,)))
        self.assertNotEqual(a.sample((-1,)), policy.sample((-1,)))
        for invalid in (b"null", checkpoint + b"\n", checkpoint.replace(b'"updates":1', b'"updates":true'),
                        checkpoint.replace(b'"version":"', b'"version":"bad-')):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                PPO.from_checkpoint(invalid, sampling_seed=2222)
        with self.assertRaises(ValueError):
            PPO.from_checkpoint(checkpoint, sampling_seed=True)

    def test_seeded_actions_and_updates_replay_without_global_rng(self):
        a, b, c = PPO(1, 1, 2201), PPO(1, 1, 2201), PPO(1, 1, 2202)
        self.assertEqual(a.mean_action((-1.0,)), (0.5,))
        self.assertEqual(a.checkpoint_bytes, b.checkpoint_bytes)
        for _ in range(3):
            batch_a = [known_transition(a, context) for context in [-1, 1] * 8]
            b.mean_action((1,))
            batch_b = [known_transition(b, context) for context in [-1, 1] * 8]
            self.assertEqual(batch_a, batch_b)
            self.assertNotEqual(batch_a[0].sample.latent, c.sample((-1,)).latent)
            a.update(batch_a)
            b.update(batch_b)
            self.assertEqual(a.checkpoint_bytes, b.checkpoint_bytes)
            self.assertNotEqual(a.checkpoint_sha256, batch_a[0].sample.checkpoint_sha256)
        self.assertEqual(a.checkpoint_sha256, hashlib.sha256(a.checkpoint_bytes).hexdigest())

    def test_malformed_and_stale_samples_do_not_change_policy(self):
        policy = PPO(1, 1, 2201)
        step = known_transition(policy, -1)
        before = policy.checkpoint_bytes
        for bad in (
            replace(step, reward=float("nan")),
            replace(step, truncated=1),
            replace(step, next_observation=(0, 1)),
            replace(step, sample=replace(step.sample, point=(1.0,))),
            replace(step, sample=replace(step.sample, log_probability=step.sample.log_probability + 1)),
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                policy.update([bad])
            self.assertEqual(before, policy.checkpoint_bytes)
        policy.update([step])
        with self.assertRaisesRegex(ValueError, "current checkpoint"):
            policy.update([step])

    def test_known_contextual_bandit_all_declared_seeds(self):
        config = PPOConfig(stddev=0.55, discount=0.99, trace_decay=0.95, clip=0.2,
                           actor_rate=0.25, critic_rate=0.25, epochs=4)
        for seed in (2201, 2202, 2203):
            policy = PPO(1, 1, seed, config=config)
            before = tuple(policy.mean_action((context,))[0] for context in (-1, 1))
            for _ in range(32):
                rollout = [known_transition(policy, context) for context in [-1, 1] * 64]
                policy.update(rollout)
            actions = tuple(policy.mean_action((context,))[0] for context in (-1, 1))
            print(f"synthetic PPO seed {seed}: mean actions {actions}, target (0.25, 0.75)")
            with self.subTest(seed=seed):
                for action, initial, target in zip(actions, before, (0.25, 0.75), strict=True):
                    self.assertLessEqual(abs(action - target), 0.08)
                    self.assertLess(abs(action - target), abs(initial - target))

    def test_proposals_submit_on_shared_training_budget_with_checkpoint(self):
        corner = Corner()
        spec = EvaluationSpec.from_mapping({
            "data_rate_bps": 5e9,
            "corners": [asdict(corner)],
            "critical_corners": [],
            "analyses": ["op"],
            "limits": {},
            "objective": {"metric": "op_power_w", "direction": "minimize"},
        })
        space = SearchSpace(REFERENCE, replace(REFERENCE, rd_ohm=720))
        policy = PPO(1, 1, 2201)
        sample = policy.sample((0.0,))
        initial = policy.proposal(space, sample)
        self.assertEqual(initial.origin, "untrained_action")
        self.assertEqual(initial.action, sample.point)
        self.assertEqual(initial.design, space.decode(initial.action))
        self.assertEqual(initial.checkpoint_sha256, policy.checkpoint_sha256)

        def synthetic_run(design, expected_corner, analysis):
            self.assertEqual(expected_corner, corner)
            return AnalysisOutcome(corner, analysis, "completed", "valid", "passed",
                                   {"op_power_w": design.rd_ohm * 1e-6},
                                   f"synthetic-{design.rd_ohm.hex()}", "a" * 64, "verified", 1)

        budgets = {"training": Budget(1, 1), "search": Budget(1, 1), "validation": Budget(0, 0)}
        with tempfile.TemporaryDirectory() as folder:
            journal_path = Path(folder) / "synthetic-ppo.jsonl"
            evaluator = Evaluator(journal_path, spec, budgets, method="ppo",
                                  seed=2201, pdk_sha256="b" * 64, tool_sha256="c" * 64,
                                  synthetic_runner=synthetic_run)
            prior = evaluator.submit(initial, "training")
            self.assertEqual(prior.assessment.status, "feasible")
            self.assertIsNotNone(prior.assessment.worst_objective)
            policy.update([RolloutStep(sample, 1.0, (0.0,), terminated=True)])
            with self.assertRaisesRegex(ValueError, "current-policy sample"):
                policy.proposal(space, sample)
            learned = policy.proposal(space, policy.sample((0.0,)), parent_request=prior.request)
            self.assertEqual(learned.origin, "ppo_action")
            self.assertEqual(learned.parent_request, prior.request)
            self.assertEqual(learned.checkpoint_sha256, policy.checkpoint_sha256)
            self.assertEqual(evaluator.submit(learned, "search").assessment.status, "feasible")
            self.assertEqual(evaluator.submit(learned, "search").assessment.status, "budget_rejected")
            costs = evaluator.costs()
            self.assertEqual(costs["training"]["analysis_attempts"], 1)
            self.assertEqual(costs["search"]["analysis_attempts"], 1)
            journal = [json.loads(line) for line in journal_path.read_text().splitlines()]
            training, search, _ = [row for row in journal if row["event"] == "request"]
            self.assertEqual(training["proposal"]["checkpoint_sha256"], initial.checkpoint_sha256)
            self.assertEqual(search["proposal"]["checkpoint_sha256"], learned.checkpoint_sha256)
            self.assertEqual(search["proposal"]["action"], list(learned.action))

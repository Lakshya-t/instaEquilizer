"""CPU PPO with bounded actions and explicit, on-policy rollout updates."""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import asdict, dataclass
from typing import Sequence

import numpy as np
from numpy.typing import ArrayLike, NDArray

from .evaluator import Proposal
from .proposals import SearchSpace
from .spec import finite

FloatArray = NDArray[np.float64]
_VERSION = "numpy-affine-ppo-v1"
_LOG_TWO = math.log(2.0)


def _numbers(values: ArrayLike, name: str) -> FloatArray:
    array = np.asarray(values)
    if array.dtype.kind not in "iuf":
        raise ValueError(f"{name} must contain real numbers")
    array = array.astype(np.float64, copy=False)
    if not np.all(np.isfinite(array)):
        raise ValueError(f"{name} must be a finite real number")
    return array


def squashed_log_prob(latent: ArrayLike, mean: ArrayLike, stddev: float) -> FloatArray:
    """Log density on the unit cube, summed over the final (action) axis."""
    z, mu = _numbers(latent, "latent"), _numbers(mean, "mean")
    sigma = finite("stddev", stddev)
    if z.shape != mu.shape or z.ndim == 0 or z.shape[-1] == 0 or sigma <= 0:
        raise ValueError("latent and mean need matching action axes and a positive stddev")
    normal = -0.5 * ((z - mu) / sigma) ** 2 - math.log(sigma) - 0.5 * math.log(2 * math.pi)
    magnitude = np.abs(z)
    log_jacobian = _LOG_TWO - 2 * magnitude - 2 * np.logaddexp(0.0, -2 * magnitude)
    return _numbers(np.sum(normal - log_jacobian, axis=-1), "log probability")


def generalized_advantage(
    rewards: ArrayLike, values: ArrayLike, next_values: ArrayLike, terminated: ArrayLike,
    truncated: ArrayLike, *, discount: float, trace_decay: float,
) -> tuple[FloatArray, FloatArray]:
    """Return GAE and critic targets with distinct bootstrap and trace masks."""
    rewards = _numbers(rewards, "rewards")
    values = _numbers(values, "values")
    next_values = _numbers(next_values, "next values")
    terminal, cutoff = np.asarray(terminated), np.asarray(truncated)
    gamma = finite("discount", discount)
    decay = finite("trace decay", trace_decay)
    if not 0 <= gamma <= 1 or not 0 <= decay <= 1:
        raise ValueError("discount and trace decay must be in [0, 1]")
    if rewards.ndim != 1 or not rewards.size or any(
        row.shape != rewards.shape for row in (values, next_values, terminal, cutoff)
    ):
        raise ValueError("rollout columns must be nonempty vectors of the same length")
    if terminal.dtype.kind != "b" or cutoff.dtype.kind != "b":
        raise ValueError("terminated and truncated must hold booleans")
    delta = rewards + gamma * np.where(terminal, 0.0, next_values) - values
    trace_mask = ~(terminal | cutoff)
    advantages = np.empty_like(delta)
    trace = 0.0
    for index in range(delta.size - 1, -1, -1):
        trace = float(delta[index]) + gamma * decay * (trace if trace_mask[index] else 0.0)
        advantages[index] = trace
    return _numbers(advantages, "advantages"), _numbers(advantages + values, "value targets")


def clipped_surrogate(log_ratios: ArrayLike, advantages: ArrayLike, clip: float) -> tuple[float, FloatArray]:
    """Return the mean PPO actor objective and its gradient in log ratios."""
    log_ratios = _numbers(log_ratios, "log ratios")
    advantages = _numbers(advantages, "advantages")
    window = finite("clip", clip)
    if not 0 < window < 1:
        raise ValueError("clip must be in (0, 1)")
    if log_ratios.ndim != 1 or not log_ratios.size or log_ratios.shape != advantages.shape:
        raise ValueError("log ratios and advantages must be matching nonempty vectors")
    lower, upper = math.log1p(-window), math.log1p(window)
    clipped = ((advantages >= 0) & (log_ratios >= upper)) | ((advantages < 0) & (log_ratios <= lower))
    effective = np.where(advantages >= 0, np.minimum(log_ratios, upper), np.maximum(log_ratios, lower))
    with np.errstate(over="raise", invalid="raise"):
        terms = np.exp(np.where(advantages == 0, 0.0, effective)) * advantages
        return float(np.mean(terms)), np.where(clipped, 0.0, terms / terms.size)


@dataclass(frozen=True)
class PPOConfig:
    stddev: float = 0.55
    discount: float = 0.99
    trace_decay: float = 0.95
    clip: float = 0.2
    actor_rate: float = 0.25
    critic_rate: float = 0.25
    epochs: int = 4

    def __post_init__(self) -> None:
        for name in ("stddev", "actor_rate", "critic_rate"):
            if finite(name, getattr(self, name)) <= 0:
                raise ValueError(f"{name} must be positive")
        for name in ("discount", "trace_decay"):
            if not 0 <= finite(name, getattr(self, name)) <= 1:
                raise ValueError(f"{name} must be in [0, 1]")
        if not 0 < finite("clip", self.clip) < 1:
            raise ValueError("clip must be in (0, 1)")
        if type(self.epochs) is not int or self.epochs < 1:
            raise ValueError("epochs must be a positive integer")


@dataclass(frozen=True)
class PolicyAction:
    observation: tuple[float, ...]
    latent: tuple[float, ...]
    point: tuple[float, ...]
    log_probability: float
    checkpoint_sha256: str


@dataclass(frozen=True)
class RolloutStep:
    sample: PolicyAction
    reward: float
    next_observation: tuple[float, ...]
    terminated: bool = False
    truncated: bool = False


class PPO:
    """Affine actor and critic with a fixed diagonal latent variance.

    The caller owns environmental execution, proposal budgets and rewards.
    Updates accept one contiguous rollout from the current policy snapshot.
    """

    def __init__(self, observations: int, actions: int, seed: int, *, config: PPOConfig = PPOConfig()):
        if any(type(size) is not int or size < 1 for size in (observations, actions)):
            raise ValueError("observation and action dimensions must be positive integers")
        if type(seed) is not int or seed < 0:
            raise ValueError("seed must be a nonnegative integer")
        if not isinstance(config, PPOConfig):
            raise ValueError("config must be a PPOConfig")
        self._observations, self._actions, self._seed = observations, actions, seed
        self._config = config
        self._rng = np.random.Generator(np.random.PCG64(seed))
        self._actor = np.zeros((observations + 1, actions))
        self._critic = np.zeros(observations + 1)
        self._updates = 0
        self._record_checkpoint()

    def _record_checkpoint(self) -> None:
        snapshot = {
            "version": _VERSION, "numpy_version": np.__version__, "seed": self._seed,
            "observations": self._observations, "actions": self._actions, "updates": self._updates,
            "config": asdict(self._config), "actor": self._actor.tolist(), "critic": self._critic.tolist(),
        }
        self._checkpoint = json.dumps(snapshot, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
        self._checkpoint_sha256 = hashlib.sha256(self._checkpoint).hexdigest()

    @property
    def checkpoint_bytes(self) -> bytes:
        """Canonical snapshot bytes for provenance, without RNG position."""
        return self._checkpoint

    @property
    def checkpoint_sha256(self) -> str:
        return self._checkpoint_sha256

    @classmethod
    def from_checkpoint(cls, checkpoint: bytes, *, sampling_seed: int) -> PPO:
        """Load canonical parameters and start a fresh, explicitly seeded sample stream.

        The sampling seed is separate from the original policy seed, which remains
        in its checkpoint and proposal metadata. This does not resume a rollout.
        """
        if type(sampling_seed) is not int or sampling_seed < 0:
            raise ValueError("sampling_seed must be a nonnegative integer")
        if type(checkpoint) is not bytes:
            raise ValueError("checkpoint must be canonical JSON bytes")
        try:
            snapshot = json.loads(checkpoint)
            if snapshot["version"] != _VERSION or snapshot["numpy_version"] != np.__version__:
                raise ValueError("checkpoint version does not match this installation")
            policy = cls(snapshot["observations"], snapshot["actions"], snapshot["seed"],
                         config=PPOConfig(**snapshot["config"]))
            actor = _numbers(snapshot["actor"], "actor coefficients")
            critic = _numbers(snapshot["critic"], "critic coefficients")
            updates = snapshot["updates"]
            if actor.shape != policy._actor.shape or critic.shape != policy._critic.shape:
                raise ValueError("checkpoint parameters do not match policy dimensions")
            if type(updates) is not int or updates < 0:
                raise ValueError("checkpoint updates must be a nonnegative integer")
            policy._actor, policy._critic, policy._updates = actor, critic, updates
            policy._record_checkpoint()
        except (KeyError, TypeError, ValueError, OverflowError) as error:
            raise ValueError(f"invalid PPO checkpoint: {error}") from error
        if policy.checkpoint_bytes != checkpoint:
            raise ValueError("PPO checkpoint has noncanonical bytes")
        policy._rng = np.random.Generator(np.random.PCG64(sampling_seed))
        return policy

    def _features(self, observations: ArrayLike, shape: tuple[int, ...]) -> FloatArray:
        values = _numbers(observations, "observations")
        if values.shape != (*shape, self._observations):
            raise ValueError("observation dimensions do not match the policy")
        return np.concatenate((np.ones((*shape, 1)), values), axis=-1)

    @staticmethod
    def _point(latent: FloatArray) -> tuple[float, ...]:
        return tuple((0.5 * (1.0 + np.tanh(latent))).tolist())

    def mean_action(self, observation: ArrayLike) -> tuple[float, ...]:
        """Return the transformed latent mean without consuming a random sample."""
        mean = self._features(observation, ()) @ self._actor
        return self._point(_numbers(mean, "latent mean"))

    def sample(self, observation: ArrayLike) -> PolicyAction:
        """Draw one bounded action and retain the latent value for training."""
        features = self._features(observation, ())
        mean = features @ self._actor
        latent = mean + self._config.stddev * self._rng.standard_normal(self._actions)
        log_probability = float(squashed_log_prob(latent, mean, self._config.stddev))
        return PolicyAction(tuple(features[1:].tolist()), tuple(latent.tolist()), self._point(latent),
                            log_probability, self.checkpoint_sha256)

    def proposal(
        self, space: SearchSpace, sample: PolicyAction, *, parent_request: int | None = None,
    ) -> Proposal:
        """Attach policy provenance to a decoded physical design."""
        if sample.checkpoint_sha256 != self.checkpoint_sha256 or len(space.coordinates) != self._actions:
            raise ValueError("proposal requires a current-policy sample and matching search dimensions")
        if len(sample.point) != self._actions or sample.point != self._point(_numbers(sample.latent, "latent")):
            raise ValueError("proposal action must match its policy sample")
        return Proposal(space.decode(sample.point), "ppo_action" if self._updates else "untrained_action",
                        self._seed, parent_request=parent_request,
                        checkpoint_sha256=self.checkpoint_sha256, action=sample.point)

    def update(self, rollout: Sequence[RolloutStep]) -> None:
        """Freeze old predictions and perform full-batch clipped PPO updates."""
        if not rollout:
            raise ValueError("PPO update requires a nonempty rollout")
        samples = tuple(step.sample for step in rollout)
        if any(sample.checkpoint_sha256 != self.checkpoint_sha256 for sample in samples):
            raise ValueError("PPO update requires samples from the current checkpoint")
        shape = (len(rollout),)
        features = self._features([sample.observation for sample in samples], shape)
        next_features = self._features([step.next_observation for step in rollout], shape)
        latent = _numbers([sample.latent for sample in samples], "latent samples")
        if latent.shape != (*shape, self._actions):
            raise ValueError("latent dimensions do not match the policy")
        if any(sample.point != self._point(row) for sample, row in zip(samples, latent, strict=True)):
            raise ValueError("rollout contains a sample with inconsistent action coordinates")
        old_log = _numbers([sample.log_probability for sample in samples], "behavior log probabilities")
        config = self._config
        if old_log.shape != shape or not np.allclose(
            old_log, squashed_log_prob(latent, features @ self._actor, config.stddev), rtol=1e-12, atol=1e-12,
        ):
            raise ValueError("rollout log probabilities disagree with the behavior policy")
        advantages, value_targets = generalized_advantage(
            [step.reward for step in rollout], features @ self._critic, next_features @ self._critic,
            [step.terminated for step in rollout], [step.truncated for step in rollout],
            discount=config.discount, trace_decay=config.trace_decay,
        )
        actor, critic = self._actor.copy(), self._critic.copy()
        count = len(rollout)
        with np.errstate(over="raise", invalid="raise", divide="raise"):
            for _ in range(config.epochs):
                mean = features @ actor
                new_log = squashed_log_prob(latent, mean, config.stddev)
                _, log_gradient = clipped_surrogate(new_log - old_log, advantages, config.clip)
                mean_gradient = ((latent - mean) / config.stddev) / config.stddev
                actor += config.actor_rate * (features.T @ (log_gradient[:, None] * mean_gradient))
                critic -= config.critic_rate * (features.T @ ((features @ critic - value_targets) / count))
        self._actor, self._critic = _numbers(actor, "actor coefficients"), _numbers(critic, "critic coefficients")
        self._updates += 1
        self._record_checkpoint()

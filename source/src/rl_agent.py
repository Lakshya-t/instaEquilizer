"""A small, explicit PyTorch PPO implementation for bounded circuit actions."""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple

import numpy as np

try:
    import torch
    import torch.nn as nn
    import torch.optim as optim
    from torch.distributions import Normal
    TORCH_AVAILABLE = True
except ImportError:
    TORCH_AVAILABLE = False


if TORCH_AVAILABLE:
    class ActorCritic(nn.Module):
        def __init__(self, obs_dim: int, action_dim: int, hidden_dim: int = 128):
            super().__init__()
            self.body = nn.Sequential(nn.Linear(obs_dim, hidden_dim), nn.Tanh(),
                                      nn.Linear(hidden_dim, hidden_dim), nn.Tanh())
            self.actor_mean = nn.Sequential(nn.Linear(hidden_dim, hidden_dim // 2), nn.Tanh(),
                                            nn.Linear(hidden_dim // 2, action_dim))
            self.actor_log_std = nn.Parameter(torch.full((action_dim,), -0.5))
            self.critic = nn.Sequential(nn.Linear(hidden_dim, hidden_dim // 2), nn.Tanh(),
                                        nn.Linear(hidden_dim // 2, 1))
            for module in self.modules():
                if isinstance(module, nn.Linear):
                    nn.init.orthogonal_(module.weight, gain=np.sqrt(2.0))
                    nn.init.zeros_(module.bias)

        def forward(self, state: torch.Tensor) -> Tuple[Normal, torch.Tensor]:
            features = self.body(state)
            mean = self.actor_mean(features)
            std = torch.exp(torch.clamp(self.actor_log_std, -2.0, 0.5))
            return Normal(mean, std), self.critic(features)


    class PyTorchPPOAgent:
        """PPO with GAE and tanh-squashed Gaussian actions in [-1, 1]."""
        def __init__(self, obs_dim: int, action_dim: int, lr: float = 3e-4,
                     gamma: float = 0.99, gae_lambda: float = 0.95,
                     clip_epsilon: float = 0.2, ppo_epochs: int = 6,
                     mini_batch_size: int = 32, seed: Optional[int] = None):
            if seed is not None:
                torch.manual_seed(seed); np.random.seed(seed)
            self.gamma, self.gae_lambda = gamma, gae_lambda
            self.clip_epsilon, self.ppo_epochs = clip_epsilon, ppo_epochs
            self.mini_batch_size = mini_batch_size
            self.device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
            self.policy = ActorCritic(obs_dim, action_dim).to(self.device)
            self.optimizer = optim.Adam(self.policy.parameters(), lr=lr, eps=1e-5)
            self.states: List[torch.Tensor] = []
            self.actions: List[torch.Tensor] = []
            self.rewards: List[float] = []
            self.dones: List[bool] = []
            self.log_probs: List[torch.Tensor] = []
            self.values: List[torch.Tensor] = []

        @staticmethod
        def _squashed_log_prob(dist: Normal, raw: torch.Tensor, action: torch.Tensor) -> torch.Tensor:
            return (dist.log_prob(raw) - torch.log(1.0 - action.pow(2) + 1e-6)).sum(dim=-1)

        def select_action(self, obs: np.ndarray, deterministic: bool = False) -> Tuple[np.ndarray, Any, Any]:
            state = torch.as_tensor(obs, dtype=torch.float32, device=self.device).unsqueeze(0)
            with torch.no_grad():
                dist, value = self.policy(state)
                raw = dist.mean if deterministic else dist.sample()
                action = torch.tanh(raw)
                log_prob = self._squashed_log_prob(dist, raw, action)
            return action.squeeze(0).cpu().numpy(), log_prob.squeeze(0), value.squeeze(0)

        def store_transition(self, state: np.ndarray, action: np.ndarray, reward: float,
                             done: bool, log_prob: Any, value: Any) -> None:
            self.states.append(torch.as_tensor(state, dtype=torch.float32))
            self.actions.append(torch.as_tensor(action, dtype=torch.float32))
            self.rewards.append(float(reward)); self.dones.append(bool(done))
            self.log_probs.append(log_prob.detach().cpu()); self.values.append(value.detach().cpu())

        def update(self, last_value: float = 0.0) -> Dict[str, float]:
            count = len(self.rewards)
            if count < 4:
                self._clear(); return {"policy_loss": 0.0, "value_loss": 0.0, "entropy": 0.0}
            values = [v.item() for v in self.values] + [last_value]
            advantages = [0.0] * count; gae = 0.0
            for t in reversed(range(count)):
                nonterminal = 1.0 - float(self.dones[t])
                delta = self.rewards[t] + self.gamma * values[t + 1] * nonterminal - values[t]
                gae = delta + self.gamma * self.gae_lambda * nonterminal * gae
                advantages[t] = gae
            returns = np.asarray(advantages, dtype=np.float32) + np.asarray(values[:-1], dtype=np.float32)
            adv = torch.as_tensor(advantages, dtype=torch.float32)
            adv = (adv - adv.mean()) / (adv.std() + 1e-8)
            states = torch.stack(self.states).to(self.device)
            actions = torch.stack(self.actions).to(self.device)
            old_log = torch.stack(self.log_probs).to(self.device)
            returns = torch.as_tensor(returns, dtype=torch.float32, device=self.device)
            adv = adv.to(self.device)
            indices = np.arange(count)
            totals = [0.0, 0.0, 0.0, 0]
            for _ in range(self.ppo_epochs):
                np.random.shuffle(indices)
                for start in range(0, count, self.mini_batch_size):
                    ix = torch.as_tensor(indices[start:start + self.mini_batch_size], dtype=torch.long, device=self.device)
                    dist, value = self.policy(states[ix])
                    bounded = torch.clamp(actions[ix], -1.0 + 1e-6, 1.0 - 1e-6)
                    raw = torch.atanh(bounded)
                    log_prob = self._squashed_log_prob(dist, raw, bounded)
                    ratio = torch.exp(log_prob - old_log[ix])
                    clipped = torch.clamp(ratio, 1.0 - self.clip_epsilon, 1.0 + self.clip_epsilon)
                    policy_loss = -torch.minimum(ratio * adv[ix], clipped * adv[ix]).mean()
                    value_loss = ((value.squeeze(-1) - returns[ix]) ** 2).mean()
                    entropy = dist.entropy().sum(dim=-1).mean()
                    loss = policy_loss + 0.5 * value_loss - 0.01 * entropy
                    self.optimizer.zero_grad(); loss.backward()
                    nn.utils.clip_grad_norm_(self.policy.parameters(), 0.5); self.optimizer.step()
                    totals[0] += policy_loss.item(); totals[1] += value_loss.item(); totals[2] += entropy.item(); totals[3] += 1
            self._clear()
            denom = max(1, totals[3])
            return {"policy_loss": totals[0] / denom, "value_loss": totals[1] / denom, "entropy": totals[2] / denom}

        def _clear(self) -> None:
            self.states.clear(); self.actions.clear(); self.rewards.clear(); self.dones.clear(); self.log_probs.clear(); self.values.clear()

        def save(self, path: str) -> None:
            torch.save(self.policy.state_dict(), path)

        def load(self, path: str) -> None:
            self.policy.load_state_dict(torch.load(path, map_location=self.device))


def PPOAgent(obs_dim: int, action_dim: int, **kwargs: Any) -> Any:
    if not TORCH_AVAILABLE:
        raise RuntimeError("PyTorch is required for PPO; install torch in the active environment.")
    return PyTorchPPOAgent(obs_dim, action_dim, **kwargs)

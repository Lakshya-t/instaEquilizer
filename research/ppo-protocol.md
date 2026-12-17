# NumPy PPO policy and known-answer tests

The research PPO implementation uses CPython 3.12 and the pinned NumPy 2.3.5
Linux x86-64 wheel. Run with `OPENBLAS_NUM_THREADS=1` for the declared CPU
configuration. Initialization and sampling use a policy-local NumPy PCG64
seed. Actor and critic are affine functions of supplied observations with
zero initial coefficients. The actor uses a diagonal Gaussian with fixed
standard deviation 0.55 in latent coordinates. The critic predicts scalar
discounted return. Full-batch gradient ascent on the clipped surrogate and
gradient descent on half the mean squared value error both use four
epochs of plain SGD per update. This configuration uses unnormalized
advantages, no entropy term and no learned variance.

For latent Gaussian sample $z$, the normalized coordinate is
$u=(1+\tanh z)/2$. Subtract the sum of the log Jacobian terms
$\log[(1-\tanh^2 z)/2]$ from the Gaussian log density. The code computes
those terms from the latent sample to preserve finite log probabilities
when floating-point actions reach an endpoint. PPO compares the same
latent sample under both policies. The common Jacobian cancels in the
ratio. For ratio $r$ and advantage $A$, the objective averages
$\min(rA,\operatorname{clip}(r,1-\epsilon,1+\epsilon)A)$. The
gradient is flat for a positive advantage above the upper clip and a
negative advantage below the lower clip. At a kink the implementation
takes the flat branch's derivative.

GAE uses $\delta_t=r_t+\gamma(1-\mathrm{terminated}_t)V(s_{t+1})-V(s_t)$.
The backward recursion stops at genuine termination, environment truncation
or the final row of the batch. Truncations and continuing batch boundaries
bootstrap from the actual final observation before resetting. Only true
terminations have zero bootstrap. Fixed critic targets are the old values
plus these advantages. The caller supplies consecutive transitions in
chronological order and flags each reset boundary.

## Synthetic known-answer test

In fixture v2, alternating scalar observations $s\in\{-1,+1\}$ give the
target action $t=0.5+0.25s$. Each episode lasts one action. Invert the
action coordinate in the fixture to calculate $z=\mathrm{atanh}(2u-1)$
and $z^\star=\mathrm{atanh}(2t-1)$, then return $1-(z-z^\star)^2$.
The expected reward of a fixed-variance Gaussian is
$1-(\mu-z^\star)^2-\sigma^2$, so the unique optimal latent mean is
$z^\star$ and its deterministic action is $t$.

For each seed 2201, 2202 and 2203, use 32 updates of 128 balanced
transitions per update.
Use `clip=0.2`, `discount=0.99`, `trace_decay=0.95`,
`actor_rate=0.25` and `critic_rate=0.25`. The only post-training check
uses both deterministic mean actions with no extra samples. Each must
be within 0.08 of its analytical target and closer than the initial action
0.5. Retain every seed. This is a software unit test with 4,096 synthetic
transitions per seed and no circuit or simulator observations.

Fixture v1 used $1-(u-t)^2$ with the same seeds, budget and tolerance.
All three seeds failed. The transformed mean actions were
$(0.13265,0.86985)$, $(0.12964,0.86844)$ and $(0.13325,0.86712)$.
That reward gives a deterministic optimum at $t$, while PPO optimizes
the expected reward of the squashed fixed-variance Gaussian. The v2
reward gives an analytical answer for that policy family. The original
budget, rates, seeds and tolerance are retained.

Other tests use independently calculated transformed log densities,
bootstrapped returns, clipping plateaus and finite-difference gradients.
They also check reproducibility and shared proposal metadata.

```sh
OPENBLAS_NUM_THREADS=1 .venv/bin/python -m unittest discover -s tests -p test_ppo.py -v
```

## Circuit integration boundary

`PPO.proposal` decodes a sampled action through the shared `SearchSpace`
and returns the evaluator's standard `Proposal` with origin, seed,
normalized action, optional parent and behavior checkpoint digest. The
digest identifies canonical JSON bytes with actor and critic parameters,
dimensions, hyperparameters, seed, update count and NumPy version. Save
those bytes before an update if a future experiment needs to archive the
behavior checkpoint. The snapshot omits the PCG64 position and
interrupted rollout state, so exact training replay starts from the seed
and repeats the same observations, rewards and updates.

The policy issues proposals without performing evaluation or assigning
circuit rewards. A circuit study still needs a verified real adapter,
versioned observations, a feasibility-first reward with failure outcomes,
a frozen training and comparison budget, checkpoint archival and matched
ablations. Synthetic unit tests do not establish CTLE optimization,
comparative sample efficiency, circuit quality or generalization.

References for the clipped surrogate, GAE and the tanh change of variables
are PPO Eq. (7), GAE Eq. (16) and SAC Supplement Appendix C Eq. (21),
respectively. The extra factor of 1/2 comes from this implementation's
affine mapping to the shared unit interval.
[PPO](https://arxiv.org/abs/1707.06347) · [GAE](https://arxiv.org/abs/1506.02438) · [SAC supplement](https://proceedings.mlr.press/v80/haarnoja18b/haarnoja18b-supp.pdf)

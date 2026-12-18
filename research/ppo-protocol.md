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

The policy issues proposals through the shared evaluator. The circuit
pilot below defines the observations, reward and workload. The synthetic
tests establish the policy's behavior on known answers.

## Preregistered real CTLE integration pilot, version 1

Both arms reuse the exact [conventional bias screen configuration](experiments/bias-screen-pilot.json),
including its authenticated evaluator and adapter, revised-bias search space,
two OP/AC corners, thresholds and worst-corner bias-inclusive power objective.
Every run first verifies and remeasures the linked v2 receiver evidence
under the same model lock. The [PPO registration](experiments/ppo-bias-screen-pilot.json)
pins the conventional configuration by SHA-256 and declares the following
budgets.

| Arm | Training requests | Search requests | Fresh validation requests | Maximum OP/AC attempts |
| --- | ---: | ---: | ---: | ---: |
| `ppo` | 4 | 6 | 1 | 44 |
| `untrained` | 0 | 6 | 1 | 28 |

An episode draws one design from a constant scalar observation `[0.0]`.
Each training transition genuinely terminates, so its critic bootstrap is
zero. Both arms start with identical zero actor and critic coefficients
at seed 4101. Train the PPO arm on one four-transition batch drawn at
that seed. Run one full-batch update of four SGD epochs. Keep the control
at initialization. Every deployment reloads its archived checkpoint and
starts PCG64 at seed 4102. The six draws use paired latent Gaussian
innovations in the same order. The actor means can differ after training.
Deployment holds all coefficients fixed and uses no feedback, resets
or refinement.

For a feasible design with worst-corner power $P$ in watts, the terminal
reward is $1 + 1/(1 + P/(5\,\mathrm{mW}))$. The 5 mW scale is a
round reference near the existing revised-bias OP/AC powers.
The positive reward interval preserves strict lower-power ordering.
An infeasible screen receives 0 and an invalid case receives −1.
Physical and provenance guards still apply through the evaluator.
A budget rejection indicates a scheduling error and stops the run.
Exceptional runner errors retain the interrupted ledger for diagnosis.

Select the lowest measured worst-corner power from feasible deployment
requests, breaking ties by proposal order. Repeat that precise physical
design in a fresh validation request. Skip validation when search found
zero feasible candidates. Training designs never enter deployment
selection. Record the initial and deployment checkpoint bytes, their
digests, all training transitions, every proposal and evaluation receipt,
source and input identities, actual simulator attempts and subprocesses,
and separate training, search and validation costs in each arm's evidence
directory. The evaluator's cache applies only within training or search,
and all validation cases execute fresh.

From a committed checkout, use the pinned Ngspice and SKY130A paths and
the v2 receiver result identified in the [bias screen instructions](bias-screen-pilot.md).

```sh
for arm in ppo untrained; do
  OPENBLAS_NUM_THREADS=1 .venv/bin/python -m research.instaequilizer.ppo_pilot \
    --method "$arm" --ngspice "$NGSPICE_EXE" --pdk-root "$SKY130_PDK_ROOT" \
    --receiver-report "$RECEIVER_REPORT" --receiver-sha256 "$RECEIVER_SHA256" \
    --output results/ppo-pilot
done
```

Audit the two evidence directories with `python3 -m research.audit.check_ppo_pilot results/ppo-pilot/ppo-bias-screen-pilot-v1-*`.
The checker replays both policy streams, verifies selection and checkpoint
lineage, reconciles budgets against the simulator manifests, and
recomputes power and the scored AC metrics from raw tables.

This is a one-seed integration pilot with unequal total simulator budgets
and identical deployment limits. Select both corners and the search bounds
from the previously calibrated circuit screen. Report both complete
arms and their costs, including any infeasible and invalid requests.
The broader G6 comparison requires a separately preregistered equal-cost,
multi-seed study for algorithm ranking or generalization.

References for the clipped surrogate, GAE and the tanh change of variables
are PPO Eq. (7), GAE Eq. (16) and SAC Supplement Appendix C Eq. (21),
respectively. The extra factor of 1/2 comes from this implementation's
affine mapping to the shared unit interval.
[PPO](https://arxiv.org/abs/1707.06347) · [GAE](https://arxiv.org/abs/1506.02438) · [SAC supplement](https://proceedings.mlr.press/v80/haarnoja18b/haarnoja18b-supp.pdf)

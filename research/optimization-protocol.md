# Controlled CTLE optimization protocol draft

Freeze a versioned experiment before any circuit search. The evaluator ledger
records either authenticated Ngspice execution or synthetic fixture mode.
Synthetic outcomes are software test artifacts. Circuit optimization requires
verified linked M5 measurements, a frozen target spec and bounds, and a declared
Ngspice executable and SKY130A model lock. Record the adapter verification and
all specification decisions before launching a method.

## Common evaluation

Use the same bridge topology, PDK lock, Ngspice hash, device geometry, direct
drive and loads, measurement routines and analysis plans across methods in each
comparison. Freeze the corner triples and all limits, including inequality
directions, in a shared specification. Consistency checks derive UI and
Nyquist from the bitrate. The current AC and tone benches use 5 Gb/s. The
evaluator holds only OP, AC and tone analysis cases, so its feasibility
status applies to its declared screen and `release_status` remains `not_assessed`.
Add linked receiver, HD3 convergence and calibrated noise to a versioned
analysis plan before a final-validation or release claim. For full PVT
reporting, compare the plan to a separately authenticated full expected grid.

Require all expected cases exactly once, verified artifacts and valid measurements.
Apply physical checks independently of execution success. Every hard target
must pass at every required corner. Rank feasible candidates by the worst
corner of the prespecified objective. For minimization that means the maximum
across corners, and for maximization the minimum. Keep failed and infeasible
candidates in the journal without a numeric quality rank. Use immutable
archives and independently check selected metrics from their raw data.

The authenticated adapter verifies the PDK include closure against the declared
lock before and after Ngspice execution. It verifies the executable hash before
the version probe, before analysis and after execution. It seals the run,
checks the manifest against the live record, verifies the exact requested
inputs and canonical deck, and remeasures the sealed raw data. Every analysis
records its request number, phase, physical key and a unique candidate
experiment ID. A downstream case links to the operating point from the same
request and corner by both run ID and manifest hash. An authentic OP failure
remains linked, and the downstream measurement omits any comparison based on
that failed operating point. Unauthenticated OP evidence prevents downstream
execution for its corner. The journal records actual version and analysis
process starts separately and reports subprocess CPU time as unknown when it
was unmeasured.

Canonical keys include the actual bridge design, the frozen specification and
case order, the evaluator version, the model lock hash and the simulator hash.
The physical design excludes the DFE tap. Calibrate and test the behavioral
tap separately using the M5 split. Reuse successful completed screens and valid
infeasible outcomes within a single phase, method and seed. A cache hit links
back to the original assessment. Retry invalid outcomes only as recorded paid
requests. Final validation launches fresh analyses in a dedicated budget and
links to the same design from search.

## Budget and comparison plan

Use seeds 4101 through 4110 for each stochastic method. Freeze all hyperparameters,
training workloads, bounds, objective, split identities and per-phase budgets in
the execution manifest before observing any comparison results. For an initial
pilot, the proposed cap per seed is 64 search requests and up to 64 complete
candidate plans, with a separate one-plan validation cap for the top eligible
candidate. A full plan with `C` corners and `A` analyses costs `C × A` attempts.
Require a full plan to fit the remaining quota before launching. The compare-at-
cost analysis uses measured attempts, since cache hits and early method termination
can lead to different actual spend at the same request cap. Predeclare budget
changes with a dated rationale before launching either method in a comparison.

Account for training and tuning separately by method and seed, including random
resets, action evaluations, failures and refinement. The first circuit comparison
requires separately frozen training and tuning quotas before a learned policy
can join. Record all origin labels, parents, seed, policy checkpoint and actions.
Report evaluation requests, unique designs, candidate-corner attempts, analysis
attempts, simulator and version-probe subprocesses, cache hits, failures, elapsed
time, optimizer/training CPU and simulator CPU where instrumented. Preserve
unknown timing or subprocess counts as unknown. A runner exception closes the
ledger for that run, since total subprocess counts may be unknown. Report
validation expenditure separately from search.

Compare the analytical sizing reference, random/LHS, DE, BO and PPO using
the shared evaluator. For the analytical reference report its actual declared
cost at the first common checkpoint onward. Freeze its guess and assumptions
before comparison. The implemented analytical proposal is the manual bridge
reference and must lie within the shared bounds. The uniform and Latin
hypercube generators use the same normalized space with equal-width bins for
integer bank counts and linear interpolation for passive values. Both hold
the load and common mode fixed and log normalized actions. Distinct points
can land on the same physical design through bank quantization, so rely on
the evaluator's actual analysis ledger. Include untrained policy, local-only
search and PPO with refinement before evaluating any learned-policy benefit. Each
ablation uses matched conditions except for the named variable. Use independent held-out
channels and specs if evaluating generalization. Retain each seed including
infeasible and interrupted runs. Report paired feasible success rate, best
feasible objective versus cost, worst-case metrics, failure counts, paired
uncertainty intervals and any measured power tradeoffs. G6 remains open until
the real adapter, preregistered run manifest, policy tests and controlled runs
are complete.

## Differential evolution and Bayesian search

DE and BO use the same first eight seeded Latin hypercube designs when run with
their defaults and the same seed. Each method has a fresh evaluator search phase.
The request cap includes initialization, failures and cache hits. Each method
stops at that cap or when a request first fails the evaluator's complete-plan
reservation. Repeated requests retain their canonical physical key and either
link to a cached completed assessment or pay for new attempts. Both methods pick
the earliest evaluated design among ties on the best feasible objective.

DE uses `DE/rand/1/bin` on the normalized coordinates, with population size eight,
mutation weight 0.8 and crossover probability 0.7. For each target, sample three
distinct members from the previous generation excluding that target. Form
`a + 0.8 × (b − c)`, clip to the unit box, then apply independent binomial crossover
with at least one mutant coordinate. Evaluate one trial for each target in order,
record its target request as parent and select by the evaluator's rank. On ties
the trial survives. Donors for a generation come from the same previous
population. A cap can end the run partway through a generation without unlogged
evaluations. With no active coordinates the method proposes the fixed design.

BO uses fresh pools of 512 seeded uniform proposals in the unit box at each
iteration. Its models use the normalized physical design, with integer banks
located at their bin centers. Maintain one observation per canonical physical
key using the latest assessment, including completed repeats returned from the
cache. Use zero-mean, unit-variance Gaussian
process priors with a Matérn 5/2 kernel and fixed isotropic length scale 0.25.
Train an objective GP on feasible observations, converting maximization to
minimization and standardizing the values with their sample mean and population
standard deviation. Use unit scale when variance is zero and add `1e-8` diagonal
noise variance. Separately fit a Gaussian regression approximation to feasibility
with labels `+1` for feasible and `−1` for either infeasible or invalid. With
posterior mean `μ` and variance `v`, use `Φ(μ / √(v + 0.25))` as a surrogate
probability, using variance 0.25 on the feasibility training diagonal as well.
Interpret that score as an acquisition heuristic. Until the first feasible
design, maximize the feasibility score. Subsequently maximize its product with
Gaussian expected improvement against the best feasible standardized loss.
Use the first maximal-scoring pool member to break ties. A fixed space submits
the fixed design under the same evaluator policy. Freeze hyperparameter changes
before a circuit comparison.

## Synthetic verification

```sh
OPENBLAS_NUM_THREADS=1 .venv/bin/python -m unittest discover -s tests -p test_evaluator.py -v
OPENBLAS_NUM_THREADS=1 .venv/bin/python -m unittest discover -s tests -p test_search.py -v
```

The evaluator fixtures cover corner failures, coverage, invalid measurements,
ledger accounting, DFE action equivalence and malformed specifications. The
search fixtures cover a known quadratic optimum with an infeasible region and
a failed corner, paired initialization, deterministic replay, no-winner runs,
cache and retry costs, and a Gaussian-process posterior with a closed-form
answer. These fixtures supply software verification only.

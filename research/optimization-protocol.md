# Controlled CTLE optimization protocol draft

Freeze a versioned experiment before any circuit search. The current evaluator
and ledger accept only a synthetic fixture runner. Its results are software
test artifacts. Circuit optimization requires verified linked M5 measurements,
a frozen target spec and bounds, and a real Ngspice adapter that binds each
analysis to its exact deck, authenticated model and sealed run. Record the
adapter verification and all specification decisions before launching a method.

## Common evaluation

Use the same bridge topology, PDK lock, Ngspice hash, device geometry, direct
drive and loads, measurement routines and analysis plans across methods in each
comparison. Freeze the corner triples and all limits, including inequality
directions, in a shared specification. Consistency checks derive UI and
Nyquist from the bitrate. The current AC and tone benches use 5 Gb/s. The
synthetic evaluator holds only OP, AC and tone analysis cases, so its feasibility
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
archives and independently check selected metrics from their raw data. A
real adapter must verify that the run, deck, process/supply/temperature triple,
model and analysis all match the requested case before claiming provenance.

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
the evaluator's actual analysis ledger. Include untrained policy, local-only search and PPO with
refinement before evaluating any learned-policy benefit. Each ablation uses
matched conditions except for the named variable. Use independent held-out
channels and specs if evaluating generalization. Retain each seed including
infeasible and interrupted runs. Report paired feasible success rate, best
feasible objective versus cost, worst-case metrics, failure counts, paired
uncertainty intervals and any measured power tradeoffs. G6 remains open until
the real adapter, preregistered run manifest, policy tests and controlled runs
are complete.

## Synthetic verification

```sh
python3 -m unittest discover -s tests -p test_evaluator.py -v
```

The suite checks three failed corners, exact coverage, invalid measurements,
ledger accounting across phases, cache and budget behavior, legacy DFE action
equivalence, and malformed target specifications using deliberately synthetic
fixtures.

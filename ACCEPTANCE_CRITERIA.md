# Acceptance criteria — fail closed

All gates start OPEN. `PASS` requires commands, exit codes, actual data/test artifacts and reviewable source commit. `FAIL`, `BLOCKED`, `NOT_RUN`, `DEFERRED` and `NOT_APPLICABLE` are distinct; no unsupported gate may be marked passed. Unit test success is not circuit validation. A failed required test blocks the corresponding claim, not unrelated exploration. No threshold can be silently changed after seeing data. Pre-register tolerances, seed list, test splits, budgets and metric definitions. Suggested numerical tolerances below are initial proposals; justify and freeze before experiment, document change history and reruns. Record status in PROGRESS and issue IDs from AUDIT_REPORT.

## G0 — Inventory, provenance, ethics
- [ ] Exact old SHA, file inventory (31 files/15 Python as observed), complete source-function audit incl. reports/demo/configs/model/deps, mapping each issue to a regression or justified disposition. Review all new files too. Historical reports retained with unverified label; no old raw reconstruction.
- [ ] Recheck legacy CSV/JSON distinct corners, cross-file values and existing pass predicate; report 45/45 numerical consistency separately from electrical validity. Obtain original logs, netlists, raw data and checkpoints if possible; verify 180 hashes against actual bytes and corresponding deck/model identity, mark irrecoverable data unverified. No need to hold new independent experiment hostage to missing historical bytes.
- [ ] Clean environment pin: Python lock, Ngspice version, official PDK upstream/build, recursive included model hashes, platform, exact install/run commands, provenance manifest schema. Confirm official model actually loaded; educational fallback forbidden in research mode. License rights and third-party notices resolved before MIT release.
- [ ] Literature matrix with verified citation details, full-text status, equation/page/figure and actual reproduction scope; no unsupported novelty. Document protocol, target vs standard distinction, assumptions and scope.

## G1 — Toolchain and device characterization
- [ ] From fresh checkout, documented setup builds/installs tools; `ngspice -v` and official model loading proof in logs. Distinct unit/smoke and official-PDK CI jobs, no silent fallback or skip interpreted as success.
- [ ] Real RC AC known-answer test: compare `H(jω)=jωRC/(1+jωRC)`, magnitude/phase, cutoff; proposed <0.1 dB magnitude and <1° phase except ill-conditioned near-zero gain, cutoff within 1% with adequate interpolation. Document tolerance and frequency coverage. Invalid executable or missing model rejects run.
- [ ] Device testbenches record ID/VGS, ID/VDS, gm, gds, region indicators, body terminal current and device limits for selected geometries and corners. Verify geometry/finger units and model-supported parameters; no fabricated device region from unavailable data.

## G2 — Physical feasibility (hard prerequisite for optimizer claims)
- [ ] Actual Ngspice operating point from manual reference CTLE with physical bias circuit, one canonical topology and relevant model/passive assumptions; verify KCL/KVL, branch current, source/drain/common-mode, compliance, VDS/VDSAT or justified region criterion, body diode and stress. Report sign conventions. Check nominal and required PVT, plus transient excursions.
- [ ] Legacy headroom counterexample is independently simulated or documented analytically if blocked: 1.5228 V resistor drop vs 1.2 V supply under balanced assumptions. New verifier rejects nonphysical bias/negative tail or inappropriate conduction; not just ideal sink convergence.
- [ ] Extract power from measured supply currents/time-integrals, identify every relevant supply and scope (core, bias, behavioral DFE excluded). Check against independent energy/current computation. No claimed measured area without geometry/layout; proxy clearly separate.
- [ ] Valid manual reference design before automated optimization. If infeasible, record negative result, stop claims for that target, version any justified redesign/new target.

## G3 — Analytical and electrical validation
- [ ] Derive differential half-circuit for exact implemented topology (factor of two for bridge Rs/Cs), pole/zero and gain with stated assumptions; compare low-frequency and peak behavior against real Ngspice; explain deviations due to ro, body effect, parasitics and loading, not fit after the fact.
- [ ] Accurate differential excitation/input and output measurement plane; actual input differential amplitude calibrated, absolute and relative gain, channel+CTLE separate, frequency coverage includes Nyquist and peak on both sides. Explicitly reject truncated/out-of-band/boundary-only peak and ambiguous vectors.
- [ ] Complete DC/AC/HD3/noise/transient testbenches with independently generated decks, real load/supply/temperature, explicit units and analysis-specific logs.

## G4 — Measurement integrity and adversarial regression
Every test below must assert specific failure/status or known numerical result, not merely print output. Implement isolated fixtures plus end-to-end tests on real Ngspice where relevant. Demonstrate failing original bug if feasible; then passing corrected test. Do not require old code execution to prove an obvious static issue; distinguish proof type.

| ID | Test / injected fault | Expected result |
|---|---|---|
| T01 | Missing or invalid executable, nonzero exit, timeout | Execution failure, full log retained, no stale data accepted |
| T02 | Missing PDK, modified include, fake level-1 file in official-looking path | Research provenance failure |
| T03 | Missing, malformed, swapped or truncated AC/tran/noise/HD3 output; wrong deck or hash | Measurement/evidence invalid, no pass |
| T04 | NaN/Inf in any payload column, not just scale; negative/unphysical metrics | Fail closed, not removed/clamped to passing result |
| T05 | Duplicate/nonmonotonic time/frequency, wrong column count, inadequate samples/coverage, incompatible units | Invalid with explicit reason |
| T06 | AC reference RC magnitude, phase, cutoff, differential source check | Known-answer tolerance as declared |
| T07 | Sinusoid + 0.01 third harmonic at known frequencies | HD3 -40 dBc within declared tolerance (proposed 0.5 dB) |
| T08 | Sinusoid + 0.1 third harmonic, irregular samples/missing FFT band | -20 dBc fails -30 threshold or measurement invalid; never spurious ultra-low value |
| T09 | Known noise PSD and resistor thermal noise 4kTR V²/Hz with transfer calibration | Integral matches analytical value within declared tolerance; correct differential reference |
| T10 | NaN spectrum through legacy sqrt(max(...)) case; zero or insufficient bandwidth | Invalid, cannot become 0 V passing result |
| T11 | Stale raw output with simulator deliberately failing | Old data rejected; independent run directory |
| T12 | Duplicate/missing process/VDD/temp triple or unexpected corner | No full PVT pass; partial screen explicitly labeled |
| T13 | Modified CSV/manifest/raw byte, hash mismatch, mismatched analysis deck | Evidence verification failure |
| T14 | Impossible targets, missing metrics, invalid finite/range values, negative headroom, AC-only status | No feasible design/invalid, no full pass |
| T15 | Zero degeneration capacitance in correct topology | Analytical response changes as predicted (no intended RC zero); do not require zero parasitic peaking in general |
| T16 | Known synthetic eye pattern, closed eye, inverted polarity, time shift, startup, insufficient samples | Correct labeled metrics and explicit insufficient-data status |
| T17 | DFE known-answer recurrence including deliberately wrong previous decision | Recursive error propagation observed; labels not used for feedback |
| T18 | Robust candidate with three failed corners vs complete candidate | Incomplete candidate cannot outrank valid one by filtering failures |
| T19 | Count reset/cached/action/failed/critical/refinement/validation events | Exact ledger reconciles actual analyses/candidate evaluations, cache and subprocess counts |
| T20 | Same physical parameters but different legacy DFE action in AC | Same canonical physical key, no fictitious impact |
| T21 | Invalid spec JSON: unknown keys, bool/string/NaN, negative, reversed range, inconsistent bitrate/UI/Nyquist | Central config validation fails with actionable errors |
| T22 | Saved design reused from different run/spec; missing new report; parallel execution collision | Explicit mismatch/no successful archive; no stale report |
| T23 | End-to-end run/archive and report after real simulation | No missing-import crash; unique immutable run, figures from same raw data |
| T24 | Nonphysical bias despite SPICE convergence | Physical validity false independently of numerical success |
| T25 | Renderer supplied historical/synthetic/unverified data | Explicit labels, no research pass claim, no fabricated curves |

## G5 — Channel and receiver
- [ ] At least one validated physically meaningful loss channel and multiple documented profiles; compare channel only, CTLE only and CTLE+DFE with same transmit signal, loading and normalization. Validate Touchstone/import or distributed model against independent transfer/pulse response and passivity/causality checks appropriate to model. Record data license.
- [ ] Recursive one-tap DFE known-answer tests and realistic latency/sampling/threshold, separate oracle vs fixed vs trained adaptive. Training/calibration not reused as held-out test. Transmitted bits used for labels/training only, never secretly as feedback.
- [ ] Longer independent bit sequences (PRBS7 only smoke), state sample count, startup discard, eye percentile definition and sampling phase; noise/jitter/offset modeled and scope explained. BER estimate/error count and confidence interval; no claims at BER 1e-12 without justified tail model/measurement. No zero BER from zero errors. Hardware DFE not claimed unless transistor-level circuit/timing/power tested.

## G6 — Optimizer validity and comparative experiments
- [ ] Canonical evaluator confirmed identical for analytical, random/LHS, DE, BO, PPO; independent unit tests on PPO (log probs, GAE, gradients, truncation, seeding, known environment). Remove AC-invisible DFE dimension. Baseline and PPO topology/PDK/fidelity/constraints/metrics identical.
- [ ] Preregister seeds and budgets (suggest ≥10 independent seeds/method, justify changes BEFORE results), equivalent tuning/resources. Count all actual candidate-corner-analysis attempts, cache and wall/CPU cost, reset/local/refinement, offline training. Budget enforcement stops before exceeding quota, final validation counted/reported separately and consistently. No compare first 45 CSV rows as 45 simulations.
- [ ] Record all candidate origins and policy checkpoints; distinguish reset, learned action, local search and external saved design. Demonstrate trained policy vs random/untrained and PPO+refinement vs local-only. Robust failures not dropped or rewarded; no hidden infeasible candidate selection.
- [ ] Report feasible success rate, best feasible objective vs cost, worst corner, distribution/uncertainty, time and failure count, Pareto tradeoffs and negative results. Physics-constrained vs unconstrained, nominal vs robust, low/full fidelity ablations. Held-out specs/channels if generalization claimed. No superiority claim without evidence; if BO wins, report it.

## G7 — PVT and mismatch
- [ ] Exact expected 45 unique triples for legacy grid if adopted (TT, SS, FF, SF, FS × 0.95/1/1.05 Vnom × 0/27/125°C), actual official PDK corner models and all analyses; justify passive/process assumptions and corner coverage. Require physical, metric, provenance and coverage validity at every passing corner. Include worst metrics/failed corners. Fixed/adaptive DFE clearly stated. Partial screen never signoff.
- [ ] Genuine PDK-supported statistical mismatch/global process simulations, record model switches/distributions/sample size/seeds, failures and binomial confidence intervals; if PDK feature unsupported, mark blocked and avoid yield claims. Distinguish PVT coverage from yield. No invented Monte Carlo data.

## G8 — Physical design (required only for physical claims)
- [ ] Canonical schematic and actual layout in supported tools with matched devices, PDK passives, realistic geometry and bias. DRC and LVS logs, extracted netlist and measured area, post-layout re-evaluation of DC/AC/transient/noise/HD3/PVT with comparable settings. Explain parasitic effects and model limits. No foundry/production signoff implication from open-source verification. If deferred, label schematic-only in README, report and demo.

## G9 — Release, demonstration and independent reproduction
- [ ] Clean checkout setup, actual working CLI plus optional UI, demonstrates one real valid nominal design (if feasible) and one intentionally invalid case with logs, netlists, actual simulation status and downloadable evidence. Demo reproducibility command, versioned data; any archived example explicitly cached, any synthetic illustration labeled.
- [ ] Raw data and complete per-analysis logs, run manifests/hash validation and actual generated figures/CSV/JSON tied to immutable run IDs. Recompute metrics independently; fresh rerun from clean environment agrees within preregistered tolerance. Report exact commands, system, durations, commit and model hashes. Document nondeterminism and numerical sensitivity.
- [ ] Independent audit not by sole trust in implementing agent: re-read source and all claims, recompute metric from raw, execute failure injection and representative fresh circuit runs, review license and literature. Keep unresolved issues visible, no premature 'complete'.
- [ ] Professional README, theory/derivation, methodology, experimental protocol, architecture, installation, test instructions, results incl. failures, limitations, demonstration, changelog, verified BibTeX, CITATION.cff, attribution/third-party notices and MIT license for authorized original code. Real logical commits, no history fabrication. Preserve main, request owner review before merging. Do not claim best project or publication acceptance.

### Release policy
G0–G7 and G9 required for a complete simulation-based research release; G8 optional only if scope explicitly excludes physical verification. If required gate fails, publish only a clearly scoped interim/negative research result with blockers. Never upgrade a historical/synthetic pass to verified. Record exact commit, artifact links and review outcome for each checked item.

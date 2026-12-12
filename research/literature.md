# Literature, hypotheses and a reproducible numerical check

**Review date 2026-12-12 UTC.** The closest accessible comparison is a
technical report on a 5 Gb/s SKY130 equalizer [R21]. It already combines
operating-point checks, PPO, refinement and PVT evaluation. Attributing a
result to any one of those components requires controlled comparisons. The
open question here is whether using physics and variation information **during
search** improves the rate of independently verified feasible designs under
a fixed budget. Novelty and feasibility remain open.

## Search and scope

The starting register is [RESEARCH_REFERENCES.md](../RESEARCH_REFERENCES.md).
The same IDs are used here and in [references.bib](references.bib). The
environment denied an arXiv PDF request for R01 (HTTP CONNECT 403, including
a retried request). The active network policy allowed GitHub. I used the
public PMLR proceedings repositories, authors' project pages and upstream
model documentation. This is a targeted search with partial access. It does
not cover all IEEE, ACM, journal or recent preprint records.

* GitHub repository queries included `CTLE reinforcement learning`,
  `CTLE equalizer`, `sky130 CTLE`, `CTLE receiver`, `ctle spice`, `autoCkt circuit`,
  `analog optimization reinforcement learning`, `analog circuit sizing Bayesian`,
  `AnalogGym`, `GLOVA analog` and `PPAAS circuit`. Code search within
  PMLR volumes 32, 70, 80, 119 and 130 used author names and
  `constrained Bayesian`. R21's bibliography supplied additional leads.
* Include primary implementations with identifiable scope, direct circuit
  overlap or a specific equation, algorithm or test applicable here. Exclude
  unverifiable numerical comparisons and unrelated projects with similar
  names. Count duplicate repository copies once. In particular, two silQ
  repositories had identical README blob IDs. An empty search result does
  not establish absence of prior work.
* Page numbers in the methods table count from page 1 of each linked PDF.
  Reports R21 and R26 use printed page numbers. Each entry states the
  **sections actually checked**, even where complete files were available.
  No external circuit, training run or silicon result was reproduced.
  No paper PDF, external implementation or training dataset is redistributed.
  Source availability alone does not grant reuse rights.

## What the primary sources support

| ID and source | Material inspected | Scope and consequence |
|---|---|---|
| R01 [AutoCkt](https://github.com/ksettaluri6/AutoCkt/blob/a6c8a61d3dffb8b433f19251e135994a5b0f6ee4/README.md), R02 extension | README, setup through results. R02 is linked in the opening update. Neither paper text was available. | The instructions describe an op-amp task, 350 generated training specifications, 50 selected per worker and new validation targets. The README warns about sensitivity to seeds and specification generation. Separate training and deployment costs. The indicated legacy Ray/Conda workflow, Ngspice release-27 link and licensed Spectre path are distinct from this environment. No license grant verified for copying AutoCkt. |
| R06 and R22 [RoSE-Opt and RoSE](https://github.com/xz-group/RoSE/tree/50776688f9f0fd27f27fb8c7865c901c83e02bb4) | Authors' README sections on usage, citations and license, plus LICENSE header (GPL v3). Papers unread. | The repository instructs the user to find an initial point by BO, convert to a discrete index and seed RL training and deployment. Count initializer cost and compare against using that same start without RL. Cadence workflow not executed. |
| R21 [Hariharan, Sudunagunta and Gupta](https://github.com/siddharthsudun/nebula-analog-rl/blob/HEAD/report/silq_report_final.pdf) | Technical implementation report dated 15 September 2026, cover, pp. 1–4, Table 1 p. 5, §8 p. 7, §§9.2–10.2 p. 8 and references p. 9. | Schematic-level simulation, post-processed DFE, no extracted area or physical implementation. Close overlap with the target and optimizer. See comparison below. No independent validation of their runs or code license. |
| R23 [SkyWater Device Details](https://github.com/google/skywater-pdk/blob/7198cf647113f56041e02abf3eb623692820c5e1/docs/rules/device-details.rst#L4-L17) | 1.8 V NMOS model domain and [README status](https://github.com/google/skywater-pdk/blob/7198cf647113f56041e02abf3eb623692820c5e1/README.rst#L36-L49). | Verify VGS, VDS and VBS in [theory](theory.md) and the manual experiment independently of solver success. Upstream documents experimental preview status. See [notices](../THIRD_PARTY_NOTICES.md) for model licensing. |
| R24 [AnalogGym](https://github.com/CODA-Team/AnalogGym/tree/0a9d1390ade361e2b4a2d33181e22367edbb8afc) | README lines 1–65 and 83 through citation, LICENSE header (BSD 3-Clause). | Reported Ngspice/SkyWater AMP and LDO examples provide future cross-circuit checks. No CTLE benchmark inferred. README citation prose and BibTeX differ on year and one author's spelling, so the bibliography cites software pending publisher verification of DOI 10.1145/3676536.3697117. |
| R08 and R25 [OpenAI PPO implementation](https://github.com/openai/spinningup/blob/038665d62d569055401d91856abb287263096178/spinup/algos/pytorch/ppo/ppo.py) | Source lines 42–70 and 220–236, [reading list](https://github.com/openai/spinningup/blob/038665d62d569055401d91856abb287263096178/docs/spinningup/keypapers.rst#L33-L43), LICENSE header (MIT). R08 paper metadata only. | Recompute temporal-difference residuals, bootstrap cutoffs from the final critic state, use zero after genuine termination, and compare clipped and unclipped advantage terms for both signs. Check GAE paper [1506.02438](https://arxiv.org/abs/1506.02438) before attributing specific equations. |
| R09 [Differential evolution](https://doi.org/10.1023/A:1008202821328) | Seed DOI plus installed SciPy 1.17.0 `scipy.optimize.differential_evolution` docstring, reference 2. Paper unread. | Record mutation strategy, population, initial samples, repair, stopping and any polishing. An implementation using different defaults cannot be labeled an exact replication. |

R01 author initials and R08 citation initials were cross-checked against R21
references 11 and 3. R06 and R22 use the authors' suggested citations.
R15–R20 use proceedings metadata and PDF title pages where consulted. For
R15 the PDF explicitly identifies Zhixiang Xu, where the proceedings metadata
lists only Zhixiang. These levels of verification are unequal.

### Closest receiver comparison

| Quantity | R21 as reported | This study's v1 schematic question |
|---|---|---|
| Topology and technology | Source-degenerated CTLE on SKY130, Ngspice 47, 5 Gb/s NRZ, post-processed DFE | Explicit two-sink bridge, resistor-fed mirror, 250 fF per drain, nominal 1.8 V. Check actual deck and operating point. |
| Channel and precision | §6.1 names 14.83 dB channel loss and 8.920 dB requested boost. Table 1 reports 1.081 dB worst error. Exact launch, termination and loss plane not established by those figures. | Measure CTLE terminal gain separately from link transfer. Direct ideal gate drive in the manual experiment cannot establish channel compensation. |
| Qualification | §§5.1–5.4 describe TT training and post-hoc PVT and noise testing. §10.1 reports one of 22 selected candidates passed all 45 corners. | A corner pass fraction is conditional on selection. Preserve failures and separately evaluate how many proposals survive independent held-out validation. |
| Costs and electrical scope | §3.1 states 40,960 simulator steps for the frozen policy. §4.4 assigns target refinement to a local method. The requirements table lists a 15 mW cap. The inspected table does not establish a comparable measured supply breakdown. | Include reference bias in CTLE core power, state fixture exclusions, keep behavioral DFE power unclaimed and charge every simulator attempt to its origin. |
| Eye and area | §5.4 measures minimum logical one minus maximum logical zero under added noise. §10.2 reports no extracted area. | Report sample count and distinguish extrema from percentile eyes. Preserve the reference phase and training/test separation. No area comparison from proxy formulas. |

R21 PDF SHA-256 was
`3bb79c45a86547a1419d305889dbdc98b2945f923cc24f8a236f22af9fd2ce2b`.
This identifies the version consulted at a moving URL. R21 is an overlapping
project report with unverified performance claims, outside the peer-reviewed
methods set below.

[R26, Aryan, Shivhare and Anshu](https://github.com/RISCV-ui/nebula2026-analog-rl-sizing/blob/HEAD/report/nebula_analog_report.pdf)
is a second overlapping project report. I checked the cover, pp. 2–5
(§§2–5.2 and Figs. 1–2) and p. 14 limitations. Fig. 1 draws two resistors
to a common tail and one capacitor spanning the sources. For that drawing
the differential half sees 1/Rs + 2s Cs in admittance. This is different
from both Eq. (2) in [theory](theory.md) and the historical split capacitors.
Their §3 uses a separate worst corner per specification and penalizes missing
measurements. Fig. 2 describes a learned eye surrogate and five-corner
validation. The authors identify a single training seed as a limitation.
This extends the overlap to surrogate screening and corner-aware scoring.
No reported performance, netlist equivalence or code license was verified.
PDF SHA-256 was
`4dbca05d5566cc6b0c3b1e3caa46fe9dbdb0b66567917062b0efd33c2ad810c2`.

### Methods read from peer-reviewed proceedings

The methods below concern numerical optimization and policy calculations.
They provide no semiconductor, link or silicon evidence.

| ID and linked full text | Checked location | Consequence for experiment design |
|---|---|---|
| [R15 Gardner et al.](https://github.com/mlresearch/v32/blob/4f959ca831750bc12004b1028b5e1eb52e3f0219/gardner14.pdf) | pp. 3–5, §§3.1–3.2 and §4.1, Figs. 1–2 | Under conditional independence multiply expected improvement relative to the best feasible observation by probability of feasibility. Measured infeasible samples can inform the constraint model. Missing/malformed observations have no such numerical value. See fixture below. |
| [R16 Eriksson and Poloczek](https://github.com/mlresearch/v130/blob/e52e6a2aea4760e5679714fd6fc86fa956c25a2c/eriksson21a/eriksson21a.pdf) | pp. 3–4, §3 on constrained Thompson sampling and trust-region center selection | The sampled choice favors feasible solutions and falls back to minimum total violation when none qualify. Observed evaluations govern the region center. Normalize heterogeneous constraint units before aggregating violations. A missing corner cannot enter as zero violation. |
| [R17 Kandasamy et al.](https://github.com/mlresearch/v70/blob/aebc8c4f2f8842afe3cdb3012e94ac7bb090b844/kandasamy17a/kandasamy17a.pdf) | p. 5 Algorithm 1 and §3.1, p. 7 Fig. 3 caption | BOCA uses a cost and uncertainty filter for fidelity selection. The curves begin after target-fidelity queries. Show outstanding budgets with no full validation as unresolved. Discrete OP/AC/transient tasks do not automatically satisfy continuous-fidelity assumptions. |
| [R18 Takeno et al.](https://github.com/mlresearch/v119/blob/500846bfc432506177d62479931d030063010517/takeno20a/takeno20a.pdf) | p. 3 §3.1 Eq. (1), p. 4 §3.2, p. 7 §6.1 | Acquisition considers information about the highest-fidelity optimum per query cost. Measure correlations, rank reversals and wall time before defending an AC-only screen. No entropy-search implementation claimed. |
| [R19 Falkner et al.](https://github.com/mlresearch/v80/blob/5ae93ba31154a90939d377d5c5196e518e2519ff/falkner18a/falkner18a.pdf) | pp. 4–5, Algorithms 1–2 | BOHB retains random sampling and uses density estimates when enough budget-specific observations exist. Reserve blind checks of rejected candidates to estimate false rejections. Successive promotion between unrelated metrics requires its own validation. |
| [R20 Haarnoja et al.](https://github.com/mlresearch/v80/blob/5ae93ba31154a90939d377d5c5196e518e2519ff/haarnoja18b/haarnoja18b-supp.pdf) | Supplement p. 2 Appendix C, Eqs. (20)–(21) | For a = tanh(u), subtract Σ log(1−tanh² u) from latent log density. Store u to avoid inverting a rounded ±1. A fixed transform's Jacobian cancels in same-action old/new ratios but affects entropy. This change-of-variables identity is useful for PPO independent of SAC's learning rule. |

### Remaining primary-source gaps

The following are **metadata leads only** from the handoff. No pages were
read or numerical claims adopted. Confirm author lists, year, DOI and full
text before promoting them to the bibliography.

| ID | Link and purpose of next check |
|---|---|
| R02 | [AutoCkt extension](https://ieeexplore.ieee.org/document/9576505), verify bias and layout-aware evaluation. |
| R03–R05 | [Weighted improvement](https://doi.org/10.1109/TCSI.2017.2768826), [local BO](https://doi.org/10.1109/DAC18074.2021.9586172), [LoCoMOBO](https://ieeexplore.ieee.org/document/9580454). Extract actual feasibility rules, budgets and Pareto definitions. |
| R07 | [RSizing](https://ieeexplore.ieee.org/document/11240990), determine process sampling and failure treatment. |
| R10 | [Transversal CTLE](https://doi.org/10.1049/el.2017.3120), check architecture, termination, loading and gain reference. |
| R11 | [Mixed-signal receiver](https://doi.org/10.1049/el.2015.1318), recover DFE delay and BER test details. |
| R12 | [BiCMOS receiver](https://www.jstage.jst.go.jp/article/elex/17/5/17_17.20200009/_article/-char/en), isolate CTLE/DFE and system power and performance. A common feature size cannot establish device equivalence. |
| R13 | [TIA and CTLE](https://www.mdpi.com/2079-9292/11/10/1546), establish simulation versus measurement, topology and voltage planes. |
| R14 | Proesel and Dickson, two-stage CTLE with one-tap DFE, verify original publication from R10 bibliography. |

Additional citation leads in R21 p. 9 include Razavi's DFE article
[10.1109/MSSC.2017.2745939](https://doi.org/10.1109/MSSC.2017.2745939),
[GCN-RL](https://arxiv.org/abs/2005.00406), [DNN-Opt](https://arxiv.org/abs/2110.00211),
[GLOVA](https://arxiv.org/abs/2505.11208) and [PPAAS](https://arxiv.org/abs/2507.17003).
Prioritize global/local variation and PVT-aware sizing, plus a primary paper
showing an explicit two-sink source bridge and its transfer function. The
[derivation](theory.md) is independent. A systematic recent-literature search,
silicon comparison and published receiver reproduction remain open.

## Numerical reproduction and adaptation

Run from the repository root with [locked dependencies](requirements-linux-cp312.lock).

```bash
OPENBLAS_NUM_THREADS=1 python -m research.literature_benchmark
OPENBLAS_NUM_THREADS=1 python -m unittest discover -s tests -p test_literature.py -v
```

This is a **synthetic known-answer test only**. The script emits the full
uniform feasible-count vector and every adapted EI loss/constraint pair as
JSON. It never invokes SPICE or supplies data to receiver evaluation.
R15 §4.1, Simulation 2 minimizes sin(x)+y under sin(x)sin(y) ≤ −0.95,
with 30 paired evaluations. Use [0,6]² from Fig. 1 axes and radians.

An exact lower bound follows because any feasible point needs
|sin(y)| ≥ 0.95, hence y ≥ asin(0.95), and sin(x) ≥ −1.
Equality is attained at (3π/2, asin(0.95)). Thus the minimum is
0.25323589750337505. For a given x write s = |sin(x)|. The admissible
vertical length vanishes if s < 0.95. Otherwise it is
π − 2 asin(0.95/s), since the required positive or negative lobe lies
inside [0,6]. Divide the integral of this length over x by 36.
Midpoint quadrature at 100,000 subintervals gives p ≈ 0.01767613, hence
a uniform 30-draw no-hit probability of (1−p)³⁰ ≈ 0.58565.
The unit test checks the boundary and compares two quadrature resolutions.

* **Uniform baseline.** A single Python Random(0) stream supplies 1,000
  successive trials of 30 independent uniform pairs. The first trial had
  three feasible points. Across all trials 568 had none. This checks the
  baseline's behavior against an analytical distribution. R15's plotted
  draw had none. The actual random sequence used in that paper was not
  established.
* **Adapted constrained EI.** One 30-call test starts with the same first
  four points as trial one. It uses independent squared-exponential GPs
  with unit length and variance, means 3 and 0 for objective and constraint,
  and diagonal regularization 1e−8. Select the maximum constrained EI on
  a 61×61 grid without replacement, using feasibility probability alone
  before a feasible observation. Five feasible points were observed and
  the lowest feasible value was 0.3000767424358992. The authors describe
  marginal likelihood fitting in MATLAB. Our fixed-kernel grid version
  tests the calculation. The choices and regression values are development
  fixtures and cannot support a comparative claim.

The commands above were exercised under Python 3.12.14, NumPy 2.3.5 and
SciPy 1.17.0. All three unit tests passed. This exercise
does not reproduce an analog sizing benchmark or close G6.

## Falsifiable hypotheses for a future controlled experiment

No comparative experiment is preregistered here. Freeze the endpoint,
budget, design space, failure handling, validation grid, sampling splits,
seeds and statistical decision rule **before** any such study.

1. **Physics-informed proposals.** Under a common total budget, use of (1)
   through (4) from [theory](theory.md) to prioritize candidates increases
   the fraction of seeds that find a fully validated feasible design. Compare
   with unrestricted proposals in identical physical bounds. Apply the same
   safety and validation rules to both and record false exclusions by blind
   sampling from rejected candidates.
2. **Fidelity selection.** An OP then AC screen can reduce cumulative cost
   to first fully validated success. Compare to full evaluation per proposal.
   Include all failures, report censored runs still unsuccessful at budget,
   and plot success fraction versus both actual analysis count and compute
   time. A screen that cheaply rejects every candidate fails this test.
3. **Variation during search.** Screening a frozen subset of corners
   improves full-grid feasibility over nominal selection under the same
   cost cap. Compare the returned designs once each on the untouched
   validation set, report per-corner deficits, and make no yield inference
   from corner counts. Avoid selecting winners on the validation set.
4. **Learning versus refinement.** On prespecified held-out tasks compare
   PPO alone, untrained policy, PPO plus refinement, local-only search,
   analytical, LHS/uniform, DE and BO. Report how often each reaches the
   common acceptance endpoint. Give separate total and amortized costs,
   including all failed simulations, training and tuning. If the learned
   initializer adds no benefit over matched starts, report that result.

For each hypothesis, a zero or adverse paired difference counts against
the predicted direction. Report uncertainty and each seed's outcome.
A lack of feasible designs limits inference to failure analysis. Reduced
cost of estimates alone does not constitute improved validated performance.

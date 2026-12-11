# Repository instructions — instaEquilizer research rebuild

## Mission and scope
This is a serious academic analog/EDA research project, not a hackathon polish or resume exercise. Build a physically defensible, reproducible, independently testable automated sizing framework for high-speed continuous-time linear equalizers (CTLEs) using **real Ngspice and an authenticated SKY130 PDK**. Study whether physics constraints and multi-fidelity/variation-aware search improve sample efficiency and robustness versus conventional algorithms; PPO is a hypothesis, not a required winner. A 5 Gb/s NRZ receiver inspired by PCIe Gen2 is an initial target, not a PCIe compliance claim. Never promise novelty, state of the art, publication, silicon results or signoff without corresponding evidence.

Read `RESEARCH_MASTER_PLAN.md`, `AUDIT_REPORT.md`, `RESEARCH_REFERENCES.md`, `ACCEPTANCE_CRITERIA.md`, and `PROGRESS.md` first. These files encode the prior review and the owner's requirements. Audit assertions are leads to independently verify, not an excuse to copy old results. Acceptance criteria control claim eligibility.

## Branch and autonomy
- Work on `research-rebuild` or a topic branch derived from it. Preserve `main`, original history, and original evidence at commit `d95bd38cb1d4155a8b84fb13e8ac6dea59bcc362`. Never force-push, rewrite history, overwrite legacy evidence or merge to main without owner authorization.
- Inspect the current branch, uncommitted changes and existing work first. Work incrementally: implement, test, record results, commit actual changes, update PROGRESS. Do not stop merely after planning. On a time/usage limit, leave an honest checkpoint and exact next command. Do not pretend to have run a command that did not run. Work within sandbox permissions; never attempt to bypass them.
- Use small logical commits with clear conventional subject lines describing actual changes, not artificial microcommits or backdated timestamps. Use genuine configured authorship, preserve attribution, disclose AI assistance where required. No fake human authors, simulated activity or manufactured commit history. Do not commit credentials, proprietary models, private data or unrelated files.
- Make reasonable reversible engineering decisions independently and document rationale/assumptions. Ask the owner only for essential unavailable rights, credentials, original files, or irreversible decisions. If blocked, continue unrelated safe work; never silently substitute mock results.

## Non-negotiable scientific integrity
- Never fabricate, edit to improve, selectively suppress or mislabel any result, report, figure, citation, test, benchmark, simulator log or hash. Retain failures, infeasible configurations, timeouts and all declared seeds. Never use old files as fresh measurements. Synthetic data is permitted ONLY in explicitly labeled known-answer/unit tests or illustrative diagrams, not research evidence.
- Distinguish verified, failed, unverified, historical, synthetic and not applicable. Separate execution success, measurement validity, physical feasibility and spec compliance; use explicit statuses/reasons rather than overloaded booleans. Fail closed on missing, nonfinite, malformed, truncated, stale or incompatible data. A process exit code alone is insufficient.
- Do not claim a full PVT pass without exact unique expected corner set, verified model identity, valid operating points and measurements. PVT corners are not yield; no fabricated-silicon or layout claims. DFE behavioral power is not included in CTLE core power.
- A plot/CSV/JSON/hash manifest alone is not proof of simulation. Store immutable netlists, all raw outputs, individual simulator logs, versions, inputs, seeds, hashes, exit status and parent experiment links; generate summaries from those artifacts. Independently recalculate selected metrics. Never conflate source-file review with runtime verification.
- Do not optimize to broken metrics or loosen requirements after observing results to obtain a pass. Pre-register metrics, thresholds, splits and budgets. Changes require documented versioned rationale and reruns. Do not cherry-pick methods/seeds/corners. If the technology or target proves infeasible, report it; a revised target is a separate experiment.

## Toolchain and implementation
- Prefer Linux/container/CI for reproducibility; support macOS where practical. Pin Python dependencies, Ngspice version, Ciel/open_pdks build, SKY130 upstream revisions and all recursively included model hashes. Establish a documented setup script with exact commands; no arbitrary download URLs, unsafe install scripts, or secret leakage. Confirm legal redistribution rights. Use official SKY130 SPICE models through the supported build; no level-1 fallback in research mode. A smoke model must be unmistakably educational and separated in namespace/artifacts.
- Run actual `ngspice -b` subprocesses with explicit cwd, unique run IDs, timeouts, return status, full stdout/stderr per analysis, error/convergence checks and strict schema/coverage checks. Capture binary/version, model identity, configuration, source commit and dirty diff hash. Verify actual PDK loading using model/device characterization. No hardcoded success metrics.
- Establish independent RC analytical test and device characterization before full CTLE. First obtain a valid manual circuit with implementable bias sinks and correctly modeled passives, then build measurement layer, channel/DFE, and only then optimization. Use operating-point data (actual voltages, current, gm, gds, VDS/VDSAT where supported) not a constant headroom approximation. Require physical DC and transient operating limits; do not assume strong inversion or saturation without appropriate model evidence.
- Shared canonical evaluator, bounds, netlist, measurement, objectives and experimental protocols for every optimizer; no different topology, sampling, corners or hidden evaluation budget. Count actual analyses/candidate-corner evaluations, subprocesses, cache hits, resets, refinement, final validation and offline training cost separately. Keep optimizer, simulator, constraints, measurements, reporting and UI decoupled.
- Use tests (unit, known-answer, negative, integration, regression), typed configs, clear units, small modules, documented public APIs, deterministic seeds, structured error handling, portable paths, lint and CI. Never skip failing tests to achieve green CI. Optional expensive jobs may be explicitly marked not run, not passed.
- Live demo must run actual simulation, show successful AND failed cases, raw netlists/logs/metrics with provenance, and export evidence. Cached examples must have clear labels and authentic run IDs. No charts invented to decorate demo. LLM wrapper optional only, never authoritative validation.

## Documentation and licensing
- Write human-readable concise engineering docs with real derivations, diagrams and citations to primary papers/official documentation. Do not claim papers read in full when only metadata was inspected. Record page/equation/figure, methodology, implementation vs measured silicon, reproduction results and applicability. Verify bibliographic details and licenses; cite reused code/datasets. Maintain references.bib, CITATION.cff, changelog, limitations, install/reproduce instructions, architecture, experimental protocol and contributor acknowledgements.
- Owner requests MIT licensing for original project code. Check authorship and contributor consent first (original work appears collaborative); preserve third-party notices and licenses. If rights are not verified, prepare proposed MIT text but explicitly flag approval blocker; do not falsely relicense external materials. Do not copy copyrighted papers or restricted models into repository.

## Completion
Follow gates G0–G9 in ACCEPTANCE_CRITERIA.md. A schematic-level release may be valid with G8 (layout) explicitly deferred and no physical claims. No publication guarantee. At end of every session, report completed tests with commands/results, artifact IDs, unresolved failures, commit IDs and next action in PROGRESS.md. Provide a separate independent audit checklist before requesting final review. Quality priority: correctness > reproducibility > electrical performance > research contribution > presentation.

## Recommended model allocation and task handoffs

For the user's ChatGPT Plus budget, the proposed workload split is roughly 75% routine implementation on GPT-6.2 Sol and 25% critical research/design/review on GPT-6.3 Astra, if available. This is not a quota reservation or an automatic routing mechanism.

| Work package | Suggested model | Reasoning effort |
| --- | --- | --- |
| Environment, inventory, structure and provenance | GPT-6.2 Sol | Medium |
| Literature, analytical derivations and research hypotheses | GPT-6.3 Astra | High |
| CTLE topology, transistor sizing and physical feasibility | GPT-6.3 Astra | High |
| Ngspice integration, measurement fixes and automated tests | GPT-6.2 Sol | High |
| Channel and recursive DFE implementation | GPT-6.2 Sol | High |
| Optimizer implementation and equal-budget benchmarks | GPT-6.2 Sol | High |
| PVT, mismatch and reproducibility infrastructure | GPT-6.2 Sol | High |
| Documentation, licensing and demonstration | GPT-6.2 Sol | Medium |
| Independent scientific and engineering audit | GPT-6.3 Astra | High or highest available |

Use standard speed. If the interface supports per-agent model selection, assign work accordingly; otherwise the user chooses the model for each successive task. At each handoff, record the current commit, tests and evidence, open blockers and next work package in PROGRESS.md. Follow dependency order and the acceptance gates; separate independent review from implementation. Do not assume unlimited execution time or that changing models resets the usage allowance.

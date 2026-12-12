# Research reconstruction progress

## Initial handoff — 2026-12-12

Original repository: https://github.com/Lakshya-t/instaEquilizer
Original main snapshot: `d95bd38cb1d4155a8b84fb13e8ac6dea59bcc362` (two historical commits). Requested working branch: `research-rebuild`. The ChatGPT GitHub integration could read the repo but branch creation returned HTTP 403 `Resource not accessible by integration`; six handoff files prepared locally for owner/Codex to add. No simulator, source correction, GitHub commit or branch creation was verified in the handoff turn. Do not confuse these planning documents with implementation or validation.

### Verified in prior review (not newly executed simulations)
- Full tracked inventory retrieved: 31 files, 15 Python scripts; no recorded Actions runs at inspection. Source retrieved, targeted analysis done; full formal line-by-line audit remains incomplete. Binary PDF/demo not fully reviewed.
- Released 45-row CSV/JSON internally consistent; 45 distinct PVT triples; 180 unique recorded raw hashes, original raw files missing from Git. Existing numeric predicates independently recomputed 45/45. 15 negative proxy margins, 23 eye-height reductions after DFE. Not authenticated SPICE results.
- Analytical legacy KVL headroom contradiction under balanced assumptions, topology mismatch baseline/PPO, path-based PDK check, nonrecursive DFE, per-corner in-sample tap search, incomplete noise/HD3 validation, failure filtering, budget accounting, missing shutil import, evidence recovery trust. See audit A01–A35. Prior numerical counterexamples must be rerun from explicit fixtures; not proof of reported data fabrication.
- Seed literature list publisher records checked; full-text review, reproduction and novelty survey pending.

### Gate dashboard (all OPEN)
| Gate | Status | Evidence required / next action |
|---|---|---|
| G0 | OPEN | Confirm branch; audit exact SHA and original claims; preserve legacy and authenticate available artifacts; protocol/licensing |
| G1 | NOT_RUN | Set up pinned Ngspice/official SKY130, actual RC test and device characterization |
| G2 | NOT_RUN | Legacy `.op` reproduction and physically realizable manual CTLE |
| G3 | NOT_RUN | Derivation and independent analytical/AC verification |
| G4 | NOT_RUN | Implement and execute negative and known-answer tests T01–T25 |
| G5 | NOT_RUN | Realistic channel, recursive DFE, held-out receiver tests |
| G6 | NOT_RUN | Common evaluator and controlled multi-seed benchmarks |
| G7 | NOT_RUN | Verified PVT and mismatch experiments |
| G8 | NOT_RUN | Optional layout/DRC/LVS/PEX, no physical claim otherwise |
| G9 | NOT_RUN | Clean reproduction, genuine demo, documentation, licensing and independent audit |

### First Codex task (execute, not just plan)
1. Confirm `git status`, current branch and original SHA, read all six handoff docs. If branch missing, create `research-rebuild` from main without touching main, or use topic branch and PR to intended branch. Never force-push or overwrite user changes.
2. Inspect repository and reproduce audit A01–A35; create machine-readable issue-to-test register, label historical README claims unverified on working branch. Preserve exact original commit. Confirm available original raw data; if absent, record blocked historical recovery and proceed with new independent experiments.
3. Verify tooling with `command -v ngspice`, `ngspice -v`, `python --version` and exact dependency versions. Build/install pinned trusted official SKY130 if environment/network permits; inspect model include graph and verify load. If blocked, record exact error and run independent pure-Python known-answer tests, not fake SPICE.
4. Start with minimal real RC test and original CTLE `.op`; reproduce HD3/noise and robust ranking failures with deterministic tests. Fix measurements only after establishing failing fixtures. Work on physical circuit before optimizer. Commit actual changes in logical increments; update this log with commands, results and artifact IDs. Continue sequentially as limits permit.
5. On completion of a task, leave a precise checkpoint. Subsequent session: verify last work against tests, then resume earliest incomplete gate. No work is done merely because it is listed here.

### Known blockers and owner decisions
- Historical WSL raw outputs under `/mnt/d/nebula_hackathon/results/rl_optimization/{reused_pvt,reused_nominal}`; original training histories/checkpoints and full logs unavailable in Git. Ask owner only if recoverable; missing data does not justify invented results.
- No Ngspice/official PDK runtime verification in ChatGPT handoff. Codex environment must establish it. Cloud access/time/usage may limit tasks; persist state and do not claim autonomous multi-day execution.
- Branch write permission blocked in ChatGPT connection; owner can use authenticated Git or Codex PR workflow. No verified MIT rights from all contributors; owner requests MIT for original code, confirm consent and third-party licensing before applying.
- Novelty, best algorithm and 5 Gb/s feasibility not established. Target, topology, layout extension decisions are provisional until protocol/literature and actual measurements.

## Session log template (append, don't erase historical entries)
```
UTC date / agent or contributor / branch / starting SHA:
Gate and audit IDs worked on:
Files changed and rationale:
Commands run (exact) / tool versions / exit codes:
Tests passed / failed / skipped / not run, with reasons:
Simulator executions / artifact IDs, paths and checksums:
Results with units, limitations and independent verification status:
Decisions, protocol versions and reference IDs:
Commit SHA(s) / PR link:
Remaining blockers, failed criteria and owner input needed:
Next exact command or task:
```

## Claim ledger template
| Claim ID | Claim | Evidence class | Commit/model/config | Raw/artifact ID | Independent check | Status |
|---|---|---|---|---|---|---|
| LEGACY-01 | 45/45 legacy numerical threshold pass | historical recovered summaries | original SHA; PDK unknown | docs/evidence JSON/CSV | arithmetic checked; no raw | UNVERIFIED electrical |
| NEW-01 | Real physically feasible CTLE | new actual Ngspice only | TBD | TBD | TBD | NOT_RUN |

## Handoff update

The user reports a published Codex cloud environment; the setup screenshot reports Python, CPU PyTorch, Ngspice and official SKY130 models installed, a short PPO run completed with both screened electrical corners failing, and a missing shutil import workaround. Treat these as onboarding observations, not independently verified results. Recheck exact tool/PDK versions and hashes, reproduce on the research-rebuild branch and remove any workaround by fixing source code. Follow AGENTS.md for model allocation. No scientific gate is closed by environment setup.

## Current execution — 2026-12-12 UTC / research-rebuild

- Starting commit `578aee5f60c93a27a645545f7bf254355ac37ad7`. The existing checkout lives at `/workspace/instaEquilizer`. Origin fetched only `main` under its original local refspec. After explicitly fetching the existing remote research branch, added its refspec and switched with upstream tracking. `origin/main` remained at `416a4be4e0d146f5c081f70311830ef653b991f7`.
- Read all six handoff files. Available model overrides support the requested allocation. Sol covers forensics, PDK/device checks and measurement implementation. Astra covers literature/theory and manual circuit sizing. Independent release review remains pending.
- The configured commit identity is retained. `93dc1e6` scopes the README and freezes RC tolerances before taking results. Historical original SHA `d95bd38cb1d4155a8b84fb13e8ac6dea59bcc362` remains reachable. The original WSL path is absent on this computer. Its 180 historical hashes still lack matching bytes and run context.
- Existing tool verified at `.venv/usr/bin/ngspice`: 44.2 with KLU, Debian package `44.2+ds-1` amd64, binary SHA-256 `5854f6506e3e54e0553b687401a5d82aec82229c2c28a93b7eb37b6e079dda84`. Python 3.12.14, Debian 13.7. A trusted FOSSi Ciel release and official upstream primitive revision were located, and the installed inputs are being verified separately.
- `python3 -m research.instaequilizer.rc --ngspice .venv/usr/bin/ngspice --output results/research` exited 0. First actual run `rc-080a511398d64eb4b2385434e808164b` retained under `results/research/`. 401 rows, maximum differential source error 6.13e-17 V, magnitude error 3.86e-15 dB, phase error 1.06e-14 degrees, and cutoff 159161270.843 Hz (relative error 3.98e-5). This verifies the ideal RC case only.
- `NGSPICE_EXE=.venv/usr/bin/ngspice python3 -m unittest discover -s tests -p test_spice.py -v` exited 0 with nine passing tests, zero skipped. Includes actual ideal RC simulation and synthetic fault injections for T01, T03–T05, T11 and T13. These tests cover the runner and AC schema subset of the acceptance criteria.
- G0/G1 remain open. Next run the official PDK verifier and device characterization, then the manual CTLE with physical bias and explicitly labeled adverse case. Retain all actual logs and per-analysis manifests.
- Historical audit work independently checked the exact 31-file/15-Python tree, original SHA-256 blob inventory, all 45 distinct historical triples, 180 distinct recorded hashes, CSV/JSON correspondence, and published numerical predicates (45/45 under the original arithmetic). Fifteen rows have a negative proxy margin and 23 eye heights decrease after legacy DFE. These are historical arithmetic checks. The historical report's 12 pages were extracted and reviewed; 28 video frames sampled every 10 seconds. Audio and between-sample frames were outside this review. The issue register `research/audit/issue_register.json` records A01–A35 with evidence scope and open dispositions. It is not exhaustive electrical or execution-path certification.
- The audit fixtures reproduced A03 path-based model spoofing, A04 −20 dBc measured as about −648 dBc, A05 NaN becomes 0 Vrms, A06 impossible full metrics accepted, A12 PWL-only combined deck, A16 config type inconsistencies, A18 different cache keys for the same AC deck, A20 incomplete candidate outranking complete candidate, A21 one-corner signoff selection, and A24 missing `shutil` at archive time. These are isolated tests of the original Python code. A01 independently gives a 1.522824791 V balanced resistor burden versus 1.2 V VDD.
- `scripts/fetch-research-tools.sh results/pinned-tools --with-pdk` exited 0. Debian Ngspice package and executable plus both FOSSi Ciel assets matched pinned hashes before extraction. Separately checked the RC raw-data KCL residual of 4.10e-16 (relative to equivalent input current) from the original run with `python3 -m research.instaequilizer.evidence results/research/rc-080a511398d64eb4b2385434e808164b --independent-rc`. Manifest SHA-256 `1e5d57edf478b75f1c0a76fa3f409e37957021677a71fd608adf1f635cfdb124`. Three evidence export, manifest digest and isolated concurrent-run tests passed.
- MIT text is staged as a proposal only. Written authorization and scope from the original rights holders remain unresolved. Original attribution is preserved in README, citation metadata and the immutable history.

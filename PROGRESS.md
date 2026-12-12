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

## Milestone checkpoint — 2026-12-12 UTC / research-rebuild

- Commits `a10d066`, `33b9634`, `dc33bd7`, `bae7b45`, `4b012da`, `bed5580` and `74146fb` add authenticated inputs, theory and literature, manual CTLE, calibrated metrics, passive channels and recursive DFE, device characterization and separate CI jobs. GitHub Actions execution is unverified at this checkpoint.
- Authenticated official FOSSi Ciel SKY130A release `ff08c23db8359afce3f134c454e7930586d0641c`. Lock SHA-256 `9ffef488091d428fc4b81e376f9e2ef8fa67b9545f95358d956c00974f8b0532`. Each corner selects 170 files. A real Ngspice 44.2 TT operating-point trace independently matched all 319 pre-read model files. A tampered unselected model include also failed authentication.
- Device protocol v1 completed 14 real, valid DC sweeps, with 7 passing gate checks and 7 failing preregistered drain checks. V2 retained that outcome and replaced the incorrect signed-charge-derivative rule with conservation checks and a conditional current guard under above-threshold bias. Fresh v2 runs passed 14/14, each with 151 points for each of four profiles. See `research/device-protocol-v2.md` and the `device-v2-*` run manifests.
- Historical A01 rerun `legacy-op-2076e61ba25c40e0bcc45162ab9c1079` completed with the final model lock and valid measurements. The tail was −0.926632845 V and its ideal sink delivered 3.163358943 mW. Independent resistor KCL and VDD power recomputation with `python3 -m research.instaequilizer.evidence <run> --independent-legacy-op` confirmed those measurements. This is a fresh physical counterexample, separate from the unavailable historical run.
- The nominal 1.8 V bridge CTLE, experiment `bridge-v1-0b3918cc5aa04ea6a1cee1bd33e98027`, passed DC and a 2.5 GHz, 100 mV peak differential tone screen. Operating point consumed 3.93044 mW including bias. AC measured 3.64656 dB boost at 1.7378 GHz and +2.35257 dB absolute Nyquist gain. Tone average was 3.93123 mW with at least 118.28 mV of modeled VDS−VDSAT reserve. The 1.2 V sensitivity case passed DC alone and puts the fixed input common mode at the supply rail.
- Formal M4 aggregate `bridge-measure-v1-fc25cd9b0c714b13a1e899bcca9b3fa9.json` exited 0. At 2.5 GHz, HD3 was −55.09915 and −55.09102 dBc at the two time resolutions (0.00813 dB apart). Calibrated CTLE input/output noise was 0.300673/0.334282 mVrms over 100 kHz–2.5 GHz. The standalone resistor thermal reference agreed with analytical RMS and PSD within a maximum relative 3.46e-5. Receiver performance and full specifications were outside these tests.
- Passive channel runs `channel-lower-loss-58335a51d2f2446c90a2565adb5d7ad4` and `channel-higher-loss-81827471e82b4d54af5670c222541ac4` each produced 301 valid AC points and verified the matched scattering matrix against an independent ABCD calculation. Nyquist losses were 1.6473 and 6.0205 dB. Recursive DFE and independent train/test fixtures passed. Linked receiver data remain pending.
- The exact 45-triple **OP/AC-only** screen completed as `bridge-v1-8e516c1c1fca4d258358b1f98e2567f1.json` (SHA-256 `a08600375fc3736a215b5c6ad534c4f021ba94b5fa882c9cda69cdda84ba06d0`). All 90 Ngspice analyses completed with valid measurement records. Five **OP failures** at 125 °C violated the preregistered current-sink compliance guard (SS at 1.80 and 1.89 V, FS at all three supply points). Forty OP records met the guard. Full PVT and mismatch/yield remain outside this run. The screen failed the all-corner physical criterion.
- On resume, `OPENBLAS_NUM_THREADS=1 NGSPICE_EXE=.venv/usr/bin/ngspice .venv/bin/python -m unittest discover -s tests -v` exited 0, 54 tests passed with no skips, including actual RC, passive channel and resistor thermal cases. The earliest research tasks are independent raw-evidence review, demonstrator archive and controlled linked receiver work. Comparative optimizer evidence depends on valid linked measurements and a frozen benchmark protocol. Astra circuit follow-up reported a ChatGPT usage limit with retry at 1:12 PM. Circuit evidence and the background screen survived the interruption.
- The checkpoint was pushed and verified with `git ls-remote`. `origin/research-rebuild` reached `719d37773d0609e326d54830e2b0cc9131b495cb`. `origin/main` remained `416a4be4e0d146f5c081f70311830ef653b991f7`.
- Archived the 135 sealed Ngspice runs and four aggregate files from the interrupted session under `research/evidence/`, including the failed runs and superseded device checks. Rechecked every archived byte against its local source after writing the ZIP. Archive SHA-256 `ab13852db0ae6b352f26a7a257980e2a00055b4cd2604274b52b481734c215f3`. The Git index records each run manifest digest. Model bytes are obtained separately from the pinned upstream.
- Fresh live demo from clean `16be471` and pinned tools exited 0. The nominal OP, AC and transient each completed with valid measurements. The independent legacy run completed with valid measurements and physical failure. Archive `ctle-demo-0bea062c89b6440a91fb814a37e9b339.zip`, SHA-256 `122cc3c3d7b0d6cb21187d7c9d38e7ba28fda1f575b3eb21f15553ba78e2008b`, lives in `research/evidence/`. Verified all four manifests from the clean commit, ZIP integrity, graph inputs and JavaScript syntax. The independent agent reproduced the four raw tables and metrics byte-for-byte against the first cohort. The demonstration covers nominal schematic behavior and the A01 failure.
- GitHub Actions at `c37d1e6` passed unit and ideal RC jobs. The authenticated TT gate sweep passed inside the PDK job. Its legacy check failed because a depth-one checkout omitted the immutable historical commit. `458344f` fetches full history for that job and adds raw evidence artifact retention. Recheck its remote workflow run after pushing.

## Linked receiver and bias revision checkpoint — 2026-12-12 UTC

- Corrected GitHub Actions run `48988679077` at `4c587a5` passed unit, real RC and authenticated SKY130 jobs. This includes a fresh TT device v2 gate sweep and the expected legacy physical rejection. The remote archive and workflow include the actual raw artifacts.
- Independent executable replay in `95847a9` verified 99 selected simulator runs including precisely 45 unique OP/AC pairs, plus the initial archive's 814 entries. Independent FFT-based HD3 was −55.099161 and −55.091020 dBc. Independent PCHIP-based noise integration was 0.300666 and 0.334278 mVrms input and output. Five prior hot-corner failures had minimum sink reserves of 43.178, 29.732, 41.978, 27.512 and 13.903 mV, all below the 50 mV threshold. `.venv/bin/python -m unittest research.audit.test_evidence_review -v` passed 3/3. See `research/independent-review.md`.
- Linked v1 experiment `link-v1-108dffbe989d4198a8f4205e1387d14f` completed six authenticated pulse and 32-bit direct transistor probes on two channels. Maximum transistor NRZ versus pulse-model error was 1.849 mV lower-loss and 0.254 mV higher-loss against a preregistered 2 mV limit. The 4,032-bit held-out blocks are pulse-derived. Clean seed 1729 center eyes for channel-only/CTLE/fitted DFE were 190.22/172.83/182.83 mV lower-loss and 115.45/147.04/147.04 mV higher-loss. Fixed +20 mV DFE reduced both eye heights. Each evaluated block had zero error observations at the declared phase, insufficient to rank BER or infer a general DFE benefit. Initial archived SHA-256 `e592f7d38389ec901a068814c38d553f19affde7e0dff95d42204ffd16942dee`. Four link regressions and independent raw convolution passed. A fresh repeat is tracked separately.
- Retest `bridge-bias-v2-67cac16f393549a0a9b9791d8d03c94c` changed only input common mode from 1.20 V to 1.30 V with the original 50 mV guard. All 18 runs completed with valid OP, AC and tone measurements. Six OP and six tone records met physical limits. The worst tested FS point at 1.89 V and 125 °C improved from 13.903 mV (v1 OP) to 92.971 mV (v2 OP) and reached 73.865 mV minimum during the tone. Nominal bias-inclusive power rose to 4.006 mW. The archive SHA-256 is `1e5fb88a495215e6095bc98d2acfa9d59dc36af0598ef85f4a8c98992d0b2653`. The v2 design still needs its remaining grid, linked tests, HD3 and calibrated noise. The full v1 cohort and all its failures remain intact.
- Optimization foundation `d5247f2` verifies strict specs, identical physical keys for legacy DFE actions, required-corner quality ranking, exact budgets, analysis and cache ledgers, and deterministic analytical/random/LHS proposals. Eight synthetic tests passed. The CTLE study still requires a validated real adapter, frozen spec/budget, DE/BO/PPO integration and comparative runs. Synthetic software fixtures do not establish circuit sample efficiency.
- Fresh M5 repeat `link-v1-1c1e5d11e4b04ffbb81f4cb496b54036` exited 0 and reproduced all six raw TSVs byte for byte and both profile-level aggregate objects. Archive SHA-256 `4259f5a81c96eb46df8b2b77b6234759f46c2d1fb7108b03eddec3f7e234c519`. Independent check reproduced 32 center-eye/error records and four short direct-NRZ residuals. See `research/linked-receiver-results.md`. The repeat ran the committed link implementation with no tracked diff. The manifests also record unrelated untracked bias work.

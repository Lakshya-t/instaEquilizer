# Historical evidence audit

The original snapshot is `d95bd38cb1d4155a8b84fb13e8ac6dea59bcc362`. Its tree contains 31 tracked files, including 15 Python files. The immutable Git tree and [SHA-256 inventory](historical_inventory.json) are the historical snapshot. They include the original report and video. The two original commits identify two contributors. The tree contains no license grant, so the authorship record alone cannot authorize relicensing.

The [issue register](issue_register.json) records A01–A35 against original paths and line numbers, with evidence status, remediation and the corresponding acceptance criteria. Its findings concern the original snapshot. Check current gate records before treating a mapped remediation as complete.

## Released summaries

All 45 CSV rows agree field for field with the JSON and cover the exact historical combination of five process labels, three supply voltages and three temperatures. Independent arithmetic reproduces 45/45 results under the original numerical predicate and checks each row's peaking arithmetic, proxy supply power and proxy VDS margin. The nominal row agrees with the selected-design JSON and rounded text summary. Fifteen corners have a negative proxy VDS margin, all at 1.14 V. Twenty-three reported eye heights decrease after DFE. The tap sweep maximizes the smaller normalized eye dimension, so an eye-height decrease can accompany an improvement in width.

The bundle records 180 unique SHA-256 digests over four supposed analyses per corner. The original Git tree contains no raw outputs, simulator decks, execution logs, training ledgers or policy checkpoints. The two recorded WSL directories under `/mnt/d/nebula_hackathon/results/rl_optimization/` were unavailable in the current environment. No hash could be checked against actual bytes. If those directories are recovered, copy them into immutable storage under appropriate access and rights, then verify the recorded hashes and match the original decks, model, simulator version, logs and training lineage to each claimed run.

At the historical nominal design, `I_bias/2 = 1.70691065 mA`. Under balanced branch current, normal forward conduction and negligible body current, each load and degeneration resistor together require 1.522824791 V. At 1.2 V, KVL gives `V_tail = -0.322824791 V − VDS`. This analytically falsifies positive tail compliance under those assumptions. A fresh operating-point reproduction can test the effects of the actual model and ideal source. It cannot authenticate the missing original outputs.

## Report and video

The 12-page PDF text was extracted and reviewed. The sections below refer to its own page numbers.

| Pages | Claim and evidence boundary |
| --- | --- |
| 2–4 | The archived nominal numbers and 45/45 count match the stored summary at its precision. The text already discloses raw-output recovery and a pre-layout area proxy. The 5 Gb/s target and numerical limits come from the legacy project config. The problem-statement document cited by the report is absent, so no independent trace to its requirements was possible. |
| 5 | The netlist fragment exhibits the split-to-tail topology. The official-model assertion cannot be authenticated from the delivered files. The original model path check accepts the educational Level-1 model in a matching path. |
| 6–7 | Real PPO code and the listed testbench sweeps exist in source. Seven actions include one dimension that does not change AC, and cached steps can return without a new simulation. The stated VDS-margin reward penalty has no implementation in the original score. HD3 and noise testbench descriptions describe intent. Executed measurements remain unverified. |
| 8 | The source and setup paths illustrate the design flow and wrapper. Dependency ranges and an unpinned simulator/model build leave the environment unresolved. The exact optimizer code can fail during archive generation with a missing import. |
| 9–10 | Nominal values round to the released table. The 4.10 mW value is VDD times configured tail current, and the 0.031 V margin is an arithmetic proxy. Per-waveform tap selection and nonrecursive raw-sample decisions limit the DFE interpretation. No exact raw waveform is tracked for recomputation. |
| 11–12 | All reported corner values and counts can be traced to the stored summaries. The original simulator, decks and actual per-corner measurements cannot be traced from those summaries. The report describes a schematic-level prototype with behavioral DFE and does not claim layout extraction or silicon. |

The original MP4 is 275.2 s, with 1920×1080 H.264 video and a stereo AAC stream. A 10-second visual sample produced 28 frames. OCR and direct review of selected frames found architecture and wrapper slides, the saved-design recovery screen around 2:10, a 48-action PPO chart around 2:30, a 45/45 PVT chart around 3:10, a 48-row equal-budget chart around 3:30 and the final numerical table from around 3:40. This was a sampled visual review. Audio narration, transitions between samples and direct run lineage were unverified.

The recovery screen explicitly calls its source a saved-design recovery. The equal-budget chart also says it is an uncontrolled runtime comparison. Its 48 plotted evaluations are CSV rows, which do not identify equivalent simulator work. The final table describes a “PPO-selected” candidate despite unavailable checkpoint and origin traces, and marks 2.03 dB gain at Nyquist as “PASS” against “Near target” despite no corresponding acceptance predicate. The archived numeric values match the legacy summary to their displayed precision. Physical validity, model authentication, measured gains, equal-budget performance and PPO attribution remain unverified.

## Reproduction

Run from the repository root. The first script uses the standard library. The second requires NumPy and exports only the exact original source blobs needed for the fixtures into an isolated temporary directory.

```sh
python research/audit/check_historical.py
python research/audit/check_historical.py --inventory | diff - research/audit/historical_inventory.json
python research/audit/reproduce_legacy_faults.py
python -m json.tool research/audit/issue_register.json >/dev/null
```

The legacy fault fixtures cover model-path authentication, harmonic coverage, noise payload validity, full metric scoring, combined-deck excitation, config types, AC cache identity, robust ranking, corner truncation and archive import. No Ngspice process ran in these fixtures. They reproduce defects independently of the original evidence files and make no inference of intent from missing provenance.

The report and visual sampling commands were `pdftotext -layout docs/instaEquilizer_Final_Submission_Report.pdf -`, `pdfinfo docs/instaEquilizer_Final_Submission_Report.pdf`, `ffprobe -v error -show_streams -show_format demo/demo_video_instaEqualizer.mp4` (stream and format fields filtered for audit), and the following extraction. Sample OCR used Tesseract and selected frames were inspected directly.

```sh
mkdir -p /tmp/insta-legacy-video
ffmpeg -hide_banner -loglevel error -i demo/demo_video_instaEqualizer.mp4 \
  -vf 'fps=1/10:start_time=0,scale=1280:-1' -q:v 4 /tmp/insta-legacy-video/frame-%02d.jpg
```

The audit maps original source files and identified issues. Reading source, running targeted fixtures and sampling the report and video do not establish exhaustive execution-path coverage. Historical artifact recovery, confirmation of the exact report/video run, and contributor consent remain open. The original files remain retrievable as Git objects.

## Additional wrapper finding

A high-resolution reinspection of the historical clip showed a discrepancy at 2:03. The displayed request asked for 5 dB peaking and power below 8 mW. The adjacent offline parser panel displayed a 3 dB target and 10 mW cap. The exact original offline parser, invoked today on the displayed prompt, produces 5 dB and 8 mW. This establishes a screenshot-to-source mismatch with unknown interaction or revision history. At 2:13 and 2:23, the recorded result was explicitly labeled saved-design validation from raw-output recovery, and the optimization status was idle at 2:13. The video service confirmed an audio track, which was unavailable for content review.

A separate isolated fixture reproduced A36 against the original wrapper. A request for 5 dB peaking with `power < 8 mW` and `noise < 1 mVrms` retained the default 15 mW and 1.5 mVrms caps while setting peaking to 5 dB. The only note describes peaking. Replacing the comparison signs with the word `below` produces both requested limits. This is a confirmed parser defect. It does not explain the recorded screenshot. The research CLI uses a typed configuration and bypasses the historical wrapper.

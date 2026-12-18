# Archived simulator evidence

The initial reconstruction archive contains 135 sealed Ngspice runs and four aggregate files from the 2026-12-12 Cloud experiments. It includes the superseded lock and exploratory runs under their original identities, both device-protocol versions including failed checks, the exact OP/AC screen and each of its five physical failures. Run manifests record source revision, dirty identifiers where present, model hashes, simulator version, execution status and all payload digests. The archive contains no PDK model files. The PDK path recorded in a deck is the original invocation path.

Verify the archive digest against the committed [index](initial-reconstruction-index.json). Extract into a new local directory when inspecting the run files.

```sh
sha256sum research/evidence/initial-reconstruction-2026-12-12.zip
python3 -m zipfile -e research/evidence/initial-reconstruction-2026-12-12.zip results/checkpoint
python3 -m research.instaequilizer.evidence \
  results/checkpoint/legacy-op-2076e61ba25c40e0bcc45162ab9c1079 --independent-legacy-op
```

The ZIP records earlier executions. Use the commands in each protocol to produce fresh measurements. See [progress](../../PROGRESS.md) for gate status and result boundaries.

## Clean-source live demo

[Demo archive](ctle-demo-0bea062c89b6440a91fb814a37e9b339.zip) records four fresh runs on clean commit `16be471`. SHA-256 `122cc3c3d7b0d6cb21187d7c9d38e7ba28fda1f575b3eb21f15553ba78e2008b`. Download and extract the archive, then open `report.html`. The directory contains the CSV-style raw measurements, per-run manifests and both simulator log streams.

## Receiver and manual bias revision

- The [first linked receiver archive](link-v1-108dffbe989d4198a8f4205e1387d14f.zip) contains six authenticated Ngspice probes, exact preregistration, direct-transient envelopes and separately labeled held-out pulse-model measurements. [SHA-256 index](link-v1-108dffbe989d4198a8f4205e1387d14f-index.json)
- The [bias revision archive](bridge-bias-v2-67cac16f393549a0a9b9791d8d03c94c.zip) contains the 18 Ngspice runs for TT nominal and the five former hot failures, including OP, AC and tone. [SHA-256 index](bridge-bias-v2-67cac16f393549a0a9b9791d8d03c94c-index.json)
- The [linked receiver repeat](linked-receiver-v1-1c1e5d11e4b04ffbb81f4cb496b54036.zip) reproduces all six raw captures byte for byte. The package includes the parent manifests, exact pre-result protocol, viewer-independent convolution check and measurement replay inputs. [SHA-256 index](linked-receiver-v1-1c1e5d11e4b04ffbb81f4cb496b54036-index.json)
- The [revised-bias nominal receiver archive](linked-receiver-v2-89b12f531f144e969dc042729728073e.zip) contains four distortion and noise analyses plus six linked pulse and short NRZ probes. The linked directory retains the declared calibration, held-out results and preregistration. The six-point bias archive above supplies the exact operating-point parent. [SHA-256 index](linked-receiver-v2-89b12f531f144e969dc042729728073e-index.json)
- The [revised-bias grid archive](bridge-grid-v2-1d663e19bae04f15b1c872003e1d9651.zip) contains all 90 OP and AC runs and the six earlier tone runs needed to recheck the reused parent. All 45 operating points passed the physical guard. The independent replay documents 14 completed dynamic gmin recovery messages. [SHA-256 index](bridge-grid-v2-1d663e19bae04f15b1c872003e1d9651-index.json) · [Results](../bias-grid-results.md)
- The [v1 statistical model probe](statistical-model-support-v1-8d08d0acdd9a453892b0c7e9f4cc8b99.zip) retains 12 paired-NFET attempts. Eight produced valid deterministic or local mismatch operating points. Four global-process executions failed at the preregistered geometry. [SHA-256 index](statistical-model-support-v1-8d08d0acdd9a453892b0c7e9f4cc8b99-index.json) · [Results](../statistical-results.md)
- The [conventional optimizer pilot](bias-screen-pilot-v1-clean.zip) retains all 120 independently reconciled search and validation analyses. [Results](../bias-pilot-results.md)
- The [clean hot-corner rerun](bridge-stress-v2-53b5807d6a7d41cd9d4d1f30a20404ea.zip) retains both distortion capture resolutions and the calibrated differential noise result. [Results](../bias-stress-results.md)
- The [complete supported-geometry statistical repeat](statistical-model-support-v2-405b9c00fb3d443189f06c3c9df250a9.zip) retains all eight valid device probes, exact seed logs and independent current replay. [Results](../statistical-results.md)
- The [trained/untrained PPO pilot](ppo-bias-screen-pilot-v1-clean.zip) retains 72 raw analyses, exact checkpoint bytes, training rewards, deployment actions and all cost ledgers. [Results](../ppo-pilot-results.md)
- The [whole-CTLE local mismatch archive](bridge-v2-local-mismatch-op-v1-f2f1b82897ba444e8dcccadff70dc641.zip) retains eight nominal DC analyses with 68 per-device model records each and an independent Decimal replay. [SHA-256 index](bridge-v2-local-mismatch-op-v1-f2f1b82897ba444e8dcccadff70dc641-index.json)
- The [extended v2 held-out pulse-model replay](nominal-v2-heldout-pulse-replay-v1.json) records the frozen calibration, new seeds and 131,072 scored positions per condition. [Results and uncertainty](../heldout-receiver-results.md)
- The [direct-drive grid checkpoint register](../full-stress-checkpoints.md) links independently verified process slices from the ongoing 45-corner HD3/noise cohort.

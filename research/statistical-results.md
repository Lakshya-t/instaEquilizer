# SKY130A statistical model support results

## V1 at W = 4 µm and L = 0.5 µm

The [preregistered probe](statistical-protocol.md) invoked pinned Ngspice
44.2 on authenticated SKY130A for all 12 planned cases, using three
distinct seeds and one repeat per section. Eight operating points were
valid. Four `mc` invocations failed before producing an operating point.
Each section's log reported the requested seed.

| Section | Valid OPs | Pair-current result | Distinct-seed result | Raw repeat | Verdict |
| --- | ---: | --- | --- | --- | --- |
| `tt` | 4/4 | Exactly equal at 76.282227 µA per device | Zero mean-current range | Identical | Verified |
| `tt_mm` | 4/4 | Absolute differences of 0.267205–3.235378 µA | Signed difference range of 2.968173 µA | Identical | Verified |
| `mc` | 0/4 | No valid current | Unmeasured | No raw rows | Unverified |

All four `mc` seed attempts exited with code 1 and reported
`could not find a valid modelname` on the first NFET. The authenticated
`mc` closure selects `sky130_fd_pr__nfet_01v8.pm3.spice`. Source inspection
found seven bins with length intervals containing 0.5 µm, none with a
width interval containing 4 µm. The authenticated `tt` and `tt_mm`
closures select `sky130_fd_pr__nfet_01v8__tt.pm3.spice`, which has
applicable bins. The model difference is consistent with the logged
error and blocks the global-process assessment at this geometry.

The `tt_mm` measurements demonstrate repeatable, seed-dependent local
mismatch for this pair under the tested bias. The three distinct seeds
and one repeated seed are a behavior check. CTLE variation, yield and
combined statistical coverage remain unverified.

All 12 original decks, logs, manifests and available raw files, along
with the exact protocol and a separate Decimal replay, are in the
[archive](evidence/statistical-model-support-v1-8d08d0acdd9a453892b0c7e9f4cc8b99.zip).
The run occurred on the live development branch while unrelated commits
and edits changed the worktree. Per-run manifests record those snapshots.
The archive includes the probe and PDK verification code plus the shared
executor imported from `2a1d24b`. The replay checked all 12 manifest
inventories and recalculated the criteria from the eight available raw
operating points. [SHA-256 index](evidence/statistical-model-support-v1-8d08d0acdd9a453892b0c7e9f4cc8b99-index.json)

## V2 at W = 5 µm and L = 0.5 µm

The [supported-geometry preregistration](statistical-protocol-v2.md) ran from clean commit `9cdbd69`. All four TT operating points were valid with equal currents of about 97.981100 µA. Three of the four MC runs measured valid operating points. Seed 104729 measured about 98.470562 µA per device and its repeat produced a byte-identical raw table. Seed 169087 measured about 110.451713 µA per device. Seed 130363 timed out at the registered 60 s limit. The incomplete seed set leaves the global-process verdict unverified under the registered rule.

The [first v2 archive](evidence/statistical-model-support-v2-0acf07dd263949ba919dddd37fd301e3.zip) preserves all eight executions and their logs, including the timeout. SHA-256 `84b0ec6e3398c2f96f8c41205e13f1872e365c9648f728d9bcc6022e55cb3491`. A repeat of the entire schedule can test whether the timeout recurs. The original outcome remains part of the evidence. [SHA-256 index](evidence/statistical-model-support-v2-0acf07dd263949ba919dddd37fd301e3-index.json)

### Clean repeat of the complete v2 schedule

The repeat used `0eae96c` and the same eight cases, seeds, 60 s timeout, executable and model lock. All eight runs completed. The deterministic TT pair means stayed at 97.981100 µA. MC pair means for the three distinct seeds were 98.470562, 95.918193 and 110.451713 µA. The global seed range was 14.533520 µA, both devices remained equal within the preregistered 1 pA bound, and the repeated seed gave the same raw bytes. The independent Decimal replay rechecked the seed witnesses, geometry, switches, raw currents and manifest hashes.

This repeat verifies global-process seed behavior for the 5 µm paired fixture. It retains the first cohort's timeout and the 4 µm model-bin failure. Applying global process variation to the CTLE with its original device geometry remains unresolved.

[Repeat archive](evidence/statistical-model-support-v2-405b9c00fb3d443189f06c3c9df250a9.zip) · [SHA-256 index](evidence/statistical-model-support-v2-405b9c00fb3d443189f06c3c9df250a9-index.json)

```sh
python3 -m zipfile -e research/evidence/statistical-model-support-v2-405b9c00fb3d443189f06c3c9df250a9.zip \
  results/statistical-model-support-v2-405b9c00fb3d443189f06c3c9df250a9
python3 -m research.audit.check_statistical_repeat \
  results/statistical-model-support-v2-405b9c00fb3d443189f06c3c9df250a9
```

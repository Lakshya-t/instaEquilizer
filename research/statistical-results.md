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

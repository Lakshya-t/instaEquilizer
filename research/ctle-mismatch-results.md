# Nominal CTLE v2 local mismatch results

All eight scheduled Ngspice 44.2 operating points completed with valid
measurements and passed the frozen physical checks. The runs used the
authenticated SKY130A `tt` and `tt_mm` sections, 27 °C, 1.80 V supply and
1.30 V input common mode. All four `tt` raw files were byte-identical.
The four `tt_mm` cases showed a 2.601844 mV signed differential output
offset range across three distinct seeds, and the seed 104729 repeat
produced byte-identical raw data. All eight logs reported their selected
seeds, and the raw files recorded switch states `(0, 0)` for `tt` and
`(1, 0)` for `tt_mm`. [Preregistration](ctle-mismatch-protocol.md)

| Section | Seed | Output offset (mV) | Source offset (mV) | Minimum unit VDS−VDSAT (mV) | Limiting unit | Core power (mW) |
| --- | ---: | ---: | ---: | ---: | --- | ---: |
| `tt` | All four cases | +0.0000000062 | +0.0000000012 | 222.466 | `kn0` | 4.005659 |
| `tt_mm` | 104729 | −0.212914 | +0.250301 | 220.594 | `kn19` | 3.985433 |
| `tt_mm` | 130363 | −0.112875 | −0.644492 | 216.146 | `kp3` | 4.024740 |
| `tt_mm` | 169087 | −2.714719 | −0.720033 | 218.564 | `kp4` | 4.009889 |
| `tt_mm` | 104729 repeat | −0.212914 | +0.250301 | 220.594 | `kn19` | 3.985433 |

The smallest guard was 216.146 mV against the 50 mV minimum. The minimum
intrinsic drain current across the 68 NFETs and eight cases was 39.321 µA.
The maximum KCL and KVL residuals were 47.2 fA and 80.8 pV, respectively.
Supply power and resistor-inferred power agreed to within the 0.1%
criterion in all cases. Each run retained the same stderr warning about
the packaged executable's missing `spinit` initialization file. The logs
contained no convergence or recovery diagnostics.

These results verify seeded local mismatch behavior for the canonical v2
CTLE at one nominal DC fixture. The three sampled offsets and the guard
minimum describe this schedule. Global CTLE process Monte Carlo, yield,
and mismatch effects on AC, transient and receiver performance remain
unmeasured by this protocol.

## Evidence and independent replay

Experiment `bridge-v2-local-mismatch-op-v1-f2f1b82897ba444e8dcccadff70dc641`
ran from clean commit `c7b1a9f888d951d85ae60c7cdd0492c5626ef94c`. The
summary SHA-256 is
`cf5ae00caa4440cfd38af4931d775fa99abd04b4a7628e20150709061ab1d6d3`.
The archive contains the copied protocol, the completed journal and all
eight run directories with per-case decks, raw tables, logs, metrics and
manifests. The separate Decimal replay verified the manifest hashes and
same-circuit deck comparison, checked all 544 unit readouts, recalculated
the guards, offsets, power and balance checks, and verified both seed
replay outcomes. Its JSON SHA-256 is
`a90af354a979d53721ce8a7ae1ecbffbb6b22a09f2f316859a69aca97c5bef0d`.
[Evidence archive](evidence/bridge-v2-local-mismatch-op-v1-f2f1b82897ba444e8dcccadff70dc641.zip)
· [SHA-256 index](evidence/bridge-v2-local-mismatch-op-v1-f2f1b82897ba444e8dcccadff70dc641-index.json)

```sh
python3 -m zipfile -e \
  research/evidence/bridge-v2-local-mismatch-op-v1-f2f1b82897ba444e8dcccadff70dc641.zip \
  results/ctle-mismatch-replay/bridge-v2-local-mismatch-op-v1-f2f1b82897ba444e8dcccadff70dc641
python3 -m research.audit.check_ctle_mismatch \
  results/ctle-mismatch-replay/bridge-v2-local-mismatch-op-v1-f2f1b82897ba444e8dcccadff70dc641
```

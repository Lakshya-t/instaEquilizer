# SKY130A statistical model support probe v1

This preregistration covers a paired-device operating-point experiment for G7.
Its purpose is to establish which supported library sections produce local or
global variation under explicit Ngspice seeding for this one device geometry.
The endpoint is drain current. The operating-point threshold voltage is a
secondary descriptive witness. The experiment estimates no CTLE yield or
distribution parameters.

## Authenticated inputs

Use the official Ciel build `sky130-ff08c23db8359afce3f134c454e7930586d0641c`
and the pinned Ngspice 44.2 executable with SHA-256
`5854f6506e3e54e0553b687401a5d82aec82229c2c28a93b7eb37b6e079dda84`.
The existing archive lock stays at SHA-256
`9ffef488091d428fc4b81e376f9e2ef8fa67b9545f95358d956c00974f8b0532`.
Authenticate the full 319-file library and the named selected closure.
A separate traversal of a fresh extraction of the original pinned Ciel
archives produced the file counts and closure hashes below.

| Section | `mc_mm_switch` | `mc_pr_switch` | Files | Closure SHA-256 |
| --- | ---: | ---: | ---: | --- |
| `tt` | 0 | 0 | 170 | `981ffe5b30e4d347081e38c8fe83a12c27bdfc75915973080547cd8df84c56d3` |
| `tt_mm` | 1 | 0 | 170 | `981ffe5b30e4d347081e38c8fe83a12c27bdfc75915973080547cd8df84c56d3` |
| `mc` | 0 | 1 | 123 | `313973b37fd073e4cb2af250a0fc8a8f53f53fb5c3980749855f767c6ea2d9f7` |

`tt_mm` selects the same files as `tt` and uses a distinct section of
the authenticated entrypoint. The `mc` section uses the official library's
global-statistical includes. The model uses `AGAUSS` terms whose local
coefficients depend on device geometry and multiplicity. Critical global
parameters use `AGAUSS` terms that feed shared derived model parameters.
These model definitions motivate the direction of the checks below.
[PDK provenance](pdk-provenance.md)

## Circuit and seeds

Place two identical `sky130_fd_pr__nfet_01v8` instances in each deck, each
with width 4 µm, length 0.5 µm, one finger, and multiplicity one. Follow the
existing NMOS-bias geometry with drain and source diffusion areas 1.16 µm²,
perimeters 8.58 µm, and 0.0725 squares on each side. Use 27 °C,
`VGS = 0.90 V`, `VDS = 0.60 V`, and source and bulk grounded. Use
separate identical drain voltage supplies so their negative branch currents
directly measure positive NFET drain currents. Deck-level voltage
witnesses expose the evaluated model switches. Validate measured gate and
both drain voltages to 1 nV, model W/L to relative tolerance 1e-8, NF
and switches exactly, and require positive drain current above 1 µA.
[NMOS-bias device profile](device-protocol.md)

Run `tt`, `tt_mm`, then `mc`. For each section run seeds **104729,
130363, 169087, then 104729 again**, each in its own `ngspice -n -b`
process. The first three are distinct seed inputs. The final run repeats
the first seed and its deck byte for byte. Set the deck's `.option seed`
before parsing the model with seed reporting enabled by `.option
seedinfo`. Check the log for the reported value. This design tests
source-time random model evaluation. The installed Ngspice example
`examples/Monte_Carlo/rand_numb_test.cir` uses `.option seed` and shows
that its in-process `setseed` example reloads the circuit with
`mc_source` before reevaluating random functions. Use a 60 s timeout for
each simulator invocation.

## Known-answer criteria

Denote the two measured drain currents in a run by \(I_1\) and \(I_2\).
The signed difference is \(I_1-I_2\) and the mean is \((I_1+I_2)/2\).
Define the range across distinct seeds as max minus min of the first three
samples, with the repeat reserved for the replay check. The 1 pA equality
bound is ten times the declared 0.1 pA simulator absolute tolerance. The
10 nA detection threshold is four orders of magnitude above that bound.

| Section | Expected pair difference | Expected distinct-seed behavior |
| --- | --- | --- |
| `tt` | Absolute difference at most 1 pA for every run. | Pair-mean range at most 1 pA. |
| `tt_mm` | Absolute difference greater than 10 nA for every run. | Range in the signed pair difference greater than 10 nA. |
| `mc` | Absolute difference at most 1 pA for every run. | Pair-mean range greater than 10 nA. |

All three sections must replay the first seed's raw numerical output byte
for byte. Every section requires four sealed runs with exactly one finite
operating-point row per run, the verified binary and model identities,
the correct seed diagnostic, and a valid operating point. A simulator or
measurement failure leaves the section unverified and is retained in the
evidence. A valid run set that misses a known-answer criterion reports the
failed criterion. All three sections must meet their criteria before the
probe supports the expected behavior for this setup. Keep every declared
seed and retry under a new experiment ID.

## Reproduction

```sh
python3 -m research.instaequilizer.statistical_probe \
  --ngspice "$PWD/.venv/usr/bin/ngspice" \
  --pdk-root "$PWD/.ciel/ff08c23db8359afce3f134c454e7930586d0641c/sky130A" \
  --output results/research
```

The experiment writes the exact protocol, raw output, deck, stdout,
stderr, and sealed manifest for each attempted analysis, with a summary
that records all expected cases and their results. Statistical coverage of
other instances, passives, geometries, combined variation, and CTLE metrics
requires additional experiments.

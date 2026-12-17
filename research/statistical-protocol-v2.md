# SKY130A global-process probe v2

This preregistration tests global-process model behavior at a geometry
covered by the authenticated `mc` library. The [v1 experiment](statistical-results.md)
verified local mismatch at W = 4 µm and L = 0.5 µm. Its four global-process
attempts failed before obtaining an operating point. Source review found
that the selected `mc` card has no model bin for that width at this length.

## Geometry and schedule

Use the same two `sky130_fd_pr__nfet_01v8` devices at **W = 5 µm, L = 0.5 µm**,
with one finger and multiplicity one. Both dimensions lie at the center of
the authenticated `mc` model bin `sky130_fd_pr__nfet_01v8__model.26`.
Its limits are 4.995–5.005 µm for width and 0.495–0.505 µm for length.
The deterministic `tt` closure covers the selected dimensions. Preserve
the v1 diffusion extension of 0.29 µm, which gives 1.45 µm² for each
diffusion area, 10.58 µm for each perimeter and 0.058 squares on each side.
Keep the separate drain supplies, 0.90 V gate, 0.60 V drains, grounded
source and bulk, and 27 °C from [v1](statistical-protocol.md).

Run `tt` then `mc`, with seeds **104729, 130363, 169087 and 104729**
in that order for each section. Use the same authenticated model lock,
Ngspice 44.2 executable pin, per-attempt logs and fresh batch process,
including the `seedinfo` witness and 60 s timeout. Four attempts per
section give eight planned analyses. The sole rerun within each
section repeats the first seed and its exact deck.

## Criteria

Keep the v1 operating-point validation and current criteria for both sections.
Require four valid operating points per section at the declared dimensions.
The `tt` switch witnesses must read 0/0 and the `mc` witnesses 0/1. The
absolute pair-current difference must be at most 1 pA in every valid run.
The mean-current range across the first three seeds must be at most 1 pA
in `tt` and greater than 10 nA in `mc`. The first and repeated seed must
produce byte-identical raw output within each section. Use the same
status rules as v1 and preserve all attempts.

The inference is limited to the global-process model for this device,
geometry, bias, build and tested seeds. V1 remains the recorded outcome for
the original geometry. This probe provides no sample for CTLE yield,
combined variation or passive-model behavior.

## Reproduction

```sh
python3 -m research.instaequilizer.statistical_probe --profile v2 \
  --ngspice "$PWD/.venv/usr/bin/ngspice" \
  --pdk-root "$PWD/.ciel/ff08c23db8359afce3f134c454e7930586d0641c/sky130A" \
  --output results/research
```

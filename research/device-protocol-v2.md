# SKY130 device characterization protocol v2

Keep all v1 runs and their verification statuses. The v1 TT drain sweep exposed two problems with the declared sanity conditions. The intrinsic BSIM4 `cdd` is a charge derivative for a biased nonlinear four-terminal device, so a universal positive scalar-capacitance assumption is inadequate. The 0.90 V PMOS gate condition also gives a useful weak-bias output curve when VSG is below the model threshold. Requiring an absolute on-current in that condition mixed weak and conducting device behavior.

Repeat the complete v1 geometry, process, temperature and bias matrix, preserving the same simulator interface, bias and geometry checks, terminal KCL and independent numerical `gm` and `gds` comparisons. Report all current and operating-point vectors and selected sample values from v1. Add all 16 intrinsic model charge derivatives `Cij`, with terminal order G, D, S, B. A row sum represents common-mode perturbation of every potential in the charge model and must vanish by reference invariance. A column sum represents the derivative of total terminal charge with respect to one terminal potential and must vanish by charge conservation. Check every row and column sum at every bias. Each absolute residual must be at most `1e-21 F + 1e-9 * max(abs(Cij))` for that sample. The tolerance exceeds roundoff in the model and raw ASCII output while remaining small on the femtofarad scale. Store maximum residuals and the observed signed range of `cdd`. This checks the internal charge matrix under DC bias. Extrinsic junction capacitance, AC port capacitance and extracted layout remain separate measurements.

At the high-bias endpoint require positive `gm`, `gds`, `cgg` and nonzero `|VDSAT|`. Require the magnitude of terminal drain current there to have increased by more than 10 times the low endpoint and to be positive in the normalized conduction direction. Apply the additional `ID > 1 µA` on-current guard only where the endpoint normalized gate bias exceeds `|VTH|`. Retain the measured current and the explicit on-current guard applicability in each run. The high-gate sweep reaches the conducting regime in all device profiles tested by v1 and keeps an on-current check even where the drain sweep remained weakly biased.

Run all v2 analyses with the same authenticated PDK lock used for v1, and archive v2 results by their new v2 run IDs.

```bash
python -m research.instaequilizer.device --protocol-version 2 --ngspice .venv/usr/bin/ngspice --pdk-root .ciel/ff08c23db8359afce3f134c454e7930586d0641c/sky130A
```

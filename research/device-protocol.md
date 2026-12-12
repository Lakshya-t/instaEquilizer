# SKY130 device and legacy operating-point protocol v1

The first experiment characterizes the 1.8 V NMOS and PMOS subcircuits under controlled DC terminal bias. The A01 experiment reruns the historical selected CTLE at nominal TT, 1.2 V and 27 °C with independent current probes. Run both using the authenticated SKY130A library with its per-corner model lock. Each `.dc` or `.op` instance gets its own preserved deck, raw table, stdout, stderr and manifest.

## Device sweeps

| Profile | Subcircuit | W/L (µm) | Reverse body bias (V) | Geometry |
|---|---|---|---|---|
| nmos-bias | `nfet_01v8` | 4 / 0.5 | 0 | Diffusion geometry below |
| nmos-input | `nfet_01v8` | 4 / 0.15 | 0.3 | Diffusion geometry below |
| nmos-legacy | `nfet_01v8` | 60 / 0.22608492 | 0 | Historical subcircuit defaults |
| pmos-bias | `pfet_01v8` | 4 / 0.5 | 0 | Diffusion geometry below |

Use one finger and unit multiplicity. The Ngspice corner library includes `.option scale=1.0u`, which the device deck also sets explicitly. The SKY130 subcircuit receives lengths in µm and diffusion areas in µm² as unsuffixed numeric values. For 4 µm width, the one-finger 0.29 µm rectangular diffusion approximation gives `AD=AS=1.16`, `PD=PS=8.58`, `NRD=NRS=0.0725`. The legacy deck uses the library's zero diffusion geometry defaults, matching the historical input. These are schematic geometry conventions. Extracted layout would change junction capacitances and resistances.

Run each profile at TT, FF, SS, SF and FS at 27 °C and at TT at 0 °C and 125 °C. Sweep normalized gate bias from 0 to 1.5 V at normalized drain bias 0.60 V, then normalized drain bias from 0 to 1.5 V at normalized gate bias 0.90 V. Each line uses 151 points at 10 mV spacing. Normalized voltages are VGS and VDS for NMOS and VSG and VSD for PMOS. Bulk is held at 0 V, and the source sits at the chosen reverse body bias with device polarity applied. No terminal pair is intentionally driven above 1.8 V in magnitude. The envelope is a bench constraint for this experiment and covers only two slices of the DC operating surface. Device stress, reliability, mismatch and extracted parasitics require separate verification.

Measure currents positive into the device independently at D, G, S and B. The polarity-normalized drain current is positive along the expected conduction direction. Record the internal BSIM4 `id`, `gm`, `gds`, `gmbs`, `vdsat`, `vth`, `cgg` and `cdd` vectors. `cgg` and `cdd` are the model's intrinsic charge derivatives, not all terminal/layout capacitances. `vdsat` and `vth` retain the simulator sign in raw data. Report `|VDS| - |VDSAT|` as a model-derived margin for forward drain conduction and report `gm/|ID|` where `|ID| > 1 nA`. Report the region implication of the margin only when normalized gate voltage is at least `|VTH|`; an unreported region covers weak bias and avoids a strong-inversion claim. Record the maximum signed or absolute errors before applying these decision rules.

Validation requires the exact sweep columns and point coverage, finite values, terminal potentials matching the requested biases within 1 µV, and KCL at each sample within 20 nA plus 0.1% of the largest terminal current magnitude. Model-vector sanity checks require positive `gm`, `gds`, `cgg`, `cdd` and `|vdsat|` at the high end of both sweeps, over 1 µA normalized drain current there, and more than 10× current at 1.5 V versus the magnitude at 0 V. Raw results, including weak-bias and near-zero-drain points, are retained. For independent sensitivity checks, compare centered terminal drain-current derivatives at a fixed 1.2 V sweep coordinate to internal `gm` (gate sweep) or `gds` (drain sweep). The tolerance is 20% relative or 20 nS absolute, allowing for finite grid spacing and the explicit series diffusion resistance outside the intrinsic channel. Report the derivative and discrepancy even if a check fails.

## A01 historical selected design

Reconstruct the DC deck from the original `build_simulation_netlist` and `selected_design.json` at `d95bd38cb1d4155a8b84fb13e8ac6dea59bcc362`. Preserve input bias, R/C channel, loads, W/L, bulk ties, split source degeneration and common ideal tail sink. Add zero-volt terminal sense probes, preserve both branches, and record the historical inputs' Git and SHA-256 identities. The current authenticated PDK pin identifies the new execution. The original reported experiment has unknown model identity and its raw files are unavailable in the historical Git snapshot.

Compute the balanced nominal burden `I_bias * (RD + RS) / 2` and compare it with the nominal 1.2 V and the historical high supply 1.26 V. Confirm actual branch current paths and tail potential in Ngspice. Enforce terminal, node and resistor current balances within 100 nA plus 0.1% of the specified total tail current. Check power balance as the sum of VDD and both input-source power contributions plus power delivered by the ideal current source, compared with both branch dissipation sums. Accept residual within 1 µW plus 0.1% of the sum of absolute supply powers. Report actual supply power and ideal-sink power separately. Fail physical feasibility if tail, source, or drain leaves the 0-to-VDD rails by more than 1 mV, the ideal sink delivers positive power above 1 µW, or either normal-conduction branch has VDS below the model's |VDSAT| by more than 1 mV. Report both measured body currents and VBS. A converged circuit with a failed physical criterion is the expected A01 result.

## Commands

```bash
python -m research.instaequilizer.device --ngspice .venv/usr/bin/ngspice --pdk-root .ciel/ff08c23db8359afce3f134c454e7930586d0641c/sky130A
python -m research.instaequilizer.legacy_op --ngspice .venv/usr/bin/ngspice --pdk-root .ciel/ff08c23db8359afce3f134c454e7930586d0641c/sky130A
```

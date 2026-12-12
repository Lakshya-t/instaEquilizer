# Channel and behavioral receiver protocol v1

## Passive channel reference

Use a reciprocal eight-section RLC ladder with resistive 50 Ω source and load. Each section is a symmetric T, with half the longitudinal impedance on each side of a capacitor to ground. For differential operation, duplicate the leg with independent 50 Ω per-side source and termination and use differential voltage. This gives a nominal 100 Ω differential reference for the uncoupled approximation. The ladder has no package, mode conversion, crosstalk, measured board data or frequency-dependent dielectric model.

For each nominal 31.25 ps section, `L = Z0 × 31.25 ps = 1.5625 nH` and `C = 31.25 ps / Z0 = 0.625 pF`. Eight sections give a 250 ps nominal lossless delay. Longitudinal impedance is `Z(s) = R0 + sL + (Rskin ∥ sLskin)`, and shunt admittance is `Y(s) = sC`. Positive resistors represent conductor loss. The parallel RL term provides a first-order rise in loss over the receiver band while keeping the DC resistance finite. It approximates a band-limited tendency and has no calibrated relationship to a particular cable length or PCB stack-up. The lossless ladder's cutoff is approximately 10.2 GHz, so the verification sweep ends at 10 GHz. Later link waveforms require bandwidth and time-step convergence checks.

| Profile | Section R0 (Ω) | Section Rskin (Ω) | Section Lskin (nH) |
| --- | ---: | ---: | ---: |
| lower-loss | 0.5 | 5 | 0.25 |
| higher-loss | 2 | 18 | 1 |

An analytic section matrix is the product of the series `Z/2`, shunt `Y`, and series `Z/2` ABCD matrices. Raise it to the eighth power. For its entries `A, B, C, D`, define `q = A+B/Z0+C Z0+D`, `S21 = 2/q` and `S11 = (A+B/Z0−C Z0−D)/q`. The independently terminated Ngspice test uses a 1 V Thevenin source behind 50 Ω and derives `S11 = 2 Vin−1`, `S21 = 2 Vout` from complex port voltages. These normalization formulas account for source division into the reference impedance. The wiring is reciprocal and symmetric, so the two singular values of its scattering matrix are `|S11+S21|` and `|S11−S21|`. The passive RLC construction also establishes a causal circuit model in this ideal-element scope. An AC sampled passivity check does not validate a board material or transient receiver performance.

Before running, freeze the sweep to 10 MHz–10 GHz at 100 points per decade (301 rows). Require strict schema and coverage, max complex S-parameter disagreement below `2e-7`, max singular value no greater than `1+1e-8`, and negative insertion gain at 2.5 GHz. Report insertion loss at 2.5 GHz by interpolating dB on log frequency across the two adjacent points. The independent formula also needs to reproduce the closed-form DC series-resistor result in its limiting unit test. Preserve each Ngspice deck, raw output, complete logs and manifest through the normal runner. This is passive channel verification, with no active device or PDK dependency.

## Behavioral one-tap DFE

Use centered, polarity-normalized receiver samples `x[k]` and the convention that zero maps to +1. The corrected sample is `y[k]=x[k]−b d[k−1]`, `d[k]=sign(y[k])`. Initial previous decision is 0, and the sampling state tracks decisions through startup before discarding the startup bits for scoring. The subtracting convention uses a signed voltage tap `b` and one-symbol latency. The signed tap electronics, timing, power and slicer are outside this behavioral study.

Report the zero-tap receiver, a fixed tap declared by the experiment before test, and (if invoked) a tap fitted to an independent calibration sequence. Calibration minimizes mean squared decision-center error for an ordered, finite grid supplied by the experiment, using previous transmitted labels only in the calibration objective and resolving ties toward the smallest absolute tap, then smallest signed tap. Evaluation uses the recursive receiver, including calibration-derived tap runs. Require a different sequence ID and bitstream digest from calibration, and configure distinct receive noise and jitter seeds in the linked experiment. Per-corner same-waveform oracle fits cannot count as held-out performance. No decision uses a transmitted label in the test waveform.

Eye measurements use a declared phase grid, a declared decision sample and frame alignment. At each phase, vertical separation is the 5th percentile of high symbols minus the 95th percentile of low symbols. Require at least eight of each tested polarity after startup discard. Report nonnegative center separation and conservative grid width between endpoints of the positive region containing the decision sample. Under a sampled closed center, report a closed eye. No extrapolation or time-registration search is implicit. A phase-shifted/open eye away from the decision sample can therefore produce zero width. Behavioral eye curves may subtract the previous recursive decision over the bit interval using the same fixed tap.

Report tested symbol count, integer errors and observed error fraction. A nominal two-sided 95% Wilson interval assumes independent Bernoulli outcomes. At zero observed errors also report the exact one-sided 95% upper confidence bound `1 − 0.05^(1/N)` under that assumption. DFE can correlate errors, so these intervals alone do not establish confidence for the linked experiment. Use independent seed-block repeats for that analysis, report burst errors and do not extrapolate a low-BER claim.

## Linked receiver experiment

After the manual CTLE operating-point and electrical measurement gates, freeze a linked experiment manifest with the exact CTLE, loading, termination, transmit amplitude and edge shape, timing and sample-phase grids, calibrated fixed decision convention, and channel versions. Compare channel only, channel with CTLE, and channel with CTLE and DFE from the same transmitted sequence for both profiles. Use distinct predeclared calibration and test seeds, longer independent NRZ sequences (at least 4,096 test symbols per seed before discard), startup/warm-up and jitter/noise definitions. Verify pulse response, alignment and time-step convergence, retain failed configurations, and use a common normalization and fully disclosed termination at each receive plane. The experiment below specifies the linked implementation.

### Linked pulse-superposition experiment v1.1

Freeze this extension before the first capture. Use 5 Gb/s (200 ps per UI) and the
nominal TT, 1.8 V, 27 °C manual bridge with its canonical 250 fF per-side output
capacitors and 1.2 V input common mode. Use the same uncoupled eight-section ladder
profiles and 50 Ω per-leg transmit series resistance and receive termination to this
common mode. Use a ±200 mV differential Thevenin NRZ source with 35 ps linear
transitions. The nominal matched differential launch is ±100 mV for a lossless
channel. The channel-only observation is the CTLE input terminations with the CTLE
gates already connected. This preserves the actual receive-plane loading. The
CTLE-only and DFE observations both use the same signed CTLE output voltage
`V(outn)−V(outp)`. Report absolute differential volts at every plane.

Capture a +1 UI pulse after five UIs of zero drive in actual authenticated Ngspice,
using maximum steps of 5 and 2.5 ps for each profile. Save 16 UIs after pulse onset.
Compare the two captures at 2.5 ps spacing and require a maximum disagreement of
0.5 mV separately at both receive planes. An independent ABCD FFT calculation of
the passive matched pulse must agree within 0.5 mV with a resistively loaded
passive witness driven by the same source in each pulse capture. Require each fine
receive waveform to have a nonzero response of at least 20 mV, no prelaunch or
last-UI residue above 0.1 mV, and a positive peak between 1 and 3 UIs after launch.
Capture a separate 32-symbol random NRZ validation block (PCG64 seed
1409) after the same warm-up at 2.5 ps. Require the pulse superposition to predict
both direct sampled receive voltages within 2 mV through the whole block and
four UIs after it ends. Over all recorded native transient points require in-rail
nodes, terminal stress below 1.95 V, non-reversed bias, positive modeled ID and
VDSAT, at least 50 mV modeled VDS−VDSAT on each device bank, and positive supply
power. Include bias power. These limits apply to the direct transient captures.

Freeze one calibration stream (1024 symbols, PCG64 seed 913) and two independent
test blocks (4096 symbols each, PCG64 seeds 1729 and 8123), using the identical TX
sequence on both profiles. Use a frame shift of 1.25 UI, 20 phases from 0 through
0.95 UI, and 64 startup decisions discarded from all scored blocks. At each
profile and plane, choose the phase giving maximum calibration percentile eye
height, resolving ties by nearest phase to 0.5 UI and then by increasing phase.
Freeze that same CTLE phase for all three CTLE receiver configurations. At the
locked CTLE phase, fit the supervised tap from −80 through +80 mV in 1 mV steps.
The calibration decision center is half the difference between medians for each
polarity. Also report a fixed +20 mV tap chosen before capture. Both DFE paths
use recursive decisions at test. The ideal differential threshold is zero.

Score every profile, block and observation for clean and stressed conditions.
Stress uses per-symbol Gaussian sampling jitter with 2 ps standard deviation
clipped at ±8 ps (PCG64 seeds 5011 and 5021) and additive differential Gaussian
sample noise with RMS equal to the nominal M4 output-noise integral from
100 kHz to 2.5 GHz (PCG64 seeds 6011 and 6029). Apply the same perturbations to
each observation in a block. Add a +2 mV slicer threshold shift to the first
block and −2 mV to the second. Calibration is clean and uses no jitter or noise
draws. The fixed noise stress is an output-referenced behavioral perturbation
also used at the channel-only tap for comparison. It does not model each
plane’s PSD, transistor transient noise, slicer circuit, common-mode noise or
link CDR. Use that block's jitter and noise consistently over eye phases and
score error counts separately for each decision phase. Report the 5th/95th
percentile eye, fixed-phase errors, longest consecutive error burst, counts and
nominal binomial intervals per block. Repeats expose block variation, but two
blocks cannot establish dependent-error confidence or rare BER.

The long link waveforms are finite, linear pulse superpositions from the
authenticated short SPICE captures. The separate direct NRZ check probes this
approximation at the declared swing and patterns. It does not bound long-run
nonlinearity or establish direct physical compliance for every synthesized bit.
Pulse bandwidth inherits the ladder and SPICE waveform. This is a fixed-phase
schematic comparison and applies only to these nominal profiles and perturbations.
Retain failed runs and show direct-capture status separately from receiver results.

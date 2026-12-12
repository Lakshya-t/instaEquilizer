# HD3 and noise measurement protocol v1

This protocol covers nominal schematic observations and tests T07–T10. Input and output are differential voltages at the respective CTLE terminals. A 5 Gb/s NRZ target motivates a 2.5 GHz HD3 excitation and a 2.5 GHz upper noise bandwidth for this initial experiment. The frequency and amplitude do not establish link compliance. The 100 kHz lower noise cutoff is an explicit observation limit and excludes lower-frequency noise. Results are conditional on these planes, the stated bandwidth and the chosen stimulus. Legacy thresholds are −30 dBc and 1.5 mV RMS and are recorded as reference thresholds only when a test explicitly evaluates them.

## Harmonic measurement

Fit a DC offset and the first through ninth sine/cosine harmonic pairs directly to adaptive time samples by least squares. Require finite, strictly increasing time, two contiguous windows of eight complete periods after a sixteen-period settling interval, at least 48 samples per period per window, and maximum gap of 1/48 of a period including the edges. Check the basis rank and require condition number below 10. Measure `20 log10(A3/A1)` in dBc with `A1` and `A3` the peak differential amplitudes of the fitted fundamental and third harmonic. Both windows must independently resolve the third harmonic to better than 20 dB above the residual RMS and above `1e−7 A1`. Require residual RMS below 1% of the fundamental, fundamental agreement to 0.5% and HD3 agreement to 0.5 dB. A harmonic that cannot be resolved is an invalid measurement. For the input stimulus, require the expected differential amplitude within 0.5%, an offset within 0.5% of the expected peak amplitude and the AC residual below 0.5% of that amplitude after subtracting the fitted fundamental and DC.

Use 100 mV peak differential (200 mV peak-to-peak) @ 2.5 GHz with the established common-mode and loading in the nominal CTLE. Set `tstep=tmax=1/(128 f)` and repeat at `1/(256 f)`. Require HD3 agreement to 0.5 dB between these time steps to screen discretization sensitivity. This single-tone observation does not measure two-tone intermodulation, clipping margin for a wideband input or HD3 across corners. Associate each analysis with the authenticated nominal CTLE parent evidence. A waveform must also satisfy the M3 voltage and physical limits where checked, independently of fit quality.

T07 is an explicitly synthetic waveform with a 1% third harmonic and a −40 dBc known answer. Require accuracy within 0.5 dB at 100 MHz and 2.5 GHz. T08 is an explicitly synthetic and irregularly sampled waveform with a 10% third harmonic. Adequate samples must return −20 dBc within 0.5 dB and fail the −30 dBc threshold. An alternate fixture with inadequate bandwidth or coverage must be rejected. A pure fundamental is unresolved for numeric HD3 and should also be rejected.

## Noise measurement

Use a single independent AC reference with 1 V amplitude and split it into `+0.5 V` and `−0.5 V` using two noiseless controlled voltage sources around the chosen common mode. In Ngspice `.noise`, request explicit differential output and the single independent source as the reference. With square-noise mode enabled, both spectra are one-sided power spectral densities in V²/Hz. Independently run a complex AC sweep on the same physical circuit and grid. Check actual differential input amplitude (including phase) against `1 + 0j` to within `1e−9 V`. The noise-derived input and output PSDs must satisfy `Sout = Sin |Vout/Vin|²` within 0.5% pointwise. Require a finite, strictly increasing, positive frequency grid covering the declared endpoints with no missing points and a demonstrated finite, nonzero gain. Require finite nonnegative spectra and integrated variances strictly above zero. Integrate each PSD in linear frequency by trapezoids over the declared grid, then take the square root for V RMS. Record both planes. For the CTLE, use a 100 kHz to 2.5 GHz integration band. Run from 100 kHz to 10 GHz at 100 points per decade and linearly interpolate the PSD at the interior 2.5 GHz boundary. Preserve the full sweep for the transfer check and retain the exact bandwidth in metadata.

T09 uses a synthetic constant PSD and a real Ngspice known-answer circuit with two independent 1 kΩ resistors, one in each leg, each followed by a noiseless 1 nF shunt capacitor at 27 °C. Run 1 kHz to 1 MHz with 100 points per decade. For `T = 300.15 K`, `k = 1.380649e−23 J/K` and `u = 2πRC`, the differential `Sin = 8kTR`. The output PSD is `Sin/(1 + (uf)²)`. The input variance in `[f0, f1]` is `Sin(f1−f0)` and the output variance is `Sin[atan(uf1)−atan(uf0)]/u`. Require each RMS value and both pointwise spectra within 0.5% of these independent results. T10 injects nonfinite and negative PSDs, incompatible units, uncovered or zero bandwidth, and truncated or duplicate scale points. Invalid data must fail before a square root or threshold evaluation.

The research noise method models small-signal noise calculated at the circuit's DC operating point. It excludes switching or sampling effects and does not supply noise samples for eye or BER claims.

## Reproduction and observations

From the repository root using the pinned research Python environment and Ngspice 44.2:

```sh
NGSPICE_EXE=.venv/usr/bin/ngspice .venv/bin/python -m unittest discover -s tests -p test_metrics.py -v
.venv/bin/python -m research.instaequilizer.ctle_measure --ngspice .venv/usr/bin/ngspice
```

The synthetic tests exercise known answers and rejection paths. The [historical audit fixtures](audit/README.md#reproduction) independently reproduce the original missing-third-harmonic false pass (−647.946 dBc for a −20 dBc waveform) and nonfinite noise collapsing to zero. These fixtures do not explain any particular archived simulator number.

The real resistor run `thermal-noise-bb626525bce749cc8b008daf53ad4a91` measured 5.754909 µV RMS differential input-referred and 2.724450 µV RMS differential output, from 1 kHz to 1 MHz. The independent analytical values were 5.754910 and 2.724356 µV RMS. The maximum relative error across both RMS values and both pointwise spectra was `3.46e-5`. The separately retained differential AC calibration `thermal-noise-ac-8182b8a62ab040c1ac3348887d9d6b94` measured exactly 1 V differential excitation across all 301 points. Maximum pointwise noise/AC calibration error was `6.67e-16`. Both raw sweeps and sealed Ngspice logs live in `results/research/`.

For the manual bridge, run [the nominal CTLE experiment](ctle-protocol.md) first. Use the nominal `bridge-v1-*.json` report that was generated beside the OP, AC and transient run directories. The measurement command hashes and checks these parent runs, reruns physical checks from the OP/transient raw data, and rejects incompatible design, corner, model, deck or experiment lineage. The new HD3 and noise results use the same circuit and retain independent decks, outputs, and logs.

```sh
.venv/bin/python -m research.instaequilizer.ctle_measure \
  --ngspice .venv/usr/bin/ngspice --pdk-root "$PDK_ROOT" \
  --ctle-parent "$BRIDGE_NOMINAL_REPORT"
```

Nominal experiment `bridge-measure-v1-fc25cd9b0c714b13a1e899bcca9b3fa9` used TT, 1.8 V and 27 °C. Its physical parent is `bridge-v1-0b3918cc5aa04ea6a1cee1bd33e98027`. The 3.125 ps step run `ctle-hd3-128-339c78b9eec742faac7111bf4145a097` measured −55.09915 dBc. The 1.5625 ps step run `ctle-hd3-256-a2046e7caca044a89c4dc92bac6235e3` measured −55.09102 dBc with a 129.901 mV peak fundamental and 228.593 µV peak third harmonic, both at the differential output. Both analyses passed the transient physical checks. The HD3 difference was 0.00813 dB against the 0.5 dB numerical tolerance.

Noise run `ctle-noise-e52cfea739ea4b128c6d96d2c976710c` returned 0.300673 mV RMS differential input-referred and 0.334282 mV RMS differential output over 100 kHz–2.5 GHz. The independently run AC calibration `ctle-noise-ac-096a373be0e64d39b7f3d2a4c3905fa9` confirmed exactly 1 V differential excitation and a maximum pointwise relative error of `5.56e-16` for `Sout = Sin |Vout/Vin|²`. These observations are for the nominal schematic and the stated fixture.

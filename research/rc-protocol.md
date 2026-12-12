# RC known-answer protocol, version 1

Evaluate an ideal 1 kΩ, 1 pF high-pass pair, driven by separate 0.5 V AC sources in antiphase. The expected input is 1 + 0j V differential. Each leg uses its own C and R with no coupling. For either leg, the current through C equals the load current, so `sC(Vin - Vout) = Vout/R`, giving

```text
H(s) = sRC / (1 + sRC)
fc = 1/(2πRC) ≈ 159.15 MHz
```

Sweep 1 MHz to 10 GHz with 100 steps per decade, including endpoints. Require 401 finite, positive, logarithmically spaced frequency rows and the expected complex input and output vector names. At each point compare magnitude and phase against the analytical complex response. This sweep has no points near zero transfer, so use the entire range. Check the measured cutoff by log-frequency interpolation at −10 log10(2) dB.

Freeze strict tolerances before running. Differential input error below 1e-9 V, magnitude error below 0.1 dB, phase error below 1°, cutoff relative error below 1%. This ideal known-answer case uses no transistor models. It validates the simulator invocation, differential reference and selected parser and measurement operations.

From the repository root, on the existing Cloud computer:

```sh
python3 -m research.instaequilizer.rc --ngspice .venv/usr/bin/ngspice --output results/research
```

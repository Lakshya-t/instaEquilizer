# Bridge CTLE from the operating point to the decision sample

This is an independent derivation for the [manual schematic](ctle-protocol.md).
Equation numbers below are local. [R23](literature.md) supplies model domains.
No paper-specific device dimensions or measured receiver data enter the model.

## Circuit and operating point

```text
     VDD                                   VDD             VDD
      |                                     |               |
     Rd                                    Rd              Rb
      |                                     |               |
      +-- outp -- CL -- 0   0 -- CL -- outn--+              +-- b
      |                                     |               |
inp → Mp                            inn → Mn              Mref ← b
      |                                     |               |
     sp --------- [ Rs parallel Cs ] ------ sn              0
      |                                     |
  b → Bp                                b → Bn
      |                                     |
      0                                     0
```

All devices are NMOS with bulk at ground. Mref has its gate and drain tied to b.
Each symbol represents the corresponding parallel bank. Define input and output as
positive-side voltage minus negative-side voltage. With the indicated drain
labels the gain inverts. Both drain loads are to AC ground, each with the full
per-drain capacitance. A single capacitor between outputs would contribute
twice its value to each differential half.

At matched DC, sp and sn coincide. The bridge resistor therefore carries no
current. A branch with drain current I has Vd = VDD − I Rd and source
Vs = VCM − VGS. With negligible leakage, the sink current is I. Mref draws
(VDD − Vb)/Rb and the sink/reference current ratio is approximately the
unit count ratio for matched saturated devices. Different drain voltages and
finite output conductance change this ratio. Check the currents separately.
Under imbalance use (Vsp − Vsn)/Rs in the positive-side source KCL, with
opposite sign on the other side. Preserve gate and bulk currents in a terminal
current check.

For desired reserves ΔM and ΔB, the branch must allow both

```text
Vs ≥ VDSAT,B + ΔB
Vs ≤ VDD − I Rd − VDSAT,M − ΔM.                                 (1)
```

Thus the estimated interval for VCM is this interval translated by VGS.
VGS and both VDSAT values themselves depend on bias and process. Intersect
with the permitted driver swing and use actual operating and transient values
to test the inequalities, including Mref at VDS = Vb. At large signal output
current also charges CL. Use measured node voltages instead of a DC estimate
of Vd in (1). The SKY130 model range for the 1.8 V NFET is 0–1.95 V for VGS
and VDS, −1.95 to +0.3 V for VBS. A stricter body-junction or headroom guard
is a design choice. These ranges alone do not establish reliability or
saturation. A positive gate overdrive by itself cannot establish compliance.

For comparison, two independent legacy resistors to a common tail carry
I = Ibias/2 at balanced DC. Their topology requires
Vtail = VDD − I(Rd + Rs) − VDS,M. The historical nominal parameters imply
I(Rd + Rs) ≈ 1.5228 V before allowing any channel or sink headroom. A current
source forcing a negative tail or substantial body current violates the design
assumptions. The [legacy OP protocol](device-protocol.md) checks the actual
current paths separately.

For a VDD voltage source with positive SPICE current entering the positive
terminal, delivered core power is −VDD I(VDD). At fixed VDD, independently
sum the three feed currents through both Rd and Rb, multiply by VDD and
compare. Integrate instantaneous delivered power over actual elapsed time
for switching waveforms. The bias branch belongs in the core total. Ideal
input drivers, common-mode generation outside the circuit, clock and
behavioral DFE have separate scope.

## Odd-mode model

Use s in rad/s, frequencies f in Hz with s = j2πf, and SI-valued components.
At small signal, matched halves have equal and opposite voltages. A source
at u sees 2u across the bridge, hence the half-circuit admittance is
2/Rs + 2s Cs. The half-circuit impedance is Rs/[2(1+s Rs Cs)].
A common-mode perturbation instead sees zero bridge current. The simple
odd-mode analysis does not predict common-mode or mismatch behavior.

Initially take the sink as an AC open, ignore gds and body effect, and let
v be the positive-side input. Then i = gm(v − u), u = i Zs and the drain
voltage is −i Rd/(1+s Rd CL). Differential ratios equal half-circuit ratios.
The **ideal loaded** response is

```text
H(s) = −gm Rd (1+s τz) / [(D+s τz)(1+s τd)]                       (2)
τz = Rs Cs,    D = 1 + gm Rs/2,    τp = τz/D,    τd = Rd CL.
```

The zero is at −1/τz and the poles at −1/τp and −1/τd. Low-frequency gain
is −gm Rd/D. The ideal boost factor D requires a frequency interval above
the degeneration pole and well below the output pole. Overlap reduces the
actual boost. The zero vanishes when Cs = 0, leaving constant degeneration
and the output low-pass response. Device parasitics can still cause structure
in a real sweep. For the legacy split-to-tail variant the half impedance is
Rs/(1+s Rs Cs), because the common tail is a virtual ground for odd signals.
That variant would have D = 1 + gm Rs in this approximation.

For Cs and CL positive, set a = τz², b = τp², c = τd² and t = ω².
The squared gain normalized to DC is (1+a t)/[(1+b t)(1+c t)].
Its derivative has the sign of (a−b−c) − 2bc t − abc t². There is one
positive-frequency peak exactly when a > b+c, at

```text
ωpeak² = (sqrt(1 + a(a−b−c)/(bc)) − 1)/a.                         (3)
```

With zero load and no other capacitance the shelf rises monotonically.
Neither a shelf nor a maximum at a sweep boundary identifies a finite peak.

## Operating-point correction without fitting

Use total bank transconductance gm, body transconductance gmbs and drain
conductance go for the input transistor, and gb for the corresponding sink
drain conductance. Multiply the per-unit OP derivatives by the relevant
bank count once. In matched differential mode the bias node has no odd
excitation. With bulk at AC ground, drain voltage w and G = gm + gmbs + go,

```text
Ys = 2/Rs + gb + 2s Cs,     Yd = 1/Rd + s CL
i = gm v + go w − G u,     i = Ys u,     i = −Yd w
HOP(s) = −gm Ys / [(Yd + go) Ys + G Yd].                          (4)
```

This keeps source feedback when go is finite. Simply replacing Rd by
Rd parallel ro in (2) misses part of that feedback. Setting go, gb and
gmbs to zero recovers (2). For a shorted bridge the source is at AC
ground and (4) reduces to −gm/(Yd+go). For a nearly open bridge with ideal
sinks the low-frequency transconductance tends to zero.

The models omit intrinsic charge derivatives, junction and wiring
capacitances, finite source resistance at the gates and parasitic coupling
to the bias network. For example, an added drain shunt capacitance lowers
the output pole. Gate-drain coupling creates feedthrough and gate-source
capacitance changes the source-node KCL. Neither effect is a free adjustment
to CL. Compare (2) and (4) with the same measured input, load and frequency
grid before changing assumptions. A discrepancy establishes model error,
without identifying a unique cause. To attribute it, separately perturb load,
bridge capacitance and device banks, or solve the full linearized admittance
matrix including charge derivatives.

## Sizing and measurements

1. Select geometry and bias from device sweeps with the intended body bias.
   Check the interval in (1) over load current. Estimate Rb from the measured
   reference current at the desired Vb. Check the mirror with actual sink VDS.
2. Pick Rd for drain swing and bandwidth. For example a 250 fF load alone
   gives a pole of 2.5 GHz at about 255 Ω. This is an analytical scale,
   not a limit on valid designs. More resistance increases low-frequency
   gain for a given gm while spending headroom and bandwidth.
3. For first-pass shelf B dB use Rs = 2(10^(B/20)−1)/gm, then set
   Cs = 1/(2π fz Rs). Check (3), absolute gain at Nyquist and low-frequency
   attenuation. A 6 dB shelf typically gives less than 6 dB loaded peaking.
   Compare to the actual channel loss over the band. A peak by itself does
   not determine intersymbol interference.
4. Drive opposite AC halves, verify their complex difference and compute
   H = (outp−outn)/(inp−inn). Report 20 log10 |H| at the reference frequency,
   peak and Nyquist, then subtract the reference dB value for boost. The
   reference in v1 is 1 MHz, an approximation to DC. A separate measurement
   from transmitter terminals includes the channel and loading.
5. A resistor has one-sided open-circuit thermal PSD 4kTR. Independent
   equal leg noise adds in a voltage difference. For the shared bridge or
   common bias network, use the full differential noise transfer, including
   correlated terms. Divide output PSD by |H|² pointwise to refer noise to
   the driven differential input and integrate in Hz before taking RMS.
   Input-referred integrated noise cannot be subtracted directly from eye
   height. It also does not model data-dependent switching.
6. A weak memoryless cubic y = a1 x + a3 x³ driven by x = A cos(ωt)
   gives amplitudes |a1 A + 3 a3 A³/4| and |a3 A³/4| at ω and 3ω. This
   illustrates HD3 sensitivity to drive level. Real degeneration changes
   with frequency and loading attenuates each harmonic differently. Use
   the actual waveform and [HD3 and noise protocol](measurement-protocol.md).

## Link interpretation

At 5 Gb/s NRZ the symbol interval T is 200 ps and Nyquist is 2.5 GHz.
For a linear link with unit step response s₀(t), its rectangular-symbol
pulse is p(t) = s₀(t) − s₀(t−T). Include finite edge shaping and loading
in s₀. Samples hᵢ = p(t₀+iT) scaled by launch amplitude define the
main cursor h₀, precursors (i < 0) and postcursors (i > 0). After polarity
calibration and with symbols d in {−1,+1}, the linear prediction is
x[k] = Σᵢ hᵢ d[k−i] + n[k]. A one-tap behavioral DFE subtracts
b d̂[k−1] before slicing. With correct past decisions, b = h₁ cancels
the first postcursor. A wrong previous decision instead contributes
2 h₁ d[k−1]. An erroneous decision can propagate. Freeze tap, phase,
polarity, threshold and initial state before held-out scoring. The ideal
recursion assumes the previous decision is available inside one UI.
A physical feedback path must fit slicer, logic, feedback settling and
setup time within that interval, or implement and verify a speculative
alternative. No timing, power, standard compliance or BER follows from
this mathematical model.

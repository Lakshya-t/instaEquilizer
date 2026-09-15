from pathlib import Path
import subprocess
import numpy as np
import matplotlib.pyplot as plt

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = PROJECT_ROOT / "results"
RESULTS_DIR.mkdir(exist_ok=True)

circuit_path = RESULTS_DIR / "rc_equalizer_test.cir"
output_path = RESULTS_DIR / "freq_response.txt"
plot_path = RESULTS_DIR / "freq_response.png"

R = 1000
C = 100e-15

netlist = f"""
* Simple RC high-pass equalizer test
Vin in 0 AC 1
C1 in out {C}
R1 out 0 {R}

.control
set wr_singlescale
ac dec 200 1Meg 10Gig
wrdata {output_path.as_posix()} vdb(out)
quit
.endc

.end
"""

circuit_path.write_text(netlist)

subprocess.run(
    ["ngspice_con", "-b", str(circuit_path)],
    check=True,
)

data = np.loadtxt(output_path)

freq = data[:, 0]
gain_db = data[:, 1]

peak_gain = np.max(gain_db)
low_freq_gain = gain_db[0]
boost = peak_gain - low_freq_gain

print("Simulation complete")
print(f"R = {R} ohm")
print(f"C = {C} F")
print(f"Low-frequency gain = {low_freq_gain:.2f} dB")
print(f"Peak gain = {peak_gain:.2f} dB")
print(f"Boost = {boost:.2f} dB")

plt.figure(figsize=(8, 5))
plt.semilogx(freq, gain_db)
plt.grid(True, which="both")
plt.xlabel("Frequency (Hz)")
plt.ylabel("Gain (dB)")
plt.title("RC High-Pass Frequency Response")
plt.tight_layout()
plt.savefig(plot_path, dpi=200)

print(f"Plot saved to: {plot_path}")
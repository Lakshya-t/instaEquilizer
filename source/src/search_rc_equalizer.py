from pathlib import Path
import subprocess
import numpy as np
import matplotlib.pyplot as plt
import csv

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = PROJECT_ROOT / "results"
RESULTS_DIR.mkdir(exist_ok=True)

TARGET_BOOST_DB = 12.0
TARGET_GAIN_AT_2_5GHZ_DB = -1.0

FREQ_START = 1e6
FREQ_STOP = 10e9
TARGET_FREQ = 2.5e9

def run_simulation(r_value, c_value, trial_id):
    circuit_path = RESULTS_DIR / f"trial_{trial_id}.cir"
    output_path = RESULTS_DIR / f"trial_{trial_id}.txt"

    netlist = f"""
* RC high-pass equalizer trial
Vin in 0 AC 1
C1 in out {c_value}
R1 out 0 {r_value}

.control
set wr_singlescale
ac dec 200 {FREQ_START} {FREQ_STOP}
wrdata {output_path.as_posix()} vdb(out)
quit
.endc

.end
"""

    circuit_path.write_text(netlist)

    subprocess.run(
        ["ngspice_con", "-b", str(circuit_path)],
        check=True,
        capture_output=True,
        text=True,
    )

    data = np.loadtxt(output_path)
    freq = data[:, 0]
    gain_db = data[:, 1]

    low_gain = gain_db[0]
    peak_gain = np.max(gain_db)
    boost = peak_gain - low_gain

    gain_at_target = np.interp(TARGET_FREQ, freq, gain_db)

    score = 0
    score -= abs(boost - TARGET_BOOST_DB)
    score -= abs(gain_at_target - TARGET_GAIN_AT_2_5GHZ_DB) * 2

    return {
        "trial": trial_id,
        "R": r_value,
        "C": c_value,
        "low_gain": low_gain,
        "peak_gain": peak_gain,
        "boost": boost,
        "gain_at_2_5ghz": gain_at_target,
        "score": score,
        "freq": freq,
        "gain_db": gain_db,
        "circuit_path": circuit_path,
    }

def main():
    r_values = np.linspace(100, 5000, 20)
    c_values = np.logspace(-15, -12, 20)

    best = None
    history = []
    trial_id = 0

    for r in r_values:
        for c in c_values:
            result = run_simulation(r, c, trial_id)
            history.append(result)

            if best is None or result["score"] > best["score"]:
                best = result
                print(
                    f"New best: trial={trial_id}, "
                    f"R={r:.1f}, C={c:.2e}, "
                    f"boost={result['boost']:.2f} dB, "
                    f"gain@2.5GHz={result['gain_at_2_5ghz']:.2f} dB, "
                    f"score={result['score']:.2f}"
                )

            trial_id += 1

    history_path = RESULTS_DIR / "search_history.csv"
    with history_path.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["trial", "R", "C", "boost", "gain_at_2_5ghz", "score"])
        for item in history:
            writer.writerow([
                item["trial"],
                item["R"],
                item["C"],
                item["boost"],
                item["gain_at_2_5ghz"],
                item["score"],
            ])

    plot_path = RESULTS_DIR / "best_rc_response.png"
    plt.figure(figsize=(8, 5))
    plt.semilogx(best["freq"], best["gain_db"])
    plt.grid(True, which="both")
    plt.xlabel("Frequency (Hz)")
    plt.ylabel("Gain (dB)")
    plt.title("Best RC Equalizer Response")
    plt.tight_layout()
    plt.savefig(plot_path, dpi=200)

    print("\nBest design found")
    print(f"R = {best['R']:.2f} ohm")
    print(f"C = {best['C']:.3e} F")
    print(f"Boost = {best['boost']:.2f} dB")
    print(f"Gain at 2.5 GHz = {best['gain_at_2_5ghz']:.2f} dB")
    print(f"Score = {best['score']:.2f}")
    print(f"History saved to: {history_path}")
    print(f"Plot saved to: {plot_path}")

if __name__ == "__main__":
    main()
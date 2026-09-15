from pathlib import Path
import csv
import shutil
import subprocess

import matplotlib.pyplot as plt
import numpy as np


PROJECT_ROOT = Path(__file__).resolve().parents[1]
RESULTS_DIR = PROJECT_ROOT / "results" / "ctle_model"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)

NGSPICE_EXE = shutil.which("ngspice_con") or (
    Path.home() / "Downloads" / "ngspice-47_64" / "Spice64" / "bin" / "ngspice_con.exe"
)

NYQUIST_FREQ = 2.5e9
TARGET_PEAKING_DB = 6.0
TARGET_GAIN_AT_NYQUIST_DB = 0.0

FREQ_START = 10e6
FREQ_STOP = 10e9


def run_ctle_model(rz_ohm, cz_farad, rp_ohm, cp_farad, trial_id):
    """Simulate a simple CTLE-like zero-pole transfer model in Ngspice."""
    circuit_path = RESULTS_DIR / f"ctle_trial_{trial_id}.cir"
    output_path = RESULTS_DIR / f"ctle_trial_{trial_id}.txt"

    netlist = f"""
* CTLE-like zero-pole transfer model
* This is not a transistor CTLE. It is a behavioral circuit used to study
* equalizer shaping before moving to a MOS implementation.
Vin in 0 AC 1
Rz in z {rz_ohm}
Cz z out {cz_farad}
Rp out 0 {rp_ohm}
Cp out 0 {cp_farad}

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
        [str(NGSPICE_EXE), "-b", str(circuit_path)],
        check=True,
        capture_output=True,
        text=True,
    )

    data = np.loadtxt(output_path)
    freq = data[:, 0]
    gain_db = data[:, 1]

    low_freq_gain = gain_db[0]
    peak_gain = np.max(gain_db)
    peaking_db = peak_gain - low_freq_gain
    gain_at_nyquist = np.interp(NYQUIST_FREQ, freq, gain_db)

    score = 0.0
    score -= abs(peaking_db - TARGET_PEAKING_DB)
    score -= 2.0 * abs(gain_at_nyquist - TARGET_GAIN_AT_NYQUIST_DB)

    return {
        "trial": trial_id,
        "rz_ohm": rz_ohm,
        "cz_farad": cz_farad,
        "rp_ohm": rp_ohm,
        "cp_farad": cp_farad,
        "low_freq_gain": low_freq_gain,
        "peak_gain": peak_gain,
        "peaking_db": peaking_db,
        "gain_at_nyquist": gain_at_nyquist,
        "score": score,
        "freq": freq,
        "gain_db": gain_db,
        "circuit_path": circuit_path,
    }


def main():
    rz_values = np.linspace(100, 2000, 8)
    cz_values = np.logspace(-14, -12, 8)
    rp_values = np.linspace(200, 2000, 8)
    cp_values = np.logspace(-14, -12, 8)

    best = None
    history = []
    trial_id = 0

    for rz in rz_values:
        for cz in cz_values:
            for rp in rp_values:
                for cp in cp_values:
                    result = run_ctle_model(rz, cz, rp, cp, trial_id)
                    history.append(result)

                    if best is None or result["score"] > best["score"]:
                        best = result
                        print(
                            f"New best: trial={trial_id}, "
                            f"Rz={rz:.1f}, Cz={cz:.2e}, "
                            f"Rp={rp:.1f}, Cp={cp:.2e}, "
                            f"peaking={result['peaking_db']:.2f} dB, "
                            f"gain@2.5GHz={result['gain_at_nyquist']:.2f} dB, "
                            f"score={result['score']:.2f}"
                        )

                    trial_id += 1

    history_path = RESULTS_DIR / "ctle_search_history.csv"
    with history_path.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "trial",
                "Rz_ohm",
                "Cz_farad",
                "Rp_ohm",
                "Cp_farad",
                "peaking_db",
                "gain_at_2_5ghz_db",
                "score",
            ]
        )
        for item in history:
            writer.writerow(
                [
                    item["trial"],
                    item["rz_ohm"],
                    item["cz_farad"],
                    item["rp_ohm"],
                    item["cp_farad"],
                    item["peaking_db"],
                    item["gain_at_nyquist"],
                    item["score"],
                ]
            )

    best_netlist_path = RESULTS_DIR / "best_ctle_model.cir"
    best_netlist_path.write_text(best["circuit_path"].read_text())

    plot_path = RESULTS_DIR / "best_ctle_model_response.png"
    plt.figure(figsize=(8, 5))
    plt.semilogx(best["freq"], best["gain_db"])
    plt.axvline(NYQUIST_FREQ, linestyle="--", color="tab:red", label="2.5 GHz")
    plt.grid(True, which="both")
    plt.xlabel("Frequency (Hz)")
    plt.ylabel("Gain (dB)")
    plt.title("Best CTLE-Like Frequency Response")
    plt.legend()
    plt.tight_layout()
    plt.savefig(plot_path, dpi=200)

    print("\nBest CTLE-like design found")
    print(f"Rz = {best['rz_ohm']:.2f} ohm")
    print(f"Cz = {best['cz_farad']:.3e} F")
    print(f"Rp = {best['rp_ohm']:.2f} ohm")
    print(f"Cp = {best['cp_farad']:.3e} F")
    print(f"Peaking = {best['peaking_db']:.2f} dB")
    print(f"Gain at 2.5 GHz = {best['gain_at_nyquist']:.2f} dB")
    print(f"Score = {best['score']:.2f}")
    print(f"History saved to: {history_path}")
    print(f"Best netlist saved to: {best_netlist_path}")
    print(f"Plot saved to: {plot_path}")


if __name__ == "__main__":
    main()

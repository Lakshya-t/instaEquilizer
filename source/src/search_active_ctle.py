"""
search_active_ctle.py

This script simulates a simplified active CTLE circuit.

CTLE = Continuous-Time Linear Equalizer.

In high-speed SerDes receivers, a CTLE boosts high-frequency components
that were weakened by the channel.

This script does NOT use RL yet.
It uses grid search:
    try many circuit parameter combinations
    simulate each one using Ngspice
    calculate specs
    choose the best design

Later, we will replace grid search with RL.
"""

from pathlib import Path
import csv
import shutil
import subprocess

import numpy as np
import matplotlib.pyplot as plt


# ------------------------------------------------------------
# 1. Project folders
# ------------------------------------------------------------

PROJECT_ROOT = Path(__file__).resolve().parents[1]

RESULTS_DIR = PROJECT_ROOT / "results" / "active_ctle"
RESULTS_DIR.mkdir(parents=True, exist_ok=True)


# ------------------------------------------------------------
# 2. Find Ngspice
# ------------------------------------------------------------

# First try to find ngspice_con from PATH.
# If not found, use the common path from your extracted Ngspice folder.
NGSPICE_EXE = shutil.which("ngspice_con") or (
    Path.home()
    / "Downloads"
    / "ngspice-47_64"
    / "Spice64"
    / "bin"
    / "ngspice_con.exe"
)


# ------------------------------------------------------------
# 3. Target specifications
# ------------------------------------------------------------

# PCIe Gen2 data rate is 5 Gbps.
# For NRZ signaling, Nyquist frequency = data rate / 2 = 2.5 GHz.
NYQUIST_FREQ = 2.5e9

# For this prototype, we ask for moderate CTLE peaking.
# Official guideline says HF peaking boost can be around 3-12 dB.
TARGET_PEAKING_DB = 6.0

# We want the gain at Nyquist to be close to 0 dB.
# 0 dB means Vout_diff is about equal to Vin_diff.
TARGET_GAIN_AT_NYQUIST_DB = 0.0 

# Keep power below the hackathon limit.
MAX_POWER_MW = 15.0

# AC simulation frequency range.
FREQ_START = 10e6
FREQ_STOP = 10e9


# ------------------------------------------------------------
# 4. One simulation function
# ------------------------------------------------------------

def run_active_ctle(rd_ohm, rs_ohm, cs_farad, bias_current_amp, trial_id):
    """
    Simulate one active CTLE design.

    Parameters:
        rd_ohm:
            Load resistor value.
            Bigger RD usually increases gain but also affects bandwidth.

        rs_ohm:
            Source degeneration resistor.
            More degeneration usually lowers low-frequency gain.

        cs_farad:
            Source degeneration capacitor.
            At high frequency this capacitor bypasses part of Rs,
            so high-frequency gain increases.

        bias_current_amp:
            Tail bias current.
            More current can increase speed/gm but increases power.

        trial_id:
            Trial number, used to create unique output files.

    Returns:
        Dictionary containing simulated metrics and waveforms.
    """

    circuit_path = RESULTS_DIR / f"active_ctle_trial_{trial_id}.cir"
    output_path = RESULTS_DIR / f"active_ctle_trial_{trial_id}.txt"

    # Supply voltage.
    vdd = 1.2

    # Simple transistor dimensions for this educational prototype.
    # These are not PDK-accurate dimensions.
    # Later, W can become another tunable parameter.
    w_m = 20e-6
    l_m = 130e-9

    # Differential input:
    # Vinp has AC +0.5 V
    # Vinn has AC -0.5 V
    # So differential input = Vinp - Vinn = 1 V.
    #
    # Because input differential amplitude is 1 V,
    # differential gain in dB is simply:
    # 20*log10(abs(Voutp - Voutn)).
    netlist = f"""
* Simplified active CTLE using NMOS differential pair
* Educational prototype for AI-assisted analog equalizer sizing

* Power supply
VDD vdd 0 DC {vdd}

* Differential AC input
Vinp inp 0 DC 0.65 AC 0.5
Vinn inn 0 DC 0.65 AC -0.5

* Load resistors
RDp vdd outp {rd_ohm}
RDn vdd outn {rd_ohm}

* NMOS differential pair
M1 outp inp sp 0 nmod W={w_m} L={l_m}
M2 outn inn sn 0 nmod W={w_m} L={l_m}

* Source degeneration network
* Rs gives degeneration at low frequency.
* Cs bypasses degeneration at high frequency.
* This creates CTLE-style high-frequency peaking.
Rdeg sp sn {rs_ohm}
Cdeg sp sn {cs_farad}

* Ideal current sinks for biasing each side.
* Total current is approximately bias_current_amp.
Ibiasp sp 0 DC {bias_current_amp / 2}
Ibiasn sn 0 DC {bias_current_amp / 2}

* Simple Level-1 NMOS model.
* This is not an industrial PDK model.
* It is enough for understanding and prototype simulation.
.model nmod NMOS LEVEL=1 VTO=0.4 KP=250e-6 LAMBDA=0.05 CGSO=1e-10 CGDO=1e-10

.control
set wr_singlescale

* Run AC analysis with 200 points per decade.
ac dec 200 {FREQ_START} {FREQ_STOP}

* Create differential output voltage.
let vout_diff = v(outp) - v(outn)

* Since differential input is 1 V AC,
* gain_db = dB of differential output.
let gain_db = db(vout_diff)

* Save frequency and gain_db to text file.
wrdata {output_path.as_posix()} gain_db

quit
.endc

.end
"""

    # Write the SPICE circuit file.
    circuit_path.write_text(netlist)

    # Run Ngspice in batch mode.
    # Batch mode means no GUI opens.
    subprocess.run(
        [str(NGSPICE_EXE), "-b", str(circuit_path)],
        check=True,
        capture_output=True,
        text=True,
    )

    # Load Ngspice output.
    data = np.loadtxt(output_path)

    # Column 0 = frequency, column 1 = gain in dB.
    freq = data[:, 0]
    gain_db = data[:, 1]

    # Low-frequency gain is measured at the first simulated frequency.
    low_freq_gain = gain_db[0]

    # Peak gain is the maximum gain over the frequency sweep.
    peak_gain = np.max(gain_db)

    # CTLE peaking/boost means how much higher the peak is
    # compared to low-frequency gain.
    peaking_db = peak_gain - low_freq_gain

    # Gain at Nyquist frequency, 2.5 GHz.
    gain_at_nyquist = np.interp(NYQUIST_FREQ, freq, gain_db)

    # Approximate power:
    # P = VDD * total bias current.
    power_mw = vdd * bias_current_amp * 1000

    # ------------------------------------------------------------
    # Reward-like score
    # ------------------------------------------------------------
    # This is not RL yet.
    # It is just a scoring function used by grid search.
    #
    # Better score means:
    #   peaking closer to target
    #   Nyquist gain closer to target
    #   power under limit
    score = 0.0

    score -= abs(peaking_db - TARGET_PEAKING_DB)
    score -= 2.0 * abs(gain_at_nyquist - TARGET_GAIN_AT_NYQUIST_DB)

    if power_mw > MAX_POWER_MW:
        score -= 5.0 * (power_mw - MAX_POWER_MW)

    return {
        "trial": trial_id,
        "rd_ohm": rd_ohm,
        "rs_ohm": rs_ohm,
        "cs_farad": cs_farad,
        "bias_current_amp": bias_current_amp,
        "low_freq_gain": low_freq_gain,
        "peak_gain": peak_gain,
        "peaking_db": peaking_db,
        "gain_at_nyquist": gain_at_nyquist,
        "power_mw": power_mw,
        "score": score,
        "freq": freq,
        "gain_db": gain_db,
        "circuit_path": circuit_path,
    }


# ------------------------------------------------------------
# 5. Search over many designs
# ------------------------------------------------------------

def main():
    """
    Try many active CTLE parameter combinations and pick the best one.
    """

    # Candidate values.
    # These ranges are intentionally small for fast simulation.
    rd_values = np.linspace(300, 2000, 8)
    rs_values = np.linspace(20, 500, 8)
    cs_values = np.logspace(-15, -12, 8)
    bias_values = np.linspace(1e-3, 10e-3, 8)

    best = None
    history = []
    trial_id = 0

    total_trials = (
        len(rd_values)
        * len(rs_values)
        * len(cs_values)
        * len(bias_values)
    )

    print(f"Running {total_trials} active CTLE simulations...")

    for rd in rd_values:
        for rs in rs_values:
            for cs in cs_values:
                for bias in bias_values:
                    result = run_active_ctle(rd, rs, cs, bias, trial_id)
                    history.append(result)

                    if best is None or result["score"] > best["score"]:
                        best = result

                        print(
                            f"New best: trial={trial_id}, "
                            f"RD={rd:.1f} ohm, "
                            f"RS={rs:.1f} ohm, "
                            f"CS={cs:.2e} F, "
                            f"Ibias={bias * 1000:.2f} mA, "
                            f"peaking={result['peaking_db']:.2f} dB, "
                            f"gain@2.5GHz={result['gain_at_nyquist']:.2f} dB, "
                            f"power={result['power_mw']:.2f} mW, "
                            f"score={result['score']:.2f}"
                        )

                    trial_id += 1

    # Save history to CSV.
    history_path = RESULTS_DIR / "active_ctle_search_history.csv"

    with history_path.open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "trial",
                "RD_ohm",
                "RS_ohm",
                "CS_farad",
                "Ibias_amp",
                "low_freq_gain_db",
                "peak_gain_db",
                "peaking_db",
                "gain_at_2_5ghz_db",
                "power_mw",
                "score",
            ]
        )

        for item in history:
            writer.writerow(
                [
                    item["trial"],
                    item["rd_ohm"],
                    item["rs_ohm"],
                    item["cs_farad"],
                    item["bias_current_amp"],
                    item["low_freq_gain"],
                    item["peak_gain"],
                    item["peaking_db"],
                    item["gain_at_nyquist"],
                    item["power_mw"],
                    item["score"],
                ]
            )

    # Save best netlist.
    best_netlist_path = RESULTS_DIR / "best_active_ctle.cir"
    best_netlist_path.write_text(best["circuit_path"].read_text())

    # Plot best response.
    plot_path = RESULTS_DIR / "best_active_ctle_response.png"

    plt.figure(figsize=(8, 5))
    plt.semilogx(best["freq"], best["gain_db"])
    plt.axvline(NYQUIST_FREQ, linestyle="--", color="tab:red", label="2.5 GHz")
    plt.grid(True, which="both")
    plt.xlabel("Frequency (Hz)")
    plt.ylabel("Differential Gain (dB)")
    plt.title("Best Active CTLE Frequency Response")
    plt.legend()
    plt.tight_layout()
    plt.savefig(plot_path, dpi=200)

    print("\nBest active CTLE design found")
    print(f"RD = {best['rd_ohm']:.2f} ohm")
    print(f"RS = {best['rs_ohm']:.2f} ohm")
    print(f"CS = {best['cs_farad']:.3e} F")
    print(f"Ibias = {best['bias_current_amp'] * 1000:.2f} mA")
    print(f"Low-frequency gain = {best['low_freq_gain']:.2f} dB")
    print(f"Peak gain = {best['peak_gain']:.2f} dB")
    print(f"Peaking = {best['peaking_db']:.2f} dB")
    print(f"Gain at 2.5 GHz = {best['gain_at_nyquist']:.2f} dB")
    print(f"Power = {best['power_mw']:.2f} mW")
    print(f"Score = {best['score']:.2f}")
    print(f"History saved to: {history_path}")
    print(f"Best netlist saved to: {best_netlist_path}")
    print(f"Plot saved to: {plot_path}")


if __name__ == "__main__":
    main()
"""Verify the v1 passive, terminated RLC channel profiles using actual Ngspice."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
import math
from pathlib import Path
import re

import numpy as np

from .spice import EvidenceError, execute, read_log_sweep, seal

Z0_OHM = 50.0
SECTION_DELAY_S = 31.25e-12
SECTIONS = 8
SECTION_L_H = Z0_OHM * SECTION_DELAY_S
SECTION_C_F = SECTION_DELAY_S / Z0_OHM
F_START_HZ, F_END_HZ, POINTS_PER_DECADE = 1e7, 1e10, 100
NYQUIST_HZ = 2.5e9
S_TOLERANCE = 2e-7
PASSIVITY_TOLERANCE = 1e-8
COLUMNS = ("frequency", "input_real", "input_imag", "output_real", "output_imag")


@dataclass(frozen=True)
class Profile:
    dc_resistance_ohm: float
    skin_resistance_ohm: float
    skin_inductance_h: float

    def __post_init__(self) -> None:
        values = (self.dc_resistance_ohm, self.skin_resistance_ohm, self.skin_inductance_h)
        if any(isinstance(value, bool) or not isinstance(value, (int, float))
               or not math.isfinite(value) or value <= 0 for value in values):
            raise ValueError("all channel parameters must be finite and positive")


PROFILES = {
    "lower-loss": Profile(0.5, 5.0, 0.25e-9),
    "higher-loss": Profile(2.0, 18.0, 1.00e-9),
}


def scattering(profile: Profile, frequency_hz: float) -> tuple[complex, complex]:
    """Return S11 and S21 from the symmetric section ABCD model."""
    if not math.isfinite(frequency_hz) or frequency_hz < 0:
        raise ValueError("channel frequency must be finite and nonnegative")
    s = 2j * math.pi * frequency_hz
    r_skin = profile.skin_resistance_ohm
    z_skin = r_skin * s * profile.skin_inductance_h / (r_skin + s * profile.skin_inductance_h)
    half_z = (profile.dc_resistance_ohm + s * SECTION_L_H + z_skin) / 2
    y = s * SECTION_C_F
    a, b, c, d = np.linalg.matrix_power(
        np.array([[1 + half_z * y, half_z * (2 + half_z * y)], [y, 1 + half_z * y]]),
        SECTIONS,
    ).ravel()
    denominator = a + b / Z0_OHM + c * Z0_OHM + d
    return (a + b / Z0_OHM - c * Z0_OHM - d) / denominator, 2 / denominator


def ladder(profile: Profile, source: str, terminus: str, prefix: str, reference: str = "0") -> str:
    """Build one un-terminated leg with instance names local to a prefix."""
    if not all(re.fullmatch(r"[A-Za-z0-9_]+", value)
               for value in (source, terminus, prefix, reference)):
        raise ValueError("channel node names and prefix must be SPICE identifiers")
    if len({source.lower(), terminus.lower(), reference.lower()}) != 3:
        raise ValueError("channel source, terminus and reference nodes must differ")
    lines = []
    left = source
    for section in range(SECTIONS):
        middle = f"{prefix}_mid{section}"
        right = terminus if section == SECTIONS - 1 else f"{prefix}_edge{section}"
        for side, start, end in (("l", left, middle), ("r", middle, right)):
            label = f"{prefix}{section}{side}"
            lines.extend([
                f"Rdc_{label} {start} {label}_r {profile.dc_resistance_ohm / 2:.16g}",
                f"Lline_{label} {label}_r {label}_l {SECTION_L_H / 2:.16g}",
                f"Rskin_{label} {label}_l {end} {profile.skin_resistance_ohm / 2:.16g}",
                f"Lskin_{label} {label}_l {end} {profile.skin_inductance_h / 2:.16g}",
            ])
        lines.append(f"Cline_{prefix}{section} {middle} {reference} {SECTION_C_F:.16g}")
        left = right
    return "\n".join(lines)


def deck(profile: Profile) -> str:
    return f"""Passive matched RLC channel reference v1
Vsource vsrc 0 AC 1
Rsource vsrc input {Z0_OHM}
{ladder(profile, "input", "output", "line")}
Rload output 0 {Z0_OHM}
.control
set wr_singlescale
set wr_vecnames
set numdgt=16
ac dec {POINTS_PER_DECADE} {F_START_HZ} {F_END_HZ}
let input_real = real(v(input))
let input_imag = imag(v(input))
let output_real = real(v(output))
let output_imag = imag(v(output))
wrdata raw.tsv input_real input_imag output_real output_imag
quit
.endc
.end
"""


def measure(path: Path, profile: Profile) -> dict:
    rows = read_log_sweep(path, COLUMNS, F_START_HZ, F_END_HZ, POINTS_PER_DECADE)
    insertion_gains = []
    errors = []
    singular_values = []
    for frequency, in_r, in_i, out_r, out_i in rows:
        s11, s21 = 2 * complex(in_r, in_i) - 1, 2 * complex(out_r, out_i)
        if not all(math.isfinite(abs(port)) for port in (s11, s21, s11 + s21, s11 - s21)):
            raise EvidenceError("nonfinite channel scattering")
        if abs(s21) == 0:
            raise EvidenceError("zero transmission in the channel reference sweep")
        expected_s11, expected_s21 = scattering(profile, frequency)
        errors.append(max(abs(s11 - expected_s11), abs(s21 - expected_s21)))
        singular_values.append(max(abs(s11 + s21), abs(s11 - s21)))
        insertion_gains.append(20 * math.log10(abs(s21)))
    maximum_error = max(errors)
    passivity = max(singular_values)
    gain_nyquist = float(np.interp(math.log10(NYQUIST_HZ),
                                  [math.log10(row[0]) for row in rows], insertion_gains))
    return {
        "points": len(rows),
        "max_complex_s_error": maximum_error,
        "max_singular_value": passivity,
        "insertion_loss_at_2p5_ghz_db": -gain_nyquist,
        "verification_status": "passed" if (
            maximum_error < S_TOLERANCE and passivity <= 1 + PASSIVITY_TOLERANCE and gain_nyquist < 0
        ) else "failed",
    }


def run(root: Path, executable: str, profile_name: str) -> tuple[Path, dict]:
    profile = PROFILES[profile_name]
    inputs = {
        "protocol_version": 1,
        "evidence_class": "passive_channel_reference",
        "profile": profile_name,
        "section_count": SECTIONS,
        "section_inductance_h": SECTION_L_H,
        "section_capacitance_f": SECTION_C_F,
        "section_profile": asdict(profile),
        "port_impedance_ohm": Z0_OHM,
        "start_hz": F_START_HZ,
        "stop_hz": F_END_HZ,
        "points_per_decade": POINTS_PER_DECADE,
        "max_complex_s_tolerance": S_TOLERANCE,
        "passivity_tolerance": PASSIVITY_TOLERANCE,
    }
    directory, metadata = execute(root, f"channel-{profile_name}", deck(profile), executable, inputs)
    result = {"measurement_status": "not_run", "verification_status": "not_run"}
    if metadata["execution_status"] == "completed":
        try:
            result = {"measurement_status": "valid", **measure(directory / "raw.tsv", profile)}
        except EvidenceError as error:
            result = {"measurement_status": "invalid", "verification_status": "not_run", "reason": str(error)}
    seal(directory, metadata, result)
    return directory, {**result, "execution_status": metadata["execution_status"],
                       "execution_failure_reason": metadata["failure_reason"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ngspice", default="ngspice")
    parser.add_argument("--output", type=Path, default=Path("results/research"))
    parser.add_argument("--profile", choices=PROFILES)
    options = parser.parse_args()
    names = (options.profile,) if options.profile else PROFILES
    results = []
    for name in names:
        evidence, result = run(options.output, options.ngspice, name)
        results.append({"profile": name, "evidence": str(evidence), **result})
    print(json.dumps(results, indent=2))
    return 0 if all(result["verification_status"] == "passed" for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())

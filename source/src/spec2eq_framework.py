"""Compatibility entry point for the consolidated pre-RL baseline.

Run this file exactly as before:

    python3 src/spec2eq_framework.py

The implementation lives in ``pre_rl_baseline.py`` so that later RL code can
import the design dataclasses, netlist builder, batch evaluator, and scoring
function without copying them.
"""

from pre_rl_baseline import main


if __name__ == "__main__":
    main()

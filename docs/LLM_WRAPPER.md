# LLM Human-Interaction Wrapper

The hackathon lists LLM-based human interaction as a bonus. This project
implements a safety-first wrapper around the existing PPO/Ngspice flow.

## What it does

The user describes a target in ordinary language. The wrapper:

1. Converts the request into the supported `TargetSpecs` fields.
2. Rejects unknown fields and invalid numeric values.
3. Saves the resulting JSON for reproducibility.
4. Optionally launches the existing PPO optimizer.
5. Explains measured results from `final_validation.json`.

The LLM is not allowed to declare a circuit successful. Only Ngspice-derived
metrics and the existing metric checker decide pass/fail.

Every browser-triggered optimizer run is archived under
`results/llm_wrapper/runs/<UTC timestamp>/` with `request.json`, `specs.json`,
`run_manifest.json`, and a copy of `final_validation.json`. This prevents a
later quick demo run from silently replacing the evidence for an earlier
signoff run. The browser has separate actions for the latest archived wrapper
run and the preserved 45-corner sign-off bundle. A saved result is specific to
the request and run that produced it; changing the text box alone does not
change old measured results.

The “Explain latest saved run” button reads the latest archived wrapper run.
The “Explain 45-corner signoff” button reads
`results/rl_optimization/signoff_45_recovered/signoff_validation.json` when
that bundle exists. If the browser still shows only the old button, stop the
old server with `Ctrl+C`, restart it from the updated checkout, and refresh:

```bash
python3 src/llm_wrapper.py --serve --port 8765
```

## Offline browser demo

This requires no additional package:

```bash
cd /mnt/d/nebula_hackathon
source ~/ciel-venv/bin/activate
python3 src/llm_wrapper.py --serve --port 8765
```

Open <http://127.0.0.1:8765>. Use the offline parser checkbox for a fully
deterministic demo. The quick run defaults to one PPO episode, one step, and
one PVT corner so it does not unexpectedly start a long run.

For a real final run, use the normal documented command directly rather than
the browser quick-run button.

## Optional LLM-backed interpretation

The wrapper supports an OpenAI-compatible chat-completions endpoint. It does
not store credentials in the repository:

```bash
export LLM_API_KEY="your-key"
export LLM_MODEL="your-model"
# Optional for another compatible provider:
# export LLM_API_URL="https://provider.example/v1/chat/completions"
python3 src/llm_wrapper.py --text "Use 5 dB peaking near 2.1 GHz and power below 8 mW"
```

If the endpoint is unavailable, the wrapper safely falls back to its narrow
deterministic parser and says so in the output. It never silently treats an
LLM answer as measured circuit evidence.

## CLI examples

Interpret a request without starting simulation:

```bash
python3 src/llm_wrapper.py --offline \
  --text "Use about 5 dB peaking at 2.1 GHz, power below 8 mW, and eye height above 100 mV"
```

Explain the saved validation result:

```bash
python3 src/llm_wrapper.py \
  --explain results/rl_optimization/final_validation.json
```

The generated files are stored in `results/llm_wrapper/`, including
`latest_request.json` and `latest_specs.json`.

## Honest scope

This is an LLM-assisted specification and explanation layer. It does not
fine-tune the weights of an LLM. “Fine-tune” here means refining the circuit
target and rerunning the validated PPO/Ngspice design flow.

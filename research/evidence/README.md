# Archived simulator evidence

The initial reconstruction archive contains 135 sealed Ngspice runs and four aggregate files from the 2026-12-12 Cloud experiments. It includes the superseded lock and exploratory runs under their original identities, both device-protocol versions including failed checks, the exact OP/AC screen and each of its five physical failures. Run manifests record source revision, dirty identifiers where present, model hashes, simulator version, execution status and all payload digests. The archive contains no PDK model files. The PDK path recorded in a deck is the original invocation path.

Verify the archive digest against the committed [index](initial-reconstruction-index.json). Extract into a new local directory when inspecting the run files.

```sh
sha256sum research/evidence/initial-reconstruction-2026-12-12.zip
python3 -m zipfile -e research/evidence/initial-reconstruction-2026-12-12.zip results/checkpoint
python3 -m research.instaequilizer.evidence \
  results/checkpoint/legacy-op-2076e61ba25c40e0bcc45162ab9c1079 --independent-legacy-op
```

The ZIP records earlier executions. Use the commands in each protocol to produce fresh measurements. See [progress](../../PROGRESS.md) for gate status and result boundaries.

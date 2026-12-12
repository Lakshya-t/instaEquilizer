# Live schematic demonstration

From the repository root, use the pinned Ngspice and authenticated SKY130A paths from [installation](installation.md). The demo starts four fresh simulator processes with per-run netlists and logs. It covers the 1.8 V bridge CTLE nominal operating point, differential AC sweep and a 2.5 GHz tone transient, followed by the historical-design A01 operating-point reproduction.

```sh
python3 -m research.instaequilizer.demo --ngspice "$NGSPICE_EXE" \
  --pdk-root "$SKY130_PDK_ROOT" --output results/research
```

The output prints the archive path, SHA-256, simulation run IDs and observed outcome. Open the generated `report.html` in a browser. The plots come from the linked AC and transient raw tables, and each case links to its own measured data, netlist, stdout, stderr and manifest. The ZIP bundles the local report and run evidence for inspection offline. The archive excludes installed PDK models.

The expected result is successful simulation and valid measurements for all four cases. The canonical DC and transient physical guards should pass at nominal. The historical reproduction should show a tail below ground and a power-delivering ideal sink. The CLI exits nonzero on an incomplete or unexpected outcome and still exports available evidence. The report is a schematic test under the specified nominal stimulus and one historical-design counterexample. See [progress](../PROGRESS.md) for PVT, receiver and optimizer scope.

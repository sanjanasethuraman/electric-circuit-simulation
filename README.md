# DC circuit simulator

Solve a steady-state DC circuit containing resistors and ideal voltage sources.
The Python CLI reads one JSON file and writes two CSV reports using modified
nodal analysis.

## Run the sample with Docker

From the repository root, build the image and run the included voltage divider.

```bash
docker build -t circuit-sim .
mkdir -p output
docker run --rm \
  --user "$(id -u):$(id -g)" \
  --mount "type=bind,source=$PWD/input,target=/input,readonly" \
  --mount "type=bind,source=$PWD/output,target=/output" \
  circuit-sim /input/divider.json --output-dir /output
```

The CSV files appear in `output/` on the host. The `--user` option lets the
container write to the mounted directory with your user and group IDs.

## Circuit input

Use [the voltage divider](input/divider.json) as a starting point. Each entry in
the `components` array needs a unique string `name`, a `type`, and two distinct
string `nodes` in terminal order. Use the string `"0"` for ground.

| Component type | Value field | Meaning |
|---|---|---|
| `resistor` | `ohms` | Positive resistance in ohms |
| `voltage_source` | `volts` | Voltage at the first node relative to the second, in volts |

Every node must have a path to ground through the circuit. Loops made entirely
of ideal voltage sources have no unique DC solution. Invalid input and solver
errors produce a diagnostic on standard error and a nonzero exit code.

## CSV reports

- `node_voltages.csv` lists each node's voltage in volts relative to ground,
  including any node you use as the circuit output.
- `component_currents.csv` lists each component's terminals, voltage drop in
  volts, and current in amperes. Voltage drop is the first terminal's voltage
  minus the second's. Positive current flows from the first terminal to the
  second, and negative current flows in the opposite direction.

The sample produces `vin = 9 V`, `vout = 6 V`, and `3 mA` through each resistor.
The source current is `-3 mA` with its terminals listed as `vin`, then ground.
A successful run replaces the two report files in the chosen output directory.

## Run locally and test

With Python 3.13, from the repository root on macOS or Linux:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m circuit_sim input/divider.json --output-dir output
.venv/bin/python -m unittest discover -s tests -v
```

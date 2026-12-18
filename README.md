# DC circuit simulator

Solve a steady-state DC circuit containing resistors and ideal voltage sources.
The Python CLI reads one JSON file and writes two CSV reports using modified
nodal analysis.

## Circuit input

Use [the voltage divider](input/divider.json) as a starting point. Each entry in
the `components` array needs a unique string `name`, a `type`, and two distinct
string `nodes` in terminal order. Component and node names cannot have leading
or trailing whitespace. Use the string `"0"` for ground.

| Component type | Value field | Meaning |
|---|---|---|
| `resistor` | `ohms` | Positive resistance in ohms |
| `voltage_source` | `volts` | Voltage at the first node relative to the second, in volts |

Every node must have a path to ground through the circuit. Loops made entirely
of ideal voltage sources have no unique DC solution. Invalid input and solver
errors produce a diagnostic on standard error and a nonzero exit code.

The solver checks ideal source voltages and Kirchhoff's current law before
writing reports. The tolerance is the larger of a relative tolerance of
`1e-9` and an absolute tolerance of `1e-12 V` for voltage or `1e-12 A` for current.
The current check scales the relative tolerance by the largest branch current
at each node. A circuit with widely differing resistances may exceed the
precision of the solver.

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
If replacing the component report fails, the simulator attempts to restore the
previous node report, or removes the new node report if there was no previous one.
Use separate output directories for overlapping runs. An interruption between
the two replacements can leave reports from different runs.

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

## Run locally and test

On macOS or Linux, run these commands from the repository root with Python 3.13.

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m circuit_sim input/divider.json --output-dir output
.venv/bin/python -m unittest discover -s tests -v
```

GitHub Actions also builds the Docker image, runs the test suite inside it,
and runs the sample with bind-mounted input and output directories on pull requests.

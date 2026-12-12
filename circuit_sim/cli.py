"""Read a JSON circuit and write its DC results as CSV files."""

import argparse
import csv
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from .model import CircuitError, parse_circuit
from .solver import SimulationResult, solve_circuit

NODE_REPORT = "node_voltages.csv"
COMPONENT_REPORT = "component_currents.csv"


def write_results(result: SimulationResult, output_dir: Path) -> None:
    """Prepare both CSV files before replacing the output files."""
    output_dir.mkdir(parents=True, exist_ok=True)
    for filename in (NODE_REPORT, COMPONENT_REPORT):
        destination = output_dir / filename
        if destination.is_dir():
            raise IsADirectoryError(f"Expected an output file at {destination}")

    with TemporaryDirectory(dir=output_dir) as temporary_dir:
        staging = Path(temporary_dir)
        node_file = staging / NODE_REPORT
        component_file = staging / COMPONENT_REPORT
        with node_file.open("w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(("node", "voltage_v"))
            writer.writerows(result.node_voltages.items())

        with component_file.open("w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file)
            writer.writerow(
                (
                    "component",
                    "type",
                    "from_node",
                    "to_node",
                    "voltage_drop_v",
                    "current_a",
                )
            )
            for reading in result.components:
                component = reading.component
                writer.writerow(
                    (
                        component.name,
                        component.kind,
                        *component.nodes,
                        reading.voltage_drop,
                        reading.current,
                    )
                )

        node_file.replace(output_dir / NODE_REPORT)
        component_file.replace(output_dir / COMPONENT_REPORT)


def main(argv: list[str] | None = None) -> int:
    """Run one circuit simulation."""
    parser = argparse.ArgumentParser(description="Simulate a steady-state DC circuit.")
    parser.add_argument("input", type=Path, help="path to the circuit JSON file")
    parser.add_argument(
        "--output-dir", type=Path, required=True, help="destination for the CSV files"
    )
    args = parser.parse_args(argv)

    try:
        output_paths = {
            (args.output_dir / filename).resolve()
            for filename in (NODE_REPORT, COMPONENT_REPORT)
        }
        if args.input.resolve() in output_paths:
            raise CircuitError("The input file must be separate from the output files.")

        with args.input.open(encoding="utf-8") as file:
            circuit = parse_circuit(json.load(file))
        write_results(solve_circuit(circuit), args.output_dir)
    except (CircuitError, OSError, UnicodeError, json.JSONDecodeError) as error:
        print(f"circuit-sim: {error}", file=sys.stderr)
        return 1

    return 0

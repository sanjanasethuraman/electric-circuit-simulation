"""Read a JSON circuit and write its DC results as CSV files."""

import argparse
import csv
import json
import sys
from pathlib import Path
from shutil import copy2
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

        _publish_reports(node_file, component_file, output_dir)


def _publish_reports(node_file: Path, component_file: Path, output_dir: Path) -> None:
    """Restore the first report if publishing the second one fails."""
    node_destination = output_dir / NODE_REPORT
    previous_node_report = node_file.with_name("previous-node-voltages.csv")
    try:
        copy2(node_destination, previous_node_report, follow_symlinks=False)
    except FileNotFoundError:
        had_previous_report = False
    else:
        had_previous_report = True

    node_file.replace(node_destination)
    try:
        component_file.replace(output_dir / COMPONENT_REPORT)
    except OSError as write_error:
        try:
            if had_previous_report:
                previous_node_report.replace(node_destination)
            else:
                node_destination.unlink(missing_ok=True)
        except OSError as restore_error:
            raise OSError(
                f"Could not publish both reports ({write_error}) or restore the "
                f"previous node report ({restore_error})."
            ) from restore_error
        raise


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

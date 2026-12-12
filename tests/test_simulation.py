"""Verify DC solutions, input validation, and the CLI reports."""

import csv
import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from circuit_sim.cli import write_results
from circuit_sim.model import CircuitError, Component, parse_circuit
from circuit_sim.solver import solve_circuit

DIVIDER = Path(__file__).resolve().parents[1] / "input" / "divider.json"


class SolverTests(unittest.TestCase):
    def test_parallel_branches_and_reversed_terminals(self):
        circuit = (
            Component("R1", "resistor", ("a", "0"), 1000),
            Component("R2", "resistor", ("0", "a"), 2000),
            Component("V1", "voltage_source", ("0", "a"), -12),
        )
        result = solve_circuit(circuit)
        readings = {reading.component.name: reading for reading in result.components}

        self.assertAlmostEqual(result.node_voltages["a"], 12.0)
        self.assertAlmostEqual(readings["R1"].current, 0.012)
        self.assertAlmostEqual(readings["R2"].current, -0.006)
        self.assertAlmostEqual(readings["R2"].voltage_drop, -12.0)
        self.assertAlmostEqual(readings["V1"].current, 0.018)

    def test_source_between_two_non_ground_nodes(self):
        circuit = (
            Component("R1", "resistor", ("a", "0"), 1000),
            Component("V1", "voltage_source", ("a", "b"), 6),
            Component("R2", "resistor", ("b", "0"), 2000),
        )
        result = solve_circuit(circuit)
        self.assertAlmostEqual(result.node_voltages["a"], 2.0)
        self.assertAlmostEqual(result.node_voltages["b"], -4.0)
        self.assertAlmostEqual(result.components[1].current, -0.002)

    def test_two_independent_voltage_sources(self):
        circuit = (
            Component("V1", "voltage_source", ("a", "0"), 12),
            Component("V2", "voltage_source", ("b", "0"), 5),
            Component("R1", "resistor", ("a", "b"), 1000),
        )
        result = solve_circuit(circuit)
        first_source, second_source, resistor = result.components
        self.assertAlmostEqual(first_source.current, -0.007)
        self.assertAlmostEqual(second_source.current, 0.007)
        self.assertAlmostEqual(resistor.current, 0.007)
        with self.assertRaises(TypeError):
            result.node_voltages["a"] = 0

    def test_wheatstone_bridge(self):
        circuit = (
            Component("V1", "voltage_source", ("supply", "0"), 10),
            Component("R1", "resistor", ("supply", "left"), 100),
            Component("R2", "resistor", ("left", "0"), 100),
            Component("R3", "resistor", ("supply", "right"), 100),
            Component("R4", "resistor", ("right", "0"), 200),
            Component("R5", "resistor", ("left", "right"), 100),
        )
        result = solve_circuit(circuit)
        _, r1, r2, _, _, bridge = result.components
        self.assertAlmostEqual(result.node_voltages["left"], 70 / 13)
        self.assertAlmostEqual(result.node_voltages["right"], 80 / 13)
        self.assertAlmostEqual(bridge.current, -1 / 130)
        self.assertAlmostEqual(-r1.current + r2.current + bridge.current, 0, places=12)

    def test_rejects_voltage_drop_lost_to_roundoff(self):
        circuit = (
            Component("V1", "voltage_source", ("a", "0"), 1),
            Component("R1", "resistor", ("a", "b"), 1e-17),
            Component("R2", "resistor", ("b", "0"), 1),
        )
        with self.assertRaisesRegex(CircuitError, "Kirchhoff's current law"):
            solve_circuit(circuit)

    def test_accepts_widely_different_resistances_within_tolerance(self):
        circuit = (
            Component("V1", "voltage_source", ("a", "0"), 1),
            Component("R1", "resistor", ("a", "b"), 1),
            Component("R2", "resistor", ("b", "0"), 1e7),
        )
        result = solve_circuit(circuit)
        expected_current = 1 / (1 + 1e7)
        for reading in result.components[1:]:
            self.assertAlmostEqual(reading.current, expected_current, places=14)

    def test_rejects_source_voltage_lost_to_roundoff(self):
        circuit = (
            Component("V1", "voltage_source", ("a", "0"), 1e16),
            Component("V2", "voltage_source", ("b", "a"), 1),
        )
        with self.assertRaisesRegex(CircuitError, "voltage of source 'V2'"):
            solve_circuit(circuit)

    def test_floating_nodes_are_rejected(self):
        circuit = (
            Component("R1", "resistor", ("0", "a"), 100),
            Component("R2", "resistor", ("b", "c"), 100),
        )
        with self.assertRaisesRegex(CircuitError, r"Floating nodes.*'b', 'c'"):
            solve_circuit(circuit)

    def test_parallel_ideal_sources_have_no_unique_solution(self):
        for volts in (5, 6):
            with self.subTest(volts=volts):
                circuit = (
                    Component("V1", "voltage_source", ("a", "0"), 5),
                    Component("V2", "voltage_source", ("a", "0"), volts),
                )
                with self.assertRaisesRegex(CircuitError, "no unique DC solution"):
                    solve_circuit(circuit)


class ValidationTests(unittest.TestCase):
    def test_rejects_empty_circuit(self):
        with self.assertRaisesRegex(CircuitError, "nonempty array"):
            parse_circuit({"components": []})

    def test_rejects_duplicate_component_names(self):
        resistor = {"name": "R1", "type": "resistor", "nodes": ["0", "a"], "ohms": 100}
        with self.assertRaisesRegex(CircuitError, "Duplicate component name 'R1'"):
            parse_circuit({"components": [resistor, resistor | {"nodes": ["0", "b"]}]})

    def test_rejects_unsupported_component_type(self):
        with self.assertRaisesRegex(CircuitError, "unsupported type 'capacitor'"):
            parse_circuit({"components": [{"name": "C1", "type": "capacitor"}]})

    def test_rejects_identifiers_with_surrounding_whitespace(self):
        resistor = {"name": "R1", "type": "resistor", "nodes": ["0", "a"], "ohms": 100}
        for overrides in ({"name": " R1"}, {"name": "R1 "}, {"nodes": ["0", "a "]}):
            with self.subTest(overrides=overrides):
                with self.assertRaisesRegex(CircuitError, "surrounding whitespace"):
                    parse_circuit({"components": [resistor | overrides]})

    def test_invalid_resistance_values_are_rejected(self):
        for value in (0, -10, True, "1000", float("inf"), float("nan")):
            with self.subTest(value=value), self.assertRaises(CircuitError):
                resistor = {
                    "name": "R1",
                    "type": "resistor",
                    "nodes": ["0", "a"],
                    "ohms": value,
                }
                parse_circuit({"components": [resistor]})


class CliTests(unittest.TestCase):
    def run_cli(self, source: Path, output: Path) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [
                sys.executable,
                "-m",
                "circuit_sim",
                str(source),
                "--output-dir",
                str(output),
            ],
            check=False,
            capture_output=True,
            text=True,
        )

    def test_divider_writes_both_csv_reports(self):
        with TemporaryDirectory() as directory:
            output = Path(directory) / "reports"
            output.mkdir()
            node_report = output / "node_voltages.csv"
            component_report = output / "component_currents.csv"
            node_report.write_text("previous nodes", encoding="utf-8")
            component_report.write_text("previous components", encoding="utf-8")
            run = self.run_cli(DIVIDER, output)
            self.assertEqual(run.returncode, 0, run.stderr)
            with node_report.open(newline="", encoding="utf-8") as file:
                nodes = {
                    row["node"]: float(row["voltage_v"]) for row in csv.DictReader(file)
                }
            with component_report.open(newline="", encoding="utf-8") as file:
                readings = {row["component"]: row for row in csv.DictReader(file)}

        self.assertEqual(nodes.keys(), {"0", "vin", "vout"})
        for node, voltage in (("0", 0), ("vin", 9), ("vout", 6)):
            self.assertAlmostEqual(nodes[node], voltage)
        self.assertEqual(set(readings), {"V1", "R1", "R2"})
        terminals = (readings["R1"]["from_node"], readings["R1"]["to_node"])
        self.assertEqual(terminals, ("vin", "vout"))
        expected = (("V1", 9, -0.003), ("R1", 3, 0.003), ("R2", 6, 0.003))
        for name, drop, current in expected:
            self.assertAlmostEqual(float(readings[name]["voltage_drop_v"]), drop)
            self.assertAlmostEqual(float(readings[name]["current_a"]), current)

    def test_missing_ground_fails_without_writing_reports(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "ungrounded.json"
            output = Path(directory) / "reports"
            resistor = {
                "name": "R1",
                "type": "resistor",
                "nodes": ["a", "b"],
                "ohms": 100,
            }
            source.write_text(
                json.dumps({"components": [resistor]}),
                encoding="utf-8",
            )
            run = self.run_cli(source, output)
            self.assertEqual(run.returncode, 1)
            self.assertIn("must include ground node", run.stderr)
            self.assertFalse(output.exists())

    def test_malformed_json_reports_an_error(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "broken.json"
            output = Path(directory) / "reports"
            source.write_text("{", encoding="utf-8")
            run = self.run_cli(source, output)
            self.assertEqual(run.returncode, 1)
            self.assertIn("line 1 column 2", run.stderr)
            self.assertFalse(output.exists())

    def test_missing_input_path_reports_an_error(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "missing.json"
            output = Path(directory) / "reports"
            run = self.run_cli(source, output)
            self.assertEqual(run.returncode, 1)
            self.assertIn("missing.json", run.stderr)
            self.assertFalse(output.exists())

    def test_failed_second_report_replacement_restores_previous_output(self):
        with DIVIDER.open(encoding="utf-8") as file:
            result = solve_circuit(parse_circuit(json.load(file)))
        replace = Path.replace

        def fail_component_replacement(source: Path, target: Path) -> Path:
            if target.name == "component_currents.csv":
                raise PermissionError("could not replace component report")
            return replace(source, target)

        for had_previous_reports in (True, False):
            with self.subTest(had_previous_reports=had_previous_reports):
                with TemporaryDirectory() as directory:
                    output = Path(directory)
                    node_report = output / "node_voltages.csv"
                    component_report = output / "component_currents.csv"
                    if had_previous_reports:
                        node_report.write_text("previous nodes", encoding="utf-8")
                        component_report.write_text(
                            "previous components", encoding="utf-8"
                        )

                    with patch.object(Path, "replace", fail_component_replacement):
                        with self.assertRaisesRegex(
                            PermissionError, "component report"
                        ):
                            write_results(result, output)

                    if had_previous_reports:
                        self.assertEqual(
                            node_report.read_text(encoding="utf-8"), "previous nodes"
                        )
                        self.assertEqual(
                            component_report.read_text(encoding="utf-8"),
                            "previous components",
                        )
                    else:
                        self.assertEqual(list(output.iterdir()), [])

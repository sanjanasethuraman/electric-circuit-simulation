"""Verify DC solutions, input validation, and the CLI reports."""

import csv
import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from circuit_sim.model import CircuitError, Component, parse_circuit
from circuit_sim.solver import solve_circuit

DIVIDER = Path(__file__).resolve().parents[1] / "input" / "divider.json"


class SolverTests(unittest.TestCase):
    def test_parallel_branches_and_reversed_terminals(self):
        circuit = (
            Component("V1", "voltage_source", ("0", "a"), -12),
            Component("R1", "resistor", ("a", "0"), 1000),
            Component("R2", "resistor", ("0", "a"), 2000),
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
    def test_divider_writes_both_csv_reports(self):
        with TemporaryDirectory() as directory:
            output = Path(directory) / "reports"
            subprocess.run(
                [
                    sys.executable, "-m", "circuit_sim", str(DIVIDER),
                    "--output-dir", str(output),
                ],
                check=True,
                capture_output=True,
                text=True,
            )
            node_report = output / "node_voltages.csv"
            with node_report.open(newline="", encoding="utf-8") as file:
                nodes = {
                    row["node"]: float(row["voltage_v"]) for row in csv.DictReader(file)
                }
            component_report = output / "component_currents.csv"
            with component_report.open(newline="", encoding="utf-8") as file:
                readings = {row["component"]: row for row in csv.DictReader(file)}

        self.assertEqual(nodes.keys(), {"0", "vin", "vout"})
        for node, voltage in (("0", 0), ("vin", 9), ("vout", 6)):
            self.assertAlmostEqual(nodes[node], voltage)
        self.assertEqual(set(readings), {"V1", "R1", "R2"})
        terminals = (readings["R1"]["from_node"], readings["R1"]["to_node"])
        self.assertEqual(terminals, ("vin", "vout"))
        for name, drop, current in (("V1", 9, -0.003), ("R1", 3, 0.003), ("R2", 6, 0.003)):
            self.assertAlmostEqual(float(readings[name]["voltage_drop_v"]), drop)
            self.assertAlmostEqual(float(readings[name]["current_a"]), current)

    def test_missing_ground_fails_without_writing_reports(self):
        with TemporaryDirectory() as directory:
            source = Path(directory) / "ungrounded.json"
            output = Path(directory) / "reports"
            resistor = {"name": "R1", "type": "resistor", "nodes": ["a", "b"], "ohms": 100}
            source.write_text(
                json.dumps({"components": [resistor]}),
                encoding="utf-8",
            )
            run = subprocess.run(
                [
                    sys.executable, "-m", "circuit_sim", str(source),
                    "--output-dir", str(output),
                ],
                check=False,
                capture_output=True,
                text=True,
            )
            self.assertEqual(run.returncode, 1)
            self.assertIn("must include ground node", run.stderr)
            self.assertFalse(output.exists())

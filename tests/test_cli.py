"""Verify CLI diagnostics and CSV report publication."""

import csv
import json
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from circuit_sim.cli import write_results
from circuit_sim.model import parse_circuit
from circuit_sim.solver import solve_circuit

DIVIDER = Path(__file__).resolve().parents[1] / "input" / "divider.json"


class CliTests(unittest.TestCase):
    """Check exit codes, diagnostics, and report files."""

    def run_cli(self, source: Path, output: Path) -> subprocess.CompletedProcess[str]:
        """Run the module as a subprocess and capture both output streams."""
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
            """Fail only the second report so the real rollback code runs."""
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

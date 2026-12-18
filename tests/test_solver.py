"""Verify DC solutions, numerical tolerances, and circuit topology."""

import unittest

from circuit_sim.model import CircuitError, Component
from circuit_sim.solver import solve_circuit


class SolverTests(unittest.TestCase):
    """Check branch readings and rejection of unsolvable circuits."""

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

    def test_detects_loop_through_multiple_voltage_sources(self):
        circuit = (
            Component("V1", "voltage_source", ("a", "b"), 3),
            Component("V2", "voltage_source", ("b", "0"), 2),
            Component("V3", "voltage_source", ("a", "0"), 5),
        )
        with self.assertRaisesRegex(CircuitError, "Source 'V3' closes a loop"):
            solve_circuit(circuit)

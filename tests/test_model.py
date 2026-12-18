"""Verify validation of decoded circuit input."""

import unittest

from circuit_sim.model import CircuitError, parse_circuit


class ValidationTests(unittest.TestCase):
    """Check how the parser handles invalid component data."""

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

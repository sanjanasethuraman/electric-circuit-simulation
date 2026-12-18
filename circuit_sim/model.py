"""Circuit data and validation for the JSON input format."""

import math
from dataclasses import dataclass
from typing import Literal

GROUND = "0"
ComponentType = Literal["resistor", "voltage_source"]


class CircuitError(ValueError):
    """The circuit is invalid or has no computable DC solution."""


@dataclass(frozen=True)
class Component:
    """A two-terminal resistor or ideal voltage source.

    The value is resistance in ohms or voltage in volts. For a source, the
    voltage is measured at the first node relative to the second.
    """

    name: str
    kind: ComponentType
    nodes: tuple[str, str]
    value: float


def parse_circuit(data: object) -> tuple[Component, ...]:
    """Validate a decoded JSON circuit and return its components."""
    if not isinstance(data, dict):
        raise CircuitError("The circuit must be a JSON object.")

    entries = data.get("components")
    if not isinstance(entries, list) or not entries:
        raise CircuitError("'components' must be a nonempty array.")

    components: dict[str, Component] = {}
    for index, entry in enumerate(entries, start=1):
        component = _parse_component(entry, index)
        if component.name in components:
            raise CircuitError(f"Duplicate component name {component.name!r}.")
        components[component.name] = component

    if not any(GROUND in component.nodes for component in components.values()):
        raise CircuitError(f"The circuit must include ground node {GROUND!r}.")

    return tuple(components.values())


def _parse_component(entry: object, index: int) -> Component:
    """Validate one component, using its one-based index if its name is missing."""
    if not isinstance(entry, dict):
        raise CircuitError(f"Component {index} must be a JSON object.")

    name = entry.get("name")
    if not isinstance(name, str) or not name.strip():
        raise CircuitError(f"Component {index} needs a nonempty name.")
    if name != name.strip():
        raise CircuitError(f"Component name {name!r} has surrounding whitespace.")

    kind = entry.get("type")
    if kind == "resistor":
        value_field = "ohms"
    elif kind == "voltage_source":
        value_field = "volts"
    else:
        raise CircuitError(f"Component {name!r} has unsupported type {kind!r}.")

    nodes = entry.get("nodes")
    if (
        not isinstance(nodes, list)
        or len(nodes) != 2
        or not all(isinstance(node, str) and node.strip() for node in nodes)
        or nodes[0] == nodes[1]
    ):
        raise CircuitError(f"Component {name!r} needs two distinct node names.")
    if any(node != node.strip() for node in nodes):
        raise CircuitError(
            f"Component {name!r} has a node name with surrounding whitespace."
        )

    raw_value = entry.get(value_field)
    if type(raw_value) not in (int, float):
        raise CircuitError(f"Component {name!r} needs a numeric {value_field!r} value.")
    try:
        value = float(raw_value)
    except OverflowError as error:
        raise CircuitError(
            f"Component {name!r} needs a finite {value_field!r} value."
        ) from error
    if not math.isfinite(value):
        raise CircuitError(f"Component {name!r} needs a finite {value_field!r} value.")
    if kind == "resistor" and (value <= 0 or not math.isfinite(1.0 / value)):
        raise CircuitError(
            f"Resistor {name!r} needs positive resistance with a finite reciprocal."
        )

    return Component(name, kind, (nodes[0], nodes[1]), value)

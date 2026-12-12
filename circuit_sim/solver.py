"""Solve linear DC circuits using modified nodal analysis."""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from types import MappingProxyType

import numpy as np
from numpy.typing import NDArray

from .model import GROUND, CircuitError, Component

_RELATIVE_TOLERANCE = 1e-9
_ABSOLUTE_CURRENT_TOLERANCE = 1e-12  # amperes
_ABSOLUTE_VOLTAGE_TOLERANCE = 1e-12  # volts


@dataclass(frozen=True)
class ComponentResult:
    component: Component
    voltage_drop: float
    current: float


@dataclass(frozen=True)
class SimulationResult:
    node_voltages: Mapping[str, float]
    components: tuple[ComponentResult, ...]


def solve_circuit(components: tuple[Component, ...]) -> SimulationResult:
    """Compute node voltages and signed component readings for a validated circuit."""
    nodes = {node for component in components for node in component.nodes}
    _check_topology(nodes, components)

    node_indices = {node: index for index, node in enumerate(sorted(nodes - {GROUND}))}
    voltage_sources = (part for part in components if part.kind == "voltage_source")
    source_indices = {
        component.name: index
        for index, component in enumerate(voltage_sources, start=len(node_indices))
    }

    try:
        with np.errstate(over="raise", invalid="raise"):
            matrix, rhs = _build_equations(components, node_indices, source_indices)
            solution = np.linalg.solve(matrix, rhs)
    except np.linalg.LinAlgError as error:
        raise CircuitError(
            "The DC equations are singular or numerically unstable."
        ) from error
    except FloatingPointError as error:
        raise CircuitError(
            "The circuit exceeds the solver's numerical range."
        ) from error

    if not np.isfinite(solution).all():
        raise CircuitError("The circuit exceeds the solver's numerical range.")

    voltages = {GROUND: 0.0}
    for node, index in node_indices.items():
        voltages[node] = float(solution[index])

    readings = _component_readings(components, voltages, source_indices, solution)
    _check_current_balance(voltages, readings)
    return SimulationResult(MappingProxyType(voltages), readings)


def _build_equations(
    components: tuple[Component, ...],
    node_indices: dict[str, int],
    source_indices: dict[str, int],
) -> tuple[NDArray[np.float64], NDArray[np.float64]]:
    size = len(node_indices) + len(source_indices)
    matrix = np.zeros((size, size))
    rhs = np.zeros(size)

    for component in components:
        # The signs follow the first-to-second terminal direction.
        terminals = [
            (node_indices[node], sign)
            for node, sign in zip(component.nodes, (1, -1), strict=True)
            if node != GROUND
        ]
        if component.kind == "resistor":
            conductance = 1.0 / component.value
            for row, row_sign in terminals:
                for column, column_sign in terminals:
                    matrix[row, column] += row_sign * column_sign * conductance
        else:
            # The extra unknown is the current through the ideal source.
            source_index = source_indices[component.name]
            for node_index, sign in terminals:
                matrix[node_index, source_index] = sign
                matrix[source_index, node_index] = sign
            rhs[source_index] = component.value

    return matrix, rhs


def _component_readings(
    components: tuple[Component, ...],
    voltages: Mapping[str, float],
    source_indices: dict[str, int],
    solution: NDArray[np.float64],
) -> tuple[ComponentResult, ...]:
    readings = []
    for component in components:
        first_node, second_node = component.nodes
        voltage_drop = voltages[first_node] - voltages[second_node]
        if component.kind == "resistor":
            current = voltage_drop / component.value
        else:
            current = float(solution[source_indices[component.name]])
            if not math.isclose(
                voltage_drop,
                component.value,
                rel_tol=_RELATIVE_TOLERANCE,
                abs_tol=_ABSOLUTE_VOLTAGE_TOLERANCE,
            ):
                raise CircuitError(
                    f"The DC solution does not match the voltage of source "
                    f"{component.name!r} within numerical tolerance."
                )
        if not math.isfinite(voltage_drop) or not math.isfinite(current):
            raise CircuitError(
                f"Component {component.name!r} exceeds the solver's numerical range."
            )
        readings.append(ComponentResult(component, voltage_drop, current))

    return tuple(readings)


def _check_current_balance(
    voltages: Mapping[str, float], readings: tuple[ComponentResult, ...]
) -> None:
    """Verify Kirchhoff's current law against the reported branch currents."""
    node_currents: dict[str, list[float]] = {node: [] for node in voltages}
    for reading in readings:
        first_node, second_node = reading.component.nodes
        node_currents[first_node].append(reading.current)
        node_currents[second_node].append(-reading.current)

    for node, currents in node_currents.items():
        scale = max(map(abs, currents))
        if scale == 0:
            continue
        # Scale the sum so even large but finite branch currents can be checked.
        imbalance = math.fsum(current / scale for current in currents)
        tolerance = max(_RELATIVE_TOLERANCE, _ABSOLUTE_CURRENT_TOLERANCE / scale)
        if abs(imbalance) > tolerance:
            raise CircuitError(
                f"The current imbalance at node {node!r} exceeds the numerical "
                "tolerance for Kirchhoff's current law."
            )


def _check_topology(nodes: set[str], components: tuple[Component, ...]) -> None:
    """Reject ideal voltage-source loops and nodes disconnected from ground."""
    parents = {node: node for node in nodes}

    def find_root(node: str) -> str:
        while parents[node] != node:
            parents[node] = parents[parents[node]]
            node = parents[node]
        return node

    # Check source loops before joining nodes through any resistors.
    for component in sorted(components, key=lambda part: part.kind != "voltage_source"):
        first_root, second_root = map(find_root, component.nodes)
        if first_root == second_root and component.kind == "voltage_source":
            raise CircuitError(
                f"Source {component.name!r} closes a loop of ideal voltage sources. "
                "The circuit has no unique DC solution."
            )
        parents[first_root] = second_root

    ground_root = find_root(GROUND)
    floating = sorted(node for node in nodes if find_root(node) != ground_root)
    if floating:
        names = ", ".join(repr(node) for node in floating)
        raise CircuitError(f"Floating nodes have no path to ground: {names}.")

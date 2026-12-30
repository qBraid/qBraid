# Copyright 2025 qBraid
#
# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#     http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

"""
Module providing calibration-based qubit selection helpers for QbraidDevice

"""

from __future__ import annotations

import heapq
import math
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from qbraid_core.services.runtime.schemas import DeviceCalibration


def _is_error_rate(value: float) -> bool:
    """Whether a published error is usable as a rate, i.e. lies in ``[0, 1]``.

    The schema leaves these fields unbounded. A negative error would raise
    fidelity above 1 and so score better than a flawless qubit, which is why
    out-of-range values are excluded rather than clamped. NaN fails the
    comparison too.
    """
    return 0.0 <= value <= 1.0


def qubit_costs(calibration: DeviceCalibration) -> dict[int, float]:
    """Per-qubit cost as ``-log(fidelity)``, folding readout and gate errors.

    Metrics that are unpublished (``None``) contribute nothing, so a qubit is
    never penalized for data the provider does not report. A published metric
    outside ``[0, 1]`` costs the qubit ``inf``, the same as one that is
    certainly lossy. So does a readout or gate error flagged ``False`` in the
    qubit's ``calibrated`` object: the vendor marked that value as a
    placeholder, not a measurement. Flags on metrics the cost does not read
    (T1, T2, frequency) change nothing.
    """
    costs: dict[int, float] = {}
    for qubit_id, qubit in calibration.qubits.items():
        flags = qubit.calibrated
        readout_flag = flags.readout_error if flags is not None else None
        gate_flags = (flags.gate_error if flags is not None else None) or {}
        measurements = [(qubit.readout_error, readout_flag)]
        measurements.extend(
            (error, gate_flags.get(name)) for name, error in (qubit.gate_error or {}).items()
        )
        fidelity = 1.0
        for error, flag in measurements:
            if flag is False:
                fidelity = 0.0
                break
            if error is None:
                continue
            if not _is_error_rate(error):
                fidelity = 0.0
                break
            fidelity *= 1.0 - error
        costs[int(qubit_id)] = -math.log(fidelity) if fidelity > 0 else math.inf
    return costs


def edge_costs(
    calibration: DeviceCalibration, gate: str | None = None
) -> dict[tuple[int, int], float]:
    """Per-edge cost as ``-log(1 - error)``, keyed by normalized qubit pair.

    Reads the ``gateError`` metric only; other edge metrics such as
    ``gateLength`` are not error rates. When ``gate`` is None, each edge takes
    the lowest error among its calibrated two-qubit gates (the best gate
    available on that pair). An error outside ``[0, 1]`` costs the edge
    ``inf``, the same as one at 100%, and so does an entry flagged
    ``calibrated=False``, whose value is a placeholder.
    """
    available: set[str] = set()
    errors: dict[tuple[int, int], float] = {}
    for gate_name, entries in calibration.edges.get("gateError", {}).items():
        available.add(gate_name)
        if gate is not None and gate_name != gate:
            continue
        for entry in entries:
            pair = (min(entry.source, entry.target), max(entry.source, entry.target))
            # inf loses every comparison below, so a pair falls back to another
            # calibrated gate when one of its entries is out of range or flagged.
            usable = entry.calibrated is not False and _is_error_rate(entry.value)
            error = entry.value if usable else math.inf
            if pair not in errors or error < errors[pair]:
                errors[pair] = error
    if gate is not None and gate not in available:
        raise ValueError(
            f"Gate '{gate}' has no calibrated edges on this device. "
            f"Available gates: {sorted(available)}"
        )
    return {
        pair: -math.log(1.0 - error) if error < 1 else math.inf for pair, error in errors.items()
    }


# Paths kept at each length by the quick first guess in best_chain().
_GUESS_WIDTH = 200
# Slack for comparing costs that were summed in a different order.
_SLACK = 1 + 1e-9


def _chain_graph(
    node_costs: dict[int, float], edge_costs_map: dict[tuple[int, int], float], length: int
) -> dict[int, list[tuple[int, float]]]:
    """Each qubit that can be on a chain of ``length``, with its neighbors, cheapest edge first.

    No chain has an unusable edge or qubit on it, nor does one fit in a connected piece of
    fewer than ``length`` qubits.
    """
    edges = {edge: cost for edge, cost in edge_costs_map.items() if math.isfinite(cost)}
    adjacency: dict[int, list[tuple[int, float]]] = {
        node: [] for edge in edges for node in edge if math.isfinite(node_costs.get(node, 0.0))
    }
    for (node_a, node_b), cost in edges.items():
        if node_a in adjacency and node_b in adjacency:
            adjacency[node_a].append((node_b, cost))
            adjacency[node_b].append((node_a, cost))
    for neighbors in adjacency.values():
        neighbors.sort(key=lambda item: (item[1], item[0]))
    seen: set[int] = set()
    for start in list(adjacency):
        if start in seen:
            continue
        piece, stack = {start}, [start]
        while stack:
            for node, _ in adjacency[stack.pop()]:
                if node not in piece:
                    piece.add(node)
                    stack.append(node)
        seen |= piece
        if len(piece) < length:
            for node in piece:
                del adjacency[node]
    return adjacency


def best_chain(
    node_costs: dict[int, float],
    edge_costs_map: dict[tuple[int, int], float],
    length: int,
) -> list[int] | None:
    """Simple path of ``length`` qubits minimizing summed node and edge costs.

    Depth-first search that finds the exact optimum. It gives up on a path as soon as the
    cheapest way to complete it, ignoring whether qubits repeat, costs more than the best path
    known, starting from a quick guess. On a 108-qubit square lattice, ``length`` 25 takes well
    under a second and 30 a few seconds, while 40 may not finish in a minute.
    """

    def after_step(cost: float, edge_cost: float, node: int) -> float:
        """Cost of a path one step longer, always summed in this order so that ties stay ties."""
        return cost + edge_cost + node_costs.get(node, 0.0)

    adjacency = _chain_graph(node_costs, edge_costs_map, length)
    if not adjacency:
        return None

    # remaining[k][a, b]: a lower bound on the cost of k more steps after the step from a to b,
    # taken over all walks that do not turn straight back.
    remaining = [{(a, b): 0.0 for a in adjacency for b, _ in adjacency[a]}]
    for _ in range(length - 2):
        after = remaining[-1]
        # The cheapest ways on from each qubit. An edge listed in both directions appears twice,
        # so three of them always include one that does not turn back.
        onward = {
            b: heapq.nsmallest(
                3, ((after_step(after[b, c], cost, c), c) for c, cost in adjacency[b])
            )
            for b in adjacency
        }
        remaining.append(
            {(a, b): next((cost for cost, c in onward[b] if c != a), math.inf) for a, b in after}
        )

    # The guess: grow paths step by step, keeping only the most promising ones.
    paths: list[tuple[float, tuple[int, ...]]] = [
        (node_costs.get(start, 0.0), (start,)) for start in adjacency
    ]
    for left in reversed(range(length - 1)):
        longer = []
        for cost, path in paths:
            for node, edge_cost in adjacency[path[-1]]:
                if node not in path:
                    total = after_step(cost, edge_cost, node)
                    longer.append((total + remaining[left][path[-1], node], total, (*path, node)))
        paths = [(total, path) for _, total, path in heapq.nsmallest(_GUESS_WIDTH, longer)]
    limit = min((cost for cost, _ in paths), default=math.inf) * _SLACK

    best_cost = math.inf
    best_path: list[int] = []

    def extend(path: list[int], in_path: set[int], cost: float) -> None:
        nonlocal best_cost, best_path, limit
        if cost >= best_cost:
            return
        if len(path) == length:
            best_cost, best_path = cost, list(path)
            limit = min(limit, cost * _SLACK)
            return
        bound = remaining[length - len(path) - 1]
        for neighbor, edge_cost in adjacency[path[-1]]:
            if neighbor in in_path:
                continue
            total = after_step(cost, edge_cost, neighbor)
            if total + bound[path[-1], neighbor] > limit:
                continue
            in_path.add(neighbor)
            path.append(neighbor)
            extend(path, in_path, total)
            path.pop()
            in_path.remove(neighbor)

    for start in sorted(adjacency):
        extend([start], {start}, node_costs.get(start, 0.0))

    if not best_path:
        return None
    if best_path[0] > best_path[-1]:
        best_path.reverse()
    return best_path

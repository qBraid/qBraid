# Copyright 2026 qBraid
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
Tests for the search behind QbraidDevice.best_qubits().

"""

import math
import random
import sys
from collections.abc import Sequence
from itertools import permutations

import pytest

from qbraid.runtime.native.calibrations import best_chain

NodeCosts = dict[int, float]
EdgeCosts = dict[tuple[int, int], float]


def _lattice(width: int, height: int, rng: random.Random) -> tuple[NodeCosts, EdgeCosts]:
    """Costs of a square lattice, with a few edges missing or unusable."""
    edges = [(y * width + x, y * width + x + 1) for y in range(height) for x in range(width - 1)]
    edges += [(y * width + x, (y + 1) * width + x) for y in range(height - 1) for x in range(width)]
    node_costs = {node: rng.lognormvariate(-4, 0.7) for node in range(width * height)}
    edge_costs = {edge: rng.lognormvariate(-5, 0.6) for edge in edges if rng.random() > 0.1}
    edge_costs[rng.choice(list(edge_costs))] = math.inf
    return node_costs, edge_costs


def _cost(path: Sequence[int], node_costs: NodeCosts, edge_costs: EdgeCosts) -> float:
    """Cost of a path, or inf where two neighbors in it share no edge."""
    edges = (edge_costs.get((min(pair), max(pair)), math.inf) for pair in zip(path, path[1:]))
    return sum(node_costs[node] for node in path) + sum(edges)


def _search(
    node_costs: NodeCosts, edge_costs: EdgeCosts, length: int
) -> tuple[list[int] | None, int]:
    """The chain, and how many partial chains the search looked at to find it.

    Unlike seconds, that count is the same on every machine. A search that looks at more
    than a million is stopped.
    """
    steps = 0

    def count(frame, event: str, _: object) -> None:
        nonlocal steps
        steps += event == "call" and frame.f_code.co_name == "extend"
        assert steps <= 1_000_000

    before = sys.getprofile()
    sys.setprofile(count)
    try:
        return best_chain(node_costs, edge_costs, length), steps
    finally:
        sys.setprofile(before)


@pytest.mark.parametrize("length", [2, 3, 4, 5])
@pytest.mark.parametrize("seed", range(4))
def test_best_chain_is_the_cheapest_of_all_chains(seed: int, length: int) -> None:
    """Compared with every order of every choice of qubits."""
    node_costs, edge_costs = _lattice(3, 3, random.Random(seed))
    chain = best_chain(node_costs, edge_costs, length)
    best = min(_cost(path, node_costs, edge_costs) for path in permutations(range(9), length))
    assert chain is not None
    assert len(set(chain)) == length
    assert _cost(chain, node_costs, edge_costs) == pytest.approx(best)


def test_best_chain_finds_a_long_chain_on_a_large_lattice() -> None:
    """Without a bound on what is left to add, this search takes over ten seconds."""
    node_costs, edge_costs = _lattice(12, 9, random.Random(1))
    chain, steps = _search(node_costs, edge_costs, 25)
    assert chain is not None
    assert len(set(chain)) == 25
    assert math.isfinite(_cost(chain, node_costs, edge_costs))
    assert steps < 100_000  # 22,715 with the bound; without it, length 14 alone takes 163,582


def test_best_chain_does_not_search_where_no_chain_fits() -> None:
    """A chip with 24 usable qubits in a row has no chain of 25, and one unusable qubit in
    the middle of the row leaves no chain of 13."""
    edge_costs = {(qubit, qubit + 1): 0.01 for qubit in range(107)}
    node_costs = {qubit: 0.01 if qubit < 24 else math.inf for qubit in range(108)}
    assert _search(node_costs, edge_costs, 25) == (None, 0)
    assert best_chain(node_costs, edge_costs, 24) == list(range(24))
    node_costs[12] = math.inf
    assert _search(node_costs, edge_costs, 13) == (None, 0)
    assert best_chain(node_costs, edge_costs, 12) == list(range(12))


def test_best_chain_keeps_the_first_of_equal_chains() -> None:
    """Qubit 0 joined to 1, 2 and 3 at the same cost."""
    assert best_chain({}, {(0, 1): 0.01, (0, 2): 0.01, (0, 3): 0.01}, 2) == [0, 1]


def test_best_chain_allows_for_rounding() -> None:
    """Here the bound, summed from the other end, comes out just above the chain's cost."""
    node_costs = {0: 0.04, 1: 0.08, 2: 0.03}
    assert best_chain(node_costs, {(0, 1): 0.05, (1, 2): 0.06}, 3) == [0, 1, 2]


@pytest.mark.parametrize("node_cost, found", [(0.0, True), (math.inf, False)])
def test_best_chain_stops_early_when_no_chain_can_be_better(node_cost: float, found: bool) -> None:
    """A chip without published errors, and one with only unusable qubits. Neither may hang."""
    _, edge_costs = _lattice(12, 9, random.Random(1))
    edge_costs = {edge: 0.0 for edge in edge_costs}
    chain = best_chain({node: node_cost for node in range(108)}, edge_costs, 15)
    assert (chain is not None) == found


def test_best_chain_with_edges_listed_in_both_directions() -> None:
    """The bound must not take the way back for a way on."""
    edge_costs = {(0, 1): 1.0, (1, 0): 1.0, (1, 2): 1.0, (0, 3): 2.0}
    assert best_chain({}, edge_costs, 4) == [2, 1, 0, 3]


def test_best_chain_longer_than_the_device(monkeypatch: pytest.MonkeyPatch) -> None:
    """The answer comes back before any table of that length is built."""
    monkeypatch.setattr("qbraid.runtime.native.calibrations.heapq.nsmallest", None)
    assert best_chain({}, {(0, 1): 0.01, (1, 2): 0.01}, 4) is None

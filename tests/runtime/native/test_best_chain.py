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
from itertools import permutations

import pytest

from qbraid.runtime.native.calibrations import best_chain


def _lattice(width, height, rng):
    """Costs of a square lattice, with a few edges missing or unusable."""
    edges = [(y * width + x, y * width + x + 1) for y in range(height) for x in range(width - 1)]
    edges += [(y * width + x, (y + 1) * width + x) for y in range(height - 1) for x in range(width)]
    node_costs = {node: rng.lognormvariate(-4, 0.7) for node in range(width * height)}
    edge_costs = {edge: rng.lognormvariate(-5, 0.6) for edge in edges if rng.random() > 0.1}
    edge_costs[rng.choice(list(edge_costs))] = math.inf
    return node_costs, edge_costs


def _cost(path, node_costs, edge_costs):
    """Cost of a path, or inf where two neighbors in it share no edge."""
    edges = (edge_costs.get((min(pair), max(pair)), math.inf) for pair in zip(path, path[1:]))
    return sum(node_costs[node] for node in path) + sum(edges)


@pytest.mark.parametrize("length", [2, 3, 4, 5])
@pytest.mark.parametrize("seed", range(4))
def test_best_chain_is_the_cheapest_of_all_chains(seed, length):
    """Compared with every order of every choice of qubits."""
    node_costs, edge_costs = _lattice(3, 3, random.Random(seed))
    chain = best_chain(node_costs, edge_costs, length)
    best = min(_cost(path, node_costs, edge_costs) for path in permutations(range(9), length))
    assert len(set(chain)) == length
    assert _cost(chain, node_costs, edge_costs) == pytest.approx(best)


def test_best_chain_finds_a_long_chain_on_a_large_lattice():
    """Without a bound on what is left to add, this search takes hours."""
    node_costs, edge_costs = _lattice(12, 9, random.Random(1))
    chain = best_chain(node_costs, edge_costs, 25)
    assert len(set(chain)) == 25
    assert math.isfinite(_cost(chain, node_costs, edge_costs))

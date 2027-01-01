# Copyright 2027 qBraid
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

"""Tests for the Qrisp-to-Cirq converter."""

import pytest

from qbraid.transpiler import transpile
from qbraid.transpiler.conversions.qrisp import qrisp_to_cirq


@pytest.mark.parametrize("use_transpile", [False, True], ids=["direct", "transpile"])
@pytest.mark.parametrize("with_barriers", [False, True], ids=["no-barriers", "barriers"])
def test_qrisp_to_cirq_barriers(use_transpile: bool, with_barriers: bool) -> None:
    """Reproduce #1551 and verify that barrier removal preserves the input and gates."""
    qrisp = pytest.importorskip("qrisp")
    cirq = pytest.importorskip("cirq")
    source = qrisp.QuantumCircuit(2)
    source.h(0)
    if with_barriers:
        source.barrier(source.qubits)
    source.cx(0, 1)
    if with_barriers:
        source.barrier([source.qubits[1]])
    original_data = source.data
    original_instructions = list(original_data)
    q0, q1 = cirq.LineQubit.range(2)
    expected = cirq.Circuit(cirq.H(q0), cirq.CNOT(q0, q1))

    if use_transpile:
        converted = transpile(source, "cirq", max_path_attempts=1)
    else:
        converted = qrisp_to_cirq(source)

    assert converted == expected
    assert source.data is original_data
    assert source.data == original_instructions

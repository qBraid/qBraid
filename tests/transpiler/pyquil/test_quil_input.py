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

# Portions of this file are adapted from Cirq
# (https://github.com/quantumlib/Cirq/blob/v1.4.0/cirq-rigetti/cirq_rigetti/quil_input_test.py),
# with modifications by qBraid. The original Apache-2.0 License notice is available at:
# https://github.com/quantumlib/Cirq/blob/v1.4.0/LICENSE

"""
Module for testing qBraid quil input.

"""
import numpy as np
import pytest
from cirq import Circuit, LineQubit
from cirq.ops import (
    CCNOT,
    CNOT,
    CSWAP,
    CZ,
    ISWAP,
    SWAP,
    H,
    I,
    MeasurementGate,
    ResetChannel,
    S,
    T,
    X,
    Y,
    Z,
    rx,
    ry,
    rz,
)

try:
    from pyquil import Program
    from pyquil.simulation.tools import program_unitary

    from qbraid.transpiler.conversions.pyquil.cirq_quil_input import (
        UndefinedQuilGate,
        UnsupportedQuilInstruction,
        circuit_from_quil,
        cphase,
        cphase00,
        cphase01,
        cphase10,
        pswap,
        xy,
    )

    pyquil_not_installed = False
except ImportError:
    pyquil_not_installed = True

pytestmark = pytest.mark.skipif(pyquil_not_installed, reason="pyquil not installed")

QUIL_PROGRAM = """
DECLARE ro BIT[3]
I 0
I 1
I 2
X 0
Y 1
Z 2
H 0
S 1
T 2
PHASE(pi/8) 0
PHASE(pi/8) 1
PHASE(pi/8) 2
RX(pi/2) 0
RY(pi/2) 1
RZ(pi/2) 2
CZ 0 1
CNOT 1 2
CPHASE(pi/2) 0 1
CPHASE00(pi/2) 1 2
CPHASE01(pi/2) 0 1
CPHASE10(pi/2) 1 2
ISWAP 0 1
PSWAP(pi/2) 1 2
SWAP 0 1
XY(pi/2) 1 2
CCNOT 0 1 2
CSWAP 0 1 2
MEASURE 0 ro[0]
MEASURE 1 ro[1]
MEASURE 2 ro[2]
"""


def test_circuit_from_quil():
    """Test conversion of a Quil program to a Cirq Circuit."""
    q0, q1, q2 = LineQubit.range(3)
    cirq_circuit = Circuit(
        [
            I(q0),
            I(q1),
            I(q2),
            X(q0),
            Y(q1),
            Z(q2),
            H(q0),
            S(q1),
            T(q2),
            Z(q0) ** (1 / 8),
            Z(q1) ** (1 / 8),
            Z(q2) ** (1 / 8),
            rx(np.pi / 2)(q0),
            ry(np.pi / 2)(q1),
            rz(np.pi / 2)(q2),
            CZ(q0, q1),
            CNOT(q1, q2),
            cphase(np.pi / 2)(q0, q1),
            cphase00(np.pi / 2)(q1, q2),
            cphase01(np.pi / 2)(q0, q1),
            cphase10(np.pi / 2)(q1, q2),
            ISWAP(q0, q1),
            pswap(np.pi / 2)(q1, q2),
            SWAP(q0, q1),
            xy(np.pi / 2)(q1, q2),
            CCNOT(q0, q1, q2),
            CSWAP(q0, q1, q2),
            MeasurementGate(1, key="ro[0]")(q0),
            MeasurementGate(1, key="ro[1]")(q1),
            MeasurementGate(1, key="ro[2]")(q2),
        ]
    )
    # build the same Circuit, using Quil
    quil_circuit = circuit_from_quil(QUIL_PROGRAM)
    # test Circuit equivalence
    assert cirq_circuit == quil_circuit

    pyquil_circuit = Program(QUIL_PROGRAM)
    # drop declare and measures, get Program unitary
    pyquil_unitary = program_unitary(pyquil_circuit[1:-3], n_qubits=3)
    # fix qubit order convention
    cirq_circuit_swapped = Circuit(SWAP(q0, q2), cirq_circuit[:-1], SWAP(q0, q2))
    # get Circuit unitary
    cirq_unitary = cirq_circuit_swapped.unitary()
    # test unitary equivalence
    assert np.isclose(pyquil_unitary, cirq_unitary).all()


QUIL_PROGRAM_WITH_DEFGATE = """
DEFGATE MYZ:
    1,0
    0,-1

X 0
MYZ 0
"""


def test_quil_with_defgate():
    """Test conversion of a Quil program with DEFGATE to a Cirq Circuit."""
    q0 = LineQubit(0)
    cirq_circuit = Circuit([X(q0), Z(q0)])
    quil_circuit = circuit_from_quil(QUIL_PROGRAM_WITH_DEFGATE)
    assert np.isclose(quil_circuit.unitary(), cirq_circuit.unitary()).all()


QUIL_PROGRAM_WITH_PARAMETERIZED_DEFGATE = """
DEFGATE MYPHASE(%phi):
    1,0
    0,EXP(i*%phi)

X 0
MYPHASE 0
"""


def test_unsupported_quil_instruction():
    """Test that unsupported Quil instructions raise an exception."""

    with pytest.raises(UnsupportedQuilInstruction):
        circuit_from_quil("NOP")

    with pytest.raises(UnsupportedQuilInstruction):
        circuit_from_quil('PRAGMA ADD-KRAUS X 0 "(0.0 1.0 1.0 0.0)"')

    with pytest.raises(UnsupportedQuilInstruction):
        circuit_from_quil(QUIL_PROGRAM_WITH_PARAMETERIZED_DEFGATE)


def test_undefined_quil_gate():
    """There are no such things as FREDKIN & TOFFOLI in Quil. The standard
    names for those gates in Quil are CSWAP and CCNOT. Of course, they can
    be defined via DEFGATE / DEFCIRCUIT."""
    with pytest.raises(UndefinedQuilGate):
        circuit_from_quil("FREDKIN 0 1 2")

    with pytest.raises(UndefinedQuilGate):
        circuit_from_quil("TOFFOLI 0 1 2")


def test_measurement_without_classical_reg():
    """Measure operations must declare a classical register."""
    with pytest.raises(UnsupportedQuilInstruction):
        circuit_from_quil("MEASURE 0")


@pytest.mark.parametrize("gate_name", ["RXX", "RYY", "RZZ"])
def test_ising_gates_match_pyquil_unitary(gate_name):
    """RXX/RYY/RZZ parse to the Cirq gate with the same unitary, phase included.

    ``openqasm3_to_pyquil`` keeps these native rather than decomposing them, so
    without this the pyQuil programs it produces could not be read back into Cirq.
    """
    quil = f"{gate_name}(0.9424777960769379) 0 1"
    circuit = circuit_from_quil(quil)
    assert np.allclose(
        circuit.unitary(qubit_order=LineQubit.range(2)),
        program_unitary(Program(quil), n_qubits=2),
    )


_S =np.diag([1, 1j])
_Y = np.array([[0, -1j], [1j, 0]])
_H = np.array([[1, 1], [1, -1]]) / np.sqrt(2)


def _controlled(u: np.ndarray) -> np.ndarray:
    return np.block([[np.eye(2), np.zeros((2, 2))], [np.zeros((2, 2)), u]])


@pytest.mark.parametrize(
    "quil, expected",
    [
        ("DAGGER S 0", _S.conj().T),
        ("DAGGER RX(0.3) 0", rx(-0.3)._unitary_()),
        ("CONTROLLED Y 0 1", _controlled(_Y)),
        ("CONTROLLED H 1 0", np.kron(np.eye(2), np.diag([1, 0])) + np.kron(_H, np.diag([0, 1]))),
        ("CONTROLLED DAGGER S 0 1", _controlled(_S.conj().T)),
        ("DAGGER CONTROLLED S 0 1", _controlled(_S.conj().T)),
        ("CONTROLLED CONTROLLED X 0 1 2", CCNOT._unitary_()),
    ],
)
def test_gate_modifiers(quil, expected):
    """DAGGER and CONTROLLED modifiers are applied, not dropped."""
    circuit = circuit_from_quil(quil)
    n_qubits = expected.shape[0].bit_length() - 1
    assert np.allclose(circuit.unitary(qubit_order=LineQubit.range(n_qubits)), expected)


def test_forked_modifier_raises():
    """FORKED has no Cirq counterpart here, so it is refused rather than dropped."""
    with pytest.raises(UnsupportedQuilInstruction):
        circuit_from_quil("FORKED RX(0.1, 0.2) 0 1")


def test_reset_qubit():
    """RESET on one qubit becomes a Cirq reset on that qubit, in program order."""
    q0, q1 = LineQubit.range(2)
    expected = Circuit([X(q0), ResetChannel()(q0), CNOT(q0, q1)])
    assert circuit_from_quil("X 0\nRESET 0\nCNOT 0 1") == expected


def test_bare_reset_resets_every_qubit_used():
    """A bare RESET resets every qubit in the program, including one first used after it."""
    q0, q2 = LineQubit(0), LineQubit(2)
    circuit = circuit_from_quil("X 0\nRESET\nH 2")
    expected = Circuit([X(q0), ResetChannel()(q0), ResetChannel()(q2), H(q2)])
    assert circuit == expected

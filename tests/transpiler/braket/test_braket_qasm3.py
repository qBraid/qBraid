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
Unit tests for converting Braket circuits to/from OpenQASM

"""
import importlib
import textwrap
from unittest.mock import Mock

import numpy as np
import pytest
import qiskit
from braket.circuits import Circuit

from qbraid.interface import circuits_allclose
from qbraid.programs.exceptions import QasmError
from qbraid.transpiler.conversions.braket import braket_to_qasm3
from qbraid.transpiler.conversions.qasm3 import qasm3_to_braket
from qbraid.transpiler.conversions.qiskit import qiskit_to_qasm3


def test_braket_to_qasm3_bell_circuit():
    """Test converting braket bell circuit to OpenQASM 3.0 string"""
    qasm_expected = """
    OPENQASM 3.0;
    bit[2] b;
    qubit[2] q;
    h q[0];
    cnot q[0], q[1];
    b[0] = measure q[0];
    b[1] = measure q[1];
    """

    qasm_expected_2 = """
    OPENQASM 3.0;
    bit[2] __bits__;
    qubit[2] __qubits__;
    h __qubits__[0];
    cnot __qubits__[0], __qubits__[1];
    __bits__[0] = measure __qubits__[0];
    __bits__[1] = measure __qubits__[1];
    """
    bell = Circuit().h(0).cnot(0, 1).measure(0).measure(1)
    qasm_out = braket_to_qasm3(bell).strip()
    qasm_expected = textwrap.dedent(qasm_expected).strip()
    qasm_expected_2 = textwrap.dedent(qasm_expected_2).strip()
    assert qasm_out in [qasm_expected, qasm_expected_2]


def test_braket_to_qasm3_bell_no_measurements():
    """Test converting braket circuit with no measurements to OpenQASM 3.0 string"""
    qasm_expected = """
    OPENQASM 3.0;
    bit[2] b;
    qubit[2] q;
    h q[0];
    cnot q[0], q[1];
    """

    qasm_expected_2 = """
    OPENQASM 3.0;
    bit[2] __bits__;
    qubit[2] __qubits__;
    h __qubits__[0];
    cnot __qubits__[0], __qubits__[1];
    """
    bell = Circuit().h(0).cnot(0, 1)
    qasm_out: str = braket_to_qasm3(bell).strip()
    qasm_expected = textwrap.dedent(qasm_expected).strip()
    qasm_expected_2 = textwrap.dedent(qasm_expected_2).strip()
    assert qasm_out in [qasm_expected, qasm_expected_2]


def test_braket_from_qasm3():
    """Test converting OpenQASM 3 string to braket circuit"""
    qasm = """
    OPENQASM 3.0;
    bit[2] b;
    qubit[2] q;
    rx(0.15) q[0];
    rx(0.3) q[1];
    """
    qasm = textwrap.dedent(qasm).strip()
    circuit_expected = Circuit().rx(0, 0.15).rx(1, 0.3)
    assert circuit_expected == qasm3_to_braket(qasm)


def test_braket_from_qasm3_physical_qubits():
    """Test converting OpenQASM 3 string with physical qubits to a braket circuit"""
    qasm = """
OPENQASM 3.0;
include "stdgates.inc";
gate prx(_gate_p_0, _gate_p_1) _gate_q_0 {
  rz(0) _gate_q_0;
  rx(pi/2) _gate_q_0;
  rz(0) _gate_q_0;
}
gate prx_0(_gate_p_0, _gate_p_1) _gate_q_0 {
  rz(pi/2) _gate_q_0;
  rx(pi) _gate_q_0;
  rz(-pi/2) _gate_q_0;
}
gate prx_1(_gate_p_0, _gate_p_1) _gate_q_0 {
  rz(0) _gate_q_0;
  rx(-pi/2) _gate_q_0;
  rz(0) _gate_q_0;
}
gate prx_2(_gate_p_0, _gate_p_1) _gate_q_0 {
  rz(pi/2) _gate_q_0;
  rx(-pi) _gate_q_0;
  rz(-pi/2) _gate_q_0;
}
gate prx_3(_gate_p_0, _gate_p_1) _gate_q_0 {
  rz(0) _gate_q_0;
  rx(-pi/2) _gate_q_0;
  rz(0) _gate_q_0;
}
gate prx_4(_gate_p_0, _gate_p_1) _gate_q_0 {
  rz(pi/2) _gate_q_0;
  rx(-2*pi) _gate_q_0;
  rz(-pi/2) _gate_q_0;
}
gate prx_5(_gate_p_0, _gate_p_1) _gate_q_0 {
  rz(0) _gate_q_0;
  rx(-pi/2) _gate_q_0;
  rz(0) _gate_q_0;
}
gate prx_6(_gate_p_0, _gate_p_1) _gate_q_0 {
  rz(pi/2) _gate_q_0;
  rx(pi/2) _gate_q_0;
  rz(-pi/2) _gate_q_0;
}
gate prx_7(_gate_p_0, _gate_p_1) _gate_q_0 {
  rz(0) _gate_q_0;
  rx(-pi/2) _gate_q_0;
  rz(0) _gate_q_0;
}
gate prx_8(_gate_p_0, _gate_p_1) _gate_q_0 {
  rz(pi/2) _gate_q_0;
  rx(-3.2994851870005952) _gate_q_0;
  rz(-pi/2) _gate_q_0;
}
gate prx_9(_gate_p_0, _gate_p_1) _gate_q_0 {
  rz(0) _gate_q_0;
  rx(-pi/2) _gate_q_0;
  rz(0) _gate_q_0;
}
gate prx_10(_gate_p_0, _gate_p_1) _gate_q_0 {
  rz(pi/2) _gate_q_0;
  rx(-7*pi/2) _gate_q_0;
  rz(-pi/2) _gate_q_0;
}
bit[2] meas;
prx(pi/2, 0) $0;
prx_0(pi, pi/2) $0;
prx_1(-pi/2, 0) $0;
prx(pi/2, 0) $0;
prx(pi/2, 0) $0;
prx_2(-pi, pi/2) $0;
prx_3(-pi/2, 0) $0;
prx(pi/2, 0) $0;
prx(pi/2, 0) $0;
prx_4(-2*pi, pi/2) $0;
prx_5(-pi/2, 0) $0;
prx(pi/2, 0) $1;
prx_6(pi/2, pi/2) $1;
prx_7(-pi/2, 0) $1;
prx(pi/2, 0) $1;
prx(pi/2, 0) $1;
prx_8(-3.2994851870005952, pi/2) $1;
prx_9(-pi/2, 0) $1;
prx(pi/2, 0) $1;
prx(pi/2, 0) $1;
prx_10(-7*pi/2, pi/2) $1;
barrier $0, $1;
meas[0] = measure $0;
meas[1] = measure $1;
    """
    qasm = textwrap.dedent(qasm).strip()
    circuit = qasm3_to_braket(qasm)
    assert isinstance(circuit, Circuit)


def test_qiskit_to_qasm3_to_braket():
    """Test converting Qiskit circuit to Braket via OpenQASM 3.0 for mapped gate defs"""
    qc = qiskit.QuantumCircuit(4)
    qc.cx(0, 1)
    qc.s(0)
    qc.sdg(1)
    qc.t(2)
    qc.tdg(3)
    qc.sx(0)
    qc.sxdg(1)
    qc.p(np.pi / 8, 3)
    qc.cp(np.pi / 4, 2, 3)

    qasm3_str = qiskit_to_qasm3(qc)
    circuit = qasm3_to_braket(qasm3_str)
    assert circuits_allclose(qc, circuit)


def test_qasm3_to_braket_prior_errors_included_in_final_error(monkeypatch):
    """Prior errors that differ from the Braket parser's reason are kept in the message."""
    module = importlib.import_module("qbraid.transpiler.conversions.qasm3.qasm3_to_braket")
    monkeypatch.setattr(module, "transform_notation", Mock(side_effect=ValueError("bad transform")))
    with pytest.raises(QasmError, match="Prior errors:.*Transform: bad transform"):
        qasm3_to_braket("not valid openqasm")


def test_qasm3_to_braket_syntax_error_names_location_once():
    """A syntax error reports the offending token and position, without repeating it as a
    prior error for every step that hit the same parse failure."""
    qasm = "OPENQASM 3.0;\nqubit[1] q;\nbox {\n  x q[0];\n};\n"
    with pytest.raises(QasmError) as excinfo:
        qasm3_to_braket(qasm)
    message = str(excinfo.value)
    assert message == (
        "Error converting qasm3 string to braket circuit: "
        "syntax error near ';' at line 5, column 2"
    )


def test_qasm3_to_braket_error_includes_detail():
    """Verify that QasmError includes the specific failure reason from the Braket parser.

    The gate is deliberately one no QASM library will ever define. This test
    previously used `c3x`, relying on pyqasm leaving it alone so Braket's parser
    would reject it — but pyqasm 1.0.4 learned to decompose `c3x` during unroll,
    so the conversion started succeeding and the test broke. Any real-but-exotic
    gate is a moving target; a fake one is not. pyqasm's own rejection of the
    unknown gate is caught into `prior_errors`, the original program flows to
    Braket's parser, and its "not defined" detail must surface in the QasmError.
    """
    qasm_input = textwrap.dedent(
        """
        OPENQASM 3.0;
        include "stdgates.inc";
        qubit[4] q;
        h q[0];
        notarealgate q[0], q[1];
        """
    ).strip()
    with pytest.raises(QasmError, match="notarealgate is not defined"):
        qasm3_to_braket(qasm_input)


@pytest.mark.parametrize(
    "delay_stmt",
    [
        "delay[100ns] q[0];",
        "delay[100dt] q[0];",
        "delay[20us] q[0];",
        "delay[100ns] q;",
    ],
    ids=["ns", "dt", "us", "whole_register"],
)
def test_qasm3_to_braket_delay_raises(delay_stmt):
    """Braket cannot represent a gate-level delay, so conversion must raise rather than
    drop it. Silently dropping produces a circuit that runs but measures the wrong thing.
    """
    qasm_input = textwrap.dedent(
        f"""
        OPENQASM 3.0;
        include "stdgates.inc";
        bit[1] c;
        qubit[1] q;
        x q[0];
        {delay_stmt}
        c[0] = measure q[0];
        """
    ).strip()
    with pytest.raises(QasmError, match="Delay instructions are not supported"):
        qasm3_to_braket(qasm_input)


def test_qasm3_to_braket_delay_in_verbatim_box_raises():
    """A delay nested inside a verbatim box must be caught too. Braket drops both the
    delay and the box on this path, so verbatim is not a workaround.
    """
    qasm_input = textwrap.dedent(
        """
        OPENQASM 3.0;
        bit[1] c;
        #pragma braket verbatim
        box{
        rx(1.5707963267948966) $0;
        delay[100ns] $0;
        }
        c[0] = measure $0;
        """
    ).strip()
    with pytest.raises(QasmError, match="Delay instructions are not supported"):
        qasm3_to_braket(qasm_input)


def test_qasm3_to_braket_no_delay_unaffected():
    """Programs without a delay convert as before."""
    qasm_input = textwrap.dedent(
        """
        OPENQASM 3.0;
        include "stdgates.inc";
        bit[2] c;
        qubit[2] q;
        h q[0];
        cx q[0], q[1];
        c[0] = measure q[0];
        c[1] = measure q[1];
        """
    ).strip()
    assert qasm3_to_braket(qasm_input) == Circuit().h(0).cnot(0, 1).measure(0).measure(1)


FEEDFORWARD_QASM = """
OPENQASM 3.0;
include "stdgates.inc";
bit[2] c;
qubit[2] q;
h q[0];
c[0] = measure q[0];
if (c[0]) {
  x q[1];
}
c[1] = measure q[1];
"""


def test_qasm3_to_braket_feedforward_raises():
    """An ``if`` on a measured bit raises a clear error instead of Braket's
    "Identifier 'c' is not initialized".
    """
    with pytest.raises(QasmError, match="cannot express classical feed-forward"):
        qasm3_to_braket(FEEDFORWARD_QASM)


def test_qasm3_to_braket_feedforward_on_single_bit_raises():
    """``if (c)`` on a single measured bit fails pyqasm's unroll, and is still caught."""
    qasm_input = textwrap.dedent(
        """
        OPENQASM 3.0;
        include "stdgates.inc";
        qubit[2] q;
        bit c;
        h q[0];
        c = measure q[0];
        if (c) { x q[1]; }
        """
    ).strip()
    with pytest.raises(QasmError, match="cannot express classical feed-forward"):
        qasm3_to_braket(qasm_input)


def test_qasm3_to_braket_switch_on_measurement_raises():
    """A ``switch`` on a measured value raises the feed-forward error, not pyqasm's IndexError."""
    qasm_input = textwrap.dedent(
        """
        OPENQASM 3.0;
        include "stdgates.inc";
        qubit[2] q;
        bit[2] c;
        h q[0];
        c[0] = measure q[0];
        int i = c;
        switch (i) { case 1 { x q[1]; } default { } }
        """
    ).strip()
    with pytest.raises(QasmError, match="cannot express classical feed-forward"):
        qasm3_to_braket(qasm_input)


def test_qasm3_to_braket_loop_carried_feedforward_raises():
    """An ``if`` that precedes the measurement in a loop body reads it on the next
    iteration, which only the unrolled program shows."""
    qasm_input = textwrap.dedent(
        """
        OPENQASM 3.0;
        include "stdgates.inc";
        qubit[2] q;
        bit[1] c;
        for int i in [0:1] {
          if (c[0]) { x q[1]; }
          c[0] = measure q[0];
        }
        """
    ).strip()
    with pytest.raises(QasmError, match="cannot express classical feed-forward"):
        qasm3_to_braket(qasm_input)


def test_qasm3_to_braket_branch_on_constant_bit_converts():
    """Unrolling keeps an ``if`` on a bit that is never measured; Braket evaluates it."""
    qasm_input = textwrap.dedent(
        """
        OPENQASM 3.0;
        include "stdgates.inc";
        qubit[2] q;
        bit[1] c = "1";
        if (c[0]) { x q[1]; }
        c[0] = measure q[0];
        """
    ).strip()
    assert qasm3_to_braket(qasm_input) == Circuit().x(1).measure(0)


def test_qasm3_to_braket_static_branch_unaffected():
    """A branch on a compile-time constant is resolved by unrolling and still converts."""
    qasm_input = textwrap.dedent(
        """
        OPENQASM 3.0;
        include "stdgates.inc";
        qubit[2] q;
        int n = 1;
        h q[0];
        if (n == 1) { cx q[0], q[1]; }
        """
    ).strip()
    assert qasm3_to_braket(qasm_input) == Circuit().h(0).cnot(0, 1)


def test_qasm3_to_braket_identifier_named_delay_unaffected():
    """An identifier that merely contains the substring 'delay' is not a delay
    instruction, and must not trip the delay check.
    """
    qasm_input = textwrap.dedent(
        """
        OPENQASM 3.0;
        include "stdgates.inc";
        qubit[1] delay_reg;
        x delay_reg[0];
        """
    ).strip()
    assert qasm3_to_braket(qasm_input) == Circuit().x(0)


def test_qasm3_to_braket_malformed_input_defers_downstream():
    """Malformed input is left to the downstream parsers, which report it in context --
    it must not be misreported as an (unsupported) delay instruction.
    """
    with pytest.raises(QasmError) as exc_info:
        qasm3_to_braket("delay this is not valid openqasm")
    assert "Delay instructions are not supported" not in str(exc_info.value)


def _measure_lines(circuit: Circuit) -> list[str]:
    """The bit declaration and measurement lines Braket serializes for ``circuit``."""
    source = circuit.to_ir("OPENQASM").source
    return [line for line in source.splitlines() if line.startswith("bit") or "measure" in line]


def _bit_to_qubit(circuit: Circuit) -> dict[int, int]:
    """Map each classical bit of a Braket circuit to the qubit measured into it."""
    return {
        instruction.operator._target_index or 0: int(instruction.target[0])
        for instruction in circuit.instructions
        if instruction.operator.name == "Measure"
    }


_TWO_REGISTERS = """
OPENQASM 3.0;
qubit[2] q;
bit[1] c;
bit[1] d;
x q[0];
d[0] = measure q[0];
c[0] = measure q[1];
"""

_INTERLEAVED = """
OPENQASM 3.0;
qubit[4] q;
bit[2] lo;
bit[2] hi;
x q[0];
x q[3];
hi[0] = measure q[0];
lo[1] = measure q[1];
hi[1] = measure q[2];
lo[0] = measure q[3];
"""


@pytest.mark.parametrize(
    "declarations, measurements, expected",
    [
        (
            "bit[2] lo;\nbit[2] hi;",
            "lo[0] = measure q[0];\nlo[1] = measure q[1];\n"
            "hi[0] = measure q[2];\nhi[1] = measure q[3];",
            [
                "b[0] = measure q[0];",
                "b[1] = measure q[1];",
                "b[2] = measure q[2];",
                "b[3] = measure q[3];",
            ],
        ),
        (
            "bit a;\nbit c;",
            "a = measure q[0];\nc = measure q[1];",
            ["b[0] = measure q[0];", "b[1] = measure q[1];"],
        ),
        (
            "bit[2] lo;\nbit[2] hi;",
            "lo = measure q[0:1];\nhi = measure q[2:3];",
            [
                "b[0] = measure q[0];",
                "b[1] = measure q[1];",
                "b[2] = measure q[2];",
                "b[3] = measure q[3];",
            ],
        ),
        (
            "bit[1] a;\nbit[1] c;",
            "c[0] = measure q[1];\na[0] = measure q[0];",
            ["b[1] = measure q[1];", "b[0] = measure q[0];"],
        ),
        (
            "bit[2] c;\nbit[1] d;",
            "c[1] = measure q[0];\nd[0] = measure q[1];",
            ["b[0] = measure q[0];", "b[1] = measure q[1];"],
        ),
        (
            "bit[2] lo;\nbit[2] hi;",
            "hi[0] = measure q[0];\nlo[1] = measure q[1];\n"
            "hi[1] = measure q[2];\nlo[0] = measure q[3];",
            [
                "b[2] = measure q[0];",
                "b[1] = measure q[1];",
                "b[3] = measure q[2];",
                "b[0] = measure q[3];",
            ],
        ),
        (
            "bit[4] c;",
            "c[3] = measure q[0];",
            ["b[0] = measure q[0];"],
        ),
        (
            "bit[4] c;",
            "c[3] = measure q[0];\nc[1] = measure q[1];\nc[0] = measure q[2];",
            ["b[2] = measure q[0];", "b[1] = measure q[1];", "b[0] = measure q[2];"],
        ),
        (
            "",
            "measure q;",
            [
                "b[0] = measure q[0];",
                "b[1] = measure q[1];",
                "b[2] = measure q[2];",
                "b[3] = measure q[3];",
            ],
        ),
        (
            "bit[1] c;",
            "measure q[0];\nc[0] = measure q[1];",
            ["b[1] = measure q[0];", "b[0] = measure q[1];"],
        ),
        (
            "bit[2] c;",
            "c[0] = measure q[0];\nc[0] = measure q[1];",
            ["b[0] = measure q[0];", "b[0] = measure q[1];"],
        ),
    ],
    ids=[
        "two-registers",
        "scalar-bits",
        "register-broadcast",
        "registers-measured-out-of-declaration-order",
        "later-register-first-without-collision",
        "two-registers-interleaved",
        "sparse-index",
        "sparse-single-register-keeps-index-order",
        "no-destination",
        "no-destination-after-registers",
        "same-bit-twice-stays-one-bit",
    ],
)
def test_qasm3_to_braket_numbers_bits_in_declaration_order(declarations, measurements, expected):
    """Braket's ``Circuit.from_ir`` keeps only the index inside each classical register, so
    ``c[0]`` and ``d[0]`` both become ``b[0]``. The converter numbers bits by register in
    declaration order, then by index, with unused indices dropped. Measurements without a
    destination follow the registers in program order.
    """
    qasm_input = f"OPENQASM 3.0;\nqubit[4] q;\n{declarations}\nh q;\n{measurements}\n"
    circuit = qasm3_to_braket(qasm_input)
    assert _measure_lines(circuit) == [f"bit[{len(expected)}] b;", *expected]


@pytest.mark.parametrize(
    "declarations, measurements, expected",
    [
        (
            "bit[2] c;",
            "c[1] = measure q[0];\nc[0] = measure q[1];",
            ["b[1] = measure q[0];", "b[0] = measure q[1];"],
        ),
        (
            "bit[2] c;",
            "c[0] = measure q[0];\nc[1] = measure q[1];",
            ["b[0] = measure q[0];", "b[1] = measure q[1];"],
        ),
    ],
    ids=["reordered-bits", "in-order-bits"],
)
def test_qasm3_to_braket_keeps_dense_single_register(declarations, measurements, expected):
    """A single register with no unused bits round-trips as written."""
    qasm_input = f"OPENQASM 3.0;\nqubit[2] q;\n{declarations}\nh q;\n{measurements}\n"
    assert _measure_lines(qasm3_to_braket(qasm_input)) == ["bit[2] b;", *expected]


@pytest.mark.parametrize(
    "qasm_input, counts",
    [
        (_TWO_REGISTERS, {"01": 10}),
        (_INTERLEAVED, {"1010": 10}),
        (
            """
            OPENQASM 3.0;
            qubit[4] q;
            bit[2] lo;
            bit[2] hi;
            x q[0];
            x q[3];
            lo[0] = measure q[0];
            lo[1] = measure q[1];
            hi[0] = measure q[2];
            hi[1] = measure q[3];
            """,
            {"1001": 10},
        ),
        (
            """
            OPENQASM 3.0;
            qubit[3] q;
            bit[4] c;
            x q[0];
            c[3] = measure q[0];
            c[1] = measure q[1];
            c[0] = measure q[2];
            """,
            {"001": 10},
        ),
        ("OPENQASM 3.0;\nqubit[2] q;\nx q[1];\nmeasure q;\n", {"01": 10}),
    ],
    ids=["two-registers", "interleaved", "four-bits", "sparse-single-register", "no-destination"],
)
def test_qasm3_to_braket_simulator_returns_every_bit(qasm_input, counts):
    """A simulator run returns one bit per measured bit, in declaration order."""
    from braket.devices import LocalSimulator  # pylint: disable=import-outside-toplevel

    circuit = qasm3_to_braket(textwrap.dedent(qasm_input).strip())
    assert LocalSimulator().run(circuit, shots=10).result().measurement_counts == counts


@pytest.mark.parametrize(
    "qasm_input", [_TWO_REGISTERS, _INTERLEAVED], ids=["two-registers", "interleaved"]
)
def test_qasm3_to_braket_bit_order_matches_qiskit(qasm_input):
    """Each Braket bit measures the same qubit as the Qiskit clbit at the same position."""
    # pylint: disable-next=import-outside-toplevel
    from qbraid.transpiler.conversions.qasm3 import qasm3_to_qiskit

    qiskit_circuit = qasm3_to_qiskit(qasm_input)
    expected = {
        qiskit_circuit.find_bit(instruction.clbits[0])
        .index: qiskit_circuit.find_bit(instruction.qubits[0])
        .index
        for instruction in qiskit_circuit.data
        if instruction.operation.name == "measure"
    }
    assert _bit_to_qubit(qasm3_to_braket(qasm_input)) == expected


def test_qasm3_to_braket_numbers_bits_when_unroll_fails():
    """An ``input`` parameter stops pyqasm from unrolling, so Braket gets the broadcast
    statements as written. Bits still follow declaration order.
    """
    qasm_input = textwrap.dedent(
        """
        OPENQASM 3.0;
        input float theta;
        qubit[3] q;
        bit[2] c;
        bit[1] d;
        rx(theta) q[0];
        d = measure q[2];
        c = measure q[0:1];
        """
    ).strip()
    assert _measure_lines(qasm3_to_braket(qasm_input)) == [
        "bit[3] b;",
        "b[2] = measure q[2];",
        "b[0] = measure q[0];",
        "b[1] = measure q[1];",
    ]


def test_qasm3_to_braket_numbers_physical_qubit_bits():
    """A verbatim program on physical qubits, the shape IQM and Rigetti run, gets one bit
    per register bit too.
    """
    qasm_input = textwrap.dedent(
        """
        OPENQASM 3.0;
        bit[1] c;
        bit[1] d;
        #pragma braket verbatim
        box {
          rx(pi) $0;
        }
        d[0] = measure $0;
        c[0] = measure $1;
        """
    ).strip()
    assert _measure_lines(qasm3_to_braket(qasm_input)) == [
        "bit[2] b;",
        "b[1] = measure $0;",
        "b[0] = measure $1;",
    ]


def _braket_reads_expression_targets() -> bool:
    """Whether the installed Braket interpreter converts the programs the bit-reading
    fallback needs: an ``input`` parameter, a measurement inside a loop and a negative
    bit index. Older interpreters (e.g. amazon-braket-default-simulator 1.33, which pip
    resolves on Python 3.10) accept only integer literals there, so such programs cannot
    reach the fallback at all.
    """
    programs = [
        "OPENQASM 3.0;\ninput float theta;\nqubit[2] q;\nbit[2] c;\nrx(theta) q[0];\n"
        "for int i in [0:1] {\n  c[i] = measure q[i];\n}",
        "OPENQASM 3.0;\nqubit[2] q;\nbit[2] c;\nc[-1] = measure q[1];",
    ]
    try:
        for source in programs:
            Circuit.from_ir(source=source)
    except Exception:  # pylint: disable=broad-exception-caught
        return False
    return True


_needs_expression_targets = pytest.mark.skipif(
    not _braket_reads_expression_targets(),
    reason="the installed Braket interpreter accepts only integer literal measurement targets",
)


@_needs_expression_targets
def test_qasm3_to_braket_unresolved_bits_stay_unique():
    """When a measurement runs inside a loop, its bits cannot be read from the program text.
    The converter then numbers colliding bits in program order so none is lost.
    """
    qasm_input = textwrap.dedent(
        """
        OPENQASM 3.0;
        input float theta;
        qubit[3] q;
        bit[2] c;
        bit[1] d;
        rx(theta) q[0];
        for int i in [0:1] {
          c[i] = measure q[i];
        }
        d[0] = measure q[2];
        """
    ).strip()
    with pytest.warns(UserWarning, match="bits follow program order"):
        circuit = qasm3_to_braket(qasm_input)
    assert _measure_lines(circuit) == [
        "bit[3] b;",
        "b[0] = measure q[0];",
        "b[1] = measure q[1];",
        "b[2] = measure q[2];",
    ]


@_needs_expression_targets
def test_qasm3_to_braket_warns_when_bits_keep_register_index():
    """pyqasm cannot unroll a negative index next to an ``input``, and the converter cannot
    read it either. Braket's own indices are distinct, so they stay, with a warning that
    they may not follow declaration order: here ``d`` gets bit 0 although ``c`` comes first.
    """
    qasm_input = textwrap.dedent(
        """
        OPENQASM 3.0;
        input float theta;
        qubit[2] q;
        bit[2] c;
        bit[1] d;
        rx(theta) q[0];
        d[0] = measure q[0];
        c[-1] = measure q[1];
        """
    ).strip()
    with pytest.warns(UserWarning, match="index inside its register"):
        circuit = qasm3_to_braket(qasm_input)
    assert _measure_lines(circuit) == ["bit[2] b;", "b[0] = measure q[0];", "b[1] = measure q[1];"]


def test_qasm3_to_braket_bit_reading_errors_propagate(monkeypatch):
    """Only a program the converter cannot read falls back. Any other error is a bug and
    must surface instead of quietly changing the bit order.
    """
    module = importlib.import_module("qbraid.transpiler.conversions.qasm3.qasm3_to_braket")

    def broken(_program):
        raise TypeError("bug")

    monkeypatch.setattr(module, "_measured_bits", broken)
    with pytest.raises(TypeError, match="bug"):
        qasm3_to_braket(_TWO_REGISTERS)


def test_qasm3_to_braket_reuses_pyqasm_parse_when_unroll_fails(monkeypatch):
    """When pyqasm loads a program but cannot unroll it, the converter reads the bits from
    pyqasm's parse instead of parsing the source a second time.
    """
    module = importlib.import_module("qbraid.transpiler.conversions.qasm3.qasm3_to_braket")
    monkeypatch.setattr(module, "openqasm3", Mock(parse=Mock(side_effect=AssertionError("parsed"))))
    qasm_input = "OPENQASM 3.0;\ninput float theta;\nqubit[2] q;\nbit[1] c;\nbit[1] d;\n"
    qasm_input += "rx(theta) q[0];\nd[0] = measure q[0];\nc[0] = measure q[1];"
    assert _measure_lines(qasm3_to_braket(qasm_input)) == [
        "bit[2] b;",
        "b[1] = measure q[0];",
        "b[0] = measure q[1];",
    ]


def test_qasm3_to_braket_parses_source_when_pyqasm_cannot_load():
    """pyqasm rejects a program with no version header, which Braket accepts. The converter
    then parses the source itself and still numbers bits in declaration order.
    """
    qasm_input = (
        "qubit[2] q;\nbit[1] c;\nbit[1] d;\nx q[0];\nd[0] = measure q[0];\nc[0] = measure q[1];"
    )
    assert _measure_lines(qasm3_to_braket(qasm_input)) == [
        "bit[2] b;",
        "b[1] = measure q[0];",
        "b[0] = measure q[1];",
    ]


@pytest.mark.parametrize(
    "declarations, measurements, expected",
    [
        (
            "qubit[2] q;\nqubit[1] r;\nbit[1] d;",
            "measure q;\nd[0] = measure r[0];",
            ["b[1] = measure q[0];", "b[2] = measure q[1];", "b[0] = measure q[2];"],
        ),
        (
            "qubit[2] q;\nqubit[1] r;\nbit[2] c;\nbit[1] d;",
            "d[0] = measure r[0];\nc = measure q;",
            ["b[2] = measure q[2];", "b[0] = measure q[0];", "b[1] = measure q[1];"],
        ),
        (
            "qubit[3] q;\nbit[1] d;\nbit[4] c;",
            "c[0:2:3] = measure q[0:2:3];\nd[0] = measure q[1];",
            ["b[1] = measure q[0];", "b[2] = measure q[2];", "b[0] = measure q[1];"],
        ),
    ],
    ids=["bare-register", "register-to-register", "stepped-range"],
)
def test_qasm3_to_braket_reads_broadcasts_without_unroll(declarations, measurements, expected):
    """An ``input`` stops pyqasm from unrolling, so the converter reads broadcast and stepped
    measurements as written. Bits still follow declaration order, then bare measurements.
    """
    qasm_input = (
        f"OPENQASM 3.0;\ninput float theta;\n{declarations}\nrx(theta) q[0];\n{measurements}"
    )
    assert _measure_lines(qasm3_to_braket(qasm_input)) == [f"bit[{len(expected)}] b;", *expected]


@_needs_expression_targets
def test_qasm3_to_braket_keeps_distinct_indices_it_cannot_read():
    """A measurement in a loop cannot be read, but Braket's indices are distinct. They keep
    their order with the gap below them closed, and a warning says so.
    """
    qasm_input = textwrap.dedent(
        """
        OPENQASM 3.0;
        input float theta;
        qubit[2] q;
        bit[4] c;
        rx(theta) q[0];
        for int i in [0:1] {
          c[i + 2] = measure q[i];
        }
        """
    ).strip()
    with pytest.warns(UserWarning, match="index inside its register"):
        circuit = qasm3_to_braket(qasm_input)
    assert _measure_lines(circuit) == ["bit[2] b;", "b[0] = measure q[0];", "b[1] = measure q[1];"]


def test_qasm3_to_braket_rejects_reading_that_disagrees_with_braket(monkeypatch):
    """The converter uses its reading only if it pairs each measurement with the index
    ``Circuit.from_ir`` gave it. Otherwise it falls back and warns.
    """
    module = importlib.import_module("qbraid.transpiler.conversions.qasm3.qasm3_to_braket")
    # from_ir gives both measurements of _TWO_REGISTERS index 0; this reading says 0 and 1
    monkeypatch.setattr(module, "_measured_bits", lambda _: [((0, 1, 0), 0), ((0, 0, 0), 1)])
    with pytest.warns(UserWarning, match="bits follow program order"):
        circuit = qasm3_to_braket(_TWO_REGISTERS)
    assert _measure_lines(circuit) == ["bit[2] b;", "b[0] = measure q[0];", "b[1] = measure q[1];"]


def test_qasm3_to_braket_numbers_bits_of_uneven_depth():
    """A measurement on the deepest qubit comes first in the program. Its bit still follows
    declaration order, and the simulator returns it there.
    """
    from braket.devices import LocalSimulator  # pylint: disable=import-outside-toplevel

    qasm_input = textwrap.dedent(
        """
        OPENQASM 3.0;
        qubit[3] q;
        bit[1] c;
        bit[1] d;
        bit[1] e;
        x q[2];
        h q[0];
        h q[0];
        h q[0];
        h q[0];
        e[0] = measure q[0];
        d[0] = measure q[1];
        c[0] = measure q[2];
        """
    ).strip()
    circuit = qasm3_to_braket(qasm_input)
    assert _measure_lines(circuit) == [
        "bit[3] b;",
        "b[2] = measure q[0];",
        "b[1] = measure q[1];",
        "b[0] = measure q[2];",
    ]
    assert LocalSimulator().run(circuit, shots=10).result().measurement_counts == {"100": 10}


@pytest.mark.parametrize(
    "body",
    [
        pytest.param("qubit[1] q;\nbit[1] c;\nc[0][0] = measure q[0];", id="two_indices"),
        pytest.param(
            "input int s;\nqubit[2] q;\nbit[2] c;\nc[0:s:1] = measure q[0:1];",
            id="range_step_not_literal",
        ),
        pytest.param("qubit[2] q;\nlet a = q[0:1];\nmeasure a;", id="qubit_alias"),
        pytest.param(
            "const int n = 2;\nqubit[n] q;\nbit[2] c;\nc = measure q;", id="qubit_size_not_literal"
        ),
        pytest.param("qubit[1] q;\nc[0] = measure q[0];", id="bits_not_declared"),
    ],
)
def test_measured_bits_rejects_programs_it_cannot_read(body):
    """The bit reader gives up, so the converter falls back, on any program whose bits it
    cannot read exactly.
    """
    module = importlib.import_module("qbraid.transpiler.conversions.qasm3.qasm3_to_braket")
    program = module.openqasm3.parse(f"OPENQASM 3.0;\n{body}")
    with pytest.raises(module._UnresolvedBits):  # pylint: disable=protected-access
        module._measured_bits(program)  # pylint: disable=protected-access


def test_measured_bits_reads_physical_qubit_without_destination():
    """A bare ``measure $0;`` measures one qubit and gets the first unnamed bit."""
    module = importlib.import_module("qbraid.transpiler.conversions.qasm3.qasm3_to_braket")
    program = module.openqasm3.parse("OPENQASM 3.0;\nmeasure $0;")
    assert module._measured_bits(program) == [((1, 0, 0), 0)]  # pylint: disable=protected-access

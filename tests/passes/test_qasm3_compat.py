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
Unit tests for QASM preprocessing functions

"""
import math
import re
import textwrap
from unittest.mock import patch

import pytest
from openqasm3.parser import parse

from qbraid.passes.qasm.compat import (
    _evaluate_expression,
    _normalize_case_insensitive_map,
    add_stdgates_include,
    branches_on_measurement,
    contains_feedforward,
    convert_qasm_pi_to_decimal,
    has_redundant_parentheses,
    insert_gate_def,
    normalize_if_blocks,
    normalize_qasm_gate_params,
    remove_stdgates_include,
    replace_gate_names,
    simplify_parentheses_in_qasm,
)


@pytest.mark.parametrize(
    "qasm3_without, qasm3_with",
    [
        (
            """
OPENQASM 3;
qubit[1] q;
h q[0];
ry(pi/4) q[0];
        """,
            """
OPENQASM 3;
include "stdgates.inc";
qubit[1] q;
h q[0];
ry(pi/4) q[0];
        """,
        ),
    ],
)
def test_add_stdgates_include(qasm3_without, qasm3_with):
    """Test adding stdgates include to OpenQASM 3.0 string"""

    def _remove_empty_lines(input_string: str) -> str:
        """Removes all empty lines from the provided string."""
        return "\n".join(line for line in input_string.split("\n") if line.strip())

    test_with = _remove_empty_lines(add_stdgates_include(qasm3_without))
    expected_with = _remove_empty_lines(qasm3_with)

    test_without = _remove_empty_lines(remove_stdgates_include(qasm3_with))
    expected_without = _remove_empty_lines(qasm3_without)

    test_redundant = add_stdgates_include(qasm3_with)

    assert test_with == expected_with
    assert test_without == expected_without
    assert test_redundant == qasm3_with


@pytest.mark.parametrize(
    "qasm3_str_pi, qasm3_str_decimal",
    [
        (
            """
        OPENQASM 3;
        qubit[2] q;
        h q[0];
        rx(pi / 4) q[0];
        ry(2*pi) q[0];
        rz(3 * pi/4) q[0];
        cry(pi/4/2) q[0], q[1];
        """,
            """
        OPENQASM 3;
        qubit[2] q;
        h q[0];
        rx(0.7853981633974483) q[0];
        ry(6.283185307179586) q[0];
        rz(2.356194490192345) q[0];
        cry(0.39269908169872414) q[0], q[1];
        """,
        ),
    ],
)
def test_convert_pi_to_decimal(qasm3_str_pi, qasm3_str_decimal):
    """Test converting pi symbol to decimal in qasm3 string"""
    qasm_out = normalize_qasm_gate_params(qasm3_str_pi)
    assert qasm_out == qasm3_str_decimal


@pytest.mark.parametrize(
    "qasm_body, old_gate, new_gate, expected_body",
    [
        (
            "cnot q[0], q[1];",
            "cnot",
            "cx",
            "cx q[0], q[1];",
        ),
        (
            "cnot q[0], q[1];",
            "cnot",
            "custom",
            "custom q[0], q[1];",
        ),
        (
            "cnot q[0], q[1];",
            "notmatched",
            "cx",
            "cnot q[0], q[1];",
        ),
    ],
)
def test_replace_gate_name_qubit_2(qasm_body, old_gate, new_gate, expected_body):
    """Test replacing gate names in QASM strings for two qubit gates."""
    qasm = f"OPENQASM 3; qubit[2] q; {qasm_body}"
    expected_output = f"OPENQASM 3;\nqubit[2] q;\n{expected_body}\n"
    assert replace_gate_names(qasm, {old_gate: new_gate}) == expected_output

    qasm2 = f"OPENQASM 2; qreg q[2]; {qasm_body}"
    qasm2_expected_output = f"OPENQASM 2;\nqreg q[2];\n{expected_body}\n"
    assert replace_gate_names(qasm2, {old_gate: new_gate}) == qasm2_expected_output


@pytest.mark.parametrize(
    "qasm_body, old_gate, new_gate, expected_body",
    [
        (
            "x q[0];",
            "x",
            "pauli_x",
            "pauli_x q[0];",
        ),
        (
            "p(3.14) q[0];",
            "p",
            "phaseshift",
            "phaseshift(3.14) q[0];",
        ),
        (
            "v q[0];",
            "v",
            "sx",
            "sx q[0];",
        ),
        (
            "ti q[0];",
            "ti",
            "tdg",
            "tdg q[0];",
        ),
    ],
)
def test_replace_gate_name_qubit_1(qasm_body, old_gate, new_gate, expected_body):
    """Test replacing gate names in QASM strings for one qubit gates."""
    qasm3 = f"OPENQASM 3; qubit[1] q; {qasm_body}"
    qasm3_expected_output = f"OPENQASM 3;\nqubit[1] q;\n{expected_body}\n"
    assert replace_gate_names(qasm3, {old_gate: new_gate}) == qasm3_expected_output

    qasm2 = f"OPENQASM 2; qreg q[1]; {qasm_body}"
    qasm2_expected_output = f"OPENQASM 2;\nqreg q[1];\n{expected_body}\n"
    assert replace_gate_names(qasm2, {old_gate: new_gate}) == qasm2_expected_output


@pytest.mark.parametrize(
    "qasm3_in, qasm3_out",
    [
        (
            """
        OPENQASM 3.0;
        qubit[2] q;
        cnot q[0], q[1];
        sx q[0];
        p(3.14) q[1];
        cp(3.14) q[0], q[1];
        """,
            """
        OPENQASM 3.0;
        qubit[2] q;
        cx q[0], q[1];
        v q[0];
        phaseshift(3.14) q[1];
        cphaseshift(3.14) q[0], q[1];
        """,
        ),
    ],
)
def test_parameterized_replacement(qasm3_in, qasm3_out):
    """Test replacing non-parameterized gates with parameterized gates in qasm3 string"""
    replacements = {"cnot": "cx", "sx": "v", "p": "phaseshift", "cp": "cphaseshift"}
    qasm3 = replace_gate_names(qasm3_in, replacements)
    qasm3 = textwrap.dedent(qasm3).strip()
    qasm3_out = textwrap.dedent(qasm3_out).strip()
    assert qasm3 == qasm3_out


def test_bad_insert_gate_def():
    """Test inserting gate definition with invalid qasm3 string"""
    qasm3 = ""
    with pytest.raises(ValueError):
        insert_gate_def(qasm3, "bad_gate")


def test_simplify_parentheses_in_qasm():
    """Test simplifying parentheses in qasm string"""
    qasm = """
OPENQASM 3.0;
include "stdgates.inc";
qubit[2] q;
cry((0.7853981633974483)) q[0], q[1];
ry(-(0.39269908169872414)) q[1];
"""
    expected = """
OPENQASM 3.0;
include "stdgates.inc";
qubit[2] q;
cry(0.7853981633974483) q[0], q[1];
ry(-0.39269908169872414) q[1];
"""
    assert simplify_parentheses_in_qasm(qasm).strip() == expected.strip()


@pytest.mark.parametrize(
    "qasm_input, expected_result",
    [
        (
            """
    OPENQASM 3;
    include "stdgates.inc";
    qubit[2] q;
    cry((0.39269908169872414)) q[0], q[1];
    """,
            True,
        ),
        (
            """
    OPENQASM 3;
    include "stdgates.inc";
    qubit[2] q;
    crx(-(0.39269908169872414)) q[0], q[1];
    """,
            True,
        ),
        (
            """
    OPENQASM 3;
    include "stdgates.inc";
    qubit[2] q;
    h q[0];
    rx(0.7853981633974483) q[0];
    ry(6.283185307179586) q[0];
    rz(2.356194490192345) q[0];
    cry(0.39269908169872414) q[0], q[1];
    """,
            False,
        ),
    ],
)
def test_has_redundant_parentheses(qasm_input, expected_result):
    """Test checking for redundant parentheses in QASM string."""
    assert has_redundant_parentheses(qasm_input) == expected_result


def test_evaluate_expression_error():
    """Test simplifying arithmetic expression with error in qasm string"""
    qasm_str = "gate str(gate_name)(a, b) q {U(1*) q;}"
    match = re.search(r"\(([0-9+\-*/. ]+)\)", qasm_str)

    assert _evaluate_expression(match) == "(1*)"


def test_convert_qasm_pi_to_decimal_omits_gpi_gate():
    """Test converting pi symbol to decimal in qasm string with gpi and gpi2 gates."""
    qasm = """
    OPENQASM 2.0;
    include "qelib1.inc";
    qreg q[2];
    gpi(0) q[0];
    gpi2(0) q[1];
    cry(pi) q[0], q[1];
    """

    expected = """
    OPENQASM 2.0;
    include "qelib1.inc";
    qreg q[2];
    gpi(0) q[0];
    gpi2(0) q[1];
    cry(3.141592653589793) q[0], q[1];
    """
    assert convert_qasm_pi_to_decimal(qasm) == expected


def test_convert_qasm_pi_to_decimal_gpi2_iso():
    """Test converting pi symbol to decimal in qasm string with gpi2 gate on its own."""
    qasm = """
    OPENQASM 2.0;
    include "qelib1.inc";
    qreg q[1];
    gpi2(pi/4) q[0];
    """

    expected = """
    OPENQASM 2.0;
    include "qelib1.inc";
    qreg q[1];
    gpi2(0.7853981633974483) q[0];
    """
    assert convert_qasm_pi_to_decimal(qasm) == expected


def test_convert_qasm_pi_to_decimal_qasm3_fns_gates_vars():
    """Test converting pi symbol to decimal in a qasm3 string
    with custom functions, gates, and variables."""
    qasm = """
    OPENQASM 3;
    include "stdgates.inc";

    gate pipe q {
        gpi(0) q;
        gpi2(pi/8) q;
    }

    const int[32] primeN = 3;
    const float[32] c = primeN*pi/4;
    qubit[3] q;

    def spiral(qubit[primeN] q_func) {
    for int i in [0:primeN-1] { pipe q_func[i]; }
    }

    spiral(q);

    ry(c) q[0];

    bit[3] result;
    result = measure q;
    """

    expected = """
    OPENQASM 3;
    include "stdgates.inc";

    gate pipe q {
        gpi(0) q;
        gpi2(0.39269908169872414) q;
    }

    const int[32] primeN = 3;
    const float[32] c = primeN*0.7853981633974483;
    qubit[3] q;

    def spiral(qubit[primeN] q_func) {
    for int i in [0:primeN-1] { pipe q_func[i]; }
    }

    spiral(q);

    ry(c) q[0];

    bit[3] result;
    result = measure q;
    """
    assert convert_qasm_pi_to_decimal(qasm) == expected


def test_forced_gate_def_insertion():
    """Test inserting gate definition with force_insert=True."""
    qasm = """
OPENQASM 3.0;
include "stdgates.inc";
qubit[2] q;
h q[0];
cnot q[0], q[1];
    """

    expected = """
OPENQASM 3.0;
gate iswap _gate_q_0, _gate_q_1 {
  s _gate_q_0;
  s _gate_q_1;
  h _gate_q_0;
  cx _gate_q_0, _gate_q_1;
  cx _gate_q_1, _gate_q_0;
  h _gate_q_1;
}
include "stdgates.inc";
qubit[2] q;
h q[0];
cnot q[0], q[1];
    """
    assert insert_gate_def(qasm, "iswap", force_insert=True) == expected


def test_gate_def_insertion_with_include():
    """Test inserting gate definition when include statement is present (include_idx case)."""
    qasm = """
OPENQASM 3.0;
include "stdgates.inc";
qubit[1] q;
h q[0];
sxdg q[0];
    """

    expected = """
OPENQASM 3.0;
gate sxdg _gate_q_0 {
  s _gate_q_0;
  h _gate_q_0;
  s _gate_q_0;
}
include "stdgates.inc";
qubit[1] q;
h q[0];
sxdg q[0];
    """
    result = insert_gate_def(qasm, "sxdg")
    assert result == expected


def test_gate_def_insertion_without_include():
    """Test inserting gate definition when no include statement is present (openqasm_idx case)."""
    qasm = """
OPENQASM 3.0;
qubit[1] q;
h q[0];
    """

    expected = """
OPENQASM 3.0;
gate sxdg _gate_q_0 {
  s _gate_q_0;
  h _gate_q_0;
  s _gate_q_0;
}
qubit[1] q;
h q[0];
    """
    result = insert_gate_def(qasm, "sxdg", force_insert=True)
    assert result == expected


def test_normalize_case_insensitive_map():
    """Test normalizing a case-insensitive map."""
    test_map = {"a": 1, "B": 2, "c": 3}
    expected_map = {"a": 1, "b": 2, "c": 3}
    assert _normalize_case_insensitive_map(test_map) == expected_map


def test_normalize_case_insensitive_map_raises_error():
    """Test normalizing a case-insensitive map raises an error if keys are not unique."""
    test_map = {"a": 1, "A": 2}
    with pytest.raises(ValueError):
        _normalize_case_insensitive_map(test_map)


def test_replace_gate_names_inside_if_block():
    """Test that gate names inside if blocks are replaced."""
    qasm = textwrap.dedent(
        """\
        OPENQASM 3.0;
        include "stdgates.inc";
        qubit[2] q;
        bit[1] c;
        c[0] = measure q[0];
        if (c == 1) cnot q[0], q[1];
    """
    )
    result = replace_gate_names(qasm, {"cnot": "cx"})
    assert "cx q[0], q[1];" in result
    assert "cnot" not in result


def test_replace_gate_names_inside_if_else_block():
    """Test that gate names inside if and else blocks are replaced."""
    qasm = textwrap.dedent(
        """\
        OPENQASM 3.0;
        include "stdgates.inc";
        qubit[2] q;
        bit[1] c;
        c[0] = measure q[0];
        if (c == 1) cnot q[0], q[1]; else cnot q[1], q[0];
    """
    )
    result = replace_gate_names(qasm, {"cnot": "cx"})
    assert "cnot" not in result
    assert result.count("cx") == 2


def test_normalize_if_blocks_true():
    """Test normalizing if blocks with true value."""
    qasm = "if (c0[0] == true) {\n  z q[2];\n}"
    assert normalize_if_blocks(qasm) == "if(c0[0]==1) z q[2];"


def test_normalize_if_blocks_false():
    """Test normalizing if blocks with false value."""
    qasm = "if (c0[0] == false) {\n  x q[1];\n}"
    assert normalize_if_blocks(qasm) == "if(c0[0]==0) x q[1];"


def test_normalize_if_blocks_no_index():
    """Test normalizing if blocks without bit index."""
    qasm = "if (c == true) {\n  h q[0];\n}"
    assert normalize_if_blocks(qasm) == "if(c==1) h q[0];"


def test_normalize_if_blocks_higher_bit_index():
    """A single-bit condition stays on that bit, not a whole-register value."""
    qasm = "if (c[1] == true) {\n  x q[0];\n}"
    assert normalize_if_blocks(qasm) == "if(c[1]==1) x q[0];"


@pytest.mark.parametrize("value", ["2", "3"])
def test_normalize_if_blocks_rejects_non_bit_value_on_single_bit(value):
    """A single bit can only equal 0 or 1; anything else is rejected, not truncated."""
    qasm = f"if (c[1] == {value}) {{\n  x q[0];\n}}"
    with pytest.raises(ValueError, match="single bit c\\[1\\]"):
        normalize_if_blocks(qasm)


def test_normalize_if_blocks_multiple_statements():
    """Every statement in the block stays conditional, not just the first."""
    qasm = "if (c[0] == true) {\n  x q[1];\n  x q[2];\n}"
    assert normalize_if_blocks(qasm) == "if(c[0]==1) x q[1];\nif(c[0]==1) x q[2];"


def test_normalize_if_blocks_no_change():
    """Test that QASM without if blocks is unchanged."""
    qasm = 'OPENQASM 2.0;\ninclude "qelib1.inc";\nqreg q[2];\nh q[0];\n'
    assert normalize_if_blocks(qasm) == qasm


_MEASURED = "OPENQASM 3.0;\nqubit[2] q;\nbit[2] c;\nc[0] = measure q[0];\n"


@pytest.mark.parametrize(
    "branch, expected",
    [
        ("if (c[0]) { x q[1]; }", True),
        ("int i = c;\nswitch (i) { case 1 { x q[1]; } default { } }", True),
        ("int i;\ni = c;\nif (i == 1) { x q[1]; }", True),
        ("int n = 1;\nif (n == 1) { x q[1]; }", False),
        ("c = 1;\nif (c == 1) { x q[1]; }", False),
    ],
    ids=["if", "switch-through-copy", "if-through-assignment", "constant", "overwritten"],
)
def test_branches_on_measurement(branch, expected):
    """Branches reading a measurement result are found, including through a copy."""
    assert branches_on_measurement(parse(_MEASURED + branch)) is expected


def test_contains_feedforward_finds_switch():
    """A ``switch`` left after unrolling counts as feed-forward."""
    program = parse(_MEASURED + "int i = c;\nswitch (i) { case 1 { x q[1]; } default { } }")
    assert contains_feedforward(program)


def test_branches_on_measurement_ignores_a_later_measurement():
    """A branch before the measurement reads the variable's earlier, constant value."""
    program = parse(
        "OPENQASM 3.0;\nqubit[2] q;\nbit c = 1;\nif (c) { x q[1]; }\nc = measure q[0];\n"
    )
    assert not branches_on_measurement(program)


@pytest.mark.parametrize("angle, value", [("0.25", "0.25"), ("pi/2", str(math.pi / 2))])
def test_convert_qasm_pi_to_decimal_does_not_parse_a_bare_angle(angle, value):
    """The IonQ conversion calls it for every angle, and starting the parser is slow."""
    with patch("qbraid.passes.qasm.compat.parse") as parse:
        assert convert_qasm_pi_to_decimal(angle) == value
    parse.assert_not_called()

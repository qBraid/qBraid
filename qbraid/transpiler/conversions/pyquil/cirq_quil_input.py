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
# (https://github.com/quantumlib/Cirq/blob/v1.4.0/cirq-rigetti/cirq_rigetti/quil_input.py),
# with modifications by qBraid. The original Apache-2.0 License notice is available at:
# https://github.com/quantumlib/Cirq/blob/v1.4.0/LICENSE

"""
Module for conversions from Quil to Cirq.

"""

from __future__ import annotations

from typing import Callable, TypeAlias, Union, cast

import numpy as np
import sympy
from cirq import Circuit, LineQubit
from cirq.ops import (
    CCNOT,
    CNOT,
    CSWAP,
    CZ,
    ISWAP,
    SWAP,
    CZPowGate,
    Gate,
    H,
    I,
    ISwapPowGate,
    MatrixGate,
    MeasurementGate,
    ResetChannel,
    S,
    T,
    TwoQubitDiagonalGate,
    X,
    XXPowGate,
    Y,
    YYPowGate,
    Z,
    ZPowGate,
    ZZPowGate,
    rx,
    ry,
    rz,
)
from pyquil import Program
from pyquil.quilatom import (
    Add,
    Div,
    Function,
    MemoryReference,
    Mul,
    Parameter,
    ParameterDesignator,
    Pow,
    Sub,
)
from pyquil.quilbase import Declare
from pyquil.quilbase import Gate as PyQuilGate
from pyquil.quilbase import Measurement as PyQuilMeasurement
from pyquil.quilbase import Pragma, Reset, ResetQubit


class UndefinedQuilGate(Exception):
    """Raised when a Quil gate is not defined."""


class UnsupportedQuilInstruction(Exception):
    """Raised when a Quil instruction is not supported."""


def cphase(param: float) -> CZPowGate:
    """Returns a controlled-phase gate as a Cirq CZPowGate with exponent
    determined by the input param. The angle parameter of pyQuil's CPHASE
    gate and the exponent of Cirq's CZPowGate differ by a factor of pi.

    Args:
        param: Gate parameter (in radians).

    Returns:
        A CZPowGate equivalent to a CPHASE gate of given angle.
    """
    return CZPowGate(exponent=param / np.pi)


def cphase00(phi: float) -> TwoQubitDiagonalGate:
    """Returns a Cirq TwoQubitDiagonalGate for pyQuil's CPHASE00 gate.

    In pyQuil, CPHASE00(phi) = diag([exp(1j * phi), 1, 1, 1]), and in Cirq,
    a TwoQubitDiagonalGate is specified by its diagonal in radians, which
    would be [phi, 0, 0, 0].

    Args:
        phi: Gate parameter (in radians).

    Returns:
        A TwoQubitDiagonalGate equivalent to a CPHASE00 gate of given angle.
    """
    return TwoQubitDiagonalGate([phi, 0, 0, 0])


def cphase01(phi: float) -> TwoQubitDiagonalGate:
    """Returns a Cirq TwoQubitDiagonalGate for pyQuil's CPHASE01 gate.

    In pyQuil, CPHASE01(phi) = diag(1, [exp(1j * phi), 1, 1]), and in Cirq,
    a TwoQubitDiagonalGate is specified by its diagonal in radians, which
    would be [0, phi, 0, 0].

    Args:
        phi: Gate parameter (in radians).

    Returns:
        A TwoQubitDiagonalGate equivalent to a CPHASE01 gate of given angle.
    """
    return TwoQubitDiagonalGate([0, phi, 0, 0])


def cphase10(phi: float) -> TwoQubitDiagonalGate:
    """Returns a Cirq TwoQubitDiagonalGate for pyQuil's CPHASE10 gate.

    In pyQuil, CPHASE10(phi) = diag(1, 1, [exp(1j * phi), 1]), and in Cirq,
    a TwoQubitDiagonalGate is specified by its diagonal in radians, which
    would be [0, 0, phi, 0].

    Args:
        phi: Gate parameter (in radians).

    Returns:
        A TwoQubitDiagonalGate equivalent to a CPHASE10 gate of given angle.
    """
    return TwoQubitDiagonalGate([0, 0, phi, 0])


def phase(param: float) -> ZPowGate:
    """Returns a single-qubit phase gate as a Cirq ZPowGate with exponent
    determined by the input param. The angle parameter of pyQuil's PHASE
    gate and the exponent of Cirq's ZPowGate differ by a factor of pi.

    Args:
        param: Gate parameter (in radians).

    Returns:
        A ZPowGate equivalent to a PHASE gate of given angle.
    """
    return ZPowGate(exponent=param / np.pi)


def pswap(phi: float) -> MatrixGate:
    """Returns a Cirq MatrixGate for pyQuil's PSWAP gate.

    Args:
        phi: Gate parameter (in radians).

    Returns:
        A MatrixGate equivalent to a PSWAP gate of given angle.
    """
    # fmt: off
    pswap_matrix = np.array(
        [
            [1, 0, 0, 0],
            [0, 0, np.exp(1j * phi), 0],
            [0, np.exp(1j * phi), 0, 0],
            [0, 0, 0, 1]
        ],
        dtype=complex,
    )
    # fmt: on
    return MatrixGate(pswap_matrix)


def u(theta: float, phi: float, lam: float) -> MatrixGate:
    """Returns a Cirq MatrixGate for pyQuil's U gate.

    pyQuil's ``U(theta, phi, lambda)`` is ``P(phi) RY(theta) P(lambda)`` with ``P`` the phase
    gate, so unlike an ``Rz Ry Rz`` product it carries a global phase of
    ``exp(i (phi + lambda) / 2)``. The matrix is built exactly, global phase included.

    Args:
        theta: Rotation angle (in radians).
        phi: Phase angle applied after the rotation (in radians).
        lam: Phase angle applied before the rotation (in radians).

    Returns:
        A MatrixGate equivalent to a U gate of given angles.

    Raises:
        UnsupportedQuilInstruction: If an angle depends on a DECLAREd parameter.
    """
    if any(getattr(angle, "free_symbols", None) for angle in (theta, phi, lam)):
        raise UnsupportedQuilInstruction("Quil gate U with a symbolic angle not supported in Cirq.")
    # A Quil function such as SIN(0.5) arrives as a sympy number, which numpy can't take.
    theta_n, phi_n, lam_n = (complex(angle) for angle in (theta, phi, lam))
    cos, sin = np.cos(theta_n / 2), np.sin(theta_n / 2)
    matrix = np.array(
        [
            [cos, -np.exp(1j * lam_n) * sin],
            [np.exp(1j * phi_n) * sin, np.exp(1j * (phi_n + lam_n)) * cos],
        ],
        dtype=complex,
    )
    return MatrixGate(matrix)


def xy(param: float) -> ISwapPowGate:
    """Returns an ISWAP-family gate as a Cirq ISwapPowGate with exponent
    determined by the input param. The angle parameter of pyQuil's XY gate
    and the exponent of Cirq's ISwapPowGate differ by a factor of pi.

    Args:
        param: Gate parameter (in radians).

    Returns:
        An ISwapPowGate equivalent to an XY gate of given angle.
    """
    return ISwapPowGate(exponent=param / np.pi)


def rxx(param: float) -> XXPowGate:
    """Returns pyQuil's RXX gate as a Cirq XXPowGate.

    ``RXX(theta) = exp(-i theta XX / 2)``, which is ``XXPowGate`` with exponent
    ``theta / pi`` and the ``-0.5`` global shift that removes the phase Cirq's
    unshifted convention would otherwise introduce.

    Args:
        param: Gate parameter (in radians).

    Returns:
        An XXPowGate equivalent to an RXX gate of given angle.
    """
    return XXPowGate(exponent=param / np.pi, global_shift=-0.5)


def ryy(param: float) -> YYPowGate:
    """Returns pyQuil's RYY gate as a Cirq YYPowGate.

    Args:
        param: Gate parameter (in radians).

    Returns:
        A YYPowGate equivalent to an RYY gate of given angle.
    """
    return YYPowGate(exponent=param / np.pi, global_shift=-0.5)


def rzz(param: float) -> ZZPowGate:
    """Returns pyQuil's RZZ gate as a Cirq ZZPowGate.

    Args:
        param: Gate parameter (in radians).

    Returns:
        A ZZPowGate equivalent to an RZZ gate of given angle.
    """
    return ZZPowGate(exponent=param / np.pi, global_shift=-0.5)


PRAGMA_ERROR = """
Please remove PRAGMAs from your Quil program.
If you would like to add noise, do so after conversion.
"""

# Parameterized gates map to functions that produce Gate constructors.
SUPPORTED_GATES: dict[str, Union[Gate, Callable[..., Gate]]] = {
    "CCNOT": CCNOT,
    "CNOT": CNOT,
    "CSWAP": CSWAP,
    "CPHASE": cphase,
    "CPHASE00": cphase00,
    "CPHASE01": cphase01,
    "CPHASE10": cphase10,
    "CZ": CZ,
    "PHASE": phase,
    "H": H,
    "I": I,
    "ISWAP": ISWAP,
    "PSWAP": pswap,
    "RX": rx,
    "RY": ry,
    "RZ": rz,
    "RXX": rxx,
    "RYY": ryy,
    "RZZ": rzz,
    "S": S,
    "SWAP": SWAP,
    "T": T,
    "U": u,
    "X": X,
    "Y": Y,
    "Z": Z,
    "XY": xy,
}


# Quil's built-in functions, mapped to their sympy equivalents by Quil name. CIS(x) is
# Quil's cos(x) + i*sin(x), i.e. exp(i*x).
_QUIL_FUNCTIONS = {
    "SIN": sympy.sin,
    "COS": sympy.cos,
    "SQRT": sympy.sqrt,
    "EXP": sympy.exp,
    "CIS": lambda x: sympy.exp(sympy.I * x),
}


# The arithmetic branches below combine two converted operands. ``ParameterDesignator``
# includes pyQuil's abstract ``Expression``, which defines no operators, so mypy rejects
# ``a + b`` on the recursive results even though every value reaching those lines is a
# number or a ``sympy.Expr``. ``_operable`` states that invariant in one place instead of
# repeating a cast at each of the five sites.
#
# The ``TypeAlias`` annotation is load-bearing. ``sympy`` ships no stubs, so ``sympy.Expr`` is
# ``Any`` to mypy, and ``X | Any`` evaluates to a plain value rather than a type form -- without
# the annotation mypy reads this as a variable ("not valid as a type") and every arithmetic
# branch below goes back to reporting an unsupported operand. ``typing.Union`` keeps its alias
# status implicitly; PEP 604 needs it said out loud.
#
# The quotes are load-bearing too, and for a different reason: ``docs/conf.py`` lists ``sympy``
# in ``autodoc_mock_imports``, so while autosummary imports this package ``sympy.Expr`` is a
# Sphinx mock *instance*. ``from __future__ import annotations`` defers the two signatures below
# but never the right-hand side of an assignment, and evaluating ``... | <mock>`` raises
# ``TypeError: unsupported operand type(s) for |: 'types.UnionType' and 'Expr'``, breaking the
# docs build. Quoting leaves the alias unevaluated at runtime; mypy reads it either way, and
# ``cast`` ignores its first argument. Do not un-quote this.
_Operable: TypeAlias = "int | float | complex | np.number | sympy.Expr"


def _operable(value: ParameterDesignator | sympy.Expr) -> _Operable:
    """Narrows a converted parameter to the types the arithmetic branches combine."""
    return cast(_Operable, value)


def _quil_param_to_sympy(
    param: ParameterDesignator, declared_sizes: dict[str, int] | None = None
) -> ParameterDesignator | sympy.Expr:
    """Converts a pyQuil gate parameter into something Cirq can hold.

    Cirq gate parameters must be real numbers or ``sympy`` expressions. pyQuil represents the
    angle of a parameterized gate with its own expression objects — a ``MemoryReference`` for a
    bare ``DECLARE``d parameter, or a ``quilatom`` arithmetic node such as ``Div`` or ``Mul``
    wrapping one. Passing those through unchanged puts a foreign object inside the Cirq gate,
    where it is invisible to ``cirq.is_parameterized`` and breaks ``str()``, diagramming and
    ``unitary()``.

    A ``MemoryReference`` into a single-slot register becomes ``sympy.Symbol("name")``, so
    ``resolve_parameters({"theta": ...})`` reads naturally. Every slot of a multi-slot register
    keeps its index — including slot 0 — so that one register never yields two naming
    conventions. Arithmetic nodes are rebuilt with sympy operands. Concrete numbers are returned
    unchanged, which keeps the common non-parameterized path allocation-free and bit-identical.

    Args:
        param: A pyQuil gate parameter: a number, a ``MemoryReference``, a ``Parameter``, or a
            ``quilatom`` arithmetic expression over those.
        declared_sizes: Maps register name to the size given by its ``DECLARE``. Needed because
            ``MemoryReference.declared_size`` is ``None`` on references parsed out of a program,
            so the reference alone cannot say whether its register has one slot or many. When a
            name is absent the reference is treated as single-slot, which is the shape a bare
            ``DECLARE theta REAL`` produces.

    Returns:
        A ``float``/``complex`` when the parameter is already concrete, otherwise a
        ``sympy.Expr``. Anything unrecognized is returned unchanged so that existing behaviour
        is preserved rather than replaced by an exception.
    """
    # Already concrete: leave it alone. Cirq handles Python/NumPy numbers natively, and
    # returning early keeps the non-parameterized path byte-for-byte as it was.
    if isinstance(param, (int, float, complex, np.number)):
        return param

    if isinstance(param, sympy.Expr):
        return param

    if isinstance(param, MemoryReference):
        # Prefer the size from the program's DECLARE over `param.declared_size`, which pyQuil
        # leaves as None on parsed references. Without it a `REAL[2]` register would yield
        # `thetas` for slot 0 but `thetas[1]` for slot 1 — the same register under two names,
        # so resolving `{"thetas[0]": ..., "thetas[1]": ...}` would silently miss slot 0.
        size = (declared_sizes or {}).get(param.name, param.declared_size)
        if param.offset == 0 and size in (None, 1):
            return sympy.Symbol(param.name)
        return sympy.Symbol(f"{param.name}[{param.offset}]")

    if isinstance(param, Parameter):
        return sympy.Symbol(param.name)

    # quilatom function nodes: SIN(theta) and friends. Mapped by Quil name rather than by the
    # wrapped numpy ufunc, because the ufunc rejects a sympy argument.
    if isinstance(param, Function):
        sympy_fn = _QUIL_FUNCTIONS.get(param.name)
        if sympy_fn is not None:
            return sympy_fn(_quil_param_to_sympy(param.expression, declared_sizes))
        return param

    # quilatom arithmetic nodes: rebuild with sympy operands so the whole expression tree
    # becomes sympy rather than a sympy leaf wrapped in a pyQuil node.
    if isinstance(param, Add):
        return _operable(_quil_param_to_sympy(param.op1, declared_sizes)) + _operable(
            _quil_param_to_sympy(param.op2, declared_sizes)
        )
    if isinstance(param, Sub):
        return _operable(_quil_param_to_sympy(param.op1, declared_sizes)) - _operable(
            _quil_param_to_sympy(param.op2, declared_sizes)
        )
    if isinstance(param, Mul):
        return _operable(_quil_param_to_sympy(param.op1, declared_sizes)) * _operable(
            _quil_param_to_sympy(param.op2, declared_sizes)
        )
    if isinstance(param, Div):
        return _operable(_quil_param_to_sympy(param.op1, declared_sizes)) / _operable(
            _quil_param_to_sympy(param.op2, declared_sizes)
        )
    if isinstance(param, Pow):
        return _operable(_quil_param_to_sympy(param.op1, declared_sizes)) ** _operable(
            _quil_param_to_sympy(param.op2, declared_sizes)
        )

    return param


def parse_defgates(quil_str: str) -> dict[str, np.ndarray]:
    """
    Parses non-parameterized DEFGATE definitions from a Quil program string.

    This function scans through the given Quil program string and extracts
    the definitions of custom gates defined using the DEFGATE directive.
    It only supports non-parameterized gate definitions. If a parameterized
    gate definition is encountered, the function raises a ValueError.

    Args:
        quil_str (str): A string representation of a Quil program containing
                        one or more DEFGATE definitions.

    Returns:
        dict: A dictionary where each key is the name of a custom gate and
              each value is a numpy array representing the gate's unitary matrix.

    Raises:
        UnsupportedQuilInstruction: If a parameterized DEFGATE definition is encountered.
    """
    defgates = {}
    lines = quil_str.split("\n")
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("DEFGATE"):
            gate_name = line.split()[1]
            # Check for parameters and raise an exception if found
            if "(" in gate_name or ")" in gate_name:
                raise UnsupportedQuilInstruction("Parameterized DEFGATEs are not supported.")

            gate_name = gate_name.split(":")[0]  # Extract the gate name
            matrix_lines = []
            i += 1
            while i < len(lines) and lines[i].strip() and not lines[i].startswith("DEFGATE"):
                # Split the line by comma and whitespace, then strip each element
                matrix_elements = [elem.strip() for elem in lines[i].split(",")]
                matrix_lines.append(matrix_elements)
                i += 1
            # Convert the string elements to floats
            matrix = np.array([[float(element) for element in row] for row in matrix_lines])
            defgates[gate_name] = matrix
        else:
            i += 1
    return defgates


def circuit_from_quil(quil: str) -> Circuit:
    """Convert a Quil program to a Cirq Circuit.

    Args:
        quil: The Quil program to convert.

    Returns:
        A Cirq Circuit generated from the Quil program.

    Raises:
        UnsupportedQuilInstruction: Cirq does not support the specified Quil instruction.
        UndefinedQuilGate: Cirq does not support the specified Quil gate.

    References:
        https://github.com/rigetti/pyquil
    """
    circuit = Circuit()
    defined_gates = SUPPORTED_GATES.copy()
    program = Program(quil)
    instructions = program.instructions

    defgates = parse_defgates(quil)

    # Add the parsed DefGates to defined_gates
    for gate_name, matrix in defgates.items():
        defined_gates[gate_name] = MatrixGate(matrix)

    # A MemoryReference parsed out of a program reports `declared_size is None`, so the
    # register sizes have to come from the DECLARE instructions themselves. Collected up
    # front because a gate may reference a register declared later in the program.
    declared_sizes: dict[str, int] = {
        inst.name: inst.memory_size for inst in instructions if isinstance(inst, Declare)
    }

    for inst in instructions:
        # Pass when encountering a DECLARE.
        if isinstance(inst, Declare):
            pass

        # Convert pyQuil gates to Cirq operations.
        elif isinstance(inst, PyQuilGate):
            quil_gate_name = inst.name
            quil_gate_params = inst.params
            line_qubits = list(LineQubit(q.index) for q in inst.qubits)
            if quil_gate_name not in defined_gates:
                raise UndefinedQuilGate(f"Quil gate {quil_gate_name} not supported in Cirq.")
            # Converting without the modifiers would return a different gate.
            if inst.modifiers:
                raise UnsupportedQuilInstruction(
                    f"Quil gate modifier(s) {' '.join(inst.modifiers)} on {quil_gate_name} "
                    f"not currently supported in Cirq."
                )
            cirq_gate_fn = defined_gates[quil_gate_name]
            if quil_gate_params:
                cirq_params = [_quil_param_to_sympy(p, declared_sizes) for p in quil_gate_params]
                circuit += cast(Callable[..., Gate], cirq_gate_fn)(*cirq_params)(*line_qubits)
            else:
                circuit += cirq_gate_fn(*line_qubits)

        # Convert pyQuil MEASURE operations to Cirq MeasurementGate objects.
        elif isinstance(inst, PyQuilMeasurement):
            line_qubit = LineQubit(inst.qubit.index)
            if inst.classical_reg is None:
                raise UnsupportedQuilInstruction(
                    f"Quil measurement {inst} without classical register "
                    f"not currently supported in Cirq."
                )
            quil_memory_reference = inst.classical_reg.out()
            circuit += MeasurementGate(1, key=quil_memory_reference)(line_qubit)

        # Raise a targeted error when encountering a PRAGMA.
        elif isinstance(inst, Pragma):
            raise UnsupportedQuilInstruction(PRAGMA_ERROR)

        # ResetQubit subclasses Reset, so it has to be matched first.
        elif isinstance(inst, ResetQubit):
            circuit += ResetChannel()(LineQubit(inst.qubit.index))

        # A bare RESET resets every qubit, which in a Cirq circuit means every qubit the
        # program uses, including those first used after the RESET.
        elif isinstance(inst, Reset):
            circuit += [ResetChannel()(LineQubit(q)) for q in sorted(program.get_qubit_indices())]

        # Raise a general error when encountering an unconsidered type.
        else:
            raise UnsupportedQuilInstruction(
                f"Quil instruction {inst} of type {type(inst)} not currently supported in Cirq."
            )

    return circuit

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
Module for converting Braket circuits to/from OpenQASM 3

"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pyqasm
from openqasm3 import ast
from openqasm3.visitor import QASMVisitor
from pyqasm.exceptions import ValidationError
from qbraid_core._import import LazyLoader

from qbraid.passes.qasm.compat import (
    branches_on_measurement,
    remove_stdgates_include,
    replace_gate_names,
)
from qbraid.programs.exceptions import QasmError, describe_error
from qbraid.transpiler.annotations import weight

_FEEDFORWARD_ERROR = (
    "Amazon Braket circuits cannot express classical feed-forward "
    "('if' on measurement results). On a device that runs it, such as IQM "
    "Emerald or Garnet, submit the program as OpenQASM 3 with "
    'experimental_capabilities="ALL" to run it as written. Otherwise, remove the '
    "conditional."
)

braket_circuits = LazyLoader("braket_circuits", globals(), "braket.circuits")
braket_openqasm = LazyLoader("braket_openqasm", globals(), "braket.ir.openqasm")

if TYPE_CHECKING:
    import braket.circuits

    from qbraid.programs.typer import Qasm3StringType


class _DelayFinder(QASMVisitor):
    """Records whether a program contains a ``delay`` instruction."""

    def __init__(self):
        self.found = False

    # pylint: disable-next=invalid-name,unused-argument
    def visit_DelayInstruction(self, node: ast.DelayInstruction, context=None) -> None:
        """Record that the program contains a delay instruction."""
        self.found = True


def contains_delay(program: ast.Program) -> bool:
    """Check whether a parsed OpenQASM 3 program contains a ``delay`` instruction.

    Traverses the AST directly so nested delays (e.g. inside a ``box``) are caught too.

    Args:
        program: A parsed OpenQASM 3 AST (e.g. ``pyqasm.loads(qasm).original_program``).

    Returns:
        True if the program contains a delay instruction, False otherwise.
    """
    finder = _DelayFinder()
    finder.visit(program)
    return finder.found


class _MeasurementFinder(QASMVisitor):
    """Collects measurement statements and the identifier names a program uses."""

    def __init__(self):
        self.measurements: list[ast.QuantumMeasurementStatement] = []
        self.names: set[str] = set()

    # pylint: disable-next=invalid-name,unused-argument
    def visit_QuantumMeasurementStatement(
        self, node: ast.QuantumMeasurementStatement, context=None
    ) -> None:
        """Record a measurement statement."""
        self.measurements.append(node)
        self.generic_visit(node, context)

    # pylint: disable-next=invalid-name,unused-argument
    def visit_Identifier(self, node: ast.Identifier, context=None) -> None:
        """Record an identifier name."""
        self.names.add(node.name)


def assign_measurement_bits(program: ast.Program) -> None:
    """Give each measurement without a classical target its own bit, in place.

    ``Circuit.from_ir`` numbers the qubits of a ``measure`` statement that has no target
    from bit 0. Unrolling splits ``measure q;`` into one statement per qubit, so every
    qubit would be written to bit 0 and only the last one would be reported. When no
    measurement in the program has a target, this declares a new bit register and points
    each measurement at its own bit, in program order, as ``from_ir`` does for a single
    ``measure q;``.

    Args:
        program: An unrolled OpenQASM 3 AST. Only top-level declarations are added.

    Raises:
        QasmError: If the program measures into classical bits and also has a measurement
            without a target. OpenQASM discards that result, but a Braket circuit cannot,
            and it would overwrite one of the program's bits.
    """
    finder = _MeasurementFinder()
    finder.visit(program)
    untargeted = [stmt for stmt in finder.measurements if stmt.target is None]
    if not untargeted:
        return
    if len(untargeted) < len(finder.measurements):
        raise QasmError(
            "Amazon Braket circuits cannot discard a measurement result. Assign each "
            "measurement to a classical bit, or remove the target from every measurement."
        )

    name = "__bits__"
    while name in finder.names:
        name = f"_{name}"
    for index, stmt in enumerate(untargeted):
        stmt.target = ast.IndexedIdentifier(
            name=ast.Identifier(name), indices=[[ast.IntegerLiteral(index)]]
        )

    declaration = ast.ClassicalDeclaration(
        type=ast.BitType(size=ast.IntegerLiteral(len(untargeted))),
        identifier=ast.Identifier(name),
        init_expression=None,
    )
    position = 0
    while position < len(program.statements) and isinstance(
        program.statements[position], ast.Include
    ):
        position += 1
    program.statements.insert(position, declaration)


def transform_notation(qasm3: str) -> str:
    """
    Process an OpenQASM 3 program that was generated by
    an external tool to make it compatible with Amazon Braket.

    """
    replacements = {
        "cx": "cnot",
        "ccx": "ccnot",
        "sdg": "si",
        "tdg": "ti",
        "sx": "v",
        "id": "i",
        "sxdg": "vi",
        "p": "phaseshift",
        "cp": "cphaseshift",
    }

    qasm3 = remove_stdgates_include(qasm3)
    qasm3 = replace_gate_names(qasm3, replacements)
    return qasm3


@weight(1)
def qasm3_to_braket(qasm: Qasm3StringType) -> braket.circuits.Circuit:
    """Converts an OpenQASM 3.0 string to a ``braket.circuits.Circuit``.

    Args:
        qasm: OpenQASM 3 string

    Returns:
        The Amazon Braket circuit equivalent to the input OpenQASM 3.0 string

    Raises:
        QasmError: If qasm to braket conversion fails, or if the program contains
            a delay instruction, classical feed-forward, or a measurement result that is
            discarded while others are kept, which Braket cannot represent.

    """
    prior_errors: list[tuple[str, BaseException]] = []

    try:
        module = pyqasm.loads(qasm)
    except ValidationError as err:
        module = None
        prior_errors.append(("PyQASM validation", err))

    # Braket has no gate-level delay and silently drops delay instructions inside
    # Circuit.from_ir, producing a circuit that runs but measures the wrong thing. Detect
    # delays up front and fail loudly. ``original_program`` is populated by ``loads`` even
    # when a later ``unroll`` would reject the program (e.g. a verbatim box), so this reuses
    # the parse pyqasm already did without a second one and still catches nested delays.
    if module is not None and contains_delay(module.original_program):
        raise QasmError("Delay instructions are not supported by Amazon Braket.")

    # Checked before unrolling, which fails on some feed-forward, such as ``if (c)`` on
    # a single bit, and would hide it behind an unrelated error.
    if module is not None and branches_on_measurement(module.original_program):
        raise QasmError(_FEEDFORWARD_ERROR)

    if module is not None:
        try:
            module.unroll()
            assign_measurement_bits(module.unrolled_ast)
            qasm = pyqasm.dumps(module)
        except ValidationError as err:
            prior_errors.append(("PyQASM validation", err))
        else:
            # A braket Circuit has no conditional operations, and Circuit.from_ir reports
            # an ``if`` on a measured bit only as "Identifier 'c' is not initialized".
            # Unrolling keeps any ``if`` on a bit, measured or not, and from_ir evaluates
            # one on a constant bit, so only a branch that reads a measurement is rejected.
            if branches_on_measurement(module.unrolled_ast):
                raise QasmError(_FEEDFORWARD_ERROR)

    try:
        qasm = transform_notation(qasm)
    except Exception as err:  # pylint: disable=broad-exception-caught
        prior_errors.append(("Transform", err))

    try:
        program = braket_openqasm.Program(source=qasm)
        return braket_circuits.Circuit.from_ir(source=program.source, inputs=program.inputs)
    except Exception as err:
        detail = describe_error(err)
        msg = f"Error converting qasm3 string to braket circuit: {detail}"
        # a syntax error fails every step the same way, so repeats add nothing
        prior = [(label, describe_error(e)) for label, e in prior_errors]
        prior = [(label, text) for label, text in prior if not text.endswith(detail)]
        if prior:
            msg += ". Prior errors: " + "; ".join(f"{label}: {text}" for label, text in prior)
        raise QasmError(msg) from err

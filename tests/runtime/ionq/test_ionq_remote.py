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
Unit tests for IonQ runtime (remote)

"""

import os
from typing import TYPE_CHECKING

import pytest
from qbraid_core.exceptions import RequestsApiError

from qbraid._logging import logger
from qbraid.runtime import GateModelResultData, IonQDevice, IonQProvider, JobStateError, Result

if TYPE_CHECKING:
    import cirq as cirq_module
    import qiskit as qiskit_module


@pytest.mark.remote
def test_ionq_multicircuit_job():
    """Test running multiple circuits in a single job."""
    cirq: cirq_module = pytest.importorskip("cirq")
    qiskit: qiskit_module = pytest.importorskip("qiskit")

    api_key = os.getenv("IONQ_API_KEY")

    if not api_key:
        pytest.skip("IONQ_API_KEY is not set")

    provider = IonQProvider(api_key=api_key)
    device = provider.get_device("simulator")

    qiskit_ghz = qiskit.QuantumCircuit(3)
    qiskit_ghz.h(0)
    qiskit_ghz.cx(0, 1)
    qiskit_ghz.cx(0, 2)

    cirq_bell = cirq.Circuit()
    q0, q1 = cirq.LineQubit.range(2)
    cirq_bell.append(cirq.H(q0))
    cirq_bell.append(cirq.CNOT(q0, q1))

    device = provider.get_device("simulator")

    assert isinstance(device, IonQDevice)

    job = device.run([qiskit_ghz, cirq_bell], name="qBraid Integration Test", shots=1000)

    try:
        job.wait_for_final_state(timeout=60)
    except TimeoutError as err:
        logger.error(err)

        try:
            job.cancel()
        except (RequestsApiError, JobStateError) as err:
            logger.error(err)

        pytest.skip(reason="Job did not complete within the timeout")

    result = job.result()

    assert isinstance(result, Result)

    result_data = result.data

    assert isinstance(result_data, GateModelResultData)

    counts = result_data.get_counts()

    assert counts == [{"000": 500, "111": 500}, {"000": 500, "011": 500}]


@pytest.mark.remote
def test_ionq_qasm3_mid_circuit_measurement_job():
    """Test that IonQ accepts and runs an OpenQASM 3 program that measures mid-circuit."""
    api_key = os.getenv("IONQ_API_KEY")

    if not api_key:
        pytest.skip("IONQ_API_KEY is not set")

    provider = IonQProvider(api_key=api_key)
    device = provider.get_device("simulator")

    program = """OPENQASM 3.0;
qubit[2] q;
bit[1] m;
bit[2] c;
x q[0];
m[0] = measure q[0];
h q[1];
c[0] = measure q[0];
c[1] = measure q[1];
"""

    job = device.run(program, name="qBraid OpenQASM 3 Test", shots=100, submit_as="qasm3")

    try:
        job.wait_for_final_state(timeout=60)
    except TimeoutError as err:
        logger.error(err)

        try:
            job.cancel()
        except (RequestsApiError, JobStateError) as err:
            logger.error(err)

        pytest.skip(reason="Job did not complete within the timeout")

    assert job.metadata()["type"] == "ionq.qasm3.v1"

    result = job.result()
    counts = result.data.get_counts()
    assert sum(counts.values()) == 100
    assert all(len(key) == 2 for key in counts)

    register_counts = result.data.extra["register_counts"]
    assert register_counts["m"] == {"1": 100}
    assert sum(register_counts["output_all"].values()) == 100
    assert set(register_counts["output_all"]) == set(counts)

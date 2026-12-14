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

# pylint: disable=redefined-outer-name,too-many-lines

"""
Unit tests for BraketProvider class

"""

import datetime
import importlib.util
import json
import logging
import warnings
from unittest.mock import MagicMock, Mock, patch

import boto3
import numpy as np
import pytest
from braket.aws.aws_session import AwsSession
from braket.aws.queue_information import QueueDepthInfo, QueueType
from braket.circuits import Circuit
from braket.device_schema import ExecutionDay
from braket.devices import Devices, LocalSimulator
from braket.ir.openqasm import Program as OpenQasmProgram
from pyqasm.modules.base import QasmModule

from qbraid.exceptions import QbraidError
from qbraid.interface import circuits_allclose
from qbraid.programs import ExperimentType, ProgramSpec, load_program
from qbraid.runtime import (
    DeviceProgramTypeMismatchError,
    DeviceStatus,
    GateModelResultData,
    QuantumDevice,
    TargetProfile,
)
from qbraid.runtime.aws.availability import _calculate_future_time
from qbraid.runtime.aws.device import BraketDevice
from qbraid.runtime.aws.job import AmazonBraketVersionError, BraketQuantumTask
from qbraid.runtime.aws.provider import BraketProvider
from qbraid.runtime.aws.result_builder import BraketGateModelResultBuilder
from qbraid.runtime.exceptions import JobStateError, ProgramValidationError
from qbraid.transpiler import Conversion, ConversionGraph, transpile

from ...fixtures.braket.gates import get_braket_gates

braket_gates = get_braket_gates()

pytket_not_installed = importlib.util.find_spec("pytket") is None

SV1_ARN = Devices.Amazon.SV1


@pytest.fixture
def braket_provider():
    """Return a BraketProvider instance."""
    return BraketProvider()


@pytest.fixture
def sv1_profile():
    """Target profile for AWS SV1 device."""
    return TargetProfile(
        simulator=True,
        num_qubits=34,
        program_spec=ProgramSpec(Circuit),
        provider_name="Amazon Braket",
        device_id=SV1_ARN,
        experiment_type=ExperimentType.GATE_MODEL,
    )


class TestAwsSession:
    """Test class for AWS session."""

    def __init__(self):
        self.region = "us-east-1"

    @property
    def braket_client(self):
        """Return a braket client."""
        return boto3.client("braket", region_name=self.region)

    def get_device(self, arn):  # pylint: disable=unused-argument
        """Returns metadata for a device."""
        capabilities = {
            "action": {
                "braket.ir.openqasm.program": "literally anything",
            },
            "paradigm": {
                "qubitCount": 2,
                "nativeGateSet": ["gate1", "gate2"],
            },
        }
        cap_json = json.dumps(capabilities)
        metadata = {
            "deviceType": "SIMULATOR",
            "providerName": "Amazon Braket",
            "deviceCapabilities": cap_json,
        }

        return metadata

    def cancel_quantum_task(self, arn):  # pylint: disable=unused-argument
        """Cancel a quantum task."""
        return None


class ExecutionWindow:
    """Test class for execution window."""

    def __init__(self):
        self.windowStartHour = datetime.time(0)
        self.windowEndHour = datetime.time(23, 59, 59)
        self.executionDay = ExecutionDay.EVERYDAY


class Service:
    """Test class for braket device service."""

    def __init__(self):
        self.executionWindows = [ExecutionWindow()]


class TestProperties:
    """Test class for braket device properties."""

    def __init__(self):
        self.service = Service()


class TestAwsDevice:
    """Test class for braket device."""

    def __init__(self, arn, aws_session=None):
        self.arn = arn
        self.name = "SV1"
        self.aws_session = aws_session or TestAwsSession()
        self.status = "ONLINE"
        self.properties = TestProperties()
        self.is_available = True

    @staticmethod
    def get_device_region(arn):  # pylint: disable=unused-argument
        """Returns the region of a device."""
        return "us-east-1"


class MockTask:
    """Mock task class."""

    def __init__(self, arg):
        self.id = arg
        self.arn = arg
        self._aws_session = TestAwsSession()

    def result(self):
        """Mock result method."""
        return "not a result"

    def state(self):
        """Mock state method."""
        return "COMPLETED" if self.id == "task1" else "RUNNING"

    def cancel(self):
        """Mock cancel method."""
        raise RuntimeError

    def metadata(self):
        """Mock metadata method."""
        return {"status": self.state(), "quantumTaskArn": self.id, "deviceArn": SV1_ARN}


@pytest.fixture
def mock_sv1():
    """Return a mock SV1 device."""
    return TestAwsDevice(SV1_ARN)


@pytest.fixture
def mock_aws_configure():
    """Mock aws_conifugre function."""
    with patch("qbraid.runtime.aws.provider.BraketProvider.aws_configure") as mock:
        yield mock


@pytest.mark.parametrize(
    "input_keys, expected_calls",
    [
        (
            {"aws_access_key_id": "AKIA...", "aws_secret_access_key": "secret"},
            {"aws_access_key_id": "AKIA...", "aws_secret_access_key": "secret"},
        ),
        ({}, {"aws_access_key_id": "default_key", "aws_secret_access_key": "default_secret"}),
        (
            {"aws_access_key_id": "AKIA..."},
            {"aws_access_key_id": "AKIA...", "aws_secret_access_key": "default_secret"},
        ),
    ],
)
def test_save_config(mock_aws_configure, input_keys, expected_calls):
    """Test save_config method of BraketProvider class."""
    instance = BraketProvider()
    instance.aws_access_key_id = "default_key"
    instance.aws_secret_access_key = "default_secret"

    instance.save_config(**input_keys)

    mock_aws_configure.assert_called_once_with(**expected_calls)


def test_provider_get_aws_session():
    """Test getting an AWS session."""
    with patch("boto3.session.Session") as mock_boto_session:
        mock_boto_session.aws_access_key_id.return_value = "aws_access_key_id"
        mock_boto_session.aws_secret_access_key.return_value = "aws_secret_access_key"
        aws_session = BraketProvider()._get_aws_session()
        assert aws_session.boto_session.region_name == "us-east-1"
        assert isinstance(aws_session, AwsSession)


def test_provider_get_aws_session_with_session_token():
    """Test getting an AWS session with session token."""
    with patch("boto3.session.Session") as mock_boto_session:
        mock_boto_session.aws_access_key_id.return_value = "aws_access_key_id"
        mock_boto_session.aws_secret_access_key.return_value = "aws_secret_access_key"
        mock_boto_session.get_credentials.return_value.token = "session_token"
        aws_session = BraketProvider(aws_session_token="session_token")._get_aws_session()
        assert aws_session.boto_session.region_name == "us-east-1"
        assert isinstance(aws_session, AwsSession)
        assert aws_session.boto_session.get_credentials().token == "session_token"


def test_provider_get_devices_raises(braket_provider):
    """Test raising device wrapper error due to invalid device ID."""
    with pytest.raises(ValueError):
        braket_provider.get_device("Id123")


def test_provider_build_runtime_profile(mock_sv1):
    """Test building a runtime profile."""
    provider = BraketProvider()
    profile = provider._build_runtime_profile(device=mock_sv1, extra="data")
    assert profile.get("simulator") is True
    assert profile.get("provider_name") == "Amazon Braket"
    assert profile.get("device_id") == SV1_ARN
    assert profile.get("extra") == "data"
    assert profile.get("basis_gates") == {"gate1", "gate2"}
    assert profile.get("supported_operations") is None  # the mock's action is not a dict


@pytest.mark.parametrize(
    ("operations", "expected"),
    [(["cz", "rx", "rz"], ["cz", "rx", "rz"]), (None, None), (["cz", 3], None), ("cz", None)],
)
def test_provider_profile_lists_supported_operations(mock_sv1, operations, expected):
    """The profile carries the OpenQASM action's supportedOperations, if they are strings."""
    action = {} if operations is None else {"supportedOperations": operations}
    capabilities = {
        "action": {"braket.ir.openqasm.program": action},
        "paradigm": {"qubitCount": 2},
    }
    metadata = {"deviceType": "QPU", "providerName": "Rigetti"}
    mock_sv1.aws_session.get_device = Mock(
        return_value={**metadata, "deviceCapabilities": json.dumps(capabilities)}
    )
    profile = BraketProvider()._build_runtime_profile(device=mock_sv1)
    assert profile.get("supported_operations") == expected


@pytest.mark.parametrize(
    "region_names, key, values, expected",
    [(["us-west-1"], "Project", ["X"], ["arn:aws:resource1", "arn:aws:resource2"])],
)
@patch("boto3.client")
def test_provider_get_tasks_by_tag(mock_boto_client, region_names, key, values, expected):
    """Test fetching tagged resources from AWS."""
    mock_client = MagicMock()
    mock_boto_client.return_value = mock_client
    mock_client.get_resources.return_value = {
        "ResourceTagMappingList": [
            {"ResourceARN": "arn:aws:resource1"},
            {"ResourceARN": "arn:aws:resource2"},
        ]
    }

    provider = BraketProvider()
    result = provider.get_tasks_by_tag(key, values, region_names)

    # Assert the results
    mock_boto_client.assert_called_with("resourcegroupstaggingapi", region_name="us-west-1")
    mock_client.get_resources.assert_called_once_with(
        TagFilters=[{"Key": key, "Values": values}], PaginationToken=""
    )
    assert result == expected


@patch("boto3.client")
def test_provider_get_tasks_by_tag_paginates(mock_boto_client):
    """Resources spanning multiple pages are all returned by following PaginationToken."""
    mock_client = MagicMock()
    mock_boto_client.return_value = mock_client
    mock_client.get_resources.side_effect = [
        {"ResourceTagMappingList": [{"ResourceARN": "arn:1"}], "PaginationToken": "tok"},
        {"ResourceTagMappingList": [{"ResourceARN": "arn:2"}], "PaginationToken": ""},
    ]

    provider = BraketProvider()
    result = provider.get_tasks_by_tag("Project", ["X"], ["us-west-1"])

    assert result == ["arn:1", "arn:2"]
    assert mock_client.get_resources.call_count == 2
    mock_client.get_resources.assert_any_call(
        TagFilters=[{"Key": "Project", "Values": ["X"]}], PaginationToken="tok"
    )


def test_provider_get_device(mock_sv1):
    """Test getting a Braket device."""
    provider = BraketProvider()
    with (
        patch("qbraid.runtime.aws.provider.AwsDevice") as mock_aws_device,
        patch("qbraid.runtime.aws.device.AwsDevice") as mock_aws_device_2,
    ):
        mock_aws_device.return_value = mock_sv1
        mock_aws_device_2.return_value = mock_sv1
        device = provider.get_device(SV1_ARN)
        assert device.id == SV1_ARN
        assert device.name == "SV1"
        assert str(device) == "BraketDevice('Amazon Braket SV1')"
        assert device.status() == DeviceStatus.ONLINE
        assert isinstance(device, BraketDevice)


def test_provider_get_devices(mock_sv1):
    """Test getting list of Braket devices."""
    with (
        patch("qbraid.runtime.aws.provider.AwsDevice.get_devices", return_value=[mock_sv1]),
        patch("qbraid.runtime.aws.device.AwsDevice") as mock_aws_device_2,
    ):
        provider = BraketProvider()
        mock_aws_device_2.return_value = mock_sv1
        devices = provider.get_devices()
        assert len(devices) == 1
        assert devices[0].id == SV1_ARN


def test_provider_get_devices_skips_unbuildable_profiles(mock_sv1):
    """Devices without a buildable runtime profile are skipped, not fatal.

    Retired/legacy devices (surfaced e.g. when ``statuses`` includes ``"RETIRED"``)
    may expose no qBraid-supported program type, so ``_build_runtime_profile`` raises
    ``QbraidError``. ``get_devices`` should skip those and still return the rest rather
    than aborting the whole call.
    """
    unsupported = TestAwsDevice("arn:aws:braket:::device/qpu/d-wave/Advantage_system1")
    original_build = BraketProvider._build_runtime_profile

    def build_or_raise(self, device, *args, **kwargs):
        if "d-wave" in device.arn:
            raise QbraidError("Device exposes no supported program type")
        return original_build(self, device, *args, **kwargs)

    provider = BraketProvider()
    provider.get_devices.cache_clear()
    with (
        patch(
            "qbraid.runtime.aws.provider.AwsDevice.get_devices",
            return_value=[unsupported, mock_sv1],
        ),
        patch("qbraid.runtime.aws.device.AwsDevice") as mock_aws_device_2,
        patch.object(BraketProvider, "_build_runtime_profile", build_or_raise),
    ):
        mock_aws_device_2.return_value = mock_sv1
        devices = provider.get_devices(statuses=["ONLINE", "OFFLINE", "RETIRED"])

    # Only the SV1 device comes back; the unsupported device is silently skipped.
    assert len(devices) == 1
    assert devices[0].id == SV1_ARN
    provider.get_devices.cache_clear()


@patch("qbraid.runtime.aws.device.AwsDevice")
def test_device_profile_attributes(mock_aws_device, sv1_profile):
    """Test that device profile attributes are correctly set."""
    mock_aws_device.return_value = Mock()
    device = BraketDevice(sv1_profile)
    assert device.id == sv1_profile.get("device_id")
    assert device.num_qubits == sv1_profile.get("num_qubits")
    assert device._target_spec == sv1_profile.get("program_spec")
    assert device.simulator == sv1_profile.get("simulator")
    assert device.profile.get("experiment_type").value == "gate_model"


@patch("qbraid.runtime.aws.device.AwsDevice")
def test_device_queue_depth(mock_aws_device, sv1_profile):
    """Test getting queue_depth BraketDevice"""
    mock_aws_device.queue_depth.return_value = QueueDepthInfo(
        quantum_tasks={QueueType.NORMAL: "19", QueueType.PRIORITY: "3"},
        jobs="0 (3 prioritized job(s) running)",
    )
    device = BraketDevice(sv1_profile)
    queue_depth = device.queue_depth()
    assert isinstance(queue_depth, int)


@patch("qbraid.runtime.aws.device.AwsDevice")
def test_device_run_circuit_too_many_qubits(mock_aws_device, sv1_profile):
    """Test that run method raises exception when input circuit
    num qubits exceeds that of wrapped AWS device."""
    mock_aws_device.return_value = Mock()
    device = BraketDevice(sv1_profile)
    circuit = Circuit().h(0).cnot(0, device.num_qubits + 1)
    program = load_program(circuit)
    program.populate_idle_qubits()
    run_input = program.program
    with pytest.raises(ProgramValidationError):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", UserWarning)
            device.run(run_input)


@patch("qbraid.runtime.aws.device.AwsDevice")
def test_batch_run(mock_aws_device, sv1_profile):
    """Test batch run method of BraketDevice."""
    mock_aws_device.return_value = MagicMock()
    mock_aws_device.return_value.__iter__.return_value = [MockTask("task1"), MockTask("task2")]
    mock_aws_device.return_value.status = "ONLINE"
    device = BraketDevice(sv1_profile)
    circuits = [Circuit().h(0).cnot(0, 1), Circuit().h(0).cnot(0, 1)]
    tasks = device.run(circuits, shots=10)
    assert isinstance(tasks, list)


@pytest.mark.parametrize(
    "available_time, expected",
    [
        (3600, "2024-01-01T01:00:00Z"),
        (1800, "2024-01-01T00:30:00Z"),
        (45, "2024-01-01T00:00:45Z"),
    ],
)
def test_availability_future_utc_datetime(available_time, expected):
    """Test calculating future utc datetime"""
    current_utc_datime = datetime.datetime(2024, 1, 1, 0, 0, 0)
    _, datetime_obj = _calculate_future_time(available_time, current_utc_datime)
    datetime_str = datetime_obj.strftime("%Y-%m-%dT%H:%M:%SZ")
    assert datetime_str == expected


def test_device_availability_window(braket_provider, mock_sv1):
    """Test BraketDeviceWrapper avaliable output identical"""
    with (
        patch("qbraid.runtime.aws.provider.AwsDevice") as mock_aws_device,
        patch("qbraid.runtime.aws.device.AwsDevice") as mock_aws_device_2,
    ):
        mock_device = mock_sv1
        mock_device.is_available = False
        mock_aws_device.return_value = mock_device
        mock_aws_device_2.return_value = mock_device
        device = braket_provider.get_device(SV1_ARN)
        _, is_available_time, datetime_obj = device.availability_window()
        assert len(is_available_time.split(":")) == 3
        assert isinstance(datetime_obj, datetime.datetime)


@patch("qbraid.runtime.aws.BraketProvider")
def test_device_is_available(mock_provider):
    """Test device availability function."""
    provider = mock_provider.return_value

    mock_device_0 = Mock()
    mock_device_0.availability_window.return_value = (True, 0, 0)
    mock_device_0._device.is_available = True

    mock_device_1 = Mock()
    mock_device_1.availability_window.return_value = (False, 0, 0)
    mock_device_1._device.is_available = False

    provider.get_devices.return_value = [mock_device_0, mock_device_1]

    devices = provider.get_devices()
    for device in devices:
        is_available_bool, _, _ = device.availability_window()
        assert device._device.is_available == is_available_bool


@patch("qbraid.runtime.aws.device.AwsDevice")
def test_device_transform_circuit_sv1(mock_aws_device, sv1_profile):
    """Test transform method for device with OpenQASM action type."""
    mock_aws_device.return_value = Mock()
    device = BraketDevice(sv1_profile)
    circuit = Circuit().h(0).cnot(0, 2)
    transformed_expected = Circuit().h(0).cnot(0, 1)
    transformed_circuit = device.transform(circuit)
    assert transformed_circuit == transformed_expected


@patch("qbraid.runtime.aws.device.AwsDevice")
def test_device_transform_raises_for_mismatch(mock_aws_device, braket_circuit):
    """Test raising exception for mismatched action type AHS and program type circuit."""
    mock_aws_device.return_value = Mock()
    profile = TargetProfile(
        simulator=True,
        num_qubits=34,
        program_spec=ProgramSpec(Circuit),
        provider_name="Amazon Braket",
        device_id=SV1_ARN,
        experiment_type=ExperimentType.ANALOG,
    )
    device = BraketDevice(profile)
    with pytest.raises(DeviceProgramTypeMismatchError):
        device.transform(braket_circuit)


@pytest.mark.skipif(pytket_not_installed, reason="pytket not installed")
@patch("qbraid.runtime.aws.device.AwsDevice")
def test_device_ionq_transform(mock_aws_device):
    """Test converting Amazon Braket circuit to use only IonQ supprted gates"""
    mock_aws_device.return_value = Mock()
    profile = TargetProfile(
        simulator=False,
        num_qubits=11,
        program_spec=ProgramSpec(Circuit),
        provider_name="IonQ",
        device_id="arn:aws:braket:us-east-1::device/qpu/ionq/Harmony",
        experiment_type=ExperimentType.GATE_MODEL,
    )
    device = BraketDevice(profile)

    toffoli_circuit = Circuit().ccnot(0, 1, 2)
    transformed_circuit = device.transform(toffoli_circuit)
    assert isinstance(transformed_circuit, Circuit)
    assert toffoli_circuit.depth == 1
    assert transformed_circuit.depth == 11
    assert circuits_allclose(transformed_circuit, toffoli_circuit)


@patch("qbraid.runtime.aws.device.AwsDevice")
def test_device_ionq_transform_hints_when_tket_edge_missing(mock_aws_device, caplog):
    """Without the pytket <-> braket edges, the IonQ transform skips with a logged hint.

    ``pytket-braket`` is no longer part of the ``braket`` extra, so this is the
    default experience for extra-only installs: the circuit must pass through
    unrebased, and the log must name the package that restores the transform.
    """
    mock_aws_device.return_value = Mock()
    profile = TargetProfile(
        simulator=False,
        num_qubits=11,
        program_spec=ProgramSpec(Circuit),
        provider_name="IonQ",
        device_id="arn:aws:braket:us-east-1::device/qpu/ionq/Harmony",
        experiment_type=ExperimentType.GATE_MODEL,
    )
    device = BraketDevice(profile)
    # one unrelated edge: an empty conversions list falls back to the default graph
    edgeless = ConversionGraph(conversions=[Conversion("qasm2", "qasm3", lambda p: p)])
    device.update_scheme(conversion_graph=edgeless)

    toffoli_circuit = Circuit().ccnot(0, 1, 2)
    with caplog.at_level(logging.INFO):
        transformed_circuit = device.transform(toffoli_circuit)

    assert "pytket-braket" in caplog.text
    assert transformed_circuit.depth == 1  # untouched: no rebase happened


@pytest.mark.skipif(pytket_not_installed, reason="pytket not installed")
@patch("qbraid.runtime.aws.device.AwsDevice")
def test_device_ionq_transform_non_contiguous_qubits(mock_aws_device):
    """Test transform method for IonQ device for circuit with non-contiguous qubit indices."""
    mock_aws_device.return_value = Mock()
    profile = TargetProfile(
        simulator=False,
        num_qubits=25,
        program_spec=ProgramSpec(Circuit),
        provider_name="IonQ",
        device_id="arn:aws:braket:us-east-1::device/qpu/ionq/Aria-1",
        experiment_type=ExperimentType.GATE_MODEL,
    )
    device = BraketDevice(profile)

    circuit = Circuit().x(0).y(2)
    transformed_circuit = device.transform(circuit)
    expected_circuit = Circuit().x(0).y(2).measure(0).measure(1).measure(2)
    assert isinstance(transformed_circuit, Circuit)
    assert transformed_circuit == expected_circuit


def _qpu_device(provider_name: str, supported_operations=None) -> BraketDevice:
    """A Braket QPU device whose profile lists ``supported_operations``, if any."""
    extra = {} if supported_operations is None else {"supported_operations": supported_operations}
    with patch("qbraid.runtime.aws.device.AwsDevice"):
        profile = TargetProfile(
            simulator=False,
            num_qubits=108,
            program_spec=ProgramSpec(Circuit),
            provider_name=provider_name,
            device_id="arn:aws:braket:us-west-1::device/qpu/rigetti/Cepheus-1-108Q",
            experiment_type=ExperimentType.GATE_MODEL,
            **extra,
        )
        return BraketDevice(profile)


def test_device_transform_rewrites_gates_the_device_does_not_list():
    """Gates missing from the device's supportedOperations are rewritten before submission."""
    device = _qpu_device("Rigetti", ["cz", "rx", "rz", "h", "cnot", "t", "ti"])
    circuit = Circuit().gphase(0.2).h(0).v(1).ccnot(0, 1, 2).measure([0, 1, 2])

    transformed = device.transform(circuit)

    names = {instr.operator.name.lower() for instr in transformed.instructions}
    assert names <= {"h", "rx", "cnot", "t", "ti", "measure"}
    assert circuits_allclose(
        Circuit().add(transformed.instructions[:-3]), Circuit().h(0).v(1).ccnot(0, 1, 2)
    )


def test_device_transform_without_capabilities_leaves_gates():
    """A device whose profile lists no supported operations keeps the circuit's gates."""
    device = _qpu_device("Rigetti")
    circuit = Circuit().h(0).v(1)
    assert device.transform(circuit) == circuit


FEEDFORWARD_QASM3 = """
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

QASM3_SPEC = ProgramSpec(str, alias="qasm3")


def test_device_transpile_rejects_feedforward_the_device_does_not_list():
    """A device without ``if`` rejects feed-forward before any conversion is attempted."""
    device = _qpu_device("Rigetti", ["h", "x", "cnot"])
    with patch.object(QuantumDevice, "transpile") as base_transpile:
        with pytest.raises(ProgramValidationError, match="does not support classical feed-forward"):
            device.transpile(FEEDFORWARD_QASM3, QASM3_SPEC)
    base_transpile.assert_not_called()


@pytest.mark.parametrize(
    "supported_operations",
    [["h", "x", "cnot", "if"], None],
    ids=["lists-if", "unknown-capabilities"],
)
def test_device_transpile_passes_feedforward_through(supported_operations):
    """Feed-forward reaches the conversion step when the device lists ``if`` or its
    capabilities are unknown."""
    device = _qpu_device("IQM", supported_operations)
    with patch.object(QuantumDevice, "transpile", return_value="converted") as base_transpile:
        assert device.transpile(FEEDFORWARD_QASM3, QASM3_SPEC) == "converted"
    base_transpile.assert_called_once_with(FEEDFORWARD_QASM3, QASM3_SPEC)


@pytest.mark.parametrize(
    "qasm",
    [
        'OPENQASM 3.0;\ninclude "stdgates.inc";\nqubit[2] q;\nint n = 1;\n'
        "if (n == 1) { cx q[0], q[1]; }\n",
        'OPENQASM 3.0;\ninclude "stdgates.inc";\nqubit[2] q;\nbit[1] c = "1";\n'
        "if (c[0]) { x q[1]; }\nc[0] = measure q[0];\n",
        "OPENQASM 3.0;\nqubit[1] q;\nnot_a_gate q[0];\n",
        "OPENQASM 3.0;\nqubit[1] q;\nh q[0]\n",
        'OPENQASM 3.0;\ninclude "stdgates.inc";\nqubit[1] q;\nbit c;\nif (c) { x q[0]; }\n',
    ],
    ids=[
        "static-branch",
        "constant-bit-branch",
        "unparsable",
        "syntax-error",
        "unroll-fails-unmeasured",
    ],
)
def test_device_transpile_feedforward_check_leaves_other_programs(qasm):
    """Static branches, branches on a bit that is never measured, and programs pyqasm
    cannot read or unroll are left to the conversion step."""
    device = _qpu_device("Rigetti", ["h", "cnot"])
    with patch.object(QuantumDevice, "transpile", return_value="converted"):
        assert device.transpile(qasm, QASM3_SPEC) == "converted"


def test_device_transpile_rejects_feedforward_on_single_bit():
    """``if (c)`` on a single bit fails pyqasm's unroll, and the device still rejects it."""
    qasm = (
        'OPENQASM 3.0;\ninclude "stdgates.inc";\nqubit[2] q;\nbit c;\nh q[0];\n'
        "c = measure q[0];\nif (c) { x q[1]; }\n"
    )
    device = _qpu_device("Rigetti", ["h", "x", "cnot"])
    with pytest.raises(ProgramValidationError, match="does not support classical feed-forward"):
        device.transpile(qasm, QASM3_SPEC)


def test_device_transpile_skips_unroll_without_a_branch():
    """A program with no ``if`` or ``switch`` is not unrolled by the feed-forward check."""
    device = _qpu_device("Rigetti", ["h", "cnot"])
    qasm = 'OPENQASM 3.0;\ninclude "stdgates.inc";\nqubit[2] q;\nh q[0];\ncx q[0], q[1];\n'
    with (
        patch.object(QasmModule, "unroll") as unroll,
        patch.object(QuantumDevice, "transpile", return_value="converted"),
    ):
        assert device.transpile(qasm, QASM3_SPEC) == "converted"
    unroll.assert_not_called()


IQM_FEEDFORWARD_QASM3 = """OPENQASM 3.0;
#pragma braket verbatim
box {
  prx(1.5707963, 0) $0;
  measure_ff(0) $0;
  cc_prx(3.1415926, 0, 0) $1;
}
"""


@pytest.mark.parametrize("batch", [False, True])
def test_device_run_experimental_submits_openqasm_as_written(batch):
    """With experimental capabilities, OpenQASM 3 is submitted without converting to a Circuit."""
    device = _qpu_device("IQM")
    device._device.run_batch.return_value.tasks = [MagicMock(id="arn:task")]
    run_input = [IQM_FEEDFORWARD_QASM3] if batch else IQM_FEEDFORWARD_QASM3

    with patch.object(QuantumDevice, "apply_runtime_profile") as apply_runtime_profile:
        result = device.run(run_input, shots=100, experimental_capabilities="ALL")

    apply_runtime_profile.assert_not_called()
    (submitted,) = device._device.run_batch.call_args.args[0]
    assert submitted == OpenQasmProgram(source=IQM_FEEDFORWARD_QASM3)
    assert device._device.run_batch.call_args.kwargs["experimental_capabilities"] == "ALL"
    assert isinstance(result, list) is batch


def test_device_run_experimental_skips_the_feedforward_check():
    """With experimental capabilities, a generic ``if`` reaches Braket unconverted; without
    them, a device that does not list ``if`` rejects it."""
    device = _qpu_device("IQM", ["h", "x", "cnot"])
    device._device.run_batch.return_value.tasks = [MagicMock(id="arn:task")]

    device.run(FEEDFORWARD_QASM3, shots=100, experimental_capabilities="ALL")
    (submitted,) = device._device.run_batch.call_args.args[0]
    assert "if (c[0]) {" in submitted.source

    with pytest.raises(ProgramValidationError, match="does not support classical feed-forward"):
        device.run(FEEDFORWARD_QASM3, shots=100)


QISKIT_FEEDFORWARD_QASM3 = """OPENQASM 3.0;
include "stdgates.inc";
bit[2] c;
qubit[2] q;
h q[0];
c[0] = measure q[0];
if (c[0]) {
  cx q[0], q[1];
}
c[1] = measure q[1];
"""


def test_device_run_experimental_rewrites_stdgates_programs_for_braket():
    """Braket rejects ``include``, so a program written against ``stdgates.inc``, as Qiskit
    exports, is submitted without it and with Braket's gate names."""
    device = _qpu_device("IQM")
    device._device.run_batch.return_value.tasks = [MagicMock(id="arn:task")]

    device.run(QISKIT_FEEDFORWARD_QASM3, shots=100, experimental_capabilities="ALL")

    (submitted,) = device._device.run_batch.call_args.args[0]
    assert "include" not in submitted.source
    assert "cnot q[0], q[1];" in submitted.source
    assert "if (c[0]) {" in submitted.source


def test_device_run_experimental_keeps_verbatim_box_when_rewriting():
    """A ``stdgates.inc`` program with a verbatim box keeps the box and IQM's native
    instructions. The pragma loses its ``#``, which Braket accepts."""
    device = _qpu_device("IQM")
    device._device.run_batch.return_value.tasks = [MagicMock(id="arn:task")]
    program = IQM_FEEDFORWARD_QASM3.replace(
        "OPENQASM 3.0;\n", 'OPENQASM 3.0;\ninclude "stdgates.inc";\n'
    )

    device.run(program, shots=100, experimental_capabilities="ALL")

    (submitted,) = device._device.run_batch.call_args.args[0]
    assert "include" not in submitted.source
    assert "pragma braket verbatim" in submitted.source
    for instruction in (
        "prx(1.5707963, 0) $0;",
        "measure_ff(0) $0;",
        "cc_prx(3.1415926, 0, 0) $1;",
    ):
        assert instruction in submitted.source


@pytest.mark.parametrize(
    "body, missing",
    [
        ("crz(0.3) q[0], q[1];\nch q[0], q[1];", "ch, crz"),
        ("for int i in [0:1] { cx q[0], q[1]; }", "cx"),
        ("gate g a, b { cx a, b; }\ng q[0], q[1];", "cx"),
        ("box { sx q[0]; }", "sx"),
    ],
)
def test_device_run_experimental_rejects_gates_braket_does_not_recognise(body, missing):
    """A stdgates gate left after the rewrite, with no Braket equivalent or nested where
    it is not renamed, fails before submission instead of being rejected by Braket."""
    device = _qpu_device("IQM")
    program = f'OPENQASM 3.0;\ninclude "stdgates.inc";\nqubit[2] q;\n{body}\n'

    with pytest.raises(ProgramValidationError, match=f"does not recognise the gates {missing} "):
        device.run(program, shots=100, experimental_capabilities="ALL")
    device._device.run_batch.assert_not_called()


def test_device_run_experimental_allows_a_gate_the_program_defines():
    """A program may define its own gate with a stdgates name in Braket's gates."""
    device = _qpu_device("IQM")
    device._device.run_batch.return_value.tasks = [MagicMock(id="arn:task")]
    program = (
        'OPENQASM 3.0;\ninclude "stdgates.inc";\nqubit[2] q;\n'
        "gate ch a, b { h b; cz a, b; h b; }\nch q[0], q[1];\n"
    )

    device.run(program, shots=100, experimental_capabilities="ALL")

    (submitted,) = device._device.run_batch.call_args.args[0]
    assert "ch q[0], q[1];" in submitted.source


def test_device_run_experimental_rewrites_qiskit_circuit_export():
    """A Qiskit feed-forward circuit exported to OpenQASM 3 reaches Braket without the include."""
    qiskit = pytest.importorskip("qiskit")
    qasm3 = pytest.importorskip("qiskit.qasm3")

    circuit = qiskit.QuantumCircuit(2, 2)
    circuit.h(0)
    circuit.measure(0, 0)
    with circuit.if_test((circuit.clbits[0], 1)):
        circuit.x(1)
    circuit.measure(1, 1)

    device = _qpu_device("IQM")
    device._device.run_batch.return_value.tasks = [MagicMock(id="arn:task")]
    device.run(qasm3.dumps(circuit), shots=100, experimental_capabilities="ALL")

    (submitted,) = device._device.run_batch.call_args.args[0]
    assert "include" not in submitted.source
    assert "x q[1];" in submitted.source


@pytest.mark.parametrize(
    "run_input, kwargs",
    [
        (IQM_FEEDFORWARD_QASM3, {}),
        ("OPENQASM 2.0;\nqreg q[1];\n", {"experimental_capabilities": "ALL"}),
        (Circuit().h(0), {"experimental_capabilities": "ALL"}),
    ],
)
def test_device_run_converts_without_experimental_openqasm3(run_input, kwargs):
    """Anything else goes through the usual transpile and transform before submission."""
    device = _qpu_device("IQM")

    with (
        patch.object(QuantumDevice, "apply_runtime_profile", return_value=Circuit()) as apply,
        patch.object(BraketDevice, "submit") as submit,
    ):
        device.run(run_input, shots=100, **kwargs)

    apply.assert_called_once_with(run_input)
    assert submit.call_args.args[0] == Circuit()


@pytest.mark.parametrize("value", ["NONE", None, ""])
def test_device_run_experimental_disabled_converts(value):
    """``"NONE"``, which the Braket SDK rejects, and falsy values run without the flag."""
    device = _qpu_device("IQM")

    with (
        patch.object(QuantumDevice, "apply_runtime_profile", return_value=Circuit()) as apply,
        patch.object(BraketDevice, "submit") as submit,
    ):
        device.run("OPENQASM 3.0;\nqubit[1] q;\n", shots=100, experimental_capabilities=value)

    apply.assert_called_once()
    assert "experimental_capabilities" not in submit.call_args.kwargs


@pytest.mark.parametrize("value", ["all", True, "MEASURE_FF"])
@pytest.mark.parametrize("method", ["run", "submit"])
def test_device_experimental_invalid_value_raises_before_submission(value, method):
    """Values other than ``"ALL"`` and ``"NONE"`` fail before any task is created."""
    device = _qpu_device("IQM")
    run_input = (
        IQM_FEEDFORWARD_QASM3 if method == "run" else OpenQasmProgram(source=IQM_FEEDFORWARD_QASM3)
    )

    with pytest.raises(ValueError, match="Invalid experimental_capabilities"):
        getattr(device, method)(run_input, shots=100, experimental_capabilities=value)

    device._device.run_batch.assert_not_called()


@patch("qbraid.runtime.aws.BraketProvider")
def test_device_submit_task_with_tags(mock_provider):
    """Test getting tagged quantum tasks."""
    provider = mock_provider.return_value
    provider.REGIONS = ["us-east-1", "us-west-1"]
    provider._get_default_region.return_value = "us-east-1"
    alt_regions = ["us-west-1"]

    mock_device = Mock()
    provider.get_device.return_value = mock_device

    mock_task_1 = Mock()
    mock_task_1.id = "task1"

    mock_task_2 = Mock()
    mock_task_2.id = "task2"

    circuit = Circuit().h(0).cnot(0, 1)
    mock_device.run.side_effect = [mock_task_1, mock_task_2]

    key, value1, value2 = "abc123", "val1", "val2"
    mock_task_1.tags = {key: value1}
    mock_task_2.tags = {key: value2}
    provider.get_tasks_by_tag.side_effect = [
        [mock_task_1.id, mock_task_2.id],
        [mock_task_1.id],
        [],
    ]

    task1 = mock_device.run(circuit, shots=2, tags={key: value1})
    task2 = mock_device.run(circuit, shots=2, tags={key: value2})

    assert set([task1.id, task2.id]) == set(provider.get_tasks_by_tag(key))
    assert len(provider.get_tasks_by_tag(key, values=[value1], region_names=["us-east-1"])) == 1
    assert len(provider.get_tasks_by_tag(key, region_names=alt_regions)) == 0


@pytest.mark.parametrize("method", ["run", "submit"])
@pytest.mark.parametrize("batch", [False, True], ids=["single", "batch"])
@pytest.mark.parametrize(
    "tag_case",
    [
        (None, {"project": "benchmarks", "environment": "dev"}),
        ({}, {"project": "benchmarks", "environment": "dev"}),
        (
            {"environment": "prod", "run": "trial-1"},
            {"project": "benchmarks", "environment": "prod", "run": "trial-1"},
        ),
    ],
)
@patch("qbraid.runtime.aws.device.AwsDevice")
def test_device_submission_with_default_tags(
    mock_aws_device: MagicMock,
    sv1_profile: TargetProfile,
    tag_case: tuple[dict[str, str] | None, dict[str, str]],
    batch: bool,
    method: str,
) -> None:
    """Configured tags reach AWS through run and submit, with per-call overrides."""
    call_tags, expected_tags = tag_case
    device = BraketDevice(sv1_profile)
    default_tags = {"project": "benchmarks", "environment": "dev"}
    device.set_options(tags=default_tags, transpile=False, transform=False, validate=False)
    circuits = [Circuit().h(0), Circuit().x(0)] if batch else [Circuit().h(0)]
    tasks = [
        Mock(
            id="arn:aws:braket:us-east-1:123456789012:quantum-task/"
            f"00000000-0000-0000-0000-{index:012d}"
        )
        for index in range(len(circuits))
    ]
    mock_aws_device.return_value.run_batch.return_value.tasks = tasks

    result = getattr(device, method)(circuits if batch else circuits[0], shots=100, tags=call_tags)

    mock_aws_device.return_value.run_batch.assert_called_once_with(
        circuits, shots=100, tags=expected_tags
    )
    jobs = result if batch else [result]
    assert [job.id for job in jobs] == [task.id for task in tasks]
    assert default_tags == {"project": "benchmarks", "environment": "dev"}
    assert device._options["tags"] == default_tags
    assert device._options["tags"] is not default_tags
    if call_tags:
        assert call_tags == {"environment": "prod", "run": "trial-1"}

    # Per-call overrides must not become defaults for later submissions.
    device.submit(circuits, shots=100)
    assert mock_aws_device.return_value.run_batch.call_args.kwargs["tags"] == default_tags


@pytest.mark.parametrize("batch", [False, True], ids=["single", "batch"])
@patch("qbraid.runtime.aws.device.AwsDevice")
def test_device_default_tags_preserve_partial_measurements(
    mock_aws_device: MagicMock, sv1_profile: TargetProfile, batch: bool
) -> None:
    """Each partial-measurement task gets merged tags and its own measured qubits."""
    device = BraketDevice(sv1_profile)
    default_tags = {"project": "benchmarks"}
    call_tags = {"run": "trial-1", "partial_measurement_qubits": "stale"}
    device.set_options(tags=default_tags)
    circuits = [Circuit().h(0).cnot(0, 1) for _ in range(2 if batch else 1)]
    for index, circuit in enumerate(circuits):
        circuit.partial_measurement_qubits = [index]
    mock_aws_device.return_value.run.return_value.id = (
        "arn:aws:braket:us-east-1:123456789012:quantum-task/00000000-0000-0000-0000-000000000001"
    )

    device.submit(circuits if batch else circuits[0], shots=100, tags=call_tags)

    mock_aws_device.return_value.run_batch.assert_not_called()
    calls = mock_aws_device.return_value.run.call_args_list
    assert len(calls) == len(circuits)
    for index, submission in enumerate(calls):
        assert submission.args == (circuits[index],)
        assert submission.kwargs == {
            "shots": 100,
            "tags": {
                "project": "benchmarks",
                "run": "trial-1",
                "partial_measurement_qubits": str(index),
            },
        }
    assert default_tags == {"project": "benchmarks"}
    assert call_tags == {"run": "trial-1", "partial_measurement_qubits": "stale"}


@pytest.mark.parametrize("cleared_tags", [None, {}])
@patch("qbraid.runtime.aws.device.AwsDevice")
def test_device_default_tags_can_be_cleared(
    mock_aws_device: MagicMock,
    sv1_profile: TargetProfile,
    cleared_tags: dict[str, str] | None,
) -> None:
    """Clearing defaults removes tags from subsequent AWS submissions."""
    device = BraketDevice(sv1_profile)
    mock_aws_device.return_value.run_batch.return_value.tasks = [
        Mock(
            id="arn:aws:braket:us-east-1:123456789012:quantum-task/"
            "00000000-0000-0000-0000-000000000001"
        )
    ]
    device.set_options(tags={"project": "benchmarks"})
    device.set_options(tags=cleared_tags)

    device.submit(Circuit().h(0), shots=100)

    assert mock_aws_device.return_value.run_batch.call_args.kwargs["tags"] == cleared_tags
    assert device._options["tags"] == cleared_tags


@pytest.mark.parametrize("invalid_tags", ["project", ["project"], {1: "value"}, {"key": 1}])
@patch("qbraid.runtime.aws.device.AwsDevice")
def test_device_default_tags_reject_invalid_types(
    mock_aws_device: MagicMock, sv1_profile: TargetProfile, invalid_tags: object
) -> None:
    """Default tags must be None or a dictionary of string keys and values."""
    device = BraketDevice(sv1_profile)
    with pytest.raises(ValueError, match="tags"):
        device.set_options(tags=invalid_tags)
    mock_aws_device.return_value.run.assert_not_called()
    mock_aws_device.return_value.run_batch.assert_not_called()


@patch("qbraid.runtime.aws.device.AwsDevice")
def test_device_submit_with_partial_measurement_tags(mock_aws_device, sv1_profile):
    """Test that partial measurement qubits are properly tagged during submission."""
    # Mock the AWS device and its run_batch method
    mock_device_instance = MagicMock()
    mock_aws_device.return_value = mock_device_instance

    # Create a mock batch result
    mock_task = MagicMock()
    mock_task.id = "test_task_id"
    mock_device_instance.run.return_value = mock_task

    device = BraketDevice(sv1_profile)

    # Create a circuit with partial measurement qubits attribute
    circuit = Circuit().h(0).cnot(0, 1)
    circuit.partial_measurement_qubits = [0, 2]

    # Submit the circuit
    result = device.submit(circuit, shots=100)

    # Verify that run_batch was called with the correct tags
    expected_tags = {"partial_measurement_qubits": "0/2"}
    mock_device_instance.run.assert_called_once_with(circuit, tags=expected_tags, shots=100)

    # Verify the returned task
    assert isinstance(result, BraketQuantumTask)
    assert result.id == "test_task_id"


@patch("qbraid.runtime.aws.device.AwsDevice")
def test_device_submit_without_partial_measurement_tags(mock_aws_device, sv1_profile):
    """Test submission without partial measurement qubits."""
    # Mock the AWS device and its run_batch method
    mock_device_instance = MagicMock()
    mock_aws_device.return_value = mock_device_instance

    # Create a mock batch result
    mock_task = MagicMock()
    mock_task.id = "test_task_id"
    mock_batch_result = MagicMock()
    mock_batch_result.tasks = [mock_task]
    mock_device_instance.run_batch.return_value = mock_batch_result

    device = BraketDevice(sv1_profile)

    circuit = Circuit().h(0).cnot(0, 1)
    result = device.submit(circuit, shots=100)

    # Verify that run_batch was called with empty tags
    mock_device_instance.run_batch.assert_called_once_with([circuit], tags=None, shots=100)

    # Verify the returned task
    assert isinstance(result, BraketQuantumTask)
    assert result.id == "test_task_id"


@patch("qbraid.runtime.aws.device.AwsDevice")
def test_device_submit_batch_with_partial_measurements(mock_aws_device, sv1_profile):
    """Test batch submission with partial measurement tags."""
    # Mock the AWS device and its run_batch method
    mock_device_instance = MagicMock()
    mock_aws_device.return_value = mock_device_instance

    # Create mock batch results
    mock_task = MagicMock()
    mock_task.id = "test_task_id"
    mock_device_instance.run.return_value = mock_task

    device = BraketDevice(sv1_profile)

    # Create circuits with partial measurement qubits
    circuit1 = Circuit().h(0).cnot(0, 1)
    circuit1.partial_measurement_qubits = [0]
    circuit2 = Circuit().h(1).cnot(1, 2)
    circuit2.partial_measurement_qubits = [1, 2]
    results = device.submit([circuit1, circuit2], shots=100)

    # Verify the tags
    expected_tags1 = {"partial_measurement_qubits": "0"}
    expected_tags2 = {"partial_measurement_qubits": "1/2"}
    assert mock_device_instance.run.call_args_list[0][1]["tags"] == expected_tags1
    assert mock_device_instance.run.call_args_list[1][1]["tags"] == expected_tags2

    # Verify the returned tasks
    assert isinstance(results, list)
    assert len(results) == 2
    assert results[0].id == "test_task_id"
    assert results[1].id == "test_task_id"


@patch("qbraid.runtime.aws.job.BraketQuantumTask._get_partial_measurement_qubits_from_tags")
@patch("qbraid.runtime.aws.job.AwsQuantumTask")
def test_job_load_completed(mock_aws_quantum_task, mock_partial_measurements):
    """Test is terminal state method for BraketQuantumTask."""
    mock_partial_measurements.return_value = []
    circuit = Circuit().h(0).cnot(0, 1)
    mock_device = LocalSimulator()
    mock_job = mock_device.run(circuit, shots=10)
    mock_job.metadata = lambda: {
        "status": mock_job.state(),
        "quantumTaskArn": mock_job.id,
        "deviceArn": mock_device.name,
    }
    mock_aws_quantum_task.return_value = mock_job
    job = BraketQuantumTask(mock_job.id)
    assert job.metadata()["job_id"] == mock_job.id
    assert job.is_terminal_state()
    res = job.result()
    data: GateModelResultData = res.data
    assert data.measurements is not None


def test_job_status_rejects_unknown_state():
    """Test that an unrecognized Braket task state raises a clear error."""
    task = Mock()
    task.state.return_value = "PAUSED"
    job = BraketQuantumTask("task_arn", task)

    with pytest.raises(
        ValueError,
        match=(
            "Unknown AWS task status 'PAUSED'. Expected one of: "
            "CREATED, QUEUED, RUNNING, CANCELLING, CANCELLED, COMPLETED, FAILED"
        ),
    ):
        job.status()

    assert "status" not in job._cache_metadata


@pytest.mark.parametrize("position,expected", [(10, 10), (">2000", 2000)])
@patch("qbraid.runtime.aws.job.AwsQuantumTask")
def test_job_queue_position(mock_aws_quantum_task, position, expected):
    """Test getting queue_depth BraketDevice"""
    mock_queue_position_return = MagicMock()
    mock_queue_position_return.queue_position = position
    mock_aws_quantum_task.return_value.queue_position.return_value = mock_queue_position_return
    job = BraketQuantumTask("job_id")
    assert job.queue_position() == expected


@patch("qbraid.runtime.aws.job.AwsQuantumTask")
def test_job_queue_position_raises_version_error(mock_aws_quantum_task):
    """Test handling of AttributeError leads to raising AmazonBraketVersionError."""
    mock_aws_quantum_task.return_value.queue_position.side_effect = AttributeError
    job = BraketQuantumTask("job_id")
    with pytest.raises(AmazonBraketVersionError) as excinfo:
        job.queue_position()
    assert "Queue visibility is only available for amazon-braket-sdk>=1.56.0" in str(excinfo.value)


def test_job_raise_for_cancel_terminal():
    """Test raising an error when trying to cancel a completed/failed job."""
    with patch("qbraid.runtime.job.QuantumJob.is_terminal_state", return_value=True):
        job = BraketQuantumTask(SV1_ARN, task=Mock())
        with pytest.raises(JobStateError):
            job.cancel()


def test_result_measurements():
    """Test measurements method of BraketGateModelResultBuilder class."""
    mock_measurements = np.array([[0, 1, 1], [1, 0, 1]])
    mock_result = MagicMock()
    mock_result.measurements = mock_measurements
    result = BraketGateModelResultBuilder(mock_result)
    expected_output = np.array([[1, 1, 0], [1, 0, 1]])
    np.testing.assert_array_equal(result.measurements(), expected_output)


def test_result_get_counts():
    """Test get_counts method of BraketGateModelResultBuilder class."""
    mock_measurement_counts = {(0, 1, 1): 10, (1, 0, 1): 5}
    mock_result = MagicMock()
    mock_result.measurement_counts = mock_measurement_counts
    result = BraketGateModelResultBuilder(mock_result)
    expected_output = {"110": 10, "101": 5}
    assert result.get_counts() == expected_output


def test_result_measurements_with_partial_measurements():
    """Test measurements method with partial measurement qubits."""
    mock_measurements = np.array([[0, 1, 1, 0], [1, 0, 1, 1]])
    mock_result = MagicMock()
    mock_result.measurements = mock_measurements

    # Test with partial measurement qubits [0, 2] (first and third qubits)
    partial_measurement_qubits = [0, 2]
    result = BraketGateModelResultBuilder(mock_result, partial_measurement_qubits)

    # Should return only measurements for qubits 0 and 2, with reversed order
    expected_output = np.array([[1, 0], [1, 1]])  # Reversed: [[0, 1], [1, 1]]
    np.testing.assert_array_equal(result.measurements(), expected_output)


def test_result_get_counts_with_partial_measurements():
    """Test get_counts method with partial measurement qubits."""
    mock_measurement_counts = {"0110": 10, "1011": 5, "0111": 3}
    mock_result = MagicMock()
    mock_result.measurement_counts = mock_measurement_counts

    # Test with partial measurement qubits [0, 2] (first and third qubits)
    partial_measurement_qubits = [0, 2]
    result = BraketGateModelResultBuilder(mock_result, partial_measurement_qubits)

    # Should marginalize to qubits 0 and 2: "01": 10+3=13, "11": 5, then reverse
    expected_output = {"10": 13, "11": 5}
    assert result.get_counts() == expected_output


def test_result_builder_initialization_with_partial_measurements():
    """Test BraketGateModelResultBuilder initialization with partial measurements."""
    mock_result = MagicMock()
    partial_measurement_qubits = [0, 2, 3]

    result_builder = BraketGateModelResultBuilder(mock_result, partial_measurement_qubits)

    assert result_builder._result == mock_result
    assert result_builder.partial_measurement_qubits == partial_measurement_qubits


def test_result_builder_initialization_without_partial_measurements():
    """Test BraketGateModelResultBuilder initialization without partial measurements."""
    mock_result = MagicMock()

    result_builder = BraketGateModelResultBuilder(mock_result)

    assert result_builder._result == mock_result
    assert result_builder.partial_measurement_qubits is None


def test_get_default_region_error():
    """Test getting default region when an exception is raised."""
    with patch("qbraid.runtime.aws.provider.Session") as mock_boto_session:
        mock_boto_session.side_effect = Exception
        mock_boto_session.region_name.return_value = "not us-east-1"
        assert BraketProvider()._get_default_region() == "us-east-1"


def test_get_s3_default_bucket():
    """Test getting default S3 bucket."""
    with patch("qbraid.runtime.aws.provider.AwsSession") as mock_aws_session:
        mock_instance = mock_aws_session.return_value
        mock_instance.default_bucket.return_value = "default bucket"
        assert BraketProvider()._get_s3_default_bucket() == "default bucket"

        mock_instance.default_bucket.side_effect = Exception
        assert BraketProvider()._get_s3_default_bucket() == "amazon-braket-qbraid-jobs"


def test_get_quantum_task_cost():
    """Test getting quantum task cost."""
    task_mock = Mock()
    task_mock.arn = "fake_arn"
    task_mock.state.return_value = "COMPLETED"
    job = BraketQuantumTask("task_arn", task_mock)
    with patch("qbraid.runtime.aws.job.get_quantum_task_cost", return_value=0.1):
        assert job.get_cost() == 0.1


def test_built_runtime_profile_fail():
    """Test building a runtime profile with invalid device."""

    class FakeSession:
        """Fake Session for testing."""

        def __init__(self):
            self.region = "us-east-1"

        def get_device(self, arn):  # pylint: disable=unused-argument
            """Fake get_device method."""
            return {
                "deviceType": "SIMULATOR",
                "providerName": "Amazon Braket",
                "deviceCapabilities": "{}",
            }

    class FakeDevice:
        """Fake AWS Device for testing."""

        def __init__(self, arn, aws_session=None):
            self.arn = arn
            self.aws_session = aws_session or FakeSession()
            self.status = "ONLINE"
            self.properties = TestProperties()
            self.is_available = True

        @staticmethod
        def get_device_region(arn):  # pylint: disable=unused-argument
            """Fake get_device_region method."""
            return "us-east-1"

    provider = BraketProvider(
        aws_access_key_id="aws_access_key_id",
        aws_secret_access_key="aws_secret_access_key",
    )

    device = FakeDevice(arn=SV1_ARN, aws_session=FakeSession())
    with pytest.raises(QbraidError):
        assert provider._build_runtime_profile(device=device)


def test_braket_result_error():
    """Test Braket result decoding error."""
    task = MockTask("task1")
    braket_task = BraketQuantumTask("task1", task)
    with pytest.raises(ValueError):
        braket_task.result()


def test_braket_job_cancel():
    """Test Braket job cancel method."""
    task = MockTask("task2")
    braket_task = BraketQuantumTask("task2", task)
    assert braket_task.cancel() is None


@patch("boto3.client")
def test_get_partial_measurement_qubits_from_tags_with_partial_measurements(mock_boto_client):
    """Test retrieving partial measurement qubits from tags when they exist."""
    # Mock the Braket client response
    mock_client = MagicMock()
    mock_boto_client.return_value = mock_client
    mock_client.get_quantum_task.return_value = {"tags": {"partial_measurement_qubits": "0/2/3"}}

    task = MockTask("task1")
    braket_task = BraketQuantumTask("task1", task)

    # All measured qubits in the order they appear in results
    all_measurement_qubits = [0, 1, 2, 3, 4]

    result = braket_task._get_partial_measurement_qubits_from_tags(all_measurement_qubits)

    # Should return indices [0, 2, 3] in the all_measurement_qubits list
    expected_indices = [0, 2, 3]  # positions of qubits 0, 2, 3 in the list
    assert result == expected_indices

    # Verify the client was called correctly
    mock_client.get_quantum_task.assert_called_once_with(quantumTaskArn="task1")


@patch("boto3.client")
def test_get_partial_measurement_qubits_from_tags_without_partial_measurements(mock_boto_client):
    """Test retrieving partial measurement qubits from tags when they don't exist."""
    # Mock the Braket client response without partial measurement tags
    mock_client = MagicMock()
    mock_boto_client.return_value = mock_client
    mock_client.get_quantum_task.return_value = {"tags": {"other_tag": "some_value"}}

    task = MockTask("task1")
    braket_task = BraketQuantumTask("task1", task)

    all_measurement_qubits = [0, 1, 2]

    result = braket_task._get_partial_measurement_qubits_from_tags(all_measurement_qubits)

    # Should return None when no partial measurement tags exist
    assert result is None

    mock_client.get_quantum_task.assert_called_once_with(quantumTaskArn="task1")


@patch("boto3.client")
def test_get_partial_measurement_qubits_from_tags_mismatch_returns_none(mock_boto_client, caplog):
    """If the tag's qubits are not all present in the result's measured qubits, the method
    must log a warning and return ``None`` instead of crashing with ``ValueError``. This
    degraded-but-inspectable path lets users still load results from tasks whose submitted
    QASM dropped measurements upstream (e.g. the multi-register collision bug in
    ``pad_measurements``)."""
    mock_client = MagicMock()
    mock_boto_client.return_value = mock_client
    mock_client.get_quantum_task.return_value = {
        "tags": {"partial_measurement_qubits": "0/1/2/3/4/5/6/7/8/9"}
    }

    task = MockTask("task1")
    braket_task = BraketQuantumTask("task1", task)

    # Mimics the corrupted task the bug was reported on: tag says 0..9 are partial,
    # but Braket's ``measured_qubits`` only contains the qubits that survived submission.
    all_measurement_qubits = [6, 7, 8, 9, 10, 11, 12, 13, 14, 15]

    with caplog.at_level(logging.WARNING, logger="qbraid"):
        result = braket_task._get_partial_measurement_qubits_from_tags(all_measurement_qubits)

    assert result is None
    assert any("partial measurement" in record.message.lower() for record in caplog.records)


@pytest.mark.parametrize(
    "tag_value",
    ["", "/", "//"],
    ids=["empty_string", "single_separator", "double_separator"],
)
@patch("boto3.client")
def test_get_partial_measurement_qubits_from_tags_empty_tag_returns_none(
    mock_boto_client, tag_value
):
    """An empty or separator-only ``partial_measurement_qubits`` tag must be treated as
    absent rather than crashing with ``ValueError`` from ``int("")``."""
    mock_client = MagicMock()
    mock_boto_client.return_value = mock_client
    mock_client.get_quantum_task.return_value = {"tags": {"partial_measurement_qubits": tag_value}}

    task = MockTask("task1")
    braket_task = BraketQuantumTask("task1", task)

    result = braket_task._get_partial_measurement_qubits_from_tags([0, 1, 2])

    assert result is None


@patch("boto3.client")
def test_get_partial_measurement_qubits_from_tags_complex_mapping(mock_boto_client):
    """Test partial measurement qubit mapping with non-contiguous qubits."""
    # Mock the Braket client response
    mock_client = MagicMock()
    mock_boto_client.return_value = mock_client
    mock_client.get_quantum_task.return_value = {"tags": {"partial_measurement_qubits": "1/3"}}

    task = MockTask("task1")
    braket_task = BraketQuantumTask("task1", task)

    # Measured qubits in a different order than circuit qubits
    all_measurement_qubits = [3, 1, 0, 2]  # qubits measured in this order

    result = braket_task._get_partial_measurement_qubits_from_tags(all_measurement_qubits)

    # Qubit 1 is at index 1, qubit 3 is at index 0 in all_measurement_qubits
    expected_indices = [1, 0]  # positions of qubits 1, 3 in the measurement results
    assert result == expected_indices


@pytest.fixture
def mock_braket_provider_with_credentials():
    """Return a BraketProvider instance with mock credentials."""
    aws_provider = BraketProvider(
        aws_access_key_id="mock_access_key_id",
        aws_secret_access_key="mock_secret_access_key",
        aws_session_token="mock_session_token",
    )
    return aws_provider


@patch("builtins.hash", autospec=True)
def test_hash_method_creates_and_returns_hash(mock_hash, mock_braket_provider_with_credentials):
    """Test that the __hash__ method creates and returns a hash value."""
    mock_hash.return_value = 5555
    provider_instance = mock_braket_provider_with_credentials
    result = provider_instance.__hash__()  # pylint:disable=unnecessary-dunder-call
    mock_hash.assert_called_once_with(
        ("mock_access_key_id", "mock_secret_access_key", "mock_session_token")
    )
    assert result == 5555
    assert provider_instance._hash == 5555


def test_hash_method_returns_existing_hash(mock_braket_provider_with_credentials):
    """Test that the __hash__ method returns the existing hash value."""
    provider_instance = mock_braket_provider_with_credentials
    provider_instance._hash = 9876
    result = provider_instance.__hash__()  # pylint:disable=unnecessary-dunder-call
    assert result == 9876


def _local_task_data(circuit: Circuit, tags: dict[str, str]):
    """Run ``circuit`` on the local simulator and read it back through
    ``BraketQuantumTask.result``, with ``tags`` standing in for the task's AWS tags."""
    task = Mock()
    task.state.return_value = "COMPLETED"
    task.result.return_value = LocalSimulator().run(circuit, shots=10).result()
    task.metadata.return_value = {
        "status": "COMPLETED",
        "quantumTaskArn": "local-task",
        "deviceArn": SV1_ARN,
    }
    task._aws_session.braket_client.get_quantum_task.return_value = {"tags": tags}
    return BraketQuantumTask("local-task", task=task).result().data


@pytest.mark.parametrize(
    "qasm_input",
    [
        "qubit[2] q;\nbit[1] c;\nbit[1] d;\nx q[0];\nd[0] = measure q[0];\nc[0] = measure q[1];",
        "qubit[3] q;\nbit[1] c;\nbit[1] d;\nx q[0];\nx q[2];\n"
        "d[0] = measure q[0];\nc[0] = measure q[1];",
        "qubit[3] q;\nbit[2] c;\nx q[0];\nx q[2];\nc[1] = measure q[0];\nc[0] = measure q[1];",
    ],
    ids=["two-registers", "two-registers-partial", "one-register-out-of-order"],
)
def test_padded_measurements_keep_bit_order(qasm_input):
    """Padding for IonQ and the Amazon Braket simulators must not change the counts. The
    marginal follows the classical bit order Braket returns, not the order the
    measurements appear in the program.
    """
    circuit = transpile(f"OPENQASM 3.0;\n{qasm_input}", "braket")
    unpadded = _local_task_data(circuit, tags={})

    program = load_program(circuit.copy())
    program.pad_measurements()
    padded_circuit = program.program
    # BraketDevice.submit tags the task this way
    tag = "/".join(str(qubit) for qubit in padded_circuit.partial_measurement_qubits)
    padded = _local_task_data(padded_circuit, tags={"partial_measurement_qubits": tag})

    # c = q[1] = 0 is bit 0 and the other bit, q[0] = 1, is bit 1. Braket reports "01";
    # qBraid reverses it to "10", the same string Qiskit gives.
    assert unpadded.get_counts() == {"10": 10}
    assert padded.get_counts() == unpadded.get_counts()
    np.testing.assert_array_equal(padded.measurements, unpadded.measurements)

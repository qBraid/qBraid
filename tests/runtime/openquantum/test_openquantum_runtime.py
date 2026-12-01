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
Unit tests for OpenQuantumProvider class
"""
import copy
from unittest.mock import MagicMock, patch

import pytest

from qbraid.runtime import (
    GateModelResultData,
    ResourceNotFoundError,
    Result,
)
from qbraid.runtime.enums import DeviceStatus, JobStatus
from qbraid.runtime.exceptions import QbraidRuntimeError
from qbraid.runtime.openquantum import (
    OpenQuantumDevice,
    OpenQuantumJob,
    OpenQuantumProvider,
    OpenQuantumSession,
)
from qbraid.runtime.openquantum.device import _device_status
from qbraid.runtime.openquantum.job import _is_count_map
from tests.runtime.openquantum.conftest import (
    GET_JOB_RESPONSE_COMPLETED,
    GET_JOB_RESPONSE_FAILED,
    JOB_OUTPUT_RESPONSE,
    LIVE_CATALOG_ROWS,
    LIVE_RIGETTI_CONSTRAINT_DATA,
    PREPARATION_RESULT_COMPLETED,
)


def test_openquantum_provider_get_devices(provider):
    """Test getting OpenQuantum provider and devices."""
    assert isinstance(provider, OpenQuantumProvider)

    devices = provider.get_devices()
    assert len(devices) == 2
    assert isinstance(devices[0], OpenQuantumDevice)
    assert devices[0].id == "oq-sim"
    assert devices[0].simulator is True
    assert devices[0].profile.num_qubits == 32
    assert devices[0].profile.constraint_data == {"max_qubits": 32, "min_qubits": 1}
    assert devices[1].id == "oq-qpu-1"
    assert devices[1].simulator is False
    assert devices[1].profile.num_qubits == 25
    assert devices[1].profile.constraint_data == {"max_qubits": 25, "min_qubits": 1}

    aliases = [spec.alias for spec in devices[0].profile.program_spec]
    assert "qasm2" in aliases and "qasm3" in aliases


def test_openquantum_provider_get_device(provider):
    """Test getting a specific device."""
    device = provider.get_device("oq-sim")
    assert isinstance(device, OpenQuantumDevice)
    assert device.id == "oq-sim"
    assert device.simulator is True


def test_provider_device_not_found_error(provider):
    """Test that a ResourceNotFoundError is raised if the device is not found."""
    with pytest.raises(ResourceNotFoundError, match="Device 'fake_device' not found."):
        provider.get_device("fake_device")


def test_openquantum_device_status(provider):
    """Test device status."""
    device = provider.get_device("oq-sim")
    assert device.status() == DeviceStatus.ONLINE


def test_device_status_uses_catalog_liveness(provider):
    """Offline, maintenance, reserved, and closed queues are not reported as online."""
    device = provider.get_device("oq-sim")

    provider.session.get_devices.return_value = [
        {"short_code": "oq-sim", "status": "Offline", "accepting_jobs": False}
    ]
    assert device.status() == DeviceStatus.OFFLINE

    provider.session.get_devices.return_value = [
        {"short_code": "oq-sim", "status": "Maintenance", "accepting_jobs": False}
    ]
    assert device.status() == DeviceStatus.UNAVAILABLE

    # accepting_jobs is true, so only the status itself can make these unavailable.
    provider.session.get_devices.return_value = [
        {"short_code": "oq-sim", "status": "Maintenance", "accepting_jobs": True}
    ]
    assert device.status() == DeviceStatus.UNAVAILABLE

    provider.session.get_devices.return_value = [
        {"short_code": "oq-sim", "status": "Reserved", "accepting_jobs": True}
    ]
    assert device.status() == DeviceStatus.UNAVAILABLE

    provider.session.get_devices.return_value = [
        {"short_code": "oq-sim", "status": "Online", "accepting_jobs": False}
    ]
    assert device.status() == DeviceStatus.UNAVAILABLE

    provider.session.get_devices.return_value = [
        {"short_code": "oq-sim", "status": "Online", "accepting_jobs": True}
    ]
    assert device.status() == DeviceStatus.ONLINE


def test_device_status_reads_live_catalog_rows(provider):
    """Each device finds its own row in a real catalog listing, skipping malformed entries."""
    expected = {
        "aqt:ibex-q1": DeviceStatus.UNAVAILABLE,  # Online, but not accepting jobs
        "ionq:forte-1": DeviceStatus.OFFLINE,
        "qr:sim": DeviceStatus.ONLINE,
    }
    provider.session.get_devices.return_value = [None, *LIVE_CATALOG_ROWS]
    for row in LIVE_CATALOG_ROWS:
        device = OpenQuantumDevice(provider._build_profile(row), provider.session)
        assert device.status() == expected[row["short_code"]]


def test_simulator_flag_from_live_catalog_rows(provider):
    """The catalog spells the type "Simulator", so qr:sim is a simulator and QPUs are not."""
    flags = {row["short_code"]: provider._build_profile(row).simulator for row in LIVE_CATALOG_ROWS}
    assert flags == {"aqt:ibex-q1": False, "ionq:forte-1": False, "qr:sim": True}


def test_device_status_without_a_row_is_online():
    """A missing catalog row keeps the pre-liveness default of ONLINE."""
    assert _device_status(None) == DeviceStatus.ONLINE


def test_device_status_falls_back_to_profile_snapshot(provider):
    """A failed catalog lookup uses the status stored when the device was built."""
    profile = provider._build_profile(
        {
            "short_code": "oq-sim",
            "type": "QPU",
            "status": "Reserved",
            "accepting_jobs": False,
        }
    )
    device = OpenQuantumDevice(profile, provider.session)
    provider.session.get_devices.side_effect = RuntimeError("catalog down")
    assert device.status() == DeviceStatus.UNAVAILABLE


def test_num_qubits_prefers_device_document(provider):
    """Width comes from n_qubits. The legacy max_qubits field still works."""
    current = provider._build_profile(
        {
            "short_code": "ionq:forte-1",
            "type": "QPU",
            "constraint_data": {
                "n_qubits": 36,
                "max_qubits": 4,
                "limits": {"max_qubits_per_job": 36},
            },
        }
    )
    assert current.num_qubits == 36

    legacy = provider._build_profile(
        {
            "short_code": "oq-sim",
            "type": "Simulator",
            "constraint_data": {"max_qubits": 32},
        }
    )
    assert legacy.num_qubits == 32


def test_num_qubits_falls_back_to_job_limit(provider):
    """Without a width field, the per-job qubit limit is used, else the width is unknown."""
    constraint_data = copy.deepcopy(LIVE_RIGETTI_CONSTRAINT_DATA)
    del constraint_data["n_qubits"]
    profile = provider._build_profile(
        {"short_code": "rigetti:cepheus-1-108q", "type": "QPU", "constraint_data": constraint_data}
    )
    assert profile.num_qubits == 107

    del constraint_data["limits"]
    profile = provider._build_profile(
        {"short_code": "rigetti:cepheus-1-108q", "type": "QPU", "constraint_data": constraint_data}
    )
    assert profile.num_qubits is None


def test_get_devices_keeps_schema_without_details_liveness(provider):
    """Scheduler details add the job schema and width, not catalog liveness."""
    schema = {"type": "object", "required": ["shots", "engine"]}
    provider.session.get_backend_class_details.side_effect = lambda _backend_id: {
        "constraint_data": {"n_qubits": 36, "max_qubits": 4},
        "configuration_schema": schema,
        "status": "Offline",
        "accepting_jobs": False,
    }
    device = provider.get_device("oq-sim")
    assert device.num_qubits == 36
    assert device.profile.configuration_schema == schema
    assert device.profile.availability_status is None
    assert device.status() == DeviceStatus.ONLINE


@patch("requests.put")
def test_device_run_and_submit(mock_requests_put, provider):
    """Test running a fake job through the full run/submit flow."""
    mock_requests_put.return_value.raise_for_status.return_value = None
    qasm_input = "OPENQASM 3.0; qubit[2] q; h q[0]; cx q[0], q[1];"

    device = provider.get_device("oq-sim")
    job = device.run(qasm_input, shots=100)

    assert isinstance(job, OpenQuantumJob)
    assert job.id == "job_xyz789"

    provider.session.upload_input.assert_called_once_with(qasm_input.encode("utf-8"))
    provider.session.prepare_job.assert_called_once()
    prepare_payload = provider.session.prepare_job.call_args.args[0]
    assert prepare_payload["submitted_with"] == "qbraid"
    assert prepare_payload["shots"] == 100
    assert prepare_payload["configuration_data"] == {"shots": 100}
    provider.session.wait_for_preparation.assert_called_once_with("prep_id_456")
    provider.session.create_job.assert_called_once()

    job_status = job.status()
    assert job_status == JobStatus.COMPLETED

    result = job.result()
    assert isinstance(result, Result)
    assert result.success is True
    assert result.job_id == "job_xyz789"
    assert result.device_id == "oq-sim"
    assert result.details["execution_plan"] == "PUBLIC"
    assert result.details["queue_priority"] == "STANDARD"
    assert isinstance(result.data, GateModelResultData)
    assert result.data.get_counts() == {"00": 50, "11": 50}


@patch("requests.put")
def test_device_submit_dry_run(mock_requests_put, provider):
    """Test submit with dry_run=True."""
    mock_requests_put.return_value.raise_for_status.return_value = None
    qasm_input = "OPENQASM 3.0; qubit[2] q; h q[0];"
    device = provider.get_device("oq-sim")

    quote = device.submit(qasm_input, dry_run=True)

    assert quote == PREPARATION_RESULT_COMPLETED["quote"]
    provider.session.create_job.assert_not_called()


@patch("requests.put")
def test_device_submit_batch(mock_requests_put, provider):
    """Test submitting a batch of jobs."""
    mock_requests_put.return_value.raise_for_status.return_value = None
    qasm_inputs = ["OPENQASM 3.0; h q[0];", "OPENQASM 3.0; x q[0];"]
    device = provider.get_device("oq-sim")

    jobs = device.submit(qasm_inputs)

    assert isinstance(jobs, list)
    assert len(jobs) == 2
    assert all(isinstance(j, OpenQuantumJob) for j in jobs)
    assert provider.session.create_job.call_count == 2


def test_raise_for_api_error_email_verification():
    """Unverified email becomes a clear QbraidRuntimeError."""
    response = MagicMock()
    response.ok = False
    response.status_code = 403
    response.json.return_value = {
        "status_code": 403,
        "message": [
            "Please verify your email address at https://www.openquantum.com "
            "before submitting jobs."
        ],
        "type": "EMAIL_VERIFICATION_REQUIRED",
    }
    response.text = ""
    response.reason = "Forbidden"

    with pytest.raises(QbraidRuntimeError, match=r"verify your email"):
        OpenQuantumSession._raise_for_api_error(response)


def test_raise_for_api_error_terms_of_use():
    """Terms of Use type becomes a clear QbraidRuntimeError."""
    response = MagicMock()
    response.ok = False
    response.status_code = 403
    response.json.return_value = {
        "status_code": 403,
        "message": [
            "Please visit https://www.openquantum.com to accept the Terms of Use "
            "before submitting jobs."
        ],
        "type": "TERMS_OF_USE_REQUIRED",
        "error_code": "req-1",
    }
    response.text = ""
    response.reason = "Forbidden"

    with pytest.raises(QbraidRuntimeError, match=r"openquantum\.com"):
        OpenQuantumSession._raise_for_api_error(response)


def test_raise_for_api_error_org_membership():
    """ORG_MEMBERSHIP_REQUIRED is not treated as a terms error."""
    response = MagicMock()
    response.ok = False
    response.status_code = 403
    response.json.return_value = {
        "status_code": 403,
        "message": ["User is not a member of the organization"],
        "type": "ORG_MEMBERSHIP_REQUIRED",
        "error_code": "req-2",
    }
    response.text = ""
    response.reason = "Forbidden"

    with pytest.raises(QbraidRuntimeError, match="ORG_MEMBERSHIP_REQUIRED") as exc:
        OpenQuantumSession._raise_for_api_error(response)
    assert "Terms of Use" not in str(exc.value)


def test_raise_for_api_error_string_message():
    """A plain string ``message`` field is surfaced in the error detail."""
    response = MagicMock()
    response.ok = False
    response.status_code = 402
    response.json.return_value = {
        "status_code": 402,
        "message": "Insufficient credits to submit job",
        "type": "INSUFFICIENT_CREDITS",
        "error_code": "req-3",
    }
    response.text = ""
    response.reason = "Payment Required"

    with pytest.raises(
        QbraidRuntimeError,
        match=r"OpenQuantum API error \(402\) \[INSUFFICIENT_CREDITS\]: "
        r"Insufficient credits to submit job",
    ):
        OpenQuantumSession._raise_for_api_error(response)


def test_raise_for_api_error_non_json_body():
    """A non-JSON response body falls back to the raw text with no type tag."""
    response = MagicMock()
    response.ok = False
    response.status_code = 502
    response.json.side_effect = ValueError("No JSON object could be decoded")
    response.text = "<html>502 Bad Gateway</html>"
    response.reason = "Bad Gateway"

    with pytest.raises(QbraidRuntimeError, match=r"OpenQuantum API error \(502\)") as exc:
        OpenQuantumSession._raise_for_api_error(response)
    assert "<html>502 Bad Gateway</html>" in str(exc.value)
    assert "[" not in str(exc.value)


def test_raise_for_api_error_empty_body_uses_reason():
    """An empty non-JSON body falls back to the HTTP reason phrase."""
    response = MagicMock()
    response.ok = False
    response.status_code = 503
    response.json.side_effect = ValueError("No JSON object could be decoded")
    response.text = ""
    response.reason = "Service Unavailable"

    with pytest.raises(
        QbraidRuntimeError, match=r"OpenQuantum API error \(503\): Service Unavailable"
    ):
        OpenQuantumSession._raise_for_api_error(response)


def test_session_disables_core_raise_for_status():
    """OpenQuantum must not use Session's string-only error path.

    qbraid_core.Session.request assumes API ``message`` is a str and calls
    ``message.endswith(".")``. Open Quantum returns ``message`` as a list, which
    previously surfaced as ``'list' object has no attribute 'endswith'`` instead
    of the Terms of Use error.
    """
    session = OpenQuantumSession(client_id="id", client_secret="secret")
    assert session._raise_for_status is False


def test_prepare_job_terms_of_use_list_message():
    """prepare_job surfaces TERMS_OF_USE_REQUIRED when message is a list."""
    session = OpenQuantumSession(client_id="id", client_secret="secret")
    response = MagicMock()
    response.ok = False
    response.status_code = 403
    response.json.return_value = {
        "status_code": 403,
        "message": [
            "Please visit https://www.openquantum.com to accept the Terms of Use "
            "before submitting jobs."
        ],
        "type": "TERMS_OF_USE_REQUIRED",
        "error_code": "req-1",
    }
    response.text = ""
    response.reason = "Forbidden"

    with patch.object(session, "post", return_value=response):
        with pytest.raises(QbraidRuntimeError, match="openquantum.com"):
            session.prepare_job({"organization_id": "org"})


def test_create_job_terms_of_use_list_message():
    """create_job surfaces TERMS_OF_USE_REQUIRED when message is a list."""
    session = OpenQuantumSession(client_id="id", client_secret="secret")
    response = MagicMock()
    response.ok = False
    response.status_code = 403
    response.json.return_value = {
        "status_code": 403,
        "message": ["Terms of Use not accepted"],
        "type": "TERMS_OF_USE_REQUIRED",
    }
    response.text = ""
    response.reason = "Forbidden"

    with patch.object(session, "post", return_value=response):
        with pytest.raises(QbraidRuntimeError, match="openquantum.com"):
            session.create_job({"job_preparation_id": "prep"})


def test_job_result_standalone(provider):
    """Test getting a result from a standalone job with no device attached."""
    provider.session.get_job.return_value = GET_JOB_RESPONSE_COMPLETED
    provider.session.download_job_output.return_value = JOB_OUTPUT_RESPONSE
    job = OpenQuantumJob("job_xyz789", session=provider.session)

    result = job.result()
    assert result.success is True
    assert result.device_id == "oq-sim"


def test_job_failed(provider):
    """Test a failed job result."""
    provider.session.get_job.return_value = GET_JOB_RESPONSE_FAILED
    job = OpenQuantumJob("job_xyz789", session=provider.session)

    assert job.status() == JobStatus.FAILED
    with pytest.raises(QbraidRuntimeError, match="Job failed: Job failed due to an error"):
        job.result()


def test_job_failed_list_message(provider):
    """Failed jobs with list-valued API messages raise a readable error."""
    provider.session.get_job.return_value = {
        **GET_JOB_RESPONSE_FAILED,
        "message": ["Terms of Use not accepted", "see openquantum.com"],
    }
    job = OpenQuantumJob("job_xyz789", session=provider.session)

    with pytest.raises(
        QbraidRuntimeError,
        match="Job failed: Terms of Use not accepted; see openquantum.com",
    ):
        job.result()


def test_job_result_wrapped_counts(provider):
    """Counts nested under counts or measurement_counts still histogram."""
    provider.session.get_job.return_value = GET_JOB_RESPONSE_COMPLETED
    provider.session.download_job_output.return_value = {"counts": {"00": 40, "11": 60}}
    job = OpenQuantumJob("job_xyz789", session=provider.session)
    result = job.result()
    assert result.data.get_counts() == {"00": 40, "11": 60}

    provider.session.download_job_output.return_value = {"measurement_counts": {"0": 3, "1": 7}}
    assert job.result().data.get_counts() == {"0": 3, "1": 7}


@pytest.mark.parametrize(
    "output",
    [
        {"data": {"00": 40, "11": 60}},
        {"data": {"counts": {"00": 40, "11": 60}}},
        {"results": [{"counts": {"00": 40, "11": 60}}]},
    ],
)
def test_job_result_counts_nested_in_output(provider, output):
    """Counts under data, data.counts, or results[0].counts are found."""
    provider.session.get_job.return_value = GET_JOB_RESPONSE_COMPLETED
    provider.session.download_job_output.return_value = output
    job = OpenQuantumJob("job_xyz789", session=provider.session)
    assert job.result().data.get_counts() == {"00": 40, "11": 60}


def test_job_result_batch_output(provider):
    """A list of count maps is kept as one histogram per circuit."""
    provider.session.get_job.return_value = GET_JOB_RESPONSE_COMPLETED
    provider.session.download_job_output.return_value = [{"00": 50, "11": 50}, {"0": 3, "1": 7}]
    job = OpenQuantumJob("job_xyz789", session=provider.session)
    assert job.result().data.get_counts() == [{"00": 50, "11": 50}, {"0": 3, "1": 7}]


def test_job_result_unrecognised_output_is_kept(provider):
    """An output with no count map is passed through rather than dropped."""
    output = {"results": [{"status": "done"}], "data": {"shots": "100"}}
    provider.session.get_job.return_value = GET_JOB_RESPONSE_COMPLETED
    provider.session.download_job_output.return_value = output
    job = OpenQuantumJob("job_xyz789", session=provider.session)
    assert job.result().data.measurement_counts == output


def test_count_map_needs_string_keys():
    """Keys must be bitstrings; values must be numbers but not booleans."""
    assert _is_count_map({"00": 1, "11": 2.0})
    assert not _is_count_map({0: 1})
    assert not _is_count_map({"0": True})


def test_job_status_cancel_requested(provider):
    """A queued job with cancel_requested stays in progress as CANCELLING."""
    job = OpenQuantumJob("job_id", session=provider.session)
    provider.session.get_job.return_value = {"status": "Queued", "cancel_requested": True}
    assert job.status() == JobStatus.CANCELLING
    provider.session.get_job.return_value = {"status": "Queued", "cancel_requested": False}
    assert job.status() == JobStatus.QUEUED


def test_job_status_mapping(provider):
    """Test the mapping of OpenQuantum statuses to qBraid JobStatus."""
    job = OpenQuantumJob("job_id", session=provider.session)
    statuses = {
        "Created": JobStatus.INITIALIZING,
        "Pending": JobStatus.INITIALIZING,
        "Queued": JobStatus.QUEUED,
        "Running": JobStatus.RUNNING,
        "Completed": JobStatus.COMPLETED,
        "Failed": JobStatus.FAILED,
        "Canceled": JobStatus.CANCELLED,
        "UNKNOWN_STATUS": JobStatus.UNKNOWN,
    }
    for oq_status, qb_status in statuses.items():
        provider.session.get_job.return_value = {"status": oq_status}
        assert job.status() == qb_status


def test_job_cancel(provider):
    """Test cancelling a job."""
    job = OpenQuantumJob("job_id_to_cancel", session=provider.session)
    job.cancel()
    provider.session.cancel_job.assert_called_once_with("job_id_to_cancel")


def test_session_auth_errors(monkeypatch):
    """Test session authentication errors."""
    monkeypatch.setenv("OPENQUANTUM_CLIENT_ID", "")
    monkeypatch.setenv("OPENQUANTUM_CLIENT_SECRET", "")
    with pytest.raises(ValueError, match="OpenQuantum client_id and client_secret are required."):
        OpenQuantumSession()


def test_session_auth_from_env(monkeypatch):
    """Test session authentication from environment variables."""
    monkeypatch.setenv("OPENQUANTUM_CLIENT_ID", "test_id")
    monkeypatch.setenv("OPENQUANTUM_CLIENT_SECRET", "test_secret")
    with patch.object(OpenQuantumSession, "_fetch_token"):
        session = OpenQuantumSession()
        assert session.client_id == "test_id"
        assert session.client_secret == "test_secret"
        assert session.auth_url == "https://id.openquantum.com"
        assert session.scheduler_url == "https://scheduler.openquantum.com"
        assert session.management_url == "https://management.openquantum.com"


@patch("requests.put")
def test_device_submit_with_overrides(mock_requests_put, provider):
    """Test submit with explicit organization, plan, and priority IDs."""
    mock_requests_put.return_value.raise_for_status.return_value = None
    qasm_input = "OPENQASM 3.0; h q[0];"
    device = provider.get_device("oq-sim")

    # Explicit overrides using actual UUIDs from mock data
    org_id = "org_override"
    plan_id = "072f7eb6-574b-4bae-aafa-d3399c4abe7a"  # PUBLIC
    prio_id = "4ea2b9de-2d20-46d4-b1b5-0b71537a584f"  # PRIORITY

    job = device.submit(
        qasm_input, organization_id=org_id, execution_plan_id=plan_id, queue_priority_id=prio_id
    )

    # Verify get_user_organizations was NOT called (override used)
    provider.session.get_user_organizations.assert_not_called()

    # Verify create_job called with overrides
    expected_payload = {
        "organization_id": org_id,
        "job_preparation_id": "prep_id_456",
        "execution_plan_id": plan_id,
        "queue_priority_id": prio_id,
    }
    provider.session.create_job.assert_called_with(expected_payload)
    assert isinstance(job, OpenQuantumJob)


@patch("requests.put")
def test_device_submit_with_readable_names(mock_requests_put, provider):
    """Test submit with readable execution_plan and queue_priority names."""
    mock_requests_put.return_value.raise_for_status.return_value = None
    qasm_input = "OPENQASM 3.0; h q[0];"
    device = provider.get_device("oq-sim")

    job = device.submit(qasm_input, execution_plan="public", queue_priority="standard")

    # Verify create_job called with correct UUIDs
    expected_payload = {
        "organization_id": "org_abc123",
        "job_preparation_id": "prep_id_456",
        "execution_plan_id": "072f7eb6-574b-4bae-aafa-d3399c4abe7a",
        "queue_priority_id": "0f7b91a3-d1bf-46fb-af9c-55b77fa72bed",
    }
    provider.session.create_job.assert_called_with(expected_payload)
    assert isinstance(job, OpenQuantumJob)


@patch("requests.put")
def test_device_submit_invalid_readable_names(mock_requests_put, provider):
    """Test validation errors for invalid readable names."""
    mock_requests_put.return_value.raise_for_status.return_value = None
    qasm_input = "OPENQASM 3.0; h q[0];"
    device = provider.get_device("oq-sim")

    with pytest.raises(ValueError, match="Unknown execution plan: invalid_plan"):
        device.submit(qasm_input, execution_plan="invalid_plan")

    with pytest.raises(ValueError, match="Unknown queue priority: invalid_prio"):
        device.submit(qasm_input, queue_priority="invalid_prio")


@patch("requests.put")
def test_device_submit_invalid_overrides(mock_requests_put, provider):
    """Test validation errors for invalid plan/priority overrides."""
    mock_requests_put.return_value.raise_for_status.return_value = None
    qasm_input = "OPENQASM 3.0; h q[0];"
    device = provider.get_device("oq-sim")

    with pytest.raises(ValueError, match="Execution plan 'bad_plan' not found"):
        device.submit(qasm_input, execution_plan_id="bad_plan")

    # Use valid plan ID but invalid priority ID
    valid_plan_id = "072f7eb6-574b-4bae-aafa-d3399c4abe7a"
    with pytest.raises(ValueError, match="Queue priority 'bad_prio' not found"):
        device.submit(qasm_input, execution_plan_id=valid_plan_id, queue_priority_id="bad_prio")


@patch("requests.put")
def test_device_submit_min_total_cost(mock_requests_put, provider):
    """Test submitting with no execution plan or priority selects min total cost."""
    mock_requests_put.return_value.raise_for_status.return_value = None
    qasm_input = "OPENQASM 3.0; h q[0];"
    device = provider.get_device("oq-sim")

    # plan_1 price is cheaper, but total cost is higher (20 vs 17)
    custom_quote = [
        {
            "price": 10,
            "execution_plan_id": "plan_1",
            "queue_priorities": [{"price_increase": 10, "queue_priority_id": "prio_A"}],
        },
        {
            "price": 15,
            "execution_plan_id": "plan_2",
            "queue_priorities": [{"price_increase": 2, "queue_priority_id": "prio_B"}],
        },
    ]
    provider.session.wait_for_preparation.return_value = custom_quote

    device.submit(qasm_input)
    expected_payload = {
        "organization_id": "org_abc123",
        "job_preparation_id": "prep_id_456",
        "execution_plan_id": "plan_2",
        "queue_priority_id": "prio_B",
    }
    provider.session.create_job.assert_called_with(expected_payload)


@patch("requests.put")
def test_device_submit_queue_priority_without_plan(mock_requests_put, provider):
    """Test submitting with a queue priority but no execution plan."""
    mock_requests_put.return_value.raise_for_status.return_value = None
    qasm_input = "OPENQASM 3.0; h q[0];"
    device = provider.get_device("oq-sim")

    # Mock a quote with multiple plans to verify it selects the cheapest valid one
    custom_quote = [
        {
            "price": 10,
            "execution_plan_id": "plan_1",
            "queue_priorities": [{"price_increase": 0, "queue_priority_id": "prio_A"}],
        },
        {
            "price": 20,
            "execution_plan_id": "plan_2",
            "queue_priorities": [
                {"price_increase": 0, "queue_priority_id": "prio_A"},
                {"price_increase": 5, "queue_priority_id": "prio_B"},
            ],
        },
        {
            "price": 5,
            "execution_plan_id": "plan_3",
            "queue_priorities": [{"price_increase": 0, "queue_priority_id": "prio_C"}],
        },
    ]
    provider.session.wait_for_preparation.return_value = custom_quote

    # Requesting prio_B should select plan_2, even though plan_3 is cheapest overall
    device.submit(qasm_input, queue_priority_id="prio_B")
    expected_payload = {
        "organization_id": "org_abc123",
        "job_preparation_id": "prep_id_456",
        "execution_plan_id": "plan_2",
        "queue_priority_id": "prio_B",
    }
    provider.session.create_job.assert_called_with(expected_payload)

    # Requesting a non-existent priority should raise ValueError
    with pytest.raises(
        ValueError, match="Queue priority 'prio_X' not found in any execution plan."
    ):
        device.submit(qasm_input, queue_priority_id="prio_X")


def test_provider_hash(provider):
    """Test OpenQuantumProvider hash."""
    h1 = hash(provider)
    h2 = hash(provider)
    assert h1 == h2


def test_get_devices_details_error(mock_session):
    """Test get_devices when get_backend_class_details fails."""
    mock_session.get_backend_class_details.side_effect = Exception("API down")

    with patch.object(
        OpenQuantumProvider,
        "__init__",
        lambda s, client_id=None, client_secret=None: setattr(s, "session", mock_session),
    ):
        p = OpenQuantumProvider()
        devices = p.get_devices()
        assert len(devices) == 2
        assert devices[0].id == "oq-sim"


@patch("requests.post")
def test_session_fetch_token(mock_post):
    """Test OpenQuantumSession token fetching."""
    mock_post.return_value.json.return_value = {"access_token": "test_token", "expires_in": 300}
    mock_post.return_value.raise_for_status.return_value = None
    session = OpenQuantumSession(client_id="id", client_secret="secret")
    session._fetch_token()
    assert session._token == "test_token"
    assert session._token_expires_at > 0


def test_session_token_provider():
    """A token_provider supplies the bearer token without client_id/secret and
    is re-invoked only when the cached token is near expiry."""
    calls = []

    def provider():
        calls.append(1)
        return (f"user_token_{len(calls)}", 9_999_999_999.0)  # far-future expiry

    # No client_id/secret required when a token_provider is supplied.
    session = OpenQuantumSession(token_provider=provider)
    session._ensure_token()
    assert session._token == "user_token_1"
    assert len(calls) == 1

    # Still fresh -> provider not called again.
    session._ensure_token()
    assert len(calls) == 1

    # Expired -> provider re-invoked for a new token (covers long prepare waits).
    session._token_expires_at = 0
    session._ensure_token()
    assert session._token == "user_token_2"
    assert len(calls) == 2


@patch("requests.post")
@patch("qbraid_core.sessions.Session.request")
def test_session_request(mock_super_request, mock_post):
    """Test OpenQuantumSession request method ensures token."""
    mock_post.return_value.json.return_value = {"access_token": "test_token", "expires_in": 300}
    session = OpenQuantumSession(client_id="id", client_secret="secret")
    session.request("GET", "https://api.openquantum.com")
    assert session._token == "test_token"
    mock_super_request.assert_called_once()
    assert mock_super_request.call_args[1]["headers"]["Authorization"] == "Bearer test_token"


@patch("time.time")
def test_session_ensure_token_expired(mock_time):
    """Test _ensure_token when token is close to expiration."""
    session = OpenQuantumSession(client_id="id", client_secret="secret")
    session._token = "old_token"
    session._token_expires_at = 100
    mock_time.return_value = 90
    with patch.object(session, "_fetch_token") as mock_fetch:
        session._ensure_token()
        mock_fetch.assert_called_once()


def test_session_download_job_output_no_url():
    """Test download_job_output when output_url is missing."""
    session = OpenQuantumSession(client_id="id", client_secret="secret")
    with patch.object(session, "get_job", return_value={"id": "job_123", "output_data_url": None}):
        with pytest.raises(ResourceNotFoundError, match="Job output URL not available."):
            session.download_job_output("job_123")


@patch("requests.get")
def test_session_download_job_output_success(mock_get):
    """Test download_job_output success."""
    mock_get.return_value.json.return_value = {"00": 100}
    mock_get.return_value.raise_for_status.return_value = None
    session = OpenQuantumSession(client_id="id", client_secret="secret")
    with patch.object(
        session,
        "get_job",
        return_value={"id": "job_123", "output_data_url": "http://example.com/out"},
    ):
        res = session.download_job_output("job_123")
        assert res == {"00": 100}
        mock_get.assert_called_once_with("http://example.com/out", timeout=60)


@patch("time.time")
def test_session_wait_for_preparation_timeout(mock_time):
    """Test wait_for_preparation timeout."""
    session = OpenQuantumSession(client_id="id", client_secret="secret")
    with patch.object(session, "get_preparation_result", return_value={"status": "Pending"}):
        mock_time.side_effect = [0, 10, 30, 310]
        with patch("time.sleep"):
            with pytest.raises(TimeoutError, match="Job preparation timed out."):
                session.wait_for_preparation("prep_123", timeout=300)


def test_session_wait_for_preparation_failed():
    """Test wait_for_preparation failed state."""
    session = OpenQuantumSession(client_id="id", client_secret="secret")
    with patch.object(
        session, "get_preparation_result", return_value={"status": "Failed", "message": "Bad error"}
    ):
        with pytest.raises(ValueError, match="Job preparation failed: Bad error"):
            session.wait_for_preparation("prep_123")


def test_device_submit_no_orgs(provider):
    """Test submitting a job when user has no organizations."""
    provider.session.get_user_organizations.return_value = []
    device = provider.get_device("oq-sim")
    with pytest.raises(
        QbraidRuntimeError,
        match="No organization found. Please accept the Open Quantum terms of use to continue.",
    ):
        device.submit("OPENQASM 3.0; h q[0];")


def test_device_submit_empty_quote(provider):
    """Test submit when quote is empty."""
    provider.session.wait_for_preparation.return_value = []
    device = provider.get_device("oq-sim")
    with pytest.raises(
        ValueError, match="No valid execution plans or queue priorities found in quote."
    ):
        device.submit("OPENQASM 3.0; h q[0];")


def test_device_submit_plan_missing_priority(provider):
    """Test submit when execution plan exists but requested queue priority is not in it."""
    custom_quote = [
        {"execution_plan_id": "plan_1", "queue_priorities": [{"queue_priority_id": "prio_A"}]}
    ]
    provider.session.wait_for_preparation.return_value = custom_quote
    device = provider.get_device("oq-sim")
    with pytest.raises(ValueError, match="Queue priority 'prio_X' not found in selected plan."):
        device.submit(
            "OPENQASM 3.0; h q[0];", execution_plan_id="plan_1", queue_priority_id="prio_X"
        )


@patch("requests.put")
def test_session_api_methods(mock_put):
    """Test OpenQuantumSession various API methods."""
    session = OpenQuantumSession(client_id="id", client_secret="secret")

    with patch.object(session, "get") as mock_get:
        mock_get.return_value.json.return_value = {"id": "oq-sim"}
        assert session.get_backend_class_details("oq-sim") == {"id": "oq-sim"}

        mock_get.return_value.json.return_value = {"organizations": [{"id": "org1"}]}
        assert session.get_user_organizations() == [{"id": "org1"}]

        mock_get.return_value.json.return_value = {"status": "Pending"}
        assert session.get_preparation_result("prep_123") == {"status": "Pending"}

        mock_get.return_value.json.return_value = {"id": "job_123"}
        assert session.get_job("job_123") == {"id": "job_123"}

    with patch.object(session, "post") as mock_post:
        mock_post.return_value.json.return_value = {"id": "upload_123", "url": "http://upload"}
        assert session.upload_input(b"data") == "upload_123"
        mock_put.assert_called_once_with(
            "http://upload",
            data=b"data",
            headers={"Content-Type": "text/plain"},
            timeout=60,
        )

        mock_post.return_value.json.return_value = {"id": "prep_123"}
        assert session.prepare_job({}) == {"id": "prep_123"}

        mock_post.return_value.json.return_value = {"id": "job_123"}
        assert session.create_job({}) == {"id": "job_123"}

    with patch.object(session, "delete") as mock_delete:
        mock_delete.return_value.ok = True
        session.cancel_job("job_123")
        mock_delete.assert_called_once()


def test_session_get_devices_pagination():
    """Test get_devices with pagination."""
    session = OpenQuantumSession(client_id="id", client_secret="secret")
    with patch.object(session, "get") as mock_get:
        mock_response_1 = MagicMock()
        mock_response_1.json.return_value = {
            "backend_classes": [{"id": "1"}],
            "pagination": {"next_cursor": "cursor_1"},
        }
        mock_response_2 = MagicMock()
        mock_response_2.json.return_value = {
            "backend_classes": [{"id": "2"}],
            "pagination": {"next_cursor": None},
        }
        mock_get.side_effect = [mock_response_1, mock_response_2]

        devices = session.get_devices()
        assert len(devices) == 2
        assert devices[0]["id"] == "1"
        assert devices[1]["id"] == "2"

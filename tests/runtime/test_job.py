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

# pylint: disable=redefined-outer-name

"""
Unit tests for quantum jobs functions and data types

"""
import asyncio
import time
from collections.abc import Callable, Collection
from typing import Any
from unittest.mock import patch

import pytest
import requests
from qbraid_core.exceptions import RequestsApiError
from qbraid_core.services.runtime.exceptions import QuantumRuntimeServiceRequestError
from qbraid_core.services.runtime.schemas import Result as CoreResult
from qbraid_core.services.runtime.schemas import RuntimeJob

from qbraid.programs import ExperimentType
from qbraid.runtime import OtherResultData, QuantumJob, result_data
from qbraid.runtime.enums import JobStatus
from qbraid.runtime.exceptions import (
    DeviceProgramTypeMismatchError,
    JobStateError,
    QbraidRuntimeError,
    ResourceNotFoundError,
)
from qbraid.runtime.native.job import QbraidJob
from qbraid.runtime.result_data import ResultData

from ._resources import JOB_DATA_QIR


def get_expected_message(program, expected_type, experiment_type):
    """Generate the expected error message dynamically."""
    if program is None:
        program_type = "NoneType"
    else:
        program_type = type(program).__name__
    return (
        f"Incompatible program type: '{program_type}'. "
        f"Experiment type '{experiment_type}' requires a program of type '{expected_type}'."
    )


class MockProgram:
    """Mock class for testing DeviceProgramTypeMismatchError."""


@pytest.mark.parametrize(
    "program, expected_type, experiment_type",
    [
        (MockProgram(), "QuantumProgram", "Compute"),
        (object(), "QuantumProgram", "Compute"),
        (MockProgram(), "MockProgram", "Compute"),
        (None, "QuantumProgram", "Compute"),
    ],
)
def test_device_program_type_mismatch_error(program, expected_type, experiment_type):
    """Test DeviceProgramTypeMismatchError with various scenarios."""
    expected_message = get_expected_message(program, expected_type, experiment_type)
    with pytest.raises(DeviceProgramTypeMismatchError) as excinfo:
        raise DeviceProgramTypeMismatchError(program, expected_type, experiment_type)

    assert str(excinfo.value) == expected_message


class FakeDevice:
    """Fake device class for testing."""

    def __init__(self, name, client):
        self.name = name
        self.client = client


def test_qbraid_job_device():
    """Test setting and getting device."""
    job = QbraidJob("test_job")
    with pytest.raises(ResourceNotFoundError):
        job.device  # pylint: disable=pointless-statement

    fake_device = FakeDevice("test_device", "test_client")

    job2 = QbraidJob("test_job", device=fake_device)
    assert job2.device == fake_device
    assert job2.client == "test_client"


class FakeQbraidJob(QbraidJob):
    """Fake QbraidJob class for testing."""

    def __init__(self, job_id, terminal, device=None, client=None):
        super().__init__(job_id, device)
        self._terminal = terminal
        self._client = client

    def is_terminal_state(self):
        """Check if the job is in a terminal state."""
        return self._terminal


class FakeQbraidClient:
    """Fake QbraidClient class for testing"""

    def __init__(
        self,
        *_args,
        init_status="FAILED",
        init_status_text="Some error message",
        fail_cancel=False,
        **_kwargs,
    ):
        self._job_data = JOB_DATA_QIR.copy()
        self._job_data["status"] = init_status
        self._job_data["statusMsg"] = init_status_text
        self._fail_cancel = fail_cancel

    def get_job(self, job_qrn):  # pylint: disable=unused-argument
        """Get the job data."""
        status_data_copy = self._job_data.copy()
        if self._job_data["status"] == "CANCELLING":
            self._job_data["statusMsg"] = None
            self._job_data["status"] = "CANCELLED"
        return RuntimeJob.model_validate(status_data_copy)

    def cancel_job(self, job_qrn):  # pylint: disable=unused-argument
        """Cancel a job."""
        if self._fail_cancel:
            self._job_data["status"] = "COMPLETED"
            self._job_data["statusMsg"] = None
        else:
            self._job_data["status"] = "CANCELLING"
            self._job_data["statusMsg"] = None


@pytest.fixture
def mock_client():
    """Return a mock QbraidClient object."""
    return FakeQbraidClient()


@pytest.fixture
def mock_device(mock_client):
    """Return a mock QbraidDevice object."""
    return FakeDevice("test_device", client=mock_client)


@pytest.fixture
def mock_job(mock_device, mock_client):
    """Return a mock QbraidJob object."""
    return QbraidJob("test_job", device=mock_device, client=mock_client)


def test_cancel_job():
    """Test cancelling a job."""
    terminal_job = FakeQbraidJob("test_job", True)
    with pytest.raises(JobStateError):
        terminal_job.cancel()

    nonterminal_job = FakeQbraidJob(
        "test_job", False, client=FakeQbraidClient(init_status="RUNNING", init_status_text="")
    )
    assert nonterminal_job.cancel() is None

    nonterminal_job = FakeQbraidJob(
        "test_job",
        False,
        client=FakeQbraidClient(init_status="RUNNING", init_status_text="", fail_cancel=True),
    )
    with pytest.raises(QbraidRuntimeError):
        nonterminal_job.cancel()


class MockQuantumJob(QuantumJob):
    """Mock class for testing QuantumJob functions."""

    def __init__(self, job_id, device=None, **kwargs):
        super().__init__(job_id, device, **kwargs)
        self._status = "PENDING"

    def status(self):
        return self._status

    def cancel(self):
        pass

    def result(self):
        pass


@pytest.fixture
def quantum_job():
    """Return a mock QuantumJob object"""
    job = MockQuantumJob(job_id="test_job_id")
    return job


@pytest.mark.asyncio
async def test_async_wait_for_final_state_success(quantum_job):
    """Ensures the async method completes when the job reaches a terminal state."""
    with patch.object(quantum_job, "is_terminal_state", side_effect=[False, False, True]):
        await quantum_job._wait_for_final_state(timeout=1, poll_interval=0.1)


@pytest.mark.asyncio
async def test_async_wait_for_final_state_timeout(quantum_job):
    """Ensures the async method raises TimeoutError if the job never completes."""
    with patch.object(quantum_job, "is_terminal_state", return_value=False):
        with pytest.raises(TimeoutError):
            await quantum_job._wait_for_final_state(timeout=0.2, poll_interval=0.1)


@pytest.mark.asyncio
async def test_async_result_success(quantum_job):
    """Test that async_result returns the job result after reaching terminal state."""
    mock_result = "expected_result"

    with patch.object(quantum_job, "is_terminal_state", side_effect=[False, True]):
        with patch.object(quantum_job, "result", return_value=mock_result):
            result = await quantum_job.async_result(timeout=1, poll_interval=0.1)
            assert result == mock_result


@pytest.mark.asyncio
async def test_async_result_keeps_the_event_loop_responsive(quantum_job):
    """A blocking status() or result() must not stall other coroutines.

    #942 moved the delay between polls onto asyncio.sleep, but each poll still called
    the synchronous status() directly on the loop, and async_result then called the
    equally synchronous result(). Both issue HTTP requests on every provider, so the
    loop froze for the duration of each. Without the offload this test records a stall
    of roughly the combined blocking time; with it, about one heartbeat interval.
    """
    blocking_seconds = 0.2
    heartbeat_interval = 0.01

    def blocking_status():
        time.sleep(blocking_seconds)
        return JobStatus.COMPLETED

    def blocking_result():
        time.sleep(blocking_seconds)
        return "done"

    gaps: list[float] = []
    stop = asyncio.Event()

    async def heartbeat():
        last = time.perf_counter()
        while not stop.is_set():
            await asyncio.sleep(heartbeat_interval)
            now = time.perf_counter()
            gaps.append(now - last)
            last = now

    beat = asyncio.create_task(heartbeat())
    await asyncio.sleep(heartbeat_interval * 2)  # let the heartbeat establish a baseline
    try:
        with patch.object(quantum_job, "status", side_effect=blocking_status):
            with patch.object(quantum_job, "result", side_effect=blocking_result):
                assert await quantum_job.async_result(poll_interval=0) == "done"
    finally:
        stop.set()
        await beat

    assert gaps, "the heartbeat never ran: the event loop was blocked throughout"

    # Generous margin: the point is that the stall is nowhere near `blocking_seconds`,
    # not that the loop is perfectly punctual on a busy CI runner.
    assert max(gaps) < blocking_seconds / 2, (
        f"event loop stalled for {max(gaps):.3f}s while status() and result() each "
        f"blocked for {blocking_seconds}s; a call is running on the loop"
    )


@pytest.mark.asyncio
async def test_async_result_timeout(quantum_job):
    """Test that async_result raises TimeoutError if job never reaches terminal state."""
    with patch.object(quantum_job, "is_terminal_state", return_value=False):
        with pytest.raises(TimeoutError):
            await quantum_job.async_result(timeout=0.2, poll_interval=0.1)


class _FakeClock:
    """A clock that moves only when a job is checked or a wait sleeps."""

    def __init__(
        self,
        job: QuantumJob,
        check_seconds: list[float],
        ends_at: float,
        failing: Collection[float] = (),
        error: Exception | None = None,
    ) -> None:
        self.now = 0.0
        self.checks: list[float] = []
        self._seconds = iter(check_seconds)
        self._ends_at = ends_at
        self._failing = failing
        self._error = error or ConnectionError()
        self._patches: list[Any] = [
            patch.object(job, "is_terminal_state", side_effect=self._check),
            patch("qbraid.runtime.job.monotonic", lambda: self.now),
            patch("qbraid.runtime.job.sleep", self._sleep),
            patch("qbraid.runtime.job.asyncio.sleep", self._async_sleep),
        ]

    def _check(self) -> bool:
        """Answer with the job's state at the start of the check."""
        self.checks.append(self.now)
        if self.now in self._failing:
            raise self._error
        ended = self.now >= self._ends_at
        self.now += next(self._seconds)
        return ended

    def _sleep(self, seconds: float) -> None:
        self.now += seconds

    async def _async_sleep(self, seconds: float) -> None:
        self.now += seconds

    def __enter__(self) -> "_FakeClock":
        for each in self._patches:
            each.start()
        return self

    def __exit__(self, *_: object) -> None:
        for each in self._patches:
            each.stop()


def _wait(job: QuantumJob, **kwargs: int) -> None:
    """Wait in the calling thread."""
    job.wait_for_final_state(**kwargs)


def _async_result(job: QuantumJob, **kwargs: int) -> None:
    """Wait through the public async method."""
    with patch.object(job, "result", return_value="done"):
        assert asyncio.run(job.async_result(**kwargs)) == "done"


@pytest.mark.parametrize("wait", [_wait, _async_result])
@pytest.mark.parametrize(
    "kwargs, check_seconds, expected",
    [
        ({}, [0] * 7, [0, 0.5, 1.5, 3, 5, 10, 15]),
        ({}, [0.25] * 7, [0, 0.75, 1.75, 3.25, 5.25, 10.5, 15.75]),
        ({}, [2] * 4, [0, 7, 14, 21]),
        ({}, [0, 6, 0, 0], [0, 0.5, 6.5, 11.5]),
        ({"poll_interval": 2}, [0] * 5, [0, 2, 4, 6, 8]),
        ({"poll_interval": 60}, [0] * 3, [0, 60, 120]),
    ],
    ids=["default", "0.25 s a check", "slow connection", "one stalled check", "2 s", "60 s"],
)
def test_when_a_waiting_job_is_checked(
    quantum_job: QuantumJob,
    wait: Callable[..., None],
    kwargs: dict[str, int],
    check_seconds: list[float],
    expected: list[float],
) -> None:
    """Seconds at which each status check starts, until the job ends at the last one."""
    with _FakeClock(quantum_job, check_seconds, expected[-1]) as clock:
        wait(quantum_job, **kwargs)
    assert clock.checks == expected


@pytest.mark.parametrize("wait", [_wait, _async_result])
def test_extra_checks_do_not_time_out(quantum_job: QuantumJob, wait: Callable[..., None]) -> None:
    """An extra check that stalls past the timeout still leaves the regular one to run."""
    with _FakeClock(quantum_job, [0.1, 0.1, 0.1, 5, 0.1], ends_at=4) as clock:
        wait(quantum_job, timeout=6)
    assert clock.checks[-1] > 6

    with _FakeClock(quantum_job, [0] * 9, ends_at=99) as clock:
        with pytest.raises(TimeoutError):
            wait(quantum_job, timeout=2)
    assert clock.checks == [0, 0.5, 1.5, 3, 5]


def _api_error(status: int | None, cause: Exception | None = None) -> Exception:
    """What the qBraid client raises for a failed request; no status means no answer."""
    error = QuantumRuntimeServiceRequestError("Failed to retrieve job 'x': no.")
    error.__cause__ = RequestsApiError("no.", status_code=status)
    error.__cause__.__cause__ = cause
    return error


@pytest.mark.parametrize("wait", [_wait, _async_result])
@pytest.mark.parametrize(
    "error",
    [
        ConnectionError(),
        TimeoutError(),
        _api_error(429),
        _api_error(503),
        _api_error(None, requests.ConnectionError()),
        _api_error(None, requests.Timeout()),
    ],
)
def test_a_temporary_failure_of_an_extra_check_ends_the_extra_checks(
    quantum_job: QuantumJob, wait: Callable[..., None], error: Exception
) -> None:
    """The request is tried again by the regular check, which raises if it still fails."""
    with _FakeClock(quantum_job, [0] * 3, ends_at=4, failing={0.5}, error=error) as clock:
        wait(quantum_job)
    assert clock.checks == [0, 0.5, 5]

    with _FakeClock(quantum_job, [0] * 3, ends_at=4, failing={0.5, 5}, error=error):
        with pytest.raises(type(error)):
            wait(quantum_job)


@pytest.mark.parametrize("wait", [_wait, _async_result])
@pytest.mark.parametrize(
    "error", [KeyError("UNMAPPED"), ValueError(), _api_error(404), _api_error(None)]
)
def test_any_other_failure_of_an_extra_check_is_raised(
    quantum_job: QuantumJob, wait: Callable[..., None], error: Exception
) -> None:
    """Such as a status the SDK does not know, or a job that is gone: waiting cannot help."""
    with _FakeClock(quantum_job, [0] * 3, ends_at=4, failing={1.5}, error=error) as clock:
        with pytest.raises(type(error)):
            wait(quantum_job)
    assert clock.checks == [0, 0.5, 1.5]


@pytest.mark.parametrize("wait", [_wait, _async_result])
@pytest.mark.parametrize("kwargs", [{"timeout": 6}, {"timeout": 6, "poll_interval": 5}])
def test_a_job_that_ends_in_time_does_not_time_out(
    quantum_job: QuantumJob, wait: Callable[..., None], kwargs: dict[str, int]
) -> None:
    """A check that starts before the job ends and returns after the deadline is not the last."""
    seconds = [0, 0, 0, 0, 1.5, 0] if "poll_interval" not in kwargs else [0, 1.5, 0]
    with _FakeClock(quantum_job, seconds, ends_at=5.9) as clock:
        wait(quantum_job, **kwargs)
    assert clock.checks[-2:] == [5, 6.5]

    with _FakeClock(quantum_job, seconds, ends_at=99):
        with pytest.raises(TimeoutError):
            wait(quantum_job, **kwargs)

    # The wait has timed out by then, whatever the one check after the deadline says.
    with _FakeClock(quantum_job, seconds, ends_at=5.9, failing={6.5}, error=KeyError()):
        with pytest.raises(TimeoutError) as caught:
            wait(quantum_job, **kwargs)
    assert isinstance(caught.value.__cause__, KeyError)


@pytest.mark.parametrize("poll_interval", [None, 2])
def test_a_wait_of_its_own_gets_a_poll_interval_only_when_one_is_set(
    quantum_job: QuantumJob, poll_interval: int | None
) -> None:
    """A provider's wait written for the old default of 5 seconds is not handed ``None``."""
    seen = []

    async def own_wait(timeout: int | None = None, poll_interval: int = 5) -> None:
        seen.append((timeout, poll_interval))

    with patch.object(quantum_job, "_wait_for_final_state", own_wait):
        with patch.object(quantum_job, "result", return_value="done"):
            assert asyncio.run(quantum_job.async_result(7, poll_interval)) == "done"
    assert seen == [(7, poll_interval or 5)]


def test_wait_for_final_state_success(quantum_job):
    """Mocking the status to change to a final state after some time"""
    with patch.object(quantum_job, "is_terminal_state", side_effect=[False, False, True]):
        quantum_job.wait_for_final_state(timeout=1, poll_interval=0.1)


def test_wait_for_final_state_timeout(quantum_job):
    """Mocking the status to never change to a final state"""
    with patch.object(quantum_job, "is_terminal_state", return_value=False):
        with pytest.raises(TimeoutError):
            quantum_job.wait_for_final_state(timeout=0.2, poll_interval=0.1)


def test_invalid_job_status_value():
    """Test that an invalid status value raises a ValueError."""
    with pytest.raises(ValueError, match="Invalid status value: INVALID_STATUS"):
        JobStatus._get_default_message("INVALID_STATUS")


def test_set_job_status_message():
    """Test that a custom status message can be set."""
    status = JobStatus.QUEUED
    assert status.default_message == "job is queued"
    assert status.status_message is None

    custom_status_message = "Custom status message"
    status.set_status_message(custom_status_message)
    assert status.status_message == custom_status_message
    assert repr(status) == f"<QUEUED: '{custom_status_message}'>"


def test_set_job_status_from_status_text(mock_job):
    """Test that a status message is set correctly from statusMsg job data received from client."""
    status = mock_job.status()
    assert status == JobStatus.FAILED
    assert status.status_message == "Some error message"


def test_job_status_enum_call_method():
    """Test that the JobStatus enum can be called as a function."""
    status = JobStatus.QUEUED
    new_status = status()
    assert new_status == status


def test_every_experiment_type_has_a_result_class():
    """A device of any experiment type returns a readable result (qBraid#1537: OTHER did not)."""
    assert set(result_data._EXPERIMENT_TYPE_TO_RESULT_DATA) == set(ExperimentType)


def test_job_get_result_cls_raises_for_an_unmapped_expt_type():
    """Test that ResultData.from_object raises a ValueError for an unmapped experiment type."""
    with (
        patch.dict(result_data._EXPERIMENT_TYPE_TO_RESULT_DATA, clear=True),
        pytest.raises(ValueError, match="Unsupported experiment_type: 'OTHER'"),
    ):
        ResultData.from_object(None, ExperimentType.OTHER)


def test_result_of_a_compress_job_is_its_output():
    """A qBraid Compress job (experiment type OTHER) returns its compressed program and report."""
    qrn = "qbraid:qbraid:sim:compress-3cd0-qjob-1"
    output = {
        "compressedProgram": "OPENQASM 3.0;\nqubit[2] q;\nh q[0];\n",
        "irType": "qasm3",
        "compression": {"gatesBefore": 56, "gatesAfter": 39, "exact": True},
    }
    time_stamps = {
        "createdAt": "2026-11-07T16:20:51Z",
        "endedAt": "2026-11-07T16:21:24Z",
        "executionDuration": 33315,
    }
    job_data = RuntimeJob(
        jobQrn=qrn,
        deviceQrn="qbraid:qbraid:sim:compress",
        status="COMPLETED",
        shots=1,
        numCircuits=1,
        experimentType="other",
        cost=0,
        estimatedCost=0,
        vendor="qbraid",
        provider="qbraid",
        timeStamps=time_stamps,
    )

    class Client:
        """Answers for the one completed Compress job."""

        def get_job(self, _qrn):
            """The job record."""
            return job_data

        def get_job_result(self, _qrn):
            """The device's output."""
            return CoreResult(status="COMPLETED", cost=0, timeStamps=time_stamps, resultData=output)

    result = QbraidJob(qrn, client=Client()).result()

    assert result.success is True
    assert isinstance(result.data, OtherResultData)
    assert result.data["compressedProgram"] == output["compressedProgram"]
    assert result.data["compression"]["gatesAfter"] == 39
    assert dict(result.data) == output
    # The output is the result, not metadata copied into details.
    assert "compressedProgram" not in result.details

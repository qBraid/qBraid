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
import random
import time
from collections.abc import Callable, Sequence
from functools import partial
from typing import Any
from unittest.mock import patch

import pytest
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
    """A clock that moves only when a job is checked or a wait sleeps.

    The job ends at ``ends_at``. Each check takes the next number of seconds in ``regular``, or
    raises it when it is an exception. The extra checks take theirs from ``extra`` when given.
    """

    def __init__(
        self,
        job: QuantumJob,
        regular: Sequence[float | Exception],
        ends_at: float,
        extra: Sequence[float | Exception] | None = None,
    ) -> None:
        self.now = 0.0
        self.checks: list[float] = []
        self.overrun = 0.0
        self._regular = iter(regular)
        self._extra = self._regular if extra is None else iter(extra)
        self._ends_at = ends_at
        self._in_extra = False
        self._second_check_due: float | None = None
        self._extra_check = job._ended_at_extra_check
        self._patches: list[Any] = [
            patch.object(job, "is_terminal_state", side_effect=self.check),
            patch.object(job, "_ended_at_extra_check", side_effect=self._check_extra),
            patch("qbraid.runtime.job.monotonic", lambda: self.now),
            patch("qbraid.runtime.job.sleep", self._sleep),
            patch("qbraid.runtime.job.asyncio.sleep", self._async_sleep),
        ]

    def check(self) -> bool:
        """Answer with the job's state at the start of the check."""
        self.checks.append(self.now)
        ended = self.now >= self._ends_at
        seconds = next(self._extra if self._in_extra else self._regular)
        if isinstance(seconds, Exception):
            raise seconds
        self.now += seconds
        if self._second_check_due is None:
            self._second_check_due = self.now + 5
        return ended

    def _check_extra(self) -> bool | None:
        assert self._second_check_due is not None
        self._in_extra = True
        try:
            return self._extra_check()
        finally:
            self._in_extra = False
            self.overrun = max(0.0, self.now - self._second_check_due)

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


def _wait(job: QuantumJob, **kwargs: Any) -> None:
    """Wait in the calling thread."""
    job.wait_for_final_state(**kwargs)


def _async_result(job: QuantumJob, **kwargs: Any) -> None:
    """Wait through the public async method."""
    with patch.object(job, "result", return_value="done"):
        assert asyncio.run(job.async_result(**kwargs)) == "done"


def _wait_before(clock: _FakeClock, timeout: float | None, poll_interval: float = 5) -> None:
    """The wait as it was before the extra checks, which the new one is compared with."""
    start_time = clock.now
    while not clock.check():
        if timeout is not None and clock.now - start_time >= timeout:
            raise TimeoutError
        clock.now += poll_interval


@pytest.mark.parametrize("wait", [_wait, _async_result])
@pytest.mark.parametrize(
    "kwargs, check_seconds, expected",
    [
        ({}, [0] * 7, [0, 0.5, 1.5, 3, 5, 10, 15]),
        ({}, [0.25] * 7, [0, 0.75, 1.75, 3.25, 5.25, 10.5, 15.75]),
        ({}, [2] * 4, [0, 7, 14, 21]),
        ({}, [0, 6, 0, 0], [0, 0.5, 6.5, 11.5]),
        ({}, [0, KeyError("UNMAPPED"), 0, 0], [0, 0.5, 5, 10]),
        ({"timeout": 60}, [0] * 7, [0, 0.5, 1.5, 3, 5, 10, 15]),
        ({"timeout": 5}, [0] * 2, [0, 5]),
        ({"poll_interval": 2}, [0] * 5, [0, 2, 4, 6, 8]),
        ({"poll_interval": 60}, [0] * 3, [0, 60, 120]),
    ],
    ids=[
        "default",
        "0.25 s",
        "slow first check",
        "stalled",
        "failed",
        "timeout",
        "short timeout",
        "2 s",
        "60 s",
    ],
)
def test_when_a_waiting_job_is_checked(
    quantum_job: QuantumJob,
    wait: Callable[..., None],
    kwargs: dict[str, int],
    check_seconds: list[float | Exception],
    expected: list[float],
) -> None:
    """Seconds at which each status check starts, until the job ends at the last one. An extra
    check that stalls or fails ends the extra checks, and the regular one follows."""
    with _FakeClock(quantum_job, check_seconds, expected[-1]) as clock:
        wait(quantum_job, **kwargs)
    assert clock.checks == expected


@pytest.mark.parametrize("wait", [_wait, _async_result])
def test_a_stalled_extra_check_does_not_move_the_deadline(
    quantum_job: QuantumJob, wait: Callable[..., None]
) -> None:
    """The extra check at 0.5 s takes 8 s, the job ends at 36 s and the timeout is 30 s."""
    with _FakeClock(quantum_job, [0, 8] + [0] * 9, ends_at=36) as clock:
        with pytest.raises(TimeoutError):
            wait(quantum_job, timeout=30)
    assert clock.checks == [0, 0.5, 8.5, 13.5, 18.5, 23.5, 28.5, 33.5]


def _outcome(clock: _FakeClock, wait: Callable[[], None]) -> tuple[object, float]:
    """How a wait ended, "ended" or the exception raised, and when."""
    try:
        wait()
    except TimeoutError:
        return TimeoutError, clock.now
    except (ConnectionError, KeyError) as err:
        return err, clock.now
    return "ended", clock.now


@pytest.mark.parametrize("wait", [_wait, _async_result])
def test_extra_checks_only_let_a_wait_end_sooner(
    quantum_job: QuantumJob, wait: Callable[..., None]
) -> None:
    """For random check times, stalls, failures and timeouts, against the wait as it was.

    Where that wait returned, the new one returns, and no later. Where it raised, the new one
    raises the same at the same check, or returns because the job has ended. Only an extra check
    that ran past the moment the second regular check was due changes this: the regular checks
    move by that time, so the wait can end that much later, or reach its timeout first.
    """
    rng = random.Random(1)

    def seconds(stalls: float, failures: float) -> float | Exception:
        kind = rng.random()
        if kind < failures:
            return rng.choice([ConnectionError(), KeyError("UNMAPPED")])
        return rng.uniform(2, 8) if kind < failures + stalls else rng.uniform(0.02, 1.2)

    sooner = 0
    for _ in range(400):
        regular = [seconds(0.05, 0.03) for _ in range(40)]
        extra = [seconds(0.2, 0.2) for _ in range(3)]
        ends_at = rng.uniform(0, rng.choice([6, 30]))
        kwargs: dict[str, Any] = {"timeout": rng.choice([None, 2, 6, 12])}
        if rng.random() < 0.2:
            kwargs["poll_interval"] = rng.choice([1, 5])

        before = _FakeClock(quantum_job, regular, ends_at)
        was, was_at = _outcome(before, partial(_wait_before, before, **kwargs))
        with _FakeClock(quantum_job, regular, ends_at, extra) as clock:
            now, now_at = _outcome(clock, partial(wait, quantum_job, **kwargs))

        allowed = ["ended", was] + [TimeoutError] * (clock.overrun > 0 and bool(kwargs["timeout"]))
        assert now in allowed, (regular, extra, ends_at, kwargs)
        assert now_at <= was_at + clock.overrun + 1e-9, (regular, extra, ends_at, kwargs)
        sooner += now_at < was_at - 0.5
    assert sooner > 20  # and some of them did end sooner, by over half a second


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

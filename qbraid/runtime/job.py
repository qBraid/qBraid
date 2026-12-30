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
Module defining abstract QuantumJob Class

"""
from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Iterator
from time import monotonic, sleep, time
from typing import TYPE_CHECKING, Any, Optional

from .enums import JobStatus
from .exceptions import ResourceNotFoundError

if TYPE_CHECKING:
    import qbraid.runtime
    from qbraid.runtime.result_data import ResultDataType


def _pauses(
    poll_interval: float | None, first_check_started: float
) -> Iterator[tuple[float, bool]]:
    """Seconds to wait before each new status check, and whether that check is an extra one.

    By default checks run every 5 seconds, with extra ones 0.5, 1.5 and 3 seconds after the
    first so that a short job is seen soon after it ends. When the first check took a second or
    more there are no extra ones, since a slow one would hold up the regular check.
    """
    if poll_interval is None:
        start = monotonic()
        if start - first_check_started < 1:
            for due in (0.5, 1.5, 3):
                if (pause := start + due - monotonic()) > 0:
                    yield pause, True
        yield max(0, start + 5 - monotonic()), False
        poll_interval = 5
    while True:
        yield poll_interval, False


class QuantumJob(ABC):
    """Abstract interface for job-like classes."""

    def __init__(
        self, job_id: str | int, device: Optional[qbraid.runtime.QuantumDevice] = None, **kwargs
    ):
        self._job_id = job_id
        self._device = device
        self._cache_metadata = {"job_id": job_id, **kwargs}

    @property
    def id(self) -> str | int:  # pylint: disable=invalid-name
        """Return a unique id identifying the job."""
        return self._job_id

    @property
    def device(self) -> qbraid.runtime.QuantumDevice:
        """Returns the qbraid QuantumDevice object associated with this job."""
        if self._device is None:
            raise ResourceNotFoundError("Job does not have an associated device.")
        return self._device

    def is_terminal_state(self) -> bool:
        """Returns True if job is in final state. False otherwise."""
        terminal_states = JobStatus.terminal_states()
        if self._cache_metadata.get("status", None) in terminal_states:
            return True

        status = self.status()
        return status in terminal_states

    @abstractmethod
    def status(self) -> JobStatus:
        """Return the status of the job / task , among the values of ``JobStatus``."""

    def metadata(self) -> dict[str, Any]:
        """Return the metadata regarding the job."""
        status = self.status()
        self._cache_metadata["status"] = status
        return self._cache_metadata

    def _has_ended(self, extra: bool) -> bool:
        """Check whether the job is in a final state.

        An extra check that fails counts as not ended: the regular check that always follows
        it raises if the problem is still there.
        """
        try:
            return self.is_terminal_state()
        except Exception:
            if extra:
                return False
            raise

    def wait_for_final_state(
        self, timeout: int | None = None, poll_interval: float | None = None
    ) -> None:
        """Poll the job status until it progresses to a final state.

        Args:
            timeout: Seconds to wait for the job. If ``None``, wait indefinitely.
            poll_interval: Seconds between queries. If ``None``, checks a few times in the
                first 5 seconds, then every 5 seconds.

        Raises:
            TimeoutError: If the job does not reach a final state before the specified timeout.

        """
        start_time = checked_at = time()
        pauses = _pauses(poll_interval, monotonic())
        extra = False
        while not self._has_ended(extra):
            elapsed_time = time() - start_time
            # Only a regular check may time out, so an extra one never ends the wait early. When
            # that check began before the deadline its answer may be out of date: ask once more.
            if not extra and timeout is not None and elapsed_time >= timeout:
                if checked_at - start_time < timeout and self.is_terminal_state():
                    return
                raise TimeoutError(f"Timeout while waiting for job {self.id}.")
            pause, extra = next(pauses)
            sleep(pause)
            checked_at = time()

    async def _wait_for_final_state(
        self, timeout: int | None = None, poll_interval: float | None = None
    ) -> None:
        """Asynchronously wait for the job to reach a terminal state (e.g., COMPLETED, FAILED).

        This non-blocking method uses asyncio to periodically poll the job's status,
        allowing other coroutines to run while waiting. It is especially useful in
        asynchronous applications where blocking the event loop is undesirable.

        Each poll runs in a worker thread, since ``status()`` is synchronous on every
        provider. A provider with an async transport can avoid the thread by
        overriding this method.

        Args:
            timeout (int | None): Maximum number of seconds to wait for the job.
                If None, waits indefinitely.
            poll_interval (float | None): Seconds between queries. If None, checks a few
                times in the first 5 seconds, then every 5 seconds.

        Raises:
            TimeoutError: If the job does not reach a terminal state before the specified timeout.
        """
        start_time = checked_at = time()
        pauses = _pauses(poll_interval, monotonic())
        extra = False
        # status() is synchronous for every provider and issues an HTTP request, so
        # calling it on the loop stalls every other coroutine for the round trip.
        while not await asyncio.to_thread(self._has_ended, extra):
            elapsed_time = time() - start_time
            # Only a regular check may time out, so an extra one never ends the wait early. When
            # that check began before the deadline its answer may be out of date: ask once more.
            if not extra and timeout is not None and elapsed_time >= timeout:
                if checked_at - start_time < timeout and await asyncio.to_thread(
                    self.is_terminal_state
                ):
                    return
                raise TimeoutError(f"Timeout while waiting for job {self.id}.")
            pause, extra = next(pauses)
            await asyncio.sleep(pause)
            checked_at = time()

    async def async_result(
        self, timeout: int | None = None, poll_interval: float | None = None
    ) -> qbraid.runtime.Result[ResultDataType]:
        """Asynchronously wait for the job to reach a final state and return the result.

        This method provides a non-blocking way to poll the job status using asyncio.
        It allows developers to `await` the job without blocking the event loop,
        making it suitable for integration in async applications and pipelines.

        Args:
            timeout (int | None): Maximum number of seconds to wait for the job.
                If None, waits indefinitely.
            poll_interval (float | None): Seconds between status checks. If None, checks a
                few times in the first 5 seconds, then every 5 seconds.

        Returns:
            Result[ResultDataType]: The result object associated with the job,
            if successfully completed.

        Raises:
            TimeoutError: If the job does not reach a terminal state before the timeout expires.
        """
        await self._wait_for_final_state(timeout, poll_interval)
        # result() fetches over the network too, so it is offloaded for the same reason.
        return await asyncio.to_thread(self.result)

    @abstractmethod
    def result(self) -> qbraid.runtime.Result[ResultDataType]:
        """Return the results of the job."""

    @abstractmethod
    def cancel(self) -> None:
        """Attempt to cancel the job."""

    def __repr__(self) -> str:
        """String representation of a QuantumJob object."""
        return f"<{self.__class__.__name__}(id:'{self.id}')>"

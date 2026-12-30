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
from time import monotonic, sleep
from typing import TYPE_CHECKING, Any, Optional

from qbraid._logging import logger

from .enums import JobStatus
from .exceptions import ResourceNotFoundError

if TYPE_CHECKING:
    import qbraid.runtime
    from qbraid.runtime.result_data import ResultDataType


def _extra_pauses(checked: float) -> Iterator[float]:
    """Seconds to wait before each extra status check of a new job: 0.5, 1.5 and 3 seconds after
    the first check ended, at ``checked``. One that is already due is left out."""
    for due in (0.5, 1.5, 3):
        if (pause := checked + due - monotonic()) > 0:
            yield pause


def _until_regular_check(checked: float, poll_interval: float) -> tuple[float, float]:
    """Seconds left until the regular check that follows the extra ones, and the seconds the
    extra ones ran past it. That overrun does not count towards the timeout."""
    late = monotonic() - checked - poll_interval
    return max(0.0, -late), max(0.0, late)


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

    def _ended_at_extra_check(self) -> bool | None:
        """Whether the job has ended, or ``None`` when the check failed.

        An extra check can only end a wait early. The regular check follows it and raises if
        the problem is still there, so no error is lost.
        """
        try:
            return self.is_terminal_state()
        except Exception as err:  # pylint: disable=broad-exception-caught
            logger.debug("Extra status check of job %s failed: %s", self.id, err)
            return None

    def wait_for_final_state(self, timeout: Optional[int] = None, poll_interval: int = 5) -> None:
        """Poll the job status until it progresses to a final state.

        With the default ``poll_interval``, and when the first query took under a second, the
        job is also queried 0.5, 1.5 and 3 seconds after it, so that a short job is seen soon
        after it ends. These extra queries never raise and never time out; one that fails ends
        them. A stalled one can hold up the next regular query, and that delay does not count
        towards ``timeout``.

        Args:
            timeout: Seconds to wait for the job. If ``None``, wait indefinitely.
            poll_interval: Seconds between queries. Defaults to 5 seconds.

        Raises:
            TimeoutError: If the job does not reach a final state before the specified timeout.

        """
        start_time = monotonic()
        while not self.is_terminal_state():
            checked = monotonic()
            if timeout is not None and checked - start_time >= timeout:
                raise TimeoutError(f"Timeout while waiting for job {self.id}.")
            pause: float = poll_interval
            # Under a second after the start: only the first check, and a quick one.
            if poll_interval == 5 and checked - start_time < 1:
                for extra in _extra_pauses(checked):
                    sleep(extra)
                    if (ended := self._ended_at_extra_check()) is None:
                        break
                    if ended:
                        return
                pause, overrun = _until_regular_check(checked, poll_interval)
                start_time += overrun
            sleep(pause)

    async def _wait_for_final_state(
        self, timeout: Optional[int] = None, poll_interval: int = 5
    ) -> None:
        """Asynchronously wait for the job to reach a terminal state (e.g., COMPLETED, FAILED).

        This non-blocking method uses asyncio to periodically poll the job's status,
        allowing other coroutines to run while waiting. It is especially useful in
        asynchronous applications where blocking the event loop is undesirable.

        Each poll runs in a worker thread, since ``status()`` is synchronous on every
        provider. A provider with an async transport can avoid the thread by
        overriding this method.

        Args:
            timeout (Optional[int]): Maximum number of seconds to wait for the job.
                If None, waits indefinitely.
            poll_interval (int): Seconds between queries. Defaults to 5, with the extra
                queries of :meth:`wait_for_final_state`.

        Raises:
            TimeoutError: If the job does not reach a terminal state before the specified timeout.
        """
        start_time = monotonic()
        # status() is synchronous for every provider and issues an HTTP request, so
        # calling it on the loop stalls every other coroutine for the round trip.
        while not await asyncio.to_thread(self.is_terminal_state):
            checked = monotonic()
            if timeout is not None and checked - start_time >= timeout:
                raise TimeoutError(f"Timeout while waiting for job {self.id}.")
            pause: float = poll_interval
            # Under a second after the start: only the first check, and a quick one.
            if poll_interval == 5 and checked - start_time < 1:
                for extra in _extra_pauses(checked):
                    await asyncio.sleep(extra)
                    if (ended := await asyncio.to_thread(self._ended_at_extra_check)) is None:
                        break
                    if ended:
                        return
                pause, overrun = _until_regular_check(checked, poll_interval)
                start_time += overrun
            await asyncio.sleep(pause)

    async def async_result(
        self, timeout: Optional[int] = None, poll_interval: int = 5
    ) -> qbraid.runtime.Result[ResultDataType]:
        """Asynchronously wait for the job to reach a final state and return the result.

        This method provides a non-blocking way to poll the job status using asyncio.
        It allows developers to `await` the job without blocking the event loop,
        making it suitable for integration in async applications and pipelines.

        Args:
            timeout (Optional[int]): Maximum number of seconds to wait for the job.
                If None, waits indefinitely.
            poll_interval (int): Seconds between status checks. Defaults to 5, with the
                extra checks of :meth:`wait_for_final_state`.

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

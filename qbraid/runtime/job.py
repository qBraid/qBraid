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
from collections.abc import Generator
from time import monotonic, sleep
from typing import TYPE_CHECKING, Any, Optional

import requests

from qbraid._logging import logger

from .enums import JobStatus
from .exceptions import ResourceNotFoundError

if TYPE_CHECKING:
    import qbraid.runtime
    from qbraid.runtime.result_data import ResultDataType


def _is_temporary(err: BaseException | None) -> bool:
    """Whether a status check failed for a reason that may be gone at the next one: a rate
    limit, a server error, or no answer at all (timeout, lost connection)."""
    status = getattr(err, "status_code", None)
    if isinstance(status, int):
        return status == 429 or status >= 500
    while err is not None:
        if isinstance(
            err, (ConnectionError, TimeoutError, requests.ConnectionError, requests.Timeout)
        ):
            return True
        err = err.__cause__
    return False


def _wait_plan(
    job_id: str | int, timeout: float | None, poll_interval: float | None
) -> Generator[float, bool, None]:
    """The schedule of every wait for a final state, on the monotonic clock.

    Yields the seconds to pause before each status check. The caller sends back what the check
    answered, or throws what it raised, and the plan returns once the job has ended.

    By default checks run every 5 seconds, with extra ones 0.5, 1.5 and 3 seconds after the
    first so that a short job is seen soon after it ends. When the first check took a second or
    more there are no extra ones, since a slow one would hold up the regular check. Only a
    regular check may time out, so an extra one never ends the wait early.
    """
    timed_out = f"Timeout while waiting for job {job_id}."
    start = monotonic()
    pause, first = 0.0, True
    while True:
        due = monotonic() + pause
        if (yield pause):
            return
        now = monotonic()
        if timeout is not None and now - start >= timeout:
            # A check that was due before the deadline may be out of date: ask once more.
            if due - start < timeout:
                try:
                    if (yield 0):
                        return
                except Exception as err:
                    raise TimeoutError(timed_out) from err
            raise TimeoutError(timed_out)
        pause = 5 if poll_interval is None else poll_interval
        if first and poll_interval is None and now - start < 1:
            for extra in (0.5, 1.5, 3):
                if (until := now + extra - monotonic()) <= 0:
                    continue
                try:
                    if (yield until):
                        return
                except Exception as err:
                    if _is_temporary(err):
                        # The regular check raises if the problem is still there.
                        logger.debug("Extra status check of job %s failed: %s", job_id, err)
                        break
                    raise
            pause = max(0.0, now + 5 - monotonic())
        first = False


def _next_pause(plan: Generator[float, bool, None], check: bool | Exception) -> float | None:
    """Give a wait plan the outcome of a status check. Returns its next pause, or ``None``."""
    try:
        return plan.throw(check) if isinstance(check, Exception) else plan.send(check)
    except StopIteration:
        return None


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

    def _check(self) -> bool | Exception:
        """Whether the job has ended, or what the status check raised, for a wait plan."""
        try:
            return self.is_terminal_state()
        except Exception as err:  # pylint: disable=broad-exception-caught
            return err

    def wait_for_final_state(
        self, timeout: int | None = None, poll_interval: float | None = None
    ) -> None:
        """Poll the job status until it progresses to a final state.

        Args:
            timeout: Seconds to wait for the job. If ``None``, wait indefinitely.
            poll_interval: Seconds between queries. If ``None``, every 5 seconds, with extra
                queries 0.5, 1.5 and 3 seconds after the first when that one took under a
                second. An extra query that fails for a temporary reason, such as a rate
                limit or a lost connection, is ignored: the regular one follows.

        Raises:
            TimeoutError: If the job does not reach a final state before the specified timeout.

        """
        plan = _wait_plan(self.id, timeout, poll_interval)
        next(plan)
        while (pause := _next_pause(plan, self._check())) is not None:
            sleep(pause)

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
            poll_interval (float | None): Seconds between queries. If None, the schedule
                of :meth:`wait_for_final_state`.

        Raises:
            TimeoutError: If the job does not reach a terminal state before the specified timeout.
        """
        plan = _wait_plan(self.id, timeout, poll_interval)
        next(plan)
        # status() is synchronous for every provider and issues an HTTP request, so
        # calling it on the loop stalls every other coroutine for the round trip.
        while (pause := _next_pause(plan, await asyncio.to_thread(self._check))) is not None:
            await asyncio.sleep(pause)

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
            poll_interval (float | None): Seconds between status checks. If None, the
                schedule of :meth:`wait_for_final_state`.

        Returns:
            Result[ResultDataType]: The result object associated with the job,
            if successfully completed.

        Raises:
            TimeoutError: If the job does not reach a terminal state before the timeout expires.
        """
        # A provider that overrides the wait gets a poll_interval only when the caller set one.
        schedule = {} if poll_interval is None else {"poll_interval": poll_interval}
        await self._wait_for_final_state(timeout, **schedule)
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

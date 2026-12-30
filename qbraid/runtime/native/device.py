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

# pylint: disable=arguments-differ,too-many-arguments

"""
Module defining QbraidDevice class

"""

from __future__ import annotations

import contextlib
import math
import warnings
from collections import deque
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor, wait
from contextvars import ContextVar, copy_context
from functools import cached_property
from threading import Lock
from typing import TYPE_CHECKING, Any, overload

from qbraid_core.services.runtime import QuantumRuntimeClient, QuantumRuntimeServiceRequestError
from qbraid_core.services.runtime.schemas import DevicePricing, JobRequest, Program

from qbraid._caching import cached_method
from qbraid._logging import logger
from qbraid.programs import ExperimentType, get_program_type_alias, load_program
from qbraid.runtime.device import QuantumDevice
from qbraid.runtime.group import get_active_group, get_active_group_session
from qbraid.runtime.noise import NoiseModel

from .calibrations import best_chain, edge_costs, qubit_costs
from .job import QbraidJob

if TYPE_CHECKING:
    import qbraid_core.services.runtime
    from qbraid_core.services.runtime.schemas import DeviceCalibration

    import qbraid.programs
    import qbraid.runtime


def _program_type_alias(program: Any) -> str | None:
    """The program's type alias, or ``None``; recorded for analytics, so it never fails a run."""
    try:
        return get_program_type_alias(program, safe=True)
    except Exception:  # pylint: disable=broad-exception-caught
        return None


# Set by QbraidDevice.run() around the base run(), so that submit(), which only sees the
# converted programs, can record which framework each was written in. A ContextVar because
# one device is often shared and concurrent runs must each record their own programs, and
# so that submit() keeps its signature for subclasses that override it.
_RUN_INPUT_TYPES: ContextVar[tuple[QbraidDevice, list[str | None]] | None] = ContextVar(
    "qbraid_native_run_input_types", default=None
)

# Requests submit() has under way at once for a list of free jobs. Must stay below the ten
# connections that the client's HTTP session keeps open.
_MAX_REQUESTS_AT_ONCE = 4
# Lists sent side by side take turns, so that each can put the warning filters back.
_SIDE_BY_SIDE = Lock()


def _costs_nothing(pricing: object) -> bool:
    return (
        isinstance(pricing, DevicePricing)
        and pricing.perTask == pricing.perShot == pricing.perMinute == 0
    )


def _send_side_by_side(send: Callable[[int], None], count: int) -> bool:
    """Call ``send`` with each index below ``count``, a few calls at a time, in threads.

    Call ``i`` starts once every call up to ``i - 4`` has returned, so when a call raises, at
    most three later ones were made. Then no new call starts, the calls under way are waited
    for, and the error of the earliest failed call is raised. Ctrl-C does the same, however
    often it is pressed, so that no call ends after this function.

    Returns ``False``, with no call made, where no thread can start.
    """
    begun: list[int] = []

    def call(index: int) -> None:
        begun.append(index)
        send(index)

    def finish(future: Future[None]) -> None:
        while wait([future], timeout=0.5).not_done:
            pass  # Windows delivers Ctrl-C only between waits
        future.result()

    under_way: deque[Future[None]] = deque()
    pool = ThreadPoolExecutor(_MAX_REQUESTS_AT_ONCE)
    interrupt: KeyboardInterrupt | None = None
    try:
        # The session changes the warning filters during each request, which is not
        # thread-safe, so put them back once all calls are done.
        with _SIDE_BY_SIDE, warnings.catch_warnings():
            try:
                for index in range(count):
                    if len(under_way) == _MAX_REQUESTS_AT_ONCE:
                        finish(under_way.popleft())
                    if any(future.done() and future.exception() for future in under_way):
                        break  # raised below, once the calls before it are done
                    under_way.append(pool.submit(copy_context().run, call, index))
                while under_way:
                    finish(under_way.popleft())
            finally:
                while True:
                    try:
                        pool.shutdown(cancel_futures=True)  # a call not begun never will
                        break
                    except KeyboardInterrupt as err:
                        interrupt = err
                if interrupt is not None:
                    raise interrupt
    except RuntimeError:
        if begun:
            raise
        return False  # Pyodide, or an interpreter that is exiting
    return True


class QbraidDevice(QuantumDevice):
    """Class to represent a qBraid device."""

    def __init__(
        self,
        profile: qbraid.runtime.TargetProfile,
        client: qbraid_core.services.runtime.QuantumRuntimeClient | None = None,
        **kwargs,
    ):
        """Create a new QbraidDevice object."""
        super().__init__(profile=profile, **kwargs)
        self._client = client or QuantumRuntimeClient()

    @property
    def client(self) -> QuantumRuntimeClient:
        """Return the QuantumClient object."""
        return self._client

    def __str__(self):
        """String representation of the QbraidDevice object."""
        return f"{self.__class__.__name__}('{self.id}')"

    def __hash__(self):
        """Hash by device ID, so cached methods key on the device, not the object."""
        return hash((self.__class__.__name__, self.id))

    def status(self) -> qbraid.runtime.DeviceStatus:
        """Return device status."""
        device_data = self.client.get_device(self.id)
        return device_data.status

    def queue_depth(self) -> int:
        """Return the number of jobs in the queue for the backend"""
        device_data = self.client.get_device(self.id)
        return device_data.queueDepth or 0

    @cached_method(ttl=300)
    def get_calibrations(self) -> DeviceCalibration | None:
        """Return the latest calibration snapshot for this device.

        The platform refreshes calibrations every two hours, so the result is
        cached for five minutes per device ID. Use ``qbraid.cache_disabled``
        or ``qbraid.clear_cache`` to fetch a new snapshot sooner. Calls within
        the cache window return the same object, so treat it as read-only. The
        snapshot includes per-edge two-qubit gate errors (each entry naming the
        physical ``source``/``target`` qubit pair), per-qubit metrics, and
        calibration timestamps.

        Returns:
            The device's ``DeviceCalibration``, or ``None`` when the device
            has no published calibration data (e.g. simulators).
        """
        return self.client.get_device_calibrations(self.id)

    @cached_property
    def coupling_map(self) -> tuple[tuple[int, int], ...] | None:
        """Physical two-qubit connectivity, derived from calibration data.

        Every calibrated two-qubit gate edge names a physically coupled qubit
        pair, so the union of edges across all calibrated gates is the
        device's coupling graph. Cached per device instance — connectivity is
        fixed hardware topology; use :meth:`get_calibrations` for error rates.

        Returns:
            Sorted ``(source, target)`` pairs, or ``None`` when the device has
            no published calibration data (e.g. simulators).
        """
        calibration = self.get_calibrations()
        if calibration is None:
            return None
        pairs = {
            (entry.source, entry.target)
            for gate_map in calibration.edges.values()
            for entries in gate_map.values()
            for entry in entries
        }
        return tuple(sorted(pairs))

    def best_qubits(self, num_qubits: int, gate: str | None = None) -> tuple[int, ...] | None:
        """Select the best-calibrated qubits for a circuit of ``num_qubits`` qubits.

        Uses the current calibration snapshot (see :meth:`get_calibrations`)
        and returns the connected chain of physical qubits maximizing estimated
        fidelity: the product of ``(1 - error)`` over each qubit's readout and
        gate errors and each edge's two-qubit gate error. The chain is returned
        in path order, ready for e.g. Qiskit's ``initial_layout``. Calibrations
        shift with every refresh, so select shortly before submitting. A qubit
        or edge whose error the provider flags as a placeholder
        (``calibrated=False``) is never selected.

        For devices that publish qubit metrics but no coupling edges (all-to-all
        connectivity, e.g. trapped ion), returns the ``num_qubits`` individually
        best-calibrated qubits instead of a chain.

        Args:
            num_qubits: Number of qubits the circuit needs.
            gate: Restrict edge errors to this two-qubit gate (e.g. ``"cz"``).
                By default each edge uses its best calibrated gate.

        Returns:
            Physical qubit ids, or ``None`` when the device has no published
            calibration data (e.g. simulators).

        Raises:
            ValueError: If the device is not gate-model (e.g. analog neutral
                atom, where atom geometry is programmable and there is no fixed
                qubit lattice to select from), ``num_qubits < 1``, no connected
                chain of that length has usable qubits and two-qubit gate
                errors, ``gate`` has no calibrated edges, or the device has
                fewer usable calibrated qubits than requested.
        """
        experiment_type = self.profile.experiment_type
        if experiment_type is not None and experiment_type != ExperimentType.GATE_MODEL:
            raise ValueError(
                "best_qubits applies to gate-model devices; this device's "
                f"experiment type is {experiment_type.name}"
            )
        if num_qubits < 1:
            raise ValueError(f"num_qubits must be a positive integer, got {num_qubits}")
        calibration = self.get_calibrations()
        if calibration is None:
            return None
        node_costs = qubit_costs(calibration)
        edge_costs_map = edge_costs(calibration, gate=gate)
        has_couplers = any(
            entries for gate_map in calibration.edges.values() for entries in gate_map.values()
        )
        if num_qubits == 1 or not has_couplers:
            usable = [qubit for qubit, cost in node_costs.items() if math.isfinite(cost)]
            if len(usable) < num_qubits:
                raise ValueError(
                    f"Device has {len(usable)} usable calibrated qubits; {num_qubits} requested"
                )
            ranked = sorted(usable, key=lambda qubit: (node_costs[qubit], qubit))
            return tuple(ranked[:num_qubits])
        chain = best_chain(node_costs, edge_costs_map, num_qubits)
        if chain is None:
            raise ValueError(
                f"No connected chain of {num_qubits} qubits exists on this device's coupling "
                "graph using only usable qubits and two-qubit gate errors"
            )
        return tuple(chain)

    def _resolve_noise_model(self, noise_model: NoiseModel | str) -> str:
        """Verify given noise model is supported by device and map to string representation."""
        if self.profile.noise_models is None:
            raise ValueError("Noise models are not supported by this device.")

        if isinstance(noise_model, NoiseModel):
            noise_model = noise_model.value
        elif not isinstance(noise_model, str):
            raise ValueError(
                f"Invalid type for noise model: {type(noise_model)}. Expected str or NoiseModel."
            )

        if noise_model not in self.profile.noise_models:
            raise ValueError(f"Noise model '{noise_model}' not supported by device.")

        return self.profile.noise_models.get(noise_model).name

    def transform(self, run_input: qbraid.programs.QPROGRAM) -> qbraid.programs.QPROGRAM:
        """Move a Pulser sequence for a Pasqal QPU onto that QPU's Pulser device.

        Other programs are returned unchanged.
        """
        if not str(self.id).startswith("pasqal:") or _program_type_alias(run_input) != "pulser":
            return run_input
        program = load_program(run_input)
        program.transform(self)
        return program.program

    def run(
        self,
        run_input: qbraid.programs.QPROGRAM | list[qbraid.programs.QPROGRAM],
        *args,
        **kwargs,
    ) -> QbraidJob | list[QbraidJob]:
        """Run as :meth:`QuantumDevice.run` does, recording each input's program type.

        :meth:`submit` sends the type as ``metadata.programType``, so a job records the
        framework the program was written in rather than the format it was converted to.
        """
        programs = run_input if isinstance(run_input, list) else [run_input]
        token = _RUN_INPUT_TYPES.set((self, [_program_type_alias(p) for p in programs]))
        try:
            return super().run(run_input, *args, **kwargs)
        finally:
            _RUN_INPUT_TYPES.reset(token)

    def _job_program_types(self, num_jobs: int, as_batch: bool) -> list[str | list[str] | None]:
        """The ``programType`` of each job :meth:`submit` creates, ``None`` where unknown.

        ``None`` throughout when :meth:`submit` was called directly rather than from
        :meth:`run`. A batch job holding programs of several types records their sorted aliases.
        """
        current = _RUN_INPUT_TYPES.get()
        if current is None or current[0] is not self:
            return [None] * num_jobs
        aliases = current[1]
        if not as_batch:
            return list(aliases) if len(aliases) == num_jobs else [None] * num_jobs
        known = sorted({alias for alias in aliases if alias is not None})
        if not known:
            return [None]
        return [known[0] if len(known) == 1 else known]

    @overload
    def submit(
        self,
        run_input: Program,
        shots: int | None = None,
        name: str | None = None,
        tags: dict[str, str | int | bool] | None = None,
        runtime_options: dict[str, Any] | None = None,
        as_batch: bool = False,
        *,
        metadata: dict[str, Any] | None = None,
    ) -> QbraidJob: ...

    @overload
    def submit(
        self,
        run_input: list[Program],
        shots: int | None = None,
        name: str | None = None,
        tags: dict[str, str | int | bool] | None = None,
        runtime_options: dict[str, Any] | None = None,
        as_batch: bool = False,
        *,
        metadata: dict[str, Any] | None = None,
    ) -> list[QbraidJob]: ...

    @overload
    def submit(
        self,
        run_input: list[Program],
        shots: int | None = None,
        name: str | None = None,
        tags: dict[str, str | int | bool] | None = None,
        runtime_options: dict[str, Any] | None = None,
        as_batch: bool = True,
        *,
        metadata: dict[str, Any] | None = None,
    ) -> QbraidJob: ...

    def submit(
        self,
        run_input: Program | list[Program],
        shots: int | None = None,
        name: str | None = None,
        tags: dict[str, str | int | bool] | None = None,
        runtime_options: dict[str, Any] | None = None,
        as_batch: bool = False,
        *,
        metadata: dict[str, Any] | None = None,
    ) -> QbraidJob | list[QbraidJob]:
        """Submit a program to the device.

        If an active GroupJobSession context exists, the group QRN is
        automatically included in the job request and submitted jobs
        are registered with the session.

        A list of programs is sent one request after the other, and the jobs are returned in
        the order of the programs. If a request fails, or on Ctrl-C, the rest is not sent and
        the exception gets a ``submitted_jobs`` attribute: a list with the job QRN, or
        ``None``, of each program. ``None`` can still mean a job when a request got no answer.

        For a simulator that is free of charge, and when ``compression`` is not requested, up
        to four requests are under way at once. The price is read again before each such
        list. A request starts only when all but the three before it were answered, so at
        most three jobs after a failed one exist. Requests under way are waited for before
        the exception is raised, also when Ctrl-C is pressed again.

        Args:
            run_input: A single program or a list of programs to submit to the device.
            shots: The number of shots to run the program(s).
            name: The name of the job.
            tags: A dictionary of tags to add to the job.
            runtime_options: A dictionary of runtime options to pass to the device.
            metadata: Keyword-only. JSON values to store with the job, returned as
                ``job.metadata()["metadata"]["client"]``. ``"programType"`` is reserved: a
                value given here is dropped, and :meth:`run` sets it to the alias of the
                program passed in, such as ``"qiskit"``, when that type is registered. The
                8 KiB and 32-level limits apply to the metadata sent, ``programType``
                included.
            as_batch: When True, submit all programs as a single batch job
                (one API call, one QRN, one status). Returns a single QbraidJob.
                Check QbraidDevice.profile.batch_job_support to verify if
                batch jobs are supported by this device.
        """
        tags = tags or {}
        runtime_options = runtime_options or {}
        noise_model: NoiseModel | str | None = runtime_options.pop("noise_model", None)

        # Read group context
        group_job_qrn = get_active_group()
        session = get_active_group_session() if group_job_qrn else None

        if noise_model:
            runtime_options["noiseModel"] = self._resolve_noise_model(noise_model)

        if as_batch:
            if not self.profile.get("batch_job_support"):
                raise ValueError("Batch jobs are not supported by this device.")

            if not isinstance(run_input, list):
                raise ValueError("Batch jobs require a list of programs.")

        # Wrap so the loop iterates once: [Program] for single, [list[Program]]
        # for batch (sends the full list as one API call → 1 QRN, N circuits).
        is_single_input = as_batch or not isinstance(run_input, list)
        run_input = [run_input] if is_single_input else run_input

        logger.debug(
            "Submitting %s to device '%s' (group: %s)",
            "batch job" if as_batch else f"{len(run_input)} job(s)",
            self.id,
            group_job_qrn,
        )

        program_types = self._job_program_types(len(run_input), as_batch)
        # Build every request first, so invalid metadata fails before any job is created.
        job_requests = []
        for program, program_type in zip(run_input, program_types):
            job_metadata = dict(metadata or {})
            # Reserved: only the SDK records it, from the program passed to run().
            job_metadata.pop("programType", None)
            if program_type is not None:
                job_metadata["programType"] = program_type
            job_requests.append(
                JobRequest(
                    deviceQrn=self.id,
                    program=program,
                    shots=shots,
                    name=name,
                    tags=tags,
                    runtimeOptions=runtime_options,
                    groupJobQrn=group_job_qrn,
                    metadata=job_metadata,
                )
            )

        client = self.client
        qrns: list[str | None] = [None] * len(job_requests)

        def create(index: int) -> None:
            qrns[index] = client.create_job(job_requests[index]).jobQrn

        try:
            try:
                side_by_side = len(qrns) > 1 and self._is_free(runtime_options)
                if not (side_by_side and _send_side_by_side(create, len(qrns))):
                    for index in range(len(qrns)):
                        create(index)
            finally:
                jobs = [QbraidJob(qrn, device=self, client=client) for qrn in qrns if qrn]
                if session is not None:
                    for job in jobs:
                        session._register_job(job)
        except BaseException as err:
            if len(qrns) > 1:
                if created := [qrn for qrn in qrns if qrn]:
                    logger.warning(
                        "Submission stopped: %d of %d jobs were created: %s",
                        len(created),
                        len(qrns),
                        ", ".join(created),
                    )
                with contextlib.suppress(Exception):  # an exception that takes no attributes
                    err.submitted_jobs = qrns  # type: ignore[attr-defined]
            raise
        return jobs[0] if is_single_input else jobs

    def _is_free(self, runtime_options: dict[str, Any]) -> bool:
        """Whether a job on this simulator costs nothing now, so a list may go side by side.

        The API checks the balance of each request on its own, so paid requests sent side by
        side could together spend more than the balance. A device that was free when it was
        loaded may have a price by now, so the price is read again. A read that fails counts
        as not free.
        """
        if (
            self.simulator is not True
            or "compression" in runtime_options  # billed on its own
            or not _costs_nothing(self.profile.get("pricing"))
        ):
            return False
        try:
            return _costs_nothing(self.client.get_device(self.id).pricing)
        except QuantumRuntimeServiceRequestError as err:
            logger.debug("Sending one by one, the price of %s is unknown: %s", self.id, err)
            return False

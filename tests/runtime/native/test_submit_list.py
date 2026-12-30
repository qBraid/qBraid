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
Tests for submitting a list of programs, one job each, through the real client to a local server.

"""

import _thread
import contextvars
import json
import pickle
import signal
import socket
import threading
import time
import warnings
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

import pytest
from qbraid_core.services.runtime import QuantumRuntimeClient
from qbraid_core.services.runtime.exceptions import QuantumRuntimeServiceRequestError
from qbraid_core.services.runtime.schemas import DevicePricing, Program
from qbraid_core.sessions import QbraidSessionV1
from urllib3.exceptions import InsecureRequestWarning

from qbraid.runtime import GroupJobSession, QbraidDevice
from qbraid.runtime.native.device import _MAX_REQUESTS_AT_ONCE as AT_ONCE

from .._resources import DEVICE_DATA_QIR, JOB_DATA_QIR, RESULTS_DATA_QIR, MockClient

DROP = "drop the connection"


def _qrn(index: int) -> str:
    return f"{JOB_DATA_QIR['jobQrn']}-{index}"


class _JobServer(ThreadingHTTPServer):
    """Creates one job per ``POST /jobs``. ``reply(index)`` returns None, an HTTP status or DROP.

    ``pricing`` is what the device costs now, or the HTTP status that a read of it gets. The
    job of program 0 is still running when first read; every other read finds a job completed.
    """

    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), _Handler)
        self.reply = lambda index: None
        self.received: list[int] = []
        self.pricing: dict[str, float] | int = DEVICE_DATA_QIR["data"]["pricing"]
        self.price_reads = 0
        self.job_reads: list[str] = []

    @property
    def url(self) -> str:
        """The base URL for a client of this server."""
        return f"http://127.0.0.1:{self.server_port}"


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: _JobServer

    def log_message(self, format, *args):  # pylint: disable=redefined-builtin
        """Keep the test output clean."""

    def _send(self, status: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Length", str(len(data)))
        if status == 429:
            self.send_header("Retry-After", "0")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):  # pylint: disable=invalid-name
        """Answer a read of the device, of a job or of its result, or the credential check."""
        qrn = self.path.rsplit("/", 1)[-1]
        if "/devices/" in self.path:
            self.server.price_reads += 1
            if isinstance(self.server.pricing, int):
                self._send(self.server.pricing, {"success": False, "error": {"message": "no"}})
            else:
                device = {**DEVICE_DATA_QIR["data"], "pricing": self.server.pricing}
                self._send(200, {"success": True, "data": device})
        elif self.path.endswith("/result"):
            result = {"status": "COMPLETED", "cost": "0", "resultData": RESULTS_DATA_QIR}
            result["timeStamps"] = JOB_DATA_QIR["timeStamps"]
            self._send(200, {"success": True, "data": result})
        elif "/jobs/" in self.path:
            first_read_of_job_0 = qrn == _qrn(0) and qrn not in self.server.job_reads
            status = "RUNNING" if first_read_of_job_0 else "COMPLETED"
            self.server.job_reads.append(qrn)
            self._send(
                200, {"success": True, "data": {**JOB_DATA_QIR, "jobQrn": qrn, "status": status}}
            )
        else:
            self._send(200, {"success": True, "data": {"organizationId": "org"}})

    def do_POST(self):  # pylint: disable=invalid-name
        """Create a job, or fail as the test asks."""
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        index = int(request["program"]["data"])
        self.server.received.append(index)
        outcome = self.server.reply(index)
        if outcome == DROP:
            self.connection.shutdown(socket.SHUT_RDWR)
        elif outcome is not None:
            self._send(outcome, {"success": False, "error": {"message": f"refused {index}"}})
        else:
            job = {**JOB_DATA_QIR, "jobQrn": _qrn(index), "status": "INITIALIZING"}
            self._send(200, {"success": True, "data": job})


@pytest.fixture
def server():
    """A running local job server."""
    with _JobServer() as job_server:
        threading.Thread(target=job_server.serve_forever, daemon=True).start()
        yield job_server
        job_server.shutdown()


def _device(server, profile, **pricing) -> QbraidDevice:
    free = {"perTask": 0, "perShot": 0, "perMinute": 0}
    profile = profile.model_copy(update={"pricing": DevicePricing(**{**free, **pricing})})
    session = QbraidSessionV1(access_token="test", base_url=server.url)
    return QbraidDevice(profile=profile, client=QuantumRuntimeClient(session=session))


@pytest.fixture
def device(server, mock_profile) -> QbraidDevice:
    """A free native device whose client talks to the local server."""
    return _device(server, mock_profile)


@pytest.fixture
def ctrl_c():
    """Python's own Ctrl-C handler, which is off when a shell runs the tests in the background."""
    before = signal.signal(signal.SIGINT, signal.default_int_handler)
    yield
    signal.signal(signal.SIGINT, before)


def _programs(count: int) -> list[Program]:
    return [Program(format="qasm3", data=str(index)) for index in range(count)]


def _fail_in_the_middle(server: _JobServer, outcome) -> None:
    """Fail program 2 once the first requests are all under way; the others answer after it."""
    under_way = threading.Barrier(AT_ONCE, timeout=5)

    def reply(index):
        under_way.wait()
        if index == 2:
            return outcome
        time.sleep(0.5)
        return None

    server.reply = reply


def test_list_is_sent_side_by_side_and_returned_in_order(server, device):
    """Several requests are under way at once, and the last to be answered still comes first."""
    under_way = threading.Barrier(AT_ONCE, timeout=5)

    def reply(index):
        under_way.wait()  # passes only when all of these are waiting together
        time.sleep(0.05 * (AT_ONCE - index % AT_ONCE))

    server.reply = reply
    with GroupJobSession(client=MockClient()) as group:
        jobs = device.submit(_programs(12), shots=10)
        assert group.jobs == jobs
    assert [job.id for job in jobs] == [_qrn(index) for index in range(12)]
    assert sorted(server.received) == list(range(12))


def test_never_more_requests_at_once_than_the_limit(server, device):
    """A long list does not take more of the server than a short one."""
    lock = threading.Lock()
    now = most = 0

    def reply(_):
        nonlocal now, most
        with lock:
            now += 1
            most = max(most, now)
        time.sleep(0.01)
        with lock:
            now -= 1

    server.reply = reply
    assert len(device.submit(_programs(100), shots=10)) == 100
    assert most <= AT_ONCE


def test_a_list_is_submitted_waited_for_and_read(server, device):
    """Sent side by side, a running job is checked again within seconds, and each job that
    completed is read once: its result is built from the check that saw it complete."""
    with GroupJobSession(client=MockClient()) as group:
        jobs = device.submit(_programs(3), shots=10)
    started = time.monotonic()
    results = group.results().results
    assert time.monotonic() - started < 4  # the second regular check comes after 5 seconds
    assert list(results) == [job.id for job in jobs] == [_qrn(index) for index in range(3)]
    for qrn, result in results.items():
        assert (result.job_id, result.device_id) == (qrn, device.id)
        assert result.data.get_counts() == RESULTS_DATA_QIR["measurementCounts"]
    assert Counter(server.job_reads) == {_qrn(0): 2, _qrn(1): 1, _qrn(2): 1}


@pytest.mark.parametrize("first", [0, 5])
def test_at_most_three_jobs_exist_after_the_one_that_was_refused(server, device, first):
    """A refusal that takes long does not let the rest of the list through meanwhile."""

    def reply(index):
        if index == first:
            time.sleep(0.3)
            return 402
        return None

    server.reply = reply
    with pytest.raises(QuantumRuntimeServiceRequestError, match=f"refused {first}") as caught:
        device.submit(_programs(20), shots=10)
    assert sorted(server.received) == list(range(first + AT_ONCE))
    assert caught.value.submitted_jobs.index(None) == first
    assert caught.value.submitted_jobs[first + AT_ONCE :] == [None] * (20 - first - AT_ONCE)


@pytest.mark.parametrize("now", [{"perTask": 0, "perShot": 0.01, "perMinute": 0}, 403])
def test_a_simulator_that_got_a_price_is_sent_one_by_one(server, device, now):
    """The device was free when it was loaded. Its price is read again for each list, and a
    price, or a read that fails, means paid requests that must not overlap."""
    server.pricing = now
    lock = threading.Lock()

    def reply(_):
        assert not lock.locked()
        with lock:
            time.sleep(0.05)

    server.reply = reply
    assert len(device.submit(_programs(6), shots=10)) == 6
    assert (server.received, server.price_reads) == (list(range(6)), 1)


@pytest.mark.parametrize("outcome, status", [(429, 429), (402, 402), (503, 503), (DROP, None)])
def test_failure_in_the_middle(server, device, caplog, outcome, status):
    """Nothing is resent or newly started, and the caller learns of every job that exists."""
    _fail_in_the_middle(server, outcome)
    created = [_qrn(index) for index in range(AT_ONCE) if index != 2]
    with GroupJobSession(client=MockClient()) as group:
        with pytest.raises(QuantumRuntimeServiceRequestError, match="create job") as caught:
            device.submit(_programs(20), shots=10)
        assert [job.id for job in group.jobs] == created
    assert caught.value.status_code == status
    assert sorted(server.received) == list(range(AT_ONCE))
    known = [_qrn(index) if _qrn(index) in created else None for index in range(20)]
    assert pickle.loads(pickle.dumps(caught.value)).submitted_jobs == known
    assert f"{len(created)} of 20 jobs were created: {', '.join(created)}" in caplog.text


def test_the_first_program_to_fail_decides_the_error(server, device):
    """When several requests fail, the error is that of the earliest program, as one by one."""
    under_way = threading.Barrier(AT_ONCE, timeout=5)

    def reply(index):
        under_way.wait()
        time.sleep(0.1 * (AT_ONCE - index))
        return 402 if index == 1 else 429

    server.reply = reply
    with pytest.raises(QuantumRuntimeServiceRequestError, match="refused 0") as caught:
        device.submit(_programs(8), shots=10)
    assert caught.value.submitted_jobs == [None] * 8


@pytest.mark.usefixtures("ctrl_c")
def test_interrupt_waits_for_requests_under_way(server, device):
    """Ctrl-C starts no new request and still reports the jobs that were being created."""
    under_way = threading.Barrier(AT_ONCE, action=_thread.interrupt_main, timeout=5)

    def reply(_):
        under_way.wait()
        time.sleep(1.5)

    server.reply = reply
    with GroupJobSession(client=MockClient()) as group:
        with pytest.raises(KeyboardInterrupt) as caught:
            device.submit(_programs(20), shots=10)
        assert [job.id for job in group.jobs] == [_qrn(index) for index in range(AT_ONCE)]
    assert sorted(server.received) == list(range(AT_ONCE))
    known = [_qrn(index) for index in range(AT_ONCE)]
    assert caught.value.submitted_jobs == known + [None] * (20 - AT_ONCE)


@pytest.mark.usefixtures("ctrl_c")
def test_second_interrupt_still_waits_for_requests_under_way(server, device):
    """Pressing Ctrl-C again does not leave early: the group and the list hold every job."""
    under_way = threading.Barrier(AT_ONCE, timeout=5)
    answered = []

    def reply(index):
        if under_way.wait() == 0:
            _thread.interrupt_main()
            time.sleep(0.7)
            _thread.interrupt_main()
        time.sleep(1)
        answered.append(index)

    server.reply = reply
    known = [_qrn(index) for index in range(AT_ONCE)]
    with GroupJobSession(client=MockClient()) as group:
        with pytest.raises(KeyboardInterrupt) as caught:
            device.submit(_programs(20), shots=10)
        assert (sorted(answered), [job.id for job in group.jobs]) == (list(range(AT_ONCE)), known)
    assert caught.value.submitted_jobs == known + [None] * (20 - AT_ONCE)
    assert sorted(server.received) == list(range(AT_ONCE))


@pytest.mark.parametrize("error", [RuntimeError("full"), KeyboardInterrupt()])
def test_failing_registration_does_not_shorten_the_report(device, error):
    """Every job is reported even when registering the second one with the session fails."""
    with GroupJobSession(client=MockClient()) as group:
        with patch.object(group, "_register_job", side_effect=[None, error]):
            with pytest.raises(type(error)) as caught:
                device.submit(_programs(6), shots=10)
    assert caught.value.submitted_jobs == [_qrn(index) for index in range(6)]


def test_exception_that_takes_no_attribute_is_kept(device, caplog):
    """The original exception is raised, and the warning still names the jobs."""

    class Frozen(Exception):
        """Refuses new attributes, as a frozen dataclass does."""

        def __setattr__(self, name, value):
            raise AttributeError(name)

    create_job = device.client.create_job

    def fail_last(request):
        if request.program.data == "1":
            time.sleep(0.5)
            raise Frozen
        return create_job(request)

    with patch.object(device.client, "create_job", fail_last):
        with pytest.raises(Frozen):
            device.submit(_programs(2), shots=10)
    assert f"1 of 2 jobs were created: {_qrn(0)}" in caplog.text


def test_an_error_once_a_request_is_on_its_way_sends_nothing_twice(server, device):
    """Such as one raised by a signal handler: it must not look like "no thread can start"."""
    pool_submit = ThreadPoolExecutor.submit
    on_its_way = threading.Event()
    server.reply = lambda _: on_its_way.set()

    def submit_then_fail(*args, **kwargs):
        pool_submit(*args, **kwargs)
        assert on_its_way.wait(5)
        raise RuntimeError("from a signal handler")

    with patch.object(ThreadPoolExecutor, "submit", submit_then_fail):
        with pytest.raises(RuntimeError, match="signal handler") as caught:
            device.submit(_programs(6), shots=10)
    assert server.received == [0]
    assert caught.value.submitted_jobs == [_qrn(0)] + [None] * 5


def test_without_threads_requests_go_one_after_the_other(server, device):
    """Where no thread can start, as in Pyodide, every request is still sent once."""
    error = RuntimeError("can't start new thread")
    with patch.object(threading.Thread, "start", side_effect=error):
        jobs = device.submit(_programs(6), shots=10)
    assert [job.id for job in jobs] == [_qrn(index) for index in range(6)]
    assert server.received == list(range(6))


@pytest.mark.parametrize(
    "pricing, options",
    [
        ({"perTask": 1}, None),
        ({"perShot": 0.01}, None),
        ({"perMinute": 5}, None),
        ({}, {"compression": True}),
        (None, None),
    ],
)
def test_jobs_that_may_cost_credits_are_sent_one_by_one(server, mock_profile, pricing, options):
    """Paid requests never overlap, and nothing is sent after the first failure."""
    device = _device(server, mock_profile, **(pricing or {}))
    if pricing is None:
        device._profile = mock_profile  # has no pricing
    lock = threading.Lock()

    def reply(index):
        assert not lock.locked()
        with lock:
            time.sleep(0.05)
        return 402 if index == 3 else None

    server.reply = reply
    with GroupJobSession(client=MockClient()) as group:
        with pytest.raises(QuantumRuntimeServiceRequestError, match="refused 3") as caught:
            device.submit(_programs(6), shots=10, runtime_options=options)
        assert [job.id for job in group.jobs] == [_qrn(0), _qrn(1), _qrn(2)]
    assert (server.received, server.price_reads) == ([0, 1, 2, 3], 0)
    assert caught.value.submitted_jobs == [_qrn(0), _qrn(1), _qrn(2), None, None, None]


def test_a_free_qpu_is_sent_one_by_one(server, mock_profile):
    """What a vendor charges for a QPU job may differ from the price of the device."""
    device = _device(server, mock_profile)
    device._profile = device.profile.model_copy(update={"simulator": False})
    with patch("qbraid.runtime.native.device._send_side_by_side") as side_by_side:
        assert len(device.submit(_programs(3), shots=10)) == 3
    side_by_side.assert_not_called()


def test_requests_keep_the_callers_context_and_warning_filters(server, device):
    """Context variables reach each request, and the process's warning filters are unchanged."""
    variable = contextvars.ContextVar("variable", default="unset")
    variable.set("caller")
    seen = []
    create_job = device.client.create_job

    def record(request):
        seen.append(variable.get())
        return create_job(request)

    server.reply = lambda index: time.sleep(0.01 * (index % 3))
    before = list(warnings.filters)
    with patch.object(device.client, "create_job", record):
        device.submit(_programs(40), shots=10)
    assert seen == ["caller"] * 40
    assert warnings.filters == before


def test_two_lists_at_once_leave_the_warning_filters_alone(server, device):
    """The second list starts while a request of the first has the filters changed."""
    first_sent, first_done = threading.Event(), threading.Event()

    def reply(index):
        if index < 10:
            first_sent.set()
            time.sleep(0.3)
        else:
            assert first_done.wait(5)

    def first_list():
        device.submit(_programs(3), shots=10)
        first_done.set()

    server.reply = reply
    second = [Program(format="qasm3", data=str(index)) for index in range(10, 13)]
    with warnings.catch_warnings():
        warnings.simplefilter("error", InsecureRequestWarning)
        before = list(warnings.filters)
        with ThreadPoolExecutor(1) as pool:
            first = pool.submit(first_list)
            assert first_sent.wait(5)
            assert len(device.submit(second, shots=10)) == 3
            first.result()
        assert warnings.filters == before


@pytest.mark.parametrize("count", [0, 1])
def test_short_lists_return_lists(server, device, count):
    """An empty list sends nothing, and a list of one returns a list of one."""
    assert [job.id for job in device.submit(_programs(count), shots=10)] == [_qrn(0)][:count]
    assert server.received == [0][:count]

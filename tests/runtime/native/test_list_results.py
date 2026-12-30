# Copyright 2026 qBraid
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
Test of a list of programs from submission to results, through the real client to a local server.

"""

import json
import threading
import time
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from qbraid_core.services.runtime import QuantumRuntimeClient
from qbraid_core.services.runtime.schemas import Program
from qbraid_core.sessions import QbraidSessionV1

from qbraid.runtime import GroupJobSession, QbraidDevice

from .._resources import JOB_DATA_QIR, RESULTS_DATA_QIR, MockClient


def _qrn(index: int) -> str:
    return f"{JOB_DATA_QIR['jobQrn']}-{index}"


class _JobServer(ThreadingHTTPServer):
    """Creates one job per ``POST /jobs``. The job of program 0 is still running when it is
    first read; every other read finds a job completed."""

    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), _Handler)
        self.job_reads: list[str] = []


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: _JobServer

    def log_message(self, format, *args):  # pylint: disable=redefined-builtin
        """Keep the test output clean."""

    def _send(self, data: dict) -> None:
        body = json.dumps({"success": True, "data": data}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # pylint: disable=invalid-name
        """Answer a read of a job or of its result, or the credential check of a new client."""
        qrn = self.path.rsplit("/", 1)[-1]
        if self.path.endswith("/result"):
            result = {"status": "COMPLETED", "cost": "0", "resultData": RESULTS_DATA_QIR}
            self._send({**result, "timeStamps": JOB_DATA_QIR["timeStamps"]})
        elif "/jobs/" in self.path:
            first_read_of_job_0 = qrn == _qrn(0) and qrn not in self.server.job_reads
            self.server.job_reads.append(qrn)
            status = "RUNNING" if first_read_of_job_0 else "COMPLETED"
            self._send({**JOB_DATA_QIR, "jobQrn": qrn, "status": status})
        else:
            self._send({"organizationId": "org"})

    def do_POST(self):  # pylint: disable=invalid-name
        """Create a job named after the program it runs."""
        request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        qrn = _qrn(int(request["program"]["data"]))
        self._send({**JOB_DATA_QIR, "jobQrn": qrn, "status": "INITIALIZING"})


@pytest.fixture
def device(mock_profile):
    """A native device whose client talks to a local job server; the server is ``device.server``."""
    with _JobServer() as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}"
        session = QbraidSessionV1(access_token="test", base_url=url)
        device = QbraidDevice(profile=mock_profile, client=QuantumRuntimeClient(session=session))
        device.server = server
        yield device
        server.shutdown()


def test_a_list_is_submitted_waited_for_and_read(device):
    """A running job is checked again within seconds, and each job that completed is read
    once: its result is built from the check that saw it complete."""
    programs = [Program(format="qasm3", data=str(index)) for index in range(3)]
    with GroupJobSession(client=MockClient()) as group:
        jobs = device.submit(programs, shots=10)
    started = time.monotonic()
    results = group.results().results
    assert time.monotonic() - started < 4  # the second regular check comes after 5 seconds
    assert list(results) == [job.id for job in jobs] == [_qrn(index) for index in range(3)]
    for qrn, result in results.items():
        assert (result.job_id, result.device_id) == (qrn, device.id)
        assert result.data.get_counts() == RESULTS_DATA_QIR["measurementCounts"]
    assert Counter(device.server.job_reads) == {_qrn(0): 2, _qrn(1): 1, _qrn(2): 1}

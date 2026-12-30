# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

Types of changes:

- `Added`: for new features.
- `Improved / Modified`: for changes to existing functionality.
- `Deprecated`: for soon-to-be removed features.
- `Removed`: for now removed features.
- `Fixed`: for any bug fixes.
- `Dependencies`: for updates to external libraries or packages.

Writing an entry:

- Not every change earns an entry. Write one when a reader could notice: behaviour they rely on changed, a bug they could have hit is fixed, or something new is available to them. Internal refactors, test-only changes, performance work with no visible effect, and the implementation details of a fix that is already described do not get their own entry -- fold them into the entry they belong to, or leave them to the PR.
- Keep it to one or two sentences (roughly 40 words). Say what changed from the user's point of view, and why it matters if that is not obvious. Link the PR at the end.
- Leave the mechanism out. Why a bug happened, how it was diagnosed, and which internals changed belong in the PR. A reader scanning for "does this affect me?" should not have to read a paragraph to find out.
- Spend extra words only where the reader needs them: breaking changes, migration steps, or a new constraint they must now satisfy.
- Do not use the length of surrounding entries as a guide. Entry length tends to ratchet upward when it is copied from neighbors; match the guidance above instead.

## [Unreleased]

### Added
- A `pulser.Sequence` run on a Pasqal QPU, through `QbraidProvider` or `PasqalProvider`, is moved onto the QPU's own Pulser device before it is submitted, as Pasqal does on receipt. A sequence Pasqal would reject, such as one built on `AnalogDevice` at free coordinates, now raises `TransformError` at once with the reason and how to fix it, instead of failing after it was queued. Pulser is now a native program type in `NATIVE_REGISTRY`: sequences load as `qbraid.programs.analog.pulser.PulserSequence`, so their atom count is checked against the device. `device.set_options(transform=False)` submits the sequence as built ([#1562](https://github.com/qBraid/qBraid/pull/1562))
- `QbraidDevice.run()` and `submit()` take a keyword-only `metadata`, JSON values of up to 8 KiB and 32 levels (with `programType` included) stored with the job and returned in `job.metadata()["metadata"]["client"]`. `run()` also records the type of the program you passed, such as `"qiskit"`, as `programType` (a key reserved for the SDK), and the SDK now identifies itself in the API User-Agent. Requires `qbraid-core>=0.6.52` ([#1544](https://github.com/qBraid/qBraid/pull/1544))
- `job.result()` now works for jobs on devices whose experiment type is `OTHER`, such as qBraid Compress (`qbraid:qbraid:sim:compress`), instead of raising `ValueError: Unsupported experiment_type: 'OTHER'`. Read the device's output from `result.data` like a dict, for example `result.data["compressedProgram"]` ([#1539](https://github.com/qBraid/qBraid/pull/1539))
- `QbraidJob.compressed_program()` returns the program qBraid Compress produced for a job submitted with `runtime_options={"compression": {...}}`, the one the device ran, or `None` when the job was not compressed. Requires qbraid-core 0.6.47 or later ([#1540](https://github.com/qBraid/qBraid/pull/1540))
- `PasqalDevice.submit()` accepts the `{"sequence_builder": ...}` payload qBraid stores for Pulser programs, and `submit()` and `run()` take `tags` to record on the Pasqal batch and `backend_configuration`, a Pulser `EmulationConfig` for emulator settings such as noise or bond dimension ([#1520](https://github.com/qBraid/qBraid/pull/1520), [#1524](https://github.com/qBraid/qBraid/pull/1524))
- `BraketDevice.run(..., experimental_capabilities="ALL")` now submits an OpenQASM 3 program as written instead of converting it to a Braket `Circuit`, so IQM Emerald and Garnet can run feed-forward (`measure_ff`/`cc_prx` in a verbatim box), including through `QbraidProvider` with `runtime_options={"experimental_capabilities": "ALL"}`. `"NONE"`, which the Braket SDK rejects, now runs without the flag, and any other value raises a `ValueError` naming the accepted values before a task is created ([#1494](https://github.com/qBraid/qBraid/pull/1494))
- Added default AWS quantum task tags through `BraketDevice.set_options(tags=...)`. Defaults apply to single and batch submissions, and per-submission tags override matching keys ([#1471](https://github.com/qBraid/qBraid/pull/1471)).
- Added the `Publish qBraid Lab environment` workflow (`publish-lab-env.yml`), run by hand for a released version. It builds a `qBraid-SDK (vX.Y.Z)` Lab environment with the main framework extras, smoke tests it, and publishes it on qBraid staging or production, as pyqasm does ([#1477](https://github.com/qBraid/qBraid/pull/1477))
- Added `qbraid.runtime.aqt.set_token_store` and the `AQTTokenStore` protocol, so a service running several processes can share one AQT access token instead of each minting its own. The store loads and saves the token; the SDK still caches in memory, and within the last hour before expiry only the process that wins `claim_renewal` mints the replacement. A failing store falls back to the in-process cache rather than breaking authentication ([#1461](https://github.com/qBraid/qBraid/pull/1461))
- Added `QPerfectProvider.invalidate_connection()`, which discards a MIMIQ session that MIMIQ no longer accepts so the next call logs in again ([#1481](https://github.com/qBraid/qBraid/pull/1481))
- `QPerfectJob.result()` now reports MIMIQ's fidelity, gate-error estimate and simulator in `result.data.extra`, so an approximate MPS result can be told apart from an exact one. The new `accuracy_report` helper returns the same report for any `QCSResults` ([#1464](https://github.com/qBraid/qBraid/pull/1464))

### Improved / Modified
- Loading a program type, provider or job class that qBraid ships no longer reads the metadata of every installed package on each call. A name that qBraid ships is always qBraid's own, also when a plugin registers the same name; other names from plugins are still looked up on each call ([#1612](https://github.com/qBraid/qBraid/pull/1612))
- Open Quantum submissions keep `shots` and `configuration_data["shots"]` in agreement and take device width from `n_qubits`. An account in more than one organization is warned which one is billed; set `organization_id` or `OPENQUANTUM_ORGANIZATION_ID` to choose. `submit()` accepts `input_format` for programs that are not OpenQASM.
- `wait_for_final_state()`, `async_result()`, `QbraidJob.result()` and group waits return short jobs sooner: by default they also check 0.5, 1.5 and 3 seconds after the first check, then every 5 seconds as before. With a `poll_interval`, checks run at that interval only ([#1612](https://github.com/qBraid/qBraid/pull/1612))
- **Breaking.** `PasqalProvider`, `PasqalDevice` and `PasqalJob` expose the `pasqal-cloud` client as `client` (and take `client=`) instead of `sdk`; it is a `PasqalCloudClient` on pasqal-cloud 0.23+, and the `pasqal` extra now requires `pasqal-cloud>=0.21,<0.25`. `PasqalDevice.status()` reports Pasqal's live status instead of always `ONLINE`, and devices report their atom limit as `num_qubits` ([#1520](https://github.com/qBraid/qBraid/pull/1520), [#1528](https://github.com/qBraid/qBraid/pull/1528))
- `QbraidDevice.best_qubits()` no longer selects a qubit whose readout or gate error, or an edge whose two-qubit gate error, the provider marks as a placeholder (`calibrated: false`), such as Rigetti's 0.5 CZ errors. Flags on T1, T2 and frequency are ignored. When one qubit is requested or the device has no couplers, the ranking also leaves out qubits with an error of 1 or outside `[0, 1]`, such as IBM's unflagged 1.0 placeholders, which it used to rank last. When too few usable qubits remain, it raises `ValueError` instead of returning unusable ones ([#1495](https://github.com/qBraid/qBraid/pull/1495)).
- `QbraidDevice.best_qubits()` finds long chains much faster on devices with a square lattice: 20 qubits of a simulated 108-qubit chip in about 20 milliseconds instead of several seconds. The chain is the same ([#1612](https://github.com/qBraid/qBraid/pull/1612)).
- `QbraidDevice.get_calibrations()` now caches its result for five minutes per device, so repeated `best_qubits` calls no longer wait on a request each time. Use `qbraid.cache_disabled(device)` to fetch a new snapshot sooner ([#1501](https://github.com/qBraid/qBraid/pull/1501))
- `QbraidDevice.run()` and `submit()` send a list of programs up to four at a time, not one by one, to a simulator that is free of charge, unless `compression` is requested or the list is one batch job (`as_batch=True`). When a list fails part way or you press Ctrl-C, the exception's `submitted_jobs` lists the QRN of each job created ([#1612](https://github.com/qBraid/qBraid/pull/1612))

### Deprecated

### Removed

### Fixed
- Open Quantum simulators such as `qr:sim` now report `device.simulator` as `True`. They were reported as QPUs ([#1583](https://github.com/qBraid/qBraid/pull/1583))
- Open Quantum device status follows the backend's live availability. A queued job with a cancel in progress reports `CANCELLING`, `result()` reads counts wrapped as `counts` or `measurement_counts`, and an unverified email raises an error that points at https://www.openquantum.com.
- Fixed `qbraid.visualization.circuit_drawer` failing to import with pyqasm 1.4.0, which moved `draw` out of `pyqasm.printer` ([#1569](https://github.com/qBraid/qBraid/pull/1569))
- `pyquil_to_cirq` now converts `RESET q` to `cirq.reset(q)`, and a bare `RESET` to a reset of every qubit the program uses, so circuits with resets round-trip through `cirq_to_pyquil`. A failed conversion now gives the real reason instead of "doesn't yet support pyQuil noise gates" ([#1567](https://github.com/qBraid/qBraid/pull/1567))
- `QbraidProvider.get_device()` and `get_devices()` report `ResourceNotFoundError` only when the API returns 404. A rate limit, outage or connection error is raised as the `QuantumRuntimeServiceRequestError` it is, with its message, `status_code` and, on a 429, `retry_after`, instead of "Device not found". The same error is raised when the credentials check made on first use of `QbraidProvider.client` is rate-limited or can't reach the API, where it previously escaped as qbraid-core's `RequestsApiError` ([#1538](https://github.com/qBraid/qBraid/pull/1538))
- `device.run()` on a batch checks device status once instead of once per program, so large batches no longer exhaust the device-lookup rate limit. Every program is still validated ([#1532](https://github.com/qBraid/qBraid/pull/1532))
- A request Pasqal Cloud refuses, such as a rejected batch, raises `PasqalDeviceError` or `PasqalJobError` with Pasqal's reason instead of a raw `pasqal-cloud` error that `except Exception` misses, an unrecognised batch status raises instead of leaving `wait_for_final_state()` polling a finished job, and a batch Pasqal marks `DONE` whose job errored or was cancelled reads as `FAILED` or `CANCELLED`, with `result()` raising Pasqal's error instead of "no counter result", and a batch Pasqal briefly reports as `CANCELING` after a cancel reads as `CANCELLING` instead of raising ([#1520](https://github.com/qBraid/qBraid/pull/1520), [#1522](https://github.com/qBraid/qBraid/pull/1522), [#1542](https://github.com/qBraid/qBraid/pull/1542), [#1545](https://github.com/qBraid/qBraid/pull/1545))
- OpenQASM 3 programs that include `stdgates.inc`, as Qiskit exports them, no longer fail on IQM Emerald and Garnet with "include statements are not supported" when sent with `experimental_capabilities="ALL"`. The include is removed and gates are renamed to Braket's. A gate Braket does not recognise now fails before submission, naming the gate ([#1515](https://github.com/qBraid/qBraid/pull/1515))
- Connectivity plots exclude missing, invalid or placeholder calibration values from their color scales and use a valid reverse-direction reading when the forward reading is unavailable ([#1435](https://github.com/qBraid/qBraid/pull/1435)).
- `QuantinuumDevice.submit()` now rejects an out-of-range `optimisation_level` with a `ValueError` before uploading anything, and accepts level 3, which NEXUS supports ([#1498](https://github.com/qBraid/qBraid/pull/1498))
- OQC jobs now reject `shots` or `repeats` below 1 before submission, instead of silently using the default repeat count when `shots=0` ([#1442](https://github.com/qBraid/qBraid/pull/1442)).
- `OQCJob` created without a device, as `load_job(task_id, "oqc")` does, no longer fails with a 404 for a task on any QPU but the client's default. It now finds the QPU that holds the task ([#1467](https://github.com/qBraid/qBraid/pull/1467))
- Device validation no longer rejects a program the OpenQASM parser can't read, such as one using a vendor instruction like IQM's `measure_ff`. The qubit-count check is skipped for it instead ([#1494](https://github.com/qBraid/qBraid/pull/1494))
- Programs that fail to parse as OpenQASM now say why. A string with no `OPENQASM` header no longer fails with "No conversion path found from 'str'", and syntax errors name the offending token, line and column instead of an empty reason ([#1490](https://github.com/qBraid/qBraid/pull/1490))
- OpenQASM programs with classical feed-forward (`if` on a measurement result) sent to Amazon Braket or IonQ now fail with a clear message instead of "Identifier 'c' is not initialized" on Braket or the conditional being dropped on IonQ. The Braket message points OpenQASM 3 programs to `experimental_capabilities="ALL"`, which runs them on IQM Emerald and Garnet ([#1489](https://github.com/qBraid/qBraid/pull/1489))
- Circuits sent to Amazon Braket QPUs no longer fail with "uses GPhase" or "uses a gate: … not supported" when they contain `gphase`, `v`/`vi` or `ccnot` the device doesn't list. These are now rewritten into gates the device accepts ([#1486](https://github.com/qBraid/qBraid/pull/1486))
- Converting a qrisp circuit to pytket no longer reorders qubits whose names sort differently as text and as numbers (for example `qb_99` and `qb_100`), which produced a circuit acting on the wrong qubits ([#1482](https://github.com/qBraid/qBraid/pull/1482))
- Toffoli gates (`ccx`, `ccnot`, `toffoli`) in OpenQASM programs sent to IonQ no longer fail with "Failed to parse circuit" ([#1472](https://github.com/qBraid/qBraid/pull/1472))
- `QPerfectProvider`'s `mimiq-emulator` no longer rejects circuits over 256 qubits before submission. The cap was a placeholder; MPS reach depends on entanglement rather than width, so MIMIQ now decides what it can run ([#1478](https://github.com/qBraid/qBraid/pull/1478))
- MIMIQ connections opened by `QPerfectProvider` now time out after 60 s without a response instead of hanging every QPerfect call, and a provider built from a refresh token alone can log in again after its connection drops ([#1481](https://github.com/qBraid/qBraid/pull/1481))
- `QPerfectProvider` now reconnects when its MIMIQ connection has closed, so the emulator no longer stays `OFFLINE` until the process restarts after one failed token refresh ([#1476](https://github.com/qBraid/qBraid/pull/1476))
- `OQCDevice.status()` no longer reports a windowed QPU such as Toshiko as `UNAVAILABLE` while its access window is open. OQC only reports the next window, so status now comes from whether the device is active and its health checks pass ([#1447](https://github.com/qBraid/qBraid/pull/1447))
- Fixed `AQTProvider` requesting a new AQT access token for every session, which could exhaust AQT's token quota. Tokens are now reused until shortly before they expire, long-lived sessions renew theirs instead of failing, and explicit credentials take precedence over a stored `aqt_connector` login ([#1444](https://github.com/qBraid/qBraid/pull/1444))
- `QbraidJob.result()` on a job that did not complete now carries the platform's failure reason in `Result.details["status_message"]`, so printing the result shows why the job failed instead of only an empty result ([#1458](https://github.com/qBraid/qBraid/pull/1458))
- Converting OpenQASM to Cirq no longer drops gates conditioned on a single classical bit, such as `if (c[1]) x q[0];`, when another bit of the same register is also set ([#1460](https://github.com/qBraid/qBraid/pull/1460))
- `IonQProvider` no longer reports a failure to reach IonQ as "Device '<x>' not found"; that error is now raised only when IonQ returns 404, and device lookups reuse the session's connections ([#1463](https://github.com/qBraid/qBraid/pull/1463))
- `RigettiDevice.status()` now detects maintenance on processors whose QCS calendar is a link to an iCal feed, such as Cepheus-1-108Q. It previously failed to parse the link and reported the device `ONLINE` during maintenance ([#1470](https://github.com/qBraid/qBraid/pull/1470))

### Dependencies
- Raised the `pyqasm` floor to 1.4.0 ([#1569](https://github.com/qBraid/qBraid/pull/1569))
- Capped `openqasm3` below 1.0.2. That release rejects every `OPENQASM 2.0` program in `pyqasm.loads`, which broke OpenQASM 2 conversions on fresh installs ([#1554](https://github.com/qBraid/qBraid/pull/1554))
- Raised the `qbraid-core` floor from `>=0.6.13` to `>=0.6.36`, which adds the calibration `standardError` and `calibrated` fields ([#1495](https://github.com/qBraid/qBraid/pull/1495)).
- Raised the `amazon-braket-sdk` floor from `>=1.83.0` to `>=1.108.0`, the first release whose `AwsDevice.run` accepts `experimental_capabilities`. Earlier releases ignore it or reject it after creating the task ([#1494](https://github.com/qBraid/qBraid/pull/1494))

## [0.13.0] - 2026-10-02

### Added
- Added runtime providers for three new backends:
  - `AQTProvider` for AQT (Alpine Quantum Technologies) arnica-cloud devices, via the new `aqt` extra. Authenticate with `AQT_ACCESS_TOKEN` or `AQT_CLIENT_ID`/`AQT_CLIENT_SECRET`, and address devices as `"<workspace>/<resource>"`. Any supported program is transpiled to AQT's native `{RZ, R, RXX}` basis, without needing `qiskit-aqt-provider` ([#1262](https://github.com/qBraid/qBraid/pull/1262), [#1350](https://github.com/qBraid/qBraid/pull/1350), [#1368](https://github.com/qBraid/qBraid/pull/1368))
  - `QudoraProvider` for the [QUDORA Cloud](https://api.qudora.com), which takes an API token and submits OpenQASM 2 or 3 directly, with no vendor SDK. Device ids are backend usernames, and a list of programs runs as one batched job ([#1292](https://github.com/qBraid/qBraid/pull/1292), [#1350](https://github.com/qBraid/qBraid/pull/1350))
  - `QPerfectProvider` for QPerfect's MIMIQ cloud emulator, via the new `qperfect` extra. Authenticate with `QPERFECT_USERNAME`/`QPERFECT_PASSWORD`, or with a `QPERFECT_API_TOKEN` refresh token, which expires after about a day. Batches default to `algorithm="mps"`; pass `algorithm="statevector"` for exact simulation ([#1299](https://github.com/qBraid/qBraid/pull/1299), [#1332](https://github.com/qBraid/qBraid/pull/1332), [#1428](https://github.com/qBraid/qBraid/pull/1428))
- Jobs on four providers now expose the program the vendor's compiler actually ran, which shows the physical qubits and qubit mapping it chose. Each returns `None` until the vendor publishes it:
  - `QbraidJob.compiled_program()` returns a `Program`, with `format` `"qasm3"` for IQM and `"quil"` for Rigetti ([#1315](https://github.com/qBraid/qBraid/pull/1315))
  - `QuantinuumJob.compiled_program()` returns a `Program`: `"qasm2"` for circuit jobs, `"qir.bc"` for QIR jobs, a list for a batch ([#1410](https://github.com/qBraid/qBraid/pull/1410), [#1432](https://github.com/qBraid/qBraid/pull/1432))
  - `RigettiJob.compiled_program` (a property) returns the native Quil produced by quilc, and is also included in `Result.details`. It is `None` for jobs loaded by ID ([#1302](https://github.com/qBraid/qBraid/pull/1302))
  - `OQCJob.compiled_program()` returns the compiled circuit, alongside new `execution_time_s()` and `compile_time_s()` ([#1420](https://github.com/qBraid/qBraid/pull/1420))

  ```python
  job = device.run(circuit, shots=1000)
  job.wait_for_final_state()

  compiled = job.compiled_program()  # QbraidJob
  if compiled is not None:
      print(compiled.format)  # "quil" on Rigetti, "qasm3" on IQM
      print(compiled.data)
  ```
- Added calibration-aware qubit selection to `QbraidDevice`. The device methods return `None` for devices without published calibration data:
  - `get_calibrations()` and `coupling_map` expose per-qubit and per-edge calibration data and the physical connectivity derived from it ([#1281](https://github.com/qBraid/qBraid/pull/1281))
  - `best_qubits(num_qubits, gate=None)` returns the connected chain of qubits with the highest estimated fidelity, in path order, ready to use as Qiskit's `initial_layout`. A published error outside `[0, 1]` is treated as unusable ([#1293](https://github.com/qBraid/qBraid/pull/1293), [#1429](https://github.com/qBraid/qBraid/pull/1429))
  - `qbraid.visualization.plot_connectivity_graph` draws a device's connectivity graph, coloring edges by two-qubit gate error and nodes by readout error. `lattice_positions` is exported for custom plots ([#1281](https://github.com/qBraid/qBraid/pull/1281), [#1283](https://github.com/qBraid/qBraid/pull/1283))

  ```python
  from qiskit import transpile
  from qbraid.visualization import plot_connectivity_graph

  layout = device.best_qubits(5)  # tuple of physical qubits, or None
  placed = transpile(circuit, initial_layout=layout)
  plot_connectivity_graph(device)
  ```
- Added the `gst` program type for gate-set sequence circuits such as `Gxpi2:0Gcphase:0:1@(0,1)`, so a GST string can be passed to `run` on a device that accepts it (Diraq). The program must be one circuit ending in a qubit layout ([#1450](https://github.com/qBraid/qBraid/pull/1450))
- Added `QuantumDevice.supported_run_inputs()`, listing the program type aliases the device's `run` accepts ([#1255](https://github.com/qBraid/qBraid/pull/1255), [#803](https://github.com/qBraid/qBraid/issues/803))
- Added a `job_properties` argument to `QuantinuumDevice.submit`/`run`, forwarded to NEXUS so jobs sharing one project can be filtered with `qnx.jobs.get_all(properties={...})`. Each key must first be defined on the project with `qnx.projects.add_property` ([#1412](https://github.com/qBraid/qBraid/pull/1412))
- Added `QuantinuumDevice.queue_depth()`, and `qbraid.runtime.quantinuum.queue_lengths()` to fetch several devices in one request. Cloud-hosted emulators raise `ResourceNotFoundError`, since they do not queue ([#1409](https://github.com/qBraid/qBraid/pull/1409))
- `OQCDevice.submit()` accepts a `tag`, stored on the OQC task, which is the only way to attribute a task to an individual user when several share one OQC account ([#1420](https://github.com/qBraid/qBraid/pull/1420))
- Added an opt-in `initial_rewiring` key to `RigettiDevice.run(runtime_options=...)`, selecting quilc's `INITIAL_REWIRING` strategy (`NAIVE`, `PARTIAL`, `GREEDY`, `RANDOM`). quilc's default, `PARTIAL`, dominates compile time on large processors such as Cepheus-1-108Q ([#1331](https://github.com/qBraid/qBraid/pull/1331))

### Improved / Modified
- `transpile()` now picks conversion paths by declared conversion weight rather than hop count, so reduced-weight conversions are avoided when a better route exists. Path search is also no longer factorial in graph density ([#1312](https://github.com/qBraid/qBraid/pull/1312))
- Circuits using Braket's `GPi`/`GPi2` now reach Quil as `DEFGATE`s for quilc to decompose ([#1348](https://github.com/qBraid/qBraid/pull/1348))
- An OQC task that is accepted and waiting to run, for example for the device's next access window, now reports `JobStatus.QUEUED` instead of `INITIALIZING` ([#1445](https://github.com/qBraid/qBraid/pull/1445))
- `QuantinuumDeviceError` and `QuantinuumJobError` are now public, in `qbraid.runtime.quantinuum.exceptions` and exported from the package. The old import paths still work ([#1297](https://github.com/qBraid/qBraid/pull/1297))
- `GroupJobSession`'s docstring now says that a key given to `QbraidProvider(api_key=...)` must be passed on as `client=provider.client`, and its example no longer calls `results.items()`, which does not exist ([#1390](https://github.com/qBraid/qBraid/pull/1390))

### Removed
- Removed `pytket-braket` from the `braket` extra. It served only the optional IonQ-via-Braket gateset transform, which is now skipped with a hint when the package is absent; `pip install pytket-braket` restores it ([#1176](https://github.com/qBraid/qBraid/pull/1176))

### Fixed
- **Breaking.** Measurement bitstrings now put qubit 0 last (little-endian, as Qiskit and IonQ already did) on every provider. OQC and Rigetti results are reversed, so code that reads those keys by position must be updated. IonQ counts now pad to the submitted register width ([#1327](https://github.com/qBraid/qBraid/pull/1327))

  ```python
  # x q[0] on a six-qubit register
  job.result().data.get_counts()
  # OQC, Rigetti:  {"100000": N}  ->  {"000001": N}
  # IonQ:          {"1": N}       ->  {"000001": N}
  ```
- Fixed Rigetti runs:
  - Programs declaring several readout registers had every bitstring's halves silently swapped, because registers were joined alphabetically instead of in `DECLARE` order. They now follow `DECLARE` order; multi-register jobs loaded by ID raise instead of guessing ([#1314](https://github.com/qBraid/qBraid/pull/1314))
  - A single `barrier`, including the one Qiskit's `measure_all()` inserts, no longer disables gate compilation for the whole program ([#1300](https://github.com/qBraid/qBraid/pull/1300))
  - `compiler_timeout` in `runtime_options` now reaches quilc instead of being ignored, alongside a new `protoquil` key. The default compiler timeout rises from 30s to 180s, and unrecognized keys are logged rather than dropped ([#1300](https://github.com/qBraid/qBraid/pull/1300))
  - Quil-T programs, such as T1/T2 and dynamical decoupling experiments, now run. They skip quilc, so they must already use native gates (`RX(pi) 0`, not `X 0`) ([#1272](https://github.com/qBraid/qBraid/pull/1272))
  - Compilation and translation failures now report quilc's or Rigetti's own error instead of generic advice ([#1272](https://github.com/qBraid/qBraid/pull/1272), [#1275](https://github.com/qBraid/qBraid/pull/1275))
  - `RigettiJob.status()` keeps the reason a job failed, available as `RigettiJob.status_message` ([#1278](https://github.com/qBraid/qBraid/pull/1278))
- Fixed Quantinuum runs:
  - `status()` now tracks a job live until it finishes. Running jobs never appeared to finish, and stopped jobs polled as `UNKNOWN` forever; a NEXUS state qBraid does not map now raises `QuantinuumJobError` ([#1297](https://github.com/qBraid/qBraid/pull/1297))
  - `submit` can no longer block forever. Every NEXUS request has a timeout (`QUANTINUUM_NEXUS_HTTP_TIMEOUT`, default 60s; `QUANTINUUM_NEXUS_COMPILE_TIMEOUT`, default 900s), and failures raise `QuantinuumDeviceError` ([#1297](https://github.com/qBraid/qBraid/pull/1297))
  - QPUs whose name contains an "E", such as `Helios-1`, are no longer reported as simulators ([#1297](https://github.com/qBraid/qBraid/pull/1297))
  - Cloud-hosted emulators such as `H2-Emulator` report `ONLINE` instead of failing with "Invalid machine name", which had broken `run()` ([#1295](https://github.com/qBraid/qBraid/pull/1295))
- Fixed OQC runs:
  - OpenQASM programs failed to compile on OQC: QASM 2 lost the `qelib1.inc` include OQC's parser needs, and OQC's QASM 3 path rejects two-qubit gates. QASM 2 now passes through untouched and devices target `qasm2`, so QASM 3 programs are transpiled down ([#1420](https://github.com/qBraid/qBraid/pull/1420))
  - `OQCJob.cancel()` no longer raises `TypeError` for every job ([#1420](https://github.com/qBraid/qBraid/pull/1420))
  - `OQCDevice.get_next_window()` raises `ResourceNotFoundError` for a device with no upcoming window, such as an always-on simulator, instead of `AttributeError` ([#1438](https://github.com/qBraid/qBraid/pull/1438))
- Fixed IonQ conversion and validation:
  - `qasm2 -> ionq` and `qasm3 -> ionq` numbered every register's qubits from 0, so in programs with several registers, gates on later registers went to the wrong qubits ([#1405](https://github.com/qBraid/qBraid/pull/1405))
  - The same conversions silently dropped a single-qubit gate whose register could not be resolved, such as an alias; they now raise `ValueError` ([#1424](https://github.com/qBraid/qBraid/pull/1424))
  - Hardware qubits (`$0`), as written by `qiskit>=2`, now raise a clear error instead of crashing or being dropped ([#1389](https://github.com/qBraid/qBraid/pull/1389))
  - `qiskit_to_ionq` no longer widens circuits transpiled with `qiskit>=2` to the backend's full size; a 1-qubit circuit had become 29 qubits ([#1142](https://github.com/qBraid/qBraid/pull/1142))
  - OpenQASM programs for IonQ devices on AWS and Open Quantum are no longer rejected for constructs IonQ JSON cannot express, such as Braket verbatim boxes, since both vendors forward the program as written ([#1386](https://github.com/qBraid/qBraid/pull/1386))
- Fixed Open Quantum:
  - API rejections now raise a clear `QbraidRuntimeError`. `TERMS_OF_USE_REQUIRED` points at https://www.openquantum.com, including when submitting without an organization; other failures include the HTTP status, error type, and API detail ([#1279](https://github.com/qBraid/qBraid/pull/1279), [#1282](https://github.com/qBraid/qBraid/pull/1282), [#1294](https://github.com/qBraid/qBraid/pull/1294))
  - `get_providers()`, `load_provider()`, and `load_job()` now find the Open Quantum provider ([#1347](https://github.com/qBraid/qBraid/pull/1347))
- Fixed pyQuil conversions:
  - `qasm2 -> pyquil` reordered measurements and split them into one register per bit, which quilc rejects. It is now a direct conversion that keeps instruction order and measures into a single `ro` register ([#1301](https://github.com/qBraid/qBraid/pull/1301))
  - Measurement results came back permuted when a Cirq circuit reached pyQuil through `qasm2` ([#1345](https://github.com/qBraid/qBraid/pull/1345))
  - Every Cirq circuit sent to an Azure Rigetti target failed with `InvalidInputData`; `cirq -> pyquil` now declares the `ro` register Azure requires ([#1348](https://github.com/qBraid/qBraid/pull/1348))
  - `cirq -> pyquil` no longer rounds `CPHASE`/`RZZ` angles to the nearest twelfth of pi, which turned small angles into no-ops ([#1320](https://github.com/qBraid/qBraid/pull/1320))
  - `cirq -> pyquil` converts `cirq.reset` to Quil `RESET`; qudit resets still raise ([#1333](https://github.com/qBraid/qBraid/pull/1333))
  - `pyquil_to_cirq` accepts `RXX`/`RYY`/`RZZ` and angles from a `DECLARE`, including Quil functions such as `SIN(theta)`, and parameterized programs round-trip through `cirq_to_pyquil` ([#1301](https://github.com/qBraid/qBraid/pull/1301), [#1358](https://github.com/qBraid/qBraid/pull/1358))
  - `openqasm3_to_pyquil` passes physical qubits (`x $0;`) through instead of raising `AttributeError`, and no longer pads idle qubits above the highest one in use ([#1286](https://github.com/qBraid/qBraid/pull/1286), [#1301](https://github.com/qBraid/qBraid/pull/1301))
  - Sparse-indexed pyQuil programs now raise an error pointing at the supported qubit-compaction options ([#1291](https://github.com/qBraid/qBraid/pull/1291))
- Measurement instructions now survive conversion between braket, cirq, pyquil, pytket, qiskit, and the OpenQASM dialects. `cirq_to_braket` dropped measurements, `cirq_to_pyquil` and `braket_to_cirq` transposed bit order, and `pytket_to_braket` dropped a classical bit ([#1312](https://github.com/qBraid/qBraid/pull/1312), [#1313](https://github.com/qBraid/qBraid/pull/1313))
- Fixed `transpile(max_path_depth=...)` reporting no conversion path when a qualifying one ranked just below the top candidates ([#1312](https://github.com/qBraid/qBraid/pull/1312))
- Fixed `qasm3 -> cirq` and `qasm2 -> cirq` making every statement after the first in a multi-statement `if` block unconditional ([#1411](https://github.com/qBraid/qBraid/pull/1411))
- Fixed `qasm3_to_braket` silently dropping `delay` instructions; it now raises `QasmError` rather than returning a circuit without the idle time ([#1270](https://github.com/qBraid/qBraid/pull/1270))
- Cirq and PyTKET circuits with unresolved parameters now raise `ProgramConversionError` naming them when converting to Braket or OpenQASM 2, as do PyTKET conversions to PyQIR ([#1373](https://github.com/qBraid/qBraid/pull/1373))
- `cudaq_to_qasm2` now raises `ProgramConversionError` when `cudaq.translate` fails, instead of returning `"{translation failed}"` as the converted program ([#1313](https://github.com/qBraid/qBraid/pull/1313))
- Fixed `qasm2 -> pytket` and `pytket -> qasm2` rejecting classical registers wider than 32 bits; the limit is now 64 ([#1432](https://github.com/qBraid/qBraid/pull/1432))
- Fixed `qbraid.transpiler` failing to import, with `ModuleNotFoundError`, when a conversion's extra is only partly installed, such as `pytket` without its extensions ([#1264](https://github.com/qBraid/qBraid/pull/1264))
- Fixed `ConversionGraph(conversions=[])` building the full default graph instead of an empty one; `reset([])` and `copy()` also honor an empty list ([#1371](https://github.com/qBraid/qBraid/pull/1371))
- Fixed batch counts padding every circuit to the widest register; each circuit now keeps its own width in `BatchResult.data.get_counts()` ([#1330](https://github.com/qBraid/qBraid/pull/1330))
- Fixed `QuantumJob.async_result()` blocking the event loop on every status check and result fetch; both now run in a worker thread ([#1423](https://github.com/qBraid/qBraid/pull/1423))
- Fixed `@cached_method` raising `TypeError` on unhashable or non-JSON-serializable arguments, and sharing cache entries between instances with different credentials. Arguments that cannot be keyed now bypass the cache ([#1244](https://github.com/qBraid/qBraid/pull/1244), [#1284](https://github.com/qBraid/qBraid/pull/1284))
- `QiskitRuntimeProvider` now raises `JobNotFoundError` (404), `AuthorizationError` (401/403), or `RuntimeAPIError`, carrying `status_code` and IBM's error details, instead of a bare `ValueError`. `RuntimeAPIError` subclasses `ValueError`, so existing handlers still work ([#1258](https://github.com/qBraid/qBraid/pull/1258), [#1263](https://github.com/qBraid/qBraid/pull/1263))
- Fixed AWS and IBM jobs silently returning `UNKNOWN` when the vendor reports a status qBraid does not recognize ([#1351](https://github.com/qBraid/qBraid/pull/1351))
- Fixed `BraketDevice.status()` raising `AttributeError` for an online device whose capabilities the installed `amazon-braket-schemas` cannot parse. It now reports `UNAVAILABLE` with a `UserWarning` ([#1407](https://github.com/qBraid/qBraid/pull/1407))
- Fixed `BraketProvider.get_devices` failing entirely when any device lacks a supported program type, such as retired D-Wave hardware; such devices are now skipped ([#1244](https://github.com/qBraid/qBraid/pull/1244))
- Fixed `Result.data.get_counts()` raising `TypeError` for Azure Pasqal jobs ([#1381](https://github.com/qBraid/qBraid/pull/1381))
- Fixed `load_provider()` and `load_job()` returning only base types to static type checkers for Pasqal, Quantinuum, and Rigetti ([#1350](https://github.com/qBraid/qBraid/pull/1350))
- `qbraid.runtime` no longer offers `QirRunner` in tab completion; it has not been exported since [#1175](https://github.com/qBraid/qBraid/pull/1175) ([#1433](https://github.com/qBraid/qBraid/pull/1433))

### Dependencies
- Raised the `qbraid-core` floor from `>=0.3.3` to `>=0.6.13`, needed for compiled programs, job groups (`GroupJobSession.open()` raised `ValidationError` on earlier releases), and the `gst` format ([#1315](https://github.com/qBraid/qBraid/pull/1315), [#1387](https://github.com/qBraid/qBraid/pull/1387), [#1450](https://github.com/qBraid/qBraid/pull/1450))
- Raised the `amazon-braket-sdk` cap from `<1.121.0` to `<1.128.0`, which fixes `KeyError: 'get_ipython'` when importing `braket.aws` with IPython 9.17+. Python 3.10 stays on `1.110.1`, the last release that supports it ([#1362](https://github.com/qBraid/qBraid/pull/1362), [#1406](https://github.com/qBraid/qBraid/pull/1406))
- Relaxed `pulser-core` from `<1.8.0` to `<2.0` in the `pasqal` and `pulser` extras, so `qbraid[pasqal]` installs alongside `pasqal-cloud>=0.23` ([#1316](https://github.com/qBraid/qBraid/pull/1316))
- Capped `oqc-qcaas-client` below `3.23`, which removes a class the OQC device imports ([#1362](https://github.com/qBraid/qBraid/pull/1362))
- Capped `qnexus` below `0.48`: every 0.48.x release fails to import on a clean install ([#1297](https://github.com/qBraid/qBraid/pull/1297))
- Raised the `pyqasm` floor from 1.0.1 to 1.0.2, so a multi-qubit `barrier` becomes one `FENCE` on every allowed version ([#1300](https://github.com/qBraid/qBraid/pull/1300))
- CUDA-Q support moves to `cudaq>=0.14.0,<0.15.0`, and the `cudaq` extra now installs only on Python 3.11+ ([#1143](https://github.com/qBraid/qBraid/pull/1143))

## [0.12.2] - 2026-07-11

### Added
- Added support for Python 3.14: added the `Programming Language :: Python :: 3.14` classifier and 3.14 to the CI test matrices ([#1242](https://github.com/qBraid/qBraid/pull/1242))
- Added an optional `token_provider` to `OpenQuantumSession`, letting a caller supply a per-user access token on demand (`token_provider: () -> (access_token, expires_at_epoch)`) instead of the session minting its own via `client_credentials`. When set, `_fetch_token` calls the provider and `_ensure_token` re-invokes it on near-expiry, so long `wait_for_preparation` waits still get a fresh token; `client_id`/`client_secret` are not required in this mode. Purely additive — the existing `client_credentials` path is unchanged ([#1240](https://github.com/qBraid/qBraid/pull/1240))
- Added `cirq_to_pytket` and `pytket_to_cirq` transpiler conversions (via the `pytket-cirq` extension), giving a direct Cirq <-> PyTKET edge in the conversion graph. ([#1208](https://github.com/qBraid/qBraid/pull/1208))

- Added `pytket_to_pyqir` transpiler conversion (via the `pytket-qir` extension), giving a direct PyTKET -> PyQIR edge in the conversion graph. ([#1208](https://github.com/qBraid/qBraid/pull/1208))

- Added `pyquil_to_qasm3` conversion, providing a direct transpiler edge from pyQuil to OpenQASM 3 (previously only reachable via a lossy multi-hop path through cirq), and completing the pyQuil <-> OpenQASM 3 round trip alongside `openqasm3_to_pyquil` ([#1203](https://github.com/qBraid/qBraid/pull/1203)). ([#1208](https://github.com/qBraid/qBraid/pull/1208))

- QASM conditional (`if`) statement support for Cirq conversions: `qasm2_to_cirq` and `qasm3_to_cirq` now translate classically-controlled (`if (c == val)`) operations into Cirq, backed by a new `normalize_if_blocks` pass that rewrites QASM 3 braced `if` blocks to the single-line form Cirq's parser accepts ([#1183](https://github.com/qBraid/qBraid/pull/1183))
- Added `openqasm3_to_pyquil` conversion, providing a direct, `pyqasm`-backed transpiler edge from OpenQASM 3 to pyQuil (previously only reachable via a lossy multi-hop path through cirq). Supports the standard gate set (incl. modifiers and controlled gates via `pyqasm` decomposition), measurement, `barrier` (→ `FENCE`), `reset` (→ `RESET`), `delay` (→ `DELAY`), and `if (c == 0|1)` classical feedforward (→ `JUMP-WHEN`); declared-but-idle qubits are padded with `I` so the operator dimension matches the source ([#1203](https://github.com/qBraid/qBraid/pull/1203))
- Added `include_retired` parameter to `QbraidProvider.get_devices` method to optionally include retired devices in the device list ([#1201](https://github.com/qBraid/qBraid/pull/1201))

- Added `PasqalProvider`, `PasqalDevice`, and `PasqalJob` classes implementing the qBraid runtime interface for Pasqal Cloud Services (neutral-atom QPUs and emulators, using Pulser as the native IR). ([#1196](https://github.com/qBraid/qBraid/pull/1196))

```python
from pulser import Register, Sequence
from pulser.devices import AnalogDevice
from qbraid.runtime.pasqal import PasqalProvider

provider = PasqalProvider(
    username="you@example.com",
    password="...",
    project_id="...",
)
device = provider.get_device("EMU_FREE")
reg = Register({"q0": (0.0, 0.0)})
sequence = Sequence(reg, AnalogDevice)
job = device.run(sequence, shots=200)
result = job.result()
print(result.data.get_counts())
```

- Added `qasm2_to_qat` and `cirq_to_qat` extras-based conversion functions,
  integrating myQLM (`qat.core.wrappers.circuit.Circuit`) as a new `"qat"`
  program type in the transpiler conversion graph [#1212](https://github.com/qBraid/qBraid/pull/1212).

- Added `qbraid/runtime/rigetti/availability.py` (modeled on `qbraid/runtime/aws/availability.py`) exposing `is_in_maintenance()` and `next_available_time()`, derived from the QCS maintenance calendar. `RigettiDevice` gains `maintenance_calendar()` (the raw RFC 5545 maintenance iCalendar fetched from the QCS REST API `GET /v1/calendars/{id}`) and `availability_window()`, which returns `(is_available, "HH:MM:SS"_until_switch, switch_datetime)` and merges contiguous/overlapping maintenance windows so the reported next-available time is when the device truly leaves maintenance ([#1239](https://github.com/qBraid/qBraid/pull/1239))

### Improved / Modified
- Replaced `logging.getLogger(__name__)` with centralized `from qbraid._logging import logger` in Rigetti, Origin Quantum, and Quantinuum runtime modules ([#1197](https://github.com/qBraid/qBraid/pull/1197))
- Modified `get_devices` and `get_device` methods in `IonQProvider` to use public endpoint access instead of authenticated requests ([#1194](https://github.com/qBraid/qBraid/pull/1194))
- Updated `QbraidProvider.get_devices` method to accept `**kwargs` and pass them through to the underlying `client.list_devices` call ([#1201](https://github.com/qBraid/qBraid/pull/1201))
- Removed the cirq-specific fallback in `transpile` that, on a failed conversion step, round-tripped the cirq intermediate through QASM (`circuit_from_qasm(circuit.to_qasm())`) and retried. This flatten-and-retry is already provided generically by the conversion graph's `cirq -> qasm2 -> target` paths combined with the multi-path retry, making the hardcoded special case redundant (cirq conversion coverage is unchanged) ([#1217](https://github.com/qBraid/qBraid/pull/1217))
- `openqasm3_to_pyquil` now emits native pyQuil two-qubit gates (`CPHASE`, `RXX`, `RYY`, `RZZ`, `XY`, `ISWAP`, `CSWAP`) by keeping them external to `pyqasm.unroll`, instead of expanding them into long `RZ`/`RX`/`CNOT` sequences (e.g. `cp` went from 17 instructions to one `CPHASE`). The results match exactly, including global phase. This also fixes `xy`, which previously raised `Unsupported gate: sxdg` because its decomposition produced an `sxdg` the converter could not handle ([#1224](https://github.com/qBraid/qBraid/pull/1224))

### Fixed
- Fixed `BraketProvider._fetch_resources` (used by `get_tasks_by_tag` and, transitively, `list_jobs(tags=...)`) reading only the first page of the AWS Resource Groups Tagging API. It called `get_resources` once per region with no `PaginationToken` loop, so tag-based task lookups silently capped at ~100 resources and missed matches in accounts with more tagged tasks. It now follows `PaginationToken` until exhausted, returning all matching task ARNs across every page ([#1253](https://github.com/qBraid/qBraid/pull/1253))
- Fixed `QiskitRuntimeProvider._ibm_api_get` serializing list-valued query params via their Python `repr`. It built the query string with `urlencode(params)` (no `doseq`), so a list value such as `tags=["a", "b"]` became the literal `tags=%5B%27a%27%2C+%27b%27%5D` instead of repeated `tags=a&tags=b` params. As a result `list_jobs(tags=[...])` silently matched nothing against the IBM Quantum REST API. Now uses `urlencode(params, doseq=True)`; scalar params are unaffected ([#1252](https://github.com/qBraid/qBraid/pull/1252))
- Fixed a flaky `test_transform_run_input` (IBM runtime tests) that intermittently failed on qiskit >= 2.5 (seen on the 3.10/3.12 CI runners). The test's `FakeDevice` instantiated `GenericBackendV2` without a seed, so its coupling map was randomized per run; ~10% of runs routed the circuit into extra single-qubit gates, breaking the exact `count_ops()` assertion. The fake backend is now seeded for a deterministic coupling map ([#1254](https://github.com/qBraid/qBraid/pull/1254))
- Fixed `RigettiDevice.status()` incorrectly reporting devices as `ONLINE` while under scheduled maintenance (e.g. Cepheus-1-108Q). It previously only checked whether the processor appeared in `list_quantum_processors()` and then always returned `ONLINE`. It now also consults Rigetti's maintenance schedule, returning `UNAVAILABLE` while a maintenance window is in progress (the QCS gateway queues jobs during maintenance), `OFFLINE` when the processor is absent from the catalog, and `ONLINE` otherwise. A calendar lookup/parse failure degrades to `ONLINE` with a logged warning so `status()` never raises on a transient calendar issue ([#1239](https://github.com/qBraid/qBraid/pull/1239))
- Fixed `ConversionGraph.__eq__` raising `TypeError: NotImplemented should not be used in a boolean context` on Python 3.14. It chained `super().__eq__(value)` (which resolves to `object.__eq__` and returns `NotImplemented` for any distinct object) into a boolean `and`; Python 3.14 promotes using `NotImplemented` in a boolean context from a `DeprecationWarning` to a hard error. The redundant `super()` term is removed and the `isinstance` guard leads the structural comparison, which is behaviour-preserving ([#1242](https://github.com/qBraid/qBraid/pull/1242))
- Fixed the qrisp-to-X transpiler coverage benchmark dropping below its accuracy baselines after the qrisp 0.9 release. qrisp 0.9 imports `TYPE_CHECKING` at module scope in `qrisp.circuit.standard_operations` (with no `__all__`), leaking the name into `dir()`; the benchmark's upper-case-name gate enumeration counted it as a non-buildable "gate", producing a guaranteed conversion failure on every target. Enumeration is now restricted to callables, so the leaked constant is ignored; accuracy thresholds are unchanged ([#1241](https://github.com/qBraid/qBraid/pull/1241))
- Fixed test collection failing under pytest 9.1, which promotes "marks applied to fixtures" from a silent no-op into a hard collection error. Four fixtures in the Azure remote test modules stacked `@pytest.mark.skipif(...)` on `@pytest.fixture`, aborting collection of the entire suite. The marks (which pytest never honored on fixtures) are removed and the dependency skip guards moved into the fixture bodies; the consuming tests keep their own `skipif` marks, so behavior is unchanged ([#1241](https://github.com/qBraid/qBraid/pull/1241))
- Fixed `cirq_to_pyquil` raising `TypeError` when converting a `TwoQubitDiagonalGate` (e.g. a pyQuil `CPHASE00`/`CPHASE01`/`CPHASE10` round-tripped through cirq), whose diagonal angles are stored as a complex array: `exponent_to_pi_string` could not build a `Fraction` from a complex value. The angles are now coerced to their real part before formatting ([#1220](https://github.com/qBraid/qBraid/pull/1220))
- `ConversionGraph` now raises `PackageValueError` when the `nodes` argument contains a program type that is neither a registered alias nor an endpoint of one of the graph's conversions, instead of silently adding an unusable isolated node (or silently dropping it when `require_native=True`) ([#1219](https://github.com/qBraid/qBraid/pull/1219))
- Fixed `circuits_allclose` raising `IndexError` instead of returning `False` when the two programs' unitaries have different dimensions (e.g. comparing a measurement-only circuit against a target that drops measurements, yielding an empty unitary). The comparison now short-circuits to `False` on a shape mismatch and only computes the qubit-reversed unitary when `allow_rev_qubits=True`; `unitary_rev_qubits` also raises its documented `ValueError` for non-2D matrices ([#1218](https://github.com/qBraid/qBraid/pull/1218))
- Fixed Cirq → pyQuil transpilation of the `XXPowGate`, `YYPowGate`, `ZZPowGate`, and `SwapPowGate` two-qubit gates for non-integer exponents. The interaction gates were previously decomposed into independent single-qubit rotations, and `SwapPowGate` was emitted as `PSWAP` (a parametric swap-with-phase), both producing a circuit whose unitary did not match the input. The interaction gates now round-trip exactly (including global phase) via `PHASE`/`CPHASE` decompositions, and `SwapPowGate` falls back to cirq's `CNOT`/`RY`/`CPHASE` decomposition. ([#1216](https://github.com/qBraid/qBraid/pull/1216))
- Implemented `remove_idle_qubits` and `reverse_qubit_order` on `PyQuilProgram` (previously inherited base stubs that raised `NotImplementedError`). They remap the program's qubits onto contiguous indices, which also fixes incorrect unitaries for programs acting on non-contiguous qubits and unblocks `circuits_allclose(..., index_contig=True)` for pyQuil targets ([#1215](https://github.com/qBraid/qBraid/pull/1215))
- Removed the intermediate cirq round-trip from the PyTKET transpiler coverage test; it now transpiles each PyTKET source circuit directly to the target and compares with `circuits_allclose(..., index_contig=True)`, which drops idle qubits so the source and target unitaries have matching dimensions ([#1215](https://github.com/qBraid/qBraid/pull/1215))
- Fixed `qasm2_to_cirq` corrupting cirq's shared OpenQASM lexer: the QASM 2 parser assigned a reduced token list onto `cirq.contrib.qasm_import._lexer.QasmLexer.tokens` at import time, stripping the OpenQASM 3 tokens (e.g. `STDGATESINC`) process-wide and causing `qasm3_to_cirq` to raise a ply `LexError` on any QASM 3 parse that followed a `qasm2_to_cirq` call. The reduced token set now lives on a local `QasmLexer` subclass, leaving cirq's class intact ([#1214](https://github.com/qBraid/qBraid/pull/1214))
- Changed the error `OpenQuantumDevice.submit()` raises when the user's Open Quantum account has no associated organization from a bare `ValueError` to `QbraidRuntimeError`, keeping the original `"No organization found for user."` message ([#1247](https://github.com/qBraid/qBraid/pull/1247))
- Fixed a memory/thread-safety leak in `qbraid.runtime.aws.tracker._get_tracker_task_details` where a Braket `Tracker` was registered but never deregistered from Braket's process-global tracking context, which could cause a "Set changed size during iteration" `RuntimeError` during concurrent quantum task submissions; the tracker is now used as a context manager to ensure proper cleanup. ([#1248](https://github.com/qBraid/qBraid/pull/1248))

### Dependencies
- Bumped the `amazon-braket-sdk` upper bound from `<1.111.0` to `<1.121.0` (latest tested: `1.120.0`) in both `pyproject.toml` (`braket` extra) and `requirements-dev.txt` ([#1243](https://github.com/qBraid/qBraid/pull/1243))
- Added `sympy` to the `cirq` extra, since `cirq_qasm_parser` now imports it directly for conditional (`if`) statement parsing (previously only available transitively via `cirq-core`). Left unpinned to mirror `cirq-core`'s own `sympy` requirement ([#1183](https://github.com/qBraid/qBraid/pull/1183))
- Replaced `qiskit-qir` dependency with `qbraid-qir[qiskit]>=0.6.0`; the `qiskit_to_pyqir` conversion now uses `qbraid_qir.qiskit.qiskit_to_qir` instead of the archived `qiskit-qir` package ([#1132](https://github.com/qBraid/qBraid/pull/1132))
- Updated `qbraid-core` requirement from `>=0.3.2,<0.4.0` to `>=0.3.3,<0.4.0` ([#1201](https://github.com/qBraid/qBraid/pull/1201))
- Updated `qiskit-ibm-runtime` optional dependency upper bound from `<0.42` to `<0.46`; replaced deprecated `RuntimeJob` (V1) with `RuntimeJobV2` in `QiskitJob` and updated tests accordingly ([#1131](https://github.com/qBraid/qBraid/pull/1131))
- Added `icalendar>=6.0` and `recurring-ical-events>=3.0` to the `rigetti` extra for RFC 5545 maintenance-calendar parsing and recurrence handling ([#1239](https://github.com/qBraid/qBraid/pull/1239))

## [0.12.1] - 2026-05-17

### Added
- Added `as_batch=True` parameter to `QbraidDevice.submit()` enabling submission of a list of circuits as a single batch job (one API call, one job QRN). `QbraidJob.result()` returns `BatchResult` for batch jobs and a single `Result` for regular jobs. ([#1187](https://github.com/qBraid/qBraid/pull/1187))

  ```python
  from qiskit import QuantumCircuit
  from qbraid.runtime import QbraidProvider
  from qbraid.visualization import plot_histogram

  provider = QbraidProvider()
  device = provider.get_device("qbraid:equal1:sim:bell-1")

  assert device.profile.batch_job_support is True

  bell = QuantumCircuit(2)
  bell.h(0)
  bell.cx(0, 1)
  bell.measure_all()

  ghz = QuantumCircuit(3)
  ghz.h(0)
  ghz.cx(0, 1)
  ghz.cx(1, 2)
  ghz.measure_all()

  job = device.run([bell, ghz], as_batch=True, shots=100)

  result = job.result()  # BatchResult
  print(result.num_circuits)  # 2

  for i, circuit_result in enumerate(result.results):
      print(f"Circuit {i}: {circuit_result.data.get_counts()}")

  batch_counts = result.data.get_counts()

  plot_histogram(batch_counts)
  ```
- Added `OpenQuantumProvider`, `OpenQuantumDevice`, and `OpenQuantumJob` classes implementing the qBraid runtime interface for Open Quantum

  ```python
  from qbraid.runtime.openquantum import OpenQuantumProvider

  # Create SDK key on OpenQuantum.com 
  provider = OpenQuantumProvider(client_id="", client_secret="")
  device = provider.get_device("ionq:forte-1")

  qasm_str = """
  OPENQASM 3.0;
  include "stdgates.inc";

  qubit[2] q;
  bit[2] c;
  h q[0];
  cx q[0], q[1];
  c = measure q;
  """

  job = device.run(qasm_str, shots=100)
  result = job.result()
  print(result.data.get_counts())
  ```

- Added `config.yml`, `provider_integration_request.yml`, `documentation.yml`, and `question.yml` GitHub issue templates, and expanded the existing bug-report and feature-request templates with structured fields (SDK version, affected-area dropdowns, steps/expected/actual splits, feature-area dropdowns, motivation/use-case prompts). The new `config.yml` routes the New Issue picker to the documentation, the qBraid contact page, GitHub Discussions, the security policy, and the contributing guide; `blank_issues_enabled: false` ensures every issue arrives via a template. The new provider-integration template provides a structured on-ramp for the external-contributor pattern that produced the Origin Quantum, Quantinuum, and Rigetti integrations during POSE Phase I ([#1181](https://github.com/qBraid/qBraid/pull/1181))
- Added `py.typed` package data configuration in `pyproject.toml` to mark the package as type-aware ([#1189](https://github.com/qBraid/qBraid/pull/1189))

### Improved / Modified
- Updated README.md to include documentation links for OriginProvider, QuantinuumProvider, and RigettiProvider in the runtime setup instructions ([#1189](https://github.com/qBraid/qBraid/pull/1189))
- Replaced `warnings.warn` with `logger.warning` in `QbraidProvider._get_program_spec` method for to reduce noise in `get_devices()` calls ([#1189](https://github.com/qBraid/qBraid/pull/1189))
- Updated examples submodule to latest commit ([#1189](https://github.com/qBraid/qBraid/pull/1189))

### Removed

- Removed `QirRunner` from native runtime API exports and imports ([#1175](https://github.com/qBraid/qBraid/pull/1175))

### Dependencies

- Updated qbraid-core minimum version requirement from 0.2.3 to 0.3.2 ([#1182](https://github.com/qBraid/qBraid/pull/1182), [#1187](https://github.com/qBraid/qBraid/pull/1187))

## [0.12.0] - 2026-05-01

### Added
- Added `RigettiProvider`, `RigettiDevice`, and `RigettiJob` classes implementing the qBraid runtime interface for Rigetti QCS; auth is handled via `RIGETTI_REFRESH_TOKEN`, `RIGETTI_CLIENT_ID`, and `RIGETTI_ISSUER` env vars or a `QCSClient` passthrough; requires local [quilc](https://github.com/quil-lang/quilc) and [QVM](https://github.com/quil-lang/qvm) binaries for compilation and simulation — install the [Forest SDK](https://qcs.rigetti.com/sdk-downloads) before use ([#1127](https://github.com/qBraid/qBraid/pull/1127))

  ```python
  import pyquil
  import pyquil.gates

  from qbraid.runtime.rigetti import RigettiProvider

  provider = RigettiProvider()
  device = provider.get_device("Ankaa-3")

  # Bell state on qubits 0 and 1, measured into a 2-bit register
  program = pyquil.Program()
  ro = program.declare("ro", "BIT", 2)
  program.inst(pyquil.gates.H(0))
  program.inst(pyquil.gates.CNOT(0, 1))
  program.inst(pyquil.gates.MEASURE(0, ro[0]))
  program.inst(pyquil.gates.MEASURE(1, ro[1]))

  job = device.run(program, shots=100)
  result = job.result()
  print(result.data.get_counts())
  ```
- Added `GroupJobSession` context manager and `GroupResult` container to `qbraid.runtime` for grouping quantum job submissions into a logical group. Jobs submitted via `QbraidDevice.run()` inside an active `GroupJobSession` are automatically tagged with the group's QRN, supporting cross-device and cross-provider groups on qBraid native devices. Supports both `with` context-manager usage and manual `open()`/`close()` for interactive workflows, an optional `max_ttl` (1–86400s) after which the backend auto-closes the group, and an `on_all_complete` callback that fires with aggregated results when the context exits. Also exports `get_active_group` for retrieving the currently active group QRN ([#1140](https://github.com/qBraid/qBraid/pull/1140))

  **Context-manager usage (cross-device group):**

  ```python
  from qbraid.runtime import GroupJobSession, QbraidProvider

  provider = QbraidProvider()

  bell = """
  OPENQASM 3.0;
  include "stdgates.inc";
  qubit[2] q;
  bit[2] c;
  h q[0];
  cx q[0], q[1];
  c = measure q;
  """

  # All jobs inside the context are automatically tagged with the group QRN
  with GroupJobSession(name="Bell State Sweep") as group:
      # Jobs can target different devices and providers within the same group
      device_a = provider.get_device("aws:aws:sim:sv1")
      job1 = device_a.run(bell, shots=100)

      device_b = provider.get_device("aws:aws:sim:tn1")
      job2 = device_b.run(bell, shots=100)

  # Collect results after the group is closed
  results = group.results(timeout=300)
  for job_id, result in results.results.items():
      print(f"{job_id}: {result.data.get_counts()}")
  ```

  **Manual open/close (notebooks and REPL):**

  ```python
  # Useful for notebooks where you don't want a single with block
  group = GroupJobSession(name="interactive")
  group.open()

  # Submit jobs across multiple cells
  job1 = device.run(circuit_1, shots=100)
  job2 = device.run(circuit_2, shots=100)

  # Explicitly close when done submitting
  group.close()
  results = group.results(timeout=300)
  ```

  **Auto-close with Time-to-Live (TTL):**

  ```python
  # Group auto-closes after 60s if not explicitly closed (default: 3600s / 1 hour)
  with GroupJobSession(name="short-lived", max_ttl=60) as group:
      job = device.run(bell, shots=10)
  ```

  **Completion callback:**

  ```python
  # Define a handler for when all jobs finish
  def analyze(results):
      for job_id, result in results.items():
          print(f"{job_id}: {result.data.get_counts()}")

  with GroupJobSession(name="with-callback") as group:
      device.run(bell, shots=100)
      # Register callback; it fires automatically when the context exits
      group.on_all_complete(analyze, timeout=600)
  ```
- Added Quantinuum NEXUS provider integration (`qbraid.runtime.quantinuum`) with `QuantinuumProvider`, `QuantinuumDevice`, and `QuantinuumJob` classes. Supports single-circuit and batch submission via the NEXUS compile + execute pipeline; accepts any program type reachable to pytket via the qBraid transpiler graph. Counts are returned in MSB-first (`BasisOrder.dlo`) ordering for consistency with other qBraid providers. ([#1163](https://github.com/qBraid/qBraid/pull/1163))
  ```python
  from pytket import Circuit
  from qbraid.runtime.quantinuum import QuantinuumProvider

  provider = QuantinuumProvider()  # authentication via `qnx login`

  # List available devices (or fetch one by name)
  devices = provider.get_devices()
  device = provider.get_device("H1-1E")  # emulator

  # Build a Bell state circuit
  circuit = Circuit(2, 2)
  circuit.H(0).CX(0, 1).measure_all()

  # Submit and wait for results
  job = device.run(circuit, shots=1000)
  result = job.result()
  print(result.data.measurement_counts)
  # {'00': 512, '11': 488}
  ```
- Added OriginQ QCloud provider integration (`qbraid.runtime.origin`) with `OriginProvider`, `OriginDevice`, and `OriginJob` classes. Supports single-circuit submission on simulators and QPU backends, and batch submission (`list[QProg]`) on QPU backends. Simulator batch input automatically fans out to individual jobs. ([#1148](https://github.com/qBraid/qBraid/pull/1148))

  ```python
  from pyqpanda3.core import QProg, H, CNOT, measure
  from qbraid.runtime.origin import OriginProvider

  provider = OriginProvider(api_key="YOUR_API_KEY")  # or set ORIGIN_API_KEY env var

  # List available devices
  devices = provider.get_devices()

  # Get a specific simulator device
  device = provider.get_device("full_amplitude")

  # Build a Bell state circuit
  prog = QProg(2)
  q = prog.qubits()
  prog << H(q[0]) << CNOT(q[0], q[1]) << measure(0, 0) << measure(1, 1)

  # Submit and wait for results
  job = device.run(prog, shots=1000)
  job.wait_for_final_state()

  result = job.result()
  print(result.data.get_probabilities())
  # {'00': 0.515, '11': 0.485}
  ```
- Added `pytket_to_qiskit` conversion function in `qbraid.transpiler.conversions.pytket.pytket_extras`, enabling the transpiler graph to route pytket ↔ qiskit directly (previously reachable only via the qasm2 bridge). Gated by `@requires_extras("pytket.extensions.qiskit")`. ([#1163](https://github.com/qBraid/qBraid/pull/1163))
- Added cross-repo integration test workflow (`.github/workflows/cross-repo-test.yml`) and report script (`.github/scripts/parse_test_report.py`) to support testing the qBraid SDK against in-development branches of `qbraid-core` and `pyqasm` before they are released ([#1137](https://github.com/qBraid/qBraid/pull/1137))
- Added `remove_empty_registers` function to `qbraid.passes.qasm` for stripping zero-length register declarations (e.g. `creg c[0];`) from QASM strings
- Added pytest remote tests for QIR simulator device with fixtures for Bell state circuits as both QASM and QIR module formats ([#1136](https://github.com/qBraid/qBraid/pull/1136))
- Added CodeRabbit configuration file (`.coderabbit.yaml`) to disable automatic code review functionality ([#1162](https://github.com/qBraid/qBraid/pull/1162))
- Added `@overload` method signatures to `QbraidDevice.submit` method to provide type hints for single `Program` vs `list[Program]` input types ([#1164](https://github.com/qBraid/qBraid/pull/1164))
- Added `list_jobs` and `get_job` methods to `BraketProvider` for querying AWS Braket quantum tasks; supports filtering by status, device ARN, tags, and cross-region queries when using multiple device ARNs ([#1166](https://github.com/qBraid/qBraid/pull/1166))
- Added `list_jobs` and `get_job` methods to `QiskitRuntimeProvider` for querying IBM Quantum jobs via REST API; includes authentication via API key exchange for IAM tokens, filtering by status/backend/tags/date range, and pagination support ([#1166](https://github.com/qBraid/qBraid/pull/1166))

### Improved / Modified
- Updated Azure Quantum provider to be compatible with `azure-quantum>=3.6.0`: replaced private `_current_availability` attribute access with public `current_availability` property on `Target`; simplified `AzureQuantumProvider.__init__` to accept only an optional `Workspace` (removed `credential` parameter) ([#1125](https://github.com/qBraid/qBraid/pull/1125))
- Added `ccx` → `ccnot` gate mapping in QASM3-to-Braket conversion
- Updated PennyLane-to-QASM2 conversion to use `pennylane.to_openqasm()` module-level function, replacing the removed `QuantumTape.to_openqasm()` instance method ([#1130](https://github.com/qBraid/qBraid/pull/1130))
- Added credential validation check in Azure Quantum test workspace fixture to skip tests when `resource_id` or `credential` are not fully configured ([#1135](https://github.com/qBraid/qBraid/pull/1135))
- Added skip marker to `test_submit_qasm2_to_quantinuum` due to Quantinuum emulator usage quota exceeded ([#1136](https://github.com/qBraid/qBraid/pull/1136))
- Added device status checks to QIR simulator remote tests (`test_qir_simulator_qasm_circuit` and `test_qir_simulator_qir_module`) to skip when device is not `ONLINE` ([#1150](https://github.com/qBraid/qBraid/pull/1150))
- Simplified `test_qasm3_to_braket_error_includes_detail` test by removing reset case and converting from parametrized test to single case testing only the `c3x` undefined gate error ([#1161](https://github.com/qBraid/qBraid/pull/1161))
- Modernized type annotations throughout `qbraid.runtime` by replacing `Optional[]` and `Union[]` with PEP 604 syntax using `|` operator ([#1164](https://github.com/qBraid/qBraid/pull/1164))
- Fixed OpenQASM 3 to CUDA-Q conversion to promote integer gate parameters to floating-point values, preventing incorrect integer inference in rotation angles. ([#1171](https://github.com/qBraid/qBraid/pull/1171))
- Improved `qbraid.runtime.aws` and `qbraid.runtime.ibm` modules with lazy imports using `__getattr__` to reduce initialization overhead ([#1166](https://github.com/qBraid/qBraid/pull/1166))

### Deprecated
- `AzureQuantumJob._make_estimator_result` and `OutputDataFormat.RESOURCE_ESTIMATOR` are deprecated; the `microsoft.resource-estimates.v1` output format is no longer emitted by azure-quantum >= 3.x. These will be removed in v0.12 ([#1125](https://github.com/qBraid/qBraid/pull/1125))

### Fixed
- Fixed pyqpanda3-to-QASM2 conversion emitting invalid `creg c[0]` declarations, which caused downstream parsers to reject the output and broke round-trip conversions (e.g. `cirq → pyqpanda3 → cirq`)
- Fixed azure-quantum version mismatch in development requirements to align with package optional dependency constraints ([#1135](https://github.com/qBraid/qBraid/pull/1135))
- Fixed classical bit collisions in Braket `pad_measurements` method by detecting internal collisions, padding collisions, and out-of-range indices; rebases existing measures to sequential indices when necessary to ensure valid QASM output ([#1160](https://github.com/qBraid/qBraid/pull/1160))
- Fixed `BraketQuantumTask._get_partial_measurement_qubits_from_tags` to return `None` and log warning when tag qubits are missing from result measurements, preventing crashes during result processing ([#1160](https://github.com/qBraid/qBraid/pull/1160))
- Fixed `QbraidJob.result` method to handle failed jobs by creating a `qbraid_core.services.runtime.schemas.Result` with empty `resultData` instead of calling `get_job_result`, preventing crashes when processing failed job results ([#1164](https://github.com/qBraid/qBraid/pull/1164))

### Dependencies
- Updated `azure-quantum` optional dependency from `>=2.0,<2.3` to `>=3.6.0,<4.0`; removed `azure-identity` from the `azure` extra ([#1125](https://github.com/qBraid/qBraid/pull/1125))
- Bumped `pyqasm` minimum version from `>=0.5.0` to `>=1.0.1` ([#1126](https://github.com/qBraid/qBraid/pull/1126))
- Updated `pennylane` optional dependency from `<0.43` to `>=0.43` ([#1130](https://github.com/qBraid/qBraid/pull/1130))
- Updated `pytket-braket` requirement from `<0.46,>=0.30` to `>=0.30,<0.47` in braket optional dependency and development requirements ([#1111](https://github.com/qBraid/qBraid/pull/1111))
- Updated `azure-quantum` development requirement from `>=2.0,<2.3` to `>=3.6.0,<4.0` in `requirements-dev.txt` ([#1135](https://github.com/qBraid/qBraid/pull/1135))
- Updated `cudaq` optional dependency from `>=0.9.0` to `>=0.9.0,<0.14.0` in the `cudaq` extra and development requirements ([#1139](https://github.com/qBraid/qBraid/pull/1139))
- Updated `qbraid-core` requirement from `>=0.2.3,<0.3.0` to `>=0.2.3,<0.4.0` to support expanded version range ([#1166](https://github.com/qBraid/qBraid/pull/1166))

## [0.11.1] - 2026-02-24

### Added
- Added `IonQJob.cost()` method to retrieve job cost information from the IonQ API ([#1121](https://github.com/qBraid/qBraid/pull/1121))

### Improved / Modified
- Updated IonQ provider to use v0.4 API, including support for multi-circuit jobs, updated job status mappings (`running` → `started`), and enhanced measurement probability transformations ([#1121](https://github.com/qBraid/qBraid/pull/1121))
- Added `degraded` status handling for IonQ devices ([#1121](https://github.com/qBraid/qBraid/pull/1121))
- Refactored `QbraidJob.result()` to use `qbraid_core.services.runtime.schemas.Result` directly: removed dependency on `ExperimentMetadata` classes, added single `ResultData.from_object(result, experiment_type)` that builds from the core Result’s `resultData`, and pass `time_stamps` and `cost` through as Result details instead of metadata dump ([#1123](https://github.com/qBraid/qBraid/pull/1123))
- Refactored `ResultData` subclasses to handle API camelCase keys (`measurementCounts`, `numSolutions`, etc.) in their `from_dict` implementations; `GateModelResultData.from_dict` now uses `.get()` and a known-keys filter instead of mutating a copy ([#1123](https://github.com/qBraid/qBraid/pull/1123))
- QASM3-to-Braket conversion now supports QASM3 strings with physical qubits via a try/except workaround when PyQASM validation or transform fails ([#1123](https://github.com/qBraid/qBraid/pull/1123))

### Removed
- Removed `qbraid.runtime.experiment` module (`ExperimentMetadata`, `GateModelExperimentMetadata`, `AnnealingExperimentMetadata`, `AhsExperimentMetadata`) and related tests; native job results now rely on the core Result schema and `ResultData.from_object` only ([#1123](https://github.com/qBraid/qBraid/pull/1123))

### Fixed
- Fixed IonQ job submission to use updated API field names (`target` → `backend`) and proper job type specification ([#1121](https://github.com/qBraid/qBraid/pull/1121))
- Fixed error mitigation parameter handling for IonQ jobs, now correctly nested under `settings` ([#1121](https://github.com/qBraid/qBraid/pull/1121))

### Dependencies
- Add upper bound on `pulser-core` and `pulser-simulation` dev dependencies to >=1.4.0,<1.7.0 ([#1122](https://github.com/qBraid/qBraid/pull/1122))
- Increased upper bound on `qbraid-qir` dependency from <=0.5.0 to <=0.5.1 ([#1123](https://github.com/qBraid/qBraid/pull/1123))

## [0.11.0] - 2026-02-08

## Improved / Modified

Introduced several changes primarily focused on standardizing program serialization using the new `Program` schema from `qbraid-core`, refactoring the analog/ahs program modules, and updating dependencies for compatibility with qBraid Platform V2:

- All `serialize` methods in program classes (`analog`, `annealing`, `gate_model`, etc.) now return a `Program` object from `qbraid_core.services.runtime.schemas`, replacing custom dictionary formats. This ensures a consistent API for program submission across all quantum program types.
- The `ahs` module has been renamed to `analog`, with all relevant class and import names updated (e.g., `AHSEncoder` → `AnalogHamiltonianEncoder`). This includes file renames and updates to `__init__.py`, ensuring clarity and alignment with terminology.
- The `ExperimentType`, `JobStatus`, and `DeviceStatus` enums are now imported directly from `qbraid_core`, removing the local definition and reducing duplication.

### Dependencies
- Upgraded to `qbraid-core>=0.2.0` to support qBraid Platform migration to V2 endpoints. See [migration guide](https://docs.qbraid.com/v2/api-reference/rest/migration).

## [0.10.2] - 2026-02-08

### Deprecated
- Deprecated qBraid V1 quantum jobs endpoints in favor of new V2 endpoints. See the [API migration guide](https://docs.qbraid.com/v2/api-reference/rest/migration).

**Which SDK version do I need?**

| Use case | Install |
|----------|--------|
| Access legacy jobs (read results from a downloaded JSON file) | `pip install qbraid==0.10.2` |
| Submit new quantum jobs through qBraid | `pip install qbraid>=0.11.0` |

**Accessing legacy jobs:** Download your jobs data from https://account-v2.qbraid.com/quantum-jobs, then use qBraid-SDK 0.10.2 to load and inspect results:

```python
from qbraid.runtime import QbraidProvider, QbraidJob

provider = QbraidProvider(legacy_jobs_path="/path/to/legacy-qbraid-jobs.json")

job = QbraidJob("qbraid_device_id-jovyan-qjob-123abcmel6e9scpfm1zg", client=provider.client)

print(job.status())
# <COMPLETED: 'job has successfully run'>

result = job.result()

print(result.details["metadata"]["openQasm"])
# 'OPENQASM 2.0;\ninclude "qelib1.inc";\n\nqreg q[1];\ncreg c[1];\n\nmeasure q[0] -> c[0];'

print(result.data.get_counts())
# {'0': 99, '1': 1}
```

**Submitting new jobs:** As of February 8th, job submission via the native *QbraidProvider* requires qBraid-SDK 0.11.0 or later. Versions below 0.11.0 can no longer submit jobs to qBraid devices.

These changes apply only to job submission and management via the qBraid API. The AWS, Azure, IonQ, and OQC runtime providers are unaffected.

Read more: [qBraid V2 platform migration](https://docs.qbraid.com/home/migration).

## [0.10.1] - 2026-01-13

### Added
- Added `AzureQuantumDevice.avg_queue_time()` method which returns int average queue time in min ([#1097](https://github.com/qBraid/qBraid/pull/1097))

### Improved / Modified
- Added a transformation for programs targeting IonQ devices, converting all `i` gates to `rz(0)`. This transformation is useful because IonQ devices do not support the identity gate directly. ([#1102](https://github.com/qBraid/qBraid/pull/1102))
- Updated number of shots used in Amazon Braket remote tests to minimum of 100 to match new lower bound of providers like IonQ (enforced by AWS, server-side) ([#1089](https://github.com/qBraid/qBraid/pull/1089))
- Updated QASM2 to QASM3 transpiler weight from 0.7 to 1.0 to reflect improved conversion reliability. ([#1082](https://github.com/qBraid/qBraid/pull/1082))
- For Amazon Braket devices, users can now use environment variables to define region name (`"AWS_REGION"`) and endpoint url (`"BRAKET_ENDPOINT"`). This is useful when an application wraps over qBraid and does not have direct access to qBraid Provider class or AwsSession class. ([#1100](https://github.com/qBraid/qBraid/pull/1100))

### Removed
- Removed `qbraid-core[runner]` dependency from `qbraid[qir]` extra. The only additional package that was being installed was `psutil` in order to support a function that tracks memory usage during a subprocess call to `qir-runner`. But people are mainly interested in this "extra" for the `qbraid-qir` conversions, and since this is outside of that scope, better to take it out and keep the dependencies lean. ([#1083](https://github.com/qBraid/qBraid/pull/1083))

### Fixed
- Fixed `OQCDevice.get_next_window()` method with more robust ISO datetime string handling ([#1097](https://github.com/qBraid/qBraid/pull/1097))
- Fixed `BraketQuantumTask.result()` to correctly handle `AnalogHamiltonianSimulationQuantumTaskResult` given the fact the partial measurement qubits aren't applicable to that job/result type. ([#1097](https://github.com/qBraid/qBraid/pull/1097))
- Fixed OQC runtime tests by padding the date-time month/day with leading zero to ensure valid ISO format ([#1103](https://github.com/qBraid/qBraid/pull/1103))

### Dependencies
- Updated `qbraid-core` requirement from >=0.1.39 to >=0.1.44,<0.2.0 ([#1108](https://github.com/qBraid/qBraid/pull/1108))

## [0.10.0] - 2025-10-14

### Improved / Modified
- Support circuits that use non-contiguous qubit indices on IonQ device and simulators through Amazon Braket. A measurement is added to every unused qubit up to the max qubit index. The results are filtered such that it only returns the results for the original measurements. ([#1059](https://github.com/qBraid/qBraid/pull/1059))
- Change project license from GPL-3.0 to Apache-2.0. ([#1064](https://github.com/qBraid/qBraid/pull/1064))

### Dependencies
- Updated `cirq-core` and `cirq-ionq` requirements from >=1.3,<1.6 to >=1.3,<1.7 ([#1063](https://github.com/qBraid/qBraid/pull/1063))

## [0.9.10] - 2025-09-16

### Improved / Modified
- Updated the `QasmParser` and transpilation from Cirq to PyQuil to be compatible with Cirq 1.5. Also, added testing for new behavior in Cirq 1.5.([#1049](https://github.com/qBraid/qBraid/pull/1049))

### Dependencies
- Updated `cirq-core` and `cirq-ionq` requirements from >=1.3,<1.5 to >=1.3,<1.6 ([#1049](https://github.com/qBraid/qBraid/pull/1049))
- Update `qiskit-ibm-runtime` dependency from `>=0.25.0,<0.42` to `>=0.39.0,<0.42` ([#1052](https://github.com/qBraid/qBraid/pull/1052))

## [0.9.9] - 2025-09-01

### Added
- Added opaque `runtime_options` (dict) argument to `QbraidDevice.submit()` to include in job payload ([#1017](https://github.com/qBraid/qBraid/pull/1017))
- Added `Equal1SimulationMetadata` and `Equal1SimulatorResultData` classes to support processing of Equal 1 simulator v0.2.2 job data including base64 encoded "compiledOut" ([#1017](https://github.com/qBraid/qBraid/pull/1017))

### Improved / Modified
- Skip remote Azure provider tests that now require payed plan ([#1024](https://github.com/qBraid/qBraid/pull/1024))
- Adds support for partial measurements on IonQ and Amazon Braket devices by automatically padding circuits with measurements on all qubits while tracking and filtering results to show only the originally measured qubits. ([#1028](https://github.com/qBraid/qBraid/pull/1028))
- Replaced `execution_mode` and `device_name` fields in the `Equal1SimulationMetadata` class with `ir_type` and `noise_model` to match data returned by Equal1 simulator v0.3.0 ([#1035](https://github.com/qBraid/qBraid/pull/1035))
- Moved decoding logic from `Equal1SimulatorResultData` class to the `Equal1SimulationMetadata` schema, ensuring that compiled outputs are automatically decoded when metadata is instantiated. For `equal1_simulator` jobs, the `base64` decoded compiled output will now be accessible from a `Result` object as follows ([#1040](https://github.com/qBraid/qBraid/pull/1040)):

```python
result = job.result()

compiled_output = result.details['metadata']['compiledOutput']
```

### Deprecated

### Removed
- Removed `benchmarking` module from `tests` as not relevant or used ([#1026](https://github.com/qBraid/qBraid/pull/1026))

### Fixed
- Fixed bug that returned a single job instead of a list of jobs after batch job submission in the native provider runtime for QuEra Aquila using Bloqade Analog ([#1026](https://github.com/qBraid/qBraid/pull/1026))
- Fixed the `boto3.client` initialization by adding the region_name parameter in `_get_partial_measurement_qubits_from_tags` method ([#1034](https://github.com/qBraid/qBraid/pull/1034))
- Fixed bug that resulted in `AttributeError: 'NoneType' object has no attribute 'service'` when checking `BraketDevice.availability_window()`. Now ensures that `AwsDevice.properties` is defined using `refresh_metadata()` before proceeding with availability check. ([#1041](https://github.com/qBraid/qBraid/pull/1041))

### Dependencies
- Reset Cirq dependency extra upper-bound to <1.5 ([#1026](https://github.com/qBraid/qBraid/pull/1026))
- Updated `pyqasm` requirement from >=0.3.2,<0.5 to >=0.5.0,<0.6.0 ([#1032](https://github.com/qBraid/qBraid/pull/1032))
- Updated `pennylane` requirement from <0.42 to >=0.42.3,<0.43 ([#1034](https://github.com/qBraid/qBraid/pull/1034))

## [0.9.8] - 2025-07-22

### Improved / Modified

- Removed legacy `pkg_resources` logic for loading entry points (`qbraid._entrypoints`), as support for Python 3.9 has been dropped and the project now requires Python 3.10 or higher. ([#1002](https://github.com/qBraid/qBraid/pull/1002))
- Populated basis gates property in profile of AWS Braket provider device ([#1003](https://github.com/qBraid/qBraid/pull/1003))
- Emit a `UserWarning` instead of raising a `ValueError` when checking for the sum of result probabilities from job to be equal
to 1 ([#1004](https://github.com/qBraid/qBraid/pull/1004)).
- House keeping updates ([#1012](https://github.com/qBraid/qBraid/pull/1012))
  - Removed deprecated modules (`qbraid.programs.circuits`, `qbraid.runtime.qiskit`, and `qbraid.runtime.braket`)
  - Updated readme, contributing, citation, and various project config files.
- Updated `QiskitRuntimeProvider` default channel to `ibm_quantum_platform` in preparation for the sunsetting of the IBM Quantum channel in favor of IBM Cloud. See `qiskit-ibm-runtime` updated instructions for [account setup](https://github.com/Qiskit/qiskit-ibm-runtime/blob/0.40.1/README.md#account-setup). ([#1011](https://github.com/qBraid/qBraid/pull/1011))
- Implemented `autoqasm_to_qasm3` conversion extra in transpiler for support of AutoQASM to QASM3 conversion. Added `"autoqasm"` program type to program registry. ([#1013](https://github.com/qBraid/qBraid/pull/1013))

### Fixed

- Fixed handling of IBM job results for different creg names. Specifically, generalized `measurements()` and `get_counts()` methods in `QiskitGateModelResultBuilder` to account for mixed classical register names, and for classical register names other than "c" and "meas". ([#1011](https://github.com/qBraid/qBraid/pull/1011))

### Dependencies

- Updated `qiskit-ibm-runtime` requirement from <0.39,>=0.25.0 to >=0.25.0,<0.41 ([#991](https://github.com/qBraid/qBraid/pull/991))
- Updated `pydantic` requirement from >2.0.0 to >2.0.0,<=2.11.1 ([#991](https://github.com/qBraid/qBraid/pull/991))
- Remove `qiskit-qir` (deprecated) from `qbraid[qir]` dependency extras ([#1001](https://github.com/qBraid/qBraid/pull/1001))
- Updated `amazon-braket-sdk` requirement from >=1.83.0,<1.94.0 to >=1.83.0,<1.96.0 ([#1018](https://github.com/qBraid/qBraid/pull/1018))

## [0.9.7] - 2025-06-13

### Added

- Added `CudaQKernel.serialize` method that converts cudaq program to QIR string for `run_input` compatible format for `QbraidDevice.submit`. ([#972](https://github.com/qBraid/qBraid/pull/972))
- Added support for batch jobs for devices from Azure provider. The `AzureQuantumDevice.submit` method now accepts single and batched `qbraid.programs.QPROGRAM` inputs. ([#985](https://github.com/qBraid/qBraid/pull/985))
- Added `ax_margins` argument to `plot_conversion_graph` to prevent possible clipping. ([#993](https://github.com/qBraid/qBraid/pull/993))

### Improved / Modified

- Updated `TimeStamps` schema to auto-compute `executionDuration` from `createdAt` and `endedAt` if not explicitly provided. ([#983](https://github.com/qBraid/qBraid/pull/983))
- Enhanced `TimeStamps` to accept both `datetime.datetime` objects for `createdAt` and `endedAt` (previously only accepted ISO-formatted strings). ([#983](https://github.com/qBraid/qBraid/pull/983))
- Added a `measurement_probabilties` argument to the `GateModelResultData` class. ([#988](https://github.com/qBraid/qBraid/pull/988))

### Removed

- Removed `queue_position` from result details, as it is always `None` and not applicable. ([#983](https://github.com/qBraid/qBraid/pull/983))

### Fixed

- Fixed lazy importing bug in `plot_histogram` method ([#972](https://github.com/qBraid/qBraid/pull/972))
- Fixed bug which caused all `braket` conversions to be unavailable if `cirq` was not installed due to an eager top-level import in `braket_to_cirq.py` which should have been done lazily ([#982](https://github.com/qBraid/qBraid/pull/982))
- Made Pulser unit test version-agnostic to support any installed Pulser version. ([#983](https://github.com/qBraid/qBraid/pull/983))
- Fixed the bug that included unregistered program type in `ConversionGraph`. ([#986](https://github.com/qBraid/qBraid/pull/986))

### Dependencies

- Migrated to `setuptools>=77` due to TOML-table based `project.license` deprecation in favor of SPDX expression in compliance with [PEP 639](https://peps.python.org/pep-0639) ([#973](https://github.com/qBraid/qBraid/pull/973))
- Bumped `qbraid-core` dependency to v0.1.39 ([#975](https://github.com/qBraid/qBraid/pull/975))

## [0.9.6] - 2025-05-02

### Added

- Added `QbraidJob.async_result()` to support async result retrieval using `await`. ([#945](https://github.com/qBraid/qBraid/pull/945))
- Added `QbraidDevice.set_target_program_type`, allowing you to set a specific `ProgramSpec` (from `TargetProfile`) alias as the default ([#952](https://github.com/qBraid/qBraid/pull/952)). For example, if a device supports both "qasm2" and "qasm3", you can now restrict transpilation to one format:

```python
from qbraid.runtime import IonQProvider

provider = IonQProvider()

device = provider.get_device("simulator")

device.metadata()["runtime_config"]["target_program_type"] # ['qasm2', 'qasm3']

device.set_target_program_type("qasm2")

device.metadata()["runtime_config"]["target_program_type"] # 'qasm2'
```

However the original `TargetProfile.program_spec` value remains frozen:

```python
device.profile.program_spec
# [<ProgramSpec('builtins.str', 'qasm2')>,
#  <ProgramSpec('builtins.str', 'qasm3')>]
```

- Added support for Pasqal devices through the `AzureQuantumProvider` with `pulser` program type ([#947](https://github.com/qBraid/qBraid/pull/947)). For example:

```python
import numpy as np
import pulser
from azure.quantum import Workspace
from qbraid.runtime import AzureQuantumProvider

connection_string = "[Your connection string here]"
workspace = Workspace.from_connection_string(connection_string)

provider = AzureQuantumProvider(workspace=workspace)

input_data = {}

qubits = {
    "q0": (0, 0),
    "q1": (0, 10),
    "q2": (8, 2),
    "q3": (1, 15),
    "q4": (-10, -3),
    "q5": (-8, 5),
}
register = pulser.Register(qubits)

sequence = pulser.Sequence(register, pulser.DigitalAnalogDevice)
sequence.declare_channel("ch0", "rydberg_global")

amp_wf = pulser.BlackmanWaveform(1000, np.pi)
det_wf = pulser.RampWaveform(1000, -5, 5)
pulse = pulser.Pulse(amp_wf, det_wf, 0)
sequence.add(pulse, "ch0")

device = provider.get_device("pasqal.sim.emu-tn")

job = device.run(sequence, shots=1)

job.wait_for_final_state()

job.status()  # <COMPLETED: 'job has successfully run'>

result = job.result()

result.data.get_counts()  # {'100110': 1}
```

- Added support for transpiling between [pyqpanda3](https://pyqpanda-toturial.readthedocs.io/) and QASM2 with `pyqpanda3` program type ([#963](https://github.com/qBraid/qBraid/pull/963))

### Improved / Modified

- Prepped tests for supporting `qiskit>=2.0` ([#955](https://github.com/qBraid/qBraid/pull/955))
- Updated the `qbraid.runtime.aws.BraketProvider` to include an `aws_session_token` during initialization. Users can now choose to supply their temporary AWS credentials instead of permanent account secrets to access AWS - ([#968](https://github.com/qBraid/qBraid/pull/968))

```python
from qbraid.runtime.aws import BraketProvider

aws_access_key = "YOUR_TEMP_ACCESS_KEY"
aws_secret_key = "YOUR_TEMP_SECRET_KEY"
aws_session_token = "YOUR_CURRENT_SESSION_TOKEN"

provider = BraketProvider(aws_access_key, aws_secret_key, aws_session_token)
print(provider.get_devices())

# [<qbraid.runtime.aws.device.BraketDevice('arn:aws:braket:us-west-1::device/qpu/rigetti/Ankaa-3')>,
#  <qbraid.runtime.aws.device.BraketDevice('arn:aws:braket:us-east-1::device/qpu/quera/Aquila')>,
#  ...]
```

### Removed

- Removed the `strict=False` parameter from the `pydantic_core.core_schema.union_schema()` calls in the `__get_pydantic_core_schema__` method(s) in `qbraid.runtime.schemas.base`. `strict` parameter no longer included in the `pydantic-core` API for that method as of release [v0.2.30](https://github.com/pydantic/pydantic-core/releases/tag/v2.30.0), PR [#1638](https://github.com/pydantic/pydantic-core/pull/1638). ([#946](https://github.com/qBraid/qBraid/pull/946))

### Fixed

- Fixed Amazon Braket remote test by changing catch `JobStateError` to `TimeoutError` ([#948](https://github.com/qBraid/qBraid/pull/948))
- Fixed upper bound of html length check in pytket circuit drawer test ([#950](https://github.com/qBraid/qBraid/pull/950))
- Fixed simulator check for Azure target profiles ([#956](https://github.com/qBraid/qBraid/pull/956))

### Dependencies

- Added `pydantic-core` to project requirements ([#946](https://github.com/qBraid/qBraid/pull/946))
- Updated `pyqasm` dependency to `>=0.3.2, <0.4.0` ([#964](https://github.com/qBraid/qBraid/pull/964))

## [0.9.5] - 2025-03-26

### Added

- Added `qbraid.runtime.get_providers()` and corresponding `qbraid.runtime.PROVIDERS` which is a list of the provider aliases that can be passed to the `qbraid.runtime.load_job()`function. ([#887](https://github.com/qBraid/qBraid/pull/887))

```python
>>> from qbraid.runtime import PROVIDERS
>>> print(PROVIDERS)
['aws', 'azure', 'ibm', 'ionq', 'oqc', 'qbraid']
```

- Added bin script + logic in version bump workflow to automatically update `CITATION.ff` ([#915](https://github.com/qBraid/qBraid/pull/915))
- Added a workflow for deploying to GitHub Pages on release publication or manual dispatch. ([#917](https://github.com/qBraid/qBraid/pull/917))
- Added `pytest.skip` statements to Azure remote tests to skip them when the relevant device is not online. ([#934](https://github.com/qBraid/qBraid/pull/934))

### Improved / Modified

- Disabled validation step in remote (native) IonQ runtime test when constructing `IonQDict` via `qiskit-ionq` ([#915](https://github.com/qBraid/qBraid/pull/915))
- Enabled loading `azure.quantum.Workspace` from `AZURE_QUANTUM_CONNECTION_STRING` environment variable in `AzureQuantumProvider` class ([#915](https://github.com/qBraid/qBraid/pull/915))
- Populated basis gates property in profile of IBM Quantum provider backends ([#930](https://github.com/qBraid/qBraid/pull/930))
- Adjusted docs side navigation search styling for better alignment. ([#917](https://github.com/qBraid/qBraid/pull/917))
- Added support for interpreting `zz` as a QIS gate in `openqasm3_to_ionq` and refactored `determine_gateset` accordingly ([#917](https://github.com/qBraid/qBraid/pull/917))
- Modified `openqasm3_to_ionq` to emit warning instead of raise error when circuits contains measurements. ([#917](https://github.com/qBraid/qBraid/pull/917))
- Set 20 minute timeout for daily github actions workflow ([#919](https://github.com/qBraid/qBraid/pull/919))
- Temporarily skip remote OQC tests because the QCaaS servers will be offline until March 17, 2025. ([#931](https://github.com/qBraid/qBraid/pull/931))
- Updated `QiskitRuntimeProvider` class with better docstring annotations for specifying either `ibm_quantum` or `ibm_cloud` channel ([#933](https://github.com/qBraid/qBraid/pull/933))
- `QuantumJob.wait_for_final_state` now raises `TimeoutError` on timeout instead of `JobStateError` ([#943](https://github.com/qBraid/qBraid/pull/943))
- Updated job ID type annotations to support both `str` and `int` (for compatibility with QUDORA) ([#943](https://github.com/qBraid/qBraid/pull/943))
- Updated `qbraid._logging` so that `logging.basicConfig` is only set if `LOG_LEVEL` environment variable is defined. ([#943](https://github.com/qBraid/qBraid/pull/943))

### Removed

- Removed `qasm3_drawer` function in favor of `pyqasm.draw` ([#943](https://github.com/qBraid/qBraid/pull/943))

### Fixed

- Updated `bump-version.yml` to track `qbraid/_version.py` instead of `pyproject.toml`. ([#917](https://github.com/qBraid/qBraid/pull/917))
- Fixed bug where `BraketQuantumTask._task.arn` undefined if instaniated without `AwsQuantumTask` object ([#917](https://github.com/qBraid/qBraid/pull/917))
- Fixed bug where doing `repr(result)` would cause `result.details['opeQasm']` to be set to `...` ([#919](https://github.com/qBraid/qBraid/pull/919))
- Loosened relative tolerance for `distribute_counts` function in requiring probs to sum to 1 from default 1e-9 to 1e-7 ([#933](https://github.com/qBraid/qBraid/pull/933))

### Dependencies

- Updated qBraid-CLI dependency to >= 0.10.0 ([#915](https://github.com/qBraid/qBraid/pull/915))
- Migrated from `bloqade` to `bloqade-analog` ([#920](https://github.com/qBraid/qBraid/pull/920))
- Added `pyqasm[visualization]` to optional dependencies ([#943](https://github.com/qBraid/qBraid/pull/943))

## [0.9.4] - 2025-02-20

### Added

- Added `qibo` to dynamic `QPROGRAM_REGISTRY` imports ([#891](https://github.com/qBraid/qBraid/pull/891))
- Fixed `plt.show` / `plt.save_fig` bug in `plot conversion_graph` ([#893](https://github.com/qBraid/qBraid/pull/893))
- Added [IonQ Forte Enterpres](https://ionq.com/quantum-systems/forte-enterprise) devices to `IonQProvider` runtime tests ([#894](https://github.com/qBraid/qBraid/pull/894))
- Added `CudaQKernel` class to support `cudaq.PyKernel` as "native" program type ([#895](https://github.com/qBraid/qBraid/pull/895))
- Added `qibo_to_qasm2` conversion to transpiler ([#895](https://github.com/qBraid/qBraid/pull/895))
- Added `stim` to dynamic `QPROGRAM_REGISTRY` imports and `stim_to_cirq` conversion to transpiler ([#895](https://github.com/qBraid/qBraid/pull/895))
- Added `Qasm2KirinString` metatype to support qasm2 strings adapted for QuEra kirin qasm parser through qBraid native runtime. ([#896](https://github.com/qBraid/qBraid/pull/896))
- Added `translate` functions as alias for `transpile`, but also that can chain multiple conversions together ([#899](https://github.com/qBraid/qBraid/pull/899)). For example:

```python
from qbraid import translate

circuit_out = translate(circuit_in, "qasm3", "braket", "cirq")
```

- Added logger `DEBUG` statements to QuantumDevice that track with the steps in job submission runtime ([#906](https://github.com/qBraid/qBraid/pull/906))
- Expanded list of natively supported hardware vendors to include Rigetti, OQC, and IQM ([#906](https://github.com/qBraid/qBraid/pull/906))
- Added `qbraid.runtime.load_provider` function to allow instantiating provider via a single interface using entrypoints based on provider name ([#906](https://github.com/qBraid/qBraid/pull/906))

```python
from qbraid.runtime import load_provider, QbraidProvider

provider = load_provider("qbraid")
assert isintance(provider, QbraidProvider)

# follows suit for 'aws', 'ibm', 'oqc', 'azure', 'ionq', etc.
```

### Improved / Modified

- Updated conversion graph and `QPROGRAM_REGISTRY` on README.md ([#891](https://github.com/qBraid/qBraid/pull/891))
- Improved `plot_runtime_conversion_scheme` by removing edges not within `ConversionScheme.max_path_depth` ([#893](https://github.com/qBraid/qBraid/pull/893))
- Updated native runtime `QbraidProvider` and `QbraidDevice` to support list of `ProgramSpec` loaded from API "runInputTypes" of type `list[str]` instead of single "runPackage" of type `str`. ([#896](https://github.com/qBraid/qBraid/pull/896))
- Updated `qasm3_to_ionq`: no longer need to check if `pyqasm` is installed as it is now a core project dependency ([#905](https://github.com/qBraid/qBraid/pull/905))

### Fixed

- Handling of empty counts dict in `format_counts` pre-processing function ([#899](https://github.com/qBraid/qBraid/pull/899))
- Skipping NEC remote tests if device is not online ([#899](https://github.com/qBraid/qBraid/pull/899))

## [0.9.3] - 2025-01-27

### Added

- Added `cudaq` to `QPROGRAM_REGISTRY` dynamic import list ([#882](https://github.com/qBraid/qBraid/pull/882))
- Added `qiskit_ionq` conversion to transpiler and refactored `IonQDevice._apply_qiskit_ionq_conversion` accordingly ([#882](https://github.com/qBraid/qBraid/pull/882))
- Added `qbraid.runtime.load_job` function that uses entrypoints to load provider job class and create instance with job id ([#883](https://github.com/qBraid/qBraid/pull/883))

```python
from qbraid.runtime import load_job

qbraid_native_job = load_job("<job_id>", "qbraid") # qbraid.runtime.QbraidJob
qbraid_braket_task = load_job("<task_arn>", "aws") # qbraid.runtime.BraketQuantumTask
...
```

- Added `QuantumProgram.serialize` method to streamline creation of `ProgramSpec` classes in `QbraidProvider` ([#883](https://github.com/qBraid/qBraid/pull/883))

### Improved / Modified

- Switched all `QbraidJob` sub-classes to only require `job_id` as positional argument, and any other args that used to be required for auth can now be loaded with credentials from environment variables ([#883](https://github.com/qBraid/qBraid/pull/883))
- Allow some minimum tolerance when checking for the sum of result probabilities from job to be equal to 1 ([#889](https://github.com/qBraid/qBraid/pull/889))

### Fixed

- Updated plot conversion graph test to account for rustworkx v0.16.0 release ([#880](https://github.com/qBraid/qBraid/pull/882))

## [0.9.2] - 2025-01-23

### Added

- Added `id` gate to list of supported IonQ gates (but is still skipped in `IonQDict` conversion step) ([#880](https://github.com/qBraid/qBraid/pull/880))
- Added `qiskit-ionq` integration into `IonQDevice.run` method so that if user has `qiskit-ionq` installed, we just go directly through their native `qiskit.QuantumCircuit` $\rightarrow$ `IonQDict` conversion rather than using our own. ([#880](https://github.com/qBraid/qBraid/pull/880))

```python
from qiskit import QuantumCircuit

from qbraid.runtime import IonQProvider
from qbraid.programs.gate_model.ionq import GateSet


circuit = QuantumCircuit(1)
circuit.u(0.1, 0.2, 0.3, 0)

provider = IonQProvider()
device = provider.get_device("simulator")

job = device.run(circuit, shots=100, gateset=GateSet.NATIVE, ionq_compiler_synthesis=False)
```

If `qiskit-ionq` not installed, the above code will fail. But with `qiskit-ionq` installed, it will work.

### Improved / Modified

- Improved `IonQDevice.transform` method with try/except logic using `pyqasm.unroll` ([#880](https://github.com/qBraid/qBraid/pull/880))

### Fixed

- Fixed type checking in transpiler `weight` and `requires_extras` annotations / decorators ([#880](https://github.com/qBraid/qBraid/pull/880))

## [0.9.1] - 2025-01-14

### Added

- Added support for OpenQASM 3.0 to CUDA-Q kernel transpilation ([#857](https://github.com/qBraid/qBraid/pull/857)). Usage example:

```python
In [1]: from qbraid.transpiler.conversions.openqasm3 import openqasm3_to_cudaq
In [2]: program = """
   ...: OPENQASM 3.0;
   ...: include "stdgates.inc";
   ...: qubit q;
   ...: bit b;
   ...: h q;
   ...: b = measure q;
   ...: """

In [3]: print(openqasm3_to_cudaq(program))
module attributes {quake.mangled_name_map = {__nvqpp__mlirgen____nvqppBuilderKernel_YA8BX8A573 = "__nvqpp__mlirgen____nvqppBuilderKernel_YA8BX8A573_PyKernelEntryPointRewrite"}} {
  func.func @__nvqpp__mlirgen____nvqppBuilderKernel_YA8BX8A573() attributes {"cudaq-entrypoint"} {
    %0 = quake.alloca !quake.veq<1>
    %1 = quake.extract_ref %0[0] : (!quake.veq<1>) -> !quake.ref
    call @__nvqpp__mlirgen____nvqppBuilderKernel_X4UUVQL2OR(%1) : (!quake.ref) -> ()
    %measOut = quake.mz %1 name "" : (!quake.ref) -> !quake.measure
    return
  }
  func.func @__nvqpp__mlirgen____nvqppBuilderKernel_X4UUVQL2OR(%arg0: !quake.ref) {
    quake.h %arg0 : (!quake.ref) -> ()
    return
  }
}
```

- Introduced `max_attempts` parameter in `random_circuit` function ([#871](https://github.com/qBraid/qBraid/pull/871))
- Added `prepare` as `RuntimeOption` field in `QuantumDevice` ([#871](https://github.com/qBraid/qBraid/pull/871))
- Added `validate_for_gateset` method in `IonQProgram` ([#871](https://github.com/qBraid/qBraid/pull/871))

### Improved / Modified

- Changed `QuantumDevice.to_ir` method to `QuantumDevice.prepare` ([#871](https://github.com/qBraid/qBraid/pull/871))
- Updated `remove_idle_qubits` function for updated `qiskit` version ([#871](https://github.com/qBraid/qBraid/pull/871))
- Incorporated `SamplerV2` and job / result primitives for qiskit migration ([#871](https://github.com/qBraid/qBraid/pull/871))

### Fixed

- Fixed `random_circuit` function so that when specifying `ionq`, the resulting program only uses gates supported by IonQ. ([#871](https://github.com/qBraid/qBraid/pull/871))
- Qiskit migration fixes ([#876](https://github.com/qBraid/qBraid/pull/876)):
  - fix num args passed to `SamplerV2.run`
  - raise `NotImplementedError` for `QiskitJob.queue position()` if not available
  - Account for `DataBin` pub result data type `c` attribute instead of `meas`

## [0.9.0] - 2024-12-19

### Added

- Added testing code coverage for custom `rzz`, `u3`, and `u2` for Cirq $\rightarrow$ PyQuil ([#862](https://github.com/qBraid/qBraid/pull/862))

### Improved / Modified

- Vastly reduced size of `qbraid.passes.qasm`, `qbraid.programs.gate_model.qasm2` and `qbraid.programs.gate_model.qasm3` modules as a result of `pyqasm` integration. ([#808](https://github.com/qBraid/qBraid/pull/808))
- Restricted PyPI publish jobs to specific actors for better security and maintainability. ([#862](https://github.com/qBraid/qBraid/pull/862))
- Updated `MANIFEST.in` to refine file inclusion/exclusion and enhanced `pyproject.toml` by adjusting dependencies and aligning with `requirements.txt`. ([#862](https://github.com/qBraid/qBraid/pull/862))
- Enhanced qbraid transpiler QASM2 to Cirq for external gate handling, and updated custom Cirq `RZZGate` to use radians convention to more closely match cirq API. ([#862](https://github.com/qBraid/qBraid/pull/862))

### Removed

- Dropped support for Python 3.9 ([#808](https://github.com/qBraid/qBraid/pull/808))

### Fixed

- Removed Python 3.9 from daily test matrix ([#862](https://github.com/qBraid/qBraid/pull/862))
- Fixed OQC test edge case datetime bug ([#862](https://github.com/qBraid/qBraid/pull/862))

### Dependencies

- Integrated `pyqasm` as project dependency. ([#808](https://github.com/qBraid/qBraid/pull/808))

## [0.8.10] - 2024-12-13

### Fixed

- Fixed type annotations for constraint parameters to support nested lists and mixed types, such as list[list[str]] and list[list[Union[str, int]]] in qbraid/runtime/schemas/experiment.py.([#859](https://github.com/qBraid/qBraid/pull/859)) [[1]](diffhunk://#diff-a7087c56dd9323acc4777f8bc0bfab64908f18a93e9e6e6fa8abdb663da8fbfaL236-R244) [[2]](diffhunk://#diff-a7087c56dd9323acc4777f8bc0bfab64908f18a93e9e6e6fa8abdb663da8fbfaL259-R266)
- Updates to tests: Modified the test_qubo_solve_params_model function to reflect the updated types for the constraint parameters in tests/runtime/test_schemas.py.

### Added

- Added `p` to `z` gate name mapping to `openqasm3_to_ionq` conversion ([#854](https://github.com/qBraid/qBraid/pull/854))
- Added `preflight` parameter to the `submit` method and to the `RuntimeJobModel` class ([#856](https://github.com/qBraid/qBraid/pull/856))
- Added remote test for native IonQ runtime ([#856](https://github.com/qBraid/qBraid/pull/856))
- Added `distribute_counts` function to adjust probabilistic counts ensuring the total equals the number of shots. ([#858](https://github.com/qBraid/qBraid/pull/858))
- Added support for controlled gates in `openqasm3_to_ionq` conversion ([#858](https://github.com/qBraid/qBraid/pull/858)):

```text
cx, cy, cz, crx, cry, crz, ch, ccnot, cs, csi, ct, cti, cv, cvi
```

### Improved / Modified

- Unit tests that require the `pyqir` dependency are now automatically skipped if pyqir is not installed. ([#846](https://github.com/qBraid/qBraid/pull/846))
- Renamed the function `replace_gate_name` to `replace_gate_names` and updated its implementation to accept a dictionary of gate name mappings instead of individual old and new gate names. (`qbraid/passes/qasm/compat.py`) ([#854](https://github.com/qBraid/qBraid/pull/854))
- Updated the `IonQDevice.transform` method to replace gate names in the input using the newly defined `IONQ_GATE_MAP` before loading and transforming the program ([#855](https://github.com/qBraid/qBraid/pull/855))
- Updated gate naming conventions in `IONQ_QIS_GATES` list for consistency with [IonQ supported gates API](https://docs.ionq.com/api-reference/v0.3/writing-quantum-programs#supported-gates) ([#856](https://github.com/qBraid/qBraid/pull/856))
- Updated the `rebase` function to include `gate_mappings` and `case_sensitive` parameters for gate name replacement.([#856](https://github.com/qBraid/qBraid/pull/856))
- Updated the `rebase` function to handle gate mappings with predicates. ([#858](https://github.com/qBraid/qBraid/pull/858))
- Refactored gate mappings and added validation for gate parameters and qubit counts in `openqasm3_to_ionq` conversion ([#858](https://github.com/qBraid/qBraid/pull/858))
- Integrated `distribute_counts` function in `convert_to_counts` method in `IonQJob` ([#858](https://github.com/qBraid/qBraid/pull/858))

### Fixed

- Fixed `nec_vector_annealer` remote test by generalizing solutions (results) check ([#852](https://github.com/qBraid/qBraid/pull/852))

## [0.8.9] - 2024-12-06

### Added

- Added "new" classes to the relevant runtime module scopes ([#843](https://github.com/qBraid/qBraid/pull/843)):

  - `qbraid.schemas`: `AhsExperimentMetadata` model, `USD` and `Credits` classes
  - `qbraid.runtime`: `ValidationLevel` enum
  - `qbraid.runtime.native`: Device-specific `ResultData` subclasses

- Added `plot_runtime_conversion_scheme` function to visualize the conversion graph and the target program types for a specific device. This enhancement clarifies which program types are available as input when submitting a quantum job to a particular device. See usage example below. ([#845](https://github.com/qBraid/qBraid/pull/845))

```python
from qbraid.runtime import QbraidProvider
from qbraid.visualization import plot_runtime_conversion_scheme

provider = QbraidProvider()

device = provider.get_device("qbraid_qir_simulator")

device.update_scheme(max_path_depth=1)

plot_runtime_conversion_scheme(device, legend=True)
```

- Display seed in bottom left corner of conversion graph if `plot_conversion_graph` called with `legend=True` ([#849](https://github.com/qBraid/qBraid/pull/849))

### Improved / Modified

- Made remote tests for `QbraidDevice("nec_vector_annealer")` more robust ([#843](https://github.com/qBraid/qBraid/pull/843))
- Updated doc string & improved type hinting of `qbraid.load_program` ([#849](https://github.com/qBraid/qBraid/pull/849))

### Fixed

- Resolved an issue where passing `bloqade.builder.assign.BatchAssign` to `QbraidDevice("quera_aquila")` caused the transpile step to incorrectly wrap its output list in another list, leading to errors in `QuantumDevice.validate` and `QuantumDevice.to_ir`. The native `QbraidDevice` class now adapts when the transpile input is a single object but the output is a list, properly iterating through the sub-batch for final submission. ([#843](https://github.com/qBraid/qBraid/pull/843))

## [0.8.8] - 2024-11-25

### Added

- Added support for specifying different `quera_qasm_simulator` backends in the `QbraidDevice.run` method using the "backend" keyword argument (e.g., "cirq", "cirq-gpu") ([#836](https://github.com/qBraid/qBraid/pull/836))
- Add native runtime support for AHS experiment types, specifically for QuEra Aquila device ([#837](https://github.com/qBraid/qBraid/pull/837))
- Added `QbraidJob.queue_position()` method ([#838](https://github.com/qBraid/qBraid/pull/838))

### Improved / Modified

- Enhanced type hinting for the `Result.data` property by leveraging a custom `typing.TypeVar`, enabling automatic adaptation to the specific `ResultData` subclass being accessed. ([#836](https://github.com/qBraid/qBraid/pull/836))
- Improved type annotations and updated runtime test cases / structure ([#837](https://github.com/qBraid/qBraid/pull/837))
- Updated validators for `AhsExperimentMetadata` pydantic model/schema ([#838](https://github.com/qBraid/qBraid/pull/838))

## [0.8.7] - 2024-11-21

### Improved / Modified

- `OQCDevice.transform()` method now removes "include" statements from qasm strings, as they are not supported by the OQC cloud. ([#831](https://github.com/qBraid/qBraid/pull/831))
- Extended `OQCDevice.get_next_window()` to fallback and attempt to extract next (or current) start window from `OQCClient.get_qpu_execution_estimates()` if `OQCClient.get_next_window()` raises an exception (e.g. for non-AWS windows). Now can return next widow `datetime` for Toshiko QPU. ([#831](https://github.com/qBraid/qBraid/pull/831))
- Updated `OQCDevice.submit()` to so that we no longer explicitly set the `CompilerConfig` defaults and rather leave optional arguments as `None` if not provided. ([#831](https://github.com/qBraid/qBraid/pull/831))

### Removed

- Removed `qbraid.passes.compat.rename_qasm_registers()`. Function did not work properly, and is no longer even needed for OQC runtime as submission format is now `qasm3`, not `qasm2`. ([#831](https://github.com/qBraid/qBraid/pull/831))

## [0.8.6] - 2024-11-11

### Added

- Registered "qubo" coefficients program type under `qbraid.programs.typer.QuboCoefficientsDict` ([#820](https://github.com/qBraid/qBraid/pull/820))
- Added option to create a `ConversionGraph` using only specific nodes ([#822](https://github.com/qBraid/qBraid/pull/822))
- Added option to include all registered program types in `ConversionGraph`, even if they don't have any supported conversions ([#822](https://github.com/qBraid/qBraid/pull/822))
- Added method that maps all nodes in a `ConversionGraph` to their corresponding `ExperimentType` ([#822](https://github.com/qBraid/qBraid/pull/822))
- Added option to `ConversionGraph` while only showing nodes matching given `ExperimentType` value(s) ([#822](https://github.com/qBraid/qBraid/pull/822))

```python
from qbraid import ConversionGraph, ExperimentType

graph = ConversionGraph(nodes=["qasm2", "qasm3", "qubo"], include_isolated=True)

for alias, exp_type in graph.get_node_experiment_types().items():
    print(alias, exp_type.value)

graph.plot(experiment_type=ExperimentType.GATE_MODEL)
```

- Added conditional for OQC device `OFFLINE` status when unavailable + outside live window ([#826](https://github.com/qBraid/qBraid/pull/826))
- Added units for OQC device pricing (USD) ([#826](https://github.com/qBraid/qBraid/pull/826))

### Improved / Modified

- Separated runtime device `transform` and `to_ir` logic into separate steps ([#819](https://github.com/qBraid/qBraid/pull/819))
- Updated runtime validation step to handle program batches and not re-warn for device-related checks ([#819](https://github.com/qBraid/qBraid/pull/819))
- Updated runtime device transpile method and target profile to allow for lists of `ProgramSpec` ([#819](https://github.com/qBraid/qBraid/pull/819))
- Updated native runtime logic for NEC vector annealer to support "qubo" program spec type. Offset argument / attribute removed from `qbraid.programs.annealing.Problem`. `QbraidDevice.run` flow now derives "offset" paramater from `params` argument (of type `QuboSolveParams`, now required). This allows a more straightfoward procedure (with more visiblity) when submitting programs from `pyqubo.Module`. See code example below. ([#820](https://github.com/qBraid/qBraid/pull/820))

```python
from qbraid import QbraidProvider
from qbraid.runtime.schemas import QuboSolveParams

s1, s2, s3, s4 = [pyqubo.Spin(f"s{i}") for i in range(1, 5)]
H = (4 * s1 + 2 * s2 + 7 * s3 + s4) ** 2
model = H.compile()
qubo, offset = model.to_qubo()

params = QuboSolveParams(offset=offset)

provider = QbraidProvider()

device = provider.get_device("nec_vector_annealer")

job = device.run(qubo, params=params)
```

- IonQ multicircuit jobs and input data format field added explicitly ([#825](https://github.com/qBraid/qBraid/pull/825))
- OQC provider url + timeout params added to `__init__`, and target profile updates to include new device metadata fields returned by `OQCClient`, particularly in relation to Toshiko QPU ([#825](https://github.com/qBraid/qBraid/pull/825))
- Updated `random_circuit` function to use transpiler to consider all possible random circuit generators package funcs starting from the one with the closest conversion path to the specified target package. Reverses the logic of `ConversionGraph.get_sorted_closest_targets` with new function `ConversionGraph.get_sorted_closest_sources()` ([#829](https://github.com/qBraid/qBraid/pull/829))

### Fixed

- Fixed `qasm2_to_qasm3()` conversion error cause by `qbraid/transpiler/conversions/qasm2/qelib_qasm3.qasm` not being included in `MANIFEST.in` ([#825](https://github.com/qBraid/qBraid/pull/825))
- Fixed docs CSS so stable/latest words show up (previously white and blended into the background so weren't visible) ([#826](https://github.com/qBraid/qBraid/pull/826))

### Dependencies

- Updated `pyqasm` optional dependency to `0.0.3` ([#824](https://github.com/qBraid/qBraid/pull/824))
- Updated `oqc-qcass-client` optional dependnecy to `3.11.0` ([#826](https://github.com/qBraid/qBraid/pull/826))

## [0.8.5] - 2024-10-31

### Added

- Updates for interfacing with IonQ devices from `QbraidProvider` including error mitigation field (to support `debias` parameter) for run method and basis gates set included in target profile ([#817](https://github.com/qBraid/qBraid/pull/817))

### Improved / Modified

- Updated examples submodule and added note to contributing doc about how to do so ([#817](https://github.com/qBraid/qBraid/pull/817))

## [0.8.4] - 2024-10-29

### Added

- Added support for [IonQ native gates](https://docs.ionq.com/guides/getting-started-with-native-gates) (gpi/gpi2/ms/zz) for `qasmX_to_ionq()` conversions ([#807](https://github.com/qBraid/qBraid/pull/807))
- Expanded `QuantumDevice.metadata()` to include average queue time field if provided, instead of (or in addition to) pending jobs ([#807](https://github.com/qBraid/qBraid/pull/807))
- Added device characterization data to `IonQDevice.profie` ([#807](https://github.com/qBraid/qBraid/pull/807))

### Improved / Modified

- Added pydantic schema to define the possible Qubo solve params available for submissions to the NEC vector annealer device ([#788](https://github.com/qBraid/qBraid/pull/788))
- Improved clarity of GitHub issue template bug report prompts ([#791](https://github.com/qBraid/qBraid/pull/791))
- Combined `qasm2` and `qasm3` modules in `qbraid.passes` to allow splitting `qbraid.programs.gate_model.qasm` into `qasm2` and `qasm3` sub-modules to maintain program type alias consistency ([#805](https://github.com/qBraid/qBraid/pull/805))
- Improved `IonQDevice.submit` method by explicitly list all available runtime parameters as optional args, included `preflight` bool to get cost in USD without actually submitting job ([#807](https://github.com/qBraid/qBraid/pull/807))
- `qbraid.runtime.native` schema + provider + profile updates for IonQ including basis gates (include native), program validation (no meas), and optional pricing (for when variable) ([#809](https://github.com/qBraid/qBraid/pull/809))
- Improved openqasm3 to ionq conversion error handling, error messages, and logging ([#814](https://github.com/qBraid/qBraid/pull/814))

### Fixed

- Fixed native runtime bug: failure to raise exception if `qbraid-qir` not installed for "qbraid_qir_simulator" device. Now warns at provider level and raises in run method if transform fails ([#801](https://github.com/qBraid/qBraid/pull/801))
- Fixed bug in `qbraid.passes.qasm.convert_qasm_pi_to_decimal()` where `gpi` and `gpi2` gate defs were being subbed with pi decimal value. Fix is not perfect but will work for most cases. ([#812](https://github.com/qBraid/qBraid/pull/812))

### Dependencies

- Added `pyqasm` as optional dependency extra for IonQ ([#807](https://github.com/qBraid/qBraid/pull/807))

## [0.8.3] - 2024-10-09

### Added

- Added `AnnealingResultData` class to `qbraid.runtime` module to represent annealing results. ([#768](https://github.com/qBraid/qBraid/pull/768))
- Added `NECVectorAnnealerResultData` class to `qbraid.runtime.native` module to represent NEC vector annealer results. ([#768](https://github.com/qBraid/qBraid/pull/768))
- Added `AnnealingExperimentMetadata` class to `qbraid.runtime.schemas` module to represent annealing experiment metadata. ([#768](https://github.com/qBraid/qBraid/pull/768))
- Added `NECVectorAnnealerExperimentMetadata` class to `qbraid.runtime.schemas` module to represent NEC vector annealer experiment metadata. ([#768](https://github.com/qBraid/qBraid/pull/768))
- Added mock data and methods to `test.resources` module to support testing of annealing and NEC vector annealing results. ([#768](https://github.com/qBraid/qBraid/pull/768))
- Link to `examples` repo ([#778](https://github.com/qBraid/qBraid/pull/778))

### Improved / Modified

- Updated the ExperimentType enum to change the value of ANNEALING from "quantum_annealing" to "annealing" to better reflect the general nature of experiments. ([#768](https://github.com/qBraid/qBraid/pull/768))
- Updated `QbraidJob.result` method to return `AnnealingResultData` or `NECVectorAnnealerResultData` instances for annealing and NEC vector annealer experiments, respectively. ([#768](https://github.com/qBraid/qBraid/pull/768))
- Added a test case for the NEC Vector Annealer workflow in , including job submission and result retrieval. ([#768](https://github.com/qBraid/qBraid/pull/768))
- Added unit tests for `AnnealingResultData`, `NECVectorAnnealerResultData`, and `AnnealingExperimentMetadata` classes. ([#768](https://github.com/qBraid/qBraid/pull/768))
- PR compliance workflow that checks that `CHANGELOG.md` is updated with each PR, and if not, issues a reminder ([#772](https://github.com/qBraid/qBraid/pull/772))
- Workflow to bump semantic version in `_version.py` ([#773](https://github.com/qBraid/qBraid/pull/773))
- Changed `qbraid.runtime.NoiseModel` from an `Enum` to a `dataclass` and introduced `qbraid.runtime.NoiseModelSet` to manage multiple `NoiseModel` instances. An `Enum` was too restrictive since its values are fixed, so a more flexible structure was needed for loading noise model data from an API. Using a dataclass allows storing brief descriptions of noise models. `NoiseModelSet` ensures naming consistency and provides easy add, remove, and get operations for provider classes. ([#773](https://github.com/qBraid/qBraid/pull/773))
- Make noise models optional in `DeviceData` schema ([#784](https://github.com/qBraid/qBraid/pull/784))

```python
from qbraid.runtime.noise import NoiseModel, NoiseModelSet

ideal_model = NoiseModel("ideal", "Ideal noise model for simulations")
custom_model = NoiseModel("custom", "Custom noise model with specific parameters")

models = NoiseModelSet()
models.add(ideal_model)
models.add(custom_model)

retrieved_model = models.get("ideal")
print(f"Retrieved model: {retrieved_model.name} - {retrieved_model.description}")

models.add("ideal", "Updated ideal model", overwrite=True)

for name, model in models.items():
    print(f"{name}: {model.description}")

models.remove("custom")
```

- Moved `ExperimentType` enum into `qbraid.programs` ([#777](https://github.com/qBraid/qBraid/pull/777))
- Renamed `qbraid.programs.circuits` to `qbraid.programs.gate_model` to match enum value ([#777](https://github.com/qBraid/qBraid/pull/777))

### Fixed

- Fixed spelling error of `test_quera_simulator_workflow` in `test.test_device` module. ([#768](https://github.com/qBraid/qBraid/pull/768))

## [0.8.2] - 2024-09-30

### Improved / Modified

- Improved `IonQJob.status` and added overriding `IonQJob.metadata` method that uses status caching and refreshes all job metadata when in non-terminal state. ([#765](https://github.com/qBraid/qBraid/pull/765))
- Improved `QbraidJob.cancel` method so more accurately indicate whether job cancel request was successful or not ([#766](https://github.com/qBraid/qBraid/pull/766))
- Modified output JSON format of `QbraidJob.metadata` to mirror that of the `qbraid.runtime.schemas.RuntimeJobModel` ([#766](https://github.com/qBraid/qBraid/pull/766))

### Dependencies

- Update amazon-braket-sdk requirement from <1.88.0,>=1.83.0 to >=1.83.0,<1.89.0 ([#767](https://github.com/qBraid/qBraid/pull/767))

## [0.8.1] - 2024-09-26

### Added

- Added `ValidationLevel` int enum that controls whether the behavior of runtime `QuantumDevice.validate` method, allowing either `NONE`, `WARN`, or `RAISE` ([#762](https://github.com/qBraid/qBraid/pull/762))
- Added `NoiseModelWrapper` class that allows dynamically setting the value of the `NoiseModel.Other` enum ([#762](https://github.com/qBraid/qBraid/pull/762))
- Added `DeviceData` schema to improve the way we process JSON device data recieved from the qBraid API ([#762](https://github.com/qBraid/qBraid/pull/762))

### Improved / Modified

- Added optional `RuntimeOptions` argument to `QuantumDevice` class to enable overriding default options upon instantiation ([#762](https://github.com/qBraid/qBraid/pull/762))
- Added `RuntimeOptions.merge` method to allow combining to options objects with preference to the values and/or validators of either ([#762](https://github.com/qBraid/qBraid/pull/762))
- Organized all pydantic schemas used in qBraid runtime under (new) module `qbraid.runtime.schemas` ([#762](https://github.com/qBraid/qBraid/pull/762))

### Fixed

- Fixed `pkg_resources` import error bug. Not shipped with Python > 3.9, so needed lazy import ([#762](https://github.com/qBraid/qBraid/pull/762))

### Dependencies

- Update qbraid-core requirement from >=0.1.22 to >=0.1.24 ([#762](https://github.com/qBraid/qBraid/pull/762))
- Added [ipympl](https://matplotlib.org/ipympl/) to `qbraid[visualization]` extras to allow enhance matplotlib animations with `flair-visual` ([#762](https://github.com/qBraid/qBraid/pull/762))

## [0.8.0] - 2024-09-23

### Added

- Added `qbraid.programs.typer` module containing custom types (`Qasm2StringType` and `Qasm3StringType`) that can be used instead of `str` for more accurate static typing, as well as instance variables (`Qasm2String` and `Qasm3String`) that can be used for `isinstance` checks against both OpenQASM 2 and 3 strings ([#745](https://github.com/qBraid/qBraid/pull/745))
- Added `qbraid.runtime.enums.NoiseModel` enum for various noise model options that we may support on managed simulators in the future. This is not a supported feature just yet, so this enum is really just a placeholder. ([#745](https://github.com/qBraid/qBraid/pull/745))
- Added `qbraid.runtime.azure` module with `AzureQuantumProvider` class to enable access to QPUs and simulators from IonQ, Quantinuum, and Rigetti, as well as the Microsoft resource estimator, using Azure credentials ([#723](https://github.com/qBraid/qBraid/pull/723))
- Added `qbraid.programs.typer.QbraidMetaType` custom type instances e.g. `IonQDict`, `BaseQasmInstanceMeta` ([#752](https://github.com/qBraid/qBraid/pull/752))
- Added `qbraid.runtime.Options` for more control over transpile, transform, and validation steps ([#752](https://github.com/qBraid/qBraid/pull/752))
- Added `QbraidProvider.estimate_cost` method to enable getting the estimated number of qBraid credits it will cost to run a quantum job on a given device ([#754](https://github.com/qBraid/qBraid/pull/754))

```python
from azure.quantum import Workspace

from qbraid.runtime.azure import AzureQuantumProvider

workspace = Workspace(...)

provider = AzureQuantumProvider(workspace)

device = provider.get_device("quantinuum.sim.h1-1sc")

circuit = """
OPENQASM 2.0;
include "qelib1.inc";
qreg q[3];
creg c0[3];
h q[0];
cx q[0], q[1];
cx q[1], q[2];
measure q[0] -> c0[0];
measure q[1] -> c0[1];
measure q[2] -> c0[2];
"""

job = device.run(circuit, shots=100)
job.wait_for_final_state()

result = job.result()
counts = result.measurement_counts()

print(counts) # {"000": 100}
```

### Improved / Modified

- Updated construction of `TargetProfile` in `QbraidProvider` to populate provider from API instead of defaulting to fixed value 'qBraid'. ([#744](https://github.com/qBraid/qBraid/pull/744))
- Generalized native runtime submission flow to pave the way for support of new devices apart from the QIR simulator. Updated various routines including creating target profile and constructing payload so they are no longer specific to just the `qbraid_qir_simulator`, but can be adapted to new devices that come online fairly quickly. ([#745](https://github.com/qBraid/qBraid/pull/745))
- Defined azure runtime program specs for devices based on provider / input data format ([#752](https://github.com/qBraid/qBraid/pull/752))
- Moved IonQ dict "transform" from IonQ provider into transpiler conversions to be accessible from azure provider as well ([#752](https://github.com/qBraid/qBraid/pull/752))
- Updated `qbraid.runtime.JobStatus` enum to support displaying custom status message if/when available ([#752](https://github.com/qBraid/qBraid/pull/752))
- Updated the `qbraid.runtime.provider.QuantumProvider` methods `get_device` and `get_devices` to now cache the results, speeding up subsequent calls. Users still have ability to bypass this cache by using a `bypass_cache` argument. ([#755](https://github.com/qBraid/qBraid/pull/755))

```python
import time

from qbraid.runtime.native import QbraidProvider

qbraid_provider = QbraidProvider()

start = time.time()
qbraid_devices = qbraid_provider.get_devices() # equivalent to bypass_cache=True
stop = time.time()

print(f"Original time: {stop - start:.6f} seconds")  # 0.837230 seconds

start_cache = time.time()
devices_cached = qbraid_provider.get_devices(bypass_cache=False)
stop_cache = time.time()

print(f"Cached time: {stop_cache - start_cache:.6f} seconds")  # 0.000117 seconds
```

**Unified Result class**

- Refactored runtime provider result handling: the `qbraid.runtime.QuantumJob.result` method now returns a unified `qbraid.runtime.Result` type, providing a consistent interface across all quantum device modalities. Specific result types (e.g., `GateModel`, `AHS`) are represented by the abstract `qbraid.runtime.ResultData` class, with each instance corresponding to a `qbraid.runtime.ExperimentType` (e.g., `GATE_MODEL`, `AHS`, etc.). Experiment-specific methods, such as retrieving measurement counts, are now accessed through the `Result.data` attribute, while general metadata (`job_id`, `device_id`, `success`) remains easily accessible through the `Result` class. This strikes a balance between the structured yet overly nested `qiskit.result.Result` and the disconnected result schemas in `braket.task_result`. See examples below for usage. ([#756](https://github.com/qBraid/qBraid/pull/756))

```python
# Example 1: Gate Model Experiment via QbraidProvider

from qbraid.runtime import QbraidProvider, GateModelResultData

provider = QbraidProvider()
job = provider.get_device("qbraid_qir_simulator").run(circuit, shots=1000)
result = job.result()

# Unified access to metadata and experiment-specific data
print(f"device_id: {result.device_id}, job_id: {result.job_id}, success: {result.success}")
print(result.data.get_counts())  # e.g., {"00": 486, "11": 514}
```

```python
# Example 2: AHS Experiment via BraketProvider

from qbraid.runtime.aws import BraketProvider
from qbraid.runtime import AhsResultData, AhsShotResult

provider = BraketProvider()
job = provider.get("arn:aws:braket:us-east-1::device/qpu/quera/Aquila").run(ahs_program, shots=1000)
result = job.result()

# Unified access to metadata and experiment-specific data
print(f"device_id: {result.device_id}, job_id: {result.job_id}, success: {result.success}")
print(result.data.measurements)  # List of AhsShotResult instances
```

- Improved the `qbraid.transpiler.conversions.qasm2.qasm2_to_ionq` method by adding support for registers in quantum gate arguments. See example below - ([#771](https://github.com/qBraid/qBraid/pull/771))

```python
from qbraid.transpiler.conversions.qasm2 import qasm2_to_ionq

qasm_str = """
OPENQASM 2.0;
include "qelib1.inc";
qreg q[3];
x q[0];
y q;
"""

print(qasm2_to_ionq(qasm_str))
```

outputs -

```python
{'qubits': 3, 'circuit': [{'gate': 'x', 'target': 0},
                          {'gate': 'y', 'target': 0},
                          {'gate': 'y', 'target': 1},
                          {'gate': 'y', 'target': 2}]}
```

### Deprecated

- `result.measurement_counts()` method(s) from result objects retured by `qbraid.runtime.QuantumJob.result()`. Intead, for gate model jobs, measurement counts dictionary now accessible via `result.data.get_counts()`. ([#756](https://github.com/qBraid/qBraid/pull/756))

### Removed

- Removed `qbraid.runtime.DeviceActionType` enum. Functionally replaced by `qbraid.runtime.ExperimentType`. ([#756](https://github.com/qBraid/qBraid/pull/756))
- Removed `qbraid.runtime.QuantumJobResult`. Replaced by `qbraid.runtime.Result`. ([#756](https://github.com/qBraid/qBraid/pull/756))
- Removed `qbraid.runtime.GateModelJobResult`. Replaced by `qbraid.runtime.GateModelResultData`. ([#756](https://github.com/qBraid/qBraid/pull/756))

### Fixed

- Fixed `qbraid.transpiler.transpile` bug where the shortest path wasn't always being favored by the rustworkx pathfinding algorithm. Fixed by adding a bias parameter to both the `ConversionGraph` and `Conversion` classes that attributes as small weight to each conversion by default. ([#745](https://github.com/qBraid/qBraid/pull/745))

### Dependencies

- Added `qbraid[azure]` extra to project ([#723](https://github.com/qBraid/qBraid/pull/723))
- Update sphinx-autodoc-typehints requirement from <2.3,>=1.24 to >=1.24,<2.4 ([#746](https://github.com/qBraid/qBraid/pull/746))
- Update qiskit-ibm-runtime requirement from <0.29,>=0.25.0 to >=0.25.0,<0.30 ([#751](https://github.com/qBraid/qBraid/pull/751))
- Update sphinx-autodoc-typehints requirement from <2.4,>=1.24 to >=1.24,<2.5 ([#750](https://github.com/qBraid/qBraid/pull/750))
- Update amazon-braket-sdk requirement from <1.87.0,>=1.83.0 to >=1.83.0,<1.88.0 ([#748](https://github.com/qBraid/qBraid/pull/748))
- Update pennylane requirement from <0.38 to <0.39 ([#749](https://github.com/qBraid/qBraid/pull/749))
- Added `flair-visual` to `qbraid[visulization]` extra to allow viewing animations of QuEra Simulator jobs run through qBraid. ([#756](https://github.com/qBraid/qBraid/pull/756))

## [0.7.3] - 2024-08-26

### Dependencies

- Update amazon-braket-sdk requirement from <1.85.0,>=1.83.0 to >=1.83.0,<1.87.0 (to support new Rigetti Ankaa-2 device) ([#741](https://github.com/qBraid/qBraid/pull/741))

## [0.7.2] - 2024-08-21

### Added

- Custom pytest decorator to mark remote tests ([#735](https://github.com/qBraid/qBraid/pull/735))
- Attribute `simulator` of type `bool` to `qbraid.runtime.TargetProfile` to replace `qbraid.runtime.DeviceType` ([#735](https://github.com/qBraid/qBraid/pull/735))
- Attribute `local` of type `bool` to `qbraid.runtime.ibm.QiskitBackend.profile` to replace `qbraid.runtime.DeviceType` ([#735](https://github.com/qBraid/qBraid/pull/735))
- Method `qbraid.runtime.GateModelResultBuilder.counts_to_measurements` to abstract redundant code from subclasses ([#735](https://github.com/qBraid/qBraid/pull/735))

### Improved / Modified

- Values of `qbraid.runtime.DeviceActionType` Enum to correspond to programs modules ([#735](https://github.com/qBraid/qBraid/pull/735))
- Static type checking in compliance with `mypy` ([#735](https://github.com/qBraid/qBraid/pull/735))
- Renamed `qbraid.runtime.GateModelResultBuilder.raw_counts` $\rightarrow$ `get_counts` ([#735](https://github.com/qBraid/qBraid/pull/735))
- Updated `qbraid.runtime.TargetProfile` for more idiomatic usage of `pydantic.BaseModel` for field validation and property access ([#735](https://github.com/qBraid/qBraid/pull/735))
- `qbraid.runtime.GateModelResultBuilder.measurements` now returns `None` by default instead of being abstract method. ([#735](https://github.com/qBraid/qBraid/pull/735))

### Removed

- `qbraid.runtime.DeviceType` Enum ([#735](https://github.com/qBraid/qBraid/pull/735))
- PR compliance workflow ([#735](https://github.com/qBraid/qBraid/pull/735))

### Fixed

- qiskit runtime job is terminal state check bug ([#735](https://github.com/qBraid/qBraid/pull/735))
- OQC provider get_devices and device status method bugs. Fixed by adding json decoding step ([#738](https://github.com/qBraid/qBraid/pull/738))

### Dependencies

- Bumped qiskit dependency to qiskit>=0.44,<1.3 ([#737](https://github.com/qBraid/qBraid/pull/737))

# Diagnostics failure isolation

## Verified local cases

The shared `JsonlDiagnostics` implementation uses a bounded 1,024-event queue, a daemon writer, best-effort `emit`, 4 MB rotation and three backups. Callback hooks catch observational exceptions. Logger construction happens at startup; when `AMR_DIAGNOSTICS=1` initialization fails (including an unusable output directory), `optional_log` reports the reason to stderr and returns no logger. Existing control logic then continues without instrumentation. This failure is visible and is not silently treated as an active logger.

Tests in `tests/test_laptop_diagnostics.py` verified:

- malformed/non-finite event data is dropped and counted;
- simulated `ENOSPC` does not terminate the writer, and a later event is written;
- a full one-entry queue rejects the next event and increments drops;
- an unusable output directory and simulated thread-start failure are reported;
- rotation keeps bounded files and pending records flush on close;
- logging hook exceptions leave the Gate's control outputs unchanged;
- the Pi observer is not created when diagnostics are off.
- startup-only PTY launches pass with diagnostics unset, `0`, and `1`; the ON run writes per-process JSONL and verifies zero ARM/V frames plus final STOP.

The Pi mock-UART tests verified command categories, bridge state, STOP and shutdown result are the same with logging off and on. They also checked that timeout and rejection instrumentation adds no UART reads. The stress benchmark reached the bounded queue limit and recorded losses. Offline analysis accepted a complete prefix while reporting a truncated final JSONL line as malformed. No real disk space was consumed to simulate disk full.

## Not exercised end to end

The first `bringup_mock.py` attempt stopped before Bridge startup because `/usr/bin/python3` could not import `serial`. A compatible pure-Python `serial` module already existed in the local ESP-IDF virtualenv, so reruns added that module directory to the fixture's inherited `PYTHONPATH`; no package was installed. The first diagnostics-ON startup then exposed a duplicate keyword crash when the periodic `bridge_tick` event combined explicit clock fields with the latest command context. `bridge_tick_fields()` now merges those fields into one dictionary. The periodic context unit test and the ON startup-only fixture pass after the correction. Startup-only OFF/0/ON, single-goal recovery, waypoint recovery/cancel, and explicit STOP/Resume PTY scenarios then passed. The fixture did not exercise an actual process-kill/truncated-write during a live write. Runtime disk/permission tests were simulated with a patched filesystem API; no real permission change was made.

No callback waits on the writer, but slow-writer latency was not separately measured with a sustained delayed file-system implementation. Queue saturation exercises the same bounded-queue behavior. Target Pi I/O performance remains unverified.

## Interpretation

The tests support failure isolation for Python callback/logging paths and mock UART control. They do not prove behavior during power loss, kernel I/O stalls, storage exhaustion on the Pi, or physical STOP response. The operational log warning is the only startup signal if diagnostics was explicitly enabled but could not initialize; the control process itself remains available under the existing startup contract.

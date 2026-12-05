# Phase 7A.6 — Final independent acceptance

**Date:** 2026-12-05 (Asia/Ho_Chi_Minh)
**Local acceptance:** PASS, with the test-run note recorded below
**Physical acceptance:** NOT PERFORMED
**Git publication:** recorded separately in RELEASE_REVISIONS.json

## Scope and decision

Phase 7A diagnostics are accepted for local release preparation. Source review,
local regressions, isolated package build, and mock/PTy safety checks passed.
This evidence does not establish Raspberry Pi 4 timing, physical UART behavior,
wheel motion, or real automatic recovery.

No Phase 7B work was executed. There was no Pi connection, SSH session,
deployment, physical UART access, ESP32 access, motor command, robot power-on,
or physical movement during Phase 7A.6.

## Independent component review

| Component | Source evidence and result | Coverage and limit |
| --- | --- | --- |
| Shared JSONL writer | ESP32_AMR/amr_diagnostics.py: exact AMR_DIAGNOSTICS=1 opt-in; standard-library JSONL writer; bounded queue (1,024), separate writer thread, 4,000,000-byte rotation with 3 backups, best-effort hooks. Wall UTC/epoch ns and host-local monotonic ns are recorded with host, node, event, process instance and cumulative drops. | Unit coverage for disabled/enabled state, bad path, queue loss, mocked storage failure and rotation. There is no formal schema_version field; compatibility is established only by event-level tests and release revision, not a versioned schema contract. |
| Laptop Gate and task | amr_navigation_velocity.py wraps existing scan, command and Gate tick/state observations. amr_navigation_task.py records task/Goal identity, hold, recovery, pause, resume and cancellation. Diagnostics do not supply control inputs or change Gate decisions. | On/off output comparison and stale/invalid/missing scan, blocked command, auto-recovery, explicit Resume and cancellation coverage. Gate benchmark measures the GateTrace hook only, not full callback scheduling. |
| Pi Bridge and UART | amr_navigation_bridge.py observes existing command, Bridge tick, UART Q/V/ARM/STOP exchange, fault and verified-stop paths. The UART wrapper records transactions already made; it adds no query. | Mock-UART tests verify command order, categories, timeout, measured STOP and event-context merging. Synchronous serial timing and physical device behavior remain unverified. |
| LiDAR and odometry | The Pi scan observer is created only when a logger exists and observes the existing /scan data without relay or ranges. amr_odom_from_joints.py records existing joint input and odometry output. | Observer and integration tests pass. Native scan callback source/receipt metadata is unavailable; firmware does not timestamp encoder measurements, so Q-response parse time is not measurement time. |
| Analyzer | tools/amr_diagnostics_report.py is standard-library/offline. It retains process/session/boot boundaries, avoids monotonic comparisons across hosts, deduplicates exact objects, and only correlates cross-host STOP records on exact command timestamp plus publisher GID. | Fifteen tests cover malformed/rotated rows, filtering, boundaries, normal zero, recoveries and clock uncertainty. The analyzer loads input and deduplication fingerprints into memory; one million synthetic rows used about 2 GiB peak RSS. |
| Dashboard | Existing Diagnostics UI is tested separately. The offline analyzer is a Laptop-side command-line tool and is not wired into a live Dashboard analyzer flow. | One relevant browser E2E and selected backend regressions pass. This validates the tested UI endpoints, not production deployment or live robot integration. |
| Launch and preflight | my_amr/amr_bringup/settings.py checks the logger helper alongside the role's entrypoint. launching.py passes the launch environment to child processes. Diagnostics OFF creates no writer; Pi's diagnostic scan subscription is not constructed. | Unset/OFF/ON PTY startup passed. Because the helper is an unconditional import/preflight dependency, the helper must be deployed even when OFF. |

### Event and time semantics

The event base is not schema-versioned. It includes wall_time_ns, UTC ISO
wall_time, process-local monotonic_ns, host, node, event, severity,
process_instance and dropped_events; task and Bridge records add their own
task UUID, native Goal, Bridge session and/or firmware boot ID as available.
Task events use names such as HOLD_ENTER, AUTO_RECOVERY and OPERATOR_RESUME;
Bridge and timing events use names such as stop_begin,
measured_stop_verified, uart_transaction and bridge_tick. The analyzer accepts
unknown/missing fields, but consumers must not treat the current event set as
a versioned public API.

NORMAL_ZERO is a normal command, not communication loss or a safety STOP.
AUTO_RECOVERY, HOLD_EXIT and Gate ALLOW do not establish physical motion.
An accepted fresh nonzero Bridge command and subsequent encoder feedback are
stronger local evidence, but encoder feedback is still stamped when Pi parses
the UART response. Explicit OPERATOR_RESUME remains distinct from eligible
automatic recovery. Cross-host one-way latency remains unavailable unless
clock offset and uncertainty accompany the relevant sample. Nearby timestamps
alone never join sessions or prove causality.

### Bug fixes independently checked

1. optional_log() now reaches writer initialization only for the exact opt-in
   value 1; the OFF and unset paths return no writer. Tests exercise this.
2. Periodic Bridge event fields merge command context and tick metrics before
   emission, preventing duplicate-key exceptions. A targeted regression test
   covers this and the enabled PTY startup reaches safe shutdown.
3. The Pi diagnostics scan observer is not constructed when diagnostics are
   off; the test asserts this.

No control threshold, watchdog, ARM rule, velocity limit, command expiry,
recovery decision, QoS, executor or firmware behavior changed in Phase 7A.
The ESP32 repository's changed paths are host-side Python and tests only.
Firmware source files are unchanged; firmware reflashing is not required for
this diagnostics release.

## Performance decision

The synthetic Ubuntu 22.04 / ROS Humble laptop benchmark reports Bridge receive
median 0.0071 ms OFF / 0.0214 ms ON and Bridge tick median 0.0416 ms OFF /
0.1057 ms ON, with ON tick p95 0.1532 ms. The absolute ON tick p95 is under
0.3% of the source-configured 60 ms Bridge period, but the relative median
increase is about 154%, above provisional investigation limits. It is suitable
only for local release preparation, not a performance acceptance claim.

The 0.0012/0.0024 ms GateTrace hook result is not the full 20 ms Gate callback.
The benchmark does not establish CPU utilization, paced scheduling jitter,
p99 deadline misses, executor starvation, or Pi 4 costs. The analyzer's
approximately 2 GiB peak RSS at one million synthetic records also makes large
files a laptop-resource concern. See
KNOWN_LIMITATIONS_AND_OPTIMIZATION_CANDIDATES.md.

## Validation evidence

The exact final run, warnings, transient mock timeout, dependencies and
unavailable checks are in FINAL_REGRESSION_REPORT.md. The release inventory,
deployment and rollback procedure, and Phase 7B preparation are in the
companion reports in this directory.

**First Phase 7B action:** verify Pi identity, installed revisions, dependencies
and current backups, then perform a supervised stationary-only diagnostics
startup with the master switch on and an operator beside it. Do not begin with a
movement test. The switch powers/disconnects motors, Pi and ESP32 together;
there is no independent physical E-stop or motor-only isolation.

# Phase 7A.5 regression test report

## Results

| Area | Command / environment | Result |
| --- | --- | --- |
| ESP32-side host control and diagnostics | `source /opt/ros/humble/setup.bash`; `ROS_DOMAIN_ID=177 ROS_LOCALHOST_ONLY=1 python3 -B -m unittest discover -s tests -v` | **160 passed** in the final full run, including unavailable output-directory and UART timeout-recovery interlock coverage. |
| `my_amr` bringup package | ROS Humble + isolated `/tmp/phase7a5-colcon-install/setup.bash`; domain 182, localhost only | **24 passed**. Includes helper presence/readability/import preflight cases. |
| Dashboard offline analyzer | `python3 -B -m unittest discover -s tools -p 'test_amr_diagnostics_report.py' -v` | **15 passed** after adding empty input, unknown/truncated events, mixed timestamp formatting/time filtering, and NORMAL_ZERO/goal-complete coverage. |
| Dashboard backend diagnostics-related regressions | `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 backend/.venv/bin/python -m pytest backend/tests/test_phase3.py backend/tests/test_motion_tuning.py backend/tests/test_navigation.py backend/tests/test_sensors.py -q` | **103 passed**, one existing AnyIO deprecation warning. Plugin autoload was disabled because the host's ROS `launch_testing` pytest plugin failed to import missing `lark`; selected tests themselves passed. |
| Dashboard diagnostics UI | `npm run test:e2e -- --grep 'diagnostics tabs'` from `frontend/` | **1 passed**. Local FastAPI/Vite servers only. |
| ROS package build | `colcon --log-base /tmp/phase7a5-colcon-log build --base-paths /home/tanloc/dev_ws/src/my_amr --build-base /tmp/phase7a5-colcon-build --install-base /tmp/phase7a5-colcon-install --symlink-install --packages-select my_amr` | **1 package built** into isolated `/tmp` directories. Existing `dev_ws/install` was not changed. |
| ROS/PTY startup-only fixture | same `--startup-only` fixture with `AMR_DIAGNOSTICS` unset/domain 205, `0`/domain 206, and `1`/domain 208 | **PASS after fix:** all modes passed disarmed startup, duplicate launch rejection, exclusive UART opener, readiness and verified STOP shutdown. Unset/0 created no diagnostics directory; ON emitted Bridge/Gate/odometry/scan JSONL. Initial ON attempt exposed and led to fixing a duplicate-key crash in periodic Bridge events. Existing local ESP-IDF pyserial module was reused; no dependency installed. |

The final 160-test ESP32 result includes logger initialization, UART recovery interlock, and periodic Bridge event context tests. Local ROS/PTY single-goal recovery, explicit recovery, repeated waypoint interruptions and waypoint cancellation fixtures passed; see the STOP matrix. No Pi, physical hardware or remote tests ran.

## Diagnostic-specific coverage

- Laptop Gate diagnostics compare enabled/disabled outputs for fresh, stale, missing and malformed scans; command rejection; logging failure; and task automatic/operator recovery transitions.
- Pi mock-UART diagnostics compare UART command categories/order, bridge status and shutdown result with diagnostics disabled/enabled; timeout, STOP verification, rejection reasons, and observer construction are checked.
- Logger tests cover OFF/`0`/ON, bad initialization, unavailable path, malformed values, simulated `ENOSPC`, bounded queue/drop count, rotation and flush.
- Analyzer tests cover laptop/Pi fixture separation, stop grouping, command/GID cross-host correlation limits, process and firmware boot splits, malformed/duplicate/rotated input, missing hosts, session/time filters, verified clock bounds, overrun thresholds, unknown events, empty input and NORMAL_ZERO behavior.
- Existing full ESP suite also exercises firmware protocol/watchdog, Bridge, odometry, status gaps and fault interlocks. The `my_amr` suite covers authority/supervision and the new deployment dependency checks.

## Audit inventory and findings

Inspected: three Git worktrees and diffs; `amr_diagnostics.py`; laptop Navigation Gate, task, Bridge, odometry and scan observer instrumentation; control tests and mock benchmark; `my_amr/amr_bringup/settings.py`; `tests/bringup_mock.py`; `docs/PHASE_6F3.md`; analyzer implementation/tests/fixtures; and dashboard diagnostics documentation.

The implementation uses bounded asynchronous JSONL logging and keeps control decisions on their existing code paths. Diagnostics are off unless the environment value is exactly `1`. With diagnostics off, the Pi diagnostics scan observer is not constructed/subscribed; original control subscriptions and existing endpoint/graph ownership checks remain. Logger startup failure is visible on stderr and degrades to no diagnostics writer. The helper is nevertheless a required preflight and import dependency even when diagnostics are off.

Two diagnostics defects were fixed. First, `optional_log()` had an unreachable construction branch, so `AMR_DIAGNOSTICS=1` did not initialize the writer. Second, the first real ON launch reached the once-per-second `bridge_tick` event and crashed because `cross_host_one_way_latency_ms` and `clock_verification` were passed both explicitly and through the latest command context. The helper now creates the logger only for exact value `1`, reports initialization failures, and merges periodic event fields before emission. Regression tests cover the context merge, and the ON startup-only launch passes through safe shutdown. Unset/0/ON launch fixtures all preserve zero ARM/V motion commands and verified STOP; unset/0 produce no diagnostics files, ON produces JSONL. A Pi observer factory now prevents constructing the observer when no diagnostics logger exists. No safety thresholds, watchdogs, control geometry, velocity limits, command deadlines, recovery semantics, DDS relays, executors or runtime dependencies were added.

## Validation caveats

The Bridge overhead percentages exceed provisional review triggers in the synthetic benchmark, though absolute durations remain small against its 60 ms period; see `PERFORMANCE_BENCHMARK.md`. Full Gate timer scheduling and physical Pi/robot performance remain outside local evidence. Mock single-goal, waypoint, cancel, explicit-resume and simulated encoder progression scenarios passed. The fixture initially failed because the system interpreter lacked pyserial; rerunning with an already installed ESP-IDF virtualenv's pure-Python module on the local `PYTHONPATH` passed. Phase 7A.5 local validation is **PASS**. Physical robot and Pi hardware validation remain outside this phase.

## ROS/PTY integration commands and outcomes

Commands used (from `~/dev_ws/src/my_amr`, with isolated package build and local serial module):

```bash
source /opt/ros/humble/setup.bash
source /tmp/phase7a5-colcon-install/setup.bash
export PYTHONPATH=/home/tanloc/.espressif/tools/python/v6.1/venv/lib/python3.10/site-packages${PYTHONPATH:+:$PYTHONPATH}
export ROS_LOCALHOST_ONLY=1 PYTHONDONTWRITEBYTECODE=1
/usr/bin/python3 -B tests/bringup_mock.py ~/amr_phase_v3_work/ESP32_AMR \
  --setup /tmp/phase7a5-colcon-install/setup.bash --startup-only --domain 196
/usr/bin/python3 -B tests/bringup_mock.py ~/amr_phase_v3_work/ESP32_AMR \
  --setup /tmp/phase7a5-colcon-install/setup.bash --scenario auto-recovery --domain 198
/usr/bin/python3 -B tests/bringup_mock.py ~/amr_phase_v3_work/ESP32_AMR \
  --setup /tmp/phase7a5-colcon-install/setup.bash --scenario recovery --domain 199
/usr/bin/python3 -B tests/bringup_mock.py ~/amr_phase_v3_work/ESP32_AMR \
  --setup /tmp/phase7a5-colcon-install/setup.bash --scenario waypoint-scan --domain 200
/usr/bin/python3 -B tests/bringup_mock.py ~/amr_phase_v3_work/ESP32_AMR \
  --setup /tmp/phase7a5-colcon-install/setup.bash --scenario waypoint-resume --domain 201
```

`auto-recovery` passed TF, localization, scan and combined scan+TF loss while retaining one active navigation goal; each recovered path emitted fresh UART velocity frames and the goal completed. `recovery` passed automatic interruption and explicit STOP/Resume behavior. `waypoint-scan` completed A→B→C with repeated 0.2/0.5/1/3/10 s LiDAR holds on B, and verified native Cancel during a hold did not issue motion after recovery. `waypoint-resume` retained all three waypoint states through two data holds, required explicit Resume, and passed assertions for post-resume UART command and mock encoder tick changes. These use mock UART, synthetic scan/map and local ROS only; the runner observes UART frames and simulated firmware, not physical wheel travel.

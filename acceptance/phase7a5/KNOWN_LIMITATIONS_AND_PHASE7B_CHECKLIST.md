# Known limitations and next-phase checklist

## Known limitations after Phase 7A.5

- No Raspberry Pi 4 or physical AMR timing was measured. Laptop timing cannot predict Pi performance.
- The measured Bridge ON path exceeds the provisional relative-overhead review targets. Absolute timing remains below 0.3% of the nominal 60 ms loop period in this mock benchmark; repeat under paced target workloads before acceptance.
- The Gate benchmark times the diagnostic hook, not the full 20 ms Gate callback or its scheduling jitter. The microbenchmark invocation spacing is not timer scheduling.
- System `/usr/bin/python3` initially lacked `pyserial`; the fixture was rerun successfully with the compatible pure-Python module already present in local ESP-IDF tools. No package was installed.
- Automatic recovery was verified through mock UART velocity output and changed simulated encoder tick counts for single-goal and waypoint runs. No physical movement or Pi performance follows from this mock evidence.
- The analyzer handles one million synthetic records but uses about 2.0 GiB peak RSS and 15.7 seconds on this laptop. It currently reads and deduplicates all rows in memory.
- Burst logging at rates far above normal callback rates saturates the bounded queue and drops events; losses are counted. Lossless operation under an actual sustained runtime rate on Pi storage is not established.
- Slow filesystem stalls, abrupt host power loss, the Pi's disk-full behavior, and live process termination during a JSONL write were not exercised end to end.
- The ROS-backed pytest plugin autoload failed because `lark` is missing from the dashboard venv; the relevant backend test set passed with plugin autoload disabled.

## Phase 7B local/hardware acceptance checklist

Before any hardware trial, install the exact reviewed helper/control/package revision using an approved deployment procedure and verify backup/rollback artifacts. Phase 7A.5 itself did not deploy anything.

- Stage `amr_diagnostics.py` alongside the Bridge control files on both Pi and laptop. It is required even with `AMR_DIAGNOSTICS` unset or `0` because startup imports are unconditional and settings preflight checks existence/readability.
- On motor-isolated hardware, first run with diagnostics disabled and confirm startup, stationarity, final STOP and clean shutdown.
- Enable diagnostics for a stationary-only trial. Confirm each process creates a separate log, writes valid JSONL, flushes on orderly shutdown, and retains expected rotation backups.
- Confirm queue drops remain zero or are explicitly attributable; inspect available storage and writer behavior.
- Capture actual 20 ms Gate and 60 ms Bridge start intervals, callback execution, scheduling delay, deadline misses, consecutive delays, UART transaction duration and queue metrics over repeated runs.
- Keep command, session, process and firmware boot identities in the same controlled run. Do not correlate host monotonic clocks without verified clock bounds or exact command/GID evidence.
- Under explicit operator control and the project's existing safety procedure, inspect one recoverable sensor interruption. Record all seven motion-resumption milestones independently; do not label Gate leaving Hold as resumed motion.
- Verify operator Pause persists through data recovery, cancellation/completion cannot restart, and hard faults continue to require the existing explicit authorization/reset path.
- Preserve raw logs and annotate whether each reported stop is actual measured stationary feedback, an inferred control-state transition, or unavailable evidence.
- Stop and use the independent master power isolation if the approved trial procedure requires it; do not invent an E-stop feedback channel.

## Phase 7C and Phase 7D candidates

- **7C:** correlate a controlled Pi/laptop diagnostics session with verified clock offset bounds, exact source command timestamps and DDS writer GIDs. Compare OFF/ON logs only under equivalent, clearly labeled trials.
- **7D:** evaluate graph inspection cost only after full paced target measurements; keep ownership checks intact until evidence supports a safe change. Consider streaming analyzer input if log volume or workstation memory makes the current in-memory model impractical.

No later phase was started in this validation.

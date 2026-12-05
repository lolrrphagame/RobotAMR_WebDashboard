# AMR Diagnostic Report

Generated: 2026-12-05T06:22:11.700383+00:00
Input classification: **fixture/mock**

## Executive summary

- Records: 144; hosts: tanloc-Legion-R9000P-ADR10; sessions: 2.
- STOP episodes: **2** (episodes consolidated by process/session; exact cross-host duplicate reports merge only with matching command source timestamp and publisher GID).
- Dropped diagnostic events observed: 0.
- Cross-host one-way latency: **N/A**; clock offset not verified.

## Session metadata

| Host | Process instances | Session/bridge IDs |
|---|---|---|
| tanloc-Legion-R9000P-ADR10 | 2b8041a886f04cbf85e86efc1d1f3dd2, eebf9cb7a13c4a8aa1c25d2c06389c82 | base_link/2ec19ac6174fd016e5f21fe97d6a579b, base_link/71b4afd22ba9a5213e543284e501718f |

## Data quality

- Input files: 2; malformed records: 0; duplicate exact records removed: 0.
- Dropped-event counters (maximum per process, summed across processes): 0.
- Recorded interruption markers: {"command_link_interruptions": 1, "encoder_fault_markers": 0, "lidar_invalid_or_stale_markers": 1, "odometry_dropped_samples": 0, "reported_missing_scan_samples": 0}.
- Monotonic clocks are compared only within the emitting process. Wall timestamps are retained for display and filtering.
- Independent fixtures are kept separate unless explicit session/task/goal identity matches.

## Performance statistics

| Metric | Samples | Mean | Median | p95 | p99 | Max |
|---|---:|---:|---:|---:|---:|---:|
| scan_publish_interval_ms | 0 | N/A | N/A | N/A | N/A | N/A |
| _Note_ | N/A: no samples | | | | | |
| scan_callback_interval_ms | 2 | 374.971 | 374.971 | 577.587 | 595.598 | 600.100 |
| _Note_ | Percentiles are descriptive only; fewer than 20 samples. | | | | | |
| scan_header_age_ms | 6 | 214.751 | 132.295 | 447.333 | 499.341 | 512.343 |
| _Note_ | Percentiles are descriptive only; fewer than 20 samples. | | | | | |
| publisher_side_delay_ms | 2 | 129.318 | 129.318 | 129.349 | 129.352 | 129.353 |
| _Note_ | Percentiles are descriptive only; fewer than 20 samples. | | | | | |
| dds_delivery_latency_ms | 2 | 0.040 | 0.040 | 0.051 | 0.052 | 0.052 |
| _Note_ | Percentiles are descriptive only; fewer than 20 samples. | | | | | |
| callback_scheduling_delay_ms | 3 | 5.935 | 0.243 | 15.630 | 16.998 | 17.339 |
| _Note_ | Percentiles are descriptive only; fewer than 20 samples. | | | | | |
| callback_execution_duration_ms | 2 | 0.014 | 0.014 | 0.016 | 0.017 | 0.017 |
| _Note_ | Percentiles are descriptive only; fewer than 20 samples. | | | | | |
| navigation_gate_tick_interval_ms | 4 | 19.730 | 19.982 | 20.016 | 20.020 | 20.020 |
| _Note_ | Percentiles are descriptive only; fewer than 20 samples. | | | | | |
| navigation_gate_execution_ms | 4 | 0.430 | 0.455 | 0.524 | 0.533 | 0.535 |
| _Note_ | Percentiles are descriptive only; fewer than 20 samples. | | | | | |
| dds_graph_inspection_ms | 4 | 0.175 | 0.164 | 0.203 | 0.208 | 0.209 |
| _Note_ | Percentiles are descriptive only; fewer than 20 samples. | | | | | |
| controller_command_interval_ms | 2 | 37.730 | 37.730 | 49.187 | 50.205 | 50.460 |
| _Note_ | Percentiles are descriptive only; fewer than 20 samples. | | | | | |
| controller_command_age_ms | 3 | 19.122 | 20.000 | 20.000 | 20.000 | 20.000 |
| _Note_ | Percentiles are descriptive only; fewer than 20 samples. | | | | | |
| pi_bridge_loop_interval_ms | 0 | N/A | N/A | N/A | N/A | N/A |
| _Note_ | N/A: no samples | | | | | |
| pi_bridge_loop_duration_ms | 0 | N/A | N/A | N/A | N/A | N/A |
| _Note_ | N/A: no samples | | | | | |
| command_to_uart_duration_ms | 1 | 0.000 | 0.000 | 0.000 | 0.000 | 0.000 |
| _Note_ | Percentiles are descriptive only; fewer than 20 samples. | | | | | |
| uart_round_trip_ms | 66 | 11.431 | 0.085 | 25.116 | 25.133 | 25.158 |
| encoder_feedback_interval_ms | 43 | 32.484 | 25.249 | 60.322 | 60.341 | 60.346 |
| odometry_callback_duration_ms | 0 | N/A | N/A | N/A | N/A | N/A |
| _Note_ | N/A: no samples | | | | | |
| stop_verification_ms | 1 | 176.755 | 176.755 | 176.755 | 176.755 | 176.755 |
| _Note_ | Percentiles are descriptive only; fewer than 20 samples. | | | | | |
| hold_duration_ms | 2 | 320.044 | 320.044 | 338.033 | 339.632 | 340.032 |
| _Note_ | Percentiles are descriptive only; fewer than 20 samples. | | | | | |
| automatic_recovery_ms | 1 | 339.973 | 339.973 | 339.973 | 339.973 | 339.973 |
| _Note_ | Percentiles are descriptive only; fewer than 20 samples. | | | | | |

## STOP event classification

| ID | Category | Trigger | STOP cause | Evidence | Hold ms | Recovery ms | Confidence |
|---|---|---|---|---|---:|---:|---|
| STOP-001 | SAFETY STOP | LiDAR unavailable: usable=True age_ms=512.3 | LiDAR unavailable: usable=True age_ms=512.3 | Gate blocked nonzero command, HOLD_ENTER | 340.031566 | 339.973387 | medium |
| STOP-002 | SAFETY STOP | NAVIGATION_COMMAND_EXPIRED | NAVIGATION_COMMAND_EXPIRED | bridge stop_begin, command_link_interrupted, preceding NORMAL_ZERO command, preceding nonzero command accepted, measured_stop_verified | N/A | N/A | high |

## Root cause candidates

- **STOP-001**: immediate trigger `LiDAR unavailable: usable=True age_ms=512.3`; confirmed root cause: not established; candidate: LiDAR unavailable: usable=True age_ms=512.3; recovery blockers: LiDAR unavailable: usable=True age_ms=512.3, Waiting for measured STOP.
- **STOP-002**: immediate trigger `NAVIGATION_COMMAND_EXPIRED`; confirmed root cause: not established; candidate: NAVIGATION_COMMAND_EXPIRED; recovery blockers: none recorded.

## Recovery analysis

Hold exit and measured motion resumption are different observations. `HOLD_EXIT` or Gate `ALLOW` alone does not prove that motors moved. This dataset provides no reliable nonzero-motion-after-recovery evidence unless the bridge later records accepted nonzero commands and feedback.

## Architecture performance audit

- Navigation Gate 20 ms cycle: 4 samples, max 20.020 ms; 1/4 intervals exceeded configured 20 ms period
- DDS graph inspection share of Gate execution: 40.6% by mean (same event types where both metrics are present; not a full paired estimate)
- Executor callback starvation: unavailable; no explicit starvation metric is emitted.
- LiDAR publisher versus Laptop arrival regularity: local interval samples are needed; cross-host delivery requires verified clocks.
- Pi Bridge loop overrun: N/A (configured period 60 ms; zero interval samples.)
- UART share of Bridge loop: N/A; Bridge loop duration samples missing
- Encoder gap / odometry interruption: no paired interruption evidence in this dataset
- Recovery bottleneck: WAITING_FOR_SAFE_INPUTS / measured STOP stages appear in Laptop fixture; durations are local process monotonic.
- Evidence that custom architecture caused interruption: insufficient from mock/fixture data; no hardware run or cross-host clock verification.

## Limitations

- Only one host is represented; cross-host correlation is unavailable.
- No verified clock offset and uncertainty found; cross-host one-way latency is unavailable.

## Recommended next investigation

Collect Laptop and Pi logs from the same robot run with preserved session, Goal, bridge-session, firmware boot, and publisher GID fields. Capture clock synchronization offset plus uncertainty at measurement time before calculating any cross-host one-way latency. Compare with a real supervised run before attributing interruptions to architecture.

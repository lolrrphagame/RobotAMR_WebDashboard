# STOP Timeline

Input classification: **fixture/mock**

| Event ID | Goal | Trigger | STOP cause | Evidence | Hold duration | Recovery duration | Confidence |
|---|---|---|---|---|---:|---:|---|
| STOP-001 | bb34db84466d404e6813b10b990cc8e9 | LiDAR unavailable: usable=True age_ms=512.3 | LiDAR unavailable: usable=True age_ms=512.3 | Gate blocked nonzero command, HOLD_ENTER | 340.031566 | 339.973387 | medium |

### STOP-001 · 2026-12-05T03:57:25.532328+00:00

First detector: `amr_navigation_velocity`; STOP requested by `amr_navigation_velocity`.

| Event | Component | Time (UTC) | Cause |
|---|---|---|---|
| HOLD_ENTER | amr_navigation_velocity | 2026-12-05T03:57:25.532328+00:00 | LiDAR unavailable: usable=True age_ms=512.3 · {} |
| WAITING_FOR_SAFE_INPUTS | amr_navigation_velocity | 2026-12-05T03:57:25.532379+00:00 | LiDAR unavailable: usable=True age_ms=512.3 · {} |
| gate_state | amr_navigation_velocity | 2026-12-05T03:57:25.532604+00:00 | LiDAR unavailable: usable=True age_ms=512.3 · {"causes": ["stale_scan_header", "task_holding"], "decision": "BLOCK", "graph_inspection_ms": 0.208967, "output": "gate_zero", "scan_header_age_ms": 512.343476, "tick_duration_ms": 0.535477, "tick_interval_ms": 18.935233} |
| RECOVERY_STAGE_END | amr_navigation_velocity | 2026-12-05T03:57:25.752252+00:00 | INSUFFICIENT_EVIDENCE · {"duration_ms": 219.870963, "stage": "WAITING_FOR_SAFE_INPUTS"} |
| WAITING_FOR_MEASURED_STOP | amr_navigation_velocity | 2026-12-05T03:57:25.752274+00:00 | Waiting for measured STOP · {} |
| gate_state | amr_navigation_velocity | 2026-12-05T03:57:25.752311+00:00 | LiDAR unavailable: usable=True age_ms=712.3 · {"causes": ["task_holding"], "decision": "BLOCK", "graph_inspection_ms": 0.160287, "output": "none", "scan_header_age_ms": 132.298349, "tick_duration_ms": 0.273081, "tick_interval_ms": 19.99194} |
| gate_nonzero_blocked | amr_navigation_velocity | 2026-12-05T03:57:25.772530+00:00 | LiDAR unavailable: usable=True age_ms=712.3 · {"causes": ["task_holding"], "controller_angular": 0.008293251125584251, "controller_command_age_ms": 18.29646, "controller_command_interval_ms": 242.492796, "controller_linear": 0.05, "controller_publisher_gid": "010fb711451ba2640000000000004d030000000000000000", "controller_source_timestamp_ns": 1796443045753977434, "decision": "BLOCK", "graph_inspection_ms": 0.178097, "output": "gate_zero", "scan_header_age_ms": 152.297412, "tick_duration_ms": 0.492734, "tick_interval_ms": 19.999063} |
| AUTO_RECOVERY | amr_navigation_velocity | 2026-12-05T03:57:25.872298+00:00 | Recovery conditions met · {} |
| RECOVERY_STAGE_END | amr_navigation_velocity | 2026-12-05T03:57:25.872337+00:00 | INSUFFICIENT_EVIDENCE · {"duration_ms": 120.085802, "stage": "WAITING_FOR_MEASURED_STOP"} |
| HOLD_EXIT | amr_navigation_velocity | 2026-12-05T03:57:25.872354+00:00 | automatic · {"outcome": "automatic"} |
| gate_state | amr_navigation_velocity | 2026-12-05T03:57:25.872506+00:00 | Navigation ready · {"causes": [], "controller_angular": 0.008293251125584251, "controller_command_age_ms": 17.366796, "controller_command_interval_ms": 50.459521, "controller_linear": 0.05, "controller_publisher_gid": "010fb711451ba2640000000000004d030000000000000000", "controller_source_timestamp_ns": 1796443045854895290, "decision": "ALLOW", "graph_inspection_ms": 0.167411, "output": "none", "scan_header_age_ms": 252.303413, "tick_duration_ms": 0.461864, "tick_interval_ms": 20.020435} |
| STOP-002 | N/A | NAVIGATION_COMMAND_EXPIRED | NAVIGATION_COMMAND_EXPIRED | bridge stop_begin, command_link_interrupted, preceding NORMAL_ZERO command, preceding nonzero command accepted, measured_stop_verified | N/A | N/A | high |

### STOP-002 · 2026-12-05T06:04:48.342951+00:00

First detector: `amr_navigation_bridge`; STOP requested by `amr_navigation_bridge`.

| Event | Component | Time (UTC) | Cause |
|---|---|---|---|
| navigation_command_received | amr_navigation_bridge | 2026-12-05T06:04:48.292316+00:00 | NORMAL_ZERO · {"command_age_ms": 20.0, "command_type": "zero"} |
| navigation_command_received | amr_navigation_bridge | 2026-12-05T06:04:48.292352+00:00 | COMMAND_ACCEPTED · {"command_age_ms": 20.0, "command_type": "nonzero"} |
| command_link_interrupted | amr_navigation_bridge | 2026-12-05T06:04:48.342932+00:00 | NAVIGATION_COMMAND_EXPIRED · {"command_age_ms": 260.0000000000002} |
| stop_begin | amr_navigation_bridge | 2026-12-05T06:04:48.342951+00:00 | NAVIGATION_COMMAND_EXPIRED · {"command_age_ms": 260.0000000000002} |
| uart_stop_verification | amr_navigation_bridge | 2026-12-05T06:04:48.368262+00:00 | NAVIGATION_COMMAND_EXPIRED · {"command_age_ms": 20.0} |
| measured_stop_verified | amr_navigation_bridge | 2026-12-05T06:04:48.519707+00:00 | NAVIGATION_COMMAND_EXPIRED · {"command_age_ms": 20.0, "stop_verification_duration_ms": 176.755057} |

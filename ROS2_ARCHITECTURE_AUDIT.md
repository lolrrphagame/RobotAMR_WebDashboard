# ROS 2 Architecture Audit — Phase 7A

Audit baseline: ESP32_AMR `3698f539`, my_amr `736a670`, Dashboard `2032122`. This is an observational audit; no motion, QoS, timeout, Nav2, costmap, or watchdog behavior is changed.

## Active pipeline

```mermaid
flowchart LR
  L[Pi RPLIDAR] -->|/scan DDS| A[Laptop AMCL + local costmap]
  A --> N[Laptop Nav2 controller]
  N -->|/amr/nav2_cmd_vel| G[amr_navigation_velocity gate]
  G -->|/amr/navigation_cmd_vel| B[Pi amr_navigation_bridge]
  B -->|UART Q/V| E[ESP32-S3 PI + watchdog]
  E -->|encoder counts| B
  B -->|/joint_states| O[Laptop amr_odom_from_joints]
  O -->|/odom + odom TF| A
  G -->|/amr/navigation_state| D[Dashboard monitor]
  B -->|/amr_bridge/status| G
  A -->|published footprint| G
```

`my_amr/amr_bringup/launching.py` selects the active native path: separate Robot State Publisher, read-only wheel odometry, AMCL, Nav2 servers and the custom gate on Laptop; RPLIDAR and custom serial bridge on Pi. SLAM Toolbox is used only by mapping launch. `launch/diagnostics.launch.py` is a bringup entry point, not an end-to-end tracing system. Legacy bridge/adapter paths remain selectable by legacy launch arguments and are not the default native navigation path.

## Responsibilities and timing boundaries

| Component | Responsibility | Diagnostic evidence available |
| --- | --- | --- |
| RPLIDAR / `/scan` | Sensor acquisition and DDS writer | Header stamp, scan geometry, ranges count; reader uses sensor-data QoS. |
| AMCL / local costmap | Localization, obstacle layer and footprint | Lifecycle/TF checks in gate; `/local_costmap/published_footprint` is footprint publication, not proof that every costmap layer updated. |
| Nav2 controller | Path tracking and requested Twist | `/amr/nav2_cmd_vel`, endpoint identity; controller lifecycle and action state sampled by gate. |
| Navigation gate | Session authorization, safety freshness and zero/forward decision | 20 ms timer; DDS graph inspection occurs in tick and has no separate duration metric yet. |
| Pi bridge | Authority/freshness check, local limits, UART exchange, feedback/status | Steady UART timer; loop interval/duration, Q/V, command DDS and joint gap metrics are published in status. |
| ESP32 | PI speed loop, encoder and local watchdog | UART protocol status/fault/boot ID; no independent synchronized wall clock. |
| Wheel odometry | Integrates cumulative encoder positions and publishes odom/TF | Callback warns on invalid/gapped encoder samples; DDS metadata is available through shared metadata executor. |

The gate and odometry use the existing metadata-aware executor, while bridge UART work is synchronous on its steady timer. This is simple and prevents concurrent UART transactions, but serial exchange duration directly occupies that timer callback. No extra ROS node or executor is justified for diagnostics.

## Josh Newans comparison

The Humble `articubot_one` reference is organized around ros2_control: Nav2 command → velocity mux/smoother → diff_drive_controller → hardware interface → serial microcontroller; joint_state_broadcaster exposes wheel state. It uses standard SLAM Toolbox/AMCL/Nav2 and TF roles. In this AMR, laptop and motor controller are split across hosts, and ESP32 owns the PI loop/watchdog, so the custom Pi bridge and network session authority have a real deployment role. Potential overlap exists between Nav2 velocity smoothing and gate-side rate/safety limiting; they are not interchangeable, and this phase does not alter them.

## Latency candidates and evidence limits

Potential contributors are scan acquisition/publication, DDS delivery over Wi-Fi, executor scheduling, gate graph inspection, costmap/controller computation, UART Q/V exchange, and encoder-to-odom processing. Existing data cannot separate those causes for every STOP: a header age combines clock offset and pipeline time; footprint publication does not establish layer freshness; a zero command alone does not identify who requested it. Cross-host network latency is valid only when clock synchronization bounds are recorded. Preserve `unavailable` for missing DDS metadata.

## Minimal safe direction

Keep Nav2 as planner/controller and retain the existing gate, bridge, firmware watchdog, STOP verification and session checks. Add bounded asynchronous file logging at existing callback/timer boundaries; diagnostics must never gate motion. Use metadata-aware subscriptions already provided by the shared executor. Do not migrate to ros2_control, add a relay, or infer that the reference architecture is interruption-free. Any future simplification requires correlated traces and an independent safety review.

Source reference: [articubot_one Humble branch](https://github.com/joshnewans/articubot_one/tree/humble), including its ros2_control configuration and launch structure. Code inspection via browser was unavailable in this run; repo-local configuration and launch code were inspected directly, so detailed reference parameters remain unverified here.

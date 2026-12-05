# Phase 7B — Staged hardware validation plan

**Prepared only. None of these hardware steps were run.** Check this plan
against actual Pi profiles, LAN addresses, map and site procedure before use.

## Shared operator rules

- The master switch powers/disconnects motors, Pi and ESP32 together. There is
  no independent E-stop or motor-only isolator. A supervisor remains beside
  the switch whenever the robot is powered.
- Software STOP/shutdown is the normal end-of-test action. Removing master
  power is a separate full-robot power removal and also stops Pi/ESP processes.
- Do not deliberately create communication faults during physical motion.
- NORMAL_ZERO, automatic recovery, Gate ALLOW and HOLD_EXIT are not proof that
  motion resumed. Compare task/Goal events with accepted fresh Bridge nonzero
  commands and subsequent encoder feedback; retain the timestamp limitation.
- Close every terminal between independent steps unless stated otherwise. If
  any readiness/STOP condition fails, do not submit a goal.

## 7B.1 — Verify hardware, revisions and stage deployment

| Requirement | Plan |
| --- | --- |
| Hardware / power | Physical robot and Laptop required. Pi and ESP32 powered. Master switch ON for SSH access, so motors are powered too. No motion expected. |
| SSH | Required from Laptop after host key and IP are verified. |
| Terminals | One Laptop terminal for backup, staging and build. No Pi-local terminal is required if the approved remote deployment procedure is used. |
| Startup order | No ROS/motion launch. Close old bringup → verify STOP → back up → stage → hash/dependency checks → isolated build. |
| Stop condition | Unknown host/path, missing dependency, hash mismatch, low storage, unverified STOP, or robot movement: stop; do not continue to stationary collection. |

Use the checks and paths in DEPLOYMENT_AND_ROLLBACK.md and the current
my_amr/docs/PHASE_6F3.md deployment procedure only after substituting verified
active profile values. Expected output: backup path, matching hashes,
successful colcon package build, expected package prefix and no launch/motion
grant. Close the Laptop terminal when recorded. Master switch remains under
the supervisor's control.

## 7B.2 — Stationary OFF/ON collection (recommended first hardware run)

| Requirement | Plan |
| --- | --- |
| Hardware / power | Physical robot, Pi and ESP32 required and powered. Master switch ON. Motors are energized; physical motion is not expected because both sides use stationary_only:=true. |
| SSH | Existing amr-network.sh pi launcher uses the verified Pi connection. |
| Terminals | Exactly two, both on Laptop. Terminal 1 starts Pi processes; Terminal 2 starts Laptop Nav2/Gate/odometry. No Dashboard terminal or goal is needed. |
| Startup order | Terminal 1 first; wait for LiDAR sensitivity and UART startup complete. Then Terminal 2 with the verified map. |

Diagnostics OFF pass, unset:

    cd ~/Projects/PBL4_Dashboard
    env -u AMR_DIAGNOSTICS ./amr-network.sh pi navigation stationary_only:=true

For the Laptop process, use a second terminal:

    cd ~/Projects/PBL4_Dashboard
    env -u AMR_DIAGNOSTICS ./amr-network.sh laptop navigation \
      stationary_only:=true web_control:=true rviz:=false \
      map:="$HOME/dev_ws/maps/my_home_01.yaml"

The map path is the Quick Start example; verify that it exists and matches the
actual deployment before use. Diagnostics 0 may be used as the equivalent OFF
run. No Goal is submitted.

After safe shutdown and between runs, repeat with diagnostics ON using the
default writable directory on each host:

    cd ~/Projects/PBL4_Dashboard
    AMR_DIAGNOSTICS=1 ./amr-network.sh pi navigation stationary_only:=true

Then in Terminal 2:

    cd ~/Projects/PBL4_Dashboard
    AMR_DIAGNOSTICS=1 ./amr-network.sh laptop navigation stationary_only:=true web_control:=true rviz:=false map:="$HOME/dev_ws/maps/my_home_01.yaml"

The default directory resolves independently in each host process. Before
launch, check free space and permissions on both hosts.

**Expected:** LiDAR and Bridge become ready; no movement grant or goal exists;
diagnostics OFF creates no files; ON writes per-process JSONL; no unexpected
queue loss; STOP remains verified. **Stop:** missing/stale scan or feedback,
UART/Bridge fault, unexpected movement, logger/dependency failure when data
is required, or STOP not verified.

**End:** Ctrl+C Terminal 2, then Terminal 1. Wait for Pi output
Final STOP and stationary feedback verified. Close both. Keep power on only
for immediate authorized log retrieval; otherwise use the site shutdown
procedure and remember that master OFF also removes Pi/ESP power.

## 7B.3 — Controlled single Nav2 goal

| Requirement | Plan |
| --- | --- |
| Hardware / power | Robot, Pi and ESP powered; master switch ON; motion expected for a short supervised goal. |
| SSH | Yes, through the Pi launcher. |
| Terminals | Three on Laptop: Pi launch, Laptop navigation launch, Dashboard. |
| Startup order | Terminal 1 Pi → await LiDAR/UART ready; Terminal 2 Laptop Nav2 with verified map → await READY and correct localization/scan; Terminal 3 Dashboard → operator submits one short goal in a clear reviewed test area. |

Use the same commands as 7B.2 with stationary_only:=true removed from both
launches, then start Dashboard:

    cd ~/Projects/PBL4_Dashboard
    AMR_DIAGNOSTICS=1 ./amr-network.sh pi navigation

    cd ~/Projects/PBL4_Dashboard
    AMR_DIAGNOSTICS=1 ./amr-network.sh laptop navigation web_control:=true rviz:=false map:="$HOME/dev_ws/maps/my_home_01.yaml"

    cd ~/Projects/PBL4_Dashboard
    ./start-dashboard-ros.sh

No communication fault is injected. Expected output: one supervised goal,
observed motion, normal STOP, measured Bridge STOP and correct action result.
Stop immediately if scan/localization/Bridge becomes unhealthy or movement
does not follow the reviewed plan. Operator remains at the master switch.
Close Terminal 3, Terminal 2, then Terminal 1 after verified STOP.

Do not execute until the site/operator approves a movement plan that accounts
for the absence of an independent physical E-stop.

## 7B.4 — Consecutive goals and waypoint route

| Requirement | Plan |
| --- | --- |
| Hardware / power | Robot, Pi and ESP powered; master ON; controlled movement expected. |
| SSH | Yes. |
| Terminals | Same three Laptop terminals as 7B.3. |
| Startup order | Same as 7B.3; submit consecutive goals or the reviewed route only after READY and localization check. |

Use the same three commands as 7B.3. Do not deliberately interrupt the
network, LiDAR or UART while moving. Record natural data gaps, operator Pause,
explicit Resume and Cancel separately. Eligible automatic recovery should
retain existing mission semantics; explicit operator Pause still requires
operator Resume. Expected output: each action result and final verified STOP.
Stop if status, scan, localization, writer/session, or measured STOP is
uncertain. Close Dashboard, Laptop, Pi terminals in reverse startup order.

## 7B.5 — Collect logs and produce consolidated analysis

| Requirement | Plan |
| --- | --- |
| Hardware / power | No movement. Pi may remain powered for retrieval; if powered down, use the approved power procedure. |
| SSH | Yes, for Pi log retrieval. |
| Terminals | One Laptop terminal for copy, metadata and analyzer. |
| Startup order | All ROS/Dashboard terminals closed and final STOP recorded; copy logs before removing master power. |

From Laptop, set PI_HOST only to the host verified in
~/.config/pbl4/lan.env or the active network profile, then copy the Pi logs and
run the offline analyzer. Example:

    PI_HOST=robot1.local
    mkdir -p "$HOME/amr_debug/phase7b/pi"
    scp -r "ubuntu@$PI_HOST:~/.ros/amr-bringup/diagnostics/"* "$HOME/amr_debug/phase7b/pi/"
    python3 ~/Projects/PBL4_Dashboard/tools/amr_diagnostics_report.py \
      --laptop-dir "$HOME/.ros/amr-bringup/diagnostics" \
      --pi-dir "$HOME/amr_debug/phase7b/pi" \
      --output-dir "$HOME/amr_debug/phase7b/report"

Record run/session IDs, host clock verification, Git revisions, file hashes,
dropped events, storage state and operator observations. Preserve raw hardware
logs locally and protect them as operational data. Expected result: input
inventory, analyzer summary and explicit unavailable metrics. Stop analysis
if sessions are mixed, clocks are unverified, files are truncated, or the
report suggests causal linkage based only on nearby cross-host timestamps.
Close the Laptop terminal after recording the report path.

## Recommended first action

Start with 7B.1 verification and then 7B.2 diagnostics OFF stationary
collection. It needs the complete robot, Laptop, master switch ON and two
Laptop terminals for stationary startup. The supervisor stays beside the
master switch. No goal, ARM/motion grant, Dashboard session or physical
movement is part of this first run. Enable diagnostics for a comparable
second stationary run only after OFF startup and verified STOP succeed.

# Prepared deployment and rollback

**Prepared only. No SSH, Pi connection, copy, build or deployment command was
executed in Phase 7A.6.**

## Hardware and safety facts

The master switch powers or disconnects motors, Raspberry Pi 4 and ESP32-S3
together. There is no independent physical E-stop or motor-only power
isolator. A powered deployment/stationary check therefore has all three
powered. Keep a supervisor beside the master switch, keep motion activation
closed, and stop if the robot does not remain stationary. This is not a
movement-test safety plan. Before any physical movement, the site/operator
must approve a separate supervised procedure that uses the actual master
switch as the only stated physical power removal.

## Verify before any write

All terminal commands below are for a future, authorized Phase 7B deployment.
First close old bringup, request/verify software STOP and retain the operator's
current configuration. The exact remote host and directories must be read
from the current LAN/operator profiles and verified on Pi; values in this
repository are historical examples, not assertions about the connected robot.

On Laptop, from ~/Projects/PBL4_Dashboard, check the local source revisions,
configuration and disk:

    git -C ~/amr_phase_v3_work/ESP32_AMR rev-parse HEAD
    git -C ~/dev_ws/src/my_amr rev-parse HEAD
    git -C ~/Projects/PBL4_Dashboard rev-parse HEAD
    sha256sum ~/amr_phase_v3_work/ESP32_AMR/amr_navigation_bridge.py ~/amr_phase_v3_work/ESP32_AMR/amr_navigation_task.py ~/amr_phase_v3_work/ESP32_AMR/amr_navigation_velocity.py ~/amr_phase_v3_work/ESP32_AMR/amr_odom_from_joints.py ~/amr_phase_v3_work/ESP32_AMR/amr_diagnostics.py
    df -h "$HOME"

On the Pi, after its real host/path are verified, record its deployment
revisions, profiles, source file hashes, free space, and directory
permissions. Verify /opt/ros/humble, python3-serial, python3-yaml, rplidar_ros,
serial device paths, and the expected my_amr package prefix. A missing
dependency or mismatch is a stop condition.

## Backup and staged release

1. Back up the Laptop package/control directories, operator profile,
   ~/.config/pbl4/lan.env, selected map/config assets and current hashes.
2. Back up the Pi's active my_amr package/config/launch files, active control
   directory, operator profile and hashes. Keep the backup path printed by
   the command; verify every expected file exists before copy.
3. Stage the accepted my_amr and ESP32 host-control commits as one release.
   Include amr_diagnostics.py in Laptop and Pi control directories even when
   diagnostics will be OFF.
4. Build the ROS package in its existing isolated deployment overlay,
   following the current my_amr/docs/PHASE_6F3.md procedure after confirming
   its pi_setup, pi_control, and workspace paths against the live profile.
5. Compare source/destination SHA-256 hashes. Check helper readability and
   imports with the same Python used by launch. Check log-directory
   writability/free space. Do not launch an ARM or motion-grant command.

The old Phase 6F.3 sample uses ubuntu@192.168.50.11,
~/robot_ws/src_phase6f1/my_amr, ~/amr_uart_v33_phase6f1, and a phase-specific
install directory. The current package default profile uses different
names/addresses. The Phase 7B operator must substitute only values read from
the actual active profiles; the old sample must not be pasted unchanged.

## OFF and ON verification

First boot with diagnostics OFF (unset or 0) and stationary_only:=true.
Verify startup dependency checks, LiDAR/Bridge readiness, no motion grant,
final measured STOP, and no diagnostics directory/file. Then, if OFF is
stable, close the stack safely and run an equivalent stationary workload with
AMR_DIAGNOSTICS=1 and a dedicated AMR_DIAGNOSTICS_DIR. Verify per-process
JSONL files on Laptop/Pi, event timestamps and session fields, no unexpected
dropped_events, sufficient disk, and the same stationary/STOP result.

Default directory is ~/.ros/amr-bringup/diagnostics/. OFF must not create a
writer or Pi scan observer. ON failure to create the logger is visible on
stderr but is designed not to change control; treat inability to collect
required data as a failed diagnostics check, not a reason to enable motion.

## Rollback

1. Close Dashboard and stop Laptop bringup. Verify a final software STOP and
   stationary feedback. Keep the supervisor at the master switch.
2. Restore Laptop control scripts, helper, package/launch/config and profile
   from the same backup set; rebuild the matching overlay.
3. Restore the Pi control scripts, helper, package/launch/config and profile
   from the same backup set. Rebuild its matching overlay and verify package
   prefix/imports and hashes.
4. If the restored old preflight does not require amr_diagnostics.py, restore
   that matching settings/preflight version too. Never leave the Phase 7A
   preflight pointing at a missing helper.
5. Restart only the stationary_only:=true bringup. Confirm STOP/readiness and
   diagnostics OFF; close in reverse startup order and verify final STOP.
6. If software STOP cannot be verified, do not use rollback as a motion
   attempt. The master switch disconnects the entire robot; the supervisor
   uses the approved site procedure and then all Pi/ESP processes require a
   fresh startup.

## Future stationary startup terminal mapping

After deployment/build checks and with all terminals initially closed, the
planned first collection uses **two Laptop terminals**, no Dashboard and no
goal:

1. Terminal 1, Laptop: starts the Pi navigation-side processes through the
   existing network launcher. Wait for LiDAR sensitivity and UART startup
   completion.
2. Terminal 2, Laptop: starts the Laptop navigation stack with a verified
   map, no RViz and stationary_only:=true.
3. Stop in reverse order: Ctrl+C Terminal 2, then Terminal 1. Require the
   Pi's final verified STOP before ending the step.

Exact Phase 7B commands, expected output and stop conditions are in
PHASE_7B_HARDWARE_TEST_PLAN.md.

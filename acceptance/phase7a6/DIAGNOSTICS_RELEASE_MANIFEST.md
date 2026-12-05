# Phase 7A diagnostics release manifest

## Repositories and release branches

| Repository | URL | Active local branch | Intended branch |
| --- | --- | --- | --- |
| ESP32 host control | https://github.com/lolrrphagame/ESP32_AMR | phase6f1-bringup | phase6f1-bringup |
| ROS bringup | https://github.com/lolrrphagame/my_amr | phase6f1-bringup | phase6f1-bringup |
| Dashboard and analyzer | https://github.com/lolrrphagame/RobotAMR_WebDashboard | main | main |

The ESP32 local branch had no configured upstream, so branch intent was
verified against git ls-remote: remote phase6f1-bringup exactly matched local
HEAD 3698f53907b7edfe44512a2b15eed9f5b5518bc1. Remote ubuntu is an ancestor,
37 commits behind this release line; it is not the target. The my_amr and
Dashboard local heads also exactly matched their named remote branches before
release work. The exact post-publication hashes are in RELEASE_REVISIONS.json.

## Runtime file inventory

| Host/use | Required Phase 7A files |
| --- | --- |
| Laptop control directory | amr_navigation_velocity.py, amr_navigation_task.py, amr_odom_from_joints.py, amr_diagnostics.py, plus the existing Bridge base/control modules imported from that checkout |
| Pi control directory | amr_navigation_bridge.py, amr_diagnostics.py, and existing amr_ros2_bridge_v3*.py base modules |
| Laptop ROS overlay | my_amr package, launch files, package config, profile/map assets and dependencies; diagnostics environment is inherited by child processes |
| Laptop offline analysis | tools/amr_diagnostics_report.py; no ROS import or Dashboard server required |
| Dashboard | Existing FastAPI/React diagnostics UI; offline analyzer integration is not part of the live UI |

amr_diagnostics.py is mandatory in both control directories even with
diagnostics OFF: instrumented scripts import it and settings.py checks its
presence/readability at preflight. Stage it with the matching control scripts.
The helper uses Python standard library only.

## Runtime dependencies and build

- Ubuntu 22.04 and ROS 2 Humble on Laptop and Pi.
- ROS package dependencies from my_amr/package.xml: action_msgs,
  ament_index_python, geometry_msgs, launch, launch_ros, lifecycle_msgs,
  nav2_bringup, nav2_common, nav2_core, nav2_msgs,
  nav2_regulated_pure_pursuit_controller, nav2_rviz_plugins, nav_msgs, pluginlib,
  rcl, rclcpp, rcl_interfaces, rclpy, rmw_fastrtps_cpp,
  robot_state_publisher, rviz2, rviz_common, sensor_msgs, slam_toolbox,
  std_msgs, std_srvs, tf2_msgs, tf2_ros, and xacro. Build dependencies also
  include ament_cmake, ament_cmake_python and qtbase5-dev.
- The RPLIDAR launch uses the external rplidar_ros package; it is not listed as
  an exec_depend in package.xml and its availability/version on Pi is
  unverified.
- Python runtime dependencies include python3-serial (PySerial) and
  python3-yaml (PyYAML). colcon, ament_cmake, and ament_cmake_python are build
  requirements.
- Dashboard backend uses its existing backend/.venv; the analyzer itself needs
  only Python standard library.
- No ESP32 firmware build or flash is needed: Phase 7A changes do not touch
  firmware sources.

Pi package/driver versions and installed device paths have not been queried.
The first hardware stage must verify them on the actual Pi.

## Configuration and environment

- Default: diagnostics disabled. Only exact AMR_DIAGNOSTICS=1 enables a writer.
  Unset and 0 leave logging off.
- Optional AMR_DIAGNOSTICS_DIR selects the per-host output directory. Default
  is ~/.ros/amr-bringup/diagnostics/ on each host.
- Writer behavior: 1,024-event bounded queue, 4,000,000-byte rotation, three
  backups per process file, directory mode 0700. Queue loss is reported as
  cumulative dropped_events; logger failure is isolated from control.
- Laptop operator profile is ~/.config/my_amr/phase6f1.yaml; LAN settings are
  ~/.config/pbl4/lan.env. The repository's current bringup.yaml defaults do
  not prove the live Pi profile or IP.
- Existing Phase 6F.3 deployment notes document a Pi workspace at
  ~/robot_ws/src_phase6f1/my_amr and control directory
  ~/amr_uart_v33_phase6f1, with a phase-specific install overlay. The checked
  in package defaults instead include ~/robot_ws/install/setup.bash and
  ~/amr_uart_v33. Treat actual Pi source/install/control paths, IP, profile,
  map and device paths as unknown until verified on the device; do not assume
  that Pi matches the Laptop tree.

The release has no formal diagnostic schema_version; use exact repository
commit IDs as deployment identity. ROS package metadata still reports version
0.0.0, so it is not a release identifier.

## Backup, staged deployment and rollback dependencies

Before a Phase 7B write, record all three deployed Git revisions, copy the
current Pi package/control files and Laptop package/control files to a dated
backup, save both operator profiles and LAN config, and record SHA-256 hashes.
Keep the master switch and supervision semantics in
DEPLOYMENT_AND_ROLLBACK.md in view. Never treat the old “motor power
isolated” wording as a separate physical isolator.

The Phase 6F.3 procedure is the prepared source for Pi backup, rsync, colcon
build, package-prefix check and rollback. It is not executed in Phase 7A.6.
Use it only after confirming actual paths and adapting the commands to the
checked-out commit and current host profile. Keep deployment and rollback
sets compatible: settings.py, launch/package files, all instrumented Python
scripts and amr_diagnostics.py move together. If rolling back to a revision
that does not contain the helper, also restore the matching preflight code;
do not remove the helper while new preflight remains active.

After staging, verify hashes on both hosts, build the selected ROS package,
check imports/dependencies, check df -h and directory writability on both
hosts, confirm diagnostics OFF, then start only the documented
stationary_only:=true flow. Do not grant/submit a goal during first
verification. Detailed prepared commands and stop conditions are in
DEPLOYMENT_AND_ROLLBACK.md.

## Publication exclusions

The release excludes raw mock JSONL captures, the 655 KB synthetic benchmark
sample dump, Python caches, build products, and the unrelated
config/nav2_amr_real.yaml.bak. Compact analyzer tests construct temporary
records; summary reports retain synthetic values and benchmark provenance.
These excluded local user files were preserved in place.

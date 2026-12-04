"""Bounded read-only view of the Humble navigation graph."""
from collections import deque
from datetime import datetime, timezone
import json
import math
from pathlib import Path
import sys
import threading
import time


def yaw(rotation):
    return math.atan2(2 * (rotation.w * rotation.z + rotation.x * rotation.y),
                      1 - 2 * (rotation.y ** 2 + rotation.z ** 2))


def pose(position, rotation):
    return dict(x=position.x, y=position.y, yaw=yaw(rotation))


def transform_point(point, translation, rotation):
    x, y = point
    # Planar scan points have z=0. Preserve roll and pitch in the XY projection.
    return (
        (1 - 2 * (rotation.y ** 2 + rotation.z ** 2)) * x
        + 2 * (rotation.x * rotation.y - rotation.w * rotation.z) * y + translation.x,
        2 * (rotation.x * rotation.y + rotation.w * rotation.z) * x
        + (1 - 2 * (rotation.x ** 2 + rotation.z ** 2)) * y + translation.y,
    )


class RosMonitor:
    def __init__(self):
        self.lock = threading.Lock()
        self.stopping = threading.Event()
        self.grid = None
        self.sample = {}
        self.sample_at = 0.
        self.history = deque(maxlen=600)
        self.readiness = None
        self.drive_report_at = 0.
        self.error = None
        self.control = None
        self.web_goal_token = None
        self.thread = threading.Thread(target=self.run, name='ros2-monitor')
        self.thread.start()

    def close(self):
        self.stopping.set()
        self.thread.join()

    def snapshot(self):
        with self.lock:
            if self.sample and time.monotonic() - self.sample_at < .6:
                return self.sample
            return dict(state='ROS DISCONNECTED', reason=self.error or 'Waiting for fresh ROS 2 data')

    def samples(self):
        with self.lock:
            return list(self.history)

    def map(self):
        with self.lock:
            return self.grid

    def run(self):
        # The existing launcher sanitizes PYTHONPATH across the HTTPS boundary.
        # Humble supplies rclpy for the system Python used to create this venv.
        for path in ('/opt/ros/humble/lib/python3.10/site-packages',
                     '/opt/ros/humble/local/lib/python3.10/dist-packages',
                     '/usr/lib/python3/dist-packages'):
            installed = Path(path)
            if installed.is_dir() and str(installed) not in sys.path:
                sys.path.append(str(installed))
        try:
            self.spin()
        except Exception as exc:
            with self.lock:
                self.sample = {}
                self.grid = None
                self.error = f'ROS monitor stopped ({type(exc).__name__}). Check Humble environment.'
            import logging
            logging.getLogger(__name__).exception('ROS monitor stopped')

    def spin(self):
        import rclpy
        from action_msgs.msg import GoalStatusArray
        from nav_msgs.msg import OccupancyGrid, Odometry, Path as RosPath
        from nav2_msgs.action import FollowWaypoints, NavigateThroughPoses, NavigateToPose
        from rclpy.duration import Duration
        from rclpy.executors import SingleThreadedExecutor
        from rclpy.qos import qos_profile_action_status_default, qos_profile_sensor_data
        from rclpy.signals import SignalHandlerOptions
        from rclpy.time import Time
        from sensor_msgs.msg import LaserScan
        from std_msgs.msg import String
        from geometry_msgs.msg import Twist
        from tf2_ros import Buffer, TransformException, TransformListener

        context = rclpy.Context()
        rclpy.init(context=context, signal_handler_options=SignalHandlerOptions.NO)
        executor = SingleThreadedExecutor(context=context)
        node = rclpy.create_node('pbl4_web_monitor', context=context)
        executor.add_node(node)
        tf = Buffer(cache_time=Duration(seconds=3))
        listener = TransformListener(tf, node)
        current = {}
        revision = 0

        def receive_map(message):
            nonlocal revision
            info = message.info
            if (message.header.frame_id != 'map' or not 0 < info.resolution
                    or not 0 < info.width * info.height <= 1_000_000):
                return
            revision += 1
            grid = dict(width=info.width, height=info.height, resolution=info.resolution,
                        origin=pose(info.origin.position, info.origin.orientation),
                        data=list(message.data), revision=revision)
            with self.lock:
                self.grid = grid

        def retain(key, message):
            current[key] = (message, time.monotonic())

        def fresh(key, duration):
            sample = current.get(key)
            if sample and time.monotonic() - sample[1] <= duration:
                return sample[0]
            return None

        def stamped(key, duration, skew=0.):
            sample = fresh(key, duration)
            if sample is not None:
                age = (node.get_clock().now() - Time.from_msg(sample.header.stamp)).nanoseconds / 1e9
                if -skew <= age <= duration:
                    return sample
            return None

        def readiness(message):
            try:
                state = json.loads(message.data)
                if isinstance(state, dict):
                    self.readiness = state
                    stamp = state.get('sent_monotonic_ns')
                    self.drive_report_at = stamp / 1e9 if type(stamp) is int else 0.
            except ValueError:
                pass

        status_qos = qos_profile_action_status_default
        node.create_subscription(OccupancyGrid, '/map', receive_map, status_qos)
        for kind, topic, key in (
            (LaserScan, '/scan', 'scan'), (Odometry, '/odom', 'odom'),
            (Twist, '/amr/nav2_cmd_vel', 'command'),
        ):
            node.create_subscription(kind, topic, lambda msg, k=key: retain(k, msg),
                                     qos_profile_sensor_data)
        for channel in ('global_plan', 'local_plan'):
            node.create_subscription(RosPath, f'/amr/visualization/{channel}',
                                     lambda msg, key=channel: retain(key, msg), status_qos)
        node.create_subscription(String, '/amr/navigation_state', readiness, status_qos)
        actions_types = dict(navigate_to_pose=NavigateToPose,
                             navigate_through_poses=NavigateThroughPoses,
                             follow_waypoints=FollowWaypoints)
        for name, action_type in actions_types.items():
            node.create_subscription(GoalStatusArray, '/' + name + '/_action/status',
                                     lambda msg, k=name: retain(k, msg), status_qos)
            node.create_subscription(action_type.Impl.FeedbackMessage, '/' + name + '/_action/feedback',
                                     lambda msg, k=name + '_feedback': retain(k, msg),
                                     qos_profile_sensor_data)

        def active_goals():
            return any(
                entry.status in (1, 2, 3)
                for kind in actions_types
                if kind in current and node.count_publishers('/' + kind + '/_action/status') == 1
                for entry in current[kind][0].status_list
            )

        from .ros_control import RosControl
        self.control = RosControl(node, self, active_goals)

        def lookup(frame, stamp):
            try:
                return tf.lookup_transform('map', frame, stamp).transform
            except TransformException:
                return None

        projected = {}

        def project_path(key, task):
            msg = current.get(key, (None, 0.))[0]
            if (msg is None or not msg.poses or not task.get('started_ns')
                    or Time.from_msg(msg.header.stamp).nanoseconds < task['started_ns']):
                projected.pop(key, None)
                return []
            previous = projected.get(key)
            if previous is not None and previous[0] is msg:
                return previous[1]
            transform = None if msg.header.frame_id == 'map' else lookup(
                msg.header.frame_id, Time.from_msg(msg.header.stamp))
            if msg.header.frame_id != 'map' and transform is None:
                return []
            points = [(p.pose.position.x, p.pose.position.y)
                      for p in msg.poses[::max(1, math.ceil(len(msg.poses) / 400))]]
            if transform is not None:
                points = [transform_point(point, transform.translation, transform.rotation) for point in points]
            projected[key] = (msg, points)
            return points

        def update():
            map_available = node.count_publishers('/map') == 1
            if not map_available:
                with self.lock:
                    self.grid = None
            scan = stamped('scan', .50)
            odom = stamped('odom', .28, skew=.02)
            requested = fresh('command', .23)
            live_status = self.readiness or {}
            # The native velocity gate is local and reports its own monotonic send time.
            # A delayed DDS callback must not extend drive readiness.
            readiness_valid = (node.count_publishers('/amr/navigation_state') == 1
                               and 0. <= time.monotonic() - self.drive_report_at < .4)
            status = live_status if readiness_valid else {}
            recent_fault = status if status.get('fault') else None
            active_codes = {1: 'accepted', 2: 'executing', 3: 'canceling'}
            names = {**active_codes, 4: 'succeeded', 5: 'canceled', 6: 'aborted'}
            actions, progress = {}, {}
            for kind in actions_types:
                msg = current.get(kind, (None, 0.))[0] if node.count_publishers(
                    '/' + kind + '/_action/status') == 1 else None
                if msg and msg.status_list:
                    action = max(msg.status_list, key=lambda item: (
                        item.goal_info.stamp.sec, item.goal_info.stamp.nanosec))
                    actions[kind] = names.get(action.status, 'unknown')
                    feedback = fresh(kind + '_feedback', 2.)
                    if (action.status in active_codes and feedback is not None
                            and feedback.goal_id == action.goal_info.goal_id):
                        feedback = feedback.feedback
                        if kind == 'follow_waypoints':
                            progress[kind] = dict(waypoint=feedback.current_waypoint + 1)
                        else:
                            eta = feedback.estimated_time_remaining
                            progress[kind] = dict(distance_m=feedback.distance_remaining,
                                                  eta_s=eta.sec + eta.nanosec / 1e9)
                            if kind == 'navigate_through_poses':
                                progress[kind]['remaining'] = feedback.number_of_poses_remaining
            active = any(state in active_codes.values() for state in actions.values())
            task = dict(status.get('task') or {})
            operator_id = task.pop('operator_id', None)
            self.web_goal_token = (bytes.fromhex(operator_id) if isinstance(operator_id, str)
                                   and len(operator_id) == 32 and operator_id.startswith('50424c34')
                                   and all(c in '0123456789abcdef' for c in operator_id) else None)
            paused = task.get('phase') in ('paused', 'resume_requested')
            if task.get('action') and task.get('native_status'):
                actions[task['action']] = task['native_status']
                if task.get('total', 0) > 1:
                    progress[task['action']] = dict(waypoint=task['waypoint'], total=task['total'])
            drive = dict(status.get('drive', {}))
            velocity = [odom.twist.twist.linear.x, odom.twist.twist.angular.z] if odom else None
            if status.get('web_control') and (
                    (self.control.owner is not None and not paused)
                    or self.drive_report_at < self.control.stop_after
                    or velocity is None or any(abs(value) > .001 for value in velocity)):
                drive['stop_verified'] = False
            ready = bool(status.get('ready'))
            if status.get('web_control'):
                web_actions_ready = (self.control.navigate.server_is_ready()
                                     and self.control.waypoints.server_is_ready())
                ready = ready and web_actions_ready
                if task.get('resume_ready') and not web_actions_ready:
                    task['resume_ready'] = False
            if not task and self.control.replacement is not None and self.control.replacement_held:
                task = dict(phase='paused', reason='Replacement paused by STOP or lost control connection',
                            resume_ready=ready and drive.get('stop_verified') is True)
                paused = True
            state = 'READY' if ready else 'NAVIGATION NOT READY'
            if node.count_publishers('/scan') == 0 and node.count_publishers('/odom') == 0:
                state = 'ROS DISCONNECTED'
            elif recent_fault:
                state = 'FAULT'
            elif paused:
                state = 'PAUSED'
            elif status.get('mode') in ('mapping', 'teleop'):
                state = ('MAPPING' if status['mode'] == 'mapping' else 'MANUAL')
                if status.get('manual_active'):
                    state += ' · DRIVING'
            elif task.get('phase') == 'canceling':
                state = 'CANCELING'
            elif task.get('phase') == 'running' or (ready and active):
                state = 'RUNNING' if drive.get('state') == 'RUNNING' else 'GOAL ACTIVE'
            elif self.control.replacement is not None:
                state = 'REPLACING'
            elif odom is not None and drive.get('stop_verified') and not active and not ready:
                state = 'STOPPED'
            transform = lookup('base_link', Time.from_msg(odom.header.stamp)) if odom else None
            if scan is not None and not (
                scan.header.frame_id == 'laser_frame'
                and all(map(math.isfinite, (scan.range_min, scan.range_max, scan.angle_min,
                                            scan.angle_max, scan.angle_increment)))
                and 0. <= scan.range_min < scan.range_max and scan.range_max >= .1
                and 0. < scan.angle_increment and scan.angle_min < scan.angle_max
                and len(scan.ranges) > 1
                and any(math.isfinite(r) and r > 0. and scan.range_min <= r <= scan.range_max
                        for r in scan.ranges)
            ):
                scan = None
            scan_transform = lookup(scan.header.frame_id, Time.from_msg(scan.header.stamp)) if scan else None
            points, returns = [], []
            if scan is not None:
                stride = max(1, math.ceil(len(scan.ranges) / 360))
                for index in range(0, len(scan.ranges), stride):
                    distance = scan.ranges[index]
                    if math.isfinite(distance) and distance > 0. and scan.range_min <= distance <= scan.range_max:
                        angle = scan.angle_min + index * scan.angle_increment
                        returns.append((angle, distance))
                        if scan_transform is not None:
                            points.append(transform_point(
                                (distance * math.cos(angle), distance * math.sin(angle)),
                                scan_transform.translation, scan_transform.rotation))
            laser = None
            if scan is not None:
                stamp = Time.from_msg(scan.header.stamp).nanoseconds / 1e9
                laser = dict(frame=scan.header.frame_id,
                             timestamp=datetime.fromtimestamp(stamp, timezone.utc).isoformat(),
                             beam_count=len(scan.ranges), range_max=scan.range_max,
                             angle_min=scan.angle_min, angle_max=scan.angle_max, returns=returns)
            timestamp = datetime.now(timezone.utc).isoformat()
            map_pose = pose(transform.translation, transform.rotation) if transform else None
            odom_pose = pose(odom.pose.pose.position, odom.pose.pose.orientation) if odom else None
            task_poses = task.get('poses') or []
            goal = task_poses[task['waypoint'] - 1] if task_poses else None
            position_error = heading_error = None
            if goal is not None and map_pose is not None:
                position_error = math.hypot(goal['x'] - map_pose['x'], goal['y'] - map_pose['y'])
                heading_error = math.remainder(goal['yaw'] - map_pose['yaw'], math.tau)
            result = status.get('result') or {}
            global_plan = project_path('global_plan', task)
            local_plan = project_path('local_plan', task)
            paths_stale = (status.get('path_executing') is False or task.get('phase') != 'running' or any(
                points and Time.from_msg(current[key][0].header.stamp).nanoseconds < task.get('dispatch_ns', 0)
                for key, points in (('global_plan', global_plan), ('local_plan', local_plan))))
            has_telemetry = odom is not None or drive.get('measured_rpm') is not None or bool(task)
            with self.lock:
                self.sample_at = time.monotonic()
                self.sample = dict(
                    state=state, timestamp=timestamp if has_telemetry else None, ready=ready,
                    bridge_status_age_ms=status.get('bridge_status_age_ms'),
                    reason=(recent_fault or {}).get('reason') or task.get('reason') or status.get(
                        'reason', 'No verified drive readiness'),
                    pose=map_pose, odometry=odom_pose, drive_report_at=self.drive_report_at,
                    velocity=velocity,
                    requested=[requested.linear.x, requested.angular.z] if requested else None,
                    scan=points, laser=laser, lidar_available=scan_transform is not None,
                    global_plan=global_plan, local_plan=local_plan, paths_stale=paths_stale,
                    actions=actions, progress=progress, drive=drive, navigation_task=task,
                    web_control=status.get('web_control') is True,
                    mode=status.get('mode'), map_name=status.get('map_name'), map_id=status.get('map_id'),
                    legacy_home_map=status.get('legacy_home_map') is True,
                    manual_web=status.get('manual_web') is True,
                    manual_ready=status.get('manual_ready') is True,
                    manual_active=status.get('manual_active') is True,
                    web_result=self.control.last_result,
                    navigation_result=status.get('result'),
                    web_task_active=(self.control.owner is not None or self.web_goal_token is not None
                                     or self.control.replacement is not None),
                    map_revision=self.grid['revision'] if self.grid else None,
                )
                self.sample['speed_settings'] = self.control.speed_status(self.sample)
                if has_telemetry:
                    left, right = drive.get('measured_rpm') or (None, None)
                    limited_linear, limited_angular = drive.get('limited_body') or (None, None)
                    target_left, target_right = drive.get('limited_rpm') or (None, None)
                    configured_linear, configured_angular = self.sample['speed_settings']['confirmed'] or (None, None)
                    self.history.append(dict(
                        timestamp=timestamp,
                        source='ros2', odom_linear_mps=velocity[0] if velocity is not None else None,
                        odom_angular_rad_s=velocity[1] if velocity is not None else None,
                        requested_linear_mps=requested.linear.x if requested else None,
                        requested_angular_rad_s=requested.angular.z if requested else None,
                        configured_linear_mps=configured_linear, configured_angular_rad_s=configured_angular,
                        left_rpm=left, right_rpm=right,
                        left_target_rpm=target_left, right_target_rpm=target_right,
                        left_error_rpm=target_left - left if None not in (target_left, left) else None,
                        right_error_rpm=target_right - right if None not in (target_right, right) else None,
                        limited_linear_mps=limited_linear, limited_angular_rad_s=limited_angular,
                        goal_x=(goal or {}).get('x'), goal_y=(goal or {}).get('y'),
                        goal_yaw_rad=(goal or {}).get('yaw'),
                        map_x=(map_pose or {}).get('x'), map_y=(map_pose or {}).get('y'),
                        map_yaw_rad=(map_pose or {}).get('yaw'),
                        odom_x=(odom_pose or {}).get('x'), odom_y=(odom_pose or {}).get('y'),
                        odom_yaw_rad=(odom_pose or {}).get('yaw'),
                        goal_position_error_m=position_error, goal_heading_error_rad=heading_error,
                        task_started_ns=task.get('started_ns'), native_started_ns=task.get('dispatch_ns'),
                        task_phase=task.get('phase'), task_reason=task.get('reason'),
                        waypoint=task.get('waypoint'), native_status=task.get('native_status'),
                        stop_reason=drive.get('stop_reason'), command_revoke_reason=drive.get('last_revoke_reason'),
                        command_revoke_ns=drive.get('last_revoke_ns'),
                        feedback_stop_ns=drive.get('feedback_stop_ns'),
                        uart_query_ms=drive.get('uart_query_ms'), joint_gap_ms=drive.get('joint_gap_ms'),
                        uart_velocity_ms=drive.get('uart_velocity_ms'), command_dds_ms=drive.get('command_dds_ms'),
                        command_to_uart_ms=drive.get('command_to_uart_ms'),
                        loop_interval_ms=drive.get('loop_interval_ms'),
                        loop_duration_ms=drive.get('loop_duration_ms'),
                        bridge_status_age_ms=status.get('bridge_status_age_ms'),
                        task_result=result.get('status'), task_result_reason=result.get('reason'),
                        task_finished_ns=result.get('finished_ns')))
        node.create_timer(.2, update)
        try:
            while not self.stopping.is_set():
                executor.spin_once(timeout_sec=.1)
        finally:
            self.control.suspend()
            listener.unregister()
            executor.shutdown()
            node.destroy_node()
            rclpy.try_shutdown(context=context)

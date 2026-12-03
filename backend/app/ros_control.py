"""Native Humble actions whose local drive lease vanishes on process exit."""
from concurrent.futures import Future
import fcntl
from math import cos, floor, sin
import os
from pathlib import Path
from queue import Empty, Full, Queue
import secrets
import stat
import time

from pydantic import BaseModel, FiniteFloat, Field


class MapPose(BaseModel):
    x: FiniteFloat
    y: FiniteFloat
    yaw: FiniteFloat = Field(ge=-3.142, le=3.142)


class BrowserOwner:
    def __init__(self):
        self.deadline = time.monotonic() + 1.
        self.closed = False

    def valid(self):
        return not self.closed and time.monotonic() < self.deadline


class DriveLease:
    def __init__(self):
        self.token = b'PBL4' + secrets.token_bytes(12)
        directory = Path('/tmp') / f'my-amr-bringup-{os.getuid()}'
        directory.mkdir(mode=0o700, exist_ok=True)
        info = directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError('Navigation lease directory must be private and owned by this user')
        self.path = directory / f'web-{self.token.hex()}'
        self.expiry = None
        self.fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_RDWR | os.O_CLOEXEC, 0o600)
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self.refresh()
        except BaseException:
            self.close()
            raise

    def refresh(self):
        # Expiry is independently checked by the command source even if this
        # backend stops scheduling its ROS timer while its process stays alive.
        now = time.monotonic_ns()
        if self.expiry is not None and now >= self.expiry:
            raise ValueError('Web motion lease expired')
        self.expiry = now + 250_000_000
        os.pwrite(self.fd, self.expiry.to_bytes(8, 'big'), 0)

    def request_resume(self):
        now = time.monotonic_ns()
        if self.expiry is None or now >= self.expiry:
            raise ValueError('Web motion lease expired')
        os.pwrite(self.fd, now.to_bytes(8, 'big'), 8)

    def close(self):
        os.close(self.fd)
        self.path.unlink(missing_ok=True)


def map_cell(grid, target):
    x, y = target.x - grid['origin']['x'], target.y - grid['origin']['y']
    angle = grid['origin']['yaw']
    col = floor((cos(angle) * x + sin(angle) * y) / grid['resolution'])
    row = floor((-sin(angle) * x + cos(angle) * y) / grid['resolution'])
    if not (0 <= col < grid['width'] and 0 <= row < grid['height']):
        raise ValueError('Point is outside the ROS map')
    return grid['data'][row * grid['width'] + col]


class RosControl:
    def __init__(self, node, monitor, active_goals):
        from geometry_msgs.msg import PoseStamped, PoseWithCovarianceStamped, TwistStamped
        from nav2_msgs.action import NavigateThroughPoses, NavigateToPose
        from rcl_interfaces.srv import GetParameters, SetParameters
        from rclpy.action import ActionClient
        from unique_identifier_msgs.msg import UUID

        self.node, self.monitor, self.active_goals = node, monitor, active_goals
        self.commands = Queue(maxsize=8)
        self.pose_message, self.initial_message = PoseStamped, PoseWithCovarianceStamped
        from rclpy.duration import Duration
        from rclpy.qos import QoSProfile, ReliabilityPolicy
        self.manual_message = TwistStamped
        self.manual_publisher = node.create_publisher(
            TwistStamped, '/amr/manual_web_intent',
            QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT,
                       lifespan=Duration(seconds=.15)))
        self.manual_owner = None
        self.manual_press = 0
        self.manual_direction = None
        self.manual_until = 0.
        self.manual_speed = .045
        self.uuid = UUID
        self.single, self.route = NavigateToPose, NavigateThroughPoses
        self.navigate = ActionClient(node, self.single, '/navigate_to_pose')
        self.waypoints = ActionClient(node, self.route, '/navigate_through_poses')
        self.initial = node.create_publisher(self.initial_message, '/initialpose', 10)
        self.parameters = node.create_client(SetParameters, '/controller_server/set_parameters')
        self.read_parameters = node.create_client(GetParameters, '/controller_server/get_parameters')
        self.next_speed_query = 0.
        self.task = self.owner = self.lease = self.handle = self.result = None
        self.last_result = None
        self.stop_after = time.monotonic()
        self.setting_speed = None
        self.speed = None
        self.command_ready = node.create_guard_condition(self.process_command)
        node.create_timer(.05, self.tick)

    def submit(self, operation, payload, owner):
        result = Future()
        if operation == 'manual':
            payload = dict(payload, received_ns=time.time_ns(), received_at=time.monotonic())
        try:
            self.commands.put_nowait((operation, payload, owner, result))
        except Full as exc:
            raise ValueError('ROS control queue busy') from exc
        if operation == 'manual':
            self.command_ready.trigger()
        return result

    def tick(self):
        state = self.monitor.snapshot()
        web_control = state.get('web_control')
        if self.manual_owner and (not self.manual_owner.valid()
                                  or not state.get('manual_web')
                                  or time.monotonic() >= self.manual_until):
            self.release_manual()
        if self.speed is None and web_control and time.monotonic() >= self.next_speed_query:
            self.next_speed_query = time.monotonic() + 2.
            if self.read_parameters.service_is_ready():
                request = self.read_parameters.srv_type.Request(names=['FollowPath.desired_linear_vel'])
                self.read_parameters.call_async(request).add_done_callback(self.speed_read)
        if self.owner and (not self.owner.valid() or not web_control):
            self.stop()
        elif self.lease is not None:
            try:
                self.lease.refresh()
            except (ValueError, OSError):
                self.stop()
        self.process_command()

    def process_command(self):
        try:
            operation, payload, owner, result = self.commands.get_nowait()
        except Empty:
            return
        if result.set_running_or_notify_cancel():
            try:
                result.set_result(self.command(operation, payload, owner))
            except (ValueError, OSError, RuntimeError) as exc:
                result.set_exception(exc)

    def speed_read(self, future):
        if future.exception() is None:
            values = future.result().values
            if self.speed is None and values and values[0].type == 3:
                self.speed = values[0].double_value

    def stop(self):
        if self.lease is not None:
            self.lease.close()
            self.lease = None
        if self.handle is not None and self.handle.accepted:
            self.handle.cancel_goal_async()
            self.handle = None

    def publish_manual(self, phase, stamp):
        message = self.manual_message()
        message.header.stamp.sec, message.header.stamp.nanosec = divmod(stamp, 1_000_000_000)
        message.header.frame_id = f'manual/{self.manual_press}'
        if phase != 'stop':
            message.twist.linear.x, message.twist.angular.z = self.manual_direction
        self.manual_publisher.publish(message)

    def release_manual(self):
        if self.manual_owner is not None:
            self.publish_manual('stop', time.time_ns())
            self.manual_owner = self.manual_direction = None

    def manual_command(self, operation, payload, owner, state):
        if not state.get('manual_web'):
            raise ValueError('Manual command requires exclusive Web Manual mode')
        if operation == 'manual_speed':
            speed = float(payload['value'])
            if (self.manual_owner is not None or state.get('manual_active')
                    or state.get('drive', {}).get('stop_verified') is not True
                    or speed not in (.045, .05)):
                raise ValueError('Manual speed needs verified STOP and an available cap')
            self.manual_speed = speed
            return 'Manual speed applied'
        phase = payload.get('phase')
        if phase == 'stop':
            if self.manual_owner is owner:
                self.release_manual()
            return 'Manual STOP requested'
        received_at = payload['received_at']
        now = time.monotonic()
        if now - received_at >= .15:
            return None
        if phase == 'start':
            directions = dict(forward=(self.manual_speed, 0.), backward=(-self.manual_speed, 0.),
                              left=(0., .25), right=(0., -.25))
            direction = directions.get(payload.get('direction'))
            if self.manual_owner is not None or not state.get('manual_ready') or direction is None:
                raise ValueError('Manual direction needs verified STOP and a fresh hold')
            self.manual_direction = direction
            self.manual_owner = owner
            self.manual_press = payload['received_ns']
        elif phase != 'hold' or self.manual_owner is not owner or now >= self.manual_until:
            return None
        self.manual_until = received_at + .15
        self.publish_manual(phase, payload['received_ns'])
        return None

    def stamped(self, target):
        msg = self.pose_message()
        msg.header.frame_id = 'map'
        msg.header.stamp = self.node.get_clock().now().to_msg()
        msg.pose.position.x, msg.pose.position.y = target.x, target.y
        msg.pose.orientation.z = sin(target.yaw / 2.)
        msg.pose.orientation.w = cos(target.yaw / 2.)
        return msg

    def command(self, operation, payload, owner):
        if not owner.valid():
            raise ValueError('Browser control connection expired')
        state = self.monitor.snapshot()
        if operation in ('manual', 'manual_speed'):
            return self.manual_command(operation, payload, owner, state)
        if operation in ('cancel', 'stop'):
            if operation == 'stop':
                self.release_manual()
            if operation == 'cancel' and self.owner is not owner:
                raise ValueError('This connection does not own the task')
            self.stop()
            return 'Cancel requested; wait for measured STOP'
        if state.get('web_control') is not True:
            raise ValueError('Web does not currently own Navigation. Start the Laptop with web_control:=true.')
        if operation == 'resume':
            if self.owner is not owner or self.lease is None:
                raise ValueError('This connection does not own the paused task')
            if not (state.get('navigation_task') or {}).get('resume_ready'):
                raise ValueError('Resume requires fresh ROS feedback and verified STOP')
            self.lease.request_resume()
            return 'Resume requested'
        if (self.owner is not None or self.setting_speed is not None or self.active_goals()
                or state.get('drive', {}).get('stop_verified') is not True):
            raise ValueError('Verified STOP with no active goal is required')
        velocity = state.get('velocity')
        if velocity is None or any(abs(v) > .001 for v in velocity):
            raise ValueError('Fresh stationary odometry is required')
        if operation == 'speed':
            if not state.get('ready'):
                raise ValueError('Navigation is unavailable')
            speed = float(payload['value'])
            if speed not in (.045, .05) or not self.parameters.service_is_ready():
                raise ValueError('Choose the available 0.045 or 0.050 m/s setting')
            from rclpy.parameter import Parameter
            request = self.parameters.srv_type.Request()
            request.parameters = [Parameter('FollowPath.desired_linear_vel', value=speed)
                                  .to_parameter_msg()]
            self.setting_speed = self.parameters.call_async(request)
            def configured(future):
                self.setting_speed = None
                if all(item.successful for item in future.result().results):
                    self.speed = speed
            self.setting_speed.add_done_callback(configured)
            return 'Speed request submitted'
        grid = self.monitor.map()
        if grid is None:
            raise ValueError('Live map unavailable')
        if operation in ('pose', 'navigate'):
            points = [MapPose.model_validate(payload.get('pose'))]
        elif operation == 'route':
            values = payload.get('poses')
            if not isinstance(values, list) or not 2 <= len(values) <= 32:
                raise ValueError('A route needs two to 32 points')
            points = [MapPose.model_validate(item) for item in values]
        else:
            raise ValueError('Unknown ROS control operation')
        if any(map_cell(grid, point) != 0 for point in points):
            raise ValueError('Choose a known free cell')
        targets = [self.stamped(point) for point in points]
        if operation == 'pose':
            initial = self.initial_message()
            initial.header = targets[0].header
            initial.pose.pose = targets[0].pose
            initial.pose.covariance[0] = initial.pose.covariance[7] = .25
            initial.pose.covariance[35] = .06854
            if self.initial.get_subscription_count() < 1:
                raise ValueError('AMCL initial pose subscriber unavailable')
            self.initial.publish(initial)
            return 'Initial pose sent to AMCL'
        action = self.navigate if operation == 'navigate' else self.waypoints
        if not state.get('ready') or not action.server_is_ready():
            raise ValueError('Navigation is unavailable')
        mission = self.single.Goal(pose=targets[0]) if operation == 'navigate' else self.route.Goal(poses=targets)
        self.lease = DriveLease()
        self.owner = owner
        self.last_result = 'submitted'
        try:
            self.task = action.send_goal_async(mission, goal_uuid=self.uuid(uuid=list(self.lease.token)))
        except Exception:
            self.finish('submission failed')
            raise
        self.task.add_done_callback(self.accepted)
        return 'Submitted to native Nav2'

    def accepted(self, future):
        try:
            self.handle = future.result()
            if not self.handle.accepted:
                self.finish('rejected')
                return
            self.last_result = 'accepted'
            self.result = self.handle.get_result_async()
            self.result.add_done_callback(self.completed)
            if self.lease is None:
                self.stop()
        except Exception:
            self.finish('action response unavailable')

    def completed(self, future):
        try:
            status = {4: 'succeeded', 5: 'canceled', 6: 'aborted'}.get(future.result().status, 'unknown')
        except Exception:
            status = 'result unavailable'
        self.finish(status)

    def finish(self, outcome):
        if self.lease is not None:
            self.lease.close()
        self.task = self.owner = self.lease = self.handle = self.result = None
        self.last_result = outcome
        self.stop_after = time.monotonic()

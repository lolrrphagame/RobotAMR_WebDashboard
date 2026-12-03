"""Native Humble actions whose local drive lease vanishes on process exit."""
from concurrent.futures import Future
import fcntl
from itertools import count
from math import cos, floor, sin
import os
from pathlib import Path
from queue import Empty, Full, PriorityQueue
import secrets
import stat
import time

from pydantic import BaseModel, FiniteFloat, Field

from .configuration import ConfigurationStore

SPEED_PARAMETERS = ('FollowPath.desired_linear_vel', 'FollowPath.rotate_to_heading_angular_vel')


class RosSpeedPreferences(BaseModel):
    manual: tuple[FiniteFloat, FiniteFloat] | None = None
    navigation: tuple[FiniteFloat, FiniteFloat] | None = None


class MapPose(BaseModel):
    x: FiniteFloat
    y: FiniteFloat
    yaw: FiniteFloat = Field(ge=-3.142, le=3.142)


class BrowserOwner:
    def __init__(self):
        self.account = None
        self.deadline = time.monotonic() + 1.
        self.closed = False

    def valid(self):
        return not self.closed and time.monotonic() < self.deadline


class DriveLease:
    def __init__(self, token=None):
        self.token = token if token is not None else b'PBL4' + secrets.token_bytes(12)
        directory = Path('/tmp') / f'my-amr-bringup-{os.getuid()}'
        directory.mkdir(mode=0o700, exist_ok=True)
        info = directory.lstat()
        if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError('Navigation lease directory must be private and owned by this user')
        self.path = directory / f'web-{self.token.hex()}'
        self.expiry = None
        flags = os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR | os.O_CLOEXEC
        self.fd = os.open(self.path, flags | (os.O_EXCL if token is None else 0), 0o600)
        try:
            fcntl.flock(self.fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BaseException:
            os.close(self.fd)
            raise
        try:
            os.ftruncate(self.fd, 0)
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
        self.request(8)

    def request_stop(self):
        self.request(16)

    def request(self, offset):
        now = time.monotonic_ns()
        if self.expiry is None or now >= self.expiry:
            raise ValueError('Web motion lease expired')
        os.pwrite(self.fd, now.to_bytes(8, 'big'), offset)

    def close(self):
        try:
            self.path.unlink(missing_ok=True)
        finally:
            os.close(self.fd)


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
        from rcl_interfaces.srv import GetParameters, SetParametersAtomically
        from rclpy.action import ActionClient
        from unique_identifier_msgs.msg import UUID

        self.node, self.monitor, self.active_goals = node, monitor, active_goals
        self.commands = PriorityQueue(maxsize=9)
        self.command_order = count()
        self.operator_stop_at = 0.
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
        self.manual_speed = None
        self.uuid = UUID
        self.single, self.route = NavigateToPose, NavigateThroughPoses
        self.navigate = ActionClient(node, self.single, '/navigate_to_pose')
        self.waypoints = ActionClient(node, self.route, '/navigate_through_poses')
        self.initial = node.create_publisher(self.initial_message, '/initialpose', 10)
        self.parameters = node.create_client(SetParametersAtomically, '/controller_server/set_parameters_atomically')
        self.read_parameters = node.create_client(GetParameters, '/controller_server/get_parameters')
        self.next_speed_query = 0.
        self.speed_query = None
        self.task = self.owner = self.lease = self.handle = self.result = None
        self.last_result = None
        self.goal_token = None
        self.replacement = None
        self.replacement_held = False
        self.cancel_requested = False
        self.cancel_pending = None
        self.next_cancel = 0.
        self.stop_after = time.monotonic()
        self.setting_speed = None
        self.speed = None
        self.speed_note = ''
        self.restore_speed = True
        config = Path(os.getenv('ROBOT_CONFIG_PATH', Path(__file__).resolve().parents[1] / 'data' / 'robot-config.json'))
        self.speed_store = ConfigurationStore(config.with_name('ros-speeds.json'))
        try:
            self.speed_preferences = RosSpeedPreferences.model_validate(self.speed_store.read() or {})
        except (OSError, ValueError):
            self.speed_preferences = RosSpeedPreferences()
            self.speed_note = 'Saved speed settings could not be read'
        self.command_ready = node.create_guard_condition(self.process_command)
        node.create_timer(.05, self.tick)

    def submit(self, operation, payload, owner):
        result = Future()
        received_at = time.monotonic()
        if operation == 'manual':
            payload = dict(payload, received_ns=time.time_ns(), received_at=received_at)
        stop = operation == 'stop'
        if not stop and self.commands.qsize() >= 8:
            raise ValueError('ROS control queue busy')
        try:
            self.commands.put_nowait((not stop, next(self.command_order), received_at,
                                      operation, payload, owner, result))
        except Full as exc:
            raise ValueError('ROS control queue busy') from exc
        if stop or operation == 'manual':
            self.command_ready.trigger()
        return result

    def tick(self):
        state = self.monitor.snapshot()
        web_control = state.get('web_control')
        if self.manual_owner and (not self.manual_owner.valid()
                                  or not state.get('manual_web')
                                  or time.monotonic() >= self.manual_until):
            self.release_manual()
        self.update_speeds(state)
        if self.owner and (not self.owner.valid() or not web_control):
            if self.lease is not None or self.replacement is not None:
                self.suspend()
        elif self.lease is not None:
            try:
                self.lease.refresh()
            except (ValueError, OSError):
                self.suspend()
        self.process_command()
        if self.cancel_requested:
            self.cancel_native()
        self.dispatch_replacement(state)

    def process_command(self):
        try:
            _, _, received_at, operation, payload, owner, result = self.commands.get_nowait()
        except Empty:
            return
        if result.set_running_or_notify_cancel():
            try:
                if operation in ('navigate', 'route', 'resume') and received_at <= self.operator_stop_at:
                    raise ValueError('Navigation request preceded operator STOP')
                result.set_result(self.command(operation, payload, owner))
            except (ValueError, OSError, RuntimeError) as exc:
                result.set_exception(exc)

    @staticmethod
    def supported_speed(pair, choices):
        return bool(pair and len(pair) == 2 and all(value in choices.get(key, ())
                                                    for key, value in zip(('linear', 'angular'), pair)))

    def speed_block(self, state, manual):
        if not state.get('manual_web' if manual else 'web_control'):
            return 'Exclusive Web Control required'
        if self.manual_owner or state.get('manual_active'):
            return 'Manual input is held'
        if self.owner or self.replacement or state.get('navigation_task') or self.active_goals():
            return 'Active mission'
        if state.get('state') == 'FAULT' or not self.stationary(state):
            return 'Verified STOP and stationary odometry required'
        if not manual and (self.speed is None or not self.parameters.service_is_ready()):
            return 'Controller unavailable'
        if self.setting_speed is not None:
            return 'Waiting for controller confirmation'
        if not state.get('drive', {}).get('speed_choices'):
            return 'Waiting for Motor Bridge speed limits'
        return ''

    def speed_status(self, state):
        choices = state.get('drive', {}).get('speed_choices') or {}
        mode = 'manual' if state.get('mode') in ('mapping', 'teleop') else 'navigation'
        manual = mode == 'manual'
        return dict(choices=choices, mode=mode, confirmed=self.manual_speed if manual else self.speed,
                    blocked=self.speed_block(state, manual), message=self.speed_note)

    def store_speed(self, mode, pair):
        settings = self.speed_preferences.model_copy(update={mode: pair})
        self.speed_store.write(settings)
        self.speed_preferences = settings

    def update_speeds(self, state):
        choices = state.get('drive', {}).get('speed_choices') or {}
        if self.manual_speed is None and choices.get('manual_default'):
            saved = self.speed_preferences.manual
            self.manual_speed = saved if self.supported_speed(saved, choices) else tuple(choices['manual_default'])
        if not state.get('web_control'):
            self.restore_speed = True
        if not self.read_parameters.service_is_ready():
            self.speed = None
            self.restore_speed = True
        now = time.monotonic()
        if self.setting_speed is not None and now >= self.speed_deadline:
            self.setting_speed.cancel()
            self.setting_speed = None
            self.speed_note = 'Controller confirmation timed out'
        if now >= self.next_speed_query and self.setting_speed is None and self.read_parameters.service_is_ready():
            self.next_speed_query = now + 2.
            if self.speed_query is not None and not self.speed_query.done():
                self.speed_query.cancel()
            self.speed_query = self.read_parameters.call_async(
                self.read_parameters.srv_type.Request(names=list(SPEED_PARAMETERS)))
            self.speed_query.add_done_callback(self.speed_read)
        saved = self.speed_preferences.navigation
        if self.restore_speed and self.supported_speed(saved, choices) and not self.speed_block(state, False):
            self.restore_speed = False
            if saved != self.speed:
                self.apply_navigation_speed(saved, persist=False)

    def speed_read(self, future):
        if future is self.speed_query and self.setting_speed is None:
            self.speed = self.speed_values(future)

    @staticmethod
    def speed_values(future):
        if not future.cancelled() and future.exception() is None:
            values = future.result().values
            if len(values) == len(SPEED_PARAMETERS) and all(value.type == 3 for value in values):
                return tuple(value.double_value for value in values)
        return None

    def apply_navigation_speed(self, pair, *, persist=True):
        from rclpy.parameter import Parameter

        def confirmed(future):
            if self.setting_speed is not future:
                return
            self.setting_speed = None
            self.speed = self.speed_values(future)
            if self.speed != pair:
                self.speed_note = 'Controller readback differs from requested speeds'
                return
            try:
                if persist:
                    self.store_speed('navigation', pair)
            except ValueError:
                self.speed_note = 'Speeds confirmed by Nav2 but could not be saved'
                return
            self.speed_note = 'Navigation speeds confirmed'

        def configured(future):
            if self.setting_speed is not future:
                return
            if future.cancelled() or future.exception() is not None or not future.result().result.successful:
                self.setting_speed = None
                self.speed_note = 'Controller rejected the requested speeds'
                return
            self.setting_speed = self.read_parameters.call_async(
                self.read_parameters.srv_type.Request(names=list(SPEED_PARAMETERS)))
            self.setting_speed.add_done_callback(confirmed)

        self.restore_speed = False
        self.speed_note = 'Waiting for controller confirmation'
        self.speed_deadline = time.monotonic() + 3.
        params = [Parameter(name, value=value).to_parameter_msg() for name, value in zip(SPEED_PARAMETERS, pair)]
        self.setting_speed = self.parameters.call_async(self.parameters.srv_type.Request(parameters=params))
        self.setting_speed.add_done_callback(configured)

    def choose_speed(self, payload, state, mode):
        blocked = self.speed_block(state, mode == 'manual')
        if blocked:
            raise ValueError(blocked)
        choices = state['drive']['speed_choices']
        if payload.get('restore') is True:
            pair = tuple(choices[f'{mode}_default'])
        elif 'value' in payload and 'linear' not in payload and 'angular' not in payload:
            current = self.manual_speed if mode == 'manual' else self.speed
            pair = (float(payload['value']), (current or choices[f'{mode}_default'])[1])
        else:
            pair = (float(payload['linear']), float(payload['angular']))
        if not self.supported_speed(pair, choices):
            raise ValueError('Choose available linear and angular speeds')
        return pair

    def release_lease(self):
        if self.lease is not None:
            self.lease.close()
            self.lease = None

    def suspend(self):
        # Loss of the browser (or this backend's shutdown) revokes motion only.
        self.release_lease()
        self.replacement_held = self.replacement is not None
        self.stop_after = time.monotonic()

    @staticmethod
    def same_operator(current, owner):
        return (current is owner or current is not None and not current.valid()
                and owner.account is not None and owner.account == current.account)

    def can_manage(self, owner):
        return self.same_operator(self.owner, owner)

    def owns_replacement(self, owner):
        return self.replacement is not None and self.same_operator(self.replacement[2], owner)

    def cancel(self):
        self.release_lease()
        self.stop_after = time.monotonic()
        self.cancel_requested = True
        self.cancel_native()

    def cancel_native(self):
        if (self.handle is None or self.cancel_pending is not None
                or time.monotonic() < self.next_cancel):
            return
        self.next_cancel = time.monotonic() + .5
        try:
            pending = self.handle.cancel_goal_async()
        except (RuntimeError, ValueError):
            return
        self.cancel_pending = pending

        def canceled(future):
            if self.cancel_pending is future and (future.exception() is not None
                                                  or not future.result().goals_canceling):
                self.cancel_pending = None

        pending.add_done_callback(canceled)

    def adopt(self, owner, state):
        task = state.get('navigation_task') or {}
        token = self.monitor.web_goal_token
        if self.owner is not None or token is None or task.get('phase') != 'paused':
            return
        # Reattach only by an authorized operation and only once the gate is
        # already paused. Locking the existing lease excludes a live backend.
        from rclpy.action.client import ClientGoalHandle
        if task['action'] == 'navigate_to_pose':
            action, action_type = self.navigate, self.single
        elif task['action'] == 'navigate_through_poses':
            action, action_type = self.waypoints, self.route
        else:
            return
        if not action.server_is_ready():
            raise ValueError('Navigation action unavailable')
        lease = DriveLease(token)
        try:
            handle = ClientGoalHandle(
                action, self.uuid(uuid=list(token)), action_type.Impl.SendGoalService.Response(accepted=True))
            result = handle.get_result_async()
        except BaseException:
            lease.close()
            raise
        self.lease, self.owner, self.goal_token = lease, owner, token
        self.handle, self.result = handle, result
        result.add_done_callback(self.completed)

    def stationary(self, state):
        velocity = state.get('velocity')
        return (state.get('drive', {}).get('stop_verified') is True
                and velocity is not None and all(abs(v) <= .001 for v in velocity))

    def dispatch_replacement(self, state):
        if self.replacement is None:
            return
        operation, points, owner, map_id = self.replacement
        if not owner.valid() or state.get('state') == 'FAULT':
            self.replacement_held = True
        if (self.replacement_held or self.owner is not None or not state.get('web_control')
                or not state.get('ready') or self.active_goals() or not self.stationary(state)
                or state.get('drive_report_at', 0.) < self.stop_after):
            return
        grid = self.monitor.map()
        if grid is None:
            return
        self.replacement = None
        try:
            if state.get('map_id') != map_id:
                raise ValueError('Map changed before replacement')
            if any(map_cell(grid, point) != 0 for point in points):
                raise ValueError('Replacement needs a known free cell')
            self.start(operation, points, owner)
        except (ValueError, OSError, RuntimeError) as exc:
            self.last_result = str(exc)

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
            pair = self.choose_speed(payload, state, 'manual')
            self.store_speed('manual', pair)
            self.manual_speed = pair
            self.speed_note = 'Manual speeds confirmed'
            return self.speed_note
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
            if self.manual_speed is None:
                raise ValueError('Motor Bridge speed limits unavailable')
            linear, angular = self.manual_speed
            directions = dict(forward=(linear, 0.), backward=(-linear, 0.),
                              left=(0., angular), right=(0., -angular))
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
        if operation == 'stop':
            self.operator_stop_at = time.monotonic()
            self.release_manual()
            self.replacement_held = self.replacement is not None
            self.stop_after = self.operator_stop_at
            if self.lease is not None:
                try:
                    self.lease.request_stop()
                except (ValueError, OSError):
                    self.suspend()
            return 'STOP requested; wait for measured STOP'
        if operation == 'cancel':
            self.adopt(owner, state)
            if not self.can_manage(owner) and not self.owns_replacement(owner):
                raise ValueError('This connection does not own the task')
            self.replacement = None
            if self.owner is not None:
                self.cancel()
            return 'Cancel requested; wait for measured STOP'
        if state.get('web_control') is not True:
            raise ValueError('Web does not currently own Navigation. Start the Laptop with web_control:=true.')
        if operation == 'resume':
            if not (state.get('navigation_task') or {}).get('resume_ready'):
                raise ValueError('Resume requires fresh ROS feedback and verified STOP')
            if self.replacement_held and self.owns_replacement(owner):
                operation, points, _, map_id = self.replacement
                self.replacement = operation, points, owner, map_id
                self.replacement_held = False
                return 'Resume queued; waiting for safe motion'
            self.adopt(owner, state)
            if not self.can_manage(owner) or self.cancel_requested:
                raise ValueError('This connection does not own the paused task')
            if self.lease is None:
                self.lease = DriveLease(self.goal_token)
            self.lease.request_resume()
            self.owner = owner
            return 'Resume queued; waiting for safe motion'
        if operation == 'speed':
            pair = self.choose_speed(payload, state, 'navigation')
            self.apply_navigation_speed(pair)
            return self.speed_note
        replacing = operation in ('navigate', 'route') and (
            self.owner is not None or self.replacement is not None or state.get('web_task_active'))
        if replacing:
            if ((self.owner is not None and not self.can_manage(owner))
                    or (self.replacement is not None and not self.owns_replacement(owner))):
                raise ValueError('This connection does not own the task')
        elif (self.owner is not None or self.setting_speed is not None or self.active_goals()
              or not self.stationary(state)):
            raise ValueError('Verified STOP and fresh stationary odometry with no active goal are required')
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
        if operation == 'pose':
            target = self.stamped(points[0])
            initial = self.initial_message()
            initial.header = target.header
            initial.pose.pose = target.pose
            initial.pose.covariance[0] = initial.pose.covariance[7] = .25
            initial.pose.covariance[35] = .06854
            if self.initial.get_subscription_count() < 1:
                raise ValueError('AMCL initial pose subscriber unavailable')
            self.initial.publish(initial)
            return 'Initial pose sent to AMCL'
        if replacing:
            action = self.navigate if operation == 'navigate' else self.waypoints
            if not action.server_is_ready():
                raise ValueError('Navigation is unavailable')
            if (self.owner is None and self.replacement is None
                    and (state.get('navigation_task') or {}).get('phase')):
                self.adopt(owner, state)
                if self.owner is None:
                    raise ValueError('Wait for the previous Web task to pause')
            self.replacement = (operation, points, owner, state.get('map_id'))
            self.replacement_held = False
            self.last_result = 'Replacement waiting for verified STOP'
            if self.owner is not None:
                self.owner = owner
                self.cancel()
            return 'Replacement waiting for verified STOP'
        if not state.get('ready'):
            raise ValueError('Navigation is unavailable')
        self.start(operation, points, owner)
        return 'Submitted to Nav2'

    def start(self, operation, points, owner):
        action = self.navigate if operation == 'navigate' else self.waypoints
        if not action.server_is_ready():
            raise ValueError('Navigation is unavailable')
        targets = [self.stamped(point) for point in points]
        mission = self.single.Goal(pose=targets[0]) if operation == 'navigate' else self.route.Goal(poses=targets)
        self.lease = DriveLease()
        self.goal_token = self.lease.token
        self.owner = owner
        self.last_result = 'submitted'
        try:
            self.task = action.send_goal_async(mission, goal_uuid=self.uuid(uuid=list(self.goal_token)))
        except Exception:
            self.finish('submission failed')
            raise
        self.task.add_done_callback(self.accepted)

    def accepted(self, future):
        if self.task is not future:
            return
        try:
            self.handle = future.result()
            if not self.handle.accepted:
                self.finish('rejected')
                return
            self.last_result = 'accepted'
            self.result = self.handle.get_result_async()
            self.result.add_done_callback(self.completed)
            if self.cancel_requested:
                self.cancel_native()
        except Exception:
            self.finish('action response unavailable')

    def completed(self, future):
        if self.result is not future:
            return
        try:
            status = {4: 'succeeded', 5: 'canceled', 6: 'aborted'}.get(future.result().status, 'unknown')
        except Exception:
            status = 'result unavailable'
        self.finish(status)

    def finish(self, outcome):
        self.release_lease()
        self.task = self.owner = self.handle = self.result = self.goal_token = None
        self.cancel_requested = False
        self.cancel_pending = None
        self.last_result = outcome
        self.stop_after = time.monotonic()

from concurrent.futures import Future
import fcntl
from itertools import count
import math
from pathlib import Path
from queue import PriorityQueue
import time
import subprocess
import sys
from types import SimpleNamespace

import pytest

from app.configuration import ConfigurationStore
from app.ros_control import BrowserOwner, DriveLease, MapPose, RosControl, RosSpeedPreferences, map_cell


def test_rotated_occupancy_and_map_bounds():
    grid = dict(origin=dict(x=-2., y=1., yaw=math.pi / 2), resolution=.5,
                width=2, height=2, data=[0, 100, 20, -1])
    assert map_cell(grid, MapPose(x=-2.25, y=1.75, yaw=0)) == 100
    assert map_cell(grid, MapPose(x=-2.75, y=1.25, yaw=0)) == 20
    with pytest.raises(ValueError, match='outside'):
        map_cell(grid, MapPose(x=-1.9, y=1.25, yaw=0))
    with pytest.raises(ValueError):
        MapPose(x=float('nan'), y=0, yaw=0)


def test_manual_speed_validation_and_saved_preferences(tmp_path):
    control = RosControl.__new__(RosControl)
    control.speed_store = ConfigurationStore(tmp_path / 'ros-speeds.json')
    control.speed_preferences = RosSpeedPreferences()
    control.manual_owner = control.owner = control.replacement = control.setting_speed = None
    control.active_goals = lambda: False
    state = dict(manual_web=True, velocity=(0., 0.), drive=dict(
        stop_verified=True, speed_choices=dict(linear=(.045, .05), angular=(.20, .25),
                                               manual_default=(.045, .25))))
    assert control.manual_command('manual_speed', dict(linear=.05, angular=.20), None, state)
    assert RosSpeedPreferences.model_validate(control.speed_store.read()).manual == (.05, .20)
    state['manual_active'] = True
    with pytest.raises(ValueError, match='Manual input'):
        control.manual_command('manual_speed', dict(restore=True), None, state)
    state['manual_active'] = False
    with pytest.raises(ValueError, match='available'):
        control.manual_command('manual_speed', dict(linear=.06, angular=.20), None, state)
    assert control.manual_speed == (.05, .20)
    control.manual_command('manual_speed', dict(restore=True), None, state)
    assert RosSpeedPreferences.model_validate(control.speed_store.read()).manual == (.045, .25)


def test_saved_navigation_speed_is_restored_once_at_verified_stop(tmp_path):
    store = ConfigurationStore(tmp_path / 'ros-speeds.json')
    store.write(RosSpeedPreferences(navigation=(.045, .20)))
    control = RosControl.__new__(RosControl)
    control.speed_preferences = RosSpeedPreferences.model_validate(store.read())
    control.manual_speed = None
    control.speed = (.05, .25)
    control.restore_speed = True
    control.next_speed_query = float('inf')
    control.manual_owner = control.owner = control.replacement = control.setting_speed = None
    control.active_goals = lambda: False
    control.read_parameters = control.parameters = SimpleNamespace(service_is_ready=lambda: True)
    writes = []
    control.apply_navigation_speed = lambda pair, *, persist: writes.append((pair, persist))
    state = dict(web_control=True, velocity=(.05, 0.), drive=dict(
        stop_verified=False, speed_choices=dict(linear=(.045, .05), angular=(.20, .25))))
    control.update_speeds(state)
    assert not writes
    state['velocity'] = (0., 0.)
    state['drive']['stop_verified'] = True
    control.update_speeds(state)
    control.update_speeds(state)
    assert writes == [((.045, .20), False)]


def test_kernel_invalidates_lease_on_sigkill():
    command = ('from app.ros_control import DriveLease; import time; '
               'lease = DriveLease(); print(lease.path, flush=True); time.sleep(10)')
    child = subprocess.Popen([sys.executable, '-c', command], stdout=subprocess.PIPE, text=True)
    path = None
    try:
        path = Path(child.stdout.readline().strip())
        assert bytes.fromhex(path.name.removeprefix('web-')).startswith(b'PBL4')
        with path.open('rb') as probe, pytest.raises(BlockingIOError):
            fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
        child.kill()
        child.wait(timeout=5)
        with path.open('rb') as probe:
            fcntl.flock(probe, fcntl.LOCK_EX | fcntl.LOCK_NB)
    finally:
        if child.poll() is None:
            child.kill()
        child.wait()
        if path is not None and path.is_file():
            path.unlink()


def test_a_stalled_owner_expires_before_process_death():
    lease = DriveLease()
    try:
        expiry = int.from_bytes(lease.path.read_bytes(), 'big')
        assert expiry > time.monotonic_ns()
        time.sleep(.27)
        assert expiry < time.monotonic_ns()
        with pytest.raises(ValueError, match="expired"):
            lease.refresh()
    finally:
        lease.close()
    assert not lease.path.exists()


def test_resume_uses_the_owning_lease_without_extending_it():
    lease = DriveLease()
    try:
        before = lease.expiry
        lease.request_resume()
        data = lease.path.read_bytes()
        assert int.from_bytes(data[:8], 'big') == before
        assert 0 < int.from_bytes(data[8:], 'big') < before
        lease.refresh()
        assert lease.path.read_bytes()[8:] == data[8:]
        lease.expiry = 0
        with pytest.raises(ValueError, match='expired'):
            lease.request_resume()
    finally:
        lease.close()


def test_stop_and_resume_keep_independent_operator_timestamps():
    lease = DriveLease()
    try:
        lease.request_stop()
        data = lease.path.read_bytes()
        stop = int.from_bytes(data[16:24], 'big')
        assert 0 < stop < lease.expiry
        assert int.from_bytes(data[8:16], 'big') == 0
        with pytest.raises(BlockingIOError):
            DriveLease(lease.token)
        lease.request_resume()
        data = lease.path.read_bytes()
        assert stop < int.from_bytes(data[8:16], 'big') < lease.expiry
        assert int.from_bytes(data[16:24], 'big') == stop
    finally:
        lease.close()
    resumed = DriveLease(lease.token)
    try:
        assert len(resumed.path.read_bytes()) == 8
    finally:
        resumed.close()



def test_late_native_result_cannot_clear_the_replacement():
    control = RosControl.__new__(RosControl)
    control.task, control.result = Future(), Future()
    control.owner, control.lease = object(), object()
    current = control.task, control.result, control.owner, control.lease
    late_result = Future()
    late_result.set_result(SimpleNamespace(status=6))
    control.completed(late_result)
    control.accepted(late_result)
    assert (control.task, control.result, control.owner, control.lease) == current



def test_stop_precedes_an_older_queued_navigation_request():
    control = RosControl.__new__(RosControl)
    control.commands = PriorityQueue(maxsize=9)
    control.command_order = count()
    control.command_ready = SimpleNamespace(trigger=lambda: None)
    control.operator_stop_at = 0.
    control.lease = control.replacement = None
    control.manual_owner = None
    control.monitor = SimpleNamespace(snapshot=lambda: {})
    owner = BrowserOwner()
    goal = control.submit('navigate', {'pose': {}}, owner)
    stop = control.submit('stop', {}, owner)
    control.process_command()
    assert 'STOP requested' in stop.result()
    assert not goal.done()
    control.process_command()
    with pytest.raises(ValueError, match='preceded operator STOP'):
        goal.result()

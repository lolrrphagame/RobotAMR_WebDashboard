import fcntl
import math
from pathlib import Path
import time
import subprocess
import sys

import pytest

from app.ros_control import DriveLease, MapPose, map_cell


def test_rotated_occupancy_and_map_bounds():
    grid = dict(origin=dict(x=-2., y=1., yaw=math.pi / 2), resolution=.5,
                width=2, height=2, data=[0, 100, 20, -1])
    assert map_cell(grid, MapPose(x=-2.25, y=1.75, yaw=0)) == 100
    assert map_cell(grid, MapPose(x=-2.75, y=1.25, yaw=0)) == 20
    with pytest.raises(ValueError, match='outside'):
        map_cell(grid, MapPose(x=-1.9, y=1.25, yaw=0))
    with pytest.raises(ValueError):
        MapPose(x=float('nan'), y=0, yaw=0)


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

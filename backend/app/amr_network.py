"""Run the existing ROS/HTTPS entry points with the defense LAN settings."""
import argparse
import ipaddress
import os
from pathlib import Path
import re
import select
import shlex
import socket
import subprocess
import tempfile
import time

from .lan_config import LanConfig, ROOT, lan_bind, read_config
from .lan_network import RFC1918, ip_json

DEFAULT_CONFIG = Path.home() / '.config/pbl4/lan.env'
ROS_SETUP = '/opt/ros/humble/setup.bash'
LAPTOP_SETUP = '$HOME/dev_ws/install/setup.bash'
PI_SETUP = '$HOME/robot_ws/install-navigation/setup.bash'
MODES = ('mapping', 'navigation', 'teleop')
CLOCK_BUDGET_NS = 20_000_000


def private_lan_address(value):
    address = ipaddress.IPv4Address(value)
    if not any(address in subnet for subnet in RFC1918):
        raise ValueError(f'{address} must be a private LAN IPv4 address')
    return address


def dds_profile(ip):
    loopback = '' if str(ip) == '127.0.0.1' else '\n                <address>127.0.0.1</address>'
    return f'''<?xml version="1.0" encoding="UTF-8" ?>
<profiles xmlns="http://www.eprosima.com/XMLSchemas/fastRTPS_Profiles">
    <transport_descriptors>
        <transport_descriptor>
            <transport_id>pbl4_lan</transport_id>
            <type>UDPv4</type>
            <interfaceWhiteList>
                <address>{ip}</address>{loopback}
            </interfaceWhiteList>
        </transport_descriptor>
    </transport_descriptors>
    <participant profile_name="pbl4_lan" is_default_profile="true">
        <rtps>
            <userTransports><transport_id>pbl4_lan</transport_id></userTransports>
            <useBuiltinTransports>false</useBuiltinTransports>
        </rtps>
    </participant>
</profiles>
'''


def domain_id(values):
    domain = values.get('ROS_DOMAIN_ID', '42')
    if not re.fullmatch(r'[0-9]{1,3}', domain) or int(domain) > 232:
        raise ValueError('ROS_DOMAIN_ID must be an integer from 0 to 232')
    return str(int(domain))


def ros_setup(domain, overlay):
    setup = f'source {ROS_SETUP} || exit\n'
    if overlay:
        setup += f'source "{overlay}" || exit\n'
    return setup + f'''unset FASTDDS_DEFAULT_PROFILES_FILE ROS_DISCOVERY_SERVER ROS_SUPER_CLIENT
export FASTRTPS_DEFAULT_PROFILES_FILE="$profile" SKIP_DEFAULT_XML=1
export ROS_DOMAIN_ID={domain} ROS_LOCALHOST_ONLY=0 RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export RMW_FASTRTPS_PUBLICATION_MODE=ASYNCHRONOUS RMW_FASTRTPS_USE_QOS_FROM_XML=0
'''


def write_laptop_profile(ip):
    directory = Path.home() / '.cache/pbl4/dds'
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = directory / f'fastdds-{ip}.xml'
    # Per-address files let an existing participant continue to use its original profile.
    with tempfile.NamedTemporaryFile(mode='w', dir=directory, delete=False) as profile:
        profile.write(dds_profile(ip))
    os.replace(profile.name, path)
    return path


def pi_connection(values, laptop):
    networks = [ipaddress.IPv4Interface(f'{laptop}/{address["prefixlen"]}').network
                for row in ip_json('-4', 'address', 'show', 'up')
                for address in row.get('addr_info', []) if address.get('local') == laptop]
    if not networks:
        raise ValueError(f'LAN_BIND_IP {laptop} is not assigned to an active Laptop interface')
    hostname = values.get('PI_HOSTNAME', 'robot1.local').lower()
    if hostname and not re.fullmatch(r'[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?', hostname):
        raise ValueError('PI_HOSTNAME must be a hostname, or empty to use PI_IP directly')
    candidates = set()
    if hostname:
        try:
            candidates = {ipaddress.IPv4Address(entry[4][0]) for entry in
                          socket.getaddrinfo(hostname, None, socket.AF_INET, socket.SOCK_STREAM)}
        except socket.gaierror:
            pass
    candidates = {address for address in candidates if any(address in network for network in networks)
                  and str(address) != laptop}
    if len(candidates) == 1:
        pi = candidates.pop()
    elif values.get('PI_IP'):
        pi = private_lan_address(values['PI_IP'])
    else:
        raise ValueError(f'{hostname or "Pi"} has no unique IPv4 address on the Laptop LAN. Set PI_IP in lan.env.')
    if not any(pi in network for network in networks) or str(pi) == laptop:
        raise ValueError(f'Pi address {pi} is outside the connected LAN of Laptop {laptop}. Update PI_IP in lan.env.')
    user = values.get('PI_SSH_USER', 'ubuntu')
    if not re.fullmatch(r'[a-zA-Z_][a-zA-Z0-9_-]*', user):
        raise ValueError('PI_SSH_USER must be a local account name')
    interface = values.get('DDS_PI_INTERFACE', 'auto')
    if interface != 'auto' and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,14}', interface):
        raise ValueError('DDS_PI_INTERFACE must be auto or a Linux interface name')
    alias = hostname or 'robot1.local'
    ssh = ['ssh', '-4', '-b', laptop, '-o', 'ConnectTimeout=5', '-o', 'StrictHostKeyChecking=yes',
           '-o', f'HostKeyAlias={alias}', '-o', 'ServerAliveInterval=5', '-o', 'ServerAliveCountMax=3']
    addr = ['ip', '-4', '-o', 'address', 'show', 'up']
    if interface != 'auto':
        addr += ['dev', interface]
    return str(pi), f'{user}@{pi}', ssh, shlex.join(addr)


def verify_pi_script(pi, addr):
    return f'''set -e
addr=$({addr})
if ! printf '%s\\n' "$addr" | awk '$4 ~ /^{pi.replace('.', '[.]')}\\// {{ found=1; print "Pi DDS interface: " $2, $4 }} END {{ exit !found }}'; then
    echo "Pi Ethernet/Wi-Fi address {pi} does not match lan.env" >&2
    exit 1
fi
'''


def check_clock(ssh, target, pi_check):
    clock = 'import sys, time\nfor line in sys.stdin:\n print(time.time_ns(), flush=True)'
    remote = shlex.join(['bash', '-c', pi_check + 'exec python3 -u -c ' + shlex.quote(clock)])
    with subprocess.Popen([*ssh, '-T', target, remote], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as child:
        def read(timeout):
            if not select.select([child.stdout], [], [], timeout)[0]:
                raise ValueError('Timed out measuring Pi clock over SSH')
            line = child.stdout.readline()
            if not line:
                raise ValueError('Pi clock check could not read SSH output. Verify the Pi address, interface and SSH host key.')
            return line.decode().strip()

        try:
            print(read(15), flush=True)  # Pi interface line also warms up the SSH connection.
            bounds = []
            for _ in range(12):
                start = time.time_ns()
                child.stdin.write(b'time\n')
                child.stdin.flush()
                remote_time = int(read(3))
                end = time.time_ns()
                if start <= end:
                    bounds.append((remote_time - end, remote_time - start))
            if not bounds:
                raise ValueError('Laptop clock changed during the check. Verify Chrony and retry.')
            low, high = min(bounds, key=lambda interval: max(abs(n) for n in interval))
            print(f'Pi minus Laptop clock offset is within [{low / 1e6:+.2f}, {high / 1e6:+.2f}] ms.')
            if max(abs(low), abs(high)) >= CLOCK_BUDGET_NS:
                raise ValueError('Clock check needs a measured bound under 20 ms. Sync with the LAN Chrony source and retry.')
        finally:
            child.stdin.close()
            try:
                child.wait(timeout=2)
            except subprocess.TimeoutExpired:
                child.kill()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', default=os.environ.get('PBL4_NETWORK_CONFIG', DEFAULT_CONFIG))
    sub = parser.add_subparsers(dest='command', required=True)
    sub.add_parser('check', help='show LAN addresses and test SSH and clock offset')
    sub.add_parser('ssh', help='open a verified SSH shell on the Pi')
    for role in ('pi', 'laptop'):
        command = sub.add_parser(role, help=f'run Terminal {1 if role == "pi" else 2}')
        command.add_argument('mode', choices=MODES)
        command.add_argument('args', nargs=argparse.REMAINDER)
    ros = sub.add_parser('ros', help='run a Laptop ROS CLI command in the same DDS environment')
    ros.add_argument('args', nargs=argparse.REMAINDER)
    dashboard = sub.add_parser('dashboard', help='run Terminal 3')
    dashboard.add_argument('--config', default=argparse.SUPPRESS)
    dashboard.add_argument('--check', action='store_true')
    args = parser.parse_args()
    try:
        run(args)
    except (ValueError, OSError) as exc:
        parser.exit(1, f'ERROR: {exc}\n')


def run(args):
    values = read_config(args.config)
    domain = domain_id(values)
    laptop = lan_bind(values)
    arguments = getattr(args, 'args', [])
    if arguments[:1] == ['--']:
        arguments = arguments[1:]
    if args.command == 'dashboard':
        command = [str(ROOT / 'start-dashboard-lan.sh'), '--config', str(args.config)]
        if args.check:
            command.append('--check')
        profile = write_laptop_profile(laptop)
        script = 'profile=$1; shift\n' + ros_setup(domain, None) + 'export PBL4_ROBOT_MODE=ros2\nexec "$@"'
        os.execvp('bash', ['bash', '-c', script, 'pbl4', str(profile), *command])
    if args.command == 'ros':
        if not arguments:
            raise ValueError('Usage: ./amr-network.sh ros -- ros2 <command>')
        profile = write_laptop_profile(laptop)
        script = 'profile=$1; shift\n' + ros_setup(domain, LAPTOP_SETUP) + 'exec "$@"'
        os.execvp('bash', ['bash', '-c', script, 'pbl4', str(profile), *arguments])

    pi, target, ssh, addr = pi_connection(values, laptop)
    if args.command == 'ssh':
        os.execvp('ssh', [*ssh, target])
    if args.command == 'check':
        config = LanConfig.load(args.config)
        print(f'Laptop {laptop} · Pi {target} · ROS domain {domain} · Dashboard {config.origin}', flush=True)
        check_clock(ssh, target, verify_pi_script(pi, addr))
        return

    reserved = {'pi', 'laptop', 'public_domain', 'mode', 'legacy_navigation', 'legacy_teleop'}
    if any(argument.split(':=', 1)[0] in reserved for argument in arguments):
        raise ValueError('Use lan.env for network settings and the mode argument for the native launch mode')
    addresses = [f'pi:={pi}', f'laptop:={laptop}', f'public_domain:={domain}']
    if args.command == 'pi':
        command = shlex.join(['ros2', 'launch', 'my_amr', 'robot_bringup.launch.py',
                              f'mode:={args.mode}', *addresses, *arguments])
        if not any(arg.startswith('control_dir:=') for arg in arguments):
            command += ' control_dir:="$HOME/amr_uart_navigation"'
        script = verify_pi_script(pi, addr) + '''profile=$(mktemp)
trap 'rm -f -- "$profile"' EXIT
printf '%s' "$1" > "$profile"
''' + ros_setup(domain, PI_SETUP) + command
        remote = shlex.join(['bash', '-c', script, 'pbl4', dds_profile(pi)])
        os.execvp('ssh', [*ssh, '-t', target, remote])
    profile = write_laptop_profile(laptop)
    script = 'profile=$1; shift\n' + ros_setup(domain, LAPTOP_SETUP) + 'exec "$@"'
    command = ['ros2', 'launch', 'my_amr', f'{args.mode}.launch.py', *addresses, *arguments]
    os.execvp('bash', ['bash', '-c', script, 'pbl4', str(profile), *command])


if __name__ == '__main__':
    main()

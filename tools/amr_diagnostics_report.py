#!/usr/bin/env python3
"""Offline correlation and reporting for AMR diagnostic JSONL logs.

The analyzer never compares monotonic clocks across hosts. Cross-host one-way
latency is reported only when an event includes an explicit verified clock
bound; local intervals and durations remain local to their emitting process.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path


METRICS = {
    'scan_publish_interval_ms': ('scan_sample', 'publisher_interval_ms'),
    'scan_callback_interval_ms': (('scan_sample', 'pi_scan_sample'), 'callback_interval_ms'),
    'scan_header_age_ms': (('scan_sample', 'pi_scan_sample', 'gate_tick', 'gate_state'), 'scan_header_age_ms'),
    'publisher_side_delay_ms': (('scan_sample', 'pi_scan_sample'), 'publisher_minus_header_ms'),
    'dds_delivery_latency_ms': (('scan_sample', 'pi_scan_sample'), 'dds_delivery_ms'),
    'callback_scheduling_delay_ms': (('scan_sample', 'pi_scan_sample', 'gate_tick', 'gate_state'), 'callback_delay_ms'),
    'callback_execution_duration_ms': (('scan_sample', 'pi_scan_sample', 'odometry_sample'), 'callback_duration_ms'),
    'navigation_gate_tick_interval_ms': (('gate_tick', 'gate_state'), 'tick_interval_ms'),
    'navigation_gate_execution_ms': (('gate_tick', 'gate_state'), 'tick_duration_ms'),
    'dds_graph_inspection_ms': (('gate_tick', 'gate_state', 'bridge_tick'), 'graph_inspection_ms'),
    'controller_command_interval_ms': (('gate_tick', 'gate_state', 'navigation_command_received'), 'command_interval_ms'),
    'controller_command_age_ms': (('gate_tick', 'gate_state', 'navigation_command_received'), 'command_age_ms'),
    'pi_bridge_loop_interval_ms': ('bridge_tick', 'loop_interval_ms'),
    'pi_bridge_loop_duration_ms': ('bridge_tick', 'loop_duration_ms'),
    'command_to_uart_duration_ms': (('bridge_tick', 'navigation_command_sent'), 'uart_velocity_ms'),
    'uart_round_trip_ms': ('uart_transaction', 'uart_round_trip_ms'),
    'encoder_feedback_interval_ms': ('encoder_feedback', 'feedback_interval_ms'),
    'odometry_callback_duration_ms': ('odometry_sample', 'odometry_callback_duration_ms'),
    'stop_verification_ms': ('measured_stop_verified', 'stop_verification_duration_ms'),
    'hold_duration_ms': ('HOLD_EXIT', 'hold_duration_ms'),
    'automatic_recovery_ms': ('RECOVERY_STAGE_END', 'duration_ms'),
}

def _events(value):
    return {value} if isinstance(value, str) else set(value)

def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)

def percentile(values, p):
    """Linear-interpolated percentile; return None when there are no samples."""
    if not values:
        return None
    xs = sorted(float(x) for x in values)
    rank = (len(xs) - 1) * p
    low, high = math.floor(rank), math.ceil(rank)
    return xs[low] + (xs[high] - xs[low]) * (rank - low)

def _identity(row):
    base = (row.get('host'), row.get('process_instance'))
    if row.get('task_id') or row.get('native_goal_id'):
        return base + ('goal', row.get('task_id'), row.get('native_goal_id'))
    return base + ('bridge', row.get('session_id'), row.get('bridge_session'), row.get('firmware_boot_id'))

def _clock_verified(row):
    v = row.get('clock_verification')
    return v in ('verified', 'bounded', 'synchronized', 'verified_bounded') and _num(row.get('clock_uncertainty_ms'))

def read_logs(paths):
    rows, malformed, sources, duplicates = [], [], [], 0
    seen = set()
    for path in sorted(set(Path(p) for p in paths)):
        sources.append(str(path))
        try:
            lines = path.read_text(encoding='utf-8', errors='replace').splitlines()
        except OSError as exc:
            malformed.append({'file': str(path), 'line': 0, 'error': str(exc)})
            continue
        for n, line in enumerate(lines, 1):
            if not line.strip():
                continue
            try:
                row = json.loads(line)
                if not isinstance(row, dict):
                    raise ValueError('JSONL record is not an object')
            except (json.JSONDecodeError, ValueError) as exc:
                malformed.append({'file': str(path), 'line': n, 'error': str(exc)})
                continue
            # Exact duplicate records from overlapping rotated files count once.
            fingerprint = json.dumps(row, sort_keys=True, separators=(',', ':'))
            if fingerprint in seen:
                duplicates += 1
                continue
            seen.add(fingerprint)
            row['_source_file'], row['_source_line'] = str(path), n
            rows.append(row)
    rows.sort(key=lambda r: (str(r.get('host', '')), str(r.get('process_instance', '')),
                             r.get('monotonic_ns') if _num(r.get('monotonic_ns')) else float('inf'),
                             r.get('wall_time_ns') if _num(r.get('wall_time_ns')) else float('inf')))
    return rows, malformed, sources, duplicates

def _event_time(row):
    ns = row.get('wall_time_ns')
    if _num(ns):
        return dt.datetime.fromtimestamp(ns / 1e9, tz=dt.timezone.utc).isoformat()
    return row.get('wall_time')

def _cause(row):
    return str(row.get('cause_code') or row.get('reason') or row.get('outcome') or 'INSUFFICIENT_EVIDENCE')

def _category(cause, row):
    c = cause.upper()
    if c in {'NORMAL_ZERO', 'GOAL_REACHED', 'NAV2_ZERO', 'DIRECTION_CHANGE', 'WAYPOINT_TRANSITION',
             'OPERATOR_PAUSE', 'OPERATOR_CANCEL', 'SHUTDOWN', 'PREFLIGHT'}:
        return 'NORMAL STOP'
    if any(x in c for x in ('EXPIRED', 'TIMEOUT', 'STALE', 'LIDAR', 'SCAN', 'OBSTACLE', 'BLOCK',
                            'CONFLICT', 'FAULT', 'ENCODER', 'UART', 'PUBLISHER', 'SESSION')):
        return 'SAFETY STOP'
    if 'OVERRUN' in c or 'DELAY' in c or 'INTERRUPT' in c or 'STARV' in c:
        return 'PERFORMANCE-RELATED INTERRUPTION'
    if row.get('event') == 'HOLD_ENTER' and 'lidar' in str(row.get('reason', '')).lower():
        return 'SAFETY STOP'
    if row.get('event') == 'HOLD_ENTER' and any(x in str(row.get('reason', '')).lower()
                                                  for x in ('pause', 'cancel', 'shutdown', 'goal reached')):
        return 'NORMAL STOP'
    return 'UNKNOWN / INSUFFICIENT EVIDENCE'

def _stop_episodes(rows):
    # Keep process/session identities isolated. Stop starts are explicit hold
    # entries or bridge stop beginnings; subsequent verification/hold/gate rows
    # enrich that episode instead of creating extra counts.
    groups = defaultdict(list)
    for r in rows:
        groups[_identity(r)].append(r)
    episodes = []
    start_events = {'HOLD_ENTER', 'stop_begin'}
    supporting = {'HOLD_EXIT', 'AUTO_RECOVERY', 'RECOVERY_STAGE_END', 'WAITING_FOR_SAFE_INPUTS',
                  'WAITING_FOR_MEASURED_STOP', 'measured_stop_verified', 'uart_stop_verification',
                  'gate_nonzero_blocked', 'gate_state', 'command_link_interrupted',
                  'navigation_command_received'}
    for ident, group in groups.items():
        starts = [r for r in group if r.get('event') in start_events]
        if not starts:
            starts = [r for r in group if r.get('event') in {'bridge_fault_latched', 'fault_stop_attempt'}]
        starts.sort(key=lambda r: (r.get('monotonic_ns') if _num(r.get('monotonic_ns')) else float('inf'),
                                   r.get('wall_time_ns') if _num(r.get('wall_time_ns')) else float('inf')))
        for start_index, start in enumerate(starts):
            start_ns = start.get('monotonic_ns')
            next_start_ns = starts[start_index + 1].get('monotonic_ns') if start_index + 1 < len(starts) else None
            cause = _cause(start)
            def related(r):
                t = r.get('monotonic_ns')
                # Same process monotonic clock only. Never cross-compare hosts.
                same_context = (r.get('task_id') == start.get('task_id') if start.get('task_id') else
                                (r.get('bridge_session') == start.get('bridge_session') and
                                 r.get('firmware_boot_id') == start.get('firmware_boot_id')))
                pre_event = r.get('event') in {'command_link_interrupted', 'navigation_command_received'}
                in_episode = (t is None or start_ns is None or
                              (t >= start_ns and (next_start_ns is None or t < next_start_ns)) or
                              (t < start_ns and start_ns - t <= 1_000_000_000 and pre_event))
                cause_matches = (r.get('cause_code') in (None, cause) or
                                 r.get('event') == 'navigation_command_received')
                return in_episode and same_context and cause_matches
            linked = [r for r in group if r is start or (r.get('event') in supporting and related(r))]
            # A repeated gate/hold or STOP verification isn't another episode.
            factors = set()
            for r in linked:
                if r is start or r.get('event') not in {'gate_state', 'gate_nonzero_blocked',
                        'command_link_interrupted', 'bridge_fault_latched', 'fault_stop_attempt'}:
                    continue
                if isinstance(r.get('causes'), list): factors.update(str(x) for x in r['causes'])
                elif _cause(r) != 'INSUFFICIENT_EVIDENCE': factors.add(_cause(r))
            factors = sorted(factors)
            after_start = [r for r in linked if start_ns is None or not _num(r.get('monotonic_ns'))
                           or r['monotonic_ns'] >= start_ns]
            verification = next((r for r in after_start if r.get('event') == 'measured_stop_verified'), None)
            hold_exit = next((r for r in after_start if r.get('event') == 'HOLD_EXIT'), None)
            recovery = next((r for r in after_start if r.get('event') == 'AUTO_RECOVERY'), None)
            recovery_ms = None
            if recovery and _num(recovery.get('monotonic_ns')) and _num(start.get('monotonic_ns')):
                recovery_ms = (recovery['monotonic_ns'] - start['monotonic_ns']) / 1e6
            evidence = []
            first_detection = next((r for r in linked if r.get('event') in
                                    {'command_link_interrupted', 'HOLD_ENTER', 'gate_state'}), start)
            command_keys = set()
            for r in linked:
                command = r.get('controller_command') if isinstance(r.get('controller_command'), dict) else {}
                stamp = r.get('command_source_timestamp_ns', command.get('source_timestamp_ns'))
                gid = r.get('publisher_gid', command.get('publisher_gid'))
                if _num(stamp) and gid:
                    command_keys.add(f'{int(stamp)}:{gid}')
            if start.get('event') == 'stop_begin': evidence.append('bridge stop_begin')
            if any(r.get('event') == 'command_link_interrupted' for r in linked): evidence.append('command_link_interrupted')
            if any(r.get('event') == 'navigation_command_received' and r.get('command_type') == 'zero'
                   for r in linked): evidence.append('preceding NORMAL_ZERO command')
            if any(r.get('event') == 'navigation_command_received' and r.get('command_type') == 'nonzero'
                   for r in linked): evidence.append('preceding nonzero command accepted')
            if verification: evidence.append('measured_stop_verified')
            if any(r.get('event') == 'gate_nonzero_blocked' for r in linked): evidence.append('Gate blocked nonzero command')
            if start.get('event') == 'HOLD_ENTER': evidence.append('HOLD_ENTER')
            episode = {
                'id': f'STOP-{len(episodes)+1:03d}', 'category': _category(cause, start),
                'start_time': _event_time(start), 'host': start.get('host'),
                'process_instance': start.get('process_instance'), 'session': start.get('session_id') or start.get('bridge_session'),
                'task_id': start.get('task_id'), 'native_goal_id': start.get('native_goal_id'),
                'bridge_session': start.get('bridge_session'), 'firmware_boot_id': start.get('firmware_boot_id'),
                'command_correlation_keys': sorted(command_keys),
                'trigger': cause, 'stop_cause': cause, 'immediate_trigger': cause,
                'first_detection_component': first_detection.get('node') or first_detection.get('component') or 'unknown',
                'stop_requested_by': start.get('node') or start.get('component') or 'unknown',
                'contributing_factors': factors, 'confirmed_root_cause': None,
                'root_cause_candidate': cause if cause != 'INSUFFICIENT_EVIDENCE' else None,
                'recovery_blockers': sorted({_cause(r) for r in linked if r.get('event') in
                                              {'WAITING_FOR_SAFE_INPUTS', 'WAITING_FOR_MEASURED_STOP'}}),
                'goal': start.get('native_goal_id') or start.get('task_id') or 'N/A',
                'evidence': evidence or ['start event only'], 'hold_duration_ms': hold_exit.get('hold_duration_ms') if hold_exit else None,
                'recovery_duration_ms': recovery_ms, 'measured_stop_verified': bool(verification),
                'automatic_recovery': bool(recovery), 'recovery_time': _event_time(recovery) if recovery else None,
                'confidence': 'high' if verification else ('medium' if start.get('event') == 'HOLD_ENTER' else 'low'),
                'timeline': [_timeline_record(r) for r in linked],
            }
            episodes.append(episode)
    # Merge independently logged STOP starts only when the exact originating
    # command timestamp and publisher GID match. No host clocks are compared.
    merged, key_owner = [], {}
    for episode in episodes:
        key = next((k for k in episode['command_correlation_keys'] if k in key_owner), None)
        if key is None:
            episode['_correlation_keys'] = set(episode['command_correlation_keys'])
            merged.append(episode)
            for k in episode['_correlation_keys']: key_owner[k] = episode
            continue
        target = key_owner[key]
        target.setdefault('correlated_records', []).append({
            'host': episode.get('host'), 'process_instance': episode.get('process_instance'),
            'trigger': episode.get('trigger'), 'stop_cause': episode.get('stop_cause'),
            'first_detection_component': episode.get('first_detection_component'),
            'stop_requested_by': episode.get('stop_requested_by'),
            'timeline': episode.get('timeline', []),
        })
        target['evidence'] = sorted(set(target.get('evidence', []) + episode.get('evidence', [])))
        target['hosts'] = sorted(set(target.get('hosts', [target.get('host')]) + [episode.get('host')]))
        target['_correlation_keys'].update(episode['command_correlation_keys'])
        for k in episode['command_correlation_keys']: key_owner[k] = target
    for i, episode in enumerate(merged, 1):
        episode['id'] = f'STOP-{i:03d}'
        episode.pop('_correlation_keys', None)
    return merged

def _timeline_record(r):
    keys = ('scan_header_age_ms', 'callback_interval_ms', 'callback_delay_ms', 'callback_duration_ms',
            'tick_interval_ms', 'tick_duration_ms', 'graph_inspection_ms', 'command_age_ms',
            'command_type', 'decision', 'causes', 'output', 'stage', 'duration_ms',
            'stop_verification_duration_ms', 'uart_round_trip_ms', 'uart_velocity_ms',
            'loop_interval_ms', 'loop_duration_ms', 'encoder_fault', 'encoder_valid', 'outcome')
    details = {k: r[k] for k in keys if k in r and r[k] is not None}
    command = r.get('controller_command')
    if isinstance(command, dict):
        for k in ('command_age_ms', 'command_interval_ms', 'source_timestamp_ns', 'publisher_gid', 'linear', 'angular'):
            if k in command: details[f'controller_{k}'] = command[k]
    return {'event': r.get('event'), 'time': _event_time(r), 'cause': _cause(r),
            'component': r.get('node') or r.get('component') or 'unknown', 'details': details,
            'monotonic_ns': r.get('monotonic_ns'), 'wall_time_ns': r.get('wall_time_ns')}

def _metric_values(rows):
    result = {}
    for name, (evs, key) in METRICS.items():
        vals = []
        seen_gate_ticks = set()
        for r in rows:
            if r.get('event') not in _events(evs):
                continue
            tick_id = (r.get('host'), r.get('process_instance'), r.get('tick_start_monotonic_ns'))
            if r.get('event') in {'gate_tick', 'gate_state'} and r.get('tick_start_monotonic_ns') is not None:
                if tick_id in seen_gate_ticks:
                    continue
                seen_gate_ticks.add(tick_id)
            value = r.get(key)
            if value is None and isinstance(r.get('controller_command'), dict):
                aliases = {'command_interval_ms': 'command_interval_ms', 'command_age_ms': 'command_age_ms'}
                value = r['controller_command'].get(aliases.get(key, key))
            if _num(value): vals.append(float(value))
        if name == 'dds_delivery_latency_ms':
            # Bounded source/receipt intervals are represented as [lower, upper].
            for r in rows:
                bound = r.get('dds_delivery_bounds_ms')
                verified = r.get('clock_verification') in ('verified', 'bounded', 'synchronized', 'verified_bounded')
                if isinstance(r.get('controller_command'), dict):
                    command = r['controller_command']
                    bound = command.get('dds_delivery_bounds_ms', bound)
                    verified = command.get('clock_verification') in ('verified', 'bounded', 'synchronized', 'verified_bounded')
                if verified and isinstance(bound, list) and len(bound) == 2 and all(_num(x) for x in bound):
                    vals.append((float(bound[0]) + float(bound[1])) / 2)
        if name == 'automatic_recovery_ms':
            vals = [float(r['duration_ms']) for r in rows if r.get('event') == 'RECOVERY_STAGE_END'
                    and r.get('stage') in {'AUTO_RECOVERY', 'RECOVERY', 'WAITING_FOR_SAFE_INPUTS'}
                    and _num(r.get('duration_ms'))]
        if name == 'encoder_feedback_interval_ms':
            intervals = defaultdict(list)
            for r in rows:
                if r.get('event') == 'encoder_feedback' and _num(r.get('encoder_feedback_received_monotonic_ns')):
                    ident = (r.get('host'), r.get('process_instance'), r.get('bridge_session'), r.get('firmware_boot_id'))
                    intervals[ident].append(r['encoder_feedback_received_monotonic_ns'])
            vals.extend((b - a) / 1e6 for ts in intervals.values()
                        for a, b in zip(sorted(ts), sorted(ts)[1:]) if b >= a)
        result[name] = _stats(vals)
    return result

def _stats(vals):
    if not vals:
        return {'sample_count': 0, 'mean': None, 'median': None, 'p95': None, 'p99': None,
                'maximum': None, 'note': 'N/A: no samples'}
    n = len(vals)
    return {'sample_count': n, 'mean': statistics.fmean(vals), 'median': statistics.median(vals),
            'p95': percentile(vals, .95), 'p99': percentile(vals, .99), 'maximum': max(vals),
            'note': 'Percentiles are descriptive only; fewer than 20 samples.' if n < 20 else None}

def analyze(paths, *, session=None, since=None, until=None, gate_period_ms=None, bridge_period_ms=None):
    rows, malformed, sources, duplicates = read_logs(paths)
    if session:
        rows = [r for r in rows if session in (r.get('session_id'), r.get('bridge_session'), r.get('task_id'), r.get('native_goal_id'))]
    def within(r, bound, after):
        if not bound: return True
        t = r.get('wall_time')
        return bool(t) and ((t >= bound) if after else (t <= bound))
    rows = [r for r in rows if within(r, since, True) and within(r, until, False)]
    # Cross-host latency sample only if explicit clock verification has a
    # numeric uncertainty and a source/receipt pair.
    cross_latencies = []
    for r in rows:
        if _clock_verified(r) and _num(r.get('dds_source_timestamp_ns')) and _num(r.get('dds_received_timestamp_ns')):
            uncertainty = float(r['clock_uncertainty_ms'])
            delta = (r['dds_received_timestamp_ns'] - r['dds_source_timestamp_ns']) / 1e6
            if delta >= 0 and uncertainty <= 1.0:
                cross_latencies.append(delta)
    hosts = sorted({r.get('host') for r in rows if r.get('host')})
    processes = sorted({r.get('process_instance') for r in rows if r.get('process_instance')})
    sessions = sorted({v for r in rows for v in (r.get('session_id'), r.get('bridge_session')) if v})
    episodes = _stop_episodes(rows)
    drop_counts = defaultdict(int)
    for r in rows:
        if isinstance(r.get('dropped_events'), int):
            drop_counts[(r.get('host'), r.get('process_instance'))] = max(
                drop_counts[(r.get('host'), r.get('process_instance'))], r['dropped_events'])
    dropped = sum(drop_counts.values())
    metrics = _metric_values(rows)
    recovery_samples = [e['recovery_duration_ms'] for e in episodes if e['automatic_recovery'] and e['recovery_duration_ms'] is not None]
    metrics['automatic_recovery_ms'] = _stats(recovery_samples)
    gate_tick_rows = {}
    for r in rows:
        tick = r.get('tick_start_monotonic_ns')
        if r.get('event') in {'gate_tick', 'gate_state'} and _num(r.get('tick_interval_ms')):
            ident = (r.get('host'), r.get('process_instance'), tick or r.get('_source_line'))
            gate_tick_rows.setdefault(ident, float(r['tick_interval_ms']))
    gate_ticks = list(gate_tick_rows.values())
    bridge_ticks = [float(r['loop_interval_ms']) for r in rows
                    if r.get('event') == 'bridge_tick' and _num(r.get('loop_interval_ms'))]
    data = {
        'generated_at_utc': dt.datetime.now(dt.timezone.utc).isoformat(),
        'input_kind': 'fixture/mock' if any('acceptance' in Path(p).parts for p in sources) else 'diagnostic logs (hardware status unverified)',
        'files': sources, 'record_count': len(rows), 'malformed_records': malformed,
        'duplicate_records_removed': duplicates,
        'events': dict(Counter(r.get('event', 'unknown') for r in rows)),
        'hosts': hosts, 'process_instances': processes, 'sessions': sessions,
        'session_filter': session, 'time_filter': {'since': since, 'until': until},
        'dropped_diagnostic_events_observed': dropped,
        'data_interruptions': {
            'command_link_interruptions': sum(r.get('event') == 'command_link_interrupted' for r in rows),
            'lidar_invalid_or_stale_markers': sum(
                (r.get('event') in {'scan_sample', 'pi_scan_sample'} and r.get('valid') is False) or
                (r.get('event') in {'gate_tick', 'gate_state'} and
                 (r.get('scan_ok') is False or any('stale_scan' in str(c).lower() for c in r.get('causes', []))))
                for r in rows),
            'reported_missing_scan_samples': sum(int(r.get('missing_samples', 0)) for r in rows
                                                 if isinstance(r.get('missing_samples'), int)),
            'encoder_fault_markers': sum(r.get('event') == 'encoder_feedback' and
                                         (r.get('encoder_fault') is True or r.get('encoder_valid') is False)
                                         for r in rows),
            'odometry_dropped_samples': sum(r.get('event') == 'odometry_sample' and r.get('outcome') == 'dropped'
                                            for r in rows),
        },
        'clock_sync': {'verified_cross_host_samples': len(cross_latencies),
                       'cross_host_one_way_latency': _stats(cross_latencies) if cross_latencies else None,
                       'policy': 'Unavailable unless explicit verified clock bounds with <=1 ms uncertainty exist.'},
        'metrics': metrics, 'stop_count': len(episodes), 'stop_episodes': episodes,
        'runtime_thresholds': {k: v for k, v in (('navigation_gate_period_ms', gate_period_ms),
                                                  ('pi_bridge_period_ms', bridge_period_ms)) if v is not None},
        'architecture_audit': {
            'navigation_gate_interval_samples': len(gate_ticks),
            'navigation_gate_overruns': sum(v > gate_period_ms for v in gate_ticks) if gate_period_ms else None,
            'navigation_gate_period_ms': gate_period_ms,
            'pi_bridge_interval_samples': len(bridge_ticks),
            'pi_bridge_overruns': (sum(v > bridge_period_ms for v in bridge_ticks)
                                   if bridge_period_ms is not None and bridge_ticks else None),
            'pi_bridge_period_ms': bridge_period_ms,
        },
        'limitations': [],
    }
    if len(hosts) < 2: data['limitations'].append('Only one host is represented; cross-host correlation is unavailable.')
    if not any(_clock_verified(r) for r in rows): data['limitations'].append('No verified clock offset and uncertainty found; cross-host one-way latency is unavailable.')
    if malformed: data['limitations'].append(f'{len(malformed)} malformed/unreadable JSONL record(s) were skipped.')
    if dropped: data['limitations'].append('Diagnostic event drops were reported; timelines may be incomplete.')
    return data

def _md(data):
    lines = ['# AMR Diagnostic Report', '', f"Generated: {data['generated_at_utc']}",
             f"Input classification: **{data['input_kind']}**", '', '## Executive summary', '',
             f"- Records: {data['record_count']}; hosts: {', '.join(data['hosts']) or 'N/A'}; sessions: {len(data['sessions'])}.",
             f"- STOP episodes: **{data['stop_count']}** (episodes consolidated by process/session; exact cross-host duplicate reports merge only with matching command source timestamp and publisher GID).",
             f"- Dropped diagnostic events observed: {data['dropped_diagnostic_events_observed']}.",
             '- Cross-host one-way latency: ' + ('available for verified samples only' if data['clock_sync']['verified_cross_host_samples'] else '**N/A**; clock offset not verified.'),
             '', '## Session metadata', '', '| Host | Process instances | Session/bridge IDs |', '|---|---|---|']
    for host in data['hosts'] or ['N/A']:
        ids = sorted({str(r) for r in data['sessions']})
        lines.append(f"| {host} | {', '.join(data['process_instances']) or 'N/A'} | {', '.join(ids) or 'N/A'} |")
    lines += ['', '## Data quality', '', f"- Input files: {len(data['files'])}; malformed records: {len(data['malformed_records'])}; duplicate exact records removed: {data.get('duplicate_records_removed', 0)}.",
              f"- Dropped-event counters (maximum per process, summed across processes): {data['dropped_diagnostic_events_observed']}.",
              f"- Recorded interruption markers: {json.dumps(data['data_interruptions'], sort_keys=True)}.",
              '- Monotonic clocks are compared only within the emitting process. Wall timestamps are retained for display and filtering.',
              '- Independent fixtures are kept separate unless explicit session/task/goal identity matches.', '',
              '## Performance statistics', '', '| Metric | Samples | Mean | Median | p95 | p99 | Max |', '|---|---:|---:|---:|---:|---:|---:|']
    for name, s in data['metrics'].items():
        def fmt(x): return 'N/A' if x is None else f'{x:.3f}'
        lines.append(f"| {name} | {s['sample_count']} | {fmt(s['mean'])} | {fmt(s['median'])} | {fmt(s['p95'])} | {fmt(s['p99'])} | {fmt(s['maximum'])} |")
        if s['note']: lines.append(f"| _Note_ | {s['note']} | | | | | |")
    lines += ['', '## STOP event classification', '', '| ID | Category | Trigger | STOP cause | Evidence | Hold ms | Recovery ms | Confidence |', '|---|---|---|---|---|---:|---:|---|']
    for e in data['stop_episodes']:
        lines.append(f"| {e['id']} | {e['category']} | {e['trigger']} | {e['stop_cause']} | {', '.join(e['evidence'])} | {e['hold_duration_ms'] if e['hold_duration_ms'] is not None else 'N/A'} | {e['recovery_duration_ms'] if e['recovery_duration_ms'] is not None else 'N/A'} | {e['confidence']} |")
    if not data['stop_episodes']: lines.append('| N/A | N/A | N/A | N/A | No STOP start event observed | N/A | N/A | N/A |')
    lines += ['', '## Root cause candidates', '']
    for e in data['stop_episodes']:
        lines.append(f"- **{e['id']}**: immediate trigger `{e['immediate_trigger']}`; confirmed root cause: {e['confirmed_root_cause'] or 'not established'}; candidate: {e['root_cause_candidate'] or 'insufficient evidence'}; recovery blockers: {', '.join(e['recovery_blockers']) or 'none recorded'}.")
    if not data['stop_episodes']: lines.append('No stop episodes observed.')
    lines += ['', '## Recovery analysis', '', 'Hold exit and measured motion resumption are different observations. `HOLD_EXIT` or Gate `ALLOW` alone does not prove that motors moved. This dataset provides no reliable nonzero-motion-after-recovery evidence unless the bridge later records accepted nonzero commands and feedback.', '', '## Architecture performance audit', '']
    lines += ['- Navigation Gate 20 ms cycle: ' + _audit_metric(data, 'navigation_gate_tick_interval_ms', '20 ms cycle'),
              '- DDS graph inspection share of Gate execution: ' + _share(data),
              '- Executor callback starvation: unavailable; no explicit starvation metric is emitted.',
              '- LiDAR publisher versus Laptop arrival regularity: local interval samples are needed; cross-host delivery requires verified clocks.',
              '- Pi Bridge loop overrun: ' + _audit_metric(data, 'pi_bridge_loop_interval_ms', 'runtime configured period') +
              (f" (configured period {data['architecture_audit']['pi_bridge_period_ms']:g} ms; zero interval samples.)"
               if data['architecture_audit']['pi_bridge_period_ms'] is not None and not data['architecture_audit']['pi_bridge_interval_samples'] else ''),
              '- UART share of Bridge loop: ' + _share_uart(data),
              '- Encoder gap / odometry interruption: ' + ('no paired interruption evidence in this dataset' if data['metrics']['encoder_feedback_interval_ms']['sample_count'] else 'N/A; no encoder interval samples'),
              '- Recovery bottleneck: ' + ('WAITING_FOR_SAFE_INPUTS / measured STOP stages appear in Laptop fixture; durations are local process monotonic.' if any(e['recovery_blockers'] for e in data['stop_episodes']) else 'not established'),
              '- Evidence that custom architecture caused interruption: insufficient from mock/fixture data; no hardware run or cross-host clock verification.',
              '', '## Limitations', '']
    lines += [f'- {x}' for x in data['limitations']] or ['- None recorded.']
    lines += ['', '## Recommended next investigation', '', 'Collect Laptop and Pi logs from the same robot run with preserved session, Goal, bridge-session, firmware boot, and publisher GID fields. Capture clock synchronization offset plus uncertainty at measurement time before calculating any cross-host one-way latency. Compare with a real supervised run before attributing interruptions to architecture.', '']
    return '\n'.join(lines)

def _audit_metric(data, key, nominal):
    m = data['metrics'][key]
    if not m['sample_count']: return 'N/A'
    audit_key = 'navigation_gate' if key == 'navigation_gate_tick_interval_ms' else 'pi_bridge'
    threshold = data.get('architecture_audit', {}).get(f'{audit_key}_period_ms')
    overruns = data.get('architecture_audit', {}).get(f'{audit_key}_overruns')
    if threshold is not None:
        return f"{m['sample_count']} samples, max {m['maximum']:.3f} ms; {overruns}/{m['sample_count']} intervals exceeded configured {threshold:g} ms period"
    return f"{m['sample_count']} samples, max {m['maximum']:.3f} ms; nominal {nominal}; overrun cannot be counted unless runtime threshold metadata is present"

def _share(data):
    gate = data['metrics']['navigation_gate_execution_ms']['mean']
    graph = data['metrics']['dds_graph_inspection_ms']['mean']
    if gate is None or graph is None or gate <= 0: return 'N/A'
    return f'{graph/gate*100:.1f}% by mean (same event types where both metrics are present; not a full paired estimate)'

def _share_uart(data):
    uart = data['metrics']['uart_round_trip_ms']['mean']
    loop = data['metrics']['pi_bridge_loop_duration_ms']['mean']
    if uart is None or loop is None or loop <= 0: return 'N/A; Bridge loop duration samples missing'
    return f'{uart/loop*100:.1f}% by separate means; paired loop/transaction samples unavailable'

def _timeline_md(data):
    lines = ['# STOP Timeline', '', f"Input classification: **{data['input_kind']}**", '',
             '| Event ID | Goal | Trigger | STOP cause | Evidence | Hold duration | Recovery duration | Confidence |',
             '|---|---|---|---|---|---:|---:|---|']
    for e in data['stop_episodes']:
        lines.append(f"| {e['id']} | {e['goal']} | {e['trigger']} | {e['stop_cause']} | {', '.join(e['evidence'])} | {e['hold_duration_ms'] if e['hold_duration_ms'] is not None else 'N/A'} | {e['recovery_duration_ms'] if e['recovery_duration_ms'] is not None else 'N/A'} | {e['confidence']} |")
        lines += ['', f"### {e['id']} · {e['start_time'] or 'time unavailable'}", '',
                  f"First detector: `{e['first_detection_component']}`; STOP requested by `{e['stop_requested_by']}`.", '',
                  '| Event | Component | Time (UTC) | Cause |', '|---|---|---|---|']
        lines.extend(f"| {r['event']} | {r['component']} | {r['time'] or 'N/A'} | {r['cause']} · {json.dumps(r['details'], ensure_ascii=False, sort_keys=True)} |" for r in e['timeline'])
        for correlated in e.get('correlated_records', []):
            lines += ['', f"Correlated log from `{correlated['host']}` / `{correlated['process_instance']}`; linked by exact command source timestamp and publisher GID. No cross-host time ordering is inferred.", '']
            lines.extend(f"- `{r['event']}` at {r['time'] or 'N/A'}: {r['cause']}" for r in correlated['timeline'])
    if not data['stop_episodes']: lines.append('| N/A | N/A | N/A | N/A | No STOP start events | N/A | N/A | N/A |')
    return '\n'.join(lines) + '\n'

def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('paths', nargs='*', type=Path, help='JSONL file(s) or directories; files in directories are read in lexical rotation order')
    p.add_argument('--laptop', action='append', type=Path, default=[], help='Laptop JSONL file or directory (repeatable)')
    p.add_argument('--pi', action='append', type=Path, default=[], help='Pi4 JSONL file or directory (repeatable)')
    p.add_argument('--laptop-dir', action='append', type=Path, default=[], help='Laptop log directory (repeatable)')
    p.add_argument('--pi-dir', action='append', type=Path, default=[], help='Pi4 log directory (repeatable)')
    p.add_argument('--output-dir', type=Path, help='write AMR_DIAGNOSTIC_REPORT.{md,json} and STOP_TIMELINE.md')
    p.add_argument('--session', help='retain rows matching session, bridge session, task ID, or Goal ID')
    p.add_argument('--since', help='inclusive ISO wall timestamp')
    p.add_argument('--until', help='inclusive ISO wall timestamp')
    p.add_argument('--gate-period-ms', type=float, help='runtime-configured Navigation Gate cycle period for overrun counting')
    p.add_argument('--bridge-period-ms', type=float, help='runtime-configured Pi Bridge loop period for overrun counting')
    p.add_argument('--json', action='store_true', help='print structured JSON to stdout')
    a = p.parse_args(argv)
    raw = a.paths + a.laptop + a.pi + a.laptop_dir + a.pi_dir
    files = []
    for item in raw:
        if item.is_dir(): files.extend(sorted(p for p in item.glob('*.jsonl*') if p.is_file()))
        elif item.is_file(): files.append(item)
    if not files:
        p.error('provide at least one existing JSONL file or directory')
    if a.gate_period_ms is not None and a.gate_period_ms <= 0: p.error('--gate-period-ms must be positive')
    if a.bridge_period_ms is not None and a.bridge_period_ms <= 0: p.error('--bridge-period-ms must be positive')
    data = analyze(files, session=a.session, since=a.since, until=a.until,
                   gate_period_ms=a.gate_period_ms, bridge_period_ms=a.bridge_period_ms)
    if a.output_dir:
        a.output_dir.mkdir(parents=True, exist_ok=True)
        (a.output_dir / 'AMR_DIAGNOSTIC_REPORT.json').write_text(json.dumps(data, indent=2, allow_nan=False) + '\n')
        (a.output_dir / 'AMR_DIAGNOSTIC_REPORT.md').write_text(_md(data) + '\n')
        (a.output_dir / 'STOP_TIMELINE.md').write_text(_timeline_md(data))
    if a.json: print(json.dumps(data, indent=2, allow_nan=False))
    elif a.output_dir:
        print(f"Records: {data['record_count']} | hosts: {len(data['hosts'])} | STOP episodes: {data['stop_count']}")
        print(f"Reports written to {a.output_dir}")
    else: print(_md(data))

if __name__ == '__main__':
    main()

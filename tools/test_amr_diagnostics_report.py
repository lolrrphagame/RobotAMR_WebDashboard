"""Phase 7A.4 regression tests for offline diagnostic analysis."""
import json
import tempfile
import unittest
from pathlib import Path

from amr_diagnostics_report import analyze, percentile

ROOT = Path(__file__).resolve().parents[1]

def row(event, t, **kw):
    return {'event': event, 'host': 'host-a', 'process_instance': 'proc-a',
            'wall_time': f'2026-01-01T00:00:{t:02d}+00:00', 'wall_time_ns': t * 1_000_000_000,
            'monotonic_ns': t * 1_000_000_000, **kw}

class ReportTests(unittest.TestCase):
    def test_percentile_known_values(self):
        self.assertEqual(percentile([1, 2, 3, 4, 5], .5), 3)
        self.assertEqual(percentile([1, 2, 3, 4, 5], .95), 4.8)
        self.assertIsNone(percentile([], .95))

    def test_fixtures_are_separate_and_normal_zero_is_not_stop(self):
        # Keep the portable test evidence compact; full mock captures are
        # generated locally and are intentionally not part of the release.
        laptop = [
            row('HOLD_ENTER', 1, host='laptop', process_instance='gate-1',
                task_id='task-a', native_goal_id='goal-a', reason='LiDAR unavailable'),
            row('gate_state', 1, host='laptop', process_instance='gate-1',
                task_id='task-a', native_goal_id='goal-a', decision='BLOCK',
                causes=['stale_scan_header']),
            row('gate_nonzero_blocked', 1, host='laptop', process_instance='gate-1',
                task_id='task-a', native_goal_id='goal-a'),
            row('AUTO_RECOVERY', 2, host='laptop', process_instance='gate-1',
                task_id='task-a', native_goal_id='goal-a'),
            row('HOLD_EXIT', 2, host='laptop', process_instance='gate-1',
                task_id='task-a', native_goal_id='goal-a', hold_duration_ms=340.031566),
        ]
        bridge = {'host': 'pi', 'process_instance': 'bridge-1',
                  'bridge_session': 'bridge-a', 'firmware_boot_id': 'boot-a'}
        pi = [
            row('navigation_command_received', 1, **bridge,
                cause_code='NORMAL_ZERO', command_type='zero'),
            row('navigation_command_received', 2, **bridge,
                cause_code='COMMAND_ACCEPTED', command_type='nonzero'),
            row('command_link_interrupted', 3, **bridge,
                cause_code='NAVIGATION_COMMAND_EXPIRED'),
            row('stop_begin', 3, **bridge, cause_code='NAVIGATION_COMMAND_EXPIRED'),
            row('uart_stop_verification', 4, **bridge,
                cause_code='NAVIGATION_COMMAND_EXPIRED'),
            row('measured_stop_verified', 5, **bridge,
                cause_code='NAVIGATION_COMMAND_EXPIRED', stop_verification_duration_ms=2),
        ]
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'compact-mock.jsonl'
            p.write_text('\n'.join(json.dumps(x) for x in laptop + pi))
            d = analyze([p])
        self.assertEqual(d['stop_count'], 2)
        self.assertEqual(d['clock_sync']['verified_cross_host_samples'], 0)
        self.assertEqual(d['clock_sync']['cross_host_one_way_latency'], None)
        pi = next(e for e in d['stop_episodes'] if e['trigger'] == 'NAVIGATION_COMMAND_EXPIRED')
        self.assertTrue(pi['measured_stop_verified'])
        self.assertEqual(pi['category'], 'SAFETY STOP')
        self.assertFalse(any(e['trigger'] == 'NORMAL_ZERO' for e in d['stop_episodes']))
        laptop = next(e for e in d['stop_episodes'] if e['trigger'].startswith('LiDAR'))
        self.assertAlmostEqual(laptop['hold_duration_ms'], 340.031566, places=3)
        self.assertGreater(laptop['recovery_duration_ms'], 0)

    def test_lidar_stale_gate_block_and_auto_recovery_one_episode(self):
        rows = [row('HOLD_ENTER', 1, task_id='task', native_goal_id='goal', reason='LiDAR stale'),
                row('gate_state', 2, task_id='task', native_goal_id='goal', decision='BLOCK', causes=['stale_scan_header']),
                row('gate_nonzero_blocked', 3, task_id='task', native_goal_id='goal'),
                row('AUTO_RECOVERY', 4, task_id='task', native_goal_id='goal'),
                row('HOLD_EXIT', 5, task_id='task', native_goal_id='goal', hold_duration_ms=4.0)]
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'log.jsonl'; p.write_text('\n'.join(json.dumps(x) for x in rows))
            d = analyze([p])
        self.assertEqual(d['stop_count'], 1)
        self.assertTrue(d['stop_episodes'][0]['automatic_recovery'])
        self.assertEqual(d['stop_episodes'][0]['recovery_duration_ms'], 3000)

    def test_command_expiry_zero_and_measurement_form_one_episode(self):
        base = {'bridge_session': 'session', 'firmware_boot_id': 'boot'}
        rows = [row('navigation_command_received', 1, **base, cause_code='NORMAL_ZERO', command_type='zero'),
                row('navigation_command_received', 2, **base, cause_code='COMMAND_ACCEPTED', command_type='nonzero'),
                row('command_link_interrupted', 3, **base, cause_code='NAVIGATION_COMMAND_EXPIRED'),
                row('stop_begin', 3, **base, cause_code='NAVIGATION_COMMAND_EXPIRED'),
                row('uart_stop_verification', 4, **base, cause_code='NAVIGATION_COMMAND_EXPIRED'),
                row('measured_stop_verified', 5, **base, cause_code='NAVIGATION_COMMAND_EXPIRED', stop_verification_duration_ms=2)]
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'pi.jsonl'; p.write_text('\n'.join(json.dumps(x) for x in rows))
            d = analyze([p])
        self.assertEqual(d['stop_count'], 1)
        self.assertEqual(d['stop_episodes'][0]['stop_cause'], 'NAVIGATION_COMMAND_EXPIRED')
        self.assertIn('command_link_interrupted', d['stop_episodes'][0]['evidence'])

    def test_missing_hosts_metadata_malformed_duplicates_and_rotation(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp); common = json.dumps(row('scan_sample', 1, scan_header_age_ms=3))
            (folder / 'log.1.jsonl').write_text(common + '\nnot-json\n')
            (folder / 'log.2.jsonl.1').write_text(common + '\n' + json.dumps(row('HOLD_ENTER', 2, task_id='incomplete')))
            d = analyze(list(folder.glob('*.jsonl*')))
            self.assertEqual(d['duplicate_records_removed'], 1)
            self.assertEqual(len(d['malformed_records']), 1)
            self.assertEqual(d['stop_count'], 1)
            self.assertEqual(d['clock_sync']['cross_host_one_way_latency'], None)
            self.assertIsNone(d['metrics']['dds_delivery_latency_ms']['mean'])

    def test_process_restart_and_firmware_boot_split_sessions(self):
        rows = [row('stop_begin', 1, process_instance='proc-a', bridge_session='s', firmware_boot_id='b1', cause_code='UART_FAULT'),
                row('stop_begin', 2, process_instance='proc-b', bridge_session='s', firmware_boot_id='b1', cause_code='UART_FAULT'),
                row('stop_begin', 3, process_instance='proc-b', bridge_session='s', firmware_boot_id='b2', cause_code='UART_FAULT')]
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'log.jsonl'; p.write_text('\n'.join(json.dumps(x) for x in rows))
            d = analyze([p])
        self.assertEqual(d['stop_count'], 3)

    def test_verified_clock_requires_offset_uncertainty(self):
        r = row('navigation_command_received', 1, clock_verification='verified', clock_uncertainty_ms=.2,
                dds_source_timestamp_ns=1_000_000, dds_received_timestamp_ns=3_000_000)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'log.jsonl'; p.write_text(json.dumps(r))
            d = analyze([p])
        self.assertEqual(d['clock_sync']['verified_cross_host_samples'], 1)
        self.assertEqual(d['clock_sync']['cross_host_one_way_latency']['mean'], 2)

    def test_overrun_count_uses_runtime_period_argument(self):
        rows = [row('gate_tick', 1, tick_interval_ms=19.9), row('gate_tick', 2, tick_interval_ms=20.1)]
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'log.jsonl'; p.write_text('\n'.join(json.dumps(x) for x in rows))
            d = analyze([p], gate_period_ms=20)
        self.assertEqual(d['architecture_audit']['navigation_gate_overruns'], 1)

    def test_same_stop_from_two_hosts_merges_only_on_exact_command_and_gid(self):
        laptop = row('HOLD_ENTER', 10, host='laptop', process_instance='lp', task_id='task',
                     reason='NAVIGATION_COMMAND_EXPIRED', controller_command={
                         'source_timestamp_ns': 123456, 'publisher_gid': 'gid-a'})
        pi = row('stop_begin', 11, host='pi', process_instance='pi-proc', bridge_session='bridge',
                 firmware_boot_id='boot', cause_code='NAVIGATION_COMMAND_EXPIRED',
                 command_source_timestamp_ns=123456, publisher_gid='gid-a')
        other = row('stop_begin', 12, host='pi', process_instance='pi-other', bridge_session='bridge-2',
                    firmware_boot_id='boot', cause_code='NAVIGATION_COMMAND_EXPIRED',
                    command_source_timestamp_ns=123456, publisher_gid='gid-b')
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'log.jsonl'; p.write_text('\n'.join(json.dumps(x) for x in (laptop, pi, other)))
            d = analyze([p])
        self.assertEqual(d['stop_count'], 2)
        merged = next(e for e in d['stop_episodes'] if e.get('correlated_records'))
        self.assertEqual(set(merged['hosts']), {'laptop', 'pi'})
        self.assertEqual(d['clock_sync']['cross_host_one_way_latency'], None)

    def test_pause_resume_and_multiple_gate_factors(self):
        rows = [row('HOLD_ENTER', 10, task_id='task', reason='Operator Pause'),
                row('gate_state', 11, task_id='task', decision='BLOCK', causes=['task_holding', 'stale_scan_header']),
                row('HOLD_EXIT', 12, task_id='task', outcome='manual_resume', hold_duration_ms=2000)]
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'log.jsonl'; p.write_text('\n'.join(json.dumps(x) for x in rows))
            d = analyze([p])
        self.assertEqual(d['stop_count'], 1)
        e = d['stop_episodes'][0]
        self.assertEqual(e['category'], 'NORMAL STOP')
        self.assertEqual(e['contributing_factors'], ['stale_scan_header', 'task_holding'])

    def test_time_order_and_session_filter_do_not_join_independent_goals(self):
        rows = [row('HOLD_EXIT', 3, task_id='goal-a', hold_duration_ms=2),
                row('HOLD_ENTER', 1, task_id='goal-a', reason='NAVIGATION_COMMAND_EXPIRED'),
                row('HOLD_ENTER', 2, task_id='goal-b', reason='NAVIGATION_COMMAND_EXPIRED')]
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'log.jsonl'; p.write_text('\n'.join(json.dumps(x) for x in rows))
            all_data = analyze([p])
            only_a = analyze([p], session='goal-a')
        self.assertEqual(all_data['stop_count'], 2)
        self.assertEqual(only_a['stop_count'], 1)
        e = only_a['stop_episodes'][0]
        self.assertEqual(e['timeline'][0]['event'], 'HOLD_ENTER')
        self.assertEqual(e['hold_duration_ms'], 2)

    def test_missing_pi_or_laptop_is_valid_and_dropped_count_is_not_double_summed(self):
        r = row('scan_sample', 1, dropped_events=2, callback_interval_ms=20, scan_header_age_ms=12)
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'laptop.jsonl'; p.write_text('\n'.join(json.dumps(r) for _ in range(2)))
            d = analyze([p])
        self.assertEqual(d['hosts'], ['host-a'])
        self.assertEqual(d['dropped_diagnostic_events_observed'], 2)
        self.assertEqual(d['metrics']['scan_callback_interval_ms']['sample_count'], 1)
        self.assertEqual(d['metrics']['uart_round_trip_ms']['mean'], None)

    def test_empty_input_unknown_events_and_missing_fields_are_preserved_safely(self):
        empty = analyze([])
        self.assertEqual(empty['record_count'], 0)
        self.assertEqual(empty['stop_count'], 0)
        self.assertEqual(empty['hosts'], [])
        self.assertIsNone(empty['metrics']['navigation_gate_execution_ms']['mean'])
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'partial.jsonl'
            p.write_text(json.dumps({'event': 'future_event_v99'}) + '\n'
                         + '{"event":"truncated"', encoding='utf-8')
            data = analyze([p])
        self.assertEqual(data['record_count'], 1)
        self.assertEqual(data['events'], {'future_event_v99': 1})
        self.assertEqual(data['stop_count'], 0)
        self.assertEqual(len(data['malformed_records']), 1)

    def test_time_filter_excludes_unordered_records_outside_wall_bounds(self):
        early = row('scan_sample', 1, scan_header_age_ms=10)
        early['wall_time'] = '2026-01-01T00:00:01+00:00'
        middle = row('scan_sample', 2, scan_header_age_ms=20)
        middle['wall_time'] = '2026-01-01T00:00:02Z'
        late = row('scan_sample', 3, scan_header_age_ms=30)
        late['wall_time'] = '2026-01-01T00:00:03+00:00'
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'unordered.jsonl'
            p.write_text('\n'.join(json.dumps(r) for r in (late, early, middle)))
            result = analyze([p], since='2026-01-01T00:00:02', until='2026-01-01T00:00:02Z')
        self.assertEqual(result['record_count'], 1)
        self.assertEqual(result['metrics']['scan_header_age_ms']['mean'], 20)

    def test_completed_goal_and_repeated_normal_zero_are_not_safety_stops(self):
        base = {'bridge_session': 'session', 'firmware_boot_id': 'boot'}
        rows = [row('navigation_command_received', 1, **base, command_type='zero', cause_code='NORMAL_ZERO'),
                row('navigation_command_received', 2, **base, command_type='zero', cause_code='NORMAL_ZERO'),
                row('navigation_command_received', 3, **base, command_type='nonzero', cause_code='COMMAND_ACCEPTED'),
                row('HOLD_ENTER', 4, task_id='goal-done', reason='Goal reached'),
                row('HOLD_EXIT', 5, task_id='goal-done', outcome='goal_reached', hold_duration_ms=100)]
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'normal.jsonl'
            p.write_text('\n'.join(json.dumps(r) for r in rows))
            result = analyze([p])
        self.assertEqual(result['stop_count'], 1)
        self.assertEqual(result['stop_episodes'][0]['category'], 'NORMAL STOP')
        self.assertEqual(result['stop_episodes'][0]['trigger'], 'Goal reached')
        self.assertNotEqual(result['stop_episodes'][0]['category'], 'SAFETY STOP')

if __name__ == '__main__':
    unittest.main()

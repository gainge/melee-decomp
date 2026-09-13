#!/usr/bin/env python3
"""Compare a neutral control with X input, reporting measured consumed-tick alignment."""
import argparse
import json
from audit_gdb_inputs import BASE, require
from audit_transition_probe import audit, first_difference


def compare(control, action):
    keys = ('dolphin_sha256', 'initial_save_sha256', 'cpu_core', 'cpu_thread', 'fixed_rtc', 'advance_mode', 'script_sha256')
    require(all(control[k] == action[k] for k in keys), 'Different control/action configurations')
    full_control, right = control['samples'], action['samples']
    require(len(full_control) >= len(right), 'Control does not cover the full action trace')
    left = full_control[:len(right)]  # Explicitly bounded control-prefix comparison.
    edges = [i for i, row in enumerate(right, 1) if row['raw'][:4] == '0400']
    require(edges, 'No consumed X input')
    first = edges[0]
    require(left[:first-1] == right[:first-1], 'Difference before consumed action')
    def first_changed(key):
        return next((i for i, (a,b) in enumerate(zip(left,right), 1)
                     if a['gameplay']['fighter'][key] != b['gameplay']['fighter'][key]), None)
    first_held = next((i for i, row in enumerate(right, 1)
                       if int(row['gameplay']['control']['input'][120:128], 16)), None)
    first_press = next((i for i, row in enumerate(right, 1)
                       if int(row['gameplay']['control']['input'][144:152], 16)), None)
    fighter_fields = ('action', 'position', 'velocity', 'animation')
    return {'control_total_ticks': len(full_control), 'action_and_comparison_ticks': len(right),
            'first_consumed_x_tick': first, 'last_consumed_x_tick': edges[-1],
            'first_fighter_held_tick': first_held, 'first_fighter_press_tick': first_press,
            'first_changed_fighter_fields': {k:first_changed(k) for k in fighter_fields},
            'all_sample_fields_equal_before_consumed_action': True,
            'first_raw_difference': {'tick': first, 'control': left[first-1]['raw'], 'action': right[first-1]['raw']},
            'first_full_sample_difference': first_difference(left, right),
            'action_state_transitions': [
                {'tick': i, **row['gameplay']['fighter']}
                for i, row in enumerate(right, 1)
                if i == 1 or row['gameplay']['fighter']['action'] != right[i-2]['gameplay']['fighter']['action']]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('control')
    parser.add_argument('action')
    args = parser.parse_args()
    require(all('/' not in x and '\\' not in x and x not in ('.', '..') for x in (args.control, args.action)), 'Invalid trial names')
    control, _ = audit(BASE / 'local/gdb-r21' / args.control)
    action, _ = audit(BASE / 'local/gdb-r21' / args.action, True)
    print(json.dumps(compare(control, action), indent=2))


if __name__ == '__main__':
    main()

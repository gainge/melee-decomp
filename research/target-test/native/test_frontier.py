"""Frontier worklist classification, evidence resolution, closure and cast table parsing."""
import json
import re
import tempfile
import unittest
from pathlib import Path

from fighter_inventory import ROOT, motion_rows
from definitions import FIGHTERS
from fighter_inventory import fighter_motion_states
from frontier import (MODULE_SCOPE, REACHABILITY, add_table_edges, check_reachability, load_reachability,
                      unreachable_only, annotate_calibrated, classify, command_tables,
                      fighter_hooks, floor_entries, frontiers, load_module_scope, missing_closure,
                      module_class, occupancy, parse_disassembly, scoped_list, worklist)


def observations(actions):
    return [{'tick': tick, 'fields': {'action': {'type': 'u32', 'value': action}}}
            for tick, action in enumerate(actions, 1)]


def state(index, name):
    return dict(id=index, name='ftCo_MS_' + name, source='s.c', line=1, callbacks={})


def case(case_id, origin='o', movie='m'):
    return {'id': case_id, 'origin': {'id': origin}, 'sha256': 'c-' + case_id,
            'artifacts': [{'role': 'movie', 'sha256': movie}]}


def floor(value, case_sha256=None):
    return dict(floor=value, case_sha256=case_sha256, stop=None)


class OccupancyTests(unittest.TestCase):
    def test_spans_and_entry_sources(self):
        actions = occupancy(observations([1, 1, 2, 2, 2, 1, 3]))
        self.assertEqual(actions[1]['spans'], [[1, 2], [6, 6]])
        self.assertEqual(actions[1]['entered_from'], [None, 2])
        self.assertEqual(actions[3]['first_tick'], 7)

    def test_gap_rejected(self):
        rows = observations([1, 1])
        rows[1]['tick'] = 3
        with self.assertRaises(ValueError):
            occupancy(rows)

    def test_classification_against_frontier(self):
        actions = occupancy(observations([1, 1, 2, 2, 2, 1, 3]))
        self.assertEqual(classify(actions[2], 5), ('matched', None, None))
        self.assertEqual(classify(actions[1], 5), ('partial', 6, 2))
        self.assertEqual(classify(actions[3], 5), ('beyond_frontier', 7, 1))
        self.assertEqual(classify(None, 5), ('unreached', None, None))
        # A span crossing the frontier continues a matched entry; it has no new source.
        self.assertEqual(classify(actions[2], 3), ('partial', 4, None))


class WorklistTests(unittest.TestCase):
    def test_earliest_pending_tick_orders_rows(self):
        states = [state(i, n) for i, n in enumerate(('A', 'B', 'C', 'D'))]
        recordings = [dict(id='r1', frontier=2, actions=occupancy(observations([0, 0, 2, 1]))),
                      dict(id='r2', frontier=1, actions=occupancy(observations([0, 1, 1, 1])))]
        rows = worklist(states, recordings)
        self.assertEqual([r['name'][-1] for r in rows], ['B', 'C', 'A', 'D'])
        self.assertEqual(rows[0]['next_unmatched_tick'], 2)
        self.assertEqual(rows[0]['pending_cases'], 2)
        self.assertEqual(rows[0]['cases']['r2']['entered_from_name'], 'ftCo_MS_A')
        self.assertEqual(rows[2]['status'], 'matched')
        self.assertEqual(rows[3]['status'], 'unreached')


class FrontierEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.cases = {('o1', 'm1'): case('fighter-one', 'o1', 'm1'),
                      ('o2', 'm2'): case('fighter-two', 'o2', 'm2')}

    def test_missing_evidence_is_zero_not_terminal(self):
        resolved = frontiers(self.cases)
        self.assertEqual(resolved[('o1', 'm1')], (0, []))

    def test_best_comparison_and_floor_with_override_precedence(self):
        comparisons = [(('o1', 'm1'), 90, 'unsupported_native_path', 'a'),
                       (('o1', 'm1'), 111, 'matched_interval', 'b')]
        floors = ('floors.json', {'fighter-one': floor(100, 'c-fighter-one'), 'fighter-two': floor(40)})
        resolved = frontiers(self.cases, comparisons, floors, [('fighter-two', 7)])
        self.assertEqual(resolved[('o1', 'm1')][0], 111)
        self.assertEqual(len(resolved[('o1', 'm1')][1]), 3)
        self.assertEqual(resolved[('o2', 'm2')], (7, [dict(source='--frontier', matched_prefix=7)]))
        resolved = frontiers(self.cases, floors=floors)
        self.assertEqual(resolved[('o2', 'm2')][0], 40)

    def test_floor_bound_to_another_case_file_rejected(self):
        with self.assertRaises(ValueError):
            frontiers(self.cases, floors=('floors.json', {'fighter-one': floor(5, 'edited')}))

    def test_foreign_evidence_rejected(self):
        with self.assertRaises(ValueError):
            frontiers(self.cases, [(('o3', 'm3'), 5, 'matched_interval', 'x')])
        with self.assertRaises(ValueError):
            frontiers(self.cases, overrides=[('fighter-three', 5)])

    def test_ratchet_floor_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'floors.json'
            entry = {'id': 'a', 'case_sha256': 'h', 'floor': 3,
                     'stop': {'category': 'unsupported_native_path', 'tick': 4}}
            path.write_text(json.dumps({'schema': 'btt.ratchet-floors.v1', 'cases': [entry]}))
            self.assertEqual(floor_entries(path), {'a': dict(floor=3, case_sha256='h', stop=entry['stop'])})
            path.write_text(json.dumps({'schema': 'btt.ratchet-floors.v2',
                                        'cases': [dict(entry, stop=dict(entry['stop'], message='m', action=None))]}))
            self.assertEqual(floor_entries(path)['a']['stop']['message'], 'm')
            for document in ({'schema': 'other', 'cases': []}, {'schema': 'btt.ratchet-floors.v3', 'cases': [entry]},
                             {'schema': 'btt.ratchet-floors.v1', 'cases': [dict(entry, floor=-1)]},
                             {'schema': 'btt.ratchet-floors.v1', 'cases': [entry, entry]}):
                path.write_text(json.dumps(document))
                with self.assertRaises(ValueError):
                    floor_entries(path)


class CalibratedFixtureTests(unittest.TestCase):
    def test_fixture_reach_is_separate_from_status_and_order(self):
        states = [state(i, n) for i, n in enumerate(('A', 'B'))]
        recordings = [dict(id='r1', frontier=1, actions=occupancy(observations([0, 1])))]
        rows = worklist(states, recordings)
        before = [(r['id'], r['status'], r['next_unmatched_tick']) for r in rows]
        fixtures = [dict(id='fixture', origin='calibrated', horizon=3,
                         actions=occupancy(observations([1, 1, 0])))]
        annotate_calibrated(rows, fixtures)
        self.assertEqual([(r['id'], r['status'], r['next_unmatched_tick']) for r in rows], before)
        b = next(r for r in rows if r['id'] == 1)
        self.assertEqual(b['calibrated_fixtures']['fixture']['first_tick'], 1)
        self.assertEqual(b['calibrated_fixtures']['fixture']['oracle_horizon'], 3)
        self.assertNotIn('fixture', b['cases'])


DISASSEMBLY = """
/obj/melee/ft/kinds/ftCommon/ftCo_Walk.o:     file format elf32-powerpc

00000000 <ftCo_Walk_Coll>:
   0:	bl      0 <ftCo_Walk_Coll>
			0: R_PPC_REL24	ft_coll
/obj/melee/ft/ft_081B.o:     file format elf32-powerpc

00000000 <ft_coll>:
   0:	lis     r3,0
			2: R_PPC_ADDR16_HA	floor_cb
   4:	addi    r3,r3,0
			6: R_PPC_ADDR16_LO	floor_cb
   8:	addi    r4,r4,0
			a: R_PPC_ADDR16_LO	@123
   c:	bl      c <ft_coll+0xc>
			c: R_PPC_REL24	mpColl_dispatch
  10:	bl      10 <ft_coll+0x10>
			10: R_PPC_REL24	ftKb_only
  14:	lwz     r5,0(r13)
			16: R_PPC_EMB_SDA21	special_table
/obj/melee/mp/mpcoll.o:     file format elf32-powerpc

00000000 <floor_cb>:
   0:	bl      0 <floor_cb>
			0: R_PPC_REL24	floor_helper
00000010 <floor_helper>:
00000020 <mpColl_dispatch>:
/obj/melee/ft/kinds/ftKirby/ftkirby.o:     file format elf32-powerpc

00000000 <ftKb_only>:
   0:	bl      0 <ftKb_only>
			0: R_PPC_REL24	kirby_helper
/obj/melee/if/ifstatus.o:     file format elf32-powerpc

00000000 <special_enter>:
   0:	bl      0 <special_enter>
			0: R_PPC_REL24	hud_rng
00000010 <hud_rng>:
"""


class ClosureTests(unittest.TestCase):
    def graph(self, tables=None):
        edges, owner, refs = parse_disassembly([DISASSEMBLY], Path('/obj'))
        unread = add_table_edges(edges, refs, tables or {})
        return (edges, owner), refs, unread

    def test_disassembly_edges_are_labeled(self):
        (edges, owner), refs, _ = self.graph()
        self.assertEqual(edges['ft_coll'], {'floor_cb': 'address', 'mpColl_dispatch': 'call',
                                            'ftKb_only': 'call'})
        self.assertEqual(owner['floor_cb'], 'melee/mp/mpcoll')
        self.assertEqual(refs['ft_coll'], {'floor_cb', 'special_table'})

    def test_named_table_attaches_to_its_reader(self):
        (edges, _), _, unread = self.graph({'special_table': [(23, 'special_enter'), (24, 'NULL')],
                                            'unused_table': [(0, 'floor_helper')]})
        self.assertEqual(edges['ft_coll']['special_enter'], 'table:special_table[23]')
        self.assertEqual(unread, ['unused_table'])

    def test_missing_functions_traps_first_and_foreign_cutoff(self):
        # floor_cb is a defined trap stub; floor_helper is absent; ft_coll is present.
        graph, _, _ = self.graph({'special_table': [(23, 'special_enter')]})
        native = ({'ftCo_Walk_Coll', 'ft_coll', 'floor_cb', 'mpColl_dispatch', 'special_enter'}, {'floor_cb'})
        missing, foreign = missing_closure([('ftCo_Walk_Coll', 'motion_table:t[17].collision'), ('NULL', 'x')],
                                           graph, native, {'melee/ft/kinds/ftCommon'})
        self.assertEqual(missing['floor_cb'], dict(kind='trap', module='melee/mp/mpcoll',
                                                   depth=2, via='ft_coll', edge='address'))
        self.assertEqual(missing['floor_helper']['kind'], 'absent')
        self.assertEqual(missing['floor_helper']['edge'], 'call')
        self.assertEqual(missing['hud_rng']['via'], 'special_enter')
        self.assertEqual(set(missing), {'floor_cb', 'floor_helper', 'hud_rng'})
        self.assertEqual(foreign, ['ftKb_only'])

    def test_shared_functions_stay_with_open_states(self):
        graph, _, _ = self.graph()
        native = (set(), set())
        modules = {'melee/ft/kinds/ftCommon'}
        kept, _ = missing_closure([('floor_cb', 'open')], graph, native, modules)
        dropped, _ = missing_closure([('ftCo_Walk_Coll', 'disposed')], graph, native, modules)
        only = unreachable_only(kept, dropped)
        self.assertIn('floor_helper', kept)
        self.assertNotIn('floor_helper', only)
        self.assertEqual(set(only), {'ftCo_Walk_Coll', 'ft_coll', 'mpColl_dispatch'})

    def test_original_kind_hooks(self):
        hooks = {h['table']: h for h in fighter_hooks(23)}
        self.assertEqual(hooks['ftData_OnLoad']['symbol'], 'ftPc_Init_OnLoad')
        self.assertEqual(hooks['ftData_SpecialN']['symbol'], 'ftPk_SpecialN_Enter')
        self.assertEqual(hooks['ftData_OnItemPickup']['scope'], 'item_system_excluded')
        self.assertNotIn('ftData_CharacterStateTables', hooks)
        # MotionState* tables are not function hooks; Mario's demo table is skipped.
        self.assertNotIn('ftData_UnkMotionStates0', {h['table'] for h in fighter_hooks(0)})
        self.assertTrue(all(h['index'] == 23 for h in hooks.values()))

    def test_command_tables(self):
        tables = command_tables()
        self.assertEqual(len(tables['ftAction_803C06E8']), 49)
        self.assertEqual(len(tables['ftAction_803C07AC']), 49)
        common = tables['lbCommand_803B9840']
        self.assertEqual(common[:10], [f'Command_0{i}' for i in range(10)])
        self.assertEqual(set(common[10:]), {'NULL'})


class ReachabilityTests(unittest.TestCase):
    def write(self, directory, groups):
        path = Path(directory) / 'reach.json'
        path.write_text(json.dumps({'schema': 'btt.state-reachability.v1',
                                    'dispositions_allowed': ['unreachable_requires_opponent', 'excluded_by_decision'],
                                    'groups': groups}))
        return path

    def group(self, **changes):
        base = dict(family='f', table='ftData_MotionStateList', states=[[213, 'ftCo_MS_CatchPull']],
                    disposition='unreachable_requires_opponent', reason='r',
                    evidence=[dict(path='src/melee/ft/kinds/ftCommon/ftCo_Catch.c', symbol='ftCo_800D8C54')])
        return dict(base, **changes)

    def setUp(self):
        self.definition = FIGHTERS['pichu']
        self.states = fighter_motion_states(self.definition)

    def test_tracked_dispositions_match_tables_and_sources(self):
        for name, definition in FIGHTERS.items():
            with self.subTest(fighter=name):
                result = load_reachability(fighter_motion_states(definition), definition, REACHABILITY)
                self.assertIn(213, result)
                self.assertNotIn(212, result)  # Catch (a grab miss) stays open
                self.assertEqual({r['disposition'] for r in result.values()},
                                 {'unreachable_requires_opponent', 'unreachable_requires_item', 'excluded_by_decision'})
                decided = [r for r in result.values() if r['disposition'] == 'excluded_by_decision']
                self.assertTrue(all(r['decided_by'] == 'user' and r['date'] in ('2026-10-03', '2026-10-10')
                                    and r['open_question'] for r in decided))
                # Respawn (12, 13), lipstick swing, mushrooms, common taunt (264, 265) and kind taunts.
                kind_taunts = {'mario': [341, 342], 'dr-mario': [341, 342], 'falco': list(range(370, 376))}
                self.assertEqual(sorted(s for s, r in result.items() if r['disposition'] == 'excluded_by_decision'),
                                 [12, 13] + list(range(120, 144)) + [264, 265] + list(range(314, 322))
                                 + kind_taunts.get(name, []))
                # Pickup, carry, throw and Peach's parasol paths stay open for fighter articles.
                for open_state in (92, 93, 94, 104, 144, 174, 333, 156):
                    self.assertNotIn(open_state, result)
                self.assertIn(307, result)

    def test_invalid_dispositions_rejected(self):
        bad = [self.group(states=[[213, 'ftCo_MS_Catch']]),
               self.group(evidence=[dict(path='src/melee/ft/kinds/ftCommon/ftCo_Catch.c', symbol='missing_fn')]),
               self.group(disposition='unreachable_because'),
               self.group(table='ftUnknown_Table'),
               self.group(evidence=[]),
               self.group(disposition='excluded_by_decision', evidence=[], decided_by='user', date='2026-10-03'),
               self.group(disposition='excluded_by_decision', evidence=[], date='2026-10-03', open_question='q')]
        with tempfile.TemporaryDirectory() as directory:
            for group in bad:
                with self.subTest(group=group), self.assertRaises(ValueError):
                    load_reachability(self.states, self.definition, self.write(directory, [group]))
            with self.assertRaises(ValueError):
                load_reachability(self.states, self.definition, self.write(directory, [self.group(), self.group()]))
            # Another fighter's table applies only to that fighter.
            other = self.group(table='ftMr_Init_MotionStateTable', states=[[341, 'ftMr_MS_SpecialN']])
            self.assertEqual(load_reachability(self.states, self.definition, self.write(directory, [other])), {})

    def test_decision_needs_no_citation(self):
        decision = self.group(disposition='excluded_by_decision', evidence=[], decided_by='user',
                              date='2026-10-03', open_question='q', states=[[120, 'ftCo_MS_SwordSwing1']])
        with tempfile.TemporaryDirectory() as directory:
            result = load_reachability(self.states, self.definition, self.write(directory, [decision]))
        self.assertEqual(result[120]['open_question'], 'q')
        with self.assertRaises(ValueError):
            check_reachability(result, [dict(id='r1', actions=occupancy(observations([120])))], [])

    def test_reference_reaching_a_disposed_state_fails(self):
        dispositions = {213: dict(disposition='unreachable_requires_opponent', family='f')}
        recordings = [dict(id='r1', actions=occupancy(observations([14, 212])))]
        check_reachability(dispositions, recordings, [])
        with self.assertRaises(ValueError):
            check_reachability(dispositions, recordings, [dict(id='fixture', actions=occupancy(observations([213])))])


class ModuleScopeTests(unittest.TestCase):
    RULES = {'melee/if/': dict(class_='excluded'), 'melee/if/ifstatus': dict(class_='excluded_coupled'),
             'melee/mp/': dict(class_='in_scope')}

    def rules(self):
        return {m: {'class': r['class_'], 'reason': 'r', 'basis': 'b'} for m, r in self.RULES.items()}

    def test_exact_then_longest_prefix_then_unclassified(self):
        rules = self.rules()
        self.assertEqual(module_class('melee/if/ifstatus', rules), ('excluded_coupled', 'melee/if/ifstatus'))
        self.assertEqual(module_class('melee/if/iftime', rules), ('excluded', 'melee/if/'))
        self.assertEqual(module_class('melee/gr/ground', rules), ('unclassified', None))
        self.assertEqual(module_class(None, rules), ('unclassified', None))

    def test_scoped_list_hides_only_excluded(self):
        missing = {'a': dict(module='melee/mp/mpcoll'), 'b': dict(module='melee/if/iftime'),
                   'c': dict(module='melee/if/ifstatus'), 'd': dict(module='melee/zz/new'),
                   'e': dict(module=None)}
        result = scoped_list(missing, self.rules())
        self.assertEqual(set(result['port']), {'a', 'd', 'e'})
        self.assertEqual(set(result['excluded_coupled']), {'c'})
        self.assertEqual(result['counts'], dict(in_scope=1, excluded_coupled=1, excluded=1, unclassified=2))
        self.assertEqual(result['unclassified_modules'], ['melee/zz/new', 'undefined'])

    def test_tracked_scope_table(self):
        rules = load_module_scope(MODULE_SCOPE)
        # Every HUD-boundary coupling in native-plan.md stays visible.
        for module in ('melee/if/ifstatus', 'melee/if/ifstock', 'melee/if/if_2F6E',
                       'melee/if/if_2F72', 'melee/if/ifmagnify', 'melee/ef/eflib'):
            self.assertEqual(module_class(module, rules)[0], 'excluded_coupled', module)
        self.assertEqual(module_class('melee/mp/mpcoll', rules)[0], 'in_scope')
        self.assertEqual(module_class('MSL/printf', rules)[0], 'excluded')
        self.assertEqual(module_class('MSL/trigf', rules)[0], 'in_scope')

    def test_scope_table_rejects_bad_rules(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'scope.json'
            rule = dict(match='melee/', reason='r', basis='b')
            for rules in ([dict(rule, **{'class': 'hidden'})], [dict(rule, **{'class': 'excluded'}, reason='')],
                          [dict(rule, **{'class': 'excluded'})] * 2):
                path.write_text(json.dumps({'schema': 'btt.module-scope.v1', 'rules': rules}))
                with self.assertRaises(ValueError):
                    load_module_scope(path)


class CastTableTests(unittest.TestCase):
    def test_every_fighter_table_parses_contiguously(self):
        # Row prefixes are shared across fighters (Pichu ftPk_, Falco ftFx_), so
        # parsing is scoped to each table definition rather than a prefix list.
        sources = sorted((ROOT / 'src/melee/ft/kinds').glob('*/*.c'))
        tables = 0
        for path in sources:
            text = path.read_text()
            match = re.search(r'MotionState (\w+_Init_MotionStateTable)\[', text)
            if not match:
                continue
            tables += 1
            with self.subTest(table=match[1]):
                rows = motion_rows(text, str(path), match[1])
                self.assertEqual([r['id'] for r in rows], list(range(341, 341 + len(rows))))
                self.assertTrue(all(len(r['callbacks']) == 5 for r in rows))
        self.assertGreaterEqual(tables, 30)
        common = motion_rows((ROOT / 'src/melee/ft/ftmotionstates.c').read_text(),
                             'src/melee/ft/ftmotionstates.c', 'ftData_MotionStateList')
        self.assertEqual([r['id'] for r in common], list(range(341)))


if __name__ == '__main__':
    unittest.main()

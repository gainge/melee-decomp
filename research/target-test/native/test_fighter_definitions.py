"""Setup isolation, shared packaging, and cross-fighter asset regressions."""
import unittest
import hashlib
import json
import struct
import tempfile
from unittest.mock import patch
from pathlib import Path

from definitions import CAPTURE_ONLY, COURSES, FIGHTERS, resolve_setup, setup_for
from runtime_backend import package_recipes, startup_package
from prepare_fighter import convert_fighter
from prepare_stage import convert_stage
import dtm_intake

ASSETS = Path(__file__).resolve().parents[1] / 'local/extracted/files'


class DefinitionTests(unittest.TestCase):
    def test_capture_only_rows_match_profiles_and_stay_out_of_the_build(self):
        profiles = json.loads((Path(__file__).resolve().parents[1] /
                               'experiments/random-css-boot-profiles-qualified-v1.json').read_text())['profiles']
        self.assertFalse(set(CAPTURE_ONLY) & set(FIGHTERS))
        for name, row in CAPTURE_ONLY.items():
            with self.subTest(name=name):
                self.assertEqual(row.kind, profiles[name]['ftkind'])
                self.assertEqual(row.stage, profiles[name]['stage'])
                self.assertEqual(row.external_kind, profiles[name]['external_stage'])
                self.assertEqual(setup_for(name)['stage'], row.stage)
                self.assertNotIn(name + '-targets', COURSES)
                with self.assertRaises(ValueError):
                    resolve_setup(setup_for(name))

    def test_costume_symbols_come_from_the_source_costume_row(self):
        from build_setup import costume_strings
        for name, fighter in FIGHTERS.items():
            with self.subTest(fighter=name):
                archive, joint, matanim = costume_strings(fighter)
                self.assertEqual(archive, f'Pl{fighter.code}Nr.dat')
                from prepare_assets import Archive
                if ASSETS.is_dir():
                    costume = Archive((ASSETS / archive).read_bytes())
                    costume.public(joint)
                    self.assertEqual(matanim, next((s['name'] for s in costume.info['public_symbols']
                                                    if s['name'].endswith('_matanim_joint')), None))

    def test_bonus_pairings_require_force_stage(self):
        from definitions import course_for
        for name in FIGHTERS:
            if course_for(name) is not None:
                continue
            with self.assertRaisesRegex(ValueError, 'explicit target course'):
                setup_for(name)
            for course in COURSES.values():
                with self.subTest(name=name, course=course.name):
                    self.assertEqual(resolve_setup(setup_for(name, course.name)), (FIGHTERS[name], course))
                    self.assertEqual(dtm_intake.gecko_for(name, course.name)[-1]['lines'],
                                     [f'041B659C 386000{course.external_kind:02X}'])

    def test_sub_fighters_follow_the_original_player_mapping(self):
        # Player_80031AD0 creates the second kind of the selection's
        # ftMapping_list row beside the main fighter (player.c).
        import re
        from definitions import FIGHTER_RUNTIME, LOADED_FIGHTERS, SUB_FIGHTERS
        root = Path(__file__).resolve().parents[3]
        text = (root / 'src/melee/pl/player.c').read_text()
        body = text[text.index('ftMapping ftMapping_list[ChKind_Max] = {'):]
        rows = re.findall(r'\{\s*(\w+),\s*(\w+)(?:,\s*(\w+))?\s*\}', body[:body.index('};')])
        kinds = (root / 'src/melee/ft/forward.h').read_text()
        kinds = kinds[kinds.index('typedef enum FighterKind {'):]
        names = re.findall(r'^\s*/\*[^*]*\*/\s*(Ft_Kind_\w+),', kinds[:kinds.index('}')], flags=re.M)
        index = dict(zip(names, range(len(names))))
        for name, fighter in FIGHTERS.items():
            with self.subTest(fighter=name):
                main, extra, transformation = rows[fighter.selection]
                self.assertEqual(index[main], fighter.kind)
                sub = FIGHTER_RUNTIME[name].sub_fighter
                if extra == '0xFF':
                    self.assertIsNone(sub)
                else:
                    self.assertEqual(index[extra], LOADED_FIGHTERS[sub].kind)
                    self.assertEqual(transformation, 'true')
        subs = {r.sub_fighter for r in FIGHTER_RUNTIME.values()} - {None}
        self.assertLessEqual(subs, set(LOADED_FIGHTERS))
        self.assertEqual(set(SUB_FIGHTERS), subs - set(FIGHTERS))
        self.assertFalse(set(SUB_FIGHTERS) & set(FIGHTERS))

    def test_held_a_forms_share_their_base_course(self):
        # fn_8016D8AC swaps the held-A form in after the stage was chosen.
        from definitions import HELD_A_FORMS, SHARED_COURSES, course_for
        for base, form in HELD_A_FORMS.items():
            with self.subTest(form=form):
                self.assertEqual(course_for(form), course_for(base))
                self.assertEqual(SHARED_COURSES[form], base + '-targets')
                self.assertEqual(resolve_setup(setup_for(form))[0].name, form)
                self.assertNotEqual(setup_for(form), setup_for(base))

    def test_joint_slots_are_the_bare_joints_fighter_code_reads(self):
        # OnLoad attaching an accessory joint from its article table
        # (ftParts_800753D4, Link's equipment) or fighter code reading a slot
        # into an HSD_Joint (Sheik's chain arm poses) makes that slot a bare joint.
        import re
        from build_setup import _original_row
        from definitions import FIGHTER_RUNTIME, LOADED_FIGHTERS
        from test_article_survey import article_slot_reads
        root = Path(__file__).resolve().parents[3]
        ftdata = (root / 'src/melee/ft/ftdata.c').read_text()
        for name, runtime in FIGHTER_RUNTIME.items():
            with self.subTest(fighter=name):
                fighter = LOADED_FIGHTERS[name]
                onload = _original_row(ftdata, 'HSD_GObjEvent ftData_OnLoad[Ft_Kind_Max] = {', fighter.kind)
                text = (root / fighter.source).read_text()
                start = text.index(f'void {onload}(')
                body = text[start:text.index('\n}\n', start)]
                slots = {int(m) for m in re.findall(r'ftParts_800753D4\([^;]*\[(\d+)\]\s*\)', body)}
                units = [str(p.relative_to(root)) for p in (root / fighter.source).parent.glob('*.c')]
                slots |= {slot for slot, reads in article_slot_reads(units).items()
                          if any(joint for _, joint in reads)}
                self.assertEqual(set(runtime.joint_slots), slots)
                self.assertTrue(all(slot < runtime.article_slots for slot in slots))

    def test_selection_is_not_fighter_kind(self):
        for name in ('pichu', 'mario'):
            setup = setup_for(name)
            fighter, course = resolve_setup(setup)
            self.assertNotEqual(setup['selection'], setup['fighter'])
            self.assertEqual(fighter.name, name)
            self.assertEqual(course.stage, setup['stage'])

    def test_incompatible_setups_reject(self):
        setup = setup_for('mario')
        # 60 is GrTSk.dat's stage, reachable only by forcing and not registered.
        for field, value in [('selection', 0), ('fighter', 23), ('stage', 60),
                             ('costume', 1), ('port', 1), ('costume', False), ('fighter', 0.0)]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                resolve_setup(dict(setup, **{field: value}))

    def test_mismatch_setups_resolve_to_the_forced_course(self):
        setup = setup_for('mario', 'pichu-targets')
        self.assertEqual(setup, dict(setup_for('mario'), stage=56))
        fighter, course = resolve_setup(setup)
        self.assertEqual((fighter.name, course.name), ('mario', 'pichu-targets'))
        self.assertEqual(setup_for('mario', 'mario-targets'), setup_for('mario'))

    def test_replay_default_and_explicit_setup_share_recipes(self):
        implicit, a = package_recipes(ASSETS)
        explicit, b = package_recipes(ASSETS, setup_for('pichu'))
        self.assertEqual(implicit, explicit)
        self.assertEqual(implicit, json.loads(json.dumps(implicit)))
        self.assertEqual([(n, files) for n, _, files in a],
                         [(n, files) for n, _, files in b])

    def test_package_recipe_pins_setup(self):
        setup = setup_for('pichu')
        descriptor, recipes = package_recipes(ASSETS, setup)
        setup['fighter'] = 0
        with patch('runtime_backend.convert_wait', return_value=(b'inner',
                   {'package_sha256': hashlib.sha256(b'inner').hexdigest()})):
            payload, metadata = recipes[0][1]()
        self.assertEqual(metadata['setup'], descriptor['setup'])
        self.assertEqual(metadata['package_sha256'], hashlib.sha256(payload).hexdigest())
        self.assertEqual(metadata['inner_package_sha256'], hashlib.sha256(payload[28:]).hexdigest())

    def test_mario_recipe_has_its_own_assets(self):
        descriptor, recipes = package_recipes(ASSETS, setup_for('mario'))
        self.assertEqual(descriptor['setup'], setup_for('mario'))
        assets = {asset for _, _, files in recipes for asset in files}
        self.assertTrue({'PlMr.dat', 'PlMrAJ.dat', 'GrTMr.dat'} <= assets)
        self.assertTrue({'PlPc.dat', 'GrTPc.dat', 'EfPkData.dat'}.isdisjoint(assets))

    @unittest.skipUnless(ASSETS.is_dir(), 'local assets unavailable')
    def test_real_fighter_assets(self):
        # Pichu's legacy package stays byte-identical; Mario exercises the
        # same decoder with a different topology and display-only flags.
        pichu, p = convert_fighter(ASSETS, 'pichu')
        mario, m = convert_fighter(ASSETS, 'mario')
        self.assertEqual(p['package_sha256'],
                         '0073c66ace57edd24b4566626fe8ce47db6f1db5b277164a793e7d69371173f6')
        self.assertEqual((p['joint_count'], m['joint_count']), (46, 61))
        self.assertNotEqual(pichu, mario)

    @unittest.skipUnless(ASSETS.is_dir(), 'local assets unavailable')
    def test_startup_envelope_identifies_each_coordinate(self):
        payload, metadata = startup_package(ASSETS, setup_for('pichu'))
        self.assertEqual(payload[:8], b'BTTSET1\0')
        self.assertEqual(struct.unpack_from('<5I', payload, 8), (24, 23, 56, 0, 0))
        self.assertEqual(payload[28:36], b'BTTJNT9\0')
        self.assertEqual(metadata['setup'], setup_for('pichu'))

    @unittest.skipUnless(ASSETS.is_dir(), 'local assets unavailable')
    def test_distinct_startup_layouts_and_legacy_bytes(self):
        pichu, p = startup_package(ASSETS, setup_for('pichu'))
        mario, m = startup_package(ASSETS, setup_for('mario'))
        # Includes the part-animation counts section (BTTPAN1: Pichu 4, 3).
        self.assertEqual(hashlib.sha256(pichu[28:]).hexdigest(),
                         '7d0184447b797cfa53cb28bcb9b85e7d31a03a889474c6608e8b4a3f2c27dbf3')
        self.assertEqual(struct.unpack_from('<5I', mario, 8), (8, 0, 40, 0, 0))
        self.assertEqual(m['character_motion_archive']['row_count'], 303)
        self.assertEqual(m['wait_choices']['entries'], [(2, 70), (3, 30), (-1, -1)])
        self.assertEqual([motion['id'] for motion in m['wait_motions']], [3])
        self.assertEqual(len(m['action_subroutines']), 1)
        stage, metadata = convert_stage(ASSETS, 'mario-targets', integrated=True)
        self.assertEqual(stage[:8], b'BTTSTG5\0')
        self.assertEqual(struct.unpack_from('<3I', stage, 8), (90, 76, 13))
        self.assertEqual(metadata['asset'], 'GrTMr.dat')
        self.assertIn(stage, mario)

    def test_capture_recipe_survives_checkout_edits(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root/'definitions.py'
            source.write_text('old recipe\n')
            entry = dtm_intake.artifact('definitions', source)
            with patch.object(dtm_intake, 'ROOT', root):
                frozen = dtm_intake.verify(entry)
                source.write_text('new registry\n')
                self.assertEqual(dtm_intake.verify(entry).read_text(), 'old recipe\n')
                frozen.write_text('corrupt\n')
                with self.assertRaisesRegex(ValueError, 'corrupt frozen'):
                    dtm_intake.verify(entry)


if __name__ == '__main__':
    unittest.main()

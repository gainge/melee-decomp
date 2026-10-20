"""Shared setup resolution and immutable package recipes for native entrypoints."""
from pathlib import Path
import hashlib
import json
import struct

from definitions import FIGHTER_RUNTIME, LOADED_FIGHTERS, course_for, descriptor, resolve_setup, setup_for
from prepare_wait import convert_wait
from prepare_status import convert_status
from prepare_effect import convert_effect


class UnsupportedNativeSetup(ValueError):
    """A valid registered setup whose native gameplay adapter is incomplete."""


def startup_package(root, setup, virtual_stage=None, integrated=None):
    """With `virtual_stage` (virtual_stage.Geometry) the pairing's course is the
    host of a synthetic map: training data, never evidence. `integrated` forces
    the integrated stage path on a pairing whose retained package predates it
    (Pichu's own); such a run is a native-only what-if."""
    fighter, course = resolve_setup(setup)
    setup = dict(setup)
    # Only Pichu's own pairing keeps its retained pre-integration stage section.
    if integrated is None:
        integrated = (FIGHTER_RUNTIME[fighter.name].integrated_stage_package
                      or course != course_for(fighter.name) or virtual_stage is not None)
    if virtual_stage is not None and not integrated:
        raise UnsupportedNativeSetup('virtual stages need the integrated stage path')
    payload, metadata = convert_wait(root, fighter.name, integrated_stage=integrated, course=course.name,
                                     virtual_stage=virtual_stage)
    envelope = b'BTTSET1\0' + struct.pack('<5I', *(setup[key] for key in
                          ('selection', 'fighter', 'stage', 'costume', 'port')))
    wrapped = envelope + payload
    return wrapped, dict(metadata, setup=setup,
                         inner_package_sha256=metadata['package_sha256'],
                         package_sha256=hashlib.sha256(wrapped).hexdigest())


def package_recipes(asset_root, setup=None, virtual_stage=None, integrated=None):
    root = Path(asset_root)
    setup = setup_for('pichu') if setup is None else setup
    fighter, course = resolve_setup(setup)
    # A caller may reuse and edit its configuration after creating a session.
    # Pin the recipe to the identity recorded in its descriptor/cache key.
    setup = dict(setup)
    sub_fighter = FIGHTER_RUNTIME[fighter.name].sub_fighter
    sub_assets = () if sub_fighter is None else (
        f'Pl{LOADED_FIGHTERS[sub_fighter].code}.dat',
        f'Pl{LOADED_FIGHTERS[sub_fighter].code}{LOADED_FIGHTERS[sub_fighter].costumes[0]}.dat',
        f'Pl{LOADED_FIGHTERS[sub_fighter].code}AJ.dat')
    return json.loads(json.dumps(descriptor(setup))), (
        ('startup', lambda: startup_package(root, setup, virtual_stage, integrated),
         (f'Pl{fighter.code}.dat', 'PlCo.dat', f'Pl{fighter.code}{fighter.costumes[setup["costume"]]}.dat',
          f'Pl{fighter.code}AJ.dat', course.archive, 'ItCo.usd', 'TyDatai.usd', 'PdPm.dat', *sub_assets)),
        ('status', lambda: convert_status(root, True), ('IfAll.usd',)),
        ('effect', lambda: convert_effect(root, fighter.name),
         ('EfCoData.dat',) + tuple(filter(None, (FIGHTER_RUNTIME[fighter.name].effect_archive,)))),
    )

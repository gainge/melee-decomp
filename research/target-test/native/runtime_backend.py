"""Shared setup resolution and immutable package recipes for native entrypoints."""
from pathlib import Path
import hashlib
import json
import struct

from definitions import descriptor, resolve_setup, setup_for
from prepare_wait import convert_wait
from prepare_status import convert_status
from prepare_effect import convert_effect


class UnsupportedNativeSetup(ValueError):
    """A valid registered setup whose native gameplay adapter is incomplete."""


def startup_package(root, setup):
    fighter, _ = resolve_setup(setup)
    setup = dict(setup)
    payload, metadata = convert_wait(root, fighter.name,
                                     integrated_stage=fighter.name != 'pichu')
    envelope = b'BTTSET1\0' + struct.pack('<5I', *(setup[key] for key in
                          ('selection', 'fighter', 'stage', 'costume', 'port')))
    wrapped = envelope + payload
    return wrapped, dict(metadata, setup=setup,
                         inner_package_sha256=metadata['package_sha256'],
                         package_sha256=hashlib.sha256(wrapped).hexdigest())


def package_recipes(asset_root, setup=None):
    root = Path(asset_root)
    setup = setup_for('pichu') if setup is None else setup
    fighter, course = resolve_setup(setup)
    # A caller may reuse and edit its configuration after creating a session.
    # Pin the recipe to the identity recorded in its descriptor/cache key.
    setup = dict(setup)
    return json.loads(json.dumps(descriptor(setup))), (
        ('startup', lambda: startup_package(root, setup),
         (f'Pl{fighter.code}.dat', 'PlCo.dat', f'Pl{fighter.code}{fighter.costumes[setup["costume"]]}.dat',
          f'Pl{fighter.code}AJ.dat', course.archive, 'ItCo.usd', 'TyDatai.usd', 'PdPm.dat')),
        ('status', lambda: convert_status(root, True), ('IfAll.usd',)),
        ('effect', lambda: convert_effect(root, fighter.name == 'pichu', fighter=fighter.name),
         ('EfCoData.dat', 'EfPkData.dat') if fighter.name == 'pichu' else ('EfCoData.dat', 'EfMrData.dat')),
    )

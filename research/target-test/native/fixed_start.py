"""Starts that need no Dolphin: a fighter on a course from a chosen RNG seed.

A run begins from four things: the pairing, the match rules (IBG, C-stick, steered RNG), the RNG
seed and the controller's state. A captured origin (route.Origin) reads them from a
Dolphin boot. Here the seed is chosen instead of observed, and the controller's state is
what the game's own initialization leaves after neutral input, so any registered fighter
starts on any course from the game's assets alone.

The match can be begun the same way in the real game: the Set RNG Seed code
(rng_steer.seed_code) stores the seed where the native engine takes it up. What a run
from a fixed start shows is still a prediction until a capture matches it.

A start is written FIGHTER@COURSE, with options after colons:

    mario@link                  Mario on Link's course
    peach@luigi:plain           without her steered-RNG codes, which are on by default
    fox@fox:ibg:seed=0x1234     with the Invincibility Bypass Glitch, from another seed
    bowser@pichu:cstick         with the C-stick let through, which single-player modes otherwise zero

Its id spells everything out in a form fit for a file name, and is accepted wherever the
short form is: `fixed.mario.link-targets.00000001`.
"""
import hashlib
import re
import struct

from definitions import COURSES, FIGHTERS, setup_for
import rng_steer

CANONICAL_SEED = 1
PREFIX = 'fixed'
SWITCHES = ('ibg', 'cstick')     # rules that are off unless asked for, by name
_SEED = re.compile(r'(?:0x[0-9a-fA-F]{1,8}|[0-9]{1,10})')
_ID_SEED = re.compile(r'[0-9a-f]{8}')


class StartError(ValueError):
    """Not a start this project knows, said in words for whoever typed it."""


def is_spec(value):
    """Whether a --case argument names a fixed start and not a case file."""
    text = str(value)
    return '/' not in text and ('@' in text or text.startswith(PREFIX + '.'))


def _course(name):
    for candidate in (name, f'{name}-targets'):
        if candidate in COURSES:
            return candidate
    raise StartError(f'no course {name!r}; choose from: ' + ', '.join(sorted(c.removesuffix('-targets') for c in COURSES)))


def _fighter(name):
    if name not in FIGHTERS:
        raise StartError(f'no fighter {name!r}; choose from: ' + ', '.join(sorted(FIGHTERS)))
    return name


def _steering(rules):
    return '+'.join(('steered', *rules))


def parse(spec):
    """{fighter, course, ibg, cstick, rng_codes, rules, seed} of a short form or an id."""
    text = str(spec)
    if text.startswith(PREFIX + '.'):
        parts = text.split('.')[1:]
        if len(parts) < 3 or not _ID_SEED.fullmatch(parts[-1]):
            raise StartError(f'{text!r} is not the id of a fixed start')
        fighter, course, *modes, seed = parts
        found = dict(fighter=_fighter(fighter), course=_course(course), ibg=False, cstick=False, rng_codes=False, rules=(), seed=int(seed, 16))
        for mode in modes:
            if mode in SWITCHES:
                found[mode] = True
            elif mode.split('+')[0] == 'steered' and fighter in rng_steer.FIGHTERS:
                found['rng_codes'], found['rules'] = True, tuple(mode.split('+')[1:])
            else:
                raise StartError(f'{text!r}: no mode {mode!r} for {fighter}')
        unknown = set(found['rules']) - set(rng_steer.rules_now(fighter))
        if unknown:
            raise StartError(f'{text!r}: no RNG rule {sorted(unknown)} for {fighter}')
        return found
    pairing, *options = text.split(':')
    fighter, at, course = pairing.partition('@')
    if not at:
        raise StartError(f'{text!r} is not a start: write FIGHTER@COURSE, as in mario@link')
    fighter = _fighter(fighter)
    found = dict(fighter=fighter, course=_course(course or fighter), ibg=False, cstick=False,
                 rng_codes=rng_steer.default(fighter), rules=(), seed=CANONICAL_SEED)
    for option in options:
        if option in SWITCHES:
            found[option] = True
        elif option == 'plain':
            found['rng_codes'] = False
        elif option.startswith('seed=') and _SEED.fullmatch(option[5:]) and int(option[5:], 0) <= 0xFFFFFFFF:
            found['seed'] = int(option[5:], 0)
        else:
            raise StartError(f'no option {option!r}: ibg, cstick, plain or seed=NUMBER (up to 0xFFFFFFFF)')
    if found['rng_codes']:
        found['rules'] = rng_steer.rules_now(fighter)
    return found


def identity(found):
    modes = [mode for mode in SWITCHES if found[mode]] + ([_steering(found['rules'])] if found['rng_codes'] else [])
    return '.'.join([PREFIX, found['fighter'], found['course'], *modes, f"{found['seed']:08x}"])


def _pad_library():
    """PadLibData as HSD_PadInit and gmmain.c leave it, in the game's own layout. The queue is the
    transport's and the rumble state nothing here reads, so both are zero."""
    return (bytes(12)                                       # queue counters, type and pointer
            + struct.pack('>ii', 45, 8)                     # repeat_start, repeat_interval
            + struct.pack('>bbxxf', 0, 30, 0.0)             # adc_type, adc_th, adc_angle
            + struct.pack('>BBbb', 0, 1, 80, 0)             # stick clamp: type, shift, max, min
            + struct.pack('>BBB', 1, 140, 0)                # trigger clamp: shift, max, min
            + struct.pack('>BBB', 0, 255, 0)                # analog A/B clamp: shift, max, min
            + struct.pack('>bBB', 80, 140, 255)             # scales: stick, trigger, A/B
            + bytes(11))                                    # cross_dir, reset switch, rumble


def _neutral_status(ports=4):
    """HSD_PadStatus of connected controllers nobody touches. The repeat countdown runs only the menus."""
    one = (struct.pack('>5Ii', 0, 0, 0, 0, 0, 45) + bytes(8) + struct.pack('>8f', *[0.0] * 8)
           + struct.pack('>Bbxx', 1, 0))                    # cross_dir, err
    return one * ports


def fields(spec):
    """The attributes of a fixed start's origin (route.FixedStart)."""
    found = parse(spec)
    name, status = identity(found), _neutral_status().hex()
    return dict(id=name, case_path=name, case_sha256=hashlib.sha256(name.encode()).hexdigest(),
                setup=setup_for(found['fighter'], found['course']), ibg=found['ibg'], cstick=found['cstick'], rng_codes=found['rng_codes'],
                rules=found['rules'], seed=found['seed'], seed_set=True, clock=None,
                startup=dict(pad_lib=_pad_library().hex(), master=status, copy=status, game=status),
                pad_origin=bytes(48))

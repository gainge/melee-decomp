"""Steered RNG: per-fighter gecko codes that let an input pick a move's roll.

Some moves draw their outcome from the shared RNG (Luigi's misfire, a needle's
height). A registered code replaces the *result* of that draw by what the
player holds on the tick it is made; the draw itself is still made, so every
later one is the draw it would have been. The same registry patches the native
engine (whole_units.apply_patches), gives the capture its codes
(dtm_intake.gecko_for) and tells a search which inputs ask for which outcome.
A pairing is steered from cold boot, as IBG is: an origin carries the mode
(native-plan.md#steered-rng).

**The channel** is port 1's C-stick: X of 1 to N with Y at 0 picks outcome 1
to N, and anything else leaves the draw alone. The match rule zeroes a human's
C-stick in Target Test and the camera reads its Y only. N never passes
MAX_OPTIONS, which is under the fighter's own C-stick deadzone (0.28 of 80), so
steering is no C-stick input, and a C-stick input no steering, even with the
C-stick let through in 1P (extra_codes.CSTICK).

Every outcome of a discrete roll can be asked for. A continuous one has both of
its extremes and an even spread between, each a value the game can draw.

Peach's pull is the exception: it keeps the code the community's recordings
use, which reads the control stick's X.
"""
from __future__ import annotations

from dataclasses import dataclass
import math

MAX_OPTIONS = 22


@dataclass(frozen=True)
class Hook:
    """A C2 code at `address`, the instruction after a draw's `bl`, which the hook ends with."""
    address: int
    original: int
    body: tuple[int, ...]

    def lines(self):
        words = [*self.body, self.original]
        # The handler writes its branch back over the last word, which has to be the second of a pair.
        words += [0x60000000, 0] if len(words) % 2 == 0 else [0]
        return [f'{0xC2000000 | self.address & 0x1FFFFFF:08X} {len(words) // 2:08X}'] + [
            f'{a:08X} {b:08X}' for a, b in zip(words[::2], words[1::2])]


def _gate(compare, skip):
    """r12 = the outcome asked for, from 0; past `skip` bytes of body if none is.
    X and Y are read as one halfword and turned about, so a Y, a negative X and
    an X of 0 are all too large for the one compare."""
    return (0x3D80804C, 0xA18C21E6,     # lis r12, 0x804C; lhz r12, 0x21E6(r12)  (HSD_PadGameStatus[0].subStickX, Y)
            0x558CC03E, 0x398CFFFF,     # rlwinm r12, r12, 24, 0, 31; addi r12, r12, -1
            compare, 0x40800000 | skip)  # cmplwi r12, N; bge past


def _pick(options):
    return (*_gate(0x280C0000 | options, 8), 0x7D836378)     # mr r3, r12


ANGLES = 11
# The game's own draws nearest an even spread, k/65536: the least and the greatest it can make are the ends.
DRAWS = tuple(round(k * 65535 / (ANGLES - 1)) for k in range(ANGLES))
_DRAW_WORDS = (0x00000000, 0x3DCCD000, 0x3E4CCC00, 0x3E999800, 0x3ECCCC00, 0x3F000000,
                0x3F199900, 0x3F333200, 0x3F4CCC00, 0x3F666600, 0x3F7FFF00)


@dataclass(frozen=True)
class Site:
    """One steerable roll. `id` is what the native reports it by (steer_site);
    `patches` are (original, replacement[, count]) in `source`. `lasts` says how
    long two states that differ only in the outcome are two states to a search:
    in the 'flight' of what it made (told apart by what that will break), until
    the 'move' is over, or while the item is 'held'. `looks` are the outcomes a
    search looks ahead with before the draw is made: all, or a spread of many.
    `stream`: a press rolls again and again, and all it makes is gone before the
    fighter can act: (the ticks each article strikes for, how far from the fighter
    it can: Giga Bowser's flames 67 units and Bowser's 47, and a target's own size). A search then asks a roll for only what its own article changes: asked
    for every outcome, a breath of Bowser's fourteen puffs was 22 branches fourteen deep."""
    id: int
    name: str
    options: int
    source: str
    patches: tuple
    outcomes: str
    lasts: str = 'flight'
    looks: tuple = ()
    stream: tuple = ()

    def ahead(self):
        return self.looks or tuple(range(1, self.options + 1))


NEEDLE = Site(1, 'needle height', 9, 'src/melee/ft/kinds/ftSeak/ftseakspecialn.c',
              (('HSD_Randi(9)', 'native_steer_index(1, 9, HSD_Randi(9))', 2),),
              'X=1..9: lowest to highest')
MISFIRE = Site(2, 'Green Missile', 2, 'src/melee/ft/kinds/ftLuigi/ftluigispecials.c',
               (('HSD_Randi(sa->x44_LUIGI_GREENMISSILE_MISFIRE_CHANCE)',
                 'native_steer_index(2, 2, HSD_Randi(sa->x44_LUIGI_GREENMISSILE_MISFIRE_CHANCE))'),),
               'X=1: misfire; X=2: none', lasts='move')
FLAME = Site(3, 'flame', 2 * ANGLES, 'src/melee/it/kinds/itkoopaflame.c',
             (('rng = HSD_Randf();\n        min = attrs->x8_min_speed;',
               'rng = native_steer_flame(0, HSD_Randf());\n        min = attrs->x8_min_speed;'),
              ('rng = HSD_Randf();\n        range = attrs->x14_max_angle',
               'rng = native_steer_flame(1, HSD_Randf());\n        range = attrs->x14_max_angle')),
             'X=1..11: slowest, shallowest to steepest; X=12..22: the same, fastest', looks=(1, 6, 11, 12, 17, 22), stream=(22, 80.0))
SAUSAGE = Site(4, 'sausage', 5, 'src/melee/ft/kinds/ftGameWatch/ftgamewatchspecialn.c',
               (('HSD_Randi(var_r28)', 'native_steer_index(4, var_r28, HSD_Randi(var_r28))'),),
               'X=k: the k-th of the arcs not among the last two thrown, flattest first')
PULL = Site(5, 'pull', 3, 'src/melee/ft/kinds/ftPeach/ftpeachspeciallw.c',
            (('HSD_Randi(da_x14) == 0', 'native_steer_pull(0, GET_FIGHTER(gobj)->input.lstick[0].x, HSD_Randi(da_x14)) == 0'),
             ('randi = HSD_Randi(odds);', 'randi = native_steer_pull(1, GET_FIGHTER(gobj)->input.lstick[0].x, HSD_Randi(odds));')),
            'control stick X at the pull: Bob-omb to 0.3, Mr. Saturn to 0.4, Beam Sword beyond', lasts='held')
PUFF = Site(6, 'blizzard puff', ANGLES, 'src/melee/it/kinds/itclimbersblizzard.c',
            (('rand = HSD_Randf();', 'rand = native_steer_angle(6, HSD_Randf());'),),
            'X=1..11: lowest to highest', looks=(1, 3, 6, 9, 11))


@dataclass(frozen=True)
class Rule:
    """A roll with one outcome taken out, asked for by nothing: `patches` as a Site's, `lines` the code's.
    `key` is what the native is told it by (--rng-rules), for a start has the rules it was captured with."""
    key: str
    name: str
    source: str
    patches: tuple
    lines: tuple


# A thrown item is destroyed as it first lands one time in four (ItCo.dat's x48, 0x44: the low digit; the high one
# is the throw that always ends it, the fourth, which stays). The draw is made and its zero passed over, `bne` to the
# item's going on made `b`, so every later draw is the one it would have been: a route stands without the code
# from any seed whose draws there are not zero. The two functions are one roll for two kinds of floor contact.
LANDING = Rule('landing', 'Thrown Items Survive Landing', 'src/melee/it/itgroundcoll.c',
               (('(HSD_Randi(*tmp & 0xF) == 0)', '(native_steer_landing(HSD_Randi(*tmp & 0xF)) == 0)', 2),),
               ('0426DE60 4800001C', '0426DEFC 4800001C'))
# A hit knocks the item from a fighter's hand as many times in 60 (PlCo.dat's x418) as it does damage: a Bob-omb's
# 25% takes what Peach has begun to pull five times in twelve, and a bomb-boost lives on keeping it. The draw is made
# and the `blt` to the drop taken out. Nothing keeps a turnip: a hit during its pull destroys it, by no roll.
HOLDING = Rule('holding', 'Held Items Survive Hits', 'src/melee/ft/fighter.c',
               (('(HSD_Randi(p_ftCommonData->x418) < arg1) ||', 'native_steer_dropped(HSD_Randi(p_ftCommonData->x418) < arg1) ||'),),
               ('0406CE9C 60000000',))
# fighter -> the rules that join its code: the fighters that hold and throw items the game rolls for.
RULES = {'peach': (LANDING, HOLDING)}
SITES = {site.id: site for site in (NEEDLE, MISFIRE, FLAME, SAUSAGE, PULL, PUFF)}

_FLAME_CODE = [
    *Hook(0x802ACDB4, 0xC07D0008, (             # the speed's draw, in f1
        *_gate(0x280C0016, 0x24), 0x280C000B,   # cmplwi r12, 11
        0x4800000D, 0x00000000, 0x3F7FFF00,     # bl over the slowest and the fastest
        0x7D6802A6, 0x41800008, 0x396B0004,     # mflr r11; blt +8; addi r11, r11, 4
        0xC02B0000)).lines(),                   # lfs f1, 0(r11)
    *Hook(0x802ACDD4, 0xC05D0010, (             # the angle's
        *_gate(0x280C0016, 0x4C), 0x280C000B, 0x41800008, 0x398CFFF5,   # past 11, less 11
        0x558C103A, 0x48000031, *_DRAW_WORDS,  # slwi r12, r12, 2; bl over the angles
        0x7D6802A6, 0x7C2B642E)).lines()]       # mflr r11; lfsx f1, r11, r12

# fighter -> (its sites, its code's name, its code)
FIGHTERS = {
    'sheik': ((NEEDLE,), 'RNG: Needle Height (C-Stick X)',
              [*Hook(0x80112DD0, 0x3C80803D, _pick(9)).lines(),      # on the ground
               *Hook(0x80112E24, 0x3C80803D, _pick(9)).lines()]),    # in the air
    'luigi': ((MISFIRE,), 'RNG: Green Missile Misfire (C-Stick X)',
              Hook(0x80142AE4, 0x2C030000, _pick(2)).lines()),
    'bowser': ((FLAME,), 'RNG: Flame Speed and Angle (C-Stick X)', _FLAME_CODE),
    'giga-bowser': ((FLAME,), 'RNG: Flame Speed and Angle (C-Stick X)', _FLAME_CODE),
    'ice-climbers': ((PUFF,), 'RNG: Blizzard Angle (C-Stick X)', Hook(0x802C2278, 0xC09E000C, (
        *_gate(0x280C000B, 0x40), 0x558C103A, 0x48000031, *_DRAW_WORDS,     # slwi r12, r12, 2; bl over the angles
        0x7D6802A6, 0x7C2B642E)).lines()),                                  # mflr r11; lfsx f1, r11, r12
    # As many outcomes as the draw has: `cmplw r12, r28`.
    'game-and-watch': ((SAUSAGE,), 'RNG: Chef Arc (C-Stick X)',
                       Hook(0x8014E5EC, 0x5464103A, (*_gate(0x7C0CE040, 8), 0x7D836378)).lines()),
    # Kept word for word: recordings made with it carry over.
    'peach': ((PULL,), 'PeachPullManipulation', [
        'C211D08C 00000006', '48000009 00000000', '7D8802A6 C03E0620', 'C00C0000 FC010040',
        '4181000C 2C030000', '48000008 7C031800', '60000000 00000000',
        'C211CF10 0000000B', '48000011 00000000', '3E99999A 3ECCCCCD', '7D8802A6 C03E0620',
        'C00C0000 FC010040', '40810030 C00C0004', 'FC010040 4181000C', '38600000 4800001C',
        'C00C0008 FC010040', '4181000C 38600003', '48000008 38600005', '80FF0018 00000000']),
}


def code_for(fighter):
    """(name, lines) of the fighter's code, as dolphin_linux's codes are."""
    if fighter not in FIGHTERS:
        raise ValueError(f'{fighter} has no steered RNG code')
    _, name, lines = FIGHTERS[fighter]
    return name, list(lines)


def rules_for(fighter, rules=None):
    """[(name, lines)] of the codes a steered origin of the fighter carries beside its own: every rule there is,
    or those of the keys `rules`."""
    return [(rule.name, list(rule.lines)) for rule in RULES.get(fighter, ()) if rules is None or rule.key in rules]


def rules_now(fighter):
    """The keys of the rules a start of the fighter is captured with today."""
    return tuple(rule.key for rule in RULES.get(fighter, ()))


def rules_in(codes):
    """The keys of the rules in a code list ({'name', 'lines'} each). A start keeps the rules it was captured with:
    one added since moves the boot seed, and played by it an older capture would be another run."""
    names = {code.get('name') for code in codes if isinstance(code, dict)}
    return tuple(dict.fromkeys(rule.key for rules in RULES.values() for rule in rules if rule.name in names))


# The game seeds its RNG from OSGetTick() during boot (gmmain, 0x8015FF9C), so
# each Dolphin build and setup boots to its own RNG, and a table played on
# another emulator would not meet the one it was verified with. An origin's seed
# is the RNG its capture held on entering gm_801B6428, which sets up the Target
# Test match once on leaving the CSS (dtm_reference: before_course_setup); the
# native engine starts from it. The seed code stores it at that function's
# epilogue (lwz r0,0x1C(r1)). Nothing in the function draws, so on the
# generated capture boot the store rewrites the value already there. An origin
# of a chosen seed is captured with the code, which there replaces the boot's.
SEED_NAME = 'Set RNG Seed'


def seed_code(seed):
    if type(seed) is not int or not 0 <= seed < 1 << 32:
        raise ValueError('invalid RNG seed')
    return {'name': SEED_NAME, 'lines': [
        'C21B65BC 00000004',
        f'3C60{seed >> 16:04X} 6063{seed & 0xFFFF:04X}',   # lis/ori r3, seed
        '3C80804D 80845F94',                                # r4 = HSD_RandSeedPtr
        '90640000 8001001C',                                # *r4 = r3; replaced instruction
        '60000000 00000000']}


def site_of(origin):
    """The site a steered origin's fighter has, or None for an origin that is not steered."""
    if not origin.rng_codes:
        return None
    from definitions import resolve_setup
    (site,), *_ = FIGHTERS[resolve_setup(origin.setup)[0].name]
    return site


def asking(origin, outcome):
    """A stand-in for a steered origin whose every pad, its neutral one too, asks for one outcome: what a survey
    presses with to see what a move does when it rolls so. (Of a C-stick site: the pull's is part of its press.)"""
    import copy
    held, site = copy.copy(origin), site_of(origin)
    held.pad = lambda *args, **kwargs: steered(origin, origin.pad(*args, **kwargs), site.id, outcome)
    held.neutral = lambda: held.pad()
    return held


def default(fighter):
    """Whether a fighter's searches and calibrations are steered unless asked otherwise: wherever there is a
    code. Every draw left unasked is the game's own, so a steered origin offers all a plain one does."""
    return fighter in FIGHTERS


def apply(source, text):
    """`source` with its draws passed through the native's steering, each patch asserted."""
    for site in (*SITES.values(), *(rule for rules in RULES.values() for rule in rules)):
        for original, replacement, *count in site.patches if site.source == source else ():
            if text.count(original) != (count[0] if count else 1):
                raise ValueError(f'{source}: steered draw changed: {original[:60]!r}')
            text = text.replace(original, replacement)
    return text


def pull_stick(outcome, down):
    """The stick's X that asks a pull for its outcome from a press with the stick `down`. The game scales a stick
    longer than 80 back to 80 and drops the fraction, so the X that lands on a value depends on the Y. The values:
    23 and 24 of 80 are the Bob-omb's whole range (22 is in the deadzone, 0.3 is 24), 25 to 32 Mr. Saturn's."""
    wanted = (23, 28, 36)[outcome - 1]
    return next(x for x in range(wanted, 81) if int(x * min(1, 80 / math.hypot(x, down))) == wanted)


def steered(origin, pad, site, outcome):
    """`pad` asking a site for its outcome (from 1), on the tick of the draw: a route.Pad."""
    import route as R
    if site == PULL.id:
        # The press is what pulls, so the stick stays down.
        down = max(-80, min(80, pad.record[5] - origin.neutral().record[5]))
        asked = origin.pad(stick=(pull_stick(outcome, down), down)).record[4:6]
        return R.Pad(pad.record[:4] + asked + pad.record[6:])
    return R.Pad(pad.record[:6] + origin.pad(cstick=(outcome, 0)).record[6:8])

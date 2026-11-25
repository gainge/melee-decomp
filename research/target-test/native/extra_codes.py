"""Registered extra gecko codes for DTM conversions.

A conversion replays a user's recording with the codes it was recorded with.
Only codes named here may join a pairing's own codes (dtm_intake.gecko_for), and
only in Lua exports verified against a claimed time in Dolphin: the native
engine models none of them, so they are never native or capture evidence
(lua-exports.md#conversions). Captures keep using gecko_for alone.
"""
from __future__ import annotations

from dtm_intake import gecko_for

# Vanilla Melee zeroes the C-stick for human players in single-player modes
# (gm_IsCurrently1PMode_inline, read in Fighter_procInput); this lets C-stick
# aerials through in Target Test.
CSTICK = ('C-Stick in 1P', ['0416B480 60000000'])

# Universal Controller Fix v0.73: controller-tolerance fixes including a more
# lenient shield drop (C2 hooks at 800C9A44 and 800998A4) and its version
# banner (802662D0). None of its hooks touch the capture runner's checked
# breakpoint words or InputSaver's hooks.
UCF = ('UCF 0.73', '''
C20C9A44 00000022 A09F03E8 2C044000 40820100 808DAEB4 C03F0620 C05F2344
EC2100B2 C044003C FC011040 4C411382 408200E0 88BF0670 2C050002 408000D4
889F221F 54840739 41A20008 480000C4 3C80804C 60841F78 88A40001 98A1FFF8
4800003C 38A5FFFF 2C050000 40800008 38A50005 3C808046 6084B108 1CA50030
7C842A14 88BF000C 1CA5000C 7C842A14 88A40002 7CA50774 4E800020 38A5FFFE
4BFFFFC5 90A1FFF4 88A1FFF8 4BFFFFB9 8081FFF4 7CA42850 7CA529D6 2C0515F9
40810050 38000001 901F2358 901F2340 889F0007 2C04000A 40A20038 80830010
8084002C 80841ECC D0040018 80A40018 3D803F80 7C056000 41820010 38A00080
98A40006 4800000C 38A0007F 98A40006 D01F002C 00000000 C20998A4 0000001E
8063002C C023063C C0050314 FC010040 408100D4 3C8042A0 9081FFF4 3C803727
9081FFF8 3C804330 9081FFE4 C0030620 38000000 FC000210 C021FFF4 EC000072
C021FFF8 EC000828 FC00001E D801FFEC 8081FFF0 38840002 6C848000 9081FFE8
C801FFE4 C8228B90 EC000828 C021FFF4 EC000824 2C000000 40820014 38000001
D001FFE0 C0030624 4BFFFFAC C021FFE0 EC210072 EC000032 EC00082A C0228954
FC000840 4C411382 4082003C 88830670 2C040003 40810030 C005002C FC000050
C0230624 FC000840 4080001C 8061001C 38630008 83E10014 38210018 7C6803A6
4E800020 7FC3F378 8083002C 00000000 C22662D0 00000018 9421FFBC BE810008
7C0802A6 90010040 38600000 38800000 3DC0803A 61CE6754 7DC903A6 4E800421
7C7F1B78 4800005D 7FC802A6 7FE3FB78 C03E0000 C05E0004 48000059 7C8802A6
3DC0803A 61CE6B98 7DC903A6 4E800421 807F005C 3C80FFFF 6084FF0E 90830006
38800001 989F0049 38800001 989F004A C03E0008 D03F0024 D03F0028 48000024
4E800021 42820000 C40F4000 3D3851EC 4E800021 55434620 76302E37 33000000
80010040 7C0803A6 BA810008 38210044 38980000 00000000
''')

# Registry order is the order codes are enabled and listed in an export.
REGISTRY = {'cstick': CSTICK, 'ucf': UCF}


def _lines(body):
    if isinstance(body, list):
        return body
    words = body.split()
    return [f'{words[i]} {words[i + 1]}' for i in range(0, len(words), 2)]


def registered(name):
    if name not in REGISTRY:
        raise ValueError(f'unregistered extra code {name!r}')
    title, body = REGISTRY[name]
    return {'name': title, 'lines': _lines(body)}


def normalize(extras):
    """Registered extra names in registry order, each once."""
    extras = list(extras)
    for name in extras:
        registered(name)
    return [name for name in REGISTRY if name in extras]


def codes_for(fighter, course, extras=()):
    """The pairing's own codes, then the chosen registered extras."""
    return gecko_for(fighter, course) + [registered(name) for name in normalize(extras)]


def extras_of(fighter, course, codes):
    """The registered extras a code list adds to the pairing's own codes; raises
    unless the list is exactly codes_for(fighter, course, those extras)."""
    base = gecko_for(fighter, course)
    if codes[:len(base)] != base:
        raise ValueError('codes do not start with the pairing codes')
    titles = {registered(name)['name']: name for name in REGISTRY}
    names = [titles.get(code.get('name')) for code in codes[len(base):]]
    if None in names or codes != codes_for(fighter, course, names):
        raise ValueError('codes are not the pairing codes plus registered extras')
    return names

#!/usr/bin/env python3
"""Key-frame streams of the engine's joint animation (sysdolphin FObj).

A course moves its platforms, targets and hazards by animating joints of its
model tree: each animated joint carries one track per channel (translation,
rotation, scale, visibility), and a track is a byte stream of packed keys
that `HSD_FObjInterpretAnim` (fobj.c) decodes as it plays. A virtual stage
that moves anything must write these streams, so this module is the codec:
`decode` reads a stream as the engine does, `encode` writes one the engine
reads back to the same keys, and `sample` says where a track is on a frame.

Stream grammar (fobj.c parseOpCode, parsePackInfo, parseFloat, parseWait):
a pack header byte holds the opcode in its low four bits and a count less
one in bits four to six, with bit seven continuing the count into further
bytes seven bits at a time; then `count` keys follow, each a value in the
track's value format (every opcode but SLP), a slope in the slope format
(SPL and SLP) and a wait (every opcode but SLP), the frames until the next
key as a little-endian seven-bit varint. A format is a fraction kind in the
top three bits (float, s16, u16, s8, u8) and, for the integer kinds, a
binary shift in the low five bits. The opcodes: CON holds the previous value
until the wait ends, LIN interpolates linearly to the key's value, SPL0 and
SPL interpolate by a Hermite spline (SPL0 with zero slopes, SPL with the
stored slope at the key), SLP sets the slope for the next spline key, KEY
jumps to the value at once.
"""
import math
import struct

FLOAT, S16, U16, S8, U8 = 0 << 5, 1 << 5, 2 << 5, 3 << 5, 4 << 5
CON, LIN, SPL0, SPL, SLP, KEY = 1, 2, 3, 4, 5, 6
OPS = (CON, LIN, SPL0, SPL, SLP, KEY)
# Track channels (HSD_A_J_*): rotation, path, translation, scale, hidden node, branch.
ROTX, ROTY, ROTZ, PATH, TRAX, TRAY, TRAZ, SCAX, SCAY, SCAZ, NODE, BRANCH = range(1, 13)
CHANNELS = {ROTX: 'rotx', ROTY: 'roty', ROTZ: 'rotz', PATH: 'path', TRAX: 'trax', TRAY: 'tray',
            TRAZ: 'traz', SCAX: 'scax', SCAY: 'scay', SCAZ: 'scaz', NODE: 'node', BRANCH: 'branch'}
MAX_LENGTH = 4096          # course.c's track descriptor bound


class Key:
    """One key: the opcode, its value (None for SLP), its slope (SPL and SLP)
    and the wait in frames until the next key (None for SLP)."""
    __slots__ = ('op', 'value', 'slope', 'wait')

    def __init__(self, op, value=None, slope=None, wait=None):
        if op not in OPS:
            raise ValueError(f'unsupported animation opcode {op}')
        if (op == SLP) != (value is None) or (op == SLP) != (wait is None):
            raise ValueError('a slope key carries a slope alone; every other key a value and a wait')
        if (op in (SPL, SLP)) != (slope is not None):
            raise ValueError('only spline and slope keys carry a slope')
        if wait is not None and not 0 <= wait <= 65535:
            raise ValueError('animation wait outside the decoder storage')
        self.op, self.value, self.slope, self.wait = op, value, slope, wait

    def __eq__(self, other):
        return isinstance(other, Key) and (self.op, self.value, self.slope, self.wait) == \
            (other.op, other.value, other.slope, other.wait)

    def __repr__(self):
        return f'Key({self.op}, {self.value}, {self.slope}, {self.wait})'

    def to_json(self):
        return [self.op, self.value, self.slope, self.wait]

    @classmethod
    def from_json(cls, row):
        return cls(*row)


def number_size(fmt):
    if fmt == FLOAT:
        return 4
    kind, shift = fmt & 0xE0, fmt & 0x1F
    if kind not in (S16, U16, S8, U8) or shift > 30:
        raise ValueError(f'unsupported animation numeric format {fmt:#x}')
    return 2 if kind in (S16, U16) else 1


def _read_number(data, at, fmt):
    size = number_size(fmt)
    if at + size > len(data):
        raise ValueError('truncated animation value')
    chunk = data[at:at + size]
    if fmt == FLOAT:
        return struct.unpack('<f', chunk)[0], at + size
    kind, shift = fmt & 0xE0, fmt & 0x1F
    code = {S16: '<h', U16: '<H', S8: '<b', U8: '<B'}[kind]
    return struct.unpack(code, chunk)[0] / (1 << shift), at + size


def _write_number(value, fmt):
    if fmt == FLOAT:
        if not math.isfinite(value):
            raise ValueError('nonfinite animation value')
        return struct.pack('<f', value)
    kind, shift = fmt & 0xE0, fmt & 0x1F
    scaled = value * (1 << shift)
    integer = int(round(scaled))
    if integer != scaled:
        raise ValueError(f'value {value} is not representable in format {fmt:#x}')
    code = {S16: '<h', U16: '<H', S8: '<b', U8: '<B'}[kind]
    return struct.pack(code, integer)


def representable(value, fmt):
    """Whether `value` survives a round trip through the format exactly."""
    try:
        _write_number(value, fmt)
    except (ValueError, struct.error):
        return False
    return True


def _read_varint(data, at):
    value, shift = 0, 0
    while True:
        if at >= len(data):
            raise ValueError('truncated animation wait')
        byte = data[at]
        at += 1
        value |= (byte & 0x7F) << shift
        shift += 7
        if not byte & 0x80:
            return value, at
        if shift > 14:
            raise ValueError('animation wait overflow')


def _write_varint(value):
    out = bytearray()
    while True:
        byte = value & 0x7F
        value >>= 7
        out.append(byte | (0x80 if value else 0))
        if not value:
            return bytes(out)


def decode(data, frac_value, frac_slope):
    """The keys of a stream, in order, exactly as the engine's decoder reads
    them (validate_stream in package.h rejects the same malformed streams)."""
    keys, at = [], 0
    while at < len(data):
        header = data[at]
        at += 1
        op, count, shift = header & 0xF, ((header >> 4) & 7) + 1, 3
        if op not in OPS:
            raise ValueError(f'unsupported animation opcode {op}')
        while header & 0x80:
            if shift > 10 or at >= len(data):
                raise ValueError('animation pack count overflow')
            header = data[at]
            at += 1
            count += (header & 0x7F) << shift
            shift += 7
        if at >= len(data):
            raise ValueError('animation pack has no operand')
        for _ in range(count):
            if at >= len(data):
                # The engine's loader stops a pack at the end of the stream.
                break
            value = slope = wait = None
            if op != SLP:
                value, at = _read_number(data, at, frac_value)
            if op in (SPL, SLP):
                slope, at = _read_number(data, at, frac_slope)
            if op != SLP and at < len(data):
                wait, at = _read_varint(data, at)
            elif op != SLP:
                wait = 0
            keys.append(Key(op, value, slope, wait))
    return keys


def encode(keys, frac_value=FLOAT, frac_slope=FLOAT):
    """A stream the engine decodes to `keys`: consecutive keys with one opcode
    share a pack, as the original data does."""
    out, i = bytearray(), 0
    while i < len(keys):
        op = keys[i].op
        j = i
        while j < len(keys) and keys[j].op == op:
            j += 1
        count = j - i
        if count > 65535:
            raise ValueError('animation pack exceeds the decoder count')
        rest = (count - 1) >> 3
        out.append(op | ((count - 1) & 7) << 4 | (0x80 if rest else 0))
        while rest:
            byte = rest & 0x7F
            rest >>= 7
            out.append(byte | (0x80 if rest else 0))
        for key in keys[i:j]:
            if op != SLP:
                out += _write_number(key.value, frac_value)
            if op in (SPL, SLP):
                out += _write_number(key.slope, frac_slope)
            if op != SLP:
                out += _write_varint(key.wait)
        i = j
    if len(out) > MAX_LENGTH:
        raise ValueError('animation stream exceeds the course track bound')
    return bytes(out)


def _hermite(p0, p1, d0, d1, t):
    """splGetHelmite over a unit segment: the cubic through p0 and p1 with end
    slopes d0 and d1 (per segment, not per frame)."""
    t2, t3 = t * t, t * t * t
    return (2 * t3 - 3 * t2 + 1) * p0 + (t3 - 2 * t2 + t) * d0 + (-2 * t3 + 3 * t2) * p1 + (t3 - t2) * d1


def segments(keys):
    """(start frame, op, p0, p1, d0, d1, frames) per segment between two valued
    keys, with the engine's carry: a key's value is the segment start, its
    opcode the interpolation towards the next key's value over the key's wait,
    its slope (SPL, or an SLP key after it) the outgoing slope, the next key's
    slope (SPL) the incoming one. The last key holds its value."""
    out, frame, prev = [], 0, None
    for key in keys:
        if key.op == SLP:
            if prev is not None:
                prev[1] = key.slope
            continue
        if prev is not None:
            value, slope, op, wait = prev
            out.append((frame, op, value, key.value, slope, key.slope if key.op == SPL else 0.0, wait))
            frame += wait
        prev = [key.value, key.slope if key.op == SPL else 0.0, key.op, key.wait]
    if prev is None:
        raise ValueError('a track needs a valued key')
    out.append((frame, prev[2], prev[0], prev[0], 0.0, 0.0, prev[3]))
    return out


def sample(keys, frame, end_frame=None):
    """The track's value on `frame` (the AObj's frame; looping past `end_frame`
    when given), by the interpolation FObjUpdateAnim applies: CON holds the
    segment's start value, LIN interpolates linearly, the spline opcodes by the
    Hermite cubic, KEY steps to the end value. The first key's value stands
    from frame zero, the last key's value afterwards."""
    if end_frame is not None and end_frame > 0 and frame > end_frame:
        frame = math.fmod(frame, end_frame)
    segs = segments(keys)
    if frame < 0:
        return segs[0][2]
    for start, op, p0, p1, d0, d1, wait in segs:
        if frame < start + wait:
            t = frame - start
            if op == CON or wait == 0:
                return p0
            if op == LIN:
                return p0 + (p1 - p0) / wait * t
            if op in (SPL0, SPL):
                return _hermite(p0, p1, d0, d1, t / wait)
            return p1
    return segs[-1][2]


def linear_track(points):
    """Keys for a track through (frame, value) points in frame order, linear
    between them, holding the first value from frame zero and the last value
    afterwards; the first point must be at frame zero."""
    if not points or points[0][0] != 0:
        raise ValueError('a linear track starts at frame zero')
    keys = []
    for i, (frame, value) in enumerate(points):
        nxt = points[i + 1][0] if i + 1 < len(points) else frame
        if nxt < frame:
            raise ValueError('track points must be in frame order')
        keys.append(Key(LIN, float(value), None, int(nxt - frame)))
    return keys


def smooth_track(points):
    """As `linear_track` with eased (zero-slope Hermite) segments."""
    return [Key(SPL0, k.value, None, k.wait) for k in linear_track(points)]

"""Small decoders shared by the reference-capture models.

Kept as a verbatim extraction of the helpers the native tests depend on.
"""
import json
import re

from capture import RT, require



def unhex(value, size=None):
    require(isinstance(value, str) and re.fullmatch(r'(?:[0-9a-fA-F]{2})*', value),
            'Invalid hexadecimal payload')
    data = bytes.fromhex(value)
    require(size is None or len(data) == size, f'Payload size: expected {size}, got {len(data)}')
    return data


def word(data, offset):
    return int.from_bytes(data[offset:offset + 4], 'big')


def pointer(value, size):
    address = int(value, 16)
    require(0x80000000 <= address and address + size <= 0x81800000 and address % 4 == 0, 'Invalid CSS pointer')
    return address


def first_difference(a, b, path=''):
    if type(a) is not type(b):
        return {'field': path, 'left': a, 'right': b}
    if isinstance(a, dict):
        if a.keys() != b.keys():
            return {'field': path, 'left_keys': sorted(a), 'right_keys': sorted(b)}
        for key in sorted(a):
            diff = first_difference(a[key], b[key], path + '.' + key)
            if diff:
                return diff
    elif isinstance(a, list):
        for i, (x, y) in enumerate(zip(a, b)):
            diff = first_difference(x, y, path + '[' + str(i) + ']')
            if diff:
                return diff
        if len(a) != len(b):
            return {'field': path + '.length', 'left': len(a), 'right': len(b)}
    elif a != b:
        return {'field': path, 'left': a, 'right': b}
    return None


def exact(left, right, label):
    difference = first_difference(left, right)
    require(difference is None, label + ': ' + json.dumps(difference, sort_keys=True))


def cut(h, off, n):
    return h[2*off:2*(off+n)]


def integer(h, off, n=4, signed=False):
    return int.from_bytes(bytes.fromhex(cut(h, off, n)), 'big', signed=signed)


def joint(n, identity):
    d = n['data']
    require(len(d) == 272, 'Joint record size')
    return dict(id=identity, flags=cut(d, 20, 4), stored_rotation_words=cut(d, 28, 16), scale=cut(d, 44, 12),
                translation=cut(d, 56, 12), stored_matrix=cut(d, 68, 48))

#!/usr/bin/env python3
"""Read only the pinned Dolphin state header and serialized Movie prefix.

Uses the system liblz4 decoder via ctypes; no emulator or file mutation.
This does not decode all emulator state or prove snapshot closure.
"""
import argparse
import ctypes
import ctypes.util
import hashlib
import json
import struct
from pathlib import Path
from audit_gdb_inputs import require


def inspect(path):
    data=path.read_bytes()
    require(len(data)>=48 and data[:6]==b'GALE01', 'Wrong/truncated state game header')
    require(struct.unpack_from('<I',data,8)[0]==0, 'Legacy state unsupported')
    cookie,version_len=struct.unpack_from('<II',data,24)
    require(cookie==0xbaadbabe+167 and 0<version_len<256, 'Unexpected state version')
    revision=data[32:32+version_len].decode('ascii')
    require(revision=='Dolphin 5.0-21460', 'Unexpected Dolphin revision')
    offset=32+version_len
    header_version,compression,payload_offset,size=struct.unpack_from('<HHIQ',data,offset)
    require(header_version==1 and compression==1 and payload_offset==0 and 50<size<256*1024*1024, 'Unexpected extended header')
    offset+=16
    compressed_len=struct.unpack_from('<i',data,offset)[0]
    offset+=4
    require(compressed_len>0 and offset+compressed_len==len(data), 'Expected one complete LZ4 block')
    library=ctypes.util.find_library('lz4')
    require(library is not None, 'System liblz4 unavailable')
    lz4=ctypes.CDLL(library)
    decompress=lz4.LZ4_decompress_safe
    decompress.argtypes=[ctypes.c_char_p,ctypes.c_void_p,ctypes.c_int,ctypes.c_int]
    decompress.restype=ctypes.c_int
    output=ctypes.create_string_buffer(size)
    require(decompress(data[offset:],output,compressed_len,size)==size, 'Incomplete LZ4 state')
    raw=output.raw
    is_wii,mem1,mem2=struct.unpack_from('<?II',raw)
    require(not is_wii and mem1==0x1800000, 'Wrong GC memory prefix')
    frame,byte,lag,count,polled,ticks=struct.unpack_from('<QQQQ?Q',raw,9)
    require(struct.unpack_from('<I',raw,50)[0]==0x42, 'Movie marker mismatch')
    return {'state_sha256':hashlib.sha256(data).hexdigest(),'state_version':167,
            'version_string':revision,'compression':'LZ4','decoder':library,
            'uncompressed_size':size,'payload_sha256':hashlib.sha256(raw).hexdigest(),
            'memory_sizes':{'mem1':mem1,'mem2':mem2},
            'movie':{'frame':frame,'byte':byte,'lag_count':lag,'input_count':count,
                     'polled':polled,'tick_count_at_last_input':ticks},
            'scope':'Pinned file header and Movie prefix only; no full-state closure claim'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('state',type=Path)
    args=parser.parse_args()
    print(json.dumps(inspect(args.state),indent=2))

if __name__=='__main__':
    main()

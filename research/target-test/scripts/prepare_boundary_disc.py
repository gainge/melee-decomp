#!/usr/bin/env python3
"""Patch a local ISO copy with the experimental DOL; preserve every FST file."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil
import struct
BASE=Path(__file__).resolve().parents[1]

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--iso',type=Path,required=True)
    p.add_argument('--experiment',choices=['boundary-r21','ring-r21','writer-r21'],default='boundary-r21')
    a=p.parse_args()
    root=BASE/'local'/a.experiment
    dest=root/'probe.iso'
    if dest.exists(): p.error('preserve existing disc evidence')
    dol=(root/'main.dol').read_bytes()
    setup=json.loads((root/'setup.json').read_text())
    assert hashlib.sha256(dol).hexdigest()==setup['dol_sha256']
    with a.iso.open('rb') as f:
        header=f.read(0x440)
        assert header[:6]==b'GALE01' and header[7]==2
        old_dol,fst,size=struct.unpack_from('>III',header,0x420)
        f.seek(fst);table=f.read(size)
        count=struct.unpack_from('>I',table,8)[0]
        assert 12*count<=size
        extents=[]
        for i in range(1,count):
            tag,off,length=struct.unpack_from('>III',table,i*12)
            if tag>>24==0: extents.append((off,off+length))
        # Move unchanged FST immediately after the larger DOL, before the first file.
        new_fst=(old_dol+len(dol)+31)&~31
        assert new_fst+size<=a.iso.stat().st_size
        assert all(old_dol+len(dol)<=start or old_dol>=end for start,end in extents)
        assert new_fst+size<=min(start for start,_ in extents), 'insufficient system-area space'
    shutil.copyfile(a.iso,dest)
    with dest.open('r+b') as f:
        f.seek(old_dol);f.write(dol)
        f.seek(new_fst);f.write(table)
        f.seek(0x424);f.write(struct.pack('>I',new_fst))
    # Verify every byte outside the three intentional edit ranges.
    edits=[(0x424,0x428),(old_dol,old_dol+len(dol)),(new_fst,new_fst+size)]
    original_hash=hashlib.sha256();patched_hash=hashlib.sha256();position=0
    with a.iso.open('rb') as original,dest.open('rb') as patched:
        while True:
            x=original.read(1024*1024);y=patched.read(len(x))
            if not x: break
            original_hash.update(x);patched_hash.update(y)
            xx=bytearray(x);yy=bytearray(y)
            for start,end in edits:
                low=max(start-position,0);high=min(end-position,len(x))
                if low<high:xx[low:high]=bytes(high-low);yy[low:high]=bytes(high-low)
            assert xx==yy,'unintended disc changes'
            position+=len(x)
    assert original_hash.hexdigest()=='0de05981a34156b9cedcef73c73d4244ac05cf6149ab3c9cfed917698819e464', 'source ISO identity mismatch'
    report={'source_iso_sha256':original_hash.hexdigest(),'probe_iso_sha256':patched_hash.hexdigest(),'dol_sha256':setup['dol_sha256'],'original_dol_offset':old_dol,'original_fst_offset':fst,'probe_fst_offset':new_fst,'fst_size':size,'file_extents_verified':len(extents),'all_bytes_outside_edit_ranges_identical':True,'edit_ranges':edits}
    (root/'disc-build.json').write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
if __name__=='__main__':main()

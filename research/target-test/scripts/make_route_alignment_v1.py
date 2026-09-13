#!/usr/bin/env python3
"""Prepare a new timing candidate from the measured107→108 one-poll stride."""
import argparse,hashlib,json
from pathlib import Path
HASH='8164467529e4244004aadc91190aae6eb4792ec67098fa6c333c6149165f4520'
REMOVED_POLL=3945

def build(data):
    if hashlib.sha256(data).hexdigest()!=HASH:raise ValueError('Pinned original route required')
    offset=256+8*REMOVED_POLL
    if data[offset:offset+8]!=bytes.fromhex('0040000080808080'):raise ValueError('Expected idle poll at measured stride')
    out=data[:offset]+data[offset+8:]+bytes.fromhex('0040000080808080')
    return out,{'schema_version':1,'status':'timing_adjustment_candidate_requires_consumed_input_validation','base_sha256':HASH,'movie_sha256':hashlib.sha256(out).hexdigest(),'removed_zero_based_poll':REMOVED_POLL,'appended_record':'0040000080808080','basis':'Repeated marker data shows tick107 consumes3944 and108 consumes3945. Removing one idle poll schedules the next source entry at108. No universal future ratio assumed.','expected_input_contract':'Original expanded command entry1 at gameplay85; exact buttons/axes must match each completed tick. Stop at first mismatch.','scope':'New candidate; preserves the accepted movie and its failed route. Does not establish collision causality or successful completion.'}

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--output',type=Path,required=True);a=p.parse_args()
    if a.output.exists() or a.output.with_suffix('.json').exists():raise ValueError('Preserve existing candidate')
    data,recipe=build(a.base.read_bytes());a.output.write_bytes(data);a.output.with_suffix('.json').write_text(json.dumps(recipe,indent=2)+'\n');print(recipe['movie_sha256'])
if __name__=='__main__':main()

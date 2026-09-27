#!/usr/bin/env python3
"""Inspect a committed item-capture prefix without accepting an unfinished route."""
import argparse
import json
from audit_gdb_inputs import BASE,digest,require
from audit_phase_items_v1 import item_point
from audit_terminal_v1 import pairs
from audit_item_lifetimes_v1 import shifted,strip_ranges
from phase_item_view_v1 import object_bindings,target


def diagnose(path):
    raw=json.loads((path/'result.json').read_text());events=json.loads((path/'rsp-events.json').read_text())
    require(raw['phase_points'],'No committed phase records')
    cutoff=raw['phase_points'][-1]['event_range'][1];prefix=events[:cutoff];stream=pairs(prefix)
    phases=[p for p in raw['phase_points'] if p['state'] is not None]
    item_points=[p for p in raw['phase_item_points'] if p['event_range'][1]<=cutoff]
    require(len(phases)==len(item_points),'Incomplete item/phase commit pairing')
    counts=[item_point(p,s,stream) for p,s in zip(item_points,phases)]
    ranges=[p['event_range'] for p in item_points];stripped=strip_ranges(prefix,ranges)
    parent=BASE/'local/gdb-r21/gameplay-phases-01';accepted=json.loads((BASE/'experiments/gameplay-phases-validation-v1.json').read_text())
    for name in ('result.json','rsp-events.json'):require(digest(parent/name)==accepted['evidence_sha256'][str((parent/name).relative_to(BASE))],'Accepted prefix control changed')
    old=json.loads((parent/'result.json').read_text());old_stream=pairs(json.loads((parent/'rsp-events.json').read_text()))
    require(pairs(stripped)==old_stream[:len(stripped)//2],'Stripped committed prefix differs from accepted phase stream')
    require(shifted(raw['phase_points'],ranges)==old['phase_points'][:len(raw['phase_points'])],'Committed old phase fields differ')
    typed=[];errors=[]
    for phase,p in zip(phases,item_points):
        # Diagnostic live references only. Do not borrow later lifetime evidence
        # from the accepted complete run to qualify this incomplete capture.
        objects=object_bindings(phase,dict(identities=[]),[])
        for item,original in zip(p['items'],phase['state']['geometry']['items']):
            try:typed.append(target(item,original,phase,objects))
            except ValueError as e:errors.append(dict(tick=phase['tick'],kind=phase['kind'],priority=phase.get('priority',-1),item=item['item_pointer'],reason=str(e)))
    return dict(status='committed_prefix_diagnostic_only_route_not_accepted',runtime_status=raw['status'],runtime_error=raw.get('error'),runtime_closed=raw.get('runtime_closed'),phase_records=len(raw['phase_points']),item_phases=len(phases),item_observations=sum(counts),event_cutoff=cutoff,unqualified_suffix_events=len(events)-cutoff,old_prefix_pairs=len(stripped)//2,old_prefix_difference=None,old_phase_fields_difference=None,typed_live_reference_items=len(typed),typed_item_errors=errors,evidence_sha256={str((path/name).relative_to(BASE)):digest(path/name) for name in ('result.json','rsp-events.json')})


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('trial');args=parser.parse_args();print(json.dumps(diagnose(BASE/'local/gdb-r21'/args.trial),indent=2))

"""Qualify observed ground actions, input edges and stops on a moving floor."""
import math
import struct
from audit_gdb_inputs import require
from gameplay_phase_view_v1 import cut,integer
from movement_route_view_v1 import state


def number(bits):
    value=struct.unpack('>f',bytes.fromhex(bits))[0]
    require(math.isfinite(value),'Nonfinite ground movement value')
    return value


def input_actions(raw,cases):
    rows=raw['samples'];out=[]
    for case in cases:
        selected=rows[case['start']-1:case['end']]
        actions=[int(r['gameplay']['fighter']['action'],16) for r in selected]
        require(all(a in (14,15,16,17,18) for a in actions),'Unexpected ground fixture action: '+case['label'])
        walking=[case['start']+i for i,a in enumerate(actions) if a in (15,16,17)]
        if 'walk' in case['label']:
            require(walking,'Missing walking action: '+case['label'])
            if case['label'].startswith('turn_'):require(18 in actions,'Missing grounded turn: '+case['label'])
        else:require(actions[-1]==14,'Missing Wait recovery: '+case['label'])
        for r in selected:
            tick=r['scene_after'];f=bytes.fromhex(r['gameplay']['control']['input']);game=bytes.fromhex(r['game'])
            require(f[:8]==game[32:40] and f[24:32]==bytes(8) and f[48:52]==bytes(4),'Ground completed fighter axes/triggers differ')
            button=int.from_bytes(game[:4],'big');previous=int(rows[tick-2]['gameplay']['control']['input'][120:128],16)
            require(f[60:64]==game[:4] and int.from_bytes(f[72:76],'big')==button&~previous and int.from_bytes(f[76:80],'big')==previous&~button,'Ground completed fighter button edges differ')
        out.append(case|dict(actions=actions,walking_ticks=walking,last_action=actions[-1]))
    return out


def view(raw,cases):
    require(len(raw['movement_points'])==len(raw['samples'])==160,'Ground movement view coverage')
    actions=input_actions(raw,cases)
    values=[state(p,r) for p,r in zip(raw['movement_points'],raw['samples'])]
    require(all(s['fighter']['ground_air']==0 for s in values[84:]),'Ground fixture became airborne')
    summaries=[]
    for case in actions:
        segment=values[case['start']-1:case['end']]
        f=[s['fighter'] for s in segment]
        velocities=[number(v['ground_velocity']) for v in f]
        if 'walk' in case['label']:
            x=int.from_bytes(bytes.fromhex(case['raw'])[2:3],'big',signed=True);sign=1 if x>0 else -1
            walking=[s for s in segment if s['fighter']['action'] in (15,16,17)]
            require(all(number(s['fighter']['ground_velocity'])*sign>=0 for s in walking),'Ground walking velocity direction differs')
            require(any(number(s['fighter']['ground_velocity'])*sign>0 for s in walking),'Ground walking velocity never became nonzero')
            require(any(abs(a)<abs(b) for a,b in zip(velocities,velocities[1:])),'Ground walking acceleration missing')
            require(number(f[-1]['facing'])==sign,'Ground walking facing differs')
            summaries.append(case|dict(kind='walk',direction=sign,ground_velocity_bits=[v['ground_velocity'] for v in f],
                first_facing=f[0]['facing'],last_facing=f[-1]['facing']))
        else:
            stable=[]
            for s in reversed(segment):
                if s['fighter']['action']==14 and number(s['fighter']['ground_velocity'])==0:stable.append(s)
                else:break
            stable.reverse();require(len(stable)>=2,'Missing stable zero-ground-velocity stop: '+case['label'])
            summaries.append(case|dict(kind='stop',stable_stop_ticks=[s['tick'] for s in stable],
                ground_velocity_bits=[v['ground_velocity'] for v in f],
                carried_world_positions=[s['fighter']['position'] for s in stable]))
    return dict(states=values,cases=summaries,limits=[
        'This fixture qualifies short ground walks, acceleration, turns and neutral stops. Run/RunBrake and platform Pass are not exercised.',
        'A stopped fighter has Wait and zero ground velocity; its world position can still change with the moving floor.',
        'All-tick movement and stored ECB/surface/joint values are partial reference records, not complete snapshot state or native physics reproduction.',
        'The action union remains raw-only in Wait/Walk/Turn. Walking parameter/callback internals and arbitrary stage topology are not reconstructed.',
        'RNG draw order, broader input/history, observer/reset and eligible-platform requirements remain open. R21 remains in progress.'])

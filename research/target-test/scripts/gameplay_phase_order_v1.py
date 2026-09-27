"""Require every phase and occupied priority, preserving skipped-dispatch evidence."""
from audit_gdb_inputs import require


def audit_order(raw):
    summaries=[];points=raw['phase_points'];consumed=0
    for tick in raw['phase_ticks']:
        group=[p for p in points if p['tick']==tick]
        require(group and points[consumed:consumed+len(group)]==group,'Interleaved phase ticks');consumed+=len(group)
        i=0;scene=False;pre=False
        def take(kind):
            nonlocal i
            require(i<len(group) and group[i]['kind']==kind,'Missing/reordered phase: '+kind)
            p=group[i];i+=1
            require(p['scene_dispatched']==scene and p['pre_gobj_dispatched']==pre,'Dispatch history metadata differs')
            row=raw['samples'][tick-1]
            require(p['counters']==(row['finish'] if kind=='completed' else row['before']) and p['route']==row['route'],'Phase counter/route differs')
            require(p['state'] is not None if kind in ('after_pad','after_scene','after_pre_gobj','completed') else True,'Missing required phase state')
            if kind in ('scene_dispatch','pre_gobj_dispatch','priority_begin'):
                require(p['state'] is None,'Unexpected dispatch/entry state')
            return p
        pad=take('after_pad')
        if i<len(group) and group[i]['kind']=='scene_dispatch':
            p=take('scene_dispatch');require(p['dispatch_pointer']==p['r24'] and p['dispatch_pointer']!='00000000','Scene dispatch pointer differs');scene=True
        after_scene=take('after_scene')
        if i<len(group) and group[i]['kind']=='pre_gobj_dispatch':
            p=take('pre_gobj_dispatch');require(p['dispatch_pointer']==p['controller'][64:72] and p['dispatch_pointer']!='00000000','Pre-GObj dispatch pointer differs');pre=True
        before=take('after_pre_gobj');sm=int(before['state']['scheduler']['init'][4:6],16);occupied=[]
        for priority in range(sm+1):
            enter=take('priority_begin');end=take('priority_end')
            require(enter['priority']==end['priority']==priority and enter['head']==end['head'],'Priority order/entry occupancy differs')
            require((end['state'] is not None)==(enter['head']!='00000000'),'Occupied priority state missing or empty priority promoted')
            if end['state'] is not None:
                occupied.append(priority)
                sch=end['state']['scheduler']
                require(sch['current_owner']=='00000000' and sch['globals'][0:8]=='00000000' and sch['globals'][16:24]=='00000000' and sch['delayed'][:8]=='00000000','Priority boundary retains current invocation/deferred mutation')
        completed=take('completed');require(i==len(group),'Unexpected phase events after completed boundary')
        require(completed['state']['gameplay']==raw['samples'][tick-1]['gameplay'],'Completed phase/gameplay differs')
        summaries.append(dict(tick=tick,scene_dispatched=scene,pre_gobj_dispatched=pre,priorities=sm+1,occupied_priorities=occupied,
                              snapshot_count=4+len(occupied),targets_after_pad=pad['state']['gameplay']['targets'],targets_after_scene=after_scene['state']['gameplay']['targets'],targets_completed=completed['state']['gameplay']['targets']))
    require(consumed==len(points),'Unplanned phase ticks')
    return summaries

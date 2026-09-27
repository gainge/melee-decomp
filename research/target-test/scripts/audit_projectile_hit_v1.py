#!/usr/bin/env python3
"""Audit every projectile addition and recover the complete accepted control."""
import argparse
import difflib
import hashlib
import json
import struct
from audit_gdb_inputs import BASE, digest, require
from audit_gameplay_phases_v1 import Cursor, addr
from audit_item_lifetimes_v1 import live_subject, point_packets, strip_ranges, shifted
from audit_partmaps_v1 import COMMON
from audit_phase_items_v1 import exact
from audit_stable_host_v1 import audit_host
from audit_null_audio_v1 import validate_audio_log
from audit_terminal_v1 import pairs
from projectile_hit_binary_v1 import binary as caller_binary
from project_reference_v1 import pinned_source

SITES = {
    '80269c5c': ('wrapper_entry','7c0802a6','80269c60','90010004'),
    '80269c74': ('wrapper_after_reset','7fe3fb78','80269c78','48006771'),
    '80269c8c': ('wrapper_after_resolution','80010024','80269c90','83e1001c'),
    '8026f9ac': ('damage_log','7c0802a6','8026f9f0','4800002c'),
}
LIFE = ['80267af0','8026a8ec','8026ae48','80390314']
REGS = ['3','4','5','6','7','16','17','1b','1f','43']
EXTRA = {'projectile_points','projectile_boundaries','projectile_lifecycle_points','projectile_control_ranges','projectile_window'}
FIELDS = (*COMMON, 'partmap_points')


def runner_delta():
    parent=BASE/'scripts/run_gdb_partmaps_v1.ps1';runner=BASE/'scripts/run_gdb_projectile_hit_v1.ps1'
    accepted=json.loads((BASE/'experiments/partmaps-validation-v1.json').read_text())
    require(digest(parent)==accepted['evidence_sha256'][str(parent.relative_to(BASE))],'Frozen parent runner changed')
    a=parent.read_text().splitlines();b=runner.read_text().splitlines()
    changes=[x for x in difflib.SequenceMatcher(None,a,b,autojunk=False).get_opcodes() if x[0]!='equal']
    require([(tag,i,j) for tag,i,j,k,l in changes]==[('replace',0,1),('replace',95,96),('insert',223,223),('insert',363,363),('insert',745,745)],'Unexpected changes to parent runner')
    require(b[0]==a[0].replace("'partmaps-01'","'projectile-hit-01'").replace('[ValidateRange(30,900)][int]$MaxSeconds = 600','[ValidateRange(30,1800)][int]$MaxSeconds = 1200'),'Unexpected projectile parameters')
    require(b[changes[1][3]]=="$result.runner_version='projectile-hit-v1'",'Projectile runner version')
    return dict(parent_sha256=digest(parent),runner_sha256=digest(runner),changed_regions=changes,scope='Only parameter/version/added observer regions differ; all existing parent functions and route logic remain byte-for-line identical.')


def binary():
    result = caller_binary()
    data = (BASE.parents[1]/'orig/GALE01/sys/main.dol').read_bytes()
    sections = list(zip(struct.unpack('>18I',data[:72]),struct.unpack('>18I',data[72:144]),struct.unpack('>18I',data[144:216])))
    def word(a):
        o,b,n = next(s for s in sections if s[1] <= a < s[1]+s[2])
        return data[o+a-b:o+a-b+4].hex()
    for pc,(_,instruction,resume,rword) in SITES.items():
        require(word(int(pc,16)) == instruction and word(int(resume,16)) == rword, 'Projectile hook instruction differs')
    result['runner_delta']=runner_delta()
    result['pinned_source_sha256']={p:hashlib.sha256(pinned_source(p)).hexdigest() for p in ['src/melee/it/item.c','src/melee/it/itcoll.c','src/melee/it/types.h','src/melee/lb/types.h','src/sysdolphin/baselib/gobjuserdata.c','src/sysdolphin/baselib/gobjplink.c','src/sysdolphin/baselib/jobj.h']}
    return result, word


def item(c, s, from_data=None):
    require(set(s)=={'gobj_pointer','item_pointer','gobj','item_header','data','root_pointer','root_data','hit_joints'}, 'Projectile Item inventory')
    if from_data is not None:
        require(s['item_pointer']==from_data,'Projectile userdata association')
        c.mem(addr(from_data,4044)+4,4,s['gobj_pointer'])
    live_subject({k:s[k] for k in ('gobj_pointer','item_pointer','gobj','item_header')})
    c.mem(s['gobj_pointer'],56,s['gobj']);c.mem(s['item_pointer'],32,s['item_header'])
    c.block(addr(s['item_pointer'],4044),4044,s['data'])
    require(s['data'][:64]==s['item_header'],'Projectile header overlap')
    require(s['root_pointer']==s['gobj'][80:88],'Projectile root association')
    c.mem(addr(s['root_pointer'],136),136,s['root_data'])
    expected=[]
    for i in range(4):
        off=0x5d4+0x13c*i;state=int(s['data'][2*off:2*off+8],16);jp=s['data'][2*(off+72):2*(off+76)]
        if state and jp!='00000000':expected.append((i,jp))
    require([(j['index'],j['pointer']) for j in s['hit_joints']]==expected,'Projectile active joint coverage')
    for j in s['hit_joints']:
        require(set(j)=={'index','pointer','data'},'Projectile joint inventory');c.mem(addr(j['pointer'],136),136,j['data'])
        if j['pointer']==s['root_pointer']:exact(j['data'],s['root_data'],'Projectile root/active joint overlap')


def gameplay(c,g):
    require(set(g)==set('player stage targets match entity_address gobj_pointer gobj fighter_pointer fighter_header fighter control'.split()),'Projectile gameplay inventory')
    require(set(g['fighter'])==set('kind action position velocity animation controller'.split()) and set(g['control'])=={'flags','input','input_callback'},'Projectile fighter field inventory')
    fp=addr(g['fighter_pointer'],9196)
    for a,n,k in [('80453080',16,'player'),('8049e750',4,'stage'),('8049ed9a',4,'targets'),('8046b6a0',48,'match')]:c.mem(a,n,g[k])
    require(g['entity_address']==format(2152018224+4*int(g['player'][24:26],16),'x'),'Projectile primary slot')
    c.mem(g['entity_address'],4,g['gobj_pointer']);c.mem(g['gobj_pointer'],56,g['gobj']);c.mem(fp,16,g['fighter_header'])
    require(g['fighter_header'][:8]==g['gobj_pointer'] and g['gobj'][88:96]==g['fighter_pointer'] and g['fighter_header'][8:16]=='00000017','Projectile fighter backlink/kind')
    require(int(g['player'][24:26],16)<=1 and g['player'][:16]=='0000000200000018' and g['stage']=='00000038' and g['gobj'][:4]=='0004' and g['gobj'][14:16]=='04','Projectile Pichu/course/classifier')
    require(g['fighter']['kind']==g['fighter_header'][8:16] and g['fighter']['controller']==g['fighter_header'][24:26]=='00','Projectile derived fighter metadata')
    for off,n,k in [(16,4,'action'),(176,12,'position'),(128,12,'velocity'),(2196,4,'animation'),(1562,1,'controller')]:c.mem(fp+off,n,g['fighter'][k])
    for off,n,k in [(8728,16,'flags'),(1568,80,'input'),(8604,4,'input_callback')]:c.mem(fp+off,n,g['control'][k])


def hook(p,stream):
    keys='index kind pc registers counters log_count log_table invocation subject retired attacker victim fighter after_log_count after_log_table after_attacker after_victim after_counters event_range'.split()
    require(set(p)==set(keys) and set(p['registers'])==set(REGS),'Projectile hook inventory')
    pc=p['pc'];require(pc in SITES,'Unknown projectile hook');kind,word,resume,rword=SITES[pc]
    require(p['kind']==kind,'Projectile hook kind');c=Cursor(stream,*p['event_range']);c.expect('c');c.expect('p40',pc);c.check(pc,word)
    regs=p['registers']
    for r in REGS:c.expect('p'+r,regs[r])
    for a,n,k in [('80479d58',12,'counters'),('804d6d18',4,'log_count'),('804a0e70',240,'log_table')]:c.mem(a,n,p[k])
    if kind!='damage_log':
        require(all(p[k] is None for k in ('attacker','victim','fighter','after_log_count','after_log_table','after_attacker','after_victim')),'Unexpected wrapper log payload')
        if not p['retired']:
            item(c,p['subject']);require(p['subject']['gobj_pointer']==regs['3' if kind=='wrapper_entry' else '1f'],'Wrapper Item register')
        else:require(kind!='wrapper_entry' and p['subject'] is None,'Retired wrapper payload')
        if kind=='wrapper_after_reset':require(p['log_count']=='00000000','Wrapper reset count')
    else:
        require(p['subject'] is None and p['retired'] is False,'Unexpected damage-log subject')
        typ=int(regs['3'],16);require(typ in (1,2) and regs['43']=={1:'802705e8',2:'80270bf4'}[typ],'Damage-log caller/type')
        gameplay(c,p['fighter'])
        if typ==2:item(c,p['attacker'],regs['4'])
        else:
            require(set(p['attacker'])=={'fighter_pointer','data'} and p['attacker']['fighter_pointer']==regs['4']==p['fighter']['fighter_pointer'],'Fighter attacker binding')
            c.block(addr(regs['4'],9196),9196,p['attacker']['data'])
        item(c,p['victim'],regs['6'])
    c.expect('Z0,'+resume+',4','ok');c.expect('z0,'+pc+',4','ok');c.expect('c');c.check(resume,rword)
    c.mem('80479d58',12,p['after_counters']);require(p['counters']==p['after_counters'],'Projectile hook crossed tick')
    if kind=='damage_log':
        c.mem('804d6d18',4,p['after_log_count']);c.mem('804a0e70',240,p['after_log_table'])
        count=int(p['log_count'],16);require(0<=count<15 and int(p['after_log_count'],16)==count+1,'Damage-log append count')
        expected=p['log_table'][:32*count]+''.join(regs[k] for k in ('3','4','5','7'))+p['log_table'][32*(count+1):]
        exact(p['after_log_table'],expected,'Damage-log append write set')
        if typ==2:item(c,p['after_attacker'],regs['4'])
        else:c.block(addr(regs['4'],9196),9196,p['after_attacker']['data'])
        item(c,p['after_victim'],regs['6'])
        exact(p['attacker'],p['after_attacker'],'Appender altered attacker');exact(p['victim'],p['after_victim'],'Appender altered victim')
    c.expect('z0,'+resume+',4','ok');c.expect('Z0,'+pc+',4','ok');c.done()


def normalize(raw,events):
    require(raw['projectile_window']==[148,150],'Projectile observation window')
    stream=pairs(events);ranges=[]
    require([p['tick'] for p in raw['projectile_boundaries']]==[148,149,150],'Missing projectile boundary')
    for p in raw['projectile_boundaries']:
        require(set(p)=={'tick','counters','next_serial','items','event_range'},'Projectile boundary inventory')
        c=Cursor(stream,*p['event_range']);c.mem('80479d58',12,p['counters']);c.mem('804d6d10',4,p['next_serial'])
        row=raw['samples'][p['tick']-1];require(p['counters']==row['finish'],'Projectile completed boundary')
        geo=next(x for x in raw['geometry_points'] if x['tick']==p['tick'])
        require(len(p['items'])==len(geo['items']),'Projectile boundary Item coverage')
        for s,old in zip(p['items'],geo['items']):
            item(c,s);require(s['gobj_pointer']==old['gobj_pointer'] and s['item_pointer']==old['item_pointer'] and s['gobj']==old['gobj'] and s['data'][:176]==old['item_header'],'Projectile old boundary overlap')
            if old['item_header'][32:40]=='000000d1':require(s['data'][5520:5800]==old['hurt_capsules'] and s['data'][7080:7088]==old['target_joint'],'Projectile old target hurt/attachment overlap')
        c.done();ranges.append(p['event_range'])
    for i,p in enumerate(raw['projectile_points']):
        require(p['index']==i,'Projectile point index');hook(p,stream);ranges.append(p['event_range'])
    contract=json.loads((BASE/'experiments/item-lifetimes-contract-v1.json').read_text());_,dol_word=binary()
    sites={pc:contract['sites'][pc] for pc in LIFE}
    for i,p in enumerate(raw['projectile_lifecycle_points']):
        require(p['index']==i,'Projectile lifecycle index');point_packets(p,stream,sites,'00000000',dol_word);ranges.append(p['event_range'])
    require([p['enabled'] for p in raw['projectile_control_ranges']]==[True,False],'Projectile arm/disarm coverage')
    for p in raw['projectile_control_ranges']:
        require(set(p)=={'enabled','event_range'},'Projectile arm inventory');c=Cursor(stream,*p['event_range'])
        for pc in [*SITES,*LIFE]:c.expect(('Z0,' if p['enabled'] else 'z0,')+pc+',4','ok')
        c.done();ranges.append(p['event_range'])
    ranges.sort();require(all(a[1]<=b[0] for a,b in zip(ranges,ranges[1:])),'Overlapping projectile additions')
    return strip_ranges(events,ranges),shifted({k:raw[k] for k in FIELDS},ranges),dict(added_pairs=sum((b-a)//2 for a,b in ranges),hooks=len(raw['projectile_points']),lifecycles=len(raw['projectile_lifecycle_points']))


def audit(path):
    raw=json.loads((path/'result.json').read_text());events=json.loads((path/'rsp-events.json').read_text())
    require(raw['status']=='route_terminal_export_observed' and raw['runner_version']=='projectile-hit-v1','Incomplete projectile route')
    require(digest(path/'executed-runner.ps1')==raw['script_sha256']==digest(BASE/'scripts/run_gdb_projectile_hit_v1.ps1'),'Executed projectile runner differs')
    host=audit_host(path,raw);validate_audio_log((path/'User/Logs/dolphin.log').read_text())
    parent=BASE/'local/gdb-r21/partmaps-01';report=json.loads((BASE/'experiments/partmaps-validation-v1.json').read_text())
    for name in ('result.json','rsp-events.json'):require(digest(parent/name)==report['evidence_sha256'][str((parent/name).relative_to(BASE))],'Accepted projectile control changed')
    old=json.loads((parent/'result.json').read_text());require(set(raw)==set(old)|EXTRA,'Projectile root inventory')
    for key in ('cpu_core','cpu_thread','fixed_rtc','connected_requested','advance_mode','stable_executable','movie_sha256','recipe_sha256','alignment_recipe_sha256','binding_control_sha256','audio_backend_requested'):
        require(raw[key]==old[key],'Projectile fixture changed: '+key)
    for name in ('Dolphin.ini','Logger.ini','GCPadNew.ini'):
        exact((path/'initial-config'/name).read_text().replace(path.name,'TRIAL'),(parent/'initial-config'/name).read_text().replace(parent.name,'TRIAL'),'Projectile config differs')
    for name,key in [('input.dtm','movie_sha256'),('route-recipe.json','recipe_sha256'),('alignment-recipe.json','alignment_recipe_sha256')]:require(digest(path/name)==raw[key],'Archived projectile fixture differs: '+name)
    stripped,fields,summary=normalize(raw,events)
    exact(pairs(stripped),pairs(json.loads((parent/'rsp-events.json').read_text())),'Complete projectile control packets differ')
    exact(fields,{k:old[k] for k in FIELDS},'Complete projectile control fields differ')
    return raw,dict(status='projectile_packet_and_complete_control_pass',observer=summary,binary=binary()[0],host=host)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('trial');args=parser.parse_args()
    _,summary=audit(BASE/'local/gdb-r21'/args.trial);print(json.dumps(summary,indent=2))

#!/usr/bin/env python3
"""Bind phase state to every read and recover the exact accepted full-route stream."""
import argparse
import hashlib
import json
import struct
from audit_gdb_inputs import BASE,digest,require
from audit_terminal_v1 import pairs
from audit_item_lifetimes_v1 import shifted,strip_ranges
from audit_partmaps_v1 import COMMON
from audit_stable_host_v1 import audit_host
from audit_null_audio_v1 import validate_audio_log
from partmaps_asset_v1 import load_asset
from partmaps_model_v1 import check_point
from project_reference_v1 import pinned_source
from gameplay_phase_order_v1 import audit_order
from gameplay_phase_view_v1 import view

TICKS=[84,155,156,157]
SITES={
 '801a4e80':('scene_dispatch','7d8803a6','801a4e84','4e800021'),
 '801a4f98':('pre_gobj_dispatch','7d8803a6','801a4f9c','4e800021'),
 '801a4e88':('after_scene','887e0020','801a4e8c','881e0021'),
 '801a4fa0':('after_pre_gobj','481ebd5d','80390cfc','7c0802a6'),
 '80390d70':('priority_begin','938dc194','80390d74','806dc1a0'),
 '80390e90':('priority_end','3bbd0004','80390e94','3b9c0001')}
RANGES={'core':(0,272),'input_timers':(1560,116),'collision':(1776,416),'animation':(2196,28),
        'hurt':(4508,1144),'damage_jumps':(6184,348),'callbacks':(8604,80),'flags':(8728,68)}


def binary():
 data=(BASE.parents[1]/'orig/GALE01/sys/main.dol').read_bytes()
 require(hashlib.sha1(data).hexdigest()=='08e0bf20134dfcb260699671004527b2d6bb1a45','Original DOL differs')
 sections=list(zip(struct.unpack('>18I',data[:72]),struct.unpack('>18I',data[72:144]),struct.unpack('>18I',data[144:216])))
 for pc,(_,word,resume,rword) in SITES.items():
  for addr,expected in [(pc,word),(resume,rword)]:
   a=int(addr,16);o,b,n=next(s for s in sections if s[1]<=a<s[1]+s[2]);require(data[o+a-b:o+a-b+4].hex()==expected,'Phase instruction differs: '+addr)
 return dict(source_commit='800752fd81d8d6765fc2dc48584e3ded7f353289',original_dol_sha1=hashlib.sha1(data).hexdigest(),sites=SITES,
             pinned_source_sha256={p:hashlib.sha256(pinned_source(p)).hexdigest() for p in ['src/melee/gm/gmscene.c','src/sysdolphin/baselib/gobj.c','src/sysdolphin/baselib/gobj.h','src/melee/ft/types.h','src/melee/it/types.h','src/melee/lb/types.h','src/melee/lb/forward.h','src/sysdolphin/baselib/jobj.h']})


def addr(value,size):
 a=int(value,16) if isinstance(value,str) else value
 require(a%4==0 and 0x80000000<=a<a+size<=0x81800000,'Phase pointer bounds')
 return a

class Cursor:
 def __init__(self,stream,lo,hi):
  require(lo%2==hi%2==0 and 0<=lo<=hi<=2*len(stream),'Phase packet range')
  self.stream=stream;self.i=lo//2;self.end=hi//2
 def expect(self,q,v=None):
  require(self.i<self.end,'Missing phase packet');actual=self.stream[self.i];self.i+=1
  require(actual[0]==q and (v is None or actual[1]==v.lower()),f'Phase packet/payload differs at pair{self.i-1}: {q}')
  return actual[1]
 def mem(self,a,n,v):
  require(len(bytes.fromhex(v))==n,'Phase payload length');self.expect('m'+(a if isinstance(a,str) else format(a,'x'))+','+format(n,'x'),v)
 def block(self,a,n,v):
  require(len(bytes.fromhex(v))==n,'Phase block length')
  for off in range(0,n,1024):self.mem(a+off,min(1024,n-off),v[2*off:2*min(n,off+1024)])
 def check(self,pc,word):self.expect('p40',pc);self.mem(pc,4,word)
 def ranged(self,p,fn):
  require(p['event_range'][0]==2*self.i,'Nested phase start differs');fn();require(p['event_range'][1]==2*self.i,'Nested phase end differs')
 def done(self):require(self.i==self.end,'Unclaimed phase packets')


def state(c,s,tick):
 require(set(s)=={'gameplay','geometry','joints','partmaps','scheduler','fighter_ranges','joint_data','stage_joints'},'Phase state field inventory')
 g=s['gameplay'];fp=addr(g['fighter_pointer'],9196)
 for a,n,key in [('80453080',16,'player'),('8049e750',4,'stage'),('8049ed9a',4,'targets'),('8046b6a0',48,'match')]:c.mem(a,n,g[key])
 c.mem(g['entity_address'],4,g['gobj_pointer']);c.mem(g['gobj_pointer'],56,g['gobj']);c.mem(g['fighter_pointer'],16,g['fighter_header'])
 transformed=int(g['player'][24:26],16)
 require(transformed<=1 and g['entity_address']==format(2152018224+4*transformed,'x'),'Phase player/entity slot differs')
 require(g['gobj'][:4]=='0004' and g['gobj'][14:16]=='04' and g['fighter_header'][24:26]=='00','Phase primary fighter classifier/player differs')
 require(g['fighter_header'][:8]==g['gobj_pointer'] and g['gobj'][88:96]==g['fighter_pointer'] and g['fighter_header'][8:16]=='00000017','Primary fighter identity')
 require(g['fighter']['kind']==g['fighter_header'][8:16] and g['fighter']['controller']=='00' and g['player'][:16]=='0000000200000018' and g['stage']=='00000038','Phase fighter/course metadata')
 for off,n,key in [(16,4,'action'),(176,12,'position'),(128,12,'velocity'),(2196,4,'animation'),(1562,1,'controller')]:c.mem(fp+off,n,g['fighter'][key])
 for off,n,key in [(8728,16,'flags'),(1568,80,'input'),(8604,4,'input_callback')]:c.mem(fp+off,n,g['control'][key])
 geo=s['geometry'];j=s['joints'];m=s['partmaps'];sch=s['scheduler']
 require(all(p['tick']==tick for p in (geo,j,m,sch)),'Nested phase tick')
 require(all(p['fighter_pointer']==g['fighter_pointer'] for p in (geo,j,m)) and j['root_pointer']==g['gobj'][80:88],'Phase nested fighter/root identity')
 def geometry():
  c.mem('804d782c',4,geo['list_table_pointer']);c.mem(addr(geo['list_table_pointer'],40)+36,4,geo['list_head_pointer']);c.mem('8049ec64',84,geo['stage_target_slots'])
  current=geo['list_head_pointer'];seen=set()
  for item in geo['items']:
   require(item['gobj_pointer']==current and current not in seen,'Phase item order/cycle');seen.add(current)
   c.mem(current,56,item['gobj']);ip=addr(item['item_pointer'],4044);c.mem(ip,88,item['item_header'])
   require(item['gobj'][88:96]==item['item_pointer'] and item['item_header'][8:16]==current,'Phase item backlink')
   if item['item_header'][32:40]=='000000d1':c.mem(ip+3540,4,item['target_joint']);c.mem(ip+2760,140,item['hurt_capsules'])
   current=item['gobj'][16:24]
  require(current=='00000000','Truncated phase item list')
  for off,n,key in [(2324,1248,'fighter_hit_capsules'),(44,8,'fighter_facing'),(224,4,'fighter_ground_air')]:c.mem(fp+off,n,geo[key])
 c.ranged(geo,geometry)
 def joints():
  c.mem('804d6544',4,j['table_pointer']);c.mem(addr(j['table_pointer'],128)+92,4,j['kind_table_pointer']);c.mem(j['kind_table_pointer'],12,j['descriptor']);c.mem(fp+1512,4,j['parts_pointer'])
  require(j['parts_count']==46 and int(j['descriptor'][16:24],16)==46,'Phase part count');c.mem(j['parts_pointer'],16*46,j['parts'])
  require(len(j['nodes'])==46,'Incomplete phase joints')
  for i,n in enumerate(j['nodes']):
   require(n['part_index']==i and n['pointer']==j['parts'][32*i:32*i+8],'Phase part/joint identity');c.mem(addr(n['pointer'],136)+8,16,n['links_flags'])
 c.ranged(j,joints)
 def maps():
  check_point(m,j,load_asset());c.mem(fp+2220,4,m['anim_root_pointer']);c.mem(m['joint_to_part_pointer'],46,m['joint_to_part']);c.mem(m['part_to_joint_pointer'],54,m['part_to_joint_prefix'])
  for n in m['nodes']:c.mem(addr(n['pointer'],136)+8,16,n['links_flags'])
 c.ranged(m,maps)
 def scheduler():
  c.mem('804ce380',12,sch['init']);pm=int(sch['init'][:2],16);sm=int(sch['init'][4:6],16);require(pm<=63 and sm<=31,'Phase scheduler dimensions')
  require(sch['mask_pointer']==sch['init'][16:24],'Phase scheduler mask pointer differs')
  c.mem(sch['mask_pointer'],8,sch['mask']);c.mem('804d782c',4,sch['plink_heads_pointer']);c.mem('804d7828',4,sch['plink_tails_pointer']);c.mem(sch['plink_heads_pointer'],4*(pm+1),sch['plink_heads']);c.mem(sch['plink_tails_pointer'],4*(pm+1),sch['plink_tails'])
  owners=set();objects=iter(sch['objects'])
  for link in range(pm+1):
   current=sch['plink_heads'][8*link:8*link+8];previous='00000000';ordinal=0
   while current!='00000000':
    o=next(objects,None);require(o is not None and o['pointer']==current and current not in owners,'Phase owner traversal');owners.add(current);c.mem(current,56,o['data'])
    require(o['plink']==link and o['ordinal']==ordinal and o['data'][4:6]==format(link,'02x') and o['data'][24:32]==previous,'Phase owner order');previous=current;current=o['data'][16:24];ordinal+=1
   require(sch['plink_tails'][8*link:8*link+8]==previous,'Phase owner tail')
  require(next(objects,None) is None,'Extra phase owner')
  c.mem('804d7830',24,sch['globals']);c.mem('804d781c',4,sch['current_owner']);c.mem('804ce3e4',16,sch['delayed']);c.mem(sch['queue_heads_pointer'],4*(sm+1),sch['queue_heads']);c.block(addr(sch['queue_index_pointer'],4*(sm+1)*(pm+1)),4*(sm+1)*(pm+1),sch['queue_index'])
  require(sch['queue_heads_pointer']==sch['globals'][32:40] and sch['queue_index_pointer']==sch['globals'][40:48],'Phase scheduler table identity')
  procs=iter(sch['procs']);seen=set()
  for priority in range(sm+1):
   current=sch['queue_heads'][8*priority:8*priority+8];previous='00000000';ordinal=0
   while current!='00000000':
    p=next(procs,None);require(p is not None and p['pointer']==current and current not in seen,'Phase process traversal');seen.add(current);c.mem(current,24,p['data'])
    require(p['slink']==priority and p['ordinal']==ordinal and p['data'][24:26]==format(priority,'02x') and p['data'][16:24]==previous and p['data'][32:40] in owners,'Phase process links/owner')
    previous=current;current=p['data'][8:16];ordinal+=1
  require(next(procs,None) is None,'Extra phase process')
 c.ranged(sch,scheduler)
 require(set(s['fighter_ranges'])==set(RANGES),'Phase fighter range inventory')
 for key,(off,n) in RANGES.items():c.block(fp+off,n,s['fighter_ranges'][key])
 require(len(s['joint_data'])==46,'Full phase joint count')
 for n,base in zip(s['joint_data'],j['nodes']):
  require(n['part_index']==base['part_index'] and n['pointer']==base['pointer'] and n['data'][16:48]==base['links_flags'],'Full joint identity/links');c.mem(n['pointer'],136,n['data'])
 slots=geo['stage_target_slots'];expected=[(199+i,slots[8*i:8*i+8]) for i in range(21) if slots[8*i:8*i+8]!='00000000']
 require([(n['slot'],n['pointer']) for n in s['stage_joints']]==expected,'Phase stage slot/joint coverage')
 for n in s['stage_joints']:c.mem(n['pointer'],136,n['data'])
 require(s['fighter_ranges']['core'][:32]==g['fighter_header'] and s['fighter_ranges']['core'][32:40]==g['fighter']['action'],'Phase core identity/action')
 require(s['fighter_ranges']['core'][352:376]==g['fighter']['position'] and s['fighter_ranges']['core'][256:280]==g['fighter']['velocity'],'Phase core motion overlap')
 require(s['fighter_ranges']['callbacks'][:8]==g['control']['input_callback'] and s['fighter_ranges']['animation'][:8]==g['fighter']['animation'],'Phase callback/animation overlap')
 require(s['fighter_ranges']['input_timers'][16:176]==g['control']['input'],'Phase input overlap')
 require(s['fighter_ranges']['flags'][:32]==g['control']['flags'],'Phase flag overlap')
 return dict(targets=int(g['targets'][4:],16),action=int(g['fighter']['action'],16),fighter=fp,
             item_count=len(geo['items']),owners=len(sch['objects']),processes=len(sch['procs']),joints=len(s['joint_data']),stage_joints=len(s['stage_joints']))


def point(p,stream):
 c=Cursor(stream,*p['event_range']);manual=p['kind'] in ('after_pad','completed')
 if manual:require(p['pc']==('801a4dec' if p['kind']=='after_pad' else '801a4ff0'),'Manual phase PC differs')
 if not manual:c.expect('c');c.expect('p40',p['pc']);c.check(p['pc'],SITES[p['pc']][1])
 for a,n,key in [('80479d58',12,'counters'),('80479d30',6,'route')]:c.mem(a,n,p[key])
 rng=c.expect('m804d5f94,4');c.mem(rng,4,p['rng'])
 for a,n,key in [('8049e74c',4,'stage_flags'),('80453108',8,'stock_stats'),('80479d68',60,'controller')]:c.mem(a,n,p[key])
 c.expect('p18',p['r24'])
 if not manual:
  require(p['kind']==SITES[p['pc']][0],'Wrong phase kind')
  if p['kind'] in ('scene_dispatch','pre_gobj_dispatch'):c.expect('pc',p['dispatch_pointer'])
  elif p['kind']=='priority_begin':
   c.expect('p1c',format(p['priority'],'08x'));c.mem('804ce380',12,p['init']);c.mem('804d7840',4,p['table']);c.mem(addr(p['table'],4*(int(p['init'][4:6],16)+1))+4*p['priority'],4,p['head'])
  elif p['kind']=='priority_end':c.expect('p1c',format(p['priority'],'08x'))
 summary=state(c,p['state'],p['tick']) if p['state'] is not None else None
 if not manual:
  resume,rword=SITES[p['pc']][2:];c.expect('Z0,'+resume+',4','ok');c.expect('z0,'+p['pc']+',4','ok');c.expect('c');c.check(resume,rword);c.mem('80479d58',12,p['after_counters']);require(p['after_counters']==p['counters'],'Phase instruction crossed counter');c.expect('z0,'+resume+',4','ok');c.expect('Z0,'+p['pc']+',4','ok')
 c.done();return summary


def audit(path):
 raw=json.loads((path/'result.json').read_text());events=json.loads((path/'rsp-events.json').read_text());stream=pairs(events)
 require(raw['runner_version'] in ('gameplay-phases-v1','gameplay-phases-v2') and raw['status']=='route_terminal_export_observed','Incomplete gameplay phase route');require(raw['phase_ticks']==TICKS,'Wrong phase window')
 runner='run_gdb_'+raw['runner_version'].replace('-','_')+'.ps1'
 require(digest(path/'executed-runner.ps1')==digest(BASE/'scripts'/runner),'Executed phase runner differs');host=audit_host(path,raw);validate_audio_log((path/'User/Logs/dolphin.log').read_text())
 oldpath=BASE/'local/gdb-r21/partmaps-01';old=json.loads((oldpath/'result.json').read_text());accepted=json.loads((BASE/'experiments/partmaps-validation-v1.json').read_text())
 require(set(raw)==set(old)|{'phase_points','phase_control_ranges','phase_ticks'},'Phase root field inventory differs')
 for name in ('result.json','rsp-events.json'):require(digest(oldpath/name)==accepted['evidence_sha256'][str((oldpath/name).relative_to(BASE))],'Accepted part-map control changed')
 for key in ('cpu_core','cpu_thread','fixed_rtc','connected_requested','advance_mode','stable_executable','movie_sha256','recipe_sha256','alignment_recipe_sha256','binding_control_sha256','audio_backend_requested'):require(raw[key]==old[key],'Phase fixture differs: '+key)
 for name in ('Dolphin.ini','Logger.ini','GCPadNew.ini'):require((path/'initial-config'/name).read_text().replace(path.name,'TRIAL')==(oldpath/'initial-config'/name).read_text().replace(oldpath.name,'TRIAL'),'Initial phase config differs')
 for name,key in [('input.dtm','movie_sha256'),('route-recipe.json','recipe_sha256'),('alignment-recipe.json','alignment_recipe_sha256')]:require(digest(path/name)==raw[key],'Phase fixture file differs')
 ranges=[]
 for p in raw['phase_control_ranges']:
  lo,hi=p['event_range'];require(stream[lo//2:hi//2]==[((('Z' if p['enabled'] else 'z')+'0,'+pc+',4'),'ok') for pc in SITES],'Phase control packet mismatch');ranges.append([lo,hi])
 require([(p['tick'],p['enabled']) for p in raw['phase_control_ranges']]==[(t,v) for t in TICKS for v in (True,False)],'Phase arm coverage')
 summaries=[]
 for p in raw['phase_points']:summaries.append(point(p,stream));ranges.append(p['event_range'])
 require(all(a['event_range'][1]<=b['event_range'][0] for a,b in zip(raw['phase_points'],raw['phase_points'][1:])),'Phase records are not in packet order')
 for tick in TICKS:
  group=[p for p in raw['phase_points'] if p['tick']==tick];arm,disarm=[p for p in raw['phase_control_ranges'] if p['tick']==tick]
  require(group[0]['event_range'][1]<=arm['event_range'][0] and arm['event_range'][1]<=group[1]['event_range'][0] and group[-1]['event_range'][1]<=disarm['event_range'][0],'Phase arm/disarm placement differs')
 ranges=sorted(ranges);require(all(a[1]<=b[0] for a,b in zip(ranges,ranges[1:])),'Overlapping phase additions')
 stripped=strip_ranges(events,ranges)
 require(pairs(stripped)==pairs(json.loads((oldpath/'rsp-events.json').read_text())),'Entire old part-map stream differs')
 common=(*COMMON,'partmap_points');require(shifted({k:raw[k] for k in common},ranges)=={k:old[k] for k in common},'Old retained fields/packet associations differ')
 order=audit_order(raw);values=view(raw)
 bindings=dict(hurt_capsules=sum(p['state']['fighter']['declared_hurt_count'] for p in values),ecb_joint_references=sum(1+len(p['state']['fighter']['ecb_source']['joints']) for p in values),ecb_kind=1)
 return raw,dict(status='bounded_phase_payload_order_and_old_stream_pass',binary=binary(),host=host,added_pairs=(len(events)-len(stripped))//2,phase_events=len(raw['phase_points']),snapshots=len(values),phase_order=order,collision_bindings=bindings,partial_value_sha256=hashlib.sha256(json.dumps(values,sort_keys=True,separators=(',',':')).encode()).hexdigest(),state_summaries=summaries)

if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('trial');a=p.parse_args();_,s=audit(BASE/'local/gdb-r21'/a.trial);print(json.dumps(s,indent=2))

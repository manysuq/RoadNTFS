#!/usr/bin/env python3
import json, hashlib, sys
from pathlib import Path
ROOT=Path('/work'); SRC=ROOT/'source/research/standard-direct-group-primary'
OLD_SHA='2d9bf32ed7c644d928e45d3d5fb65082a643d40828329dd7e6df384eefa99e7b'
MODULE='52eb13a610a35a757862383da4b17895308e2a81c50209cb79aaa3702f909f2a'
MODES=('open-only','disabled','physical-ro','good','cap','write-fault','flush-fault','partial','openers','cache','syncfs','close','race')
prior=SRC/'qualification-partial-results.json'; assert hashlib.sha256(prior.read_bytes()).hexdigest()==OLD_SHA
old=json.loads(prior.read_text()); assert old['completed_rows']==98 and len(old['missing'])==6
key=lambda r:(r['density'],r['arm'],r['mode'],r['exact_primary'])
expected={(density,arm,mode,primary) for density in ('sparse','dense') for arm in ('full','bounded') for mode in MODES for primary in (False,True)}
missing=set(map(tuple,old['missing'])); assert missing==expected-{key(r) for r in old['rows']}
resumed_keys={(*m[:3],p) for m in missing for p in (False,True)}

def read_rows(path,tag,done):
 lines=Path(path).read_text().splitlines(); assert done in lines, (path,'missing completion marker')
 return [json.loads(l[len(tag)+1:]) for l in lines if l.startswith(tag+' ')]

def live_counter(r):return {k:v for k,v in r.get('live',{}).items()if not k.endswith('ns')}

def equal_pairs(rows):
 d={key(r):r for r in rows}; assert len(d)==len(rows)
 for r in rows:
  assert r['module_sha256']==MODULE
  assert all(r[k] is True for k in ('exact_raw','native_records','control_log_bitmap_reserve_unchanged','stock_native_readonly'))
  assert r['loaded_validation']==dict(primary=int(r['exact_primary']),validation_shadow=int(not r['exact_primary']),control_shadow=int(not r['exact_primary']),grouped=1,log_batch=1,control_grouped=1)
  if r['mode'] not in ('open-only','disabled','physical-ro'): assert r['fresh_direct_no_write_admission'] is True
 count=0
 for k,v in d.items():
  if k[-1] or (*k[:3],True) not in d:continue
  w=d[(*k[:3],True)]
  for field in ('module_sha256','guest_sha256','seed_sha256','raw_sha256','changed','summary','group','bio','fault_sector','independent_native_groups','fresh_direct_no_write_admission'):
   assert v.get(field)==w.get(field),(k,field,v.get(field),w.get(field))
  assert live_counter(v)==live_counter(w),(k,'live')
  for f in ('write_sectors','flushes'): assert v.get('io',{}).get(f)==w.get('io',{}).get(f),(k,f)
  count+=1
 return count
assert equal_pairs(old['rows'])==46
new=read_rows(sys.argv[1],'DIRECT_GROUP_PRIMARY_ROW','DIRECT_GROUP_PRIMARY_PASS')
assert len(new)==12 and {key(r)for r in new}==resumed_keys and equal_pairs(new)==6
rows=[r for r in old['rows']if key(r)not in resumed_keys]+new
assert len(rows)==104 and {key(r)for r in rows}==expected and equal_pairs(rows)==52
log=read_rows(sys.argv[2],'DIRECT_GROUP_PRIMARY_LOG_ROW','DIRECT_GROUP_PRIMARY_LOG_PASS')
assert len(log)==8 and {(r['density'],r['arm'],r['exact_primary'])for r in log}=={(d,a,p)for d in ('sparse','dense')for a in ('full','bounded')for p in (False,True)}
for r in log:
 assert r['module_sha256']==MODULE and r['bad_seed_sha256']==r['raw_sha256'] and r['bad_seed_sha256']!=r['clean_seed_sha256']
 assert all(r[f]is True for f in ('whole_unchanged','native_records','zero_guest_write_flush','admission_refused'))
 assert r['loaded_validation']==dict(primary=int(r['exact_primary']),validation_shadow=int(not r['exact_primary']),control_shadow=int(not r['exact_primary']),grouped=1,log_batch=1,control_grouped=1)
for d in ('sparse','dense'):
 l=[r for r in log if r['density']==d];assert len({(r['clean_seed_sha256'],r['bad_seed_sha256'],r['log_byte'])for r in l})==1
out=dict(status='complete same-module qualified paired matrix; resumed missing cases rerun both arms on fresh identical within-pair seeds',module_sha256=MODULE,prior_partial_sha256=OLD_SHA,planned_rows=104,qualified_rows=104,matched_equal_pairs=52,actual_rows_across_sessions=110,previous_unpaired_shadow_rows_retained_separately=True,rows=sorted(rows,key=key),resumed_rows=new,late_log_negative=log)
Path(sys.argv[3]).write_text(json.dumps(out,indent=2,sort_keys=True)+'\n')
print('PRIMARY_QUALIFICATION_PASS 104 distinct qualified rows (110 actual across sessions), 52 paired, 8 exact late log refusals')

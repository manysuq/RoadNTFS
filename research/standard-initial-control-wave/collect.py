#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect actual initial control admission, EIO and matched checked DATA evidence."""
import argparse,hashlib,json,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args();sha=lambda b:hashlib.sha256(b).hexdigest()
modules={m:sha((a.lab/f'initial-control-wave-{m}-v2'/'rust_ntfs.ko').read_bytes())for m in ('draft','fallback','shadow-poison')}
assert modules==dict(draft='399c098e22573e5fcc1de9902a891f4a9c687175197a3a2e7ec9de4921988e82',fallback='8a0216a825b6a34231756ac016c79d5e5e42654862e332b1b36abbaf57c3a409',**{'shadow-poison':'5540750fdb523a05d55af092cb11bee1d73c711c7115d501e5061c2bde256793'})
spec=[('smoke','ADMISSION',4,'draft'),('admission','ADMISSION',36,'draft'),('fallback','ADMISSION',2,'fallback'),('shadow-poison','ADMISSION',2,'shadow-poison'),('data','DATA',16,'draft'),('read-eio','READ_EIO',4,'draft'),('compare-smoke','COMPARE',3,'draft'),('compare-matrix','COMPARE',18,'draft')];logs={};allrows=[];stock=set();order=list(range(4,8))+list(range(4))+list(range(8,38))
def complete(c):assert c==dict(rc=0,selected=1,fallback=0,planned=38,requested=38,waited=38,copied=38,validated=38,bad=0,shadow_bytes=0),c
def upcase(c):assert c==dict(rc=0,selected=1,fallback=0,planned=32,refs=32,requested=32,waited=32,copied=32,shadow_bytes=0),c
for name,kind,n,probe in spec:
 f=f'initial-control-wave-{name}.log';data=(a.lab/f).read_bytes();lines=data.decode(errors='replace').splitlines();tag='INITIAL_CONTROL_'+kind
 rows=[json.loads(l.split(' ',1)[1])for l in lines if l.startswith(tag+'_ROW ')];done=tag+'_PASS'+(f' rows={n}'if kind=='COMPARE'else '');assert len(rows)==n and done in lines,(f,len(rows),done)
 out=[]
 for r in rows:
  if r.get('mode')=='ntfs3':stock.add(r['module_sha256'])
  else:assert r['module_sha256']==modules[probe],r
  if kind=='ADMISSION':
   assert r['whole_fixture_unchanged']and r['admission']['errno']==r['admission']['expected'];mode=r['mode'];rc=r['admission']['errno'];c=r.get('wave')
   if rc==0:assert r['native_readonly']and r['session']['acknowledgements']==0
   else:assert 'session'not in r
   if c:
    if mode=='fallback':assert c==dict(rc=0,selected=0,fallback=1,planned=0,requested=0,waited=0,copied=0,validated=38,bad=0,shadow_bytes=0),c
    else:
     assert c['selected']==1 and c['fallback']==0 and c['planned']==c['requested']==c['waited']==38 and c['copied']+c['bad'].bit_count()==38,c
     if r['faultpage']is not None:
      assert c['bad']&(1<<r['faultpage']);first=min(i for i,slot in enumerate(order)if c['bad']&(1<<slot))
      if mode=='both-control':assert c['rc']==-117 and first>=32 and c['validated']==0 and not c['bad']&(1<<4)
      else:assert c['rc']==-5 and c['validated']==first
     elif mode in ('shadow','combined'):assert c['rc']==0 and c['bad']==0 and c['shadow_bytes']==38*4096 and c['validated']==38
     elif mode=='shadow-poison':assert c['rc']==-117 and c['bad']==0 and c['shadow_bytes']==37*4096 and c['validated']==37
     elif rc==0:complete(c)
     else:assert c['rc']==-117 and c['bad']==0 and c['validated']==(38 if mode=='pad-poison'else order.index(r['poisonpage']))
   if r['joined']:
    mp=r['mount_parallel'];assert mp['queued']==mp['joined']==1 and mp['rc']==-rc and mp['census_valid']==int(rc==0)
   if mode=='combined':upcase(r['upcase'])
  elif kind=='COMPARE':
   assert r['native_readonly']and r['source_bytes']==1<<24 and r['fsync_group']==128
   if r['mode']!='ntfs3':
    assert r['exact_image']and r['standard_reopen']and r['session']['acknowledgements']==r['warm_flush']==r['cold_flush']==1
    if r['mode']=='wide16c':complete(r['initial_control']);complete(r['reopen_initial_control'])
    else:assert 'initial_control'not in r and 'reopen_initial_control'not in r
  else:
   assert r['only_intended_data']and r['native_readonly'];complete(r['initial_control']);upcase(r['upcase'])
   mp=r['mount_parallel'];assert mp['queued']==mp['joined']==mp['census_valid']==1 and mp['rc']==mp['fallback']==0
   pr=r['parallel'];assert pr['leases']==pr['released']and pr['submits']==pr['completed']and pr['inflight']==pr['active']==0
  x=dict(r)
  for key in ('pwrite_ns','fsync_ns'):
   if key in x:t=x.pop(key);x[key+'_stats']=dict(count=len(t),sum=sum(t),median=st.median(t))
  out.append(x)
 allrows+=out;logs[f]=dict(raw_sha256=sha(data),rows=out)
assert len(stock)==1
stats={};wins={'mount_scalar':0,'mount_stock':0,'warm_scalar':0,'warm_stock':0}
for d in ('sparse','dense'):
 rows=logs['initial-control-wave-compare-matrix.log']['rows'];arm={m:{r['trial']:r for r in rows if r['case']==d and r['mode']==m}for m in ('wide16','wide16c','ntfs3')};assert all(len(rr)==3 for rr in arm.values());o={}
 for m,rs in arm.items():
  assert all(r['seed_sha256']==arm['wide16'][t]['seed_sha256']for t,r in rs.items());o[m]={k:st.median(r[k]for r in rs.values())for k in ('mount_ns','warm_ns','drain_ns')}
  o[m].update(pwrite_ns=st.median(r['pwrite_ns_stats']['sum']for r in rs.values()),fsync_ns=st.median(r['fsync_ns_stats']['sum']for r in rs.values()),mount_process_cpu_ns=st.median(r['cpu']['mount_ns']for r in rs.values()))
  if m=='wide16c':
   for k,rname,key in [('mount_scalar','wide16','mount_ns'),('mount_stock','ntfs3','mount_ns'),('warm_scalar','wide16','warm_ns'),('warm_stock','ntfs3','warm_ns')]:
    n=sum(r[key]<arm[rname][t][key]for t,r in rs.items());wins[k]+=n;o[m][k+'_wins']=n
 stats[d]=o
print(json.dumps(dict(status='explicit conditional NORMAL initial control capture only, no default/strict/crash claim',module_sha256=modules,stock_sha256=next(iter(stock)),manifest_sha256=sha((a.lab/'initial-control-wave-draft-v2.json').read_bytes()),rows=len(allrows),checked_data_acknowledgements=sum(r.get('session',{}).get('acknowledgements',0)for r in allrows),stats=stats,paired_wins=wins,logs=logs,excluded=[dict(file='initial-control-wave-v1-kbuild.log',sha256=sha((a.lab/'initial-control-wave-v1-kbuild.log').read_bytes()),reason='compile-only missing enp variable, no module loaded; V2 passes enp explicitly')]),separators=(',',':')))

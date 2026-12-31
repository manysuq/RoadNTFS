#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect actual UpCase no-write, EIO and matched checked DATA evidence."""
import argparse,hashlib,json,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args();sha=lambda b:hashlib.sha256(b).hexdigest()
modules={m:sha((a.lab/f'mount-upcase-{m}-v1'/'rust_ntfs.ko').read_bytes())for m in ('draft','fallback','shadow-poison')}
assert modules==dict(draft='7abff7a53e027c26de169edb9f32fb1c13708fb5802b66622c344a51dd6923ba',fallback='14e609b0034e5ad4f04acb30dd2548d45bc5918822a58508bcc4e5c3ade04fd0',**{'shadow-poison':'dfcc7f5b8dda2aa638fc2f2fa40013d4cddb577d4cc710783dff03dcf4cabbdd'})
spec=[('smoke','ADMISSION',3,'draft'),('admission','ADMISSION',28,'draft'),('joined','ADMISSION',6,'draft'),('fallback','ADMISSION',2,'fallback'),('shadow-poison','ADMISSION',2,'shadow-poison'),('data','DATA',16,'draft'),('read-eio','READ_EIO',4,'draft'),('compare-smoke','COMPARE',3,'draft'),('compare-matrix','COMPARE',18,'draft')];logs={};allrows=[];stock=set()
def complete(c):assert c==dict(rc=0,selected=1,fallback=0,planned=32,refs=32,requested=32,waited=32,copied=32,shadow_bytes=0),c
for name,kind,n,probe in spec:
 f=f'mount-upcase-{name}.log';data=(a.lab/f).read_bytes();lines=data.decode(errors='replace').splitlines();tag='UPCASE_'+kind
 rows=[json.loads(l.split(' ',1)[1])for l in lines if l.startswith(tag+'_ROW ')];done=tag+'_PASS'+(f' rows={n}'if kind=='COMPARE'else '');assert len(rows)==n and done in lines,(f,len(rows),done)
 out=[]
 for r in rows:
  if r.get('mode')=='ntfs3':stock.add(r['module_sha256'])
  else:assert r['module_sha256']==modules[probe],r
  if kind=='ADMISSION':
   assert r['whole_fixture_unchanged']and r['admission']['errno']==r['admission']['expected'];mode=r['mode'];rc=r['admission']['errno'];c=r.get('wave');malformed=mode.startswith('poison-')or mode=='uninit'
   if not malformed:assert r['native_table']['read']
   if rc==0:assert r['native_readonly']and r['session']['acknowledgements']==0
   else:assert 'session'not in r
   if mode in ('fragmented-base','fragmented-shadow'):assert len(r['runs'])==2 and r['runs'][0][1]>r['runs'][1][1]
   if c:
    if mode.startswith('eio-'):assert c==dict(rc=-5,selected=-5,fallback=0,planned=32,refs=32,requested=32,waited=32,copied=0,shadow_bytes=0)
    elif mode in ('fallback','uninit'):assert c==dict(rc=0,selected=0,fallback=1,planned=0,refs=0,requested=0,waited=0,copied=0,shadow_bytes=0)
    elif mode=='shadow-poison':assert c==dict(rc=-117,selected=1,fallback=0,planned=32,refs=32,requested=32,waited=32,copied=32,shadow_bytes=31*4096)
    elif mode in ('shadow','fragmented-shadow'):assert c==dict(rc=0,selected=1,fallback=0,planned=32,refs=32,requested=32,waited=32,copied=32,shadow_bytes=32*4096)
    else:complete(c)
  elif kind=='COMPARE':
   assert r['native_readonly']and r['source_bytes']==1<<24 and r['fsync_group']==128
   if r['mode']!='ntfs3':
    assert r['exact_image']and r['standard_reopen']and r['session']['acknowledgements']==r['warm_flush']==r['cold_flush']==1
    if r['mode']=='wide16u':complete(r['upcase']);complete(r['reopen_upcase'])
    else:assert 'upcase'not in r and 'reopen_upcase'not in r
  else:
   assert r['only_intended_data']and r['native_readonly'];complete(r['upcase'])
   mp=r['mount_parallel'];assert mp['queued']==mp['joined']==mp['census_valid']==1 and mp['rc']==mp['fallback']==0
   pr=r['parallel'];assert pr['leases']==pr['released']and pr['submits']==pr['completed']and pr['inflight']==pr['active']==0
  x=dict(r)
  for key in ('pwrite_ns','fsync_ns'):
   if key in x:
    t=x.pop(key);x[key+'_stats']=dict(count=len(t),sum=sum(t),median=st.median(t))
  out.append(x)
 allrows+=out;logs[f]=dict(raw_sha256=sha(data),rows=out)
assert len(stock)==1
stats={};wins={'mount_scalar':0,'mount_stock':0,'warm_scalar':0,'warm_stock':0}
for d in ('sparse','dense'):
 rows=logs['mount-upcase-compare-matrix.log']['rows'];arm={m:{r['trial']:r for r in rows if r['case']==d and r['mode']==m}for m in ('wide16','wide16u','ntfs3')};assert all(len(rr)==3 for rr in arm.values());o={}
 for m,rs in arm.items():
  assert all(r['seed_sha256']==arm['wide16'][t]['seed_sha256']for t,r in rs.items());o[m]={k:st.median(r[k]for r in rs.values())for k in ('mount_ns','warm_ns','drain_ns')}
  o[m].update(pwrite_ns=st.median(r['pwrite_ns_stats']['sum']for r in rs.values()),fsync_ns=st.median(r['fsync_ns_stats']['sum']for r in rs.values()),mount_process_cpu_ns=st.median(r['cpu']['mount_ns']for r in rs.values()))
  if m=='wide16u':
   for k,rname,key in [('mount_scalar','wide16','mount_ns'),('mount_stock','ntfs3','mount_ns'),('warm_scalar','wide16','warm_ns'),('warm_stock','ntfs3','warm_ns')]:
    n=sum(r[key]<arm[rname][t][key]for t,r in rs.items());wins[k]+=n;o[m][k+'_wins']=n
 stats[d]=o
excluded=[dict(file=f,sha256=sha((a.lab/f).read_bytes()),reason=why)for f,why in [('mount-upcase-smoke-v1.log','initial valid smoke superseded by identical module and strengthened raw oracle'),('mount-upcase-excluded-v1-native-invalid.log','native ntfscat rejected intentionally malformed table before QEMU; explicit separate independent raw oracle added; earlier valid rows rerun')]]
print(json.dumps(dict(status='explicit conditional NORMAL native UpCase read plan, no authority or default change, no strict/crash claim',module_sha256=modules,stock_sha256=next(iter(stock)),manifest_sha256=sha((a.lab/'mount-upcase-draft-v1.json').read_bytes()),rows=len(allrows),checked_data_acknowledgements=sum(r.get('session',{}).get('acknowledgements',0)for r in allrows),stats=stats,paired_wins=wins,logs=logs,excluded=excluded),separators=(',',':')))

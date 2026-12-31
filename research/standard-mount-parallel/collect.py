#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect joined mount admission and exact matched mount/open timing."""
import argparse,hashlib,json,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args()
sha=lambda b:hashlib.sha256(b).hexdigest()
modules={m:sha((a.lab/f'mount-parallel-{m}-v2'/'rust_ntfs.ko').read_bytes())for m in ('draft','delay','fallback')}
assert modules==dict(draft='12e1e0d72850cbdc3b82668bf8ca0de1fdd068bef2306fcb9304be19b348a29b',delay='4c4ea9b7fa3e5b861ae2e628710f3687e2a6a59eb0131ce762d7218c8f31bc44',fallback='d57bc6407293c0ec92747f2416f0b1614479ef53bf8c48a270895bfb610aa502')
spec=[('mount-parallel-smoke.log','ADMISSION',6),('mount-parallel-admission.log','ADMISSION',27),('mount-parallel-delay.log','ADMISSION',3),('mount-parallel-fallback.log','ADMISSION',4),
      ('mount-parallel-data.log','DATA',10),('mount-parallel-read-eio.log','READ_EIO',4),('mount-parallel-compare-smoke.log','COMPARE',3),('mount-parallel-compare-matrix.log','COMPARE',18)]
logs={};allrows=[];stock=set()
def check_gate(mp,rc=0):
    assert mp['queued']==mp['joined']==1 and mp['fallback']==0 and mp['rc']==rc,mp
    assert mp['rc']==(mp['log_rc']or mp['primary_rc']) and mp['census_valid']==int(rc==0),mp
    assert mp['total_ns']>=mp['worker_ns'] and mp['total_ns']>=mp['primary_ns'] and mp['overlap_ns']<=min(mp['worker_ns'],mp['primary_ns']),mp
    if not mp['log_rc']:assert mp['log_pages']==512 and mp['log_batches']==16,mp
    if rc==0:assert mp['observed_error']==0,mp
for name,kind,n in spec:
 data=(a.lab/name).read_bytes();lines=data.decode(errors='replace').splitlines();tag='MOUNT_PARALLEL_'+kind
 rows=[json.loads(l.split(' ',1)[1])for l in lines if l.startswith(tag+'_ROW ')]
 done=tag+'_PASS'+(f' rows={n}'if kind=='COMPARE'else '')
 assert len(rows)==n and done in lines,(name,len(rows),done)
 out=[]
 for r in rows:
    if r.get('mode')=='ntfs3':stock.add(r['module_sha256'])
    else:assert r['module_sha256']==modules[{'delay':'delay','fallback':'fallback'}.get(r.get('probe'),'draft')],r
    if kind=='ADMISSION':
        assert r['whole_fixture_unchanged']and r['admission']['errno']==r['admission']['expected']
        rc=-r['admission']['errno'];mp=r.get('parallel')
        if rc==0:assert r['native_readonly']and r['session']['acknowledgements']==0
        if mp:
            if r['probe']=='fallback':assert mp['queued']==mp['joined']==0 and mp['fallback']==1 and mp['rc']==rc
            else:
                check_gate(mp,rc)
                if r['probe']=='delay':assert mp['worker_ns']>=150_000_000 and mp['join_wait_ns']>=50_000_000
    elif kind=='COMPARE':
        assert r['native_readonly']and r['source_bytes']==1<<24 and r['fsync_group']==128
        if r['mode']!='ntfs3':
            assert r['exact_image']and r['standard_reopen']and r['session']['acknowledgements']==r['warm_flush']==r['cold_flush']==1
            if r['mode']=='wide16m':
                check_gate(r['mount_parallel']);check_gate(r['reopen_mount_parallel'])
                assert r['mount_parallel']['total_ns']<=r['mount_ns']
            else:assert 'mount_parallel'not in r
    else:
        assert r['only_intended_data']and r['native_readonly'];check_gate(r['mount_parallel'])
        pr=r['parallel'];assert pr['leases']==pr['released']and pr['submits']==pr['completed']and pr['inflight']==pr['active']==0
    x=dict(r)
    for k in ('pwrite_ns','fsync_ns'):
        if k in x:
            t=x.pop(k);x[k+'_stats']=dict(count=len(t),sum=sum(t),median=st.median(t))
    out.append(x)
 allrows+=out;logs[name]=dict(raw_sha256=sha(data),rows=out)
assert len(stock)==1
stats={};wins={'mount_serial':0,'mount_stock':0,'warm_serial':0}
for d in ('sparse','dense'):
 rows=logs['mount-parallel-compare-matrix.log']['rows']
 arm={m:{r['trial']:r for r in rows if r['case']==d and r['mode']==m}for m in ('wide16','wide16m','ntfs3')};assert all(len(rr)==3 for rr in arm.values());o={}
 for m,rs in arm.items():
    assert all(r['seed_sha256']==arm['wide16'][t]['seed_sha256']for t,r in rs.items())
    o[m]={k:st.median(r[k]for r in rs.values())for k in ('mount_ns','warm_ns','drain_ns')}
    o[m].update(pwrite_ns=st.median(r['pwrite_ns_stats']['sum']for r in rs.values()),fsync_ns=st.median(r['fsync_ns_stats']['sum']for r in rs.values()),mount_process_cpu_ns=st.median(r['cpu']['mount_ns']for r in rs.values()))
    if m=='wide16m':
        for k,rname,key in [('mount_serial','wide16','mount_ns'),('mount_stock','ntfs3','mount_ns'),('warm_serial','wide16','warm_ns')]:
            n=sum(r[key]<arm[rname][t][key]for t,r in rs.items());wins[k]+=n;o[m][k+'_wins']=n
        o[m]['gate']={k:st.median(r['mount_parallel'][k]for r in rs.values())for k in ('overlap_ns','worker_ns','primary_ns','join_wait_ns','total_ns')}
 stats[d]=o
print(json.dumps(dict(status='explicit conditional NORMAL joined mount-only validator; no authority or default change, no strict/crash claim',module_sha256=modules,stock_sha256=next(iter(stock)),manifest_sha256=sha((a.lab/'mount-parallel-draft-v2.json').read_bytes()),rows=len(allrows),checked_data_acknowledgements=sum(r.get('session',{}).get('acknowledgements',0)for r in allrows),stats=stats,paired_wins=wins,logs=logs),separators=(',',':')))

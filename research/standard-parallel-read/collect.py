#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect only fully verified actual guest/independent raw oracle rows."""
import argparse,hashlib,json,math,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args()
sha=lambda b:hashlib.sha256(b).hexdigest()
module=sha((a.lab/'parallel-read-draft-v2'/'rust_ntfs.ko').read_bytes())
delay=sha((a.lab/'parallel-read-test-v2'/'rust_ntfs.ko').read_bytes())
assert module=='f5f6070ee6a152255974858e22b4479adc215bfeaa0e2cfe4f76121434b9936c'
assert delay=='1fccff81872d2a252b33440354a6860215502911e6afc55d7cec8f3d2cdad30b'
spec=[('parallel-mixed-smoke.log','PARALLEL_MIXED',5),('parallel-mixed-full.log','PARALLEL_MIXED',16),
      ('parallel-read-fault.log','PARALLEL_READ_EIO',4),('parallel-data-full.log','PARALLEL_DATA',10),
      ('parallel-admission.log','PARALLEL_ADMISSION',16),('parallel-compare-smoke.log','PARALLEL_COMPARE',6),
      ('parallel-compare-matrix.log','PARALLEL_COMPARE',54)]
logs={};stock=set();allrows=[]
for name,tag,n in spec:
 data=(a.lab/name).read_bytes();lines=data.decode(errors='replace').splitlines()
 rows=[json.loads(l.split(' ',1)[1])for l in lines if l.startswith(tag+'_ROW ')]
 assert len(rows)==n and tag+'_PASS'in lines,(name,len(rows),n)
 out=[]
 for r in rows:
    if r.get('mode')=='ntfs3':stock.add(r['module_sha256'])
    else:assert r['module_sha256']==(delay if tag=='PARALLEL_MIXED'else module),r
    x=dict(r)
    if tag=='PARALLEL_COMPARE':
        assert r['exact_read']and r['image_unchanged']and r['open']['write_sectors']==r['open']['flushes']==0
        assert [p['read_sectors']for p in r['phases']]==[2048,0] and len(r['phases'])==2
        assert all(p['calls']==256 and p['bytes']==1<<20 and p['workers']==r['workers']and p['write_sectors']==p['flushes']==0 for p in r['phases'])
        if r['mode']!='ntfs3':assert r['session']['acknowledgements']==0 and r['single']['direct']==256 and r['single']['fallback']==r['single']['fail']==0
        x['phases']=[]
        for ph in r['phases']:
            y=dict(ph);times=sorted(y.pop('call_ns'));assert len(times)==256
            y['call_median_ns']=st.median(times);y['call_p95_ns']=times[math.ceil(.95*len(times))-1];y['call_max_ns']=times[-1];x['phases'].append(y)
    elif tag=='PARALLEL_ADMISSION':assert r['whole_fixture_unchanged']
    else:assert r['only_intended_data']and r['native_readonly']
    if 'gate'in r or 'parallel'in r:
        g=r.get('gate',r.get('parallel'));assert g['leases']==g['released']and g['submits']==g['completed']and g['inflight']==g['active']==0,g
        assert g['writer_checks']==sum(g[k+'_entries']for k in ('admit','publish','fsync','close')),g
        assert g['writer_wait_ns']==sum(g[k+'_wait_ns']for k in ('admit','publish','fsync','close')),g
    out.append(x)
 allrows+=out;logs[name]=dict(raw_sha256=sha(data),rows=out)
assert len(stock)==1
full=logs['parallel-compare-matrix.log']['rows'];stats={};wins={'serial':0,'ntfs3':0}
for d in ['sparse','dense']:
 stats[d]={}
 for w in [1,2,4]:
    arms={m:[r for r in full if r['density']==d and r['workers']==w and r['mode']==m]for m in ('serial','parallel','ntfs3')};assert all(len(rs)==3 for rs in arms.values())
    ref={m:{r['trial']:r for r in rs}for m,rs in arms.items()};out={}
    assert all(r['seed_sha256']==ref['serial'][r['trial']]['seed_sha256']for rs in arms.values()for r in rs)
    assert all(sorted(r['order'])==['ntfs3','parallel','serial']for rs in arms.values()for r in rs)
    for m,rs in arms.items():
        q={t+'_'+k:st.median(r['phases'][i][k]for r in rs)for i,t in enumerate(('cold','warm'))for k in ('ns','cpu_ns','worker_cpu_ns','call_median_ns','call_p95_ns','call_max_ns')}
        q['mount_open_ns']=st.median(r['open']['ns']for r in rs)
        if m=='parallel':
            q['active_peak']=[r['parallel']['peak']for r in rs]
            for b in wins:
                n=sum(r['phases'][0]['ns']<ref[b][r['trial']]['phases'][0]['ns']for r in rs);wins[b]+=n;q['cold_paired_wins_'+b]=n
        out[m]=q
    stats[d][str(w)]=out
mixed=logs['parallel-mixed-full.log']['rows']
ranges={}
for m in sorted(set(r['mode']for r in mixed)):
 g=[r for r in mixed if r['mode']==m];p='admit'if m.endswith('admission')else'publish';ranges[m]=dict(rows=len(g),wait_ns=[r['gate'][p+'_wait_ns']for r in g],active_peak=[r['gate']['peak']for r in g])
ack=sum(r.get('session',{}).get('acknowledgements',0)for r in allrows)
abort='parallel-mixed-vfs-retry-abort.log'
result=dict(status='explicit conditional NORMAL single-page shared-read lease only; no default/strict/recovery claim, kernel lockdep disabled',
            base='d3cad4922f6337c9b31894b2dcadc92b507f7e4b',module_sha256=module,delay_module_sha256=delay,stock_sha256=next(iter(stock)),
            manifest_sha256=sha((a.lab/'parallel-read-draft-v2.json').read_bytes()),rows=len(allrows),checked_data_acknowledgements=ack,
            mixed=ranges,stats=stats,cold_paired_wins=wins,aborted={abort:dict(raw_sha256=sha((a.lab/abort).read_bytes()),qualified_prefix_excluded=1,
            reason='host assumed leases==submits but normal VFS retry holds extra preflight-only lease; corrected exact leases/released/requested and submits/completed, unchanged guest/module'),
            'parallel-admission-outer-gate-abort.log':dict(raw_sha256=sha((a.lab/'parallel-admission-outer-gate-abort.log').read_bytes()),qualified_prefix_excluded=3,reason='missing NORMAL module opt-in rejected by rntfs_get_tree outer EOPNOTSUPP before standard_mount EINVAL gate; corrected precise negative errno, unchanged module')},logs=logs)
print(json.dumps(result,separators=(',',':')))

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect same-module ordinary checked DATA control, no readers."""
import argparse,hashlib,json,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args()
sha=lambda b:hashlib.sha256(b).hexdigest();module=sha((a.lab/'parallel-read-draft-v2'/'rust_ntfs.ko').read_bytes())
assert module=='f5f6070ee6a152255974858e22b4479adc215bfeaa0e2cfe4f76121434b9936c'
logs={};stock=set();allrows=[]
for name,n in [('parallel-write-smoke.log',3),('parallel-write-g128.log',18),('parallel-write-g8.log',18)]:
 data=(a.lab/name).read_bytes();lines=data.decode(errors='replace').splitlines()
 rows=[json.loads(l.split(' ',1)[1])for l in lines if l.startswith('PARALLEL_WRITE_ROW ')]
 assert len(rows)==n and f'PARALLEL_WRITE_PASS rows={n}'in lines
 out=[]
 for r in rows:
    assert r['source_bytes']==16<<20 and r['native_readonly'] and len(r['pwrite_ns'])==128 and len(r['fsync_ns'])==128//r['fsync_group']
    if r['mode']=='ntfs3':stock.add(r['module_sha256'])
    else:
        ack=128//r['fsync_group'];assert r['module_sha256']==module and r['exact_image'] and r['standard_reopen']
        assert r['session']['acknowledgements']==ack==r['warm_flush']==r['cold_flush']==r['counters']['batches']
        assert r['session']['pending']==r['session']['observed_error']==r['counters']['errors']==r['counters']['fill_reads']==0
        assert r['wide']==dict(capacity=4096,extent=4096,gate=4096,max=32*r['fsync_group']),r['wide']
        assert r['warm_write_sectors']==32768 and r['reopen_session']['acknowledgements']==0
        if r['mode']=='wide16p':
            g=r['parallel'];assert not any(g[k]for k in ('leases','released','submits','completed','inflight','active','peak'))
            assert g['publish_entries']==ack and g['admit_entries']==128 and g['close_entries']==1
            assert g['writer_checks']==sum(g[k+'_entries']for k in ('admit','publish','fsync','close'))
            assert g['writer_wait_ns']==sum(g[k+'_wait_ns']for k in ('admit','publish','fsync','close'))
        else:assert 'parallel'not in r
    x=dict(r)
    for k in ('pwrite_ns','fsync_ns'):
        t=x.pop(k);x[k+'_stats']=dict(count=len(t),sum=sum(t),median=st.median(t),min=min(t),max=max(t))
    out.append(x)
 allrows+=out;logs[name]=dict(raw_sha256=sha(data),rows=out)
assert len(stock)==1
stats={};paired={'total_serial':0,'fsync_serial':0,'total_stock':0}
for g in (128,8):
 rows=logs[f'parallel-write-g{g}.log']['rows'];stats[str(g)]={}
 for d in ('sparse','dense'):
    arm={m:{r['trial']:r for r in rows if r['case']==d and r['mode']==m}for m in ('wide16','wide16p','ntfs3')}
    assert all(len(rr)==3 for rr in arm.values());o={}
    for m,rs in arm.items():
        assert all(r['seed_sha256']==arm['wide16'][t]['seed_sha256']for t,r in rs.items())
        o[m]={k:st.median(r[k]for r in rs.values())for k in ('warm_ns','mount_ns','drain_ns')}
        o[m].update(pwrite_ns=st.median(r['pwrite_ns_stats']['sum']for r in rs.values()),fsync_ns=st.median(r['fsync_ns_stats']['sum']for r in rs.values()),warm_cpu_ns=st.median(r['cpu']['warm_ns']for r in rs.values()),flushes=[r['warm_flush']for r in rs.values()])
        if m=='wide16p':
            w=sum(r['warm_ns']<arm['wide16'][t]['warm_ns']for t,r in rs.items());fw=sum(r['fsync_ns_stats']['sum']<arm['wide16'][t]['fsync_ns_stats']['sum']for t,r in rs.items());sw=sum(r['warm_ns']<arm['ntfs3'][t]['warm_ns']for t,r in rs.items())
            paired['total_serial']+=w;paired['fsync_serial']+=fw;paired['total_stock']+=sw
            o[m].update(total_paired_wins_serial=w,fsync_paired_wins_serial=fw,total_paired_wins_stock=sw,gate_wait_ns=st.median(r['parallel']['writer_wait_ns']for r in rs.values()))
    stats[str(g)][d]=o
print(json.dumps(dict(status='ordinary no-read checked DATA timing; same module optional parallel gate; stock contextual; no generalized parity',module_sha256=module,stock_sha256=next(iter(stock)),rows=len(allrows),checked_data_acknowledgements=sum(r.get('session',{}).get('acknowledgements',0)for r in allrows),stats=stats,paired=paired,logs=logs),separators=(',',':')))

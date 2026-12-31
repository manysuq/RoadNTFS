#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect completed order5 qualification and matched g128/g8 synthetic timing."""
import argparse,hashlib,json,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args()
sha=lambda b:hashlib.sha256(b).hexdigest();module=sha((a.lab/'order5-draft-v1'/'rust_ntfs.ko').read_bytes())
spec=[('order5-mask-smoke.log','ORDER5_MASK_ROW ',4,'ORDER5_MASK_PASS'),('order5-mask.log','ORDER5_MASK_ROW ',18,'ORDER5_MASK_PASS'),
 ('order5-full.log','ORDER5_FULL_ROW ',16,'ORDER5_FULL_PASS'),('order5-read_fault.log','ORDER5_READ_FAULT_ROW ',4,'ORDER5_READ_FAULT_PASS'),
 ('order5-data-smoke.log','ORDER5_DATA_ROW ',3,'ORDER5_DATA_PASS'),('order5-g128.log','ORDER5_DATA_ROW ',36,'ORDER5_DATA_PASS'),('order5-g8.log','ORDER5_DATA_ROW ',36,'ORDER5_DATA_PASS')]
allrows=[];logs={};stock=set()
for name,tag,n,done in spec:
 data=(a.lab/name).read_bytes();lines=data.decode(errors='replace').splitlines()
 rows=[json.loads(l[len(tag):])for l in lines if l.startswith(tag)]
 assert len(rows)==n and any(l.startswith(done)for l in lines),(name,len(rows))
 out=[]
 for r in rows:
    if r.get('mode')=='ntfs3':stock.add(r['module_sha256'])
    else:assert r['module_sha256']==module
    assert r['native_readonly']
    if tag=='ORDER5_MASK_ROW ':
        assert r['only_intended_data']
        if r['mode']=='mask':assert r['large']['max']==32 and r['large']['begins']==4 and r['large']['wb_owners']==3 and r['large']['partial_owners']==2 and r['summary']['pages']==35 and r['session']['acknowledgements']==3,r
    if tag=='ORDER5_FULL_ROW ':
        success=r['mode'].startswith('raw-');qual=int(r['qualified']);dv=r['direct'];sv=r['session']
        assert r['only_intended_data'] and r['reopen']==success and r['large']['max']==32 and r['summary']['rc']==(0 if success else -5)
        assert sv['acknowledgements']==(1 if success else qual) and sv['pending']==0
        if success:assert dv['bios']==0 and r['changed']==4096
        else:
            assert dv['bios']==len(r['expected_bio_starts'])+qual and dv['drained']==1+qual
            assert r['changed']==4096 if r['mode']=='flush'else r['changed']<4096
    if tag=='ORDER5_READ_FAULT_ROW ':
        assert r['only_intended_data'] and r['grouped']['failed_pages']>16*r['grouped']['failed_owners'] and r['grouped']['failed_waves']==1 and r['grouped']['waves']==r['grouped']['drained']
        assert r['session']['acknowledgements']==int(r['qualified']) and r['session']['pending']==0 and r['errors']['read_errno']==5
    x=dict(r)
    for k in ('pwrite_ns','fsync_ns'):
        if k in x:
            t=x.pop(k);x[k+'_stats']=dict(count=len(t),sum=sum(t),median=st.median(t),min=min(t),max=max(t))
    out.append(x)
 allrows+=out;logs[name]=dict(raw_sha256=sha(data),rows=out)
assert len(stock)==1
modes=['base','large16','large32','wide16','wide32','ntfs3'];stats={};wins={'large32':0,'wide32':0};fwins=dict(wins);cwins=dict(wins)
metrics={'warm_ns':lambda r:r['warm_ns'],'pwrite_ns':lambda r:r['pwrite_ns_stats']['sum'],'fsync_ns':lambda r:r['fsync_ns_stats']['sum'],'drain_ns':lambda r:r['drain_ns'],'mount_ns':lambda r:r['mount_ns'],'warm_cpu_ns':lambda r:r['cpu']['warm_ns']}
for g in (128,8):
 stats[str(g)]={};rows=logs[f'order5-g{g}.log']['rows']
 for d in ('sparse','dense'):
    arms={m:[r for r in rows if r['case']==d and r['mode']==m]for m in modes}
    assert all(len(rr)==3 for rr in arms.values())
    refs={m:{r['trial']:r for r in rr}for m,rr in arms.items()};out={}
    for m,rs in arms.items():
        assert all(r['seed_sha256']==refs['ntfs3'][r['trial']]['seed_sha256']for r in rs)
        z={k:st.median(f(r)for r in rs)for k,f in metrics.items()};z['flushes']=[r['warm_flush']for r in rs]
        z['wins_stock']={k:sum(f(r)<f(refs['ntfs3'][r['trial']])for r in rs)for k,f in metrics.items()}
        if m not in ('base','ntfs3'):z['owners']=[r['large']['wb_owners']for r in rs];z['max_pages']=[r['large']['max']for r in rs]
        if m.endswith('32'):
            assert z['max_pages']==[32,32,32]
            ref=refs[m.replace('32','16')];z['paired_wins']={k:sum(f(r)<f(ref[r['trial']])for r in rs)for k,f in metrics.items()}
            wins[m]+=z['paired_wins']['warm_ns'];fwins[m]+=z['paired_wins']['fsync_ns'];cwins[m]+=z['paired_wins']['warm_cpu_ns']
        out[m]=z
    stats[str(g)][d]=out
aborted={'order5-mask-unaligned-negative-abort.log':dict(raw_sha256=sha((a.lab/'order5-mask-unaligned-negative-abort.log').read_bytes()),qualified_rows=0,reason='existing aligned DATA contract correctly rejects 17-byte request EOPNOTSUPP; corrected guest explicitly verifies rejection then uses aligned bit31 writes, unchanged V1 module'), 'order5-read-fault-early-ramp-abort.log':dict(raw_sha256=sha((a.lab/'order5-read-fault-early-ramp-abort.log').read_bytes()),qualified_rows=0,reason='actual early ramp read EIO guest passed but 128 views/8 owners did not prove any >16-page failed owner; choose later independent native extent discontinuity after VFS order ramp; unchanged module and exact prefix/raw checks')}
print(json.dumps(dict(status='explicit conditional NORMAL order5 fixed DATA only, no default/recovery claim',module_sha256=module,manifest_sha256=sha((a.lab/'order5-draft-v1.json').read_bytes()),stock_sha256=next(iter(stock)),rows=len(allrows),acks=sum(r.get('session',{}).get('acknowledgements',0)for r in allrows),stats=stats,paired_wins=wins,paired_fsync_wins=fwins,paired_cpu_wins=cwins,aborted=aborted,logs=logs),separators=(',',':')))

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect explicit wide DATA qualification and matched original/wide timing."""
import argparse,hashlib,json,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args()
spec=[('wide-data-qual.log','WIDE_DATA_QUAL_ROW ',34,'WIDE_DATA_QUAL_PASS'),
      ('wide-data-full.log','WIDE_DATA_FULL_ROW ',16,'WIDE_DATA_FULL_PASS'),
      ('wide-data-smoke.log','WIDE_DATA_ROW ',3,'WIDE_DATA_PASS'),
      ('wide-data-g128.log','WIDE_DATA_ROW ',36,'WIDE_DATA_PASS'),
      ('wide-data-g8.log','WIDE_DATA_ROW ',36,'WIDE_DATA_PASS')]
sha=lambda b:hashlib.sha256(b).hexdigest()
module=sha((a.lab/'wide-data-draft-v3'/'rust_ntfs.ko').read_bytes())
all_rows=[];logs={};full={};stock=set()
for name,tag,n,done in spec:
 data=(a.lab/name).read_bytes();lines=data.decode(errors='replace').splitlines()
 rows=[json.loads(l[len(tag):])for l in lines if l.startswith(tag)]
 assert len(rows)==n and any(l.startswith(done)for l in lines),(name,tag,len(rows))
 full[tag+name]=rows;all_rows+=rows;xs=[]
 for row in rows:
    if row.get('mode')=='ntfs3':stock.add(row['module_sha256'])
    else:assert row['module_sha256']==module,row
    x=dict(row)
    for k in ('pwrite_ns','fsync_ns'):
        if k in x:
            t=x.pop(k);x[k+'_stats']=dict(count=len(t),sum=sum(t),median=st.median(t),min=min(t),max=max(t))
    xs.append(x)
 logs[tag+name]=dict(raw_sha256=sha(data),rows=xs)
assert len(stock)==1
for row in full['WIDE_DATA_FULL_ROW wide-data-full.log']:
 success=row['mode'].startswith('raw-');qual=int(row['qualified']);ack=int(success)if success else qual
 sv=row['session'];dv=row['direct'];ss=row['summary']
 assert row['only_intended_data'] and row['native_readonly'] and row['reopen']==success
 assert sv==dict(normal_fast=1,assumes_no_raw_metadata_writers=1,strict_terminal=0,live_home_control=1,
                 maps=1,map_pages=4096,prospective=qual,member_compares=1+qual,full_census=1,omitted_census=qual,
                 acknowledgements=ack,mismatches=0,oracle_rejects=0,pending=0,observed_error=0),sv
 assert ss['batches']==ack and ss['rc']==(0 if success else -5) and (ss['errors']==0 if success else ss['errors']>=1),ss
 if success:assert dv['bios']==0 and row['changed']==4096
 else:
    assert dv['bios']==len(row['expected_bio_starts'])+qual and dv['drained']==1+qual,dv
    assert row['changed']==4096 if row['mode']=='flush'else row['changed']<4096,row
modes=('base','large4','wide4','large16','wide16','ntfs3')
stats={};wins={'wide4':0,'wide16':0};fwins=dict(wins)
for g in (128,8):
 rows=full[f'WIDE_DATA_ROW wide-data-g{g}.log'];stats[str(g)]={}
 for density in ('sparse','dense'):
    arms={m:[r for r in rows if r['case']==density and r['mode']==m]for m in modes}
    assert all(len(rr)==3 for rr in arms.values())
    baseline={r['trial']:r for r in arms['base']};out={}
    stockref={r['trial']:r for r in arms['ntfs3']}
    for m,rs in arms.items():
        assert all(r['seed_sha256']==baseline[r['trial']]['seed_sha256']for r in rs)
        z=dict(warm_ns=st.median(r['warm_ns']for r in rs),pwrite_ns=st.median(sum(r['pwrite_ns'])for r in rs),
               fsync_ns=st.median(sum(r['fsync_ns'])for r in rs),drain_ns=st.median(r['drain_ns']for r in rs),
               mount_ns=st.median(r['mount_ns']for r in rs),wins_stock=sum(r['warm_ns']<stockref[r['trial']]['warm_ns']for r in rs),
               flushes=[r['warm_flush']for r in rs])
        if m.startswith('wide'):
            ref={r['trial']:r for r in arms['large'+m[4:]]}
            w=sum(r['warm_ns']<ref[r['trial']]['warm_ns']for r in rs)
            fw=sum(sum(r['fsync_ns'])<sum(ref[r['trial']]['fsync_ns'])for r in rs)
            wins[m]+=w;fwins[m]+=fw
            assert all(r['session']['acknowledgements']==128//g and r['wide']['max']==(32*g)for r in rs)
            z.update(paired_wins=w,fsync_paired_wins=fw,batch_pages=[r['wide']['max']for r in rs])
        out[m]=z
    stats[str(g)][density]=out
aborted={}
for name,reason,prefix in [
 ('wide-data-qual-v2-closed.log','v2 owner-shape cap rejects wide short copy before capture (EUCLEAN); v3 fixed explicit bound',10),
 ('wide-data-full-hostlock-abort.log','host timing-lock recursion, cancelled before actual guest',0),
 ('wide-data-full-missing-trace.log','guest EIO pass but omitted original required failure log tag, incomplete raw oracle; rerun',0),
 ('wide-data-smoke-modeparse-abort.log','wide16 variant label parsed incorrectly by host; complete trial rerun',1),
 ('wide-data-g8-host-expectation-abort.log','host assumed 1024 pages instead of actual 8 x 32-page writes per fsync; complete g8 matrix rerun with exact 256-page expectation',3)]:
 data=(a.lab/name).read_bytes()
 aborted[name]=dict(raw_sha256=sha(data),qualified_prefix_excluded=prefix,reason=reason)
ack=sum(x.get('session',{}).get('acknowledgements',0)for x in all_rows)
result=dict(base='4ce046ebfa78c08ccb616b2087a411d1b06ec2b9',module_sha256=module,stock_sha256=next(iter(stock)),
            manifest_sha256=sha((a.lab/'wide-data-draft-v3.json').read_bytes()),failed_v2_manifest_sha256=sha((a.lab/'wide-data-draft-v2.json').read_bytes()),
            status='explicit synthetic wide NORMAL fixed-DATA window only; per-actual-batch checked fence; no default/recovery claim',
            rows=len(all_rows),all_checked_data_acknowledgements=ack,stats=stats,paired_wins=wins,paired_fsync_wins=fwins,aborted=aborted,logs=logs)
print(json.dumps(result,separators=(',',':')))

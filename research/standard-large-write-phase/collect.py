#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate instrumented large-owner cold/prefilled phase evidence."""
import argparse,hashlib,json,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args()
sha=lambda b:hashlib.sha256(b).hexdigest();module=sha((a.lab/'large-write-phase-draft-v1'/'rust_ntfs.ko').read_bytes())
assert module=='49d5e669f20cc5ed2a21545e6895fd72a0791564dfd5a9d7e8603835f83f329f'
spec=[('large-write-phase-full.log','LARGE_PHASE_DATA',10),('large-write-phase-cold-smoke.log','LARGE_PHASE_COLD',2),('large-write-phase-warm-smoke.log','LARGE_PHASE_WARM',2)]
for g in (128,8):
 for s in ('cold','warm'):spec.append((f'large-write-phase-{s}-g{g}.log','LARGE_PHASE_'+s.upper(),8))
logs={};stock=set();allrows=[]
for name,tag,n in spec:
 data=(a.lab/name).read_bytes();lines=data.decode(errors='replace').splitlines();rows=[json.loads(l.split(' ',1)[1])for l in lines if l.startswith(tag+'_ROW ')]
 done=tag+'_PASS'+(''if tag=='LARGE_PHASE_DATA'else f' rows={n}')
 assert len(rows)==n and done in lines,(name,len(rows),done)
 out=[]
 for r in rows:
    if r['mode']=='ntfs3':stock.add(r['module_sha256'])
    else:
        assert r['module_sha256']==module and r['native_readonly']
        lp=r['write_phase'];q=r['large']
        assert lp['begin_fail']==lp['end_fail']==lp['bfill']==lp['short']==0,lp
        assert lp['begin']==lp['end']==lp['grab']==lp['wait']==lp['dirty']==q['begins'] and lp['marker']==lp['full'] and lp['cached']+lp['marker']==lp['begin'],lp
        assert lp['generic_ns']>=lp['begin_ns']+lp['end_ns'] and lp['begin_ns']>=lp['grab_ns']+lp['wait_ns']+lp['bfill_ns'],lp
        assert lp['end_ns']>=lp['full_ns']+lp['short_ns']+lp['bits_ns']+lp['mark_ns']+lp['release_ns'],lp
        if tag=='LARGE_PHASE_DATA':assert r['only_intended_data']
        else:
            assert r['exact_image']and r['standard_reopen']and not any(r['reopen_write_phase'].values())
            assert lp['admit']==lp['generic']==128 and lp['accepted']==lp['end_accepted']==1<<24 and lp['dirty_pages']==4096 and lp['admit_fail']==0
            assert lp['cached']==(lp['begin']if tag=='LARGE_PHASE_WARM'else 0)
            assert r['session']['acknowledgements']==128//r['fsync_group']==r['warm_flush']==r['cold_flush']
            if tag=='LARGE_PHASE_WARM':
                pf=r['prefill'];assert pf['cache']==4096 and pf['dirty']==pf['writeback']==pf['write_sectors']==pf['flushes']==0
    x=dict(r)
    for k in ('pwrite_ns','fsync_ns'):
        if k in x:
            t=x.pop(k);x[k+'_stats']=dict(count=len(t),sum=sum(t),median=st.median(t),min=min(t),max=max(t))
    out.append(x)
 allrows+=out;logs[name]=dict(raw_sha256=sha(data),rows=out)
assert len(stock)==1
stats={}
for g in (128,8):
 stats[str(g)]={}
 for d in ('sparse','dense'):
    stats[str(g)][d]={}
    for s in ('cold','warm'):
        rs=[r for r in logs[f'large-write-phase-{s}-g{g}.log']['rows']if r['case']==d and 'write_phase'in r]
        assert len(rs)==2
        q=[r['write_phase']for r in rs]
        z={k:st.median(r[k]for r in q)for k in q[0]}
        z.update(generic_residual_ns=st.median(r['generic_ns']-r['begin_ns']-r['end_ns']for r in q),
                 grab_ratio=st.median(r['grab_ns']/r['generic_ns']for r in q),grab_per_call_ns=st.median(r['grab_ns']/r['grab']for r in q),
                 warm_total_ns=st.median(r['warm_ns']for r in rs),fsync_ns=st.median(r['fsync_ns_stats']['sum']for r in rs))
        stats[str(g)][d][s]=z
print(json.dumps(dict(status='separate instrumented NORMAL write phases, no speed comparator; grab includes native lookup/lock/allocation/insertion; generic residual not pure memcpy',module_sha256=module,stock_sha256=next(iter(stock)),manifest_sha256=sha((a.lab/'large-write-phase-draft-v1.json').read_bytes()),rows=len(allrows),checked_data_acknowledgements=sum(r.get('session',{}).get('acknowledgements',0)for r in allrows),stats=stats,logs=logs),separators=(',',':')))

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect exact mount admission, unchanged DATA failures and matched mount/read timing."""
import argparse,hashlib,json,math,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args()
sha=lambda b:hashlib.sha256(b).hexdigest();module=sha((a.lab/'log-window-draft-v1'/'rust_ntfs.ko').read_bytes())
spec=[('log-window-admission-smoke.log','LOG_WINDOW_ADMISSION_ROW ',5,'LOG_WINDOW_ADMISSION_PASS'),('log-window-admission.log','LOG_WINDOW_ADMISSION_ROW ',30,'LOG_WINDOW_ADMISSION_PASS'),
 ('log-window-data.log','LOG_WINDOW_DATA_ROW ',10,'LOG_WINDOW_DATA_PASS'),('log-window-read-smoke.log','LOG_WINDOW_READ_ROW ',3,'LOG_WINDOW_READ_PASS'),('log-window-matrix.log','LOG_WINDOW_READ_ROW ',18,'LOG_WINDOW_READ_PASS')]
allrows=[];logs={};stock=set()
def exact_window(w,cap):
 return w==dict(cap=cap,waves=512//cap,drained=512//cap,attempt_pages=512,checked=512,batches=512//cap,refs=512,released=512,max_refs=cap,shadow=0,result=0)
for name,tag,n,done in spec:
 data=(a.lab/name).read_bytes();lines=data.decode(errors='replace').splitlines()
 rows=[json.loads(l[len(tag):])for l in lines if l.startswith(tag)];assert len(rows)==n and done in lines,(name,len(rows))
 out=[]
 for r in rows:
    if r['mode']=='ntfs3':stock.add(r['module_sha256'])
    else:assert r['module_sha256']==module
    x=dict(r)
    if tag=='LOG_WINDOW_ADMISSION_ROW ':
        assert r['whole_fixture_unchanged']
        if 'window'in r:
            w=r['window'];assert w['refs']==w['released']==w['attempt_pages'] and w['waves']==w['drained'] and w['result']==-r['admission']['errno']
        if r['admission']['rc']==0:assert r['native_readonly'] and r['session']['acknowledgements']==0
    elif tag=='LOG_WINDOW_DATA_ROW ':
        assert exact_window(r['log_window'],128) and r['only_intended_data'] and r['native_readonly']
        success=r['mode']=='raw-cache';qual=int(r['qualified']);assert r['summary']['rc']==(0 if success else -5) and r['session']['acknowledgements']==(1 if success else qual) and r['session']['pending']==0
        assert r['reopen']==success
    else:
        assert r['exact_read'] and r['image_unchanged'] and r['open']['write_sectors']==r['open']['flushes']==0 and r['open']['cpu_ns']>0
        assert len(r['phases'])==2 and all(p['write_sectors']==p['flushes']==0 for p in r['phases']) and r['phases'][1]['read_sectors']==0
        if r['mode']!='ntfs3':assert exact_window(r['window'],128 if r['mode']=='wide128'else 32) and r['session']['acknowledgements']==0
        x['phases']=[]
        for ph in r['phases']:
            y=dict(ph);times=sorted(y.pop('call_ns'));y['call_median_ns']=st.median(times);y['call_p95_ns']=times[math.ceil(.95*len(times))-1];y['call_max_ns']=times[-1];x['phases'].append(y)
    out.append(x)
 allrows+=out;logs[name]=dict(raw_sha256=sha(data),rows=out)
assert len(stock)==1
full=logs['log-window-matrix.log']['rows'];modes=['road32','wide128','ntfs3'];metrics={'open_ns':lambda r:r['open']['ns'],'open_cpu_ns':lambda r:r['open']['cpu_ns'],'cold_ns':lambda r:r['phases'][0]['ns'],'warm_ns':lambda r:r['phases'][1]['ns']}
stats={};wins={'open':0,'open_cpu':0,'log':0}
for d in ['sparse','dense']:
 arms={m:[r for r in full if r['density']==d and r['mode']==m]for m in modes};assert all(len(rr)==3 for rr in arms.values())
 refs={m:{r['trial']:r for r in rr}for m,rr in arms.items()};out={}
 for m,x in arms.items():
    assert all(r['seed_sha256']==refs['ntfs3'][r['trial']]['seed_sha256']for r in x)
    z={k:st.median(f(r)for r in x)for k,f in metrics.items()}
    if m!='ntfs3':z['log_ns']=st.median(r['validation']['log_ns']for r in x)
    if m=='wide128':
        ref=refs['road32'];z['paired_wins']={k:sum(f(r)<f(ref[r['trial']])for r in x)for k,f in metrics.items()}
        z['paired_wins']['log_ns']=sum(r['validation']['log_ns']<ref[r['trial']]['validation']['log_ns']for r in x)
        wins['open']+=z['paired_wins']['open_ns'];wins['open_cpu']+=z['paired_wins']['open_cpu_ns'];wins['log']+=z['paired_wins']['log_ns']
    out[m]=z
 stats[d]=out
print(json.dumps(dict(status='explicit conditional NORMAL native log window; complete exact byte admission unchanged, not recovery claim',module_sha256=module,manifest_sha256=sha((a.lab/'log-window-draft-v1.json').read_bytes()),stock_sha256=next(iter(stock)),rows=len(allrows),acks=sum(r.get('session',{}).get('acknowledgements',0)for r in allrows),stats=stats,paired_wins=wins,logs=logs),separators=(',',':')))

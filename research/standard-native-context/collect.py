#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate contextual new native NTFS comparison results."""
import argparse,hashlib,json,statistics as st
from pathlib import Path
p=argparse.ArgumentParser();p.add_argument('lab',type=Path);a=p.parse_args()
spec=[('native-context-read-smoke.log','NATIVE_CONTEXT_READ_ROW ',3,'NATIVE_CONTEXT_READ_PASS'),
      ('native-context-write-smoke.log','NATIVE_CONTEXT_WRITE_ROW ',3,'NATIVE_CONTEXT_WRITE_PASS'),
      ('native-context-read.log','NATIVE_CONTEXT_READ_ROW ',24,'NATIVE_CONTEXT_READ_PASS'),
      ('native-context-write-g128.log','NATIVE_CONTEXT_WRITE_ROW ',12,'NATIVE_CONTEXT_WRITE_PASS'),
      ('native-context-write-g8.log','NATIVE_CONTEXT_WRITE_ROW ',12,'NATIVE_CONTEXT_WRITE_PASS')]
sha=lambda b:hashlib.sha256(b).hexdigest()
full={};compact={};modules={}
for name,tag,n,done in spec:
 data=(a.lab/name).read_bytes();lines=data.decode(errors='replace').splitlines()
 rows=[json.loads(l[len(tag):])for l in lines if l.startswith(tag)]
 assert len(rows)==n and any(l.startswith(done)for l in lines),(name,len(rows))
 full[name]=rows;xs=[]
 for row in rows:
    m='road'if row['mode'] in ('direct','w128')else row['mode']
    assert modules.setdefault(m,row['module_sha256'])==row['module_sha256'],row
    x=dict(row)
    for k in ('pwrite_ns','fsync_ns'):
        if k in x:
            v=x.pop(k);x[k+'_stats']=dict(count=len(v),sum=sum(v),median=st.median(v),min=min(v),max=max(v))
    if 'phases' in x:
        x['phases']=[dict({k:v for k,v in ph.items() if k!='call_ns'},
                            call_ns_stats=dict(count=len(ph['call_ns']),sum=sum(ph['call_ns']),median=st.median(ph['call_ns']),min=min(ph['call_ns']),max=max(ph['call_ns'])))for ph in x['phases']]
    xs.append(x)
 compact[name]=dict(raw_sha256=sha(data),rows=xs)
read={}
for density in ('sparse','dense'):
 read[density]={}
 for workload in ('seq','random'):
    rs=[r for r in full['native-context-read.log'] if r['density']==density and r['workload']==workload]
    arms={m:[r for r in rs if r['mode']==m]for m in ('w128','ntfs3','ntfs')}
    assert all(len(rr)==2 for rr in arms.values())
    assert all(r['image_unchanged'] and r['exact_read']for r in rs)
    assert len({r['seed_sha256']for r in rs})==1
    read[density][workload]={m:dict(cold_ns=st.median(r['phases'][0]['ns']for r in rr),
         warm_ns=st.median(r['phases'][1]['ns']for r in rr),
         cold_cpu_ns=st.median(r['phases'][0]['cpu_ns']for r in rr),
         mount_open_ns=st.median(r['open']['ns']for r in rr))for m,rr in arms.items()}
write={}
for n in (128,8):
 write[str(n)]={}
 for density in ('sparse','dense'):
    rs=[r for r in full[f'native-context-write-g{n}.log']if r['case']==density]
    arms={m:[r for r in rs if r['mode']==m]for m in ('direct','ntfs3','ntfs')}
    assert all(len(rr)==2 for rr in arms.values()) and len({r['seed_sha256']for r in rs})==1
    write[str(n)][density]={m:dict(warm_ns=st.median(r['warm_ns']for r in rr),
         pwrite_ns=st.median(sum(r['pwrite_ns'])for r in rr),fsync_ns=st.median(sum(r['fsync_ns'])for r in rr),
         mount_ns=st.median(r['mount_ns']for r in rr),drain_ns=st.median(r['drain_ns']for r in rr),
         device_flushes=[r['warm_flush']for r in rr],write_sectors=[r['warm_write_sectors']for r in rr])
         for m,rr in arms.items()}
result=dict(base='b4721a5fb651c3c0c43b62159c7091f3cff694a1',purpose='separate contextual comparator, not equivalent durability guarantee',module_sha256=modules,
            rows=sum(len(rr)for rr in full.values()),read=read,write=write,logs=compact)
print(json.dumps(result,separators=(',',':')))

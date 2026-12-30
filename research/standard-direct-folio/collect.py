#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect verified direct-folio synthetic evidence; retain full raw call timings in archive."""
import argparse,hashlib,json,statistics
from pathlib import Path
p=argparse.ArgumentParser(description=__doc__);p.add_argument('lab',type=Path);a=p.parse_args()
H=a.lab
def rows(file,tag):
    b=(H/file).read_bytes();out=[json.loads(line[len(tag)+1:]) for line in b.decode(errors='replace').splitlines() if line.startswith(tag+' ')]
    return out,dict(path=file,sha256=hashlib.sha256(b).hexdigest(),bytes=len(b))
def compact(x):
    x=dict(x);pw=x.pop('pwrite_ns');fs=x.pop('fsync_ns')
    x.update(pwrite_total_ns=sum(pw),pwrite_median_ns=statistics.median(pw),fsync_total_ns=sum(fs),fsync_median_ns=statistics.median(fs))
    return x
allrows=[];files=[];pairs=[];summary=[]
for work,groups,tag in [('large',(8,128),'DIRECT_DATA_ROW'),('small',(1,4),'DIRECT_SMALL_ROW')]:
 for g in groups:
    xs,digest=rows(f'direct-{work}-g{g}.log',tag);files.append(digest)
    assert len(xs)==18,(work,g,len(xs))
    for x in xs:
        assert x['fsync_group']==g and x['source_bytes']==(16<<20 if work=='large'else 1<<20)
        assert x['acknowledged_groups']==len(x['fsync_ns'])
        assert x['exact_image']==x['standard_reopen']==(x['mode']!='ntfs3') and x['native_readonly']
        if x['mode']=='direct':
            d=x['direct'];assert d['attempts']==d['selected']+sum(d[k]for k in ('cache','openers','topology','lock'))
            assert d['selected']==d['drained'] and d['fail']==d['post_fail']==0
        allrows.append(dict(workload=work,**compact(x)))
    for density in ('sparse','dense'):
       subset=[x for x in xs if x['case']==density];assert len(subset)==9
       assert len(set(x['seed_sha256'] for x in subset))==1 and len(set(x['guest_sha256']for x in subset))==1
       for trial in (1,2,3):
          trip={x['mode']:x for x in subset if x['trial']==trial}
          assert set(trip)=={'coherent','direct','ntfs3'}
          for x in trip.values():assert x['order']==trip['coherent']['order']
          assert trip['coherent']['module_sha256']==trip['direct']['module_sha256']
          pairs.append(dict(workload=work,group=g,density=density,trial=trial,order=trip['coherent']['order'],
                            warm_ns={k:x['warm_ns']for k,x in trip.items()},cold_ns={k:x['cold_ns']for k,x in trip.items()}))
       stat={}
       for mode in ('coherent','direct','ntfs3'):
          arm=[compact(x)for x in subset if x['mode']==mode];assert len(arm)==3
          ms={k:round(statistics.median(x[k] for x in arm)/1e6,6)for k in ('mount_ns','warm_ns','cold_ns','drain_ns','pwrite_total_ns','fsync_total_ns','fsync_median_ns')}
          ms['process_cpu_warm_ms']=round(statistics.median(x['cpu']['warm_ns'] for x in arm)/1e6,6)
          ms['MiB_s']=round(arm[0]['source_bytes']/(1<<20)/(ms['warm_ns']/1000),6)
          ms['actual_flushes']=[x['warm_flush']for x in arm]
          stat[mode]=ms
       ps=pairs[-3:]
       summary.append(dict(workload=work,group=g,density=density,ms=stat,
          direct_wins_coherent=sum(q['warm_ns']['direct']<q['warm_ns']['coherent']for q in ps),
          direct_wins_stock=sum(q['warm_ns']['direct']<q['warm_ns']['ntfs3']for q in ps)))
qual,q=rows('direct-qual.log','DIRECT_QUAL_ROW');files.append(q)
fault,f=rows('direct-eio.log','DIRECT_FAULT_ROW');files.append(f)
smoke,s=rows('direct-smoke-g8.log','DIRECT_DATA_ROW');files.append(s)
cold,ca=rows('direct-cold-admission.log','DIRECT_COLD_ADMISSION_ROW');files.append(ca)
assert len(qual)==12 and len(fault)==10 and len(smoke)==2 and len(cold)==13
assert all(x['whole_128MiB_unchanged'] for x in cold)
for name in ('direct-qual-harness-expected-errno.log','direct-qual-harness-partial-refusal.log','direct-kbuild.log'):
    b=(H/name).read_bytes();files.append(dict(path=name,sha256=hashlib.sha256(b).hexdigest(),bytes=len(b)))
direct=[x for x in allrows if x['mode']=='direct']
stats={k:sum(x['direct'][k] for x in direct)for k in direct[0]['direct']}
out=dict(matrix_rows=len(allrows),direct_totals=stats,qualification=qual,eio=fault,cold_admission=cold,smoke=[compact(x)for x in smoke],
         raw_logs=files,summary=summary,pairs=pairs,rows=allrows,
         note='Per-call pwrite/fsync arrays retained in raw logs, compact aggregate rows here. Ordinary EIO is not crash qualification.')
print(json.dumps(out,indent=None,sort_keys=True))

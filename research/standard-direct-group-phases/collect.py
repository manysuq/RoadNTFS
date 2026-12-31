#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Collect diagnostic phase matrix separately from ordinary benchmark."""
from pathlib import Path
import json,sys,collections
H=Path(__file__).resolve().parent
sys.path.insert(0,str(H.parent/'standard-direct-group-primary'))
from collect_bench import triple,summarize,load
mod=sys.argv[1]
assert len(mod)==64
reg=load(sys.argv[2],'DIRECT_GROUP_PRIMARY_ROW','DIRECT_GROUP_PRIMARY_PASS')
assert len(reg)==12
key=lambda x:(x['density'],x['arm'],x['mode'],x['exact_primary'])
d={key(r):r for r in reg}
assert set(d)=={(density,'bounded',mode,p)for density in ('sparse','dense')for mode in ('open-only','write-fault','flush-fault')for p in (False,True)}
for k,r in d.items():
 assert r['module_sha256']==mod and all(r[f]is True for f in ('exact_raw','native_records','control_log_bitmap_reserve_unchanged','stock_native_readonly'))
 assert r['loaded_validation']==dict(primary=int(r['exact_primary']),validation_shadow=int(not r['exact_primary']),control_shadow=int(not r['exact_primary']),grouped=1,log_batch=1,control_grouped=1)
 if r['mode']!='open-only':assert r['fresh_direct_no_write_admission']
 if k[-1]:continue
 w=d[(*k[:3],True)]
 for f in ('raw_sha256','seed_sha256','guest_sha256','changed','summary','group','bio','fault_sector','independent_native_groups','fresh_direct_no_write_admission'):assert r.get(f)==w.get(f),(k,f)
 assert {x:v for x,v in r['live'].items()if not x.endswith('ns')}=={x:v for x,v in w['live'].items()if not x.endswith('ns')}
 assert all(r['io'][f]==w['io'][f]for f in ('write_sectors','flushes'))
smoke=load(sys.argv[3],'DIRECT_GROUP_PHASE_ROW','DIRECT_GROUP_PHASE_PASS');triple(smoke,mod,True)
rows=load(sys.argv[4],'DIRECT_GROUP_PHASE_ROW','DIRECT_GROUP_PHASE_PASS');assert len(rows)==24
summary=summarize(rows,1,mod,True)
summary['regression_rows']=12
summary['regression_matched_pairs']=6
summary['regression_actual_eio_rows']=8
summary['smoke_rows']=3
summary['phase_categories']=[]
for r in rows:
 if r['mode']=='ntfs3-direct':continue
 q,f,o=r['request_phase'],r['fence_phase'],r['phase_residual'];io=r['io']
 c=dict(proof=q['preproof_ns']+q['postproof_ns']+f['prefull_ns']+f['postfull_ns'],
        map=q['prelive_ns']+q['postlive_ns']+f['premap_ns']+f['postmap_ns'],
        device=q['hold_ns']+q['cache_ns']+q['drop_ns']+f['hold_ns']+f['precache_ns']+f['postcache_ns']+f['drop_ns'],
        iomap=q['iomap_ns'],completion_hook=q['hook_ns'],flush=f['flush_ns'],
        pwrite_other=o['pwrite_ns'],fsync_other=o['fsync_ns'],work_other=io['work_ns']-io['pwrite_ns']-io['fsync_ns'])
 assert all(x>=0 for x in c.values())and sum(c.values())==io['work_ns'],(c,io)
 assert c['proof']==r['control_metrics']['ns']+r['census_metrics']['ns']+o['proof_other_ns']
 assert c['map']==r['live']['ns']+o['map_other_ns']
 item=dict(density=r['density'],workload=r['workload'],fsync_group=r['fsync_group'],mode=r['mode'],work_ms=round(io['work_ns']/1e6,3),nonoverlap_ms={k:round(v/1e6,3)for k,v in c.items()},nonoverlap_percent={k:round(v/io['work_ns']*100,2)for k,v in c.items()},proof_nested_ms={k:round(v/1e6,3)for k,v in dict(control=r['control_metrics']['ns'],census=r['census_metrics']['ns'],other=o['proof_other_ns']).items()},map_nested_ms={k:round(v/1e6,3)for k,v in dict(live=r['live']['ns'],other=o['map_other_ns']).items()})
 summary['phase_categories'].append(item)
out=dict(summary=summary,regression=reg,smoke=smoke,rows=rows)
Path(sys.argv[5]).write_text(json.dumps(out,indent=2,sort_keys=True)+'\n')
print(json.dumps(summary,indent=2,sort_keys=True))

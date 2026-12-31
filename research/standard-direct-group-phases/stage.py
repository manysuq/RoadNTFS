#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate non-overlapping call-site phase diagnostics on exact primary metrics.
The C expressions still execute once, under their original locks, and preserve
short-circuit, return values, I/O, proof and fence boundaries."""
import argparse,hashlib,json,shutil
from pathlib import Path
H=Path(__file__).resolve().parent
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
sha=lambda q:hashlib.sha256(q.read_bytes()).hexdigest()
manifest=H.parent/'standard-direct-group-primary'/'metrics-manifest.json'
assert sha(manifest)=='06c76d02a3cda94668bb44a302a658e62acd719ae0859d6549144759f350aeb6'
base=json.loads(manifest.read_text())['staged'];assert not a.out.exists()
for n,d in base.items():
 q=a.base/n;assert q.is_file()and not q.is_symlink()and sha(q)==d,n
for n in base:
 q=a.out/n;q.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(a.base/n,q)
request=('preproof','prelive','hold','iomap','hook','cache','drop','postproof','postlive')
fence=('prefull','premap','hold','precache','flush','postcache','drop','postfull','postmap')
def sub(n,old,new):
 q=a.out/n;s=q.read_text();assert s.count(old)==1,(n,old[:150],s.count(old));q.write_text(s.replace(old,new))
names=[f'{scope}_{field}'for scope,fields in (('req',request),('fence',fence))for field in fields]
anchor='    u64 direct_flush_attempts,direct_fences,direct_acks,direct_implicit;'
sub('vfs.c',anchor,anchor+'\n'+''.join(f'    u64 wg_{n}_ns,wg_{n}_calls;\n'for n in names).rstrip())
# Inclusive call-site timers are distinct categories. typeof does not evaluate
# these scalar expressions; the statement expression executes each exactly once.
m='''#define WG_TIME(m,n,e) ({ u64 _wg_t=ktime_get_ns(); typeof(e) _wg_r=(e); \\
    (m)->wg_##n##_ns+=ktime_get_ns()-_wg_t; (m)->wg_##n##_calls++; _wg_r; })
#define WG_TIME_VOID(m,n,e) do { u64 _wg_t=ktime_get_ns(); (e); \\
    (m)->wg_##n##_ns+=ktime_get_ns()-_wg_t; (m)->wg_##n##_calls++; } while(0)
'''
q=a.out/'group.h';original=q.read_text();split=original.index('static ssize_t wdio_write(');end=original.index('static int wdio_fence_locked(',split)
head,wr,fs=original[:split],original[split:end],original[end:]
def replace(s,old,new):
 assert s.count(old)==1,(old[:150],s.count(old))
 return s.replace(old,new)
def wrap(s,scope,field,expr):
 return replace(s,expr,f'WG_TIME(mnt,{scope}_{field},{expr})')
wr=wrap(wr,'req','preproof','wg_request_proof(inode,opening)')
wr=wrap(wr,'req','prelive','wdio_prove(p,false)')
wr=wrap(wr,'req','hold','wdio_dev_hold(p,&dev)')
wr=wrap(wr,'req','iomap','iomap_dio_rw(iocb,from,&wdio_ops,&wdio_hook_ops,IOMAP_DIO_FORCE_WAIT|IOMAP_DIO_FSBLOCK_ALIGNED|IOMAP_DIO_OVERWRITE_ONLY,p,0)')
wr=wrap(wr,'req','hook','wdio_hook_finish(p,rc)')
wr=wrap(wr,'req','cache','wdio_dev_valid(p,&dev)')
wr=replace(wr,'    wdio_dev_drop(&dev);\n    mutex_lock(&mnt->write_lock);','    WG_TIME_VOID(mnt,req_drop,wdio_dev_drop(&dev));\n    mutex_lock(&mnt->write_lock);')
wr=wrap(wr,'req','postproof','wg_request_proof(inode,false)')
wr=wrap(wr,'req','postlive','wdio_prove(p,true)')
# Keep both independent full proof calls, first before and second after actual
# flush. Keep every independently verified physical page and cache-range check.
a1='rc=wdio_full(inode);if(rc)goto fail;';assert fs.count(a1)==2
fs=fs.replace(a1,'rc=WG_TIME(mnt,fence_prefull,wdio_full(inode));if(rc)goto fail;',1)
fs=replace(fs,a1,'rc=WG_TIME(mnt,fence_postfull,wdio_full(inode));if(rc)goto fail;')
fs=wrap(fs,'fence','premap','wg_fence_map(inode,p,false)')
fs=wrap(fs,'fence','postmap','wg_fence_map(inode,p,true)')
fs=wrap(fs,'fence','hold','wdio_dev_hold(p,&dev)')
a2='wg_cache_valid(p,&dev,g)';assert fs.count(a2)==2
fs=fs.replace(a2,'WG_TIME(mnt,fence_precache,wg_cache_valid(p,&dev,g))',1)
# The first expression now contains the same spelling; replace the second
# through the exact original outer conditional instead.
fs=replace(fs,'if(!wg_cache_valid(p,&dev,g))rc=-EUCLEAN;','if(!WG_TIME(mnt,fence_postcache,wg_cache_valid(p,&dev,g)))rc=-EUCLEAN;')
fs=wrap(fs,'fence','flush','blkdev_issue_flush(p->bdev)')
fs=replace(fs,'    wdio_dev_drop(&dev);if(rc)goto fail;','    WG_TIME_VOID(mnt,fence_drop,wdio_dev_drop(&dev));if(rc)goto fail;')
q.write_text(head+m+wr+fs+'\n#undef WG_TIME\n#undef WG_TIME_VOID\n')
def print_line(scope,tag,fields):
 parts=[(f'{field}_ns',f'mount->wg_{scope}_{field}_ns')for field in fields]+[(f'{field}_calls',f'mount->wg_{scope}_{field}_calls')for field in fields]
 fmt=' '.join(k+'=%llu'for k,_ in parts)
 return '            pr_info("'+tag+' '+fmt+'\\n",\n                '+',\n                '.join(v for _,v in parts)+');\n'
anchor='            pr_info("DIRECT_GROUP bounded='
sub('vfs.c',anchor,print_line('req','DIRECT_GROUP_REQ_PHASE',request)+print_line('fence','DIRECT_GROUP_FENCE_PHASE',fence)+anchor)
changed={n for n,d in base.items()if sha(a.out/n)!=d}
assert changed=={'vfs.c','group.h'},changed
print(json.dumps(dict(base=base,staged={str(q.relative_to(a.out)):sha(q)for q in sorted(a.out.rglob('*'))if q.is_file()}),indent=2))

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Measurement-only, separately built physically RO V2 direct-read stage."""
import argparse,hashlib,json,shutil
from pathlib import Path
H=Path(__file__).resolve().parent;p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();sha=lambda q:hashlib.sha256(q.read_bytes()).hexdigest()
manifest=H.parent/'standard-ro-iomap'/'staged-sources.json'
assert sha(manifest)=='94e5ae28dd18d450ee5002e2dc7025bc88c848424ed22670246e735050eefca1'
base=json.loads(manifest.read_text())['staged'];assert not a.out.exists()
for file,digest in base.items():
 q=a.base/file;assert q.is_file()and not q.is_symlink()and sha(q)==digest,file
for file in base:
 q=a.out/file;q.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(a.base/file,q)
def sub(n,old,new):
 p=a.out/n;s=p.read_text();assert s.count(old)==1,(n,old[:120],s.count(old));p.write_text(s.replace(old,new))
v='vfs.c';h='ro_iomap.h'
sub(v,'atomic64_t rdio_calls,rdio_pages,rdio_maps,rdio_errors,rdio_declined,rdio_completed,rdio_bytes;',
 'atomic64_t rdio_calls,rdio_pages,rdio_maps,rdio_errors,rdio_declined,rdio_completed,rdio_bytes;\n    atomic64_t rdio_alloc_ns,rdio_pre_lock_ns,rdio_pre_prove_ns,rdio_io_ns,rdio_post_lock_ns,rdio_post_prove_ns;')
sub(h,'    ssize_t rc;\n    atomic64_inc(&mnt->rdio_calls);','    ssize_t rc;u64 t;\n    atomic64_inc(&mnt->rdio_calls);')
sub(h,'    p=kzalloc(sizeof(*p),GFP_NOFS);if(!p){rc=-ENOMEM;goto refused;}\n    inode_lock_shared(inode);\n    mutex_lock(&mnt->write_lock);',
 '''    t=ktime_get_ns();p=kzalloc(sizeof(*p),GFP_NOFS);atomic64_add(ktime_get_ns()-t,&mnt->rdio_alloc_ns);if(!p){rc=-ENOMEM;goto refused;}
    t=ktime_get_ns();inode_lock_shared(inode);
    mutex_lock(&mnt->write_lock);atomic64_add(ktime_get_ns()-t,&mnt->rdio_pre_lock_ns);''')
sub(h,'    rc=rdio_prove(p,false);if(rc)goto pre_fail;','    t=ktime_get_ns();rc=rdio_prove(p,false);atomic64_add(ktime_get_ns()-t,&mnt->rdio_pre_prove_ns);if(rc)goto pre_fail;')
sub(h,'    rc=iomap_dio_rw(iocb,to,&rdio_ops,NULL,IOMAP_DIO_FORCE_WAIT|IOMAP_DIO_FSBLOCK_ALIGNED,p,0);\n    mutex_lock(&mnt->write_lock);\n    if(rdio_prove(p,true))rc=-EUCLEAN;',
 '''    t=ktime_get_ns();rc=iomap_dio_rw(iocb,to,&rdio_ops,NULL,IOMAP_DIO_FORCE_WAIT|IOMAP_DIO_FSBLOCK_ALIGNED,p,0);atomic64_add(ktime_get_ns()-t,&mnt->rdio_io_ns);
    t=ktime_get_ns();mutex_lock(&mnt->write_lock);atomic64_add(ktime_get_ns()-t,&mnt->rdio_post_lock_ns);
    t=ktime_get_ns();if(rdio_prove(p,true))rc=-EUCLEAN;atomic64_add(ktime_get_ns()-t,&mnt->rdio_post_prove_ns);''')
sub(v,'atomic64_read(&mount->rdio_errors),atomic64_read(&mount->rdio_declined),atomic64_read(&mount->rdio_completed),atomic64_read(&mount->rdio_bytes));',
 '''atomic64_read(&mount->rdio_errors),atomic64_read(&mount->rdio_declined),atomic64_read(&mount->rdio_completed),atomic64_read(&mount->rdio_bytes));
        pr_info("RO_IOMAP_PHASE alloc_ns=%lld pre_lock_ns=%lld pre_prove_ns=%lld io_ns=%lld post_lock_ns=%lld post_prove_ns=%lld\\n",
            atomic64_read(&mount->rdio_alloc_ns),atomic64_read(&mount->rdio_pre_lock_ns),atomic64_read(&mount->rdio_pre_prove_ns),
            atomic64_read(&mount->rdio_io_ns),atomic64_read(&mount->rdio_post_lock_ns),atomic64_read(&mount->rdio_post_prove_ns));''')
assert sha(a.out/'standard_kernel.h')==base['standard_kernel.h'] and sha(a.out/'pool_map.h')==base['pool_map.h']
print(json.dumps(dict(base=base,staged={str(q.relative_to(a.out)):sha(q)for q in sorted(a.out.rglob('*'))if q.is_file()}),indent=2))

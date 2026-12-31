#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate read-only iomap parent BIO observer stage, exact V2 RO prerequisite."""
import argparse,hashlib,json,shutil
from pathlib import Path
H=Path(__file__).resolve().parent;p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();sha=lambda q:hashlib.sha256(q.read_bytes()).hexdigest()
manifest=H.parent/'standard-ro-iomap'/'staged-sources.json'
assert sha(manifest)=='94e5ae28dd18d450ee5002e2dc7025bc88c848424ed22670246e735050eefca1';base=json.loads(manifest.read_text())['staged'];assert not a.out.exists()
for file,digest in base.items():
 q=a.base/file;assert q.is_file()and not q.is_symlink()and sha(q)==digest,file
for file in base:
 q=a.out/file;q.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(a.base/file,q)
def sub(n,old,new):
 p=a.out/n;s=p.read_text();assert s.count(old)==1,(n,old[:120],s.count(old));p.write_text(s.replace(old,new))
v='vfs.c';h='ro_iomap.h'
sub(v,'#include <linux/iomap.h>','#include <linux/iomap.h>\n#include <linux/spinlock.h>\n#include <linux/blk-crypto.h>')
sub(v,'atomic64_t rdio_calls,rdio_pages,rdio_maps,rdio_errors,rdio_declined,rdio_completed,rdio_bytes;',
 'atomic64_t rdio_calls,rdio_pages,rdio_maps,rdio_errors,rdio_declined,rdio_completed,rdio_bytes;\n    atomic64_t rh_submitted,rh_pages,rh_callbacks,rh_errors,rh_rejected,rh_protocol,rh_post,rh_user_partial,rh_cancelled,rh_wait_anomaly;')
sub(h,'struct rdio_plan {','''struct rdio_plan;
struct rdio_slot {
    struct rdio_plan *plan;
    struct bio *bio;
    void *old_private;
    bio_end_io_t *old_end;
    u32 mask;
    unsigned int bytes;
    bool done;
};
struct rdio_plan {''')
sub(h,'    u64 physical[RDIO_PAGES];','''    u64 physical[RDIO_PAGES];
    spinlock_t hook_lock;
    wait_queue_head_t hook_wait;
    struct rdio_slot slot[RDIO_PAGES];
    unsigned int slots,inflight,callbacks,next_page;
    u32 submitted,finished;
    bool protocol,io_error,waiting;''')
sub(h,'static const struct iomap_ops rdio_ops={.iomap_next=rdio_next};','static const struct iomap_ops rdio_ops={.iomap_next=rdio_next};\n#include "hook.h"')
sub(h,'    p=kzalloc(sizeof(*p),GFP_NOFS);if(!p){rc=-ENOMEM;goto refused;}','    p=kzalloc(sizeof(*p),GFP_NOFS);if(!p){rc=-ENOMEM;goto refused;}\n    spin_lock_init(&p->hook_lock);init_waitqueue_head(&p->hook_wait);')
sub(h,'    rc=iomap_dio_rw(iocb,to,&rdio_ops,NULL,IOMAP_DIO_FORCE_WAIT|IOMAP_DIO_FSBLOCK_ALIGNED,p,0);','    rc=iomap_dio_rw(iocb,to,&rdio_ops,&rdio_hook_ops,IOMAP_DIO_FORCE_WAIT|IOMAP_DIO_FSBLOCK_ALIGNED,p,0);\n    rc=rdio_hook_finish(p,rc);')
sub(v,'atomic64_read(&mount->rdio_errors),atomic64_read(&mount->rdio_declined),atomic64_read(&mount->rdio_completed),atomic64_read(&mount->rdio_bytes));',
 '''atomic64_read(&mount->rdio_errors),atomic64_read(&mount->rdio_declined),atomic64_read(&mount->rdio_completed),atomic64_read(&mount->rdio_bytes));
        pr_info("RO_IOMAP_BIO submitted=%lld pages=%lld callbacks=%lld errors=%lld rejected=%lld protocol=%lld post=%lld user_partial=%lld cancelled=%lld wait_anomaly=%lld\\n",
            atomic64_read(&mount->rh_submitted),atomic64_read(&mount->rh_pages),atomic64_read(&mount->rh_callbacks),
            atomic64_read(&mount->rh_errors),atomic64_read(&mount->rh_rejected),atomic64_read(&mount->rh_protocol),
            atomic64_read(&mount->rh_post),atomic64_read(&mount->rh_user_partial),atomic64_read(&mount->rh_cancelled),atomic64_read(&mount->rh_wait_anomaly));''')
shutil.copyfile(H/'hook.h',a.out/'hook.h')
assert sha(a.out/'standard_kernel.h')==base['standard_kernel.h'] and sha(a.out/'pool_map.h')==base['pool_map.h']
print(json.dumps(dict(base=base,staged={str(q.relative_to(a.out)):sha(q)for q in sorted(a.out.rglob('*'))if q.is_file()}),indent=2))

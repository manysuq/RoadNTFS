#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate scratch expected-copy comparison controls and post-drain metrics.
The ordinary exact-primary qualification uses the unmodified normal module."""
import argparse,hashlib,json,shutil
from pathlib import Path
H=Path(__file__).resolve().parent;p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--kind',choices=['metrics','control','census'],required=True);a=p.parse_args()
sha=lambda q:hashlib.sha256(q.read_bytes()).hexdigest();manifest=H.parent/'standard-direct-group-kernel'/'staged-sources.json';assert sha(manifest)=='78d7bcb86fd0daf6e4ad5de110d1be1e8c4110cb80a7faf0f7b4a4082464be86';base=json.loads(manifest.read_text())['staged'];assert not a.out.exists()
for n,d in base.items():
 q=a.base/n;assert q.is_file()and not q.is_symlink()and sha(q)==d,n
for n in base:
 q=a.out/n;q.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(a.base/n,q)
def sub(n,old,new):
 q=a.out/n;s=q.read_text();assert s.count(old)==1,(n,old[:60],s.count(old));q.write_text(s.replace(old,new))
sub('vfs.c','''        if(mount->direct_group){
            const struct wdio_group_work *g=mount->direct_group;''','''        if(mount->direct_group){
            const struct wdio_group_work *g=mount->direct_group;
            /* Read-only diagnostic snapshot after all work/fences. */
            pr_info("DIRECT_PRIMARY_CONTROL shadow=%u grouped=%u calls=%llu bytes=%llu ns=%llu pages=%llu hot=%llu fallback=%llu\\n",standard_control_shadow,standard_control_grouped,mount->control_calls,mount->control_bytes,mount->control_ns,mount->control_transport.pages,mount->control_transport.hot,mount->control_transport.fallback);
            pr_info("DIRECT_PRIMARY_CENSUS shadow=%u grouped=%u log_batch=%u calls=%llu hits=%llu full=%llu bytes=%llu ns=%llu pages=%llu hot=%llu fallback=%llu log_pages=%llu log_ns=%llu\\n",standard_validation_shadow,standard_grouped,standard_log_batch,mount->census_calls,mount->census_hits,mount->census_full,mount->census_bytes,mount->census_ns,mount->census_transport.pages,mount->census_transport.hot,mount->census_transport.fallback,mount->log_pages,mount->log_ns);''')
if a.kind=='control':
 sub('standard_kernel.h','''    return validation_span_impl(sb,SWAP_CTL,sw->control,CTL_BYTES,&mnt->control_transport);''','''    if(!standard_control_shadow&&mnt->direct_group&&mnt->direct_group->serial==1&&mnt->direct_group->requests==1){
        /* Solely a private wrong expected byte on the live final page.
         * All preceding pages still undergo original exact observation. */
        int rc=validation_span_impl(sb,SWAP_CTL,sw->control,CTL_BYTES-B,&mnt->control_transport);
        if(rc!=1)return rc;
        memcpy(sw->work.a,sw->control+CTL_BYTES-B,B);sw->work.a[B-1]^=1;
        rc=validation_span_impl(sb,SWAP_CTL+CTL_BYTES-B,sw->work.a,B,&mnt->control_transport);
        pr_err("DIRECT_PRIMARY_CONTROL_SCRATCH rc=%d\\n",rc);return rc;
    }
    return validation_span_impl(sb,SWAP_CTL,sw->control,CTL_BYTES,&mnt->control_transport);''')
elif a.kind=='census':
 sub('native_validation.h','''    mnt->census_transport.spans++;rc=validation_span_impl(sb,off,expected,count,&mnt->census_transport);''','''    mnt->census_transport.spans++;
    if(!standard_validation_shadow&&mnt->direct_group&&mnt->direct_group->serial==1&&mnt->direct_group->requests==2){
        /* First exact native extent during this fence; only private copy.
         * Keep primary result/coverage semantics and allow origin_audit to
         * take its ordinary slow revalidation/no-hit refusal path. */
        size_t prefix=(count-1)&~(size_t)4095,last=count-prefix;
        u8 *copy=kmemdup(expected+prefix,last,GFP_NOFS);
        if(!copy)return -ENOMEM;
        if(prefix){rc=validation_span_impl(sb,off,expected,prefix,&mnt->census_transport);if(rc!=1){kfree(copy);return rc;}}
        copy[last-1]^=1;
        rc=validation_span_impl(sb,off+prefix,copy,last,&mnt->census_transport);
        kfree(copy);pr_err("DIRECT_PRIMARY_CENSUS_SCRATCH rc=%d\\n",rc);return rc;
    }
    rc=validation_span_impl(sb,off,expected,count,&mnt->census_transport);''')
changed={'vfs.c'}|({'standard_kernel.h'}if a.kind=='control'else {'native_validation.h'}if a.kind=='census'else set())
assert all((sha(a.out/n)!=d)==(n in changed)for n,d in base.items())
print(json.dumps(dict(base=base,staged={str(q.relative_to(a.out)):sha(q)for q in sorted(a.out.rglob('*'))if q.is_file()}),indent=2))

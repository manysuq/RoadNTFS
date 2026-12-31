#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate live-native shadow of exact qualified V5 direct g1. No omitted proof."""
import argparse,hashlib,json,shutil
from pathlib import Path
H=Path(__file__).resolve().parent;p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
sha=lambda q:hashlib.sha256(q.read_bytes()).hexdigest()
manifest=H.parent/'standard-direct-g1'/'staged-sources.json';assert sha(manifest)=='b3f80d12aa9841f7014b9d8c30ab9c9bb52c2ba3c2c718933098ff05c2c51f87';base=json.loads(manifest.read_text())['staged'];assert not a.out.exists()
for n,d in base.items():
 q=a.base/n;assert q.is_file()and not q.is_symlink()and sha(q)==d,n
for n in base:
 q=a.out/n;q.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(a.base/n,q)
def sub(n,old,new):
 p=a.out/n;s=p.read_text();assert s.count(old)==1,(n,old[:150],s.count(old));p.write_text(s.replace(old,new))
v='vfs.c';h='direct_g1.h'
sub(v,'struct rntfs_sb {','''struct wdio_live_work {
    struct fragment_basis basis;
    u8 groups[2*RNTFS_SCRATCH],scratch[RNTFS_SCRATCH];
};
struct rntfs_sb {
    struct wdio_live_work *direct_live;
    u64 live_attempts,live_success,live_fail,live_reads,live_bytes,live_pages,live_poison;
    u64 live_ns,live_capture_ns,live_decode_ns,live_compare_ns;''')
sub('standard_kernel.h','    mutex_init(&mnt->direct_outer);mnt->direct_ready=true;return 0;',
 '''    mnt->direct_live=kvzalloc(sizeof(*mnt->direct_live),GFP_NOFS);
    if(!mnt->direct_live)return -ENOMEM;
    mutex_init(&mnt->direct_outer);mnt->direct_ready=true;return 0;''')
sub(v,'    kvfree(mnt->standard_work);mnt->standard_work=NULL;',
    '    kvfree(mnt->direct_live);mnt->direct_live=NULL;\n    kvfree(mnt->standard_work);mnt->standard_work=NULL;')
sub(h,'static int wdio_prove(struct wdio_plan *p,bool compare)',
    '#include "live_shadow.h"\nstatic int wdio_prove(struct wdio_plan *p,bool compare)')
sub(h,'    return 0;\n}\nstatic bool wdio_dev_valid',
    '    return wdio_live_shadow(p,compare);\n}\nstatic bool wdio_dev_valid')
sub(v,'        pr_info("DIRECT_G1_BIO submitted=',
 '''        pr_info("DIRECT_G1_LIVE attempts=%llu success=%llu fail=%llu reads=%llu bytes=%llu pages=%llu poison=%llu ns=%llu capture_ns=%llu decode_ns=%llu compare_ns=%llu\\n",
            mount->live_attempts,mount->live_success,mount->live_fail,mount->live_reads,mount->live_bytes,mount->live_pages,mount->live_poison,
            mount->live_ns,mount->live_capture_ns,mount->live_decode_ns,mount->live_compare_ns);
        pr_info("DIRECT_G1_BIO submitted=''')
shutil.copyfile(H/'live_shadow.h',a.out/'live_shadow.h')
assert all(sha(a.out/n)==d for n,d in base.items() if n not in (v,h,'standard_kernel.h'))
print(json.dumps(dict(base=base,staged={str(q.relative_to(a.out)):sha(q)for q in sorted(a.out.rglob('*'))if q.is_file()}),indent=2))

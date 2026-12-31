#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate diagnostic-only projection of the exact qualified V5 direct g1."""
import argparse,hashlib,json,shutil
from pathlib import Path
H=Path(__file__).resolve().parent;p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
sha=lambda q:hashlib.sha256(q.read_bytes()).hexdigest()
manifest=H.parent/'standard-direct-g1'/'staged-sources.json';assert sha(manifest)=='b3f80d12aa9841f7014b9d8c30ab9c9bb52c2ba3c2c718933098ff05c2c51f87';base=json.loads(manifest.read_text())['staged'];assert not a.out.exists()
for n,d in base.items():
 q=a.base/n;assert q.is_file()and not q.is_symlink()and sha(q)==d,n
for n in base:
 q=a.out/n;q.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(a.base/n,q)
def sub(n,old,new,count=1):
 p=a.out/n;s=p.read_text();assert s.count(old)==count,(n,old[:150],s.count(old));p.write_text(s.replace(old,new))
v='vfs.c';h='direct_g1.h'
sub(v,'    u64 direct_flush_attempts,direct_fences,direct_acks,direct_implicit;',
 '''    u64 direct_flush_attempts,direct_fences,direct_acks,direct_implicit;
    u64 dw_full_ns,dw_home_ns,dw_map_ns,dw_iomap_ns,dw_hook_ns,dw_flush_ns,dw_dev_pre_ns,dw_dev_post_ns;
    u64 dw_map_calls,dw_iomap_calls,dw_hook_calls,dw_flush_calls,dw_dev_pre_calls,dw_dev_post_calls;''')
sub(h,'struct standard_work *sw=mnt->standard_work;int rc;',
      'struct standard_work *sw=mnt->standard_work;int rc;u64 full_t=ktime_get_ns(),part_t;')
sub(h,'rc=standard_home(sb,sw);if(rc){',
      'part_t=ktime_get_ns();rc=standard_home(sb,sw);mnt->dw_home_ns+=ktime_get_ns()-part_t;if(rc){')
sub(h,'mnt->direct_full_checks++;return 0;',
      'mnt->direct_full_checks++;mnt->dw_full_ns+=ktime_get_ns()-full_t;return 0;')
sub(h,'struct rntfs_file_data *d=inode->i_private;unsigned int i,j;',
      'struct rntfs_file_data *d=inode->i_private;unsigned int i,j;u64 t=ktime_get_ns();')
sub(h,'    return 0;\n}\nstatic bool wdio_dev_valid',
      '    mnt->dw_map_calls++;mnt->dw_map_ns+=ktime_get_ns()-t;return 0;\n}\nstatic bool wdio_dev_valid')
sub(h,'size_t count=iov_iter_count(from);loff_t at=iocb->ki_pos;ssize_t rc;unsigned int noio;',
      'size_t count=iov_iter_count(from);loff_t at=iocb->ki_pos;ssize_t rc;unsigned int noio;u64 part_t;')
sub(h,'struct wdio_dev_lease dev={};int rc;unsigned int noio;',
      'struct wdio_dev_lease dev={};int rc;unsigned int noio;u64 part_t;')
sub(h,'rc=wdio_dev_hold(p,&dev);if(rc){',
      'part_t=ktime_get_ns();rc=wdio_dev_hold(p,&dev);mnt->dw_dev_pre_ns+=ktime_get_ns()-part_t;mnt->dw_dev_pre_calls++;if(rc){',2)
sub(h,'    rc=iomap_dio_rw(iocb,from,',
      '    part_t=ktime_get_ns();rc=iomap_dio_rw(iocb,from,')
sub(h,'    memalloc_noio_restore(noio);\n    if(rc<0)',
      '    mnt->dw_iomap_ns+=ktime_get_ns()-part_t;mnt->dw_iomap_calls++;memalloc_noio_restore(noio);\n    if(rc<0)')
sub(h,'    rc=wdio_hook_finish(p,rc);\n    if(!wdio_dev_valid',
      '    part_t=ktime_get_ns();rc=wdio_hook_finish(p,rc);mnt->dw_hook_ns+=ktime_get_ns()-part_t;mnt->dw_hook_calls++;\n    part_t=ktime_get_ns();if(!wdio_dev_valid')
sub(h,'    wdio_dev_drop(&dev); /* release before native metadata postproof */',
      '    wdio_dev_drop(&dev);mnt->dw_dev_post_ns+=ktime_get_ns()-part_t;mnt->dw_dev_post_calls++; /* release before native metadata postproof */')
sub(h,'mnt->direct_flush_attempts++;noio=memalloc_noio_save();rc=blkdev_issue_flush(p->bdev);memalloc_noio_restore(noio);',
      'mnt->direct_flush_attempts++;noio=memalloc_noio_save();part_t=ktime_get_ns();rc=blkdev_issue_flush(p->bdev);mnt->dw_flush_ns+=ktime_get_ns()-part_t;mnt->dw_flush_calls++;memalloc_noio_restore(noio);')
sub(h,'    if(!wdio_dev_valid(p,&dev))rc=-EUCLEAN;\n    wdio_dev_drop(&dev);',
      '    part_t=ktime_get_ns();if(!wdio_dev_valid(p,&dev))rc=-EUCLEAN;\n    wdio_dev_drop(&dev);mnt->dw_dev_post_ns+=ktime_get_ns()-part_t;mnt->dw_dev_post_calls++;')
sub(v,'        pr_info("DIRECT_G1_BIO submitted=',
      '''        pr_info("DIRECT_G1_PHASE full_ns=%llu home_ns=%llu census_ns=%llu control_ns=%llu census_calls=%llu census_hits=%llu census_full=%llu control_calls=%llu map_ns=%llu map_calls=%llu iomap_ns=%llu iomap_calls=%llu hook_ns=%llu hook_calls=%llu flush_ns=%llu flush_calls=%llu dev_pre_ns=%llu dev_pre_calls=%llu dev_post_ns=%llu dev_post_calls=%llu\\n",
            mount->dw_full_ns,mount->dw_home_ns,mount->census_ns,mount->control_ns,mount->census_calls,mount->census_hits,mount->census_full,mount->control_calls,
            mount->dw_map_ns,mount->dw_map_calls,mount->dw_iomap_ns,mount->dw_iomap_calls,mount->dw_hook_ns,mount->dw_hook_calls,
            mount->dw_flush_ns,mount->dw_flush_calls,mount->dw_dev_pre_ns,mount->dw_dev_pre_calls,mount->dw_dev_post_ns,mount->dw_dev_post_calls);
        pr_info("DIRECT_G1_BIO submitted=''')
assert all(sha(a.out/n)==d for n,d in base.items() if n not in (v,h))
print(json.dumps(dict(base=base,staged={str(q.relative_to(a.out)):sha(q)for q in sorted(a.out.rglob('*'))if q.is_file()}),indent=2))

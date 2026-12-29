#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate read-only native capture gate, staged from verified #74."""
import argparse,hashlib,importlib.util,json,shutil,re
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('std74',HERE.parent/'standard-exact-validation'/'stage.py')
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
def stage(out):
    origin=base.stage(out)
    def sub(name,old,new,n=1):
        p=out/name;s=p.read_text();assert s.count(old)==n,(name,old[:80],s.count(old),n);p.write_text(s.replace(old,new))
    v='vfs.c';s='standard_kernel.h';g='guest_swap_kernel.h'
    sub(v,'#define RNTFS_NAME "rntfsstdlab"','#define RNTFS_NAME "rntfscohort"')
    # #74 admission still runs before the supplemental read-only gate.
    sub(v,'rc=standard_mount(sb);if(rc)goto fail;','mutex_lock(&mount->write_lock);rc=standard_mount(sb);mutex_unlock(&mount->write_lock);if(rc)goto fail;')
    sub(s,'!extent_submit||!borrow_folios||sb_rdonly(sb)||bdev_read_only(sb->s_bdev)||\n       !mnt->experimental_overwrite','!extent_submit||!borrow_folios||!sb_rdonly(sb)||!bdev_read_only(sb->s_bdev)||\n       mnt->experimental_overwrite')
    sub(v,'if(!standard_data_only||!opt->experimental_overwrite||(fc->sb_flags&SB_RDONLY))return -EOPNOTSUPP;',
        'if(!standard_data_only||!opt->experimental_overwrite||!(fc->sb_flags&SB_RDONLY))return -EOPNOTSUPP;')
    sub(s,'static int standard_mount(struct super_block *sb)','#include "direct_capture_kernel.h"\nstatic int standard_mount(struct super_block *sb)')
    sub(s,'    pr_info("STANDARD_MOUNT native_initial=1 log_empty=1 metadata_immutable=1\\n");',
        '    rc=direct_mount_capture(sb,w);if(rc)return rc;\n    pr_info("DIRECT_RO_MOUNT native_initial=1 lab_readonly=1\\n");')
    # Retain exact #74 reads, but never allocate or activate typed writer.
    p=out/s;t=p.read_text();a=t.index('static int standard_setup(');b=t.index('static int standard_publish_locked(',a)
    t=t[:a]+'''static int standard_setup(struct super_block *sb)
{
    struct rntfs_sb *mnt=sb->s_fs_info;
    return sb_rdonly(sb)&&bdev_read_only(sb->s_bdev)&&mnt->standard_work&&mnt->census_valid==1?0:-EROFS;
}
'''+t[b:];p.write_text(t)
    p=out/s;t=p.read_text();a=t.index('static int standard_publish_locked(');b=t.index('static void standard_shutdown(',a)
    t=t[:a]+'''static int standard_publish_locked(struct inode *inode,struct rntfs_buffered_batch *batch)
{
    return -EROFS; /* no writer in the capture prerequisite */
}
'''+t[b:];p.write_text(t)
    sub(v,'S_IFREG | (number==((struct rntfs_sb *)sb->s_fs_info)->profile->id[0] ? 0644 : 0444)','S_IFREG | 0444')
    sub(v,'if((file->f_mode&FMODE_WRITE)&&(inode->i_ino!=mnt->profile->id[0]||\n       (file->f_flags&(O_APPEND|O_DIRECT|O_TRUNC))))return -EOPNOTSUPP;',
        'if(file->f_mode&FMODE_WRITE)return -EROFS;')
    sub(v,'static int __init rntfs_init(void) { int err=en_load();return err?err:register_filesystem(&rntfs_type); }',
        '''static int __init rntfs_init(void)
{
    int err=en_load();if(err)return err;
    err=direct_load();if(err)return err;
    err=register_filesystem(&rntfs_type);
    if(err)kvfree(direct_seed);
    return err;
}''')
    sub(v,'unregister_filesystem(&rntfs_type);','unregister_filesystem(&rntfs_type);\n    kvfree(direct_seed);')
    # Explicit name for the new, read-only module option and mount flag.
    for q in (out/v,out/s):q.write_text(q.read_text().replace('standard_data_only','standard_native_audit'))
    # All #74 raw metadata sinks remain fail-closed. Disable the old borrowed
    # DATA sink too, rather than relying only on the absent typed setup.
    p=out/'pool_map.h';t=p.read_text()
    m=re.search(r'(?m)^static int wf_data\([^;{}]*?\)\s*\{',t);assert m
    p.write_text(t[:m.end()]+'\n    return -EROFS; /* read-only cohort */'+t[m.end():])
    for n in ('direct_capture_kernel.h','direct_capture_ffi.rs'):shutil.copyfile(HERE/n,out/n)
    # Copy the pure module into its own namespace. no_std is a crate-level
    # attribute; the existing kernel parser crate already uses no_std.
    d=out/'direct_native';d.mkdir()
    for n in ('lib.rs','parent.rs','authority.rs','capture.rs'):
        content=(HERE.parent/'standard-direct-native'/n).read_text()
        if n=='lib.rs':
            assert content.count('#![no_std]')==1
            content=content.replace('#![no_std]','#![allow(dead_code,unreachable_pub)]')
        (d/n).write_text(content)
    p=out/'parser.rs';p.write_text(p.read_text()+'\n#[path="direct_native/lib.rs"]\nmod direct_native;\nmod direct_capture_ffi;\n')
    return {'baseline':origin,'staged':{str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.rglob('*'))if p.is_file()}}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path)
    print(json.dumps(stage(p.parse_args().out.absolute()),indent=2))


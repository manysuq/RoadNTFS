#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate, explicitly synthetic, dirty-gated native Direct Standard stage."""
import argparse,hashlib,importlib.util,json,shutil,tempfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m
base=load('writer74',HERE.parent/'standard-exact-validation'/'stage.py')
comparison=load('compare84',HERE.parent/'standard-direct-compare'/'stage.py')
def stage(out):
    origin=base.stage(out)
    # Reuse exact tested #84 pure capture/plan and strict comparison
    # adapter. The test-only RO loop is not part of this writer.
    with tempfile.TemporaryDirectory(prefix='rntfs-direct-stage-')as tmp:
        ro=Path(tmp)/'ro';proof=comparison.stage(ro)
        for n in ('direct_capture_ffi.rs','direct_capture_kernel.h','direct_compare_kernel.h'):
            shutil.copyfile(ro/n,out/n)
        shutil.copytree(ro/'direct_native',out/'direct_native')
    for n in ('direct_writer_ffi.rs','direct_writer_kernel.h'):shutil.copyfile(HERE/n,out/n)
    def sub(name,old,new,n=1):
        p=out/name;s=p.read_text();assert s.count(old)==n,(name,old[:90],s.count(old),n);p.write_text(s.replace(old,new))
    v='vfs.c';s='standard_kernel.h';g='guest_swap_kernel.h';c='direct_capture_kernel.h';q='direct_compare_kernel.h'
    sub(v,'#define RNTFS_NAME "rntfsstdlab"','#define RNTFS_NAME "rntfsdirectstd"')
    sub(v,'    struct standard_work *standard_work;','    struct standard_work *standard_work;\n    struct direct_state *direct_state;')
    sub(v,'rc=standard_mount(sb);if(rc)goto fail;','mutex_lock(&mount->write_lock);rc=standard_mount(sb);mutex_unlock(&mount->write_lock);if(rc)goto fail;')
    sub(v,'    kvfree(mnt->standard_work);mnt->standard_work=NULL;',
        '    direct_free(mnt);kvfree(mnt->standard_work);mnt->standard_work=NULL;')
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
    # The original RTL5 pin and control FILE binding stay in place. Only
    # this explicit new mode defers raw current guard equality to #82
    # full clean admission and cross-pins the original immutable seed.
    sub(v,''' for(at=0;at<2;at++){
  rc=rntfs_read_disk(sb,at?candidate->mm:candidate->dm,file,EN_B);
  if(rc||memcmp(file,candidate->guards+at*EN_B,EN_B)){rc=rc?rc:-EOPNOTSUPP;goto out;}
 }''',
        ''' /* Direct full clean guard admission and cross-pin are mandatory
  * before standard_setup can activate the only writer. Original
  * enrollment digest/component identity remains verified above. */''')
    sub(v,'if(false){ /* Standard intentionally freezes SI. */','if(mnt->typed_ready){')
    sub(v,'if(false){struct rntfs_dirtystamp mark=','if(mnt->typed_ready){struct rntfs_dirtystamp mark=')
    sub(g,'    WRITE_ONCE(data->write_verified,true);',
        '''    if(mnt->time_call.rank==U64_MAX){rc=-EOVERFLOW;goto out;}
    rc=rntfs_ticks(current_time(inode),&mnt->time_call.ticks);if(rc)goto out;
    ++mnt->time_call.rank;
    WRITE_ONCE(data->write_verified,true);''')
    for p in (out/v,out/s):p.write_text(p.read_text().replace('standard_data_only','standard_native_direct'))
    # The initial native seed and explicit hermetic synthetic-writer grant
    # are trusted initramfs files, not media claims or hardware capability.
    sub(c,'static u8 direct_pin[SHA256_DIGEST_SIZE] __ro_after_init;',
        'static u8 direct_pin[SHA256_DIGEST_SIZE] __ro_after_init;\nstatic bool direct_rw_grant __ro_after_init;')
    sub(c,'    u8 digest[SHA256_DIGEST_SIZE];int rc;',
        '''    u8 digest[SHA256_DIGEST_SIZE],grant[16];int rc;
    rc=direct_read_initramfs("/roadntfs-direct-rw-lab",grant,sizeof(grant));
    if(rc)return rc;
    if(memcmp(grant,"DIRECT-NTFS-LAB1",sizeof(grant)))return -EKEYREJECTED;
    direct_rw_grant=true;''')
    sub(c,'int rntfs_direct_locked_read(void *ctx,u64 off,u8 *out,size_t count);',
        '''static bool direct_lab_rw(struct super_block *sb)
{
    struct rntfs_sb *mnt=sb->s_fs_info;
    return standard_native_direct&&direct_rw_grant&&mnt&&mnt->profile&&mnt->experimental_overwrite&&
        !sb_rdonly(sb)&&!bdev_read_only(sb->s_bdev)&&PAGE_SIZE==B&&sb->s_blocksize==B&&
        bdev_nr_bytes(sb->s_bdev)==SWAP_VOLUME&&bdev_logical_block_size(sb->s_bdev)==512&&
        bdev_physical_block_size(sb->s_bdev)==B&&!strcmp(sb->s_bdev->bd_disk->disk_name,"vda")&&
        disk_to_dev(sb->s_bdev->bd_disk)->parent&&
        !strcmp(dev_driver_string(disk_to_dev(sb->s_bdev->bd_disk)->parent),"virtio_blk");
}
int rntfs_direct_locked_read(void *ctx,u64 off,u8 *out,size_t count);''')
    sub(c,'if(!sb_rdonly(sb)||!bdev_read_only(sb->s_bdev)||!out||!count||',
        'if(!direct_lab_rw(sb)||!out||!count||')
    p=out/c;t=p.read_text();i=t.index('static int direct_mount_capture(');p.write_text(t[:i]+'#include "direct_writer_kernel.h"\n')
    sub(q,'if(!sb_rdonly(sb)||!bdev_read_only(sb->s_bdev)||PAGE_SIZE!=4096||sb->s_blocksize!=4096||',
          'if(!direct_lab_rw(sb)||PAGE_SIZE!=4096||sb->s_blocksize!=4096||')
    p=out/q;t=p.read_text();i=t.index('static int direct_compare_experiment(');t=t[:i];t=t.replace('static unsigned int direct_compare_rounds=64;\nmodule_param(direct_compare_rounds,uint,0400);\n','');p.write_text(t)
    # Keep boot and native control exact; the new complete live gate
    # does actual changed-home/guard comparison prior to old canonical
    # #74 substitutions. Don't silently accept a changed FILE or USA.
    sub(s,'struct typed_work *w=&sw->work;bool clean=false;int rc;',
        'struct typed_work *w=&sw->work;int rc;')
    sub(s,'''    rc=home_check(sb,w,swap_initial_groups,swap_initial_groups,false);if(rc)return rc;
    rc=guard_check(sb,w,false,true,&clean);
    return rc?rc:clean?0:-EUCLEAN;''',
        '    return 0; /* full direct current admission proves known guard and FILE shapes */')
    sub(s,'static int standard_mount(struct super_block *sb)','#include "direct_capture_kernel.h"\nstatic int standard_mount(struct super_block *sb)')
    sub(s,'    rc=standard_controls(sb,sw,true);if(rc)return rc;\n    rc=origin_audit(sb,w);if(rc)return rc;',
        '''    rc=standard_controls(sb,sw,true);if(rc)return rc;
    rc=direct_mount_capture(sb,w);if(rc)return rc;
    rc=origin_audit(sb,w);if(rc)return rc;''')
    sub(s,'    pr_info("STANDARD_MOUNT native_initial=1 log_empty=1 metadata_immutable=1\\n");',
        '    pr_info("DIRECT_STANDARD_MOUNT log_empty=1 native_exact=1 synthetic_only=1\\n");')
    sub(s,'!mnt->standard_work||mnt->census_valid!=1)return -EOPNOTSUPP;',
        '!mnt->standard_work||!mnt->direct_state||mnt->census_valid!=1)return -EOPNOTSUPP;')
    sub(s,'    if(!mnt->buffered_work||!mnt->redo_scratch||!mnt->extent_io)return -ENOMEM;',
        '''    mnt->time_folio=kvcalloc(PS_N,sizeof(*mnt->time_folio),GFP_NOFS);
    if(!mnt->buffered_work||!mnt->redo_scratch||!mnt->extent_io||!mnt->time_folio)return -ENOMEM;''')
    sub(s,'    struct typed_work *w;size_t i;int rc;',
        '    struct typed_work *w;struct direct_state *d=mnt->direct_state;size_t i;u64 rank,ticks;int rc;')
    sub(s,'if(!sw||!batch->borrowed||','if(!sw||!d||!batch->borrowed||')
    sub(s,'    w=&sw->work;\n    rc=standard_home(sb,sw);if(rc)return rc;',
        '''    w=&sw->work;
    rc=direct_live_compare(sb);if(rc)return rc;
    rc=standard_home(sb,sw);if(rc)return rc;''')
    sub(s,'''    mnt->standard_admitted=batch;
    rc=wf_data(sb,mnt->range_side,batch);
    mnt->standard_admitted=NULL;
    if(rc)return rc;
    rc=fence(sb);if(rc)return rc;
    return 0;''',
        '''    rank=batch->time_batch.rank;ticks=batch->time_batch.ticks;
    if(!rank||!ticks)return -EUCLEAN;
    if(rank<d->published_rank){rank=d->published_rank;ticks=d->published_ticks;}
    /* Native dirty marker pair must be stable before first DATA write.
     * Both candidates are exact from the actual current cohort. */
    if(!d->dirty){
        rc=direct_prepare(sb,DIRECT_DIRTY,0);if(rc)return rc;
        rc=direct_apply(sb,DIRECT_DIRTY);if(rc)return rc;
    }
    rc=direct_prepare(sb,DIRECT_TIMES,ticks);if(rc)return rc;
    mnt->standard_admitted=batch;
    rc=wf_data(sb,mnt->range_side,batch);
    mnt->standard_admitted=NULL;
    if(rc)return rc;
    /* All DATA completions precede native SI/FN + I30 checked
     * completion and checked device flush, then exact postimage readback. */
    rc=direct_apply(sb,DIRECT_TIMES);if(rc)return rc;
    d->published_rank=rank;d->published_ticks=ticks;return 0;''')
    sub(s,'    if(mnt->write_failed)rc=-EIO;\n    pin=mnt->typed_pin;',
        '''    if(mnt->write_failed)rc=-EIO;
    if(!rc&&mnt->direct_state&&mnt->direct_state->dirty){
        rc=direct_live_compare(sb);
        if(!rc)rc=standard_home(sb,mnt->standard_work);
        if(!rc)rc=standard_controls(sb,mnt->standard_work,false);
        if(!rc)rc=origin_audit(sb,&mnt->standard_work->work);
        if(!rc)rc=direct_prepare(sb,DIRECT_CLEAN,0);
        if(!rc)rc=direct_apply(sb,DIRECT_CLEAN);
    }
    if(rc){rntfs_latch_write_failed_locked(mnt);pr_err("DIRECT_UNCLEAN_SHUTDOWN=%d\\n",rc);}
    direct_summary(mnt,rc);
    pin=mnt->typed_pin;''')
    p=out/'parser.rs';p.write_text(p.read_text()+'\n#[path="direct_native/lib.rs"]\nmod direct_native;\nmod direct_capture_ffi;\nmod direct_writer_ffi;\n')
    return {'baseline':origin,'comparison':proof,'staged':{str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.rglob('*'))if p.is_file()}}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path)
    print(json.dumps(stage(p.parse_args().out.absolute()),indent=2))


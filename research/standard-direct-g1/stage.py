#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate conditional NORMAL synthetic WRITE-only direct g1 experiment.
The exact last qualified Standard admission is copied; production untouched.
No default promotion. No strict protection/crash atomicity claim."""
import argparse,hashlib,json,shutil,re
from pathlib import Path
H=Path(__file__).resolve().parent
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
sha=lambda q:hashlib.sha256(q.read_bytes()).hexdigest()
manifest=H/'base-sources.json'
assert sha(manifest)=='9bde4dd46b75293c0197aba89fdf057f16395ad31aa103df6d460e9c84f6c4c8'
base=json.loads(manifest.read_text())['candidate'];assert not a.out.exists()
for file,digest in base.items():
 q=a.base/file;assert q.is_file()and not q.is_symlink()and sha(q)==digest,file
for file in base:
 q=a.out/file;q.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(a.base/file,q)
def sub(n,old,new):
 p=a.out/n;s=p.read_text();assert s.count(old)==1,(n,old[:120],s.count(old));p.write_text(s.replace(old,new))
def body(n,signature,new):
 p=a.out/n;s=p.read_text();m=re.search(r'^'+re.escape(signature)+r'[^\n]*\n\{',s,re.M)
 assert m,(n,signature)
 # Function close at column zero, nested braces indented by the pinned base.
 e=s.index('\n}',m.end())+2
 p.write_text(s[:m.end()]+'\n'+new+'\n}'+s[e:])
v='vfs.c'
sub(v,'#include <linux/bio.h>','#include <linux/bio.h>\n#include <linux/iomap.h>\n#include <linux/spinlock.h>\n#include <linux/blk-crypto.h>')
sub(v,'#define RNTFS_NAME "rntfsstdlab"','#define RNTFS_NAME "rntfsdirectg1"\nstatic bool standard_direct_g1;\nmodule_param(standard_direct_g1,bool,0400);')
sub(v,'struct rntfs_sb {','''struct rntfs_sb {
    bool direct_ready,direct_closing,direct_pending;
    struct mutex direct_outer;
    struct inode *direct_pin;
    u64 direct_seq,direct_durable,direct_start,direct_end,direct_phys[32];
    unsigned int direct_nr;
    u64 direct_full_checks,direct_cache_pre,direct_cache_post,direct_completed,direct_bytes,direct_errors;
    u64 direct_flush_attempts,direct_fences,direct_acks,direct_implicit;
    atomic64_t wh_submitted,wh_pages,wh_callbacks,wh_errors,wh_rejected,wh_protocol,wh_post,wh_user_partial,wh_cancelled,wh_wait_anomaly;''')
sub(v,'struct rntfs_context {','struct rntfs_context {\n    bool direct_requested;')
sub(v,'static const struct address_space_operations rntfs_aops;','static const struct address_space_operations rntfs_aops;\nstatic const struct address_space_operations wdio_target_aops;')
sub(v,'}else inode->i_mapping->a_ops=&rntfs_aops;',
    '}else inode->i_mapping->a_ops=(mnt->direct_ready&&number==mnt->profile->id[0])?&wdio_target_aops:&rntfs_aops;')
sub(v,'#include "guest_swap_kernel.h"','#include "guest_swap_kernel.h"\n#include "direct_g1.h"')
# Retain unreachable old code to keep the already large staged cohort traceable.
sub(v,'    return typed_buffered_write_iter(iocb,from);','    return wdio_write(iocb,from);')
sub(v,'static int rntfs_fsync(struct file *file, loff_t start, loff_t end, int datasync)\n{','''static int rntfs_fsync(struct file *file, loff_t start, loff_t end, int datasync)
{
    return wdio_fsync(file,start,end,datasync);''')
sub(v,'static int rntfs_file_setattr(struct mnt_idmap *idmap, struct dentry *dentry,\n                             struct iattr *attr)\n{','''static int rntfs_file_setattr(struct mnt_idmap *idmap, struct dentry *dentry,
                             struct iattr *attr)
{
    return -EOPNOTSUPP;''')
sub(v,'static const struct address_space_operations rntfs_aops = {','''/* Target pagecache cannot be filled or dirtied through any exposed path. */
static int wdio_forbid_read_folio(struct file *file,struct folio *folio)
{
    folio_unlock(folio);return -EOPNOTSUPP;
}
static const struct address_space_operations wdio_target_aops = {
    .read_folio=wdio_forbid_read_folio,
};
static const struct address_space_operations rntfs_aops = {''')
sub(v,'\t.create = rntfs_create,\n\t.mkdir = rntfs_mkdir,\n\t.rmdir = rntfs_rmdir,\n\t.unlink = rntfs_unlink,\n\t.link = rntfs_link_entry,\n\t.rename = rntfs_rename,\n','')
body(v,'static int rntfs_open_file(','''    struct rntfs_sb *mnt=inode->i_sb->s_fs_info;int rc;
    if(!mnt->profile)return -EUCLEAN;
    if(inode->i_ino==mnt->profile->id[0]){
        if(!(file->f_mode&FMODE_WRITE)||(file->f_mode&FMODE_READ)||!(file->f_flags&O_DIRECT)||
           file->f_flags&(O_APPEND|O_TRUNC|O_SYNC|O_DSYNC))return -EOPNOTSUPP;
        mutex_lock(&mnt->write_lock);
        rc=mnt->write_failed?-EIO:wdio_identity(inode)?0:-EUCLEAN;
        mutex_unlock(&mnt->write_lock);if(rc)return rc;
        file->f_mode|=FMODE_CAN_ODIRECT;
    }else return -EOPNOTSUPP;
    return generic_file_open(inode,file);''')
sub(v,'static ssize_t rntfs_read_iter(struct kiocb *iocb, struct iov_iter *to)\n{','''static ssize_t rntfs_read_iter(struct kiocb *iocb, struct iov_iter *to)
{
    if(file_inode(iocb->ki_filp)->i_ino==((struct rntfs_sb *)file_inode(iocb->ki_filp)->i_sb->s_fs_info)->profile->id[0])return -EOPNOTSUPP;''')
sub(v,'\t.fsync = rntfs_fsync,','\t.fsync = rntfs_fsync,\n    .fadvise=wdio_fadvise,')
sub(v,'static int rntfs_redo_sync_fs(struct super_block *sb, int wait)\n{','''static int rntfs_redo_sync_fs(struct super_block *sb, int wait)
{
    return wdio_sync_fs(sb,wait);''')
sub(v,'static int rntfs_redo_freeze(struct super_block *sb)\n{','''static int rntfs_redo_freeze(struct super_block *sb)
{
    return -EOPNOTSUPP;''')
sub(v,'    if(mnt&&mnt->typed_ready)standard_shutdown(sb);','    wdio_shutdown(sb);\n    if(mnt&&mnt->typed_ready)standard_shutdown(sb);')
sub(v,'static void rntfs_put_super(struct super_block *sb)\n{\n\tstruct rntfs_sb *mount = sb->s_fs_info;\n\tif (mount) {','''static void rntfs_put_super(struct super_block *sb)
{
    struct rntfs_sb *mount = sb->s_fs_info;
    if(mount){
        pr_info("DIRECT_G1_SUMMARY completed=%llu bytes=%llu seq=%llu durable=%llu pending=%u flush_attempts=%llu fences=%llu acks=%llu implicit=%llu full=%llu cache_pre=%llu cache_post=%llu errors=%llu\\n",
            mount->direct_completed,mount->direct_bytes,mount->direct_seq,mount->direct_durable,mount->direct_pending,
            mount->direct_flush_attempts,mount->direct_fences,mount->direct_acks,mount->direct_implicit,
            mount->direct_full_checks,mount->direct_cache_pre,mount->direct_cache_post,mount->direct_errors);
        pr_info("DIRECT_G1_BIO submitted=%lld pages=%lld callbacks=%lld errors=%lld rejected=%lld protocol=%lld post=%lld user_partial=%lld cancelled=%lld wait_anomaly=%lld\\n",
            atomic64_read(&mount->wh_submitted),atomic64_read(&mount->wh_pages),atomic64_read(&mount->wh_callbacks),
            atomic64_read(&mount->wh_errors),atomic64_read(&mount->wh_rejected),atomic64_read(&mount->wh_protocol),
            atomic64_read(&mount->wh_post),atomic64_read(&mount->wh_user_partial),atomic64_read(&mount->wh_cancelled),atomic64_read(&mount->wh_wait_anomaly));''')
sub(v,'    if(!standard_data_only||!opt->experimental_overwrite||(fc->sb_flags&SB_RDONLY))return -EOPNOTSUPP;',
    '    if(!standard_data_only||!standard_direct_g1||!opt->experimental_overwrite||!opt->direct_requested||\n       opt->standard_normal_shadow_requested||opt->standard_normal_fast_requested||(fc->sb_flags&SB_RDONLY))return -EOPNOTSUPP;')
sub(v,'    mnt = sb->s_fs_info;\n    if(mnt->standard_normal_shadow_requested','    mnt = sb->s_fs_info;\n    if(!opt->filled_super||!mnt->direct_ready){dput(fc->root);fc->root=NULL;deactivate_locked_super(sb);return -EBUSY;}\n    if(mnt->standard_normal_shadow_requested')
body(v,'static int rntfs_parse_param(','''    struct rntfs_context *opt=fc->fs_private;
    /* Preserve generic VFS source handling, no other unknown mode. */
    if(!strcmp(p->key,"source"))return -ENOPARAM;
    if(p->type!=fs_value_is_flag)return -EINVAL;
    if(!strcmp(p->key,"standard_direct_g1_no_raw_metadata_writers")){opt->direct_requested=true;return 0;}
    if(!strcmp(p->key,"standard_data_only")){opt->experimental_overwrite=true;return 0;}
    return -EOPNOTSUPP;''')
sub(v,'mount->typed_ready ? "EXPERIMENTAL Standard fixed allocated DATA only" :',
    'mount->direct_ready ? "EXPERIMENTAL NORMAL synthetic direct fixed DATA g1" :\n        mount->typed_ready ? "EXPERIMENTAL Standard fixed allocated DATA only" :')
# Keep exact initial native Standard admission; enable no old writer, no old
# session authority or workqueue. Grouped comparators remain independently
# optional exact comparators, not byte-check shortcuts.
body('standard_kernel.h','static int standard_setup(','''    struct rntfs_sb *mnt=sb->s_fs_info;
    if(!standard_direct_g1||census_mode!=2||joint_s_layout!=2||sb_rdonly(sb)||bdev_read_only(sb->s_bdev)||!mnt->standard_work||
       mnt->census_valid!=1||mnt->census_disabled||mnt->standard_normal_shadow_requested||
       mnt->standard_normal_fast_requested||mnt->standard_session_shadow||mnt->typed_ready||
       mnt->journal||mnt->redo||mnt->redo_async||mnt->redo_buffered)return -EOPNOTSUPP;
    mutex_init(&mnt->direct_outer);mnt->direct_ready=true;return 0;''')
sub('standard_kernel.h','static int standard_publish_locked(struct inode *inode,struct rntfs_buffered_batch *batch)\n{',
    'static int standard_publish_locked(struct inode *inode,struct rntfs_buffered_batch *batch)\n{\n    return -EROFS;')
sub('standard_kernel.h','if(!mnt->typed_ready||!standard_control_grouped','if((!mnt->typed_ready&&!mnt->direct_ready)||!standard_control_grouped')
sub('native_validation.h','return standard_grouped&&mnt->typed_ready;','return standard_grouped&&(mnt->typed_ready||mnt->direct_ready);')
sub('native_validation.h','if(!mnt->typed_ready||!standard_grouped||','if((!mnt->typed_ready&&!mnt->direct_ready)||!standard_grouped||')
sub('guest_swap_kernel.h','if(!mnt->typed_ready&&!rc&&mode==2)','if(!mnt->typed_ready&&!mnt->direct_ready&&!rc&&mode==2)')
sub('guest_swap_kernel.h','if(mnt->typed_ready){\n        mnt->census_ns','if(mnt->typed_ready||mnt->direct_ready){\n        mnt->census_ns')
sub('guest_swap_kernel.h','(mnt->typed_ready&&stats[4]!=1)','((mnt->typed_ready||mnt->direct_ready)&&stats[4]!=1)')
sub('pool_map.h','static int wf_data(struct super_block *sb,const u8 *view,const struct rntfs_buffered_batch *batch)\n{',
    'static int wf_data(struct super_block *sb,const u8 *view,const struct rntfs_buffered_batch *batch)\n{\n return -EROFS;')
for n in ('direct_g1.h','write_hook.h'):shutil.copyfile(H/n,a.out/n)
# Every Rust source and all other original C headers unchanged.
assert all(sha(a.out/n)==h for n,h in base.items() if n not in (v,'standard_kernel.h','native_validation.h','guest_swap_kernel.h','pool_map.h'))
print(json.dumps(dict(base=base,staged={str(q.relative_to(a.out)):sha(q)for q in sorted(a.out.rglob('*'))if q.is_file()}),indent=2))

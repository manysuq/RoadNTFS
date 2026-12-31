#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Extend exact previously qualified physically RO cohort, never Standard RW."""
import argparse,hashlib,json,shutil
from pathlib import Path
H=Path(__file__).resolve().parent
p=argparse.ArgumentParser(description=__doc__);p.add_argument('--frozen-ro-base',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
manifest=json.loads((H.parent/'standard-direct-capture'/'tested-sources.json').read_text());assert manifest['tested_commit']=='edc4486'
base=a.frozen_ro_base.resolve();out=a.out.absolute();assert not out.exists() and base.is_dir() and not a.frozen_ro_base.is_symlink()
for file,digest in manifest['files'].items():
 q=base/file;assert q.is_file() and not q.is_symlink() and sha(q)==digest,file
for file in manifest['files']:
 q=out/file;q.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(base/file,q)
def sub(n,old,new):
 q=out/n;s=q.read_text();assert s.count(old)==1,(n,old[:120],s.count(old));q.write_text(s.replace(old,new))
v='vfs.c'
sub(v,'#include <linux/errseq.h>','#include <linux/errseq.h>\n#include <linux/iomap.h>')
sub(v,'#define RNTFS_NAME "rntfscohort"','#define RNTFS_NAME "rntfsroiodio"')
sub(v,'    bool typed_ready;','    bool typed_ready;\n    atomic64_t rdio_calls,rdio_pages,rdio_maps,rdio_errors,rdio_declined,rdio_completed,rdio_bytes;')
sub(v,'static int rntfs_open_file(struct inode *inode, struct file *file)','#include "ro_iomap.h"\nstatic int rntfs_open_file(struct inode *inode, struct file *file)')
sub(v,'    if(file->f_mode&FMODE_WRITE)return -EROFS;\n    rc=generic_file_open(inode,file);','''    if(file->f_mode&FMODE_WRITE)return -EROFS;
    mutex_lock(&mnt->write_lock);
    if(rdio_identity(inode))file->f_mode|=FMODE_CAN_ODIRECT;
    mutex_unlock(&mnt->write_lock);
    rc=generic_file_open(inode,file);''')
sub(v, 'static ssize_t rntfs_read_iter(struct kiocb *iocb, struct iov_iter *to)\n{\n\tstruct rntfs_sb *mnt = file_inode(iocb->ki_filp)->i_sb->s_fs_info;\n\tssize_t rc;', '''static ssize_t rntfs_read_iter(struct kiocb *iocb, struct iov_iter *to)
{
    struct rntfs_sb *mnt=file_inode(iocb->ki_filp)->i_sb->s_fs_info;
    ssize_t rc;
    if(iocb->ki_flags&IOCB_DIRECT)return rdio_read(iocb,to);''')
sub(v,'static ssize_t rntfs_write_iter(struct kiocb *iocb, struct iov_iter *from)\n{','static ssize_t rntfs_write_iter(struct kiocb *iocb, struct iov_iter *from)\n{\n    return -EROFS; /* independently close even the VFS write entry */')
sub(v,'static void rntfs_put_super(struct super_block *sb)\n{\n\tstruct rntfs_sb *mount = sb->s_fs_info;\n\tif (mount) {','''static void rntfs_put_super(struct super_block *sb)
{
    struct rntfs_sb *mount=sb->s_fs_info;
    if(mount){
        pr_info("RO_IOMAP calls=%lld pages=%lld maps=%lld errors=%lld declined=%lld completed=%lld bytes=%lld\\n",
            atomic64_read(&mount->rdio_calls),atomic64_read(&mount->rdio_pages),atomic64_read(&mount->rdio_maps),
            atomic64_read(&mount->rdio_errors),atomic64_read(&mount->rdio_declined),atomic64_read(&mount->rdio_completed),atomic64_read(&mount->rdio_bytes));''')
shutil.copyfile(H/'ro_iomap.h',out/'ro_iomap.h')
# Explicit old physically-RO gates, setup and publication remain byte-identical.
assert sha(out/'standard_kernel.h')==manifest['files']['standard_kernel.h']
assert sha(out/'pool_map.h')==manifest['files']['pool_map.h']
print(json.dumps(dict(base_commit=manifest['tested_commit'],base=manifest['files'],staged={str(q.relative_to(out)):sha(q) for q in sorted(out.rglob('*')) if q.is_file()}),indent=2))

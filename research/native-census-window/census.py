#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary fixed-extent admission snapshots all initialized native FILE records anew, in bounded buffers."""
from pathlib import Path
import tempfile,sys,os
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'mount-owner-clocks'))
import many
from instrument import rep as R
def setup(src):
 many.setup(src);q=src/'parser.rs';s=q.read_text()
 anchor='    fn rntfs_read_disk(ctx:';s=R(s,anchor,'    #[cfg(not(test))]\n    fn rntfs_census_blocks(ctx:*mut c_void,p:*const u64,n:usize,dst:*mut u8)->i32;\n'+anchor)
 a=s.index('        // Uninitialized or unused records do not represent directory entries.');b=s.index('    fn record_prefetch',a);old=s[a:b];s=s[:a]+'        Self::native_record_decode(rec)\n    }\n\n    fn native_record_decode(rec:&mut[u8])->Res<&[u8]>{\n'+old+s[b:]
 a=s.index('fn verify_write_mapping<T:');b=s.index('    check_plain_map(v, number, f)?;',a);orig=s[a:b];impl=orig.replace('fn verify_write_mapping<','fn verify_write_mapping_core<').replace(') -> Res<()> {','    window:&mut[u8],\n) -> Res<()> {');s=s[:a]+orig+'    verify_write_mapping_core(v,ctx,number,seq,f,record,bitmap_buf,&mut[])\n}\n\ninclude!("walk_native_mft.rs");\n\n'+impl+s[b:]
 a=s.index('    for n in 0..v.records {',s.index('fn verify_write_mapping_core'));b=s.index('        visit(entry, |a| {',a)
 s=s[:a]+'    visit_native_mft(v,ctx,record,window,|n,entry|{\n'+s[b:];a=s.index('    if !matched {',a);before=s[:a];old='        })?;\n    }\n';assert before.endswith(old);s=before[:-len(old)]+'        })\n    })?;\n'+s[a:]
 a=s.index('#[no_mangle]\npub unsafe extern "C" fn rntfs_verify_overwrite(');b=s.index('#[no_mangle]',a+12);orig=s[a:b];new=orig.replace('fn rntfs_verify_overwrite(','fn rntfs_verify_overwrite_window(').replace('    bitmap: *mut u8,','    bitmap:*mut u8, window:*mut u8, window_len:usize,').replace('    if ctx.is_null()', '    if window.is_null() || window_len!=128*1024 || ctx.is_null()').replace('verify_write_mapping(v, ctx, number, seq, &f, r, b)', 'verify_write_mapping_core(v,ctx,number,seq,&f,r,b,unsafe{slice::from_raw_parts_mut(window,window_len)})');s=s[:b]+new+s[b:];q.write_text(s);(src/'walk_native_mft.rs').write_bytes((D/'walk.rs').read_bytes())
 q=src/'vfs.c';s=q.read_text()
 old='int rntfs_read_disk_blocks(void *ctx, const u64 *plan, size_t n, u8 *dst)\n{'
 s=R(s,old,'static int rntfs_coherent_blocks(void *ctx,const u64 *plan,size_t n,u8 *dst,bool mft)\n{')
 a=s.index('static int rntfs_coherent_blocks');b=s.index('/*\n * MFT records are often clustered',a);part=s[a:b]
 part=R(part,'!mnt->experimental_overwrite || !mnt->journal ||','!mnt->experimental_overwrite || (mft ? (!mnt->redo_arena || !mnt->redo) : !mnt->journal) ||')
 part+='''
int rntfs_read_disk_blocks(void *ctx,const u64 *plan,size_t n,u8 *dst)
{ return rntfs_coherent_blocks(ctx,plan,n,dst,false); }
int rntfs_census_blocks(void *ctx,const u64 *plan,size_t n,u8 *dst)
{
    struct super_block *sb=ctx;struct rntfs_sb *mnt=sb->s_fs_info;int rc;
    if(!mnt)return -EIO;
    lockdep_assert_held(&mnt->write_lock);
    rc=rntfs_coherent_blocks(ctx,plan,n,dst,true);
    if(!rc){mnt->census_windows++;mnt->census_pages+=n;}return rc;
}
'''
 s=s[:a]+part+s[b:];s=R(s,'int rntfs_read_disk_blocks(void *, const u64 *, size_t, u8 *);','int rntfs_read_disk_blocks(void *, const u64 *, size_t, u8 *);\nint rntfs_census_blocks(void *,const u64 *,size_t,u8 *);')
 s=R(s,'    u64 si_last_rank;','    u64 si_last_rank,census_windows,census_pages,census_calls,census_ns;')
 s=R(s,'extern int rntfs_verify_overwrite(void *, const void *, const void *, u64, u16, u8 *, u8 *);','''extern int rntfs_verify_overwrite(void *, const void *, const void *, u64, u16, u8 *, u8 *);
extern int rntfs_verify_overwrite_window(void*,const void*,const void*,u64,u16,u8*,u8*,u8*,size_t);
static bool mft_window;module_param(mft_window,bool,0400);''')
 a=s.index('static ssize_t rntfs_buffered_write_iter(');b=s.index('static ssize_t rntfs_write_iter(',a);m=s[a:b]
 o='''        rc=rntfs_verify_overwrite(sb,mnt->parser,data->parser,inode->i_ino,inode->i_generation,
                                  mnt->redo_scratch,bitmap);'''
 ne='''        { u64 t0=ktime_get_ns();u8 *win=NULL;
          if(mft_window && mnt->redo_arena)win=kvmalloc(RNTFS_BATCH,GFP_NOFS);
          if(win){rc=rntfs_verify_overwrite_window(sb,mnt->parser,data->parser,inode->i_ino,inode->i_generation,
                              mnt->redo_scratch,bitmap,win,RNTFS_BATCH);kvfree(win);}
          else rc=rntfs_verify_overwrite(sb,mnt->parser,data->parser,inode->i_ino,inode->i_generation,mnt->redo_scratch,bitmap);
          mnt->census_calls++;mnt->census_ns+=ktime_get_ns()-t0;
        }''';m=R(m,o,ne);s=s[:a]+m+s[b:];anchor='        if(cohort_ms)pr_info("MULTI_COHORT';s=R(s,anchor,'        if(mnt->census_calls)pr_info("CENSUS_NORMAL calls=%llu ns=%llu windows=%llu pages=%llu\\n",mnt->census_calls,mnt->census_ns,mnt->census_windows,mnt->census_pages);\n'+anchor);q.write_text(s)
if __name__=='__main__':
 with tempfile.TemporaryDirectory(prefix='rntfs-census-')as n:
  p=Path(n)/'src';setup(p);many.v4.positive.g.build(p,Path(os.environ['RK_SWAP_MODULES']).resolve());print('MFT_WINDOW_KO=PASS')

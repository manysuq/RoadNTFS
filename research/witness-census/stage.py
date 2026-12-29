#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Isolated exact live MFT comparison through fresh bounded folio batches."""
from pathlib import Path
import argparse,subprocess,sys
h=Path(__file__).resolve().parent
def stage(out):
    subprocess.run([sys.executable,h.parent/'witness-transport'/'wave_stage.py','--out',out],check=True)
    def sub(name,old,new,n=1):
        p=out/name;s=p.read_text();assert s.count(old)==n,(name,old[:80],s.count(old));p.write_text(s.replace(old,new))
    v='vfs.c';g='guest_swap_kernel.h';r='guest_swap_rust.rs'
    sub(v,'#include <linux/pagemap.h>','#include <linux/pagemap.h>\n#include <linux/folio_batch.h>')
    sub(v,'u64 wave_reads,wave_groups,wave_decisions,wave_fences;','''u64 wave_reads,wave_groups,wave_decisions,wave_fences;
    u64 census_ns,census_calls,census_hits,census_full,census_bytes,census_native_blocks;
    u64 census_spans,census_pages,census_hot,census_fallback,census_batches;''')
    sub(v,'/*\n * Synchronous exact old-DATA capture','''/* New isolated exact census path. No folio or BH reference persists
 * beyond one bounded comparison call. The original reader remains the
 * authority for any hole, invalidation, contention or noncanonical state.
 */
static bool ws_census,ws_census_shadow;
module_param(ws_census,bool,0400);
module_param(ws_census_shadow,bool,0400);
int rntfs_grouped_census(void *ctx)
{
    struct super_block *sb=ctx;
    struct rntfs_sb *mnt=sb->s_fs_info;
    return ws_census&&mnt->typed_ready;
}
static bool census_bh_ok(struct super_block *sb,struct folio *f,struct buffer_head *bh,pgoff_t index)
{
    return bh&&bh->b_this_page==bh&&bh->b_folio==f&&bh->b_bdev==sb->s_bdev&&
        bh->b_blocknr==index&&bh->b_size==4096&&bh_offset(bh)==0&&
        buffer_mapped(bh)&&buffer_uptodate(bh)&&!buffer_dirty(bh)&&!buffer_write_io_error(bh);
}
/* 2 = cannot safely compare this reference, use the original reader.
 * The current mapping membership, folio index/size and single BH are
 * checked under the folio lock; the buffer is then trylocked and checked
 * again before comparing all requested bytes. No persistent pin and no
 * inference of content from a generation, dirty bit, or previous hit. */
static int census_hot_equal(struct super_block *sb,struct address_space *mapping,
          struct folio *f,pgoff_t index,const u8 *expected,size_t len)
{
    struct buffer_head *bh;int rc=2;
    if(!folio_trylock(f))return rc;
    if(folio_mapping(f)!=mapping||f->index!=index||folio_size(f)!=4096||
       folio_test_writeback(f)||!folio_test_private(f))goto out;
    bh=folio_buffers(f);
    if(!census_bh_ok(sb,f,bh,index)||!trylock_buffer(bh))goto out;
    if(census_bh_ok(sb,f,bh,index))rc=!memcmp(bh->b_data,expected,len);
    unlock_buffer(bh);
out:
    folio_unlock(f);return rc;
}
static int census_span_impl(struct super_block *sb,u64 off,const u8 *expected,size_t count)
{
    struct rntfs_sb *mnt=sb->s_fs_info;struct address_space *mapping=sb->s_bdev->bd_mapping;
    pgoff_t index=off>>PAGE_SHIFT,last=(off+count-1)>>PAGE_SHIFT;
    int rc=1;size_t left=count;
    while(left){
        struct folio_batch batch;pgoff_t cursor=index;unsigned n,i=0;
        folio_batch_init(&batch);
        n=filemap_get_folios_contig(mapping,&cursor,last,&batch);mnt->census_batches++;
        /* Do not trust the iterator cursor or returned size as coverage.
         * Each ref must equal the next independently calculated index.
         * On a gap or unsuitable ref, release all and compare that exact
         * block with sb_bread before advancing. */
        while(i<n&&left){
            size_t len=min_t(size_t,left,4096);
            rc=census_hot_equal(sb,mapping,batch.folios[i],index,expected,len);
            if(rc==2)break;
            mnt->census_hot++;mnt->census_pages++;
            if(rc!=1)goto release;
            expected+=len;left-=len;index++;i++;
        }
        folio_batch_release(&batch);
        if(!left)return 1;
        if(i==n&&n)continue;
        {
            size_t len=min_t(size_t,left,4096);
            rc=rntfs_compare_native_block(sb,(u64)index<<PAGE_SHIFT,expected,len);
            mnt->census_fallback++;mnt->census_pages++;
            if(rc!=1)return rc;
            expected+=len;left-=len;index++;
        }
        continue;
release:
        folio_batch_release(&batch);return rc;
    }
    return 1;
}
int rntfs_compare_native_span(void *ctx,u64 off,const u8 *expected,size_t count)
{
    struct super_block *sb=ctx;struct rntfs_sb *mnt=sb->s_fs_info;
    u64 end;int rc;
    if(!mnt->typed_ready||!ws_census||!expected||!count||count>64*4096||
       sb->s_blocksize!=4096||PAGE_SIZE!=4096||!IS_ALIGNED(off,4096)||
       check_add_overflow(off,(u64)count,&end)||end>bdev_nr_bytes(sb->s_bdev))return -EUCLEAN;
    lockdep_assert_held(&mnt->write_lock);
    mnt->census_spans++;rc=census_span_impl(sb,off,expected,count);
    if(rc<0)return rc;
    if(ws_census_shadow){
        int scalar=1;size_t i;
        for(i=0;i<count;i+=4096){
            scalar=rntfs_compare_native_block(sb,off+i,expected+i,min_t(size_t,count-i,4096));
            if(scalar!=1)break;
        }
        if(scalar!=rc)return -EUCLEAN;
    }
    return rc;
}
/*
 * Synchronous exact old-DATA capture''')
    sub(r,'fn rntfs_compare_native_block(ctx:*mut c_void,off:u64,expected:*const u8,len:usize)->i32;',
        '''fn rntfs_compare_native_block(ctx:*mut c_void,off:u64,expected:*const u8,len:usize)->i32;
    fn rntfs_grouped_census(ctx:*mut c_void)->i32;
    fn rntfs_compare_native_span(ctx:*mut c_void,off:u64,expected:*const u8,len:usize)->i32;''')
    sub(r,'fn compare_mft(v:&Volume,ctx:*mut c_void,plan:&[u64],homes:&[u8],primary:u64,guard:&[u8],',
        '''fn compare_mft_grouped(v:&Volume,ctx:*mut c_void,plan:&[u64],homes:&[u8],primary:u64,guard:&[u8],
    raw:&[u8],stats:&mut[u64;8])->Res<bool>{
    let records=usize::try_from(v.records).map_err(|_|OVERFLOW)?;
    if v.geometry.record_size!=RS||v.geometry.cluster!=B as u64||v.geometry.sector!=512||
       records==0||records>CENSUS_MAX_RECORDS||raw.len()!=records*RS{return Err(EOPNOTSUPP);}
    let mut at=0usize;let mut disk=0u64;let mut used=0usize;
    fn flush(ctx:*mut c_void,raw:&[u8],at:usize,disk:u64,used:usize)->Res<bool>{
        if used==0{return Ok(true);}
        let want=bytes(raw,at,used)?;
        match unsafe{rntfs_compare_native_span(ctx,disk,want.as_ptr(),used)} {
            1=>Ok(true),0=>Ok(false),e=>Err(if e<0{e}else{EIO})
        }
    }
    for n in (0..records).step_by(B/RS){
        // Resolve every individual current logical group just as in the
        // scalar stream, including protected groups/final partial block.
        let (block,len,source)=census_group(v,records,n,plan,homes,primary,guard)?;
        let expect=bytes(raw,n*RS,len)?;
        stats[3]+=len as u64;
        if let Some(source)=source{
            if !flush(ctx,raw,at,disk,used)?{return Ok(false);}
            used=0;if expect!=source{return Ok(false);}
        }else{
            if used!=0&&(disk.checked_add(used as u64)!=Some(block.disk)||
                at.checked_add(used)!=Some(n*RS)||used+len>64*B){
                if !flush(ctx,raw,at,disk,used)?{return Ok(false);}used=0;
            }
            if used==0{at=n*RS;disk=block.disk;}
            used+=len;stats[1]+=1;stats[6]+=1;
        }
    }
    flush(ctx,raw,at,disk,used)
}
#[inline(never)]
fn compare_mft(v:&Volume,ctx:*mut c_void,plan:&[u64],homes:&[u8],primary:u64,guard:&[u8],''')
    sub(r,'''    raw:&[u8],stats:&mut[u64;8])->Res<bool>{
    let records=usize::try_from(v.records).map_err(|_|OVERFLOW)?;''',
      '''    raw:&[u8],stats:&mut[u64;8])->Res<bool>{
    if unsafe{rntfs_grouped_census(ctx)}!=0{return compare_mft_grouped(v,ctx,plan,homes,primary,guard,raw,stats);}
    let records=usize::try_from(v.records).map_err(|_|OVERFLOW)?;''',2)
    # The inserted grouped implementation must not recursively dispatch.
    p=out/r;s=p.read_text();a='''fn compare_mft_grouped(v:&Volume,ctx:*mut c_void,plan:&[u64],homes:&[u8],primary:u64,guard:&[u8],
    raw:&[u8],stats:&mut[u64;8])->Res<bool>{
    if unsafe{rntfs_grouped_census(ctx)}!=0{return compare_mft_grouped(v,ctx,plan,homes,primary,guard,raw,stats);}'''
    assert s.count(a)==1;p.write_text(s.replace(a,a.split('\n    if unsafe')[0]))
    sub(g,'unsigned int mode=census_mode;u64 t0=census_trace?ktime_get_ns():0;int rc;',
      'unsigned int mode=census_mode;u64 t0=ktime_get_ns();int rc;')
    sub(g,'if(census_trace)pr_info("CENSUS_AUDIT','''if(mnt->typed_ready){mnt->census_ns+=ktime_get_ns()-t0;mnt->census_calls++;
        mnt->census_hits+=stats[4];mnt->census_full+=stats[5];mnt->census_bytes+=stats[3];mnt->census_native_blocks+=stats[6];}
    if(census_trace)pr_info("CENSUS_AUDIT''')
    sub(g,'if((ws_shadow&&!ws_fast)||(ws_wave&&!ws_fast)||!witness_clean||joint_s_layout!=2',
        'if((ws_census&&!ws_wave)||(ws_census_shadow&&!ws_census)||(ws_shadow&&!ws_fast)||(ws_wave&&!ws_fast)||!witness_clean||joint_s_layout!=2')
    sub(g,'    pr_info("WS_WAVE_COUNTS mode=', '''    pr_info("WS_CENSUS_COUNTS mode=%u shadow=%u ns=%llu calls=%llu hits=%llu full=%llu bytes=%llu native_blocks=%llu spans=%llu pages=%llu hot=%llu fallback=%llu batches=%llu\\n",
       ws_census,ws_census_shadow,mnt->census_ns,mnt->census_calls,mnt->census_hits,mnt->census_full,mnt->census_bytes,mnt->census_native_blocks,mnt->census_spans,
       mnt->census_pages,mnt->census_hot,mnt->census_fallback,mnt->census_batches);
    pr_info("WS_WAVE_COUNTS mode=''')
if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--out',type=Path,required=True)
    stage(a.parse_args().out.absolute())

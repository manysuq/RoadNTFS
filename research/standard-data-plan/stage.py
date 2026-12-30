#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate grouped fixed-DATA-only exact coherent MFT extent schedule."""
from pathlib import Path
import argparse,hashlib,importlib.util,json,shutil
H=Path(__file__).resolve().parent
G=H.parent/'standard-data-grouped'
spec=importlib.util.spec_from_file_location('std_grouped',G/'stage.py')
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
def stage(out):
    original=base.stage(out)
    expected=json.loads((G/'tested-sources.json').read_text())['candidate']
    assert expected==original['candidate'],'grouped Standard source drift'
    def sub(name,a,b):
        p=out/name;s=p.read_text();assert s.count(a)==1,(name,a,s.count(a));p.write_text(s.replace(a,b))
    c='guest_swap_kernel.h';v='vfs.c';r='guest_swap_rust.rs'
    sub(c,'#define CENSUS_MAX_RECORDS 4096U',
        '''#define CENSUS_MAX_RECORDS 4096U
/* A second full static context key and a bounded serialized schedule of
 * every canonical MFT group (max 1024, each entry three u64 words). */
#define CENSUS_PLAN_BYTES (16U+(CENSUS_MAX_RECORDS/4U)*24U)
#define CENSUS_SCHEDULE_BYTES (CENSUS_KEY_BYTES+CENSUS_PLAN_BYTES)''')
    sub(c,'size_t len=CENSUS_KEY_BYTES+(size_t)nr*1024+8192+B;',
        'size_t len=CENSUS_KEY_BYTES+(size_t)nr*1024+8192+B+CENSUS_SCHEDULE_BYTES;')
    sub(c,'    if(census_trace)pr_info("CENSUS_AUDIT mode=',
        '''    if(!mnt->typed_ready&&!rc&&mode==2)
        pr_info("STANDARD_CENSUS_PLAN records=%llu groups=%llu spans=%llu bytes=%zu\\n",
            nr,DIV_ROUND_UP_ULL(nr,4),stats[7],(size_t)CENSUS_SCHEDULE_BYTES);
    if(census_trace)pr_info("CENSUS_AUDIT mode=''')
    # The extent transport is exactly the original coherent per-group read,
    # aggregated into a bounded call. No borrowed or retained cache refs,
    # bypass read, guessed offset, skipped byte or hash.
    sub(v,'int rntfs_read_disk_blocks(void *, const u64 *, size_t, u8 *);',
        'int rntfs_read_disk_blocks(void *, const u64 *, size_t, u8 *);\nint rntfs_compare_native_extent(void *,u64,const u8 *,size_t,size_t *);')
    sub(v,'/*\n * Synchronous exact old-DATA capture for an already checked, distinct,',
        '''int rntfs_compare_native_extent(void *ctx,u64 off,const u8 *expected,size_t count,size_t *observed)
{
    struct super_block *sb=ctx;u64 end;int rc;
    if(!observed)return -EINVAL;
    *observed=0;
    if(!sb||!expected||!count||count>128*1024||count%1024||
       sb->s_blocksize!=4096||!IS_ALIGNED(off,4096)||
       check_add_overflow(off,(u64)count,&end)||end>bdev_nr_bytes(sb->s_bdev))return -EIO;
    while(count){
        size_t n=min_t(size_t,count,4096);
        rc=rntfs_compare_native_block(ctx,off,expected,n);
        ++*observed;
        if(rc!=1)return rc;
        off+=n;expected+=n;count-=n;
    }
    return 1;
}

/*
 * Synchronous exact old-DATA capture for an already checked, distinct,''')
    sub(r,'const CENSUS_MAX_RECORDS:usize=4096;',
        '''const CENSUS_MAX_RECORDS:usize=4096;
#[path="standard_plan.rs"]mod standard_plan;
const CENSUS_SCHEDULE_BYTES:usize=CENSUS_KEY+standard_plan::PLAN_BYTES;''')
    sub(r,'    fn rntfs_compare_native_block(ctx:*mut c_void,off:u64,expected:*const u8,len:usize)->i32;',
        '''    fn rntfs_compare_native_block(ctx:*mut c_void,off:u64,expected:*const u8,len:usize)->i32;
    fn rntfs_compare_native_extent(ctx:*mut c_void,off:u64,expected:*const u8,len:usize,observed:*mut usize)->i32;''')
    # Keep the original compare_mft function in source for audit. The
    # alternate function compares the exact same bytes with an immutable
    # admitted schedule; no MFT read or static protected source omitted.
    sub(r,'#[inline(never)]\nfn census_snapshot(',
        '''#[inline(never)]
fn compare_mft_schedule(v:&Volume,ctx:*mut c_void,plan:&[u64],homes:&[u8],primary:u64,guard:&[u8],
    raw:&[u8],schedule:&[u8],stats:&mut[u64;8])->Res<bool>{
    standard_plan::compare(schedule,raw.len(),v.geometry.volume_bytes,|g,at|{
        let expect=bytes(raw,at,g.len)?;
        stats[7]+=1;
        if g.kind==0{
            let mut observed=0usize;
            let rc=unsafe{rntfs_compare_native_extent(ctx,g.disk,expect.as_ptr(),expect.len(),&mut observed)};
            let groups=g.len.div_ceil(B);
            if observed>groups||(rc==1&&observed!=groups){return Err(EIO);}
            stats[1]+=observed as u64;stats[6]+=observed as u64;
            stats[3]+=(observed*B).min(g.len) as u64;
            match rc{1=>Ok(true),0=>Ok(false),e=>Err(if e<0{e}else{EIO})}
        }else{
            let source=if g.kind==1{
                if g.disk!=primary{return Err(EUCLEAN);}
                bytes(guard,0,g.len)?
            }else{
                let i=usize::try_from(g.kind-2).map_err(|_|OVERFLOW)?;
                if plan.get(i).copied()!=Some(g.disk){return Err(EUCLEAN);}
                bytes(homes,i*B,g.len)?
            };
            stats[3]+=g.len as u64;
            Ok(expect==source)
        }
    })
}
#[inline(never)]
fn census_snapshot(''')
    sub(r,'    if current.len()!=size||saved.len()!=size{return Err(EINVAL);}',
        '''    if current.len()!=size+CENSUS_SCHEDULE_BYTES||saved.len()!=size+CENSUS_SCHEDULE_BYTES{return Err(EINVAL);}
    let (current,current_schedule)=current.split_at_mut(size);
    let (saved,saved_schedule)=saved.split_at_mut(size);
    let (current_context,current_plan)=current_schedule.split_at_mut(CENSUS_KEY);
    let (saved_context,saved_plan)=saved_schedule.split_at_mut(CENSUS_KEY);''')
    sub(r,'        if compare_mft(v,ctx,plan,homes,primary,guard,saved_raw,stats)?{',
        '''        // Prove the entire non-bitmap context still equals the initial
        // admitted context before consulting an immutable physical schedule.
        // Bitmaps are independently reread below and included in the old
        // complete final key; the static key deliberately uses zero slots.
        current_context.fill(0);
        census_key(v,bound,owners,seq,ranges,length,ctl_len,plan,primary,mirror,ctrlgroup,[0;4],current_context)?;
        if current_context==saved_context&&compare_mft_schedule(v,ctx,plan,homes,primary,guard,saved_raw,saved_plan,stats)?{''')
    sub(r,'''        typed_audit(v,bound,all,ctx,owners,seq,ranges,length,ctl_len,plan,homes,primary,mirror,ctrlgroup,guard,scratch,
            mb,vb,Some(raw),Some(bp),stats)?;
    }''',
        '''        typed_audit(v,bound,all,ctx,owners,seq,ranges,length,ctl_len,plan,homes,primary,mirror,ctrlgroup,guard,scratch,
            mb,vb,Some(raw),Some(bp),stats)?;
        // Build only after complete initial native capture+certificate.
        // Each resolver is exactly the one used by the original full
        // capture; include protected source groups as explicit markers.
        current_context.fill(0);
        census_key(v,bound,owners,seq,ranges,length,ctl_len,plan,primary,mirror,ctrlgroup,[0;4],current_context)?;
        stats[7]=standard_plan::build(current_plan,rawbytes,v.geometry.volume_bytes,|at|{
            let (block,len,source)=census_group(v,records,at/RS,plan,homes,primary,guard)?;
            let kind=if block.disk==primary{1}else if let Some(i)=plan.iter().position(|p|*p==block.disk){i as u64+2}else{0};
            if source.is_some()!=(kind!=0){return Err(EUCLEAN);}
            Ok(standard_plan::Group{disk:block.disk,len,kind})
        })? as u64;
    }''')
    sub(r,'    if mode!=1&&!hit{saved.copy_from_slice(current);}',
        '''    if mode!=1&&!hit{
        saved.copy_from_slice(current);
        saved_context.copy_from_slice(current_context);
        saved_plan.copy_from_slice(current_plan);
    }''')
    sub(r,'census_len>CENSUS_KEY+CENSUS_MAX_RECORDS*RS+8192+B{return EINVAL;}',
        'census_len>CENSUS_KEY+CENSUS_MAX_RECORDS*RS+8192+B+CENSUS_SCHEDULE_BYTES{return EINVAL;}')
    shutil.copyfile(H/'plan.rs',out/'standard_plan.rs')
    candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in expected or candidate[n]!=expected[n]}
    assert changed=={'guest_swap_kernel.h','guest_swap_rust.rs','vfs.c','standard_plan.rs'}
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True)
    print(json.dumps(stage(p.parse_args().out.absolute()),sort_keys=True,indent=2))

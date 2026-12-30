#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate compiled bitmap/context proof on the cumulative exact Standard stage."""
from pathlib import Path
import argparse,hashlib,importlib.util,json,shutil
H=Path(__file__).resolve().parent
P=H.parent/'standard-data-control-transport'
spec=importlib.util.spec_from_file_location('std_control',P/'stage.py')
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)
def stage(out):
    original=base.stage(out)
    expected=json.loads((P/'tested-sources.json').read_text())['candidate']
    assert expected==original['candidate'],'Standard joint source drift'
    def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
    def sub(name,a,b):
        p=out/name;s=p.read_text();assert s.count(a)==1,(name,a,s.count(a));p.write_text(s.replace(a,b))
    r='guest_swap_rust.rs';h='guest_swap_kernel.h';v='vfs.c';s='standard_kernel.h'
    # Extra eight immutable u64 words in the existing mount-owned schedule.
    sub(h,'#define CENSUS_SCHEDULE_BYTES (CENSUS_KEY_BYTES+CENSUS_PLAN_BYTES)',
        '#define CENSUS_BITMAP_PLAN_BYTES 64U\n#define CENSUS_SCHEDULE_BYTES (CENSUS_KEY_BYTES+CENSUS_PLAN_BYTES+CENSUS_BITMAP_PLAN_BYTES)')
    sub(r,'const CENSUS_SCHEDULE_BYTES:usize=CENSUS_KEY+standard_plan::PLAN_BYTES;',
        '#[path="standard_bitmap_plan.rs"]mod standard_bitmap_plan;\nconst CENSUS_SCHEDULE_BYTES:usize=CENSUS_KEY+standard_plan::PLAN_BYTES+standard_bitmap_plan::BYTES;')
    # Preserve the original serialization byte-for-byte; additionally return
    # the checked offset of the four bitmap locator words, not a hardcoded offset.
    sub(r,'bitmaps:[u64;4],key:&mut[u8])->Res<()>{',
        'bitmaps:[u64;4],key:&mut[u8])->Res<usize>{')
    sub(r,'for x in owners.into_iter().chain(seq.into_iter().map(u64::from)).chain(ranges).chain(plan.iter().copied()).chain(bitmaps){\n        key_word(key,&mut at,x)?;\n    }',
        '''for x in owners.into_iter().chain(seq.into_iter().map(u64::from)).chain(ranges).chain(plan.iter().copied()){
        key_word(key,&mut at,x)?;
    }
    let bitmap_at=at;
    for x in bitmaps{key_word(key,&mut at,x)?;}''')
    sub(r,'    Ok(())\n}\nextern "C" {\n    fn rntfs_compare_native_block',
        '    Ok(bitmap_at)\n}\nextern "C" {\n    fn rntfs_standard_bitmap_flags(ctx:*mut c_void)->u32;\n    fn rntfs_standard_bitmap_observed(ctx:*mut c_void,bytes:usize,shadow:u32);\n    fn rntfs_compare_native_block')
    sub(r,'''    let (current_context,current_plan)=current_schedule.split_at_mut(CENSUS_KEY);
    let (saved_context,saved_plan)=saved_schedule.split_at_mut(CENSUS_KEY);
    let mneed=(records+7)/8;''',
        '''    let (current_context,current_schedule)=current_schedule.split_at_mut(CENSUS_KEY);
    let (saved_context,saved_schedule)=saved_schedule.split_at_mut(CENSUS_KEY);
    let (current_plan,current_bitmap)=current_schedule.split_at_mut(standard_plan::PLAN_BYTES);
    let (saved_plan,saved_bitmap)=saved_schedule.split_at_mut(standard_plan::PLAN_BYTES);
    let bitmap_flags=unsafe{rntfs_standard_bitmap_flags(ctx)};
    if bitmap_flags&!3!=0||bitmap_flags==2{return Err(EUCLEAN);}
    let mneed=(records+7)/8;''')
    sub(r,'''        census_key(v,bound,owners,seq,ranges,length,ctl_len,plan,primary,mirror,ctrlgroup,[0;4],current_context)?;
        if current_context==saved_context&&compare_mft_schedule(v,ctx,plan,homes,primary,guard,saved_raw,saved_plan,stats)?{
            let key=current.get_mut(..CENSUS_KEY).ok_or(EIO)?;
            key.fill(0);
            let mb=old_mb.get_mut(..mneed).ok_or(EIO)?;
            let vb=old_vb.get_mut(..vneed).ok_or(EIO)?;
            let bp=census_bitmaps(v,ctx,plan,homes,primary,guard,scratch,mb,vb,Some(saved_raw),stats)?;
            census_key(v,bound,owners,seq,ranges,length,ctl_len,plan,primary,mirror,ctrlgroup,bp,key)?;
            stats[3]+=(CENSUS_KEY+mneed+vneed) as u64;
            key==saved_key&&mb==&saved_mb[..mneed]&&vb==&saved_vb[..vneed]
        }else{false}''',
        '''        let bitmap_at=census_key(v,bound,owners,seq,ranges,length,ctl_len,plan,primary,mirror,ctrlgroup,[0;4],current_context)?;
        if current_context==saved_context&&compare_mft_schedule(v,ctx,plan,homes,primary,guard,saved_raw,saved_plan,stats)?{
            let (key,rest)=current.split_at_mut(CENSUS_KEY);
            let (raw_scratch,bits_scratch)=rest.split_at_mut(rawbytes);
            let mb=old_mb.get_mut(..mneed).ok_or(EIO)?;
            let vb=old_vb.get_mut(..vneed).ok_or(EIO)?;
            if bitmap_flags&1!=0{
                // Only now, after every current canonical MFT byte and the
                // entire static key matched, may the initially audited
                // locator/extent plan replace the deterministic re-decode
                // of exactly the same FILE 0 / FILE 6 bytes. Both allocation
                // prefixes are still read live by the same scalar reader.
                let bp=standard_bitmap_plan::read(saved_bitmap,v.geometry.volume_bytes,saved_key,bitmap_at,mb,vb,
                    |off,dst|disk_read(ctx,v.geometry.volume_bytes,off,dst))?;
                standard_bitmap_plan::final_key(current_context,key,bitmap_at,bp)?;
                if bitmap_flags&2!=0{
                    // Independent old native decode + exact current reads +
                    // full old key serialization using disposable scratch.
                    // Neither the saved witness nor live expected bytes are changed.
                    let (shadow_mb,shadow_vb)=bits_scratch.split_at_mut(8192);
                    let shadow_mb=shadow_mb.get_mut(..mneed).ok_or(EIO)?;
                    let shadow_vb=shadow_vb.get_mut(..vneed).ok_or(EIO)?;
                    let mut shadow_stats=[0u64;8];
                    let shadow_bp=census_bitmaps(v,ctx,plan,homes,primary,guard,scratch,shadow_mb,shadow_vb,Some(saved_raw),&mut shadow_stats)?;
                    if bp!=shadow_bp||mb!=shadow_mb||vb!=shadow_vb{return Err(EUCLEAN);}
                    let shadow_key=raw_scratch.get_mut(..CENSUS_KEY).ok_or(EIO)?;
                    shadow_key.fill(0);
                    census_key(v,bound,owners,seq,ranges,length,ctl_len,plan,primary,mirror,ctrlgroup,shadow_bp,shadow_key)?;
                    if key!=shadow_key{return Err(EUCLEAN);}
                }
            }else{
                key.fill(0);
                let bp=census_bitmaps(v,ctx,plan,homes,primary,guard,scratch,mb,vb,Some(saved_raw),stats)?;
                census_key(v,bound,owners,seq,ranges,length,ctl_len,plan,primary,mirror,ctrlgroup,bp,key)?;
            }
            stats[3]+=(CENSUS_KEY+mneed+vneed) as u64;
            let matched=key==saved_key&&mb==&saved_mb[..mneed]&&vb==&saved_vb[..vneed];
            if matched&&bitmap_flags&1!=0{
                unsafe{rntfs_standard_bitmap_observed(ctx,mneed+vneed,bitmap_flags&2);}
            }
            matched
        }else{false}''')
    sub(r,'''    stats[4]=hit as u64;
    if !hit{''','''    stats[4]=hit as u64;
    // Standard fixed DATA-only cannot admit a replacement certificate:
    // its original outer publication gate already refuses every warm miss.
    // Do not recapture or rebind after an exact current mismatch.
    if bitmap_flags&1!=0&&was_valid&&!hit{return Err(EUCLEAN);}
    if !hit{''')
    sub(r,'''        typed_audit(v,bound,all,ctx,owners,seq,ranges,length,ctl_len,plan,homes,primary,mirror,ctrlgroup,guard,scratch,
            mb,vb,Some(raw),Some(bp),stats)?;
        // Build only after complete initial native capture+certificate.''',
        '''        typed_audit(v,bound,all,ctx,owners,seq,ranges,length,ctl_len,plan,homes,primary,mirror,ctrlgroup,guard,scratch,
            mb,vb,Some(raw),Some(bp),stats)?;
        // The entire alias/coverage audit, including both bitmap allocations,
        // has passed. Store exact locator/allocation words for this mount only.
        current_bitmap.fill(0);
        if bitmap_flags&1!=0{
            standard_bitmap_plan::build(current_bitmap,v.geometry.volume_bytes,mneed,vneed,bp)?;
        }
        // Build only after complete initial native capture+certificate.''')
    sub(r,'        saved_plan.copy_from_slice(current_plan);',
        '        saved_plan.copy_from_slice(current_plan);\n        saved_bitmap.copy_from_slice(current_bitmap);')
    # Diagnostics, only after complete matched current census (never authority).
    sub(v,'    u64 control_ns,control_calls,control_bytes,control_negative_checks;',
        '    u64 control_ns,control_calls,control_bytes,control_negative_checks;\n    u64 bitmap_calls,bitmap_bytes,bitmap_key_bytes,bitmap_shadows;')
    sub(v,'int rntfs_standard_empty_log_span(void *,u64,size_t);',
        'int rntfs_standard_empty_log_span(void *,u64,size_t);\nu32 rntfs_standard_bitmap_flags(void *);\nvoid rntfs_standard_bitmap_observed(void *,size_t,u32);')
    sub(s,'module_param(standard_data_only,bool,0400);',
        '''module_param(standard_data_only,bool,0400);
static bool standard_bitmap_plan,standard_bitmap_shadow;
module_param(standard_bitmap_plan,bool,0400);
module_param(standard_bitmap_shadow,bool,0400);
u32 rntfs_standard_bitmap_flags(void *ctx)
{
    struct super_block *sb=ctx;
    struct rntfs_sb *mnt=sb?sb->s_fs_info:NULL;
    if(!mnt||!standard_data_only||!standard_bitmap_plan||!mnt->standard_work||census_mode!=2)return 0;
    return 1|(standard_bitmap_shadow?2:0);
}
void rntfs_standard_bitmap_observed(void *ctx,size_t bytes,u32 shadow)
{
    struct super_block *sb=ctx;
    struct rntfs_sb *mnt=sb?sb->s_fs_info:NULL;
    if(!mnt||!mnt->typed_ready||!rntfs_standard_bitmap_flags(ctx))return;
    lockdep_assert_held(&mnt->write_lock);
    mnt->bitmap_calls++;
    mnt->bitmap_bytes+=bytes;
    mnt->bitmap_key_bytes+=CENSUS_KEY_BYTES;
    if(shadow)mnt->bitmap_shadows++;
}''')
    sub(s,'if((standard_control_shadow&&!standard_control_grouped)||',
        'if((standard_bitmap_shadow&&!standard_bitmap_plan)||(standard_control_shadow&&!standard_control_grouped)||')
    sub(s,'       mnt->control_transport.spans,mnt->control_transport.pages,mnt->control_transport.hot,mnt->control_transport.fallback,mnt->control_transport.batches,mnt->control_negative_checks);',
        '''       mnt->control_transport.spans,mnt->control_transport.pages,mnt->control_transport.hot,mnt->control_transport.fallback,mnt->control_transport.batches,mnt->control_negative_checks);
    pr_info("STANDARD_BITMAP compiled=%u shadow=%u calls=%llu live_bytes=%llu key_bytes=%llu independent=%llu\\n",
       standard_bitmap_plan,standard_bitmap_shadow,mnt->bitmap_calls,mnt->bitmap_bytes,mnt->bitmap_key_bytes,mnt->bitmap_shadows);''')
    shutil.copyfile(H/'bitmap_plan.rs',out/'standard_bitmap_plan.rs')
    candidate={p.name:sha(p)for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in expected or candidate[n]!=expected[n]}
    assert changed=={'vfs.c','guest_swap_kernel.h','guest_swap_rust.rs','standard_kernel.h','standard_bitmap_plan.rs'},changed
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True)
    print(json.dumps(stage(p.parse_args().out.absolute()),sort_keys=True,indent=2))

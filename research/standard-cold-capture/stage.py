#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate cold capture diagnostic/opt-in transport off the exact tested fast stage."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-session-fast'
def stage(out):
    sp=importlib.util.spec_from_file_location('std_fast_cold',P/'stage.py')
    base=importlib.util.module_from_spec(sp);sp.loader.exec_module(base)
    original=base.stage(out)['candidate']
    expected=json.loads((P/'staged-sources.json').read_text())['candidate']
    assert original==expected,'prior fast stage source drift'
    def sub(n,a,b):
        p=out/n;s=p.read_text();assert s.count(a)==1,(n,a[:100],s.count(a));p.write_text(s.replace(a,b))
    v='vfs.c';k='guest_swap_kernel.h';s='standard_kernel.h';r='guest_swap_rust.rs'
    for f in ('cold_wave.rs','cold_kernel.h'):(out/f).write_bytes((H/f).read_bytes())
    sub(v,'struct rntfs_sb {','''struct rntfs_sb {
    u64 cold_mark,cold_ns[6],cold_raw_bytes,cold_native_groups;
    u64 cold_waves,cold_wave_pages,cold_wave_bytes,cold_partial_waves;
    u64 cold_shadow_compares,cold_shadow_bytes;
    u32 cold_phase;''')
    sub(k,'#define CENSUS_SCHEDULE_BYTES (CENSUS_KEY_BYTES+CENSUS_PLAN_BYTES)',
        '#define CENSUS_SCHEDULE_BYTES (CENSUS_KEY_BYTES+CENSUS_PLAN_BYTES)\n#include "cold_kernel.h"')
    sub(s,'    if((standard_control_shadow&&!standard_control_grouped)',
        '    if((standard_cold_shadow&&!standard_cold_wave)||(standard_cold_shadow_poison&&!standard_cold_shadow)||(standard_cold_wave&&!mnt->standard_normal_fast_requested))return -EINVAL;\n    if((standard_control_shadow&&!standard_control_grouped)')
    sub(s,'    if(mnt->census_valid!=1)return -EOPNOTSUPP;',
        '    if(mnt->census_valid!=1)return -EOPNOTSUPP;\n    cold_capture_report(mnt);')
    sub(r,'/* Capture and compare share this exact logical-to-native group resolver. */','''extern "C" {
    fn rntfs_cold_capture_mode(ctx:*mut c_void)->i32;
    fn rntfs_cold_capture_mark(ctx:*mut c_void,phase:u32);
    fn rntfs_cold_capture_count(ctx:*mut c_void,groups:u64,bytes:u64);
    fn rntfs_cold_capture_span(ctx:*mut c_void,off:u64,dst:*mut u8,logical:usize,len:usize)->i32;
    fn rntfs_cold_shadow_result(ctx:*mut c_void,bytes:usize,equal:bool);
}
#[path="cold_wave.rs"]mod cold_wave;
/* Capture and compare share this exact logical-to-native group resolver. */''')
    sub(r,'#[inline(never)]\nfn compare_mft(v:', '''#[inline(never)]
fn cold_copy_wave(ctx:*mut c_void,raw:&mut[u8],w:cold_wave::Wave,stats:&mut[u64;8])->Res<()>{
    let end=w.logical.checked_add(w.len).ok_or(OVERFLOW)?;
    let dst=raw.get_mut(w.logical..end).ok_or(EIO)?;
    let rc=unsafe{rntfs_cold_capture_span(ctx,w.disk,dst.as_mut_ptr(),w.logical,w.len)};
    if rc!=0{return Err(if rc<0{rc}else{EIO});}
    stats[1]+=w.groups as u64;stats[6]+=w.groups as u64;Ok(())
}
#[inline(never)]
fn capture_mft_wave(v:&Volume,ctx:*mut c_void,plan:&[u64],homes:&[u8],primary:u64,guard:&[u8],
    raw:&mut[u8],stats:&mut[u64;8])->Res<()>{
    let records=usize::try_from(v.records).map_err(|_|OVERFLOW)?;
    if v.geometry.record_size!=RS||v.geometry.cluster!=B as u64||v.geometry.sector!=512||
       records==0||records>CENSUS_MAX_RECORDS||raw.len()!=records*RS{return Err(EOPNOTSUPP);}
    let mut wave=cold_wave::Plan::new(raw.len(),v.geometry.volume_bytes).map_err(|_|EUCLEAN)?;
    for n in (0..records).step_by(B/RS){
        let (block,len,source)=census_group(v,records,n,plan,homes,primary,guard)?;
        let at=n.checked_mul(RS).ok_or(OVERFLOW)?;
        if let Some(w)=wave.offer(at,block.disk,len,source.is_some()).map_err(|_|EUCLEAN)?{
            cold_copy_wave(ctx,raw,w,stats)?;
        }
        // Exactly the same independently validated guard/home source as
        // scalar capture; it can never be included in a read wave.
        if let Some(src)=source{
            raw.get_mut(at..at.checked_add(len).ok_or(OVERFLOW)?).ok_or(EIO)?.copy_from_slice(src);
        }
    }
    if let Some(w)=wave.finish().map_err(|_|EUCLEAN)?{cold_copy_wave(ctx,raw,w,stats)?;}
    Ok(())
}
#[inline(never)]
fn compare_mft(v:''')
    # Mark only the first uncached full capture. A warm invalidation never
    # enables the transport (C independently requires !typed_ready).
    sub(r,'    stats[4]=hit as u64;\n    if !hit{',
        '''    stats[4]=hit as u64;
    let cold=!was_valid;
    if !hit{''')
    sub(r,'        capture_mft(v,ctx,plan,homes,primary,guard,raw,stats)?;',
        '''        let cold_mode=if cold{unsafe{rntfs_cold_capture_mode(ctx)}}else{0};
        if cold{unsafe{rntfs_cold_capture_mark(ctx,0)};}
        let reads_before=stats[1];
        match cold_mode{
            0=>capture_mft(v,ctx,plan,homes,primary,guard,raw,stats)?,
            1..=3=>capture_mft_wave(v,ctx,plan,homes,primary,guard,raw,stats)?,
            _=>return Err(EUCLEAN),
        }
        if cold{unsafe{rntfs_cold_capture_mark(ctx,1);rntfs_cold_capture_count(ctx,stats[1].saturating_sub(reads_before),rawbytes as u64)};}
        if cold_mode>=2{
            // No prior certified snapshot exists here; use independently
            // allocated saved raw area only as a temporary scalar shadow.
            // Never compare two slices of the candidate destination.
            let shadow=saved.get_mut(CENSUS_KEY..CENSUS_KEY+rawbytes).ok_or(EIO)?;
            let (reads,blocks)=(stats[1],stats[6]);
            capture_mft(v,ctx,plan,homes,primary,guard,shadow,stats)?;
            stats[1]=reads;stats[6]=blocks;
            // Deliberate NEGATIVE probe changes only this scratch copy,
            // never a disk byte. The full equality failure must refuse mount.
            if cold_mode==3{shadow[rawbytes-1]^=1;}
            let equal=&*raw==&*shadow;
            unsafe{rntfs_cold_shadow_result(ctx,rawbytes,equal)};
            if !equal{return Err(EUCLEAN);}
        }
        if cold{unsafe{rntfs_cold_capture_mark(ctx,2)};}''')
    sub(r,'        census_key(v,bound,owners,seq,ranges,length,ctl_len,plan,primary,mirror,ctrlgroup,bp,key)?;\n        typed_audit',
        '        census_key(v,bound,owners,seq,ranges,length,ctl_len,plan,primary,mirror,ctrlgroup,bp,key)?;\n        if cold{unsafe{rntfs_cold_capture_mark(ctx,3)};}\n        typed_audit')
    sub(r,'            mb,vb,Some(raw),Some(bp),stats)?;\n        // Build only',
        '            mb,vb,Some(raw),Some(bp),stats)?;\n        if cold{unsafe{rntfs_cold_capture_mark(ctx,4)};}\n        // Build only')
    sub(r,'            Ok(standard_plan::Group{disk:block.disk,len,kind})\n        })? as u64;',
        '            Ok(standard_plan::Group{disk:block.disk,len,kind})\n        })? as u64;\n        if cold{unsafe{rntfs_cold_capture_mark(ctx,5)};}')
    sub(r,'    Ok(mode!=1)\n}', '    if cold{unsafe{rntfs_cold_capture_mark(ctx,6)};}\n    Ok(mode!=1)\n}')
    candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in original or candidate[n]!=original[n]}
    assert changed=={v,k,s,r,'cold_wave.rs','cold_kernel.h'},changed
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args()
    print(json.dumps(stage(a.out.absolute()),indent=2,sort_keys=True))

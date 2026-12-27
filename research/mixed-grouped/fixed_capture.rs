// SPDX-License-Identifier: GPL-2.0-only
// Research-only: one serialized volume snapshot; native runlist and sole-owner
// verification are done once per range, not once for every interior page.
use super::*;

fn disjoint(spans: &[(usize,usize)]) -> bool {
    for (i,&(s,n)) in spans.iter().enumerate() {
        let Some(end)=s.checked_add(n) else {return false;};
        if s==0 {return false;}
        for &(q,l) in &spans[..i] {
            let Some(qend)=q.checked_add(l) else {return false;};
            if q<end && s<qend {return false;}
        }
    }
    true
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_fx_range(
    ctx:*mut c_void, state:*const c_void, owner:u64, sequence:u16, off:u64, count:u32,
    out:*mut u64, a:*mut u8, b:*mut u8
) -> i32 {
    if ctx.is_null() || owner<16 || sequence==0 || off%4096!=0 || !(1..=4).contains(&count) ||
        (out as usize)%core::mem::align_of::<u64>()!=0 ||
        (state as usize)%core::mem::align_of::<Volume>()!=0 ||
        !disjoint(&[(state as usize,core::mem::size_of::<Volume>()),
                    (out as usize,4*8),(a as usize,MAX_RECORD),(b as usize,MAX_RECORD)]) {return EINVAL;}
    // SAFETY: synthetic C driver holds mount and inode serialization and owns
    // these non-overlapping, live, suitably sized buffers for this call.
    let v=unsafe{&*state.cast::<Volume>()};
    let a=unsafe{slice::from_raw_parts_mut(a,MAX_RECORD)};
    let b=unsafe{slice::from_raw_parts_mut(b,MAX_RECORD)};
    let mut plan=[0u64;4];
    let n=count as usize;
    let result=(|| -> Res<()> {
        let f=FileMapping::new(v,ctx,owner,sequence,a,b)?;
        verify_write_mapping(v,ctx,owner,sequence,&f,a,b)?;
        plan_overwrite(v,owner,&f,off,n*4096,&mut plan[..n])
    })();
    match result {
        Ok(()) => {unsafe{core::ptr::copy_nonoverlapping(plan.as_ptr(),out,4)};0},
        Err(e) => e
    }
}

// These are actual parsed NTFS DATA runs, not mappings synthesized from the
// ownership mask. Caller's separate complete ownership audit remains required.
#[repr(C)]
#[derive(Clone,Copy)]
pub struct FxNativeRun {vcn:u64,lcn:u64,n:u64}
#[no_mangle]
pub unsafe extern "C" fn rntfs_fx_native_runs(
    ctx:*mut c_void,state:*const c_void,owner:u64,sequence:u16,
    runs:*mut FxNativeRun,nr:*mut u32,a:*mut u8,b:*mut u8
)->i32{
    if ctx.is_null() || owner<16 || sequence==0 ||
       (state as usize)%core::mem::align_of::<Volume>()!=0 ||
       (runs as usize)%core::mem::align_of::<FxNativeRun>()!=0 ||
       (nr as usize)%core::mem::align_of::<u32>()!=0 ||
       !disjoint(&[(state as usize,core::mem::size_of::<Volume>()),
        (runs as usize,MAX_RUNS*core::mem::size_of::<FxNativeRun>()),
        (nr as usize,core::mem::size_of::<u32>()),(a as usize,MAX_RECORD),(b as usize,MAX_RECORD)]){
        return EINVAL;
    }
    const _:()=assert!(MAX_RUNS==32 && core::mem::size_of::<FxNativeRun>()==24);
    let v=unsafe{&*state.cast::<Volume>()};
    let a=unsafe{slice::from_raw_parts_mut(a,MAX_RECORD)};
    let b=unsafe{slice::from_raw_parts_mut(b,MAX_RECORD)};
    let result=(||->Res<usize>{
        let f=FileMapping::new(v,ctx,owner,sequence,a,b)?;
        check_plain_map(v,owner,&f)?;
        if v.geometry.cluster!=4096 || f.size!=4096*4096 || f.initialized!=f.size ||
            f.runs.covered!=f.size{return Err(EOPNOTSUPP);}
        let live=f.runs.all()?;
        if live.is_empty() || live.len()>MAX_RUNS{return Err(EOPNOTSUPP);}
        for (i,p) in live.iter().enumerate(){
            if p.disk==SPARSE||p.logical%4096!=0||p.disk%4096!=0||p.bytes%4096!=0{return Err(EOPNOTSUPP);}
            unsafe{runs.add(i).write(FxNativeRun{vcn:p.logical/4096,lcn:p.disk/4096,n:p.bytes/4096});}
        }
        Ok(live.len())
    })();
    match result{Ok(n)=>{unsafe{nr.write(n as u32)};0},Err(e)=>e}
}

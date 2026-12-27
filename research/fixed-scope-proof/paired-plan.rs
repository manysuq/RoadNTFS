// SPDX-License-Identifier: GPL-2.0-only
// One call, exactly one live target identity and one write-proof census. The
// second logical span is for the prior immutable WAL, not a second inode.
// Output is written only on complete success; off/count are trusted nowhere.
#[no_mangle]
pub unsafe extern "C" fn rntfs_fx_pair(
    ctx:*mut c_void,state:*const c_void,owner:u64,sequence:u16,
    off_a:u64,count_a:u32,off_b:u64,count_b:u32,out:*mut u64,a:*mut u8,b:*mut u8,
)->i32{
    if ctx.is_null() || owner<16 || sequence==0 || off_a%4096!=0 || off_b%4096!=0 ||
       !(1..=4).contains(&count_a) || count_b>4 || (count_b==0&&off_b!=0) ||
       (out as usize)%core::mem::align_of::<u64>()!=0 ||
       (state as usize)%core::mem::align_of::<Volume>()!=0 ||
       !disjoint(&[(state as usize,core::mem::size_of::<Volume>()),(out as usize,8*8),
                   (a as usize,MAX_RECORD),(b as usize,MAX_RECORD)]) {return EINVAL;}
    let v=unsafe{&*state.cast::<Volume>()};
    let a=unsafe{slice::from_raw_parts_mut(a,MAX_RECORD)};
    let b=unsafe{slice::from_raw_parts_mut(b,MAX_RECORD)};
    let mut plans=[0u64;8];
    let result=(||->Res<()>{
        let f=FileMapping::new(v,ctx,owner,sequence,a,b)?;
        verify_write_mapping(v,ctx,owner,sequence,&f,a,b)?;
        let n=count_a as usize;plan_overwrite(v,owner,&f,off_a,n*4096,&mut plans[..n])?;
        if count_b!=0{let n=count_b as usize;plan_overwrite(v,owner,&f,off_b,n*4096,&mut plans[4..4+n])?;}
        Ok(())
    })();
    match result{Ok(())=>{unsafe{core::ptr::copy_nonoverlapping(plans.as_ptr(),out,8)};0},Err(e)=>e}
}

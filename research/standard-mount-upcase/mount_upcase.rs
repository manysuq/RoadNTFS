// SPDX-License-Identifier: GPL-2.0-only
//! Before publication of the superblock: resolve all 32 UpCase pages using
//! the exact same native parser as each original read_file call. C owns
//! the synchronous coherent buffer references and complete output.
use super::*;
#[path="upcase_plan.rs"] mod upcase_plan;
const B:usize=4096;
const N:usize=UPCASE_BYTES/B;
const _:()=assert!(UPCASE_BYTES==128*1024&&N==32);
fn map(v:&Volume,runs:&Runs,i:usize)->Res<Option<u64>> {
 let off=(i as u64).checked_mul(B as u64).ok_or(OVERFLOW)?;
 let r=runs.from_offset(off)?.first().ok_or(EIO)?;
 upcase_plan::page(off,r.logical,r.bytes,r.disk,v.geometry.volume_bytes)
}
fn upcase_pages(v:&Volume,ctx:*mut c_void,seq:u16,scratch:&mut[u8],out:&mut[u64])->Res<bool>{
 if v.requires_ro()||v.geometry.sector!=512||v.geometry.cluster!=B as u64||v.geometry.record_size!=1024{return Ok(false);}
 let rec=v.record(ctx,10,scratch)?;let mi=info(rec)?;
 if mi.sequence!=seq||mi.directory!=0||mi.size!=UPCASE_BYTES as u64{return Err(EIO);}
 let a=data_attr(rec)?.ok_or(EIO)?;
 if a.resident{return Ok(false);}
 // Same allow_sparse, attribute decoding and flags as the scalar reader.
 // Sparse/uninitialized or noncanonical shape selects exact scalar before
 // any candidate DATA I/O; no successful prefix is ever accepted.
 let (runs,size,init)=a.nonresident(v.geometry,true)?;
 if size!=mi.size||init!=size{return Ok(false);}
 for i in 0..N{if map(v,&runs,i)?.is_none(){return Ok(false);}}
 for (i,p) in out.iter_mut().enumerate(){*p=map(v,&runs,i)?.ok_or(EIO)?;}
 Ok(true)
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_mount_upcase_plan(ctx:*mut c_void,state:*const c_void,state_len:usize,seq:u16,
 plan:*mut u64,n:usize,scratch:*mut u8,len:usize)->i32{
 if ctx.is_null()||state.is_null()||!state.cast::<Volume>().is_aligned()||state_len!=size_of::<Volume>()||
    plan.is_null()||!plan.is_aligned()||n!=N||scratch.is_null()||len!=MAX_RECORD{return EINVAL;}
 let disjoint=|a:usize,an:usize,b:usize,bn:usize|match(a.checked_add(an),b.checked_add(bn)){
    (Some(ae),Some(be))=>ae<=b||be<=a,_=>false};
 let pn=n*size_of::<u64>();
 if !disjoint(state as usize,state_len,plan as usize,pn)||!disjoint(state as usize,state_len,scratch as usize,len)||
    !disjoint(plan as usize,pn,scratch as usize,len){return EINVAL;}
 // The caller supplies three distinct C allocations with exact ABI lengths;
 // no alias, user pointer or lifetime beyond this synchronous FFI call.
 let v=unsafe{&*state.cast::<Volume>()};let out=unsafe{slice::from_raw_parts_mut(plan,n)};let tmp=unsafe{slice::from_raw_parts_mut(scratch,len)};
 match upcase_pages(v,ctx,seq,tmp,out){Ok(good)=>good as i32,Err(e)=>e}
}

// SPDX-License-Identifier: GPL-2.0-only
//! Narrow candidate preparation ABI; no I/O or write authorization.
#![allow(unreachable_pub)]
use core::{ffi::c_void,mem::{size_of,align_of},slice};
use super::direct_native::{self as d,authority::Layout,parent::Binding,
    capture::{self,ReadSpan,MetaDelta,Phase,CandidateWorkspace,FutureBlocks}};
#[no_mangle]
pub extern "C" fn rntfs_direct_candidate_size()->usize{size_of::<CandidateWorkspace<'static>>()}
#[no_mangle]
pub extern "C" fn rntfs_direct_future_size()->usize{size_of::<FutureBlocks<'static>>()}
#[no_mangle]
pub unsafe extern "C" fn rntfs_direct_prepare_pair(seed:*const u8,live:*const u8,len:usize,
    ids:*const u64,plan:*const ReadSpan,count:usize,phase:u32,ticks:u64,
    work:*mut c_void,ws:usize,future:*mut c_void,fs:usize,out:*mut MetaDelta)->i32{
    if seed.is_null()||live.is_null()||len==0||len>capture::MAX_BUNDLE||
       ids.is_null()||!ids.is_aligned()||plan.is_null()||!plan.is_aligned()||count==0||count>capture::MAX_PLAN||
       work.is_null()||ws!=size_of::<CandidateWorkspace<'static>>()||
       (work as usize)%align_of::<CandidateWorkspace<'static>>()!=0||
       future.is_null()||fs!=size_of::<FutureBlocks<'static>>()||
       (future as usize)%align_of::<FutureBlocks<'static>>()!=0||out.is_null()||!out.is_aligned(){return -22}
    let ids=unsafe{slice::from_raw_parts(ids,9)};
    let convert=||->Option<Layout>{Some(Layout{binding:Binding{file:ids[0].try_into().ok()?,
        file_seq:ids[1].try_into().ok()?,parent:ids[2].try_into().ok()?,
        parent_seq:ids[3].try_into().ok()?,volume_clusters:ids[4]},
        reserve:ids[5].try_into().ok()?,reserve_seq:ids[6].try_into().ok()?,
        control:ids[7].try_into().ok()?,control_seq:ids[8].try_into().ok()?})};
    let identity=match convert(){Some(x)=>x,None=>return -117};
    let kind=match phase{0 if ticks==0=>Phase::SetDirty,1 if ticks!=0=>Phase::Times(d::Times{mtime:ticks,ctime:ticks}),
        2 if ticks==0=>Phase::ClearDirty,_=>return -22};
    // All buffers are distinct mount-owned allocations retained under
    // write_lock. No references survive the synchronous call. The future
    // descriptor array is independently allocated, not self-referential.
    let p=work.cast::<CandidateWorkspace<'_>>();let f=future.cast::<FutureBlocks<'_>>();
    unsafe{p.write(CandidateWorkspace::EMPTY);f.write(FutureBlocks::EMPTY);core::ptr::write_bytes(out,0,2);}
    let seed=unsafe{slice::from_raw_parts(seed,len)};
    let live=unsafe{slice::from_raw_parts(live,len)};
    let plan=unsafe{slice::from_raw_parts(plan,count)};
    match capture::prepare_pair(seed,live,identity,plan,kind,unsafe{&mut *p},unsafe{&mut *f},unsafe{&mut *out.cast::<[MetaDelta;2]>()}){
        Ok(())=>0,Err(d::Error::Unsupported)=>-95,Err(d::Error::Identity)=>-129,Err(_)=>-117
    }
}


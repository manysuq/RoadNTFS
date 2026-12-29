// SPDX-License-Identifier: GPL-2.0-only
//! Mount-private immutable selected locator ABI; no I/O or write permission.
#![allow(unreachable_pub)]
use core::{ffi::c_void,mem::{size_of,align_of},slice};
use super::direct_native::{self as d,authority::Layout,parent::{Binding,SelectedLocator},
    capture::{self,ReadSpan,MetaDelta,CandidateWorkspace}};
fn layout(ids:&[u64])->Option<Layout>{
    Some(Layout{binding:Binding{file:ids[0].try_into().ok()?,file_seq:ids[1].try_into().ok()?,
        parent:ids[2].try_into().ok()?,parent_seq:ids[3].try_into().ok()?,volume_clusters:ids[4]},
        reserve:ids[5].try_into().ok()?,reserve_seq:ids[6].try_into().ok()?,
        control:ids[7].try_into().ok()?,control_seq:ids[8].try_into().ok()?})
}
fn err(e:d::Error)->i32{match e{d::Error::Unsupported=>-95,d::Error::Identity=>-129,_=>-117}}
#[no_mangle]
pub extern "C" fn rntfs_direct_locator_size()->usize{size_of::<SelectedLocator>()}
#[no_mangle]
pub unsafe extern "C" fn rntfs_direct_locator_bind(seed:*const u8,live:*const u8,len:usize,ids:*const u64,
    work:*mut c_void,ws:usize,locator:*mut c_void,ls:usize,report:*mut u64)->i32{
    if seed.is_null()||live.is_null()||len==0||len>capture::MAX_BUNDLE||ids.is_null()||!ids.is_aligned()||
       work.is_null()||ws!=size_of::<CandidateWorkspace<'static>>()||
       (work as usize)%align_of::<CandidateWorkspace<'static>>()!=0||
       locator.is_null()||ls!=size_of::<SelectedLocator>()||(locator as usize)%align_of::<SelectedLocator>()!=0||
       report.is_null()||!report.is_aligned(){return -22}
    let Some(identity)=layout(unsafe{slice::from_raw_parts(ids,9)})else{return -117};
    // Nonoverlapping private mount allocations, already fully admitted
    // seed/live cohort. Only this one successful binding initializes
    // the opaque locator. All temporary borrowing descriptors stay scoped.
    let p=work.cast::<CandidateWorkspace<'_>>();
    unsafe{p.write(CandidateWorkspace::EMPTY);}
    let seed=unsafe{slice::from_raw_parts(seed,len)};
    let live=unsafe{slice::from_raw_parts(live,len)};
    match capture::bind_locator(seed,live,identity,unsafe{&mut *p}){
        Ok(loc)=>{
            let(v,l,dup)=loc.location();let(si,fn_dup)=loc.offsets();let(keys,pages,depth)=loc.tree_shape();
            unsafe{
                locator.cast::<SelectedLocator>().write(loc);
                slice::from_raw_parts_mut(report,8).copy_from_slice(&[v as u64,l,dup as u64,si as u64,
                    fn_dup as u64,keys as u64,pages as u64,depth as u64]);
            }
            0
        },
        Err(e)=>err(e)
    }
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_direct_prepare_local(seed:*const u8,live:*const u8,len:usize,ids:*const u64,
    plan:*const ReadSpan,count:usize,locator:*const c_void,ls:usize,ticks:u64,
    work:*mut c_void,ws:usize,out:*mut MetaDelta)->i32{
    if seed.is_null()||live.is_null()||len==0||len>capture::MAX_BUNDLE||ids.is_null()||!ids.is_aligned()||
       plan.is_null()||!plan.is_aligned()||count==0||count>capture::MAX_PLAN||ticks==0||
       work.is_null()||ws!=size_of::<CandidateWorkspace<'static>>()||
       (work as usize)%align_of::<CandidateWorkspace<'static>>()!=0||
       locator.is_null()||ls!=size_of::<SelectedLocator>()||(locator as usize)%align_of::<SelectedLocator>()!=0||
       out.is_null()||!out.is_aligned(){return -22}
    let Some(identity)=layout(unsafe{slice::from_raw_parts(ids,9)})else{return -117};
    // C owns the initialized immutable locator from a successful full
    // bind; no subsequent mutation or user pointer is possible.
    let loc=unsafe{&*locator.cast::<SelectedLocator>()};
    let p=work.cast::<CandidateWorkspace<'_>>();unsafe{p.write(CandidateWorkspace::EMPTY);core::ptr::write_bytes(out,0,2);}
    let seed=unsafe{slice::from_raw_parts(seed,len)};let live=unsafe{slice::from_raw_parts(live,len)};
    let plan=unsafe{slice::from_raw_parts(plan,count)};
    match capture::prepare_local_pair(seed,live,identity,plan,loc,d::Times{mtime:ticks,ctime:ticks},
        unsafe{&mut *p},unsafe{&mut *out.cast::<[MetaDelta;2]>()}){
        Ok(())=>0,Err(e)=>err(e)
    }
}


// SPDX-License-Identifier: GPL-2.0-only
// Appended to direct_local_ffi. Private mount-owned typed allocation.
use capture::{BoundUpdate,StampWork};
#[no_mangle] pub extern "C" fn rntfs_bound_size()->usize{size_of::<BoundUpdate>()}
#[no_mangle] pub extern "C" fn rntfs_stamp_size()->usize{size_of::<StampWork>()}
#[no_mangle]
pub unsafe extern "C" fn rntfs_bound_init(
    seed:*const u8,live:*const u8,len:usize,ids:*const u64,
    full:*const ReadSpan,count:usize,scope:*const ReadSpan,n:usize,
    loc:*const c_void,ls:usize,dst:*mut c_void,ds:usize,scratch:*mut c_void,ws:usize)->i32{
    if len==0||len>capture::MAX_BUNDLE||seed.is_null()||live.is_null()||
        ids.is_null()||!ids.is_aligned()||full.is_null()||!full.is_aligned()||
        scope.is_null()||!scope.is_aligned()||count==0||count>capture::MAX_PLAN||
        n==0||n>capture::MAX_PLAN||loc.is_null()||!loc.cast::<SelectedLocator>().is_aligned()||
        ls!=size_of::<SelectedLocator>()||dst.is_null()||!dst.cast::<BoundUpdate>().is_aligned()||
        ds!=size_of::<BoundUpdate>()||scratch.is_null()||!scratch.cast::<StampWork>().is_aligned()||
        ws!=size_of::<StampWork>(){return -22}
    let Some(id)=layout(unsafe{slice::from_raw_parts(ids,9)})else{return -117};
    match unsafe{capture::bind_update(slice::from_raw_parts(seed,len),slice::from_raw_parts(live,len),id,
        slice::from_raw_parts(full,count),slice::from_raw_parts(scope,n),&*loc.cast::<SelectedLocator>())}{
        Ok(b)=>{unsafe{dst.cast::<BoundUpdate>().write(b);scratch.cast::<StampWork>().write(StampWork::EMPTY);}0},
        Err(e)=>err(e)
    }
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_bound_prepare(
    seed:*const u8,live:*const u8,len:usize,bound:*const c_void,ds:usize,
    scratch:*mut c_void,ws:usize,ticks:u64,out:*mut MetaDelta)->i32{
    if len==0||len>capture::MAX_BUNDLE||seed.is_null()||live.is_null()||ticks==0||
        bound.is_null()||!bound.cast::<BoundUpdate>().is_aligned()||ds!=size_of::<BoundUpdate>()||
        scratch.is_null()||!scratch.cast::<StampWork>().is_aligned()||ws!=size_of::<StampWork>()||
        out.is_null()||!out.is_aligned(){return -22}
    // C owns all distinct allocations, validates sizes, serializes one
    // mount epoch, and sets bound_ready only on successful initialization.
    let result=unsafe{capture::prepare_bound(slice::from_raw_parts(seed,len),slice::from_raw_parts(live,len),
        &*bound.cast::<BoundUpdate>(),d::Times{mtime:ticks,ctime:ticks},&mut *scratch.cast::<StampWork>(),
        &mut *out.cast::<[MetaDelta;2]>())};
    match result{Ok(())=>0,Err(e)=>err(e)}
}

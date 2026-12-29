// SPDX-License-Identifier: GPL-2.0-only
use d::parent::RawFileProof;
#[no_mangle] pub extern "C" fn rntfs_raw_stamp_size()->usize{size_of::<RawFileProof>()}
#[no_mangle]
pub unsafe extern "C" fn rntfs_raw_stamp_init(
    seed:*const u8,live:*const u8,len:usize,bound:*const c_void,ds:usize,
    stamp:*mut c_void,ws:usize,raw:*mut c_void,rs:usize)->i32{
    if len==0||len>capture::MAX_BUNDLE||seed.is_null()||live.is_null()||
        bound.is_null()||!bound.cast::<BoundUpdate>().is_aligned()||ds!=size_of::<BoundUpdate>()||
        stamp.is_null()||!stamp.cast::<StampWork>().is_aligned()||ws!=size_of::<StampWork>()||
        raw.is_null()||!raw.cast::<RawFileProof>().is_aligned()||rs!=size_of::<RawFileProof>(){return -22}
    // The single successful bound mount initialization owns these
    // disjoint allocations; no retained borrowed buffers.
    match unsafe{capture::bind_raw_file(slice::from_raw_parts(seed,len),slice::from_raw_parts(live,len),
        &*bound.cast::<BoundUpdate>(),&mut *stamp.cast::<StampWork>())}{
        Ok(r)=>{unsafe{raw.cast::<RawFileProof>().write(r);}0},Err(e)=>err(e)
    }
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_raw_stamp_prepare(
    seed:*const u8,live:*const u8,len:usize,bound:*const c_void,ds:usize,
    stamp:*mut c_void,ws:usize,raw:*const c_void,rs:usize,ticks:u64,out:*mut MetaDelta)->i32{
    if len==0||len>capture::MAX_BUNDLE||seed.is_null()||live.is_null()||ticks==0||
        bound.is_null()||!bound.cast::<BoundUpdate>().is_aligned()||ds!=size_of::<BoundUpdate>()||
        stamp.is_null()||!stamp.cast::<StampWork>().is_aligned()||ws!=size_of::<StampWork>()||
        raw.is_null()||!raw.cast::<RawFileProof>().is_aligned()||rs!=size_of::<RawFileProof>()||
        out.is_null()||!out.is_aligned(){return -22}
    let result=unsafe{capture::prepare_raw_bound(slice::from_raw_parts(seed,len),slice::from_raw_parts(live,len),
        &*bound.cast::<BoundUpdate>(),&*raw.cast::<RawFileProof>(),d::Times{mtime:ticks,ctime:ticks},
        &mut *stamp.cast::<StampWork>(),&mut *out.cast::<[MetaDelta;2]>())};
    match result{Ok(())=>0,Err(e)=>err(e)}
}

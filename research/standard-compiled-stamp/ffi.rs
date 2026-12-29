// SPDX-License-Identifier: GPL-2.0-only
use capture::CompiledStamp;
#[no_mangle] pub extern "C" fn rntfs_compiled_stamp_size()->usize{size_of::<CompiledStamp>()}
#[no_mangle]
pub unsafe extern "C" fn rntfs_compiled_stamp_init(
    seed:*const u8,live:*const u8,len:usize,bound:*const c_void,ds:usize,
    stamp:*mut c_void,ws:usize,raw:*const c_void,rs:usize,compiled:*mut c_void,cs:usize)->i32{
    if len==0||len>capture::MAX_BUNDLE||seed.is_null()||live.is_null()||
        bound.is_null()||!bound.cast::<BoundUpdate>().is_aligned()||ds!=size_of::<BoundUpdate>()||
        stamp.is_null()||!stamp.cast::<StampWork>().is_aligned()||ws!=size_of::<StampWork>()||
        raw.is_null()||!raw.cast::<RawFileProof>().is_aligned()||rs!=size_of::<RawFileProof>()||
        compiled.is_null()||!compiled.cast::<CompiledStamp>().is_aligned()||cs!=size_of::<CompiledStamp>(){return -22}
    match unsafe{capture::bind_compiled_stamp(slice::from_raw_parts(seed,len),slice::from_raw_parts(live,len),
        &*bound.cast::<BoundUpdate>(),&*raw.cast::<RawFileProof>(),&mut *stamp.cast::<StampWork>())}{
        Ok(r)=>{unsafe{compiled.cast::<CompiledStamp>().write(r);}0},Err(e)=>err(e)
    }
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_compiled_stamp_prepare(
    seed:*const u8,live:*const u8,len:usize,bound:*const c_void,ds:usize,
    raw:*const c_void,rs:usize,compiled:*const c_void,cs:usize,ticks:u64,out:*mut MetaDelta)->i32{
    if len==0||len>capture::MAX_BUNDLE||seed.is_null()||live.is_null()||ticks==0||
        bound.is_null()||!bound.cast::<BoundUpdate>().is_aligned()||ds!=size_of::<BoundUpdate>()||
        raw.is_null()||!raw.cast::<RawFileProof>().is_aligned()||rs!=size_of::<RawFileProof>()||
        compiled.is_null()||!compiled.cast::<CompiledStamp>().is_aligned()||cs!=size_of::<CompiledStamp>()||
        out.is_null()||!out.is_aligned(){return -22}
    let result=unsafe{capture::prepare_compiled_stamp(slice::from_raw_parts(seed,len),slice::from_raw_parts(live,len),
        &*bound.cast::<BoundUpdate>(),&*raw.cast::<RawFileProof>(),&*compiled.cast::<CompiledStamp>(),
        d::Times{mtime:ticks,ctime:ticks},&mut *out.cast::<[MetaDelta;2]>())};
    match result{Ok(())=>0,Err(e)=>err(e)}
}

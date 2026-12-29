// SPDX-License-Identifier: GPL-2.0-only
// Appended to existing mount-private ABI. No I/O authority. C owns exact
// heap allocations and holds write_lock for every call and const view use.
use capture::{NativeMetaTxn,Phase};
#[repr(C)] pub struct NativeMetaView { pair:*const MetaDelta,before:*const u8 }
#[no_mangle] pub extern "C" fn rntfs_native_meta_txn_size()->usize{size_of::<NativeMetaTxn>()}
fn valid_native_meta(p:*mut c_void,n:usize)->bool{!p.is_null()&&p.cast::<NativeMetaTxn>().is_aligned()&&n==size_of::<NativeMetaTxn>()}
#[no_mangle]
pub unsafe extern "C" fn rntfs_native_meta_txn_init(seed:*const u8,live:*const u8,len:usize,ids:*const u64,
    full:*const ReadSpan,count:usize,scope:*const ReadSpan,n:usize,loc:*const c_void,ls:usize,
    scratch:*mut c_void,ws:usize,txn:*mut c_void,ts:usize)->i32{
    if len==0||len>capture::MAX_BUNDLE||seed.is_null()||live.is_null()||ids.is_null()||!ids.is_aligned()||
        full.is_null()||!full.is_aligned()||count==0||count>capture::MAX_PLAN||scope.is_null()||!scope.is_aligned()||
        n==0||n>capture::MAX_PLAN||loc.is_null()||!loc.cast::<SelectedLocator>().is_aligned()||ls!=size_of::<SelectedLocator>()||
        scratch.is_null()||!scratch.cast::<StampWork>().is_aligned()||ws!=size_of::<StampWork>()||!valid_native_meta(txn,ts){return -22}
    let Some(id)=layout(unsafe{slice::from_raw_parts(ids,9)})else{return -117};
    let w=scratch.cast::<StampWork>();unsafe{w.write(StampWork::EMPTY);}
    match unsafe{NativeMetaTxn::bind_at(txn.cast(),slice::from_raw_parts(seed,len),slice::from_raw_parts(live,len),id,
       slice::from_raw_parts(full,count),slice::from_raw_parts(scope,n),&*loc.cast::<SelectedLocator>(),&mut *w)}{
        Ok(())=>0,Err(e)=>err(e)
    }
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_native_meta_txn_prepare(seed:*const u8,live:*const u8,len:usize,txn:*mut c_void,
    ts:usize,phase:u32,ticks:u64,view:*mut NativeMetaView)->i32{
    if len==0||len>capture::MAX_BUNDLE||seed.is_null()||live.is_null()||!valid_native_meta(txn,ts)||view.is_null()||!view.is_aligned(){return -22}
    unsafe{view.write(NativeMetaView{pair:core::ptr::null(),before:core::ptr::null()});}
    let t=unsafe{&mut *txn.cast::<NativeMetaTxn>()};
    let p=match phase{0 if ticks==0=>Phase::SetDirty,1 if ticks!=0=>Phase::Times(d::Times{mtime:ticks,ctime:ticks}),
        2 if ticks==0=>Phase::ClearDirty,_=>{t.poison();return -22}};
    match t.prepare(unsafe{slice::from_raw_parts(seed,len)},unsafe{slice::from_raw_parts(live,len)},p).and_then(|_|t.pending()){
        Ok((pair,before))=>{unsafe{view.write(NativeMetaView{pair,before});}0},
        Err(e)=>{t.poison();err(e)}
    }
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_native_meta_txn_commit(live:*mut u8,len:usize,txn:*mut c_void,ts:usize,phase:u32)->i32{
    if len==0||len>capture::MAX_BUNDLE||live.is_null()||!valid_native_meta(txn,ts){return -22}
    match unsafe{(&mut *txn.cast::<NativeMetaTxn>()).commit(slice::from_raw_parts_mut(live,len),phase)}{
        Ok(())=>0,Err(e)=>err(e)
    }
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_native_meta_txn_poison(txn:*mut c_void,ts:usize)->u32{
    if !valid_native_meta(txn,ts){return u32::MAX}
    unsafe{(&mut *txn.cast::<NativeMetaTxn>()).poison()}
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_native_meta_txn_state(txn:*mut c_void,ts:usize)->u32{
    if !valid_native_meta(txn,ts){return u32::MAX}
    unsafe{(&*txn.cast::<NativeMetaTxn>()).state_code()}
}

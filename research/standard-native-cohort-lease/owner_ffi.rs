// SPDX-License-Identifier: GPL-2.0-only
// Private only: the C allocator initially owns the captured allocation;
// successful bind transfers mutable and release ownership into Rust.
use capture::OwnedMetaTxn;
#[repr(C)] pub struct OwnedCohortView {pair:*const MetaDelta,before:[*const u8;2],token:u64}
#[no_mangle] pub extern "C" fn rntfs_owned_cohort_size()->usize{size_of::<OwnedMetaTxn>()}
fn valid_owned_txn(p:*mut c_void,n:usize)->bool{!p.is_null()&&p.cast::<OwnedMetaTxn>().is_aligned()&&n==size_of::<OwnedMetaTxn>()}
#[no_mangle]
pub unsafe extern "C" fn rntfs_owned_cohort_init(seed:*const u8,live:*mut u8,len:usize,ids:*const u64,
    full:*const ReadSpan,count:usize,scope:*const ReadSpan,n:usize,loc:*const c_void,ls:usize,
    scratch:*mut c_void,ws:usize,txn:*mut c_void,ts:usize)->i32{
    if len==0||len>capture::MAX_BUNDLE||seed.is_null()||live.is_null()||ids.is_null()||!ids.is_aligned()||
       full.is_null()||!full.is_aligned()||count==0||count>capture::MAX_PLAN||scope.is_null()||!scope.is_aligned()||
       n==0||n>capture::MAX_PLAN||loc.is_null()||!loc.cast::<SelectedLocator>().is_aligned()||ls!=size_of::<SelectedLocator>()||
       scratch.is_null()||!scratch.cast::<StampWork>().is_aligned()||ws!=size_of::<StampWork>()||!valid_owned_txn(txn,ts){return -22}
    let Some(id)=layout(unsafe{slice::from_raw_parts(ids,9)})else{return -117};
    let w=scratch.cast::<StampWork>();unsafe{w.write(StampWork::EMPTY);}
    match unsafe{OwnedMetaTxn::bind_at(txn.cast(),slice::from_raw_parts(seed,len),live,len,id,
      slice::from_raw_parts(full,count),slice::from_raw_parts(scope,n),&*loc.cast::<SelectedLocator>(),&mut *w)}{
        Ok(())=>0,Err(e)=>err(e)
    }
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_owned_cohort_prepare(seed:*const u8,len:usize,txn:*mut c_void,ts:usize,
    phase:u32,ticks:u64,view:*mut OwnedCohortView)->i32{
    if len==0||len>capture::MAX_BUNDLE||seed.is_null()||!valid_owned_txn(txn,ts)||view.is_null()||!view.is_aligned(){return -22}
    unsafe{view.write(OwnedCohortView{pair:core::ptr::null(),before:[core::ptr::null();2],token:0});}
    let t=unsafe{&mut *txn.cast::<OwnedMetaTxn>()};
    let p=match phase{0 if ticks==0=>Phase::SetDirty,1 if ticks!=0=>Phase::Times(d::Times{mtime:ticks,ctime:ticks}),
        2 if ticks==0=>Phase::ClearDirty,_=>{t.poison();return -22}};
    match t.prepare(unsafe{slice::from_raw_parts(seed,len)},p).and_then(|_|t.pending()){
        Ok((pair,before,token))=>{unsafe{view.write(OwnedCohortView{pair,before,token});}0},
        Err(e)=>{t.poison();err(e)}
    }
}
#[no_mangle] pub unsafe extern "C" fn rntfs_owned_cohort_commit(txn:*mut c_void,ts:usize,phase:u32,token:u64)->i32{
    if !valid_owned_txn(txn,ts){return -22}
    match unsafe{(&mut *txn.cast::<OwnedMetaTxn>()).commit(phase,token)}{Ok(())=>0,Err(e)=>err(e)}
}
#[no_mangle] pub unsafe extern "C" fn rntfs_owned_cohort_poison(txn:*mut c_void,ts:usize)->u32{
    if !valid_owned_txn(txn,ts){return u32::MAX}
    unsafe{(&mut *txn.cast::<OwnedMetaTxn>()).poison()}
}
#[no_mangle] pub unsafe extern "C" fn rntfs_owned_cohort_state(txn:*mut c_void,ts:usize)->u32{
    if !valid_owned_txn(txn,ts){return u32::MAX}
    unsafe{(&*txn.cast::<OwnedMetaTxn>()).state_code()}
}
#[no_mangle] pub unsafe extern "C" fn rntfs_owned_cohort_release(txn:*mut c_void,ts:usize)->*mut u8{
    if !valid_owned_txn(txn,ts){return core::ptr::null_mut()}
    unsafe{(&mut *txn.cast::<OwnedMetaTxn>()).release()}
}

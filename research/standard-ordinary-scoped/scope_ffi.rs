#[no_mangle]
pub unsafe extern "C" fn rntfs_direct_ordinary_scope(seed:*const u8,live:*const u8,len:usize,ids:*const u64,
    full:*const ReadSpan,count:usize,locator:*const c_void,ls:usize,out:*mut ReadSpan,cap:usize,
    used:*mut usize,path:*mut usize)->i32{
    if seed.is_null()||live.is_null()||len==0||len>capture::MAX_BUNDLE||ids.is_null()||!ids.is_aligned()||
       full.is_null()||!full.is_aligned()||count==0||count>capture::MAX_PLAN||
       locator.is_null()||ls!=size_of::<SelectedLocator>()||(locator as usize)%align_of::<SelectedLocator>()!=0||
       out.is_null()||!out.is_aligned()||cap!=capture::MAX_PLAN||used.is_null()||!used.is_aligned()||
       path.is_null()||!path.is_aligned(){return -22}
    let Some(identity)=layout(unsafe{slice::from_raw_parts(ids,9)})else{return -117};
    let loc=unsafe{&*locator.cast::<SelectedLocator>()};
    // Only during initial mount, after complete current and ownership
    // admission. Distinct mount-owned allocations; no references escape.
    match capture::ordinary_scope(unsafe{slice::from_raw_parts(seed,len)},unsafe{slice::from_raw_parts(live,len)},
        identity,unsafe{slice::from_raw_parts(full,count)},loc,unsafe{slice::from_raw_parts_mut(out,cap)}){
        Ok((n,p))=>{unsafe{*used=n;*path=p;}0},
        Err(e)=>err(e)
    }
}


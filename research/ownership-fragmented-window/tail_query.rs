// This helper reports a cached, already qualified ordinary FILE run for
// comparison against a registered physical allocation. It is not a user I/O
// interface and never reads or writes DATA. Logical EOF remains authoritative.
#[no_mangle]
pub unsafe extern "C" fn rntfs_lab_cached_alloc_piece(state:*const c_void,file:*const c_void,
 off:u64,logical:u64,phys:*mut u64,remaining:*mut u64)->i32{
 let Some(v)=(unsafe{state.cast::<Volume>().as_ref()})else{return EINVAL;};
 if phys.is_null() || remaining.is_null() || !phys.is_aligned() || !remaining.is_aligned() || !off.is_multiple_of(4096){return EINVAL;}
 let result=(||->Res<(u64,u64)>{
  let f=unsafe{cached_mapping(file)}?;
  if f.size!=logical||f.initialized!=logical||off>=logical||f.compression_unit!=0||f.resident_len.is_some(){return Err(EUCLEAN);}
  let r=f.runs.from_offset(off)?.first().ok_or(EUCLEAN)?;
  let at=off.checked_sub(r.logical).ok_or(EUCLEAN)?;let span=r.bytes.checked_sub(at).ok_or(EUCLEAN)?;
  let p=r.disk.checked_add(at).ok_or(OVERFLOW)?;
  if r.disk==SPARSE||span==0||!span.is_multiple_of(4096)||!p.is_multiple_of(4096)||p.checked_add(span).ok_or(OVERFLOW)?>v.geometry.volume_bytes{return Err(EUCLEAN);}
  Ok((p,span))
 })();
 match result{Ok((p,n))=>{unsafe{*phys=p;*remaining=n;}1},Err(e)=>e}
}

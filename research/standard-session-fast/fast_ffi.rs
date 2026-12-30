// Separate narrow Standard NORMAL authority cached resolver. All allocations
// must be live, initialized by Rust, and immutable for this synchronous call;
// length checks precede either header dereference and any Run slice creation.
// This is an FFI boundary check, not an external raw writer exclusion proof.
#[no_mangle]
pub unsafe extern "C" fn rntfs_lab_fast_cached_piece(state:*const c_void,state_len:usize,
 file:*const c_void,file_len:usize,off:u64,logical:u64,phys:*mut u64,remaining:*mut u64)->i32{
 if state.is_null() || state_len!=size_of::<Volume>() || (state as usize)%core::mem::align_of::<Volume>()!=0 ||
    file.is_null() || file_len!=map_bytes(LAB_NATIVE_RUNS) || (file as usize)%core::mem::align_of::<CachedFile>()!=0 ||
    phys.is_null() || remaining.is_null() || phys==remaining || !phys.is_aligned() || !remaining.is_aligned() ||
    !off.is_multiple_of(4096) || !logical.is_multiple_of(4096) || logical==0 || off>=logical {return EINVAL;}
 let (sp,fp,po,no)=(state as usize,file as usize,phys as usize,remaining as usize);
 let Some(se)=sp.checked_add(state_len)else{return EINVAL;};let Some(fe)=fp.checked_add(file_len)else{return EINVAL;};
 let Some(pe)=po.checked_add(size_of::<u64>())else{return EINVAL;};let Some(ne)=no.checked_add(size_of::<u64>())else{return EINVAL;};
 if (sp<fe&&fp<se)||(po<se&&sp<pe)||(po<fe&&fp<pe)||(no<se&&sp<ne)||(no<fe&&fp<ne)||(po<ne&&no<pe){return EINVAL;}
 let v=unsafe{&*state.cast::<Volume>()};
 let h=unsafe{&*file.cast::<CachedFile>()};
 let result=(||->Res<(u64,u64)>{
  if h.capacity!=LAB_NATIVE_RUNS || h.count==0 || h.count>h.capacity || h.listed || h.resident_len.is_some() ||
     h.compression_unit!=0 || h.size!=logical || h.initialized!=logical || h.covered!=logical ||
     v.geometry.cluster!=4096 || logical>v.geometry.volume_bytes {return Err(EUCLEAN);}
  // Header capacity and actual exact C allocation length are both proved.
  let runs=unsafe{slice::from_raw_parts(file.cast::<u8>().add(size_of::<CachedFile>()).cast::<Run>(),h.count)};
  let at=runs.partition_point(|r|r.logical.saturating_add(r.bytes)<=off);
  let r=runs.get(at).ok_or(EUCLEAN)?;
  if r.disk==SPARSE || r.disk==0 || !r.disk.is_multiple_of(4096) || !r.logical.is_multiple_of(4096) ||
     !r.bytes.is_multiple_of(4096) || r.bytes==0 || r.logical.checked_add(r.bytes).ok_or(OVERFLOW)?>logical ||
     r.disk.checked_add(r.bytes).ok_or(OVERFLOW)?>v.geometry.volume_bytes{return Err(EUCLEAN);}
  let delta=off.checked_sub(r.logical).ok_or(EUCLEAN)?;
  let span=r.bytes.checked_sub(delta).ok_or(EUCLEAN)?;
  let p=r.disk.checked_add(delta).ok_or(OVERFLOW)?;
  if span<4096 || !span.is_multiple_of(4096) || p.checked_add(span).ok_or(OVERFLOW)?>v.geometry.volume_bytes{return Err(EUCLEAN);}
  Ok((p,span))
 })();
 match result{Ok((p,n))=>{unsafe{*phys=p;*remaining=n;}1},Err(e)=>e}
}

#[cfg(test)]
mod standard_fast_ffi_test {
 use super::*;
 use core::ptr;
 #[test]
 fn exact_lengths_plain_initialized_runs_and_no_failed_output(){
  const B:u64=4096;
  let v=Volume{geometry:Geometry{volume_bytes:128*B,sector:512,cluster:B,record_size:1024,mft_offset:4*B,serial:3},
   mft:RunStorage{values:[EMPTY_RUN;MAX_RUNS],count:0,covered:0},records:32,mft_listed:false,root_listed:false,large_boot_index:false};
  let st=(&v as *const Volume).cast::<c_void>();let sl=size_of::<Volume>();let fl=map_bytes(LAB_NATIVE_RUNS);
  let mut alloc=vec![0u64;fl/8];assert_eq!(alloc.len()*8,fl);let file=alloc.as_mut_ptr().cast::<c_void>();
  let h=file.cast::<CachedFile>();let r=unsafe{file.cast::<u8>().add(size_of::<CachedFile>()).cast::<Run>()};
  let init=move ||unsafe{ptr::write(h,CachedFile{size:4*B,initialized:4*B,compression_unit:0,covered:4*B,count:2,capacity:LAB_NATIVE_RUNS,resident_len:None,listed:false});
     ptr::write(r,Run{logical:0,bytes:2*B,disk:8*B});ptr::write(r.add(1),Run{logical:2*B,bytes:2*B,disk:20*B});};
  init();let call=|s:*const c_void,ls:usize,f:*const c_void,lf:usize,o:u64,l:u64|{let(mut p,mut n)=(0x1234,0x5678);let rc=unsafe{rntfs_lab_fast_cached_piece(s,ls,f,lf,o,l,&mut p,&mut n)};(rc,p,n)};
  for (i,p,n) in [(0,8,2),(1,9,1),(2,20,2),(3,21,1)]{assert_eq!(call(st,sl,file,fl,i*B,4*B),(1,p*B,n*B));}
  let negative=|s,ls,f,lf,o,l|{let(rc,p,n)=call(s,ls,f,lf,o,l);assert!(rc<0);assert_eq!((p,n),(0x1234,0x5678));};
  for n in 0..fl{negative(st,sl,file,n,0,4*B);}
  for n in 0..sl{negative(st,n,file,fl,0,4*B);}
  negative(st,sl+1,file,fl,0,4*B);negative(st,sl,file,fl+1,0,4*B);
  negative(ptr::null(),sl,file,fl,0,4*B);negative(st,sl,ptr::null(),fl,0,4*B);
  negative(unsafe{st.cast::<u8>().add(1).cast()},sl,file,fl,0,4*B);
  negative(st,sl,unsafe{file.cast::<u8>().add(1).cast()},fl,0,4*B);
  negative(st,sl,file,fl,1,4*B);negative(st,sl,file,fl,4*B,4*B);negative(st,sl,file,fl,0,0);
  negative(st,sl,file,fl,0,3*B);negative(st,sl,file,fl,0,4*B-1);
  macro_rules! bad { ($field:ident,$value:expr) => {{init();unsafe{(*h).$field=$value};negative(st,sl,file,fl,0,4*B);}} }
  bad!(capacity,MAX_RUNS);bad!(count,0);bad!(count,LAB_NATIVE_RUNS+1);bad!(listed,true);bad!(resident_len,Some(12));
  bad!(compression_unit,1);bad!(size,3*B);bad!(initialized,3*B);bad!(covered,3*B);
  for bad in [Run{logical:0,bytes:2*B,disk:SPARSE},Run{logical:0,bytes:2*B,disk:0},Run{logical:0,bytes:2*B,disk:127*B},
      Run{logical:B,bytes:B,disk:8*B},Run{logical:0,bytes:0,disk:8*B},Run{logical:0,bytes:2*B-1,disk:8*B},
      Run{logical:0,bytes:5*B,disk:8*B},Run{logical:0,bytes:2*B,disk:8*B+1},Run{logical:0,bytes:B,disk:u64::MAX-(B-1)}]{
   init();unsafe{ptr::write(r,bad)};negative(st,sl,file,fl,0,4*B);
  }
  init();let mut x=0x1234u64;let xp=&mut x as *mut u64;assert!(unsafe{rntfs_lab_fast_cached_piece(st,sl,file,fl,0,4*B,xp,xp)}<0);assert_eq!(x,0x1234);
  assert!(unsafe{rntfs_lab_fast_cached_piece(st,sl,file,fl,0,4*B,file.cast::<u64>(),xp)}<0);assert_eq!(x,0x1234);
  assert_eq!(call(st,sl,file,fl,0,4*B),(1,8*B,2*B));
 }
}

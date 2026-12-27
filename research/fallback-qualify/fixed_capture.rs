// SPDX-License-Identifier: GPL-2.0-only
// Disposable guest fixture only. No exported write operation. The caller
// serializes both established I/O engines and obtains its generation from
// fresh stable disk control under their shared exclusive admission order.
use super::*;
const STALE:i32=-116;
#[repr(C)]
#[derive(Clone,Copy,PartialEq,Eq)]
pub struct FixedTicket {epoch:u64,owner:u64,off:u64,phys:u64,len:u32,seq:u16,pad:u16}
const _:()=assert!(core::mem::size_of::<FixedTicket>()==40);
fn capture(v:&Volume,ctx:*mut c_void,epoch:u64,owner:u64,seq:u16,off:u64,a:&mut [u8],b:&mut [u8])->Res<FixedTicket>{
 if owner<16 || seq==0 || off%4096!=0 || off.checked_add(4096).is_none(){return Err(EINVAL);}
 // Unlike an inode-cache-only check, independently reopen the FILE record,
 // sequence and DATA runlist from current media and prove sole allocated
 // ownership, including overlaps with other records/attributes and bitmap.
 let f=FileMapping::new(v,ctx,owner,seq,a,b)?;
 verify_write_mapping(v,ctx,owner,seq,&f,a,b)?;
 let mut phys=[0u64;1];plan_overwrite(v,owner,&f,off,4096,&mut phys)?;
 Ok(FixedTicket{epoch,owner,off,phys:phys[0],len:4096,seq,pad:0})
}
fn ranges_disjoint(r:&[(usize,usize)])->bool{
 for (i,&(s,n)) in r.iter().enumerate(){let Some(end)=s.checked_add(n) else{return false;};if s==0{return false;}
  for &(q,l) in &r[..i]{let Some(qend)=q.checked_add(l) else{return false;};if s<qend && q<end {return false;}}
 }true
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_fx_ticket(ctx:*mut c_void,state:*const c_void,epoch:u64,owner:u64,seq:u16,
 off:u64,check:i32,ticket:*mut FixedTicket,a:*mut u8,b:*mut u8)->i32{
 if ctx.is_null() || (check!=0 && check!=1) || (ticket as usize)%core::mem::align_of::<FixedTicket>()!=0 ||
 (state as usize)%core::mem::align_of::<Volume>()!=0 || !ranges_disjoint(&[(state as usize,core::mem::size_of::<Volume>()),
 (ticket as usize,40),(a as usize,MAX_RECORD),(b as usize,MAX_RECORD)]) {return EINVAL;}
 // SAFETY: synthetic C driver owns live, suitably sized separate buffers;
 // no concurrent mapping or scratch mutation during one serialized call.
 let v=unsafe{&*state.cast::<Volume>()}; let t=unsafe{&mut *ticket};
 if check==1 {
  if t.epoch!=epoch{return STALE;}
  if t.owner!=owner||t.seq!=seq||t.off!=off||t.len!=4096||t.pad!=0{return EUCLEAN;}
 }
 let a=unsafe{slice::from_raw_parts_mut(a,MAX_RECORD)};let b=unsafe{slice::from_raw_parts_mut(b,MAX_RECORD)};
 match capture(v,ctx,epoch,owner,seq,off,a,b){
  Ok(live)=>if check==0{*t=live;0}else if *t==live{0}else{EUCLEAN},
  Err(e)=>e
 }
}

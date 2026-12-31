// SPDX-License-Identifier: GPL-2.0-only
//! Host-only bounded direct DATA authority contract model. No device or kernel ABI.
//! Every request/fence requires a current full proof, even while a group is pending.
use std::sync::atomic::{AtomicU64, Ordering};
pub const B:u64=4096;
pub const MAX_PAGES:usize=32;
pub const MAX_MAP:usize=4096;
pub const MAX_GROUP_REQUESTS:u64=128;
pub const MAX_GROUP_BYTES:u64=MAX_GROUP_REQUESTS*MAX_PAGES as u64*B;
static NEXT_INSTANCE:AtomicU64=AtomicU64::new(1);
fn mint_instance()->R<u64>{
 let mut old=NEXT_INSTANCE.load(Ordering::Relaxed);
 loop{let next=old.checked_add(1).ok_or(Error::Capacity)?;match NEXT_INSTANCE.compare_exchange_weak(old,next,Ordering::Relaxed,Ordering::Relaxed){Ok(_)=>return Ok(old),Err(now)=>old=now}}
}
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub enum Error { Admission, Invalid, Stale, Busy, Capacity, Protocol, Io, Short, Terminal, NoPending, NeedsFence }
pub type R<T>=Result<T,Error>;
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub struct Binding {pub mount:u64,pub owner:u64,pub inode:u64,pub sequence:u64,pub generation:u64}
/// These inputs model evidence supplied by independent native validators, not assertions accepted
/// from an ordinary caller. A future adapter must derive them under actual qualified locks.
#[derive(Clone,Copy)]
pub struct Evidence<'a>{pub binding:Binding,pub native:&'a[u64],pub rust:&'a[u64],pub controls:[u8;32],pub full_native:bool,pub clean_cache:bool,pub direct_only:bool,pub normal_no_external_writer:bool}
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub struct Lease {instance:u64,binding:Binding,nonce:u64}
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub struct BioToken {lease:Lease,slot:u8}
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub struct FenceToken {instance:u64,binding:Binding,nonce:u64,through:u64,requests:u64,bytes:u64}
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub enum Operation { DataWrite, Read, Metadata, ZoneAppend }
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub enum Completion { Ok(u64), Failed }
/// An accepted synchronous write is NOT an fsync/durability acknowledgment.
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub struct WriteAccepted {pub sequence:u64,pub bytes:u64}
/// Only finish_fence after successful actual checked lower flush creates this value.
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub struct DurableAck {pub through:u64,pub requests:u64,pub bytes:u64}
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
struct Slot{pages:u32,bytes:u64,complete:bool}
struct Request {lease:Lease,start:u64,bytes:u64,n:usize,plan:[u64;MAX_PAGES],slots:[Option<Slot>;MAX_PAGES],count:usize,submitted:u32,finished:u32,inflight:usize,next_page:usize}
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub struct Observation {pub failed:Option<Error>,pub active:bool,pub inflight:usize,pub fence:bool,pub submitted:u32,pub finished:u32,pub written_seq:u64,pub durable_seq:u64,pub pending_requests:u64,pub pending_bytes:u64}
pub struct Gate {instance:u64,binding:Binding,map:Vec<u64>,controls:[u8;32],nonce:u64,lo:u64,hi:u64,active:Option<Request>,fence:Option<FenceToken>,failed:Option<Error>,written_seq:u64,durable_seq:u64,pending_requests:u64,pending_bytes:u64}
fn mask(first:usize,n:usize)->R<u32>{if n==0||first>=MAX_PAGES||n>MAX_PAGES-first{return Err(Error::Protocol)}let x=if n==32{u32::MAX}else{(1u32<<n)-1};Ok(x<<first)}
fn proof_ok(e:Evidence<'_>)->bool{e.full_native&&e.clean_cache&&e.direct_only&&e.normal_no_external_writer&&e.binding.mount!=0&&e.binding.owner!=0&&e.binding.inode>=16&&e.binding.sequence!=0&&e.binding.generation!=0&&e.native==e.rust&&!e.native.is_empty()&&e.native.len()<=MAX_MAP}
impl Gate{
 pub fn open(e:Evidence<'_>,data_lo:u64,data_hi:u64)->R<Self>{
  if !proof_ok(e)||data_lo<B||data_lo%B!=0||data_hi%B!=0||data_hi<=data_lo{return Err(Error::Admission)}
  let mut sorted=e.native.to_vec();sorted.sort_unstable();
  if sorted.iter().any(|&p|p%B!=0||p<data_lo||p.checked_add(B).map_or(true,|z|z>data_hi))||sorted.windows(2).any(|s|s[0]==s[1]){return Err(Error::Admission)}
  let instance=mint_instance()?;
  Ok(Self{instance,binding:e.binding,map:e.native.to_vec(),controls:e.controls,nonce:0,lo:data_lo,hi:data_hi,active:None,fence:None,failed:None,written_seq:0,durable_seq:0,pending_requests:0,pending_bytes:0})
 }
 fn current(&self,e:Evidence<'_>)->bool{proof_ok(e)&&e.binding==self.binding&&e.controls==self.controls&&e.native==self.map}
 fn poison(&mut self,how:Error)->Error{if self.failed.is_none(){self.failed=Some(how)}how}
 fn ready(&self)->R<()>{if self.failed.is_some(){Err(Error::Terminal)}else if self.active.is_some()||self.fence.is_some(){Err(Error::Busy)}else{Ok(())}}
 fn nonce(&mut self)->R<u64>{match self.nonce.checked_add(1){Some(x)=>{self.nonce=x;Ok(x)},None=>Err(self.poison(Error::Capacity))}}
 pub fn begin(&mut self,e:Evidence<'_>,start:u64,bytes:u64)->R<Lease>{
  self.ready()?;
  if !self.current(e){return Err(self.poison(Error::Stale))}
  if bytes==0||bytes%B!=0||start%B!=0||bytes>MAX_PAGES as u64*B{return Err(Error::Invalid)}
  let limit=self.map.len() as u64*B;let end=start.checked_add(bytes).ok_or(Error::Invalid)?;if end>limit{return Err(Error::Invalid)}
  if self.pending_requests>=MAX_GROUP_REQUESTS||self.pending_bytes.checked_add(bytes).map_or(true,|x|x>MAX_GROUP_BYTES){return Err(Error::Capacity)}
  let n=(bytes/B)as usize;let first=(start/B)as usize;let mut plan=[0;MAX_PAGES];plan[..n].copy_from_slice(&self.map[first..first+n]);
  let lease=Lease{instance:self.instance,binding:self.binding,nonce:self.nonce()?};
  self.active=Some(Request{lease,start,bytes,n,plan,slots:[None;MAX_PAGES],count:0,submitted:0,finished:0,inflight:0,next_page:0});Ok(lease)
 }
 /// A callback adapter MUST invoke this before any lower BIO submission. An error authorizes no BIO.
 pub fn authorize_bio(&mut self,lease:Lease,file_offset:u64,disk_offset:u64,bytes:u64,op:Operation)->R<BioToken>{
  if self.failed.is_some(){return Err(Error::Terminal)}
  let rr=self.active.as_ref().ok_or(Error::Stale)?;
  if rr.lease!=lease{return Err(self.poison(Error::Stale))}
  if op!=Operation::DataWrite||bytes==0||bytes%B!=0||disk_offset%B!=0||file_offset%B!=0||bytes>MAX_PAGES as u64*B||
    disk_offset<self.lo||disk_offset.checked_add(bytes).map_or(true,|x|x>self.hi)||
    file_offset!=rr.start+rr.next_page as u64*B{return Err(self.poison(Error::Protocol))}
  let n=(bytes/B)as usize;let first=rr.next_page;
  if rr.count>=MAX_PAGES||first>=rr.n||n>rr.n-first{return Err(self.poison(Error::Protocol))}
  for i in 0..n{if rr.plan[first+i]!=disk_offset+i as u64*B{return Err(self.poison(Error::Protocol))}}
  let pages=mask(first,n).map_err(|x|self.poison(x))?;
  let rr=self.active.as_mut().unwrap();
  if rr.submitted&pages!=0{return Err(self.poison(Error::Protocol))}
  let slot=rr.count;rr.slots[slot]=Some(Slot{pages,bytes,complete:false});rr.count+=1;rr.next_page+=n;rr.submitted|=pages;rr.inflight+=1;
  Ok(BioToken{lease,slot:slot as u8})
 }
 /// Completion remains callable in terminal state so every actually submitted BIO drains.
 pub fn complete_bio(&mut self,token:BioToken,status:Completion)->R<()>{
  let rr=match self.active.as_mut(){Some(r)=>r,None=>return Err(self.poison(Error::Stale))};
  if rr.lease!=token.lease{return Err(self.poison(Error::Stale))}
  let i=token.slot as usize;
  let slot=match rr.slots.get_mut(i).and_then(|s|s.as_mut()){Some(s) if !s.complete=>s,_=>return Err(self.poison(Error::Protocol))};
  slot.complete=true;rr.inflight-=1;
  match status{Completion::Ok(n) if n==slot.bytes=>{rr.finished|=slot.pages;Ok(())},Completion::Ok(_)=>Err(self.poison(Error::Short)),Completion::Failed=>Err(self.poison(Error::Io))}
 }
 /// Called only after actual iomap sync result, every observed completion and exact post-proof.
 pub fn finish_request(&mut self,lease:Lease,actual:R<u64>,post:Evidence<'_>)->R<WriteAccepted>{
  let rr=self.active.as_ref().ok_or(Error::Stale)?;if rr.lease!=lease{return Err(self.poison(Error::Stale))}if rr.inflight!=0{return Err(Error::Busy)}
  let rr=self.active.take().unwrap();
  if !self.current(post){return Err(self.poison(Error::Stale))}
  if self.failed.is_some(){return Err(Error::Terminal)}
  let got=match actual{Ok(n)=>n,Err(x)=>return Err(self.poison(x))};
  if got!=rr.bytes||rr.next_page!=rr.n||rr.submitted!=mask(0,rr.n)?||rr.finished!=rr.submitted{return Err(self.poison(Error::Short))}
  let seq=match self.written_seq.checked_add(1){Some(s)=>s,None=>return Err(self.poison(Error::Capacity))};
  self.written_seq=seq;self.pending_requests+=1;self.pending_bytes+=rr.bytes;Ok(WriteAccepted{sequence:seq,bytes:rr.bytes})
 }
 /// Requires no active BIO or pending completion, full live proof, no stale/terminal session.
 pub fn start_fence(&mut self,e:Evidence<'_>)->R<FenceToken>{
  self.ready()?;if !self.current(e){return Err(self.poison(Error::Stale))}if self.pending_requests==0{return Err(Error::NoPending)}
  let token=FenceToken{instance:self.instance,binding:self.binding,nonce:self.nonce()?,through:self.written_seq,requests:self.pending_requests,bytes:self.pending_bytes};self.fence=Some(token);Ok(token)
 }
 /// lower must reflect the actual completed checked device flush, never just a write return.
 pub fn finish_fence(&mut self,token:FenceToken,lower:R<()>,post:Evidence<'_>)->R<DurableAck>{
  if self.fence!=Some(token){return Err(self.poison(Error::Stale))}self.fence=None;
  if self.failed.is_some(){return Err(Error::Terminal)}if !self.current(post){return Err(self.poison(Error::Stale))}
  if let Err(x)=lower{return Err(self.poison(x))}
  if token.through!=self.written_seq||token.requests!=self.pending_requests||token.bytes!=self.pending_bytes||token.through<=self.durable_seq{return Err(self.poison(Error::Protocol))}
  self.durable_seq=token.through;self.pending_requests=0;self.pending_bytes=0;
  Ok(DurableAck{through:token.through,requests:token.requests,bytes:token.bytes})
 }
 pub fn invalidate(&mut self){self.poison(Error::Stale);}
 /// Final release is not a clean-close or durability claim. Pending success requires a checked fence.
 pub fn shutdown(&self)->R<()>{if self.active.is_some()||self.fence.is_some(){Err(Error::Busy)}else if self.failed.is_some(){Err(Error::Terminal)}else if self.pending_requests!=0{Err(Error::NeedsFence)}else{Ok(())}}
 pub fn observe(&self)->Observation{let (inflight,submitted,finished)=self.active.as_ref().map_or((0,0,0),|r|(r.inflight,r.submitted,r.finished));Observation{failed:self.failed,active:self.active.is_some(),inflight,fence:self.fence.is_some(),submitted,finished,written_seq:self.written_seq,durable_seq:self.durable_seq,pending_requests:self.pending_requests,pending_bytes:self.pending_bytes}}
}
#[cfg(test)] mod tests;

// SPDX-License-Identifier: GPL-2.0-only
//! New explicitly conditional NORMAL direct-only bounded open group lease.
//! No reuse of an old durable certificate; no writer adapter or real device.
use super::*;
#[derive(Clone,Copy,Debug,PartialEq,Eq)]
pub struct GroupToken {instance:u64,binding:Binding,nonce:u64}
/// A *fresh* independent bounded range observation under the same open group.
/// Unlike Evidence, this carries no full-native-census assertion or full map.
#[derive(Clone,Copy)]
pub struct LiveRange<'a>{pub binding:Binding,pub start:u64,pub bytes:u64,pub native:&'a[u64],pub rust:&'a[u64],pub controls:[u8;32],pub clean_cache:bool,pub direct_only:bool,pub normal_no_external_writer:bool}
#[derive(Clone,Copy,Debug,Default,PartialEq,Eq)]
pub struct Counts{pub full_checks:u64,pub live_checks:u64,pub live_pages:u64,pub group_starts:u64,pub groups_fenced:u64,pub groups_empty_closed:u64,pub requests_accepted:u64}
pub struct GroupGate {core:Gate,group:Option<GroupToken>,counts:Counts}
impl GroupGate{
 pub fn open(e:Evidence<'_>,data_lo:u64,data_hi:u64)->R<Self>{Ok(Self{core:Gate::open(e,data_lo,data_hi)?,group:None,counts:Counts{full_checks:1,..Counts::default()}})}
 fn check_group(&mut self,t:GroupToken)->R<()>{match self.group{None=>Err(Error::Stale),Some(x) if x==t=>Ok(()),Some(_)=>Err(self.core.poison(Error::Stale))}}
 // Diagnostic counters must never alter publication semantics, especially
 // after the real checked fence succeeded. They saturate; distinct authority
 // instance/group/request/fence nonces remain checked, fail-closed values.
 fn increment(&mut self,which:fn(&mut Counts)->&mut u64,add:u64){let c=which(&mut self.counts);*c=c.saturating_add(add);}
 fn full(&mut self){self.increment(|c|&mut c.full_checks,1)}
 fn shape(&self,start:u64,bytes:u64)->R<(usize,usize)>{if start%B!=0||bytes==0||bytes%B!=0||bytes>MAX_PAGES as u64*B||start.checked_add(bytes).map_or(true,|z|z>self.core.map.len() as u64*B){return Err(Error::Invalid)}Ok(((start/B)as usize,(bytes/B)as usize))}
 fn checked_live(&mut self,live:LiveRange<'_>,start:u64,bytes:u64)->R<()>{let (first,n)=self.shape(start,bytes)?;
  self.increment(|c|&mut c.live_checks,1); self.increment(|c|&mut c.live_pages,n as u64);
  if live.binding!=self.core.binding||live.controls!=self.core.controls||!live.clean_cache||!live.direct_only||!live.normal_no_external_writer||live.start!=start||live.bytes!=bytes||live.native.len()!=n||live.rust.len()!=n||live.native!=live.rust||live.native!=&self.core.map[first..first+n]{return Err(self.core.poison(Error::Stale))}Ok(())
 }
 /// A fresh full admission, not a previously fenced token. One normal group remains open
 /// across completed pwrite requests; pending bytes are never marked durable by this lease.
 pub fn start_group(&mut self,e:Evidence<'_>)->R<GroupToken>{self.core.ready()?;if self.group.is_some()||self.core.pending_requests!=0{return Err(Error::Busy)}self.full();if !self.core.current(e){return Err(self.core.poison(Error::Stale))}let t=GroupToken{instance:self.core.instance,binding:self.core.binding,nonce:self.core.nonce()?};self.increment(|c|&mut c.group_starts,1);self.group=Some(t);Ok(t)}
 pub fn begin(&mut self,t:GroupToken,live:LiveRange<'_>,start:u64,bytes:u64)->R<Lease>{self.core.ready()?;self.check_group(t)?;self.checked_live(live,start,bytes)?;self.core.begin_after_check(start,bytes)}
 pub fn authorize_bio(&mut self,t:GroupToken,l:Lease,file:u64,disk:u64,bytes:u64,op:Operation)->R<BioToken>{self.check_group(t)?;self.core.authorize_bio(l,file,disk,bytes,op)}
 /// Atomic callback lifetime remains in the core; completion must drain even after invalidation.
 pub fn complete_bio(&mut self,b:BioToken,status:Completion)->R<()>{self.core.complete_bio(b,status)}
 pub fn finish_request(&mut self,t:GroupToken,l:Lease,actual:R<u64>,post:LiveRange<'_>)->R<WriteAccepted>{self.check_group(t)?;let (start,bytes)=match self.core.active.as_ref(){Some(r) if r.lease==l=>(r.start,r.bytes),_=>return Err(self.core.poison(Error::Stale))};let valid=self.checked_live(post,start,bytes).is_ok();
  let r=self.core.finish_request_after_check(l,actual,valid)?;self.increment(|c|&mut c.requests_accepted,1);Ok(r)
 }
 /// Full native fence reproof before actual checked lower flush. No active request or completion.
 pub fn start_fence(&mut self,t:GroupToken,e:Evidence<'_>)->R<FenceToken>{self.core.ready()?;self.check_group(t)?;self.full();self.core.start_fence(e)}
 /// Full native post-fence reproof is independent of the per-range observations. Close lease
 /// on terminal fence resolution, even if failed; no old token survives success or epoch change.
 pub fn finish_fence(&mut self,t:GroupToken,f:FenceToken,r:R<()>,post:Evidence<'_>)->R<DurableAck>{self.check_group(t)?;let matched=self.core.fence==Some(f);if matched&&self.core.failed.is_none(){self.full();}let a=self.core.finish_fence(f,r,post);if matched{self.group=None;}if a.is_ok(){self.increment(|c|&mut c.groups_fenced,1);}a}
 /// No writes were accepted in this group: explicitly release without a new durable ACK.
 pub fn close_empty_group(&mut self,t:GroupToken,e:Evidence<'_>)->R<()>{self.core.ready()?;self.check_group(t)?;if self.core.pending_requests!=0{return Err(Error::NeedsFence)}self.full();if !self.core.current(e){return Err(self.core.poison(Error::Stale))}self.increment(|c|&mut c.groups_empty_closed,1);self.group=None;Ok(())}
 pub fn invalidate(&mut self){self.core.invalidate();}
 pub fn shutdown(&self)->R<()>{self.core.shutdown()?;if self.group.is_some(){Err(Error::Busy)}else{Ok(())}}
 pub fn observe(&self)->Observation{self.core.observe()}
 pub fn counts(&self)->Counts{self.counts}
}
#[cfg(test)] #[path="group_tests.rs"] mod group_tests;

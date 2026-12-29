// SPDX-License-Identifier: GPL-2.0-only
// Appended to the existing native metadata capture module. No device I/O.
use core::ptr;
#[derive(Debug)]
struct LeaseBook { state:TxState,last:u64 }
impl LeaseBook {
    const EMPTY:Self=Self{state:TxState::Clean,last:0};
    fn start(&mut self,p:Phase)->Result<u64>{
        let legal=self.state.allows(p);self.state=TxState::Poisoned;
        require(legal,Error::State)?;
        let next=self.last.checked_add(1).ok_or(Error::State)?;
        require(next!=0,Error::State)?;
        self.last=next;self.state=TxState::Pending(p);Ok(next)
    }
    fn finishing(&mut self,phase:u32,token:u64)->Result<(Phase,TxState)>{
        let state=self.state;self.state=TxState::Poisoned;
        require(token!=0&&token==self.last,Error::State)?;
        state.complete(phase)
    }
    fn poison(&mut self)->u32{let old=self.state.code();self.state=TxState::Poisoned;old}
}
fn addresses_disjoint(a:usize,n:usize,b:usize,m:usize)->bool{
    match (a.checked_add(n),b.checked_add(m)){
        (Some(ae),Some(be))=>ae<=b||be<=a,_=>false,
    }
}
/// Publication into a uniquely owned expected cohort only. No competing
/// mutable view exists between prepare and finish; C has already physically
/// compared actual predecessor to the immutable lease, completed IO, checked
/// flush, compared the actual successor, and observed the old errseq cursor.
/// Validate BOTH disjoint destination coordinates before changing either.
fn commit_leased(live:&mut[u8],region:[Region;2],disk:[u64;2],pair:&[MetaDelta;2])->Result<()> {
    let ends=[region[0].start.checked_add(GROUP).ok_or(Error::Shape)?,
              region[1].start.checked_add(GROUP).ok_or(Error::Shape)?];
    require(disk[0]!=disk[1]&&(ends[0]<=region[1].start||ends[1]<=region[0].start),Error::Identity)?;
    for i in 0..2 {
        let r=region[i];
        require(r.len==GROUP&&ends[i]<=live.len()&&pair[i].physical==disk[i]&&pair[i].offset==r.start as u64,Error::Identity)?;
        require(pair[i].after!=r.bytes(live),Error::Changed)?;
    }
    for i in 0..2{region[i].bytes_mut(live).copy_from_slice(&pair[i].after);}
    Ok(())
}
/// Own the original stable expected-wire allocation after full capture and
/// admission. Its raw pointer is not a retained Rust reference; C may only
/// borrow const views under one serializer. Free is delegated back to the
/// same allocator only after consuming the release right. No folio or BH refs.
pub struct OwnedMetaTxn {
    proof:MetaProof,book:LeaseBook,seed_addr:usize,live:*mut u8,
    pair:[MetaDelta;2],
}
impl OwnedMetaTxn {
    /// `live` is a distinct, stable C-allocated cohort, uniquely mutable
    /// until successful return transfers that ownership. `dst` is an
    /// uninitialized, aligned, disjoint mount allocation of the exact size.
    /// All borrowed seed/scratch/plan slices are used synchronously.
    pub unsafe fn bind_at(dst:*mut Self,seed:&[u8],live:*mut u8,len:usize,layout:Layout,
        full:&[ReadSpan],scope:&[ReadSpan],loc:&super::parent::SelectedLocator,work:&mut StampWork)->Result<()> {
        require(len==seed.len()&&!live.is_null()&&addresses_disjoint(seed.as_ptr() as usize,seed.len(),live as usize,len)&&
          addresses_disjoint(dst as usize,core::mem::size_of::<Self>(),live as usize,len),Error::Identity)?;
        let view=unsafe{slice::from_raw_parts(live,len)};
        let bound=bind_update(seed,view,layout,full,scope,loc)?;
        let boot=Shape::parse(seed)?.fields[0].bytes(seed);
        require(bound.disk[2]==super::u64le(boot,48)?.checked_mul(GROUP as u64).ok_or(Error::Shape)?&&
                bound.disk[3]==super::u64le(boot,56)?.checked_mul(GROUP as u64).ok_or(Error::Shape)?,Error::Identity)?;
        let file=bind_raw_file(seed,view,&bound,work)?;
        let stamp=bind_compiled_stamp(seed,view,&bound,&file,work)?;
        unsafe {
            ptr::addr_of_mut!((*dst).proof).write(MetaProof{bound,file,stamp});
            ptr::addr_of_mut!((*dst).book).write(LeaseBook::EMPTY);
            ptr::addr_of_mut!((*dst).seed_addr).write(seed.as_ptr() as usize);
            ptr::addr_of_mut!((*dst).live).write(live);
            ptr::write_bytes(ptr::addr_of_mut!((*dst).pair).cast::<MetaDelta>(),0,2);
        }
        Ok(())
    }
    pub fn poison(&mut self)->u32{self.book.poison()}
    pub fn state_code(&self)->u32{self.book.state.code()}
    pub fn release(&mut self)->*mut u8{
        self.poison();core::mem::replace(&mut self.live,ptr::null_mut())
    }
    pub fn prepare(&mut self,seed:&[u8],phase:Phase)->Result<()> {
        let result=self.prepare_inner(seed,phase);
        if result.is_err(){self.poison();}result
    }
    fn prepare_inner(&mut self,seed:&[u8],phase:Phase)->Result<()> {
        let b=&self.proof.bound;
        require(!self.live.is_null()&&seed.len()==b.len&&seed.as_ptr() as usize==self.seed_addr,Error::Identity)?;
        self.book.start(phase)?;
        let view=unsafe{slice::from_raw_parts(self.live,b.len)};
        let roles=phase_roles(phase);
        match phase {
            Phase::Times(t)=>prepare_compiled_stamp(seed,view,b,&self.proof.file,&self.proof.stamp,t,&mut self.pair)?,
            Phase::SetDirty|Phase::ClearDirty=>{
                let [p,m]=roles;let [primary,mirror]=&mut self.pair;
                self.proof.stamp.guard.next_into(full_group(seed,b.region[p])?,full_group(view,b.region[p])?,
                    full_group(view,b.region[m])?,phase==Phase::ClearDirty,&mut primary.after)?;
                mirror.after.copy_from_slice(&primary.after);
                primary.physical=b.disk[p];primary.offset=b.region[p].start as u64;
                mirror.physical=b.disk[m];mirror.offset=b.region[m].start as u64;
            }
        }
        for (i,&role) in roles.iter().enumerate(){
            let r=b.region[role];let p=&self.pair[i];
            require(p.physical==b.disk[role]&&p.offset==r.start as u64&&p.after!=r.bytes(view),Error::Identity)?;
        }
        Ok(())
    }
    /// Raw const view only; the returned token/destination pointers are
    /// usable only under the current serializer before commit/poison/release.
    pub fn pending(&self)->Result<(*const MetaDelta,[*const u8;2],u64)>{
        let TxState::Pending(p)=self.book.state else{return Err(Error::State)};
        require(!self.live.is_null()&&self.book.last!=0,Error::State)?;
        let b=&self.proof.bound;let roles=phase_roles(p);let mut before=[ptr::null();2];
        for(i,&role)in roles.iter().enumerate(){
            let r=b.region[role];require(r.len==GROUP&&r.start.checked_add(GROUP).is_some_and(|x|x<=b.len)&&
              self.pair[i].offset==r.start as u64&&self.pair[i].physical==b.disk[role],Error::Identity)?;
            before[i]=unsafe{self.live.add(r.start).cast_const()};
        }
        Ok((self.pair.as_ptr(),before,self.book.last))
    }
    /// Caller first invalidates all borrowed const views. Private cohort
    /// publication is not independent durability evidence; the real sink
    /// already checked every actual page completion, fence and error.
    pub fn commit(&mut self,phase:u32,token:u64)->Result<()> {
        let (p,next)=self.book.finishing(phase,token)?;
        require(!self.live.is_null(),Error::State)?;
        let bound=&self.proof.bound;
        let [a,b]=phase_roles(p);
        let live=unsafe{slice::from_raw_parts_mut(self.live,bound.len)};
        commit_leased(live,[bound.region[a],bound.region[b]],[bound.disk[a],bound.disk[b]],&self.pair)?;
        self.book.state=next;Ok(())
    }
}
#[cfg(test)]
mod owned_lease_tests {
    use super::*;
    #[test]
    fn legal_epoch_tokens_nonreusable_and_poison(){
        let mut b=LeaseBook::EMPTY;
        let token=b.start(Phase::SetDirty).unwrap();assert_eq!(token,1);
        let(_,next)=b.finishing(0,token).unwrap();assert_eq!(b.state,TxState::Poisoned);b.state=next;
        let t=b.start(Phase::Times(super::super::Times{mtime:100,ctime:100})).unwrap();assert_eq!(t,2);
        assert!(b.finishing(1,token).is_err());assert_eq!(b.state,TxState::Poisoned);
        assert!(b.start(Phase::ClearDirty).is_err());assert!(b.finishing(1,t).is_err());
        let mut b=LeaseBook::EMPTY;let t=b.start(Phase::SetDirty).unwrap();
        assert!(b.start(Phase::SetDirty).is_err());assert!(b.finishing(0,t).is_err());
        let mut b=LeaseBook{state:TxState::Dirty,last:u64::MAX};assert!(b.start(Phase::ClearDirty).is_err());assert_eq!(b.state,TxState::Poisoned);
        let mut b=LeaseBook::EMPTY;let t=b.start(Phase::SetDirty).unwrap();assert_eq!(b.poison(),2);assert!(b.finishing(0,t).is_err());
    }
    #[test]
    fn leased_commit_checks_both_roles_before_either_and_rejects_replay(){
        let original=vec![0x31;4*GROUP];let mut live=original.clone();
        let regions=[Region{start:0,len:GROUP},Region{start:2*GROUP,len:GROUP}];let disk=[4096,32768];
        let mut pair=[MetaDelta{physical:disk[0],offset:0,after:[0x42;GROUP]},MetaDelta{physical:disk[1],offset:(2*GROUP)as u64,after:[0x55;GROUP]}];
        pair[1].offset+=1;assert!(commit_leased(&mut live,regions,disk,&pair).is_err());assert_eq!(live,original);
        pair[1].offset-=1;assert!(commit_leased(&mut live,[regions[0],regions[0]],disk,&pair).is_err());assert_eq!(live,original);
        assert!(commit_leased(&mut live,regions,[disk[0],disk[0]],&pair).is_err());assert_eq!(live,original);
        commit_leased(&mut live,regions,disk,&pair).unwrap();
        assert_eq!(&live[..GROUP],&pair[0].after);assert_eq!(&live[2*GROUP..3*GROUP],&pair[1].after);
        assert_eq!(&live[GROUP..2*GROUP],&original[GROUP..2*GROUP]);assert_eq!(&live[3*GROUP..],&original[3*GROUP..]);
        let done=live.clone();assert!(commit_leased(&mut live,regions,disk,&pair).is_err());assert_eq!(live,done);
    }
    #[test]fn allocation_ownership_range_rejects_overlap_and_wrap(){
        assert!(addresses_disjoint(0x1000,0x1000,0x2000,0x1000));
        assert!(!addresses_disjoint(0x1000,0x1001,0x2000,0x1000));
        assert!(!addresses_disjoint(0x1000,0x1000,usize::MAX,1));
    }
}

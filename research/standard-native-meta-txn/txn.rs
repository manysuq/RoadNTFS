// SPDX-License-Identifier: GPL-2.0-only
// Appended inside the existing native capture module. Pure metadata object
// ownership; no I/O, no grant, no raw device pointers or retained references.
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
enum TxState { Clean,Dirty,Pending(Phase),Poisoned }
fn phase_code(p:Phase)->u32{match p{Phase::SetDirty=>0,Phase::Times(_)=>1,Phase::ClearDirty=>2}}
fn phase_roles(p:Phase)->[usize;2]{match p{Phase::Times(_)=>[0,1],_=>[2,3]}}
impl TxState {
    fn allows(self,p:Phase)->bool{
        matches!((self,p),(Self::Clean,Phase::SetDirty)|(Self::Dirty,Phase::Times(_)|Phase::ClearDirty))
    }
    fn complete(self,phase:u32)->Result<(Phase,Self)>{
        let Self::Pending(p)=self else{return Err(Error::State)};
        require(phase_code(p)==phase,Error::State)?;
        Ok((p,if p==Phase::ClearDirty{Self::Clean}else{Self::Dirty}))
    }
    fn code(self)->u32{match self{Self::Clean=>0,Self::Dirty=>1,Self::Pending(_)=>2,Self::Poisoned=>3}}
}

/// The exact private wire cohort is still compared by the independent
/// ordinary admission. Only after the unchanged physical checks does this
/// function advance two disjoint expected pages; no partial in-memory
/// update if either predecessor or coordinate disagrees.
fn commit_exact(live:&mut[u8],region:[Region;2],disk:[u64;2],
                before:&[[u8;GROUP];2],pair:&[MetaDelta;2])->Result<()> {
    let ends=[region[0].start.checked_add(GROUP).ok_or(Error::Shape)?,
              region[1].start.checked_add(GROUP).ok_or(Error::Shape)?];
    require(disk[0]!=disk[1]&&(ends[0]<=region[1].start||ends[1]<=region[0].start),Error::Identity)?;
    for i in 0..2 {
        let r=region[i];
        require(r.len==GROUP&&ends[i]<=live.len()&&pair[i].physical==disk[i]&&
                pair[i].offset==r.start as u64,Error::Identity)?;
        require(r.bytes(live)==before[i]&&pair[i].after!=before[i],Error::Changed)?;
    }
    for i in 0..2 {region[i].bytes_mut(live).copy_from_slice(&pair[i].after);}
    Ok(())
}
struct MetaProof { bound:BoundUpdate, file:super::parent::RawFileProof, stamp:CompiledStamp }
/// One persistent typed owner of the four admitted native roles. Only
/// its pending two pages are borrowed by the C transport, as a const view
/// in one serialized operation. The old full parser remains independent.
pub struct NativeMetaTxn {
    proof:MetaProof,state:TxState,seed_addr:usize,live_addr:usize,
    before:[[u8;GROUP];2],pair:[MetaDelta;2],
}
impl NativeMetaTxn {
    /// `dst` is a distinct, aligned mount-owned allocation of the exact size.
    /// Initialize fields off-stack; nothing reads the opaque object until
    /// successful return. Scratch is separate and can be freed after bind.
    pub unsafe fn bind_at(dst:*mut Self,seed:&[u8],live:&[u8],layout:Layout,
        full:&[ReadSpan],scope:&[ReadSpan],loc:&super::parent::SelectedLocator,
        work:&mut StampWork)->Result<()> {
        let bound=bind_update(seed,live,layout,full,scope,loc)?;
        // Explicitly bind both native guard homes exactly as the old full
        // guard producer does in addition to the independent C cross pin.
        let boot=Shape::parse(seed)?.fields[0].bytes(seed);
        require(bound.disk[2]==super::u64le(boot,48)?.checked_mul(GROUP as u64).ok_or(Error::Shape)?&&
                bound.disk[3]==super::u64le(boot,56)?.checked_mul(GROUP as u64).ok_or(Error::Shape)?,Error::Identity)?;
        let file=bind_raw_file(seed,live,&bound,work)?;
        let stamp=bind_compiled_stamp(seed,live,&bound,&file,work)?;
        unsafe {
            core::ptr::addr_of_mut!((*dst).proof).write(MetaProof{bound,file,stamp});
            core::ptr::addr_of_mut!((*dst).state).write(TxState::Clean);
            core::ptr::addr_of_mut!((*dst).seed_addr).write(seed.as_ptr() as usize);
            core::ptr::addr_of_mut!((*dst).live_addr).write(live.as_ptr() as usize);
            // These arrays are exclusively plain integer/byte fields.
            core::ptr::write_bytes(core::ptr::addr_of_mut!((*dst).before).cast::<u8>(),0,2*GROUP);
            core::ptr::write_bytes(core::ptr::addr_of_mut!((*dst).pair).cast::<MetaDelta>(),0,2);
        }
        Ok(())
    }
    fn view_matches(&self,seed:&[u8],live:&[u8])->bool{
        seed.len()==self.proof.bound.len&&live.len()==self.proof.bound.len&&
        seed.as_ptr() as usize==self.seed_addr&&live.as_ptr() as usize==self.live_addr
    }
    pub fn poison(&mut self)->u32{let old=self.state.code();self.state=TxState::Poisoned;old}
    pub fn state_code(&self)->u32{self.state.code()}
    pub fn prepare(&mut self,seed:&[u8],live:&[u8],phase:Phase)->Result<()> {
        let allowed=self.state.allows(phase)&&self.view_matches(seed,live);
        // All errors, including illegal/repeated phase, are terminal. An
        // inaccessible partial candidate cannot be sent to a device.
        self.state=TxState::Poisoned;
        require(allowed,Error::State)?;
        let b=&self.proof.bound;
        let roles=phase_roles(phase);
        match phase {
            Phase::Times(t)=>prepare_compiled_stamp(seed,live,b,&self.proof.file,&self.proof.stamp,t,&mut self.pair)?,
            Phase::SetDirty|Phase::ClearDirty=>{
                let [p,m]=roles;
                let [primary,mirror]=&mut self.pair;
                self.proof.stamp.guard.next_into(full_group(seed,b.region[p])?,full_group(live,b.region[p])?,
                    full_group(live,b.region[m])?,phase==Phase::ClearDirty,&mut primary.after)?;
                mirror.after.copy_from_slice(&primary.after);
                primary.physical=b.disk[p];primary.offset=b.region[p].start as u64;
                mirror.physical=b.disk[m];mirror.offset=b.region[m].start as u64;
            }
        }
        for (i,&role) in roles.iter().enumerate(){
            let r=b.region[role];let p=&self.pair[i];
            require(p.physical==b.disk[role]&&p.offset==r.start as u64&&p.after!=r.bytes(live),Error::Identity)?;
            self.before[i].copy_from_slice(r.bytes(live));
        }
        self.state=TxState::Pending(phase);Ok(())
    }
    pub fn pending(&self)->Result<(*const MetaDelta,*const u8)>{
        require(matches!(self.state,TxState::Pending(_)),Error::State)?;
        Ok((self.pair.as_ptr(),self.before.as_ptr().cast::<u8>()))
    }
    /// Caller has already done the exact native preconditions, successful
    /// metadata completion, checked fence, exact successor and error check.
    /// This is private expected-cohort publication, NOT disk commit evidence.
    pub fn commit(&mut self,live:&mut[u8],phase:u32)->Result<()> {
        let state=self.state;self.state=TxState::Poisoned;
        require(live.as_ptr() as usize==self.live_addr&&live.len()==self.proof.bound.len,Error::Identity)?;
        let (p,next)=state.complete(phase)?;
        let [a,b]=phase_roles(p);let bound=&self.proof.bound;
        commit_exact(live,[bound.region[a],bound.region[b]],[bound.disk[a],bound.disk[b]],&self.before,&self.pair)?;
        self.state=next;Ok(())
    }
}

#[cfg(test)]
mod native_txn_tests {
    use super::*;
    #[test]
    fn state_is_exact_and_no_clear_or_publish_without_pending(){
        let t=Phase::Times(super::super::Times{mtime:100,ctime:100});
        let states=[TxState::Clean,TxState::Dirty,TxState::Pending(Phase::SetDirty),
            TxState::Pending(t),TxState::Pending(Phase::ClearDirty),TxState::Poisoned];
        let phases=[Phase::SetDirty,t,Phase::ClearDirty];
        for (i,s) in states.iter().enumerate(){for (j,p) in phases.iter().enumerate(){
            assert_eq!(s.allows(*p),matches!((i,j),(0,0)|(1,1)|(1,2)));
            let result=s.complete(j as u32);
            assert_eq!(result.is_ok(),matches!((i,j),(2,0)|(3,1)|(4,2)));
            if let Ok((actual,next))=result{assert_eq!(actual,*p);assert_eq!(next,if j==2{TxState::Clean}else{TxState::Dirty});}
        }}
    }
    #[test]
    fn exact_private_commit_never_partially_advances(){
        let original=vec![0x31;4*GROUP];let before=[[0x31;GROUP];2];
        let r=[Region{start:0,len:GROUP},Region{start:2*GROUP,len:GROUP}];let disk=[4096,32768];
        let mut pair=[MetaDelta{physical:disk[0],offset:r[0].start as u64,after:[0x42;GROUP]},
                      MetaDelta{physical:disk[1],offset:r[1].start as u64,after:[0x55;GROUP]}];
        let mut live=original.clone();live[2*GROUP+100]^=1;let old=live.clone();
        assert!(commit_exact(&mut live,r,disk,&before,&pair).is_err());assert_eq!(live,old);
        live=original.clone();pair[1].offset+=1;
        assert!(commit_exact(&mut live,r,disk,&before,&pair).is_err());assert_eq!(live,original);
        pair[1].offset-=1;
        assert!(commit_exact(&mut live,[r[0],r[0]],disk,&before,&pair).is_err());assert_eq!(live,original);
        assert!(commit_exact(&mut live,r,[disk[0],disk[0]],&before,&pair).is_err());assert_eq!(live,original);
        commit_exact(&mut live,r,disk,&before,&pair).unwrap();
        assert_eq!(&live[..GROUP],&pair[0].after);assert_eq!(&live[2*GROUP..3*GROUP],&pair[1].after);
        assert_eq!(&live[GROUP..2*GROUP],&original[GROUP..2*GROUP]);assert_eq!(&live[3*GROUP..],&original[3*GROUP..]);
        let published=live.clone();assert!(commit_exact(&mut live,r,disk,&before,&pair).is_err());assert_eq!(live,published);
    }
}

// SPDX-License-Identifier: GPL-2.0-only
// New bounded actual Rust producer/expected union; stage-only. No block
// transport, write authorization, kernel FFI or ACK in this implementation.
use super::authority::{V2Registered,V2Wire};
struct TargetProofV2 {
    loc:super::parent::SelectedLocator,index:super::parent::IndexProof,
    file:super::parent::RawFileProof,tape:super::parent::IndexTape,
    lcn:[u64;2],parent:u64,rank:u64,last:Option<super::Times>,
}
struct GuardProofV2{raw:super::RawGuardProof,lcn:[u64;2]}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub enum V2Action { SetDirty,Times{target:usize,rank:u64,times:super::Times},ClearDirty }
pub struct V2Owner<'a,'b>{
    registered:V2Registered<'a>,live:&'b mut[u8],targets:[TargetProofV2;2],guard:GuardProofV2,
    book:LeaseBook,pair:[MetaDelta;2],active:Option<V2Action>,requested:Option<V2Action>,
    offered:[Option<(u64,super::Times)>;2],closed:bool,
}
impl<'a,'b> V2Owner<'a,'b>{
    pub fn bind(registered:V2Registered<'a>,live:&'b mut[u8],w:&mut StampWork)->Result<Self>{
        let s=registered.snapshot();require(live==s.wire.bytes,Error::Changed)?;
        let mut bind=|t:usize|->Result<TargetProofV2>{
            let c=registered.coords()[t];let loc=*registered.locator(t)?;
            let(node,leaf,dup)=loc.location();
            // First executable slice: exactly one allocated external leaf
            // of each distinct parent (root itself may have more). The
            // full grant already checked all root/parent paths and census.
            require(node==0&&leaf==c.leaf&&s.parent_index[t].len()==1,Error::Unsupported)?;
            let f=s.wire.page(c.target)?;let i=s.wire.page(c.leaf)?;
            let index=super::parent::IndexProof::bind(i,node,dup)?;
            let file=super::parent::RawFileProof::bind(f,f,&loc,&mut w.parent)?;
            let tape=super::parent::bind_index_tape(&loc,&index,&file,i,i)?;
            Ok(TargetProofV2{loc,index,file,tape,lcn:[c.target,c.leaf],parent:c.parent,rank:0,last:None})
        };
        let targets=[bind(0)?,bind(1)?];
        let lcn=registered.guard();let g=s.wire.page(lcn[0])?;let m=s.wire.page(lcn[1])?;
        let raw=super::RawGuardProof::bind(g,g,m,&mut w.guard)?;
        let guard=GuardProofV2{raw,lcn};
        Ok(Self{registered,live,targets,guard,book:LeaseBook::EMPTY,
            pair:core::array::from_fn(|_|MetaDelta{physical:0,offset:0,after:[0;GROUP]}),active:None,requested:None,offered:[None;2],closed:false})
    }
    fn current(&self)->V2Wire<'_>{V2Wire{lcns:self.registered.snapshot().wire.lcns,bytes:self.live}}
    fn region(&self,lcn:u64)->Result<Region>{
        let i=self.registered.snapshot().wire.lcns.binary_search(&lcn).map_err(|_|Error::Identity)?;
        Ok(Region{start:i*GROUP,len:GROUP})
    }
    pub fn expected(&self)->&[u8]{self.live}
    pub fn published_rank(&self,t:usize)->Result<u64>{Ok(self.targets.get(t).ok_or(Error::Identity)?.rank)}
    pub fn state_code(&self)->u32{self.book.state.code()}
    pub fn poison(&mut self){self.book.poison();self.active=None;self.requested=None;}
    /// A bounded host batch offer, not VFS dirty accounting. Exactly one
    /// independently identified pending batch per target; caller must use
    /// the actual #104-style stamp/map discipline before integration.
    pub fn offer(&mut self,target:usize,rank:u64,times:super::Times)->Result<()>{
        require(!self.closed&&self.active.is_none()&&self.book.state!=TxState::Poisoned&&
            target<2&&rank!=0&&self.offered[target].is_none(),Error::State)?;
        super::check_time(times)?;self.offered[target]=Some((rank,times));Ok(())
    }
    pub fn prepare(&mut self,action:V2Action,observed:&[u8],w:&mut StampWork,shadow:&mut super::parent::CandidateSlots)->Result<u64>{
        let result=self.prepare_inner(action,observed,w,shadow);
        if result.is_err(){self.poison();}result
    }
    fn prepare_inner(&mut self,action:V2Action,observed:&[u8],w:&mut StampWork,shadow:&mut super::parent::CandidateSlots)->Result<u64>{
        require(!self.closed&&self.active.is_none()&&observed==self.live,Error::Changed)?;
        let actual=match action{
            V2Action::Times{target,rank,times}=>{
                let t=self.targets.get(target).ok_or(Error::Identity)?;
                require(rank!=0&&self.offered[target]==Some((rank,times)),Error::State)?;
                if rank<t.rank {V2Action::Times{target,rank:t.rank,times:t.last.ok_or(Error::State)?}}
                else if rank==t.rank{
                    require(t.last==Some(times),Error::Changed)?;action
                }else{action}
            },V2Action::ClearDirty=>{require(self.offered==[None;2],Error::State)?;action},_=>action
        };
        let phase=match actual{V2Action::SetDirty=>Phase::SetDirty,V2Action::Times{times,..}=>Phase::Times(times),V2Action::ClearDirty=>Phase::ClearDirty};
        let token=self.book.start(phase)?;
        let s=self.registered.snapshot();let sw=s.wire;
        let cur=V2Wire{lcns:sw.lcns,bytes:self.live};
        let lcn=match actual{V2Action::Times{target,..}=>self.targets[target].lcn,_=>self.guard.lcn};
        let region=[self.region(lcn[0])?,self.region(lcn[1])?];
        let [a,b]=&mut self.pair;
        match actual{
            V2Action::Times{target,times,..}=>{
                let t=&self.targets[target];let binding=self.registered.layout().target[target];
                self.guard.raw.check(sw.page(self.guard.lcn[0])?,cur.page(self.guard.lcn[0])?,cur.page(self.guard.lcn[1])?,true)?;
                let sf=sw.page(lcn[0])?;let cf=cur.page(lcn[0])?;let si=sw.page(lcn[1])?;let ci=cur.page(lcn[1])?;
                super::parent::next_compiled_pages(&t.loc,&t.index,&t.file,&t.tape,sf,cf,si,ci,times,&mut a.after,&mut b.after)?;
                // Independent full decoded old algorithm, not another
                // copy of the compiled producer. Exact parent/leaf and
                // all decoded bystanders are checked at the successor.
                let blocks=[super::parent::Block{lcn:lcn[1],bytes:ci}];
                let seed=super::parent::Snapshot{target:sf,parent:sw.page(t.parent)?,pages:s.parent_index[target],upcase:s.base.upcase};
                let current=super::parent::Snapshot{target:cf,parent:cur.page(t.parent)?,pages:&blocks,upcase:s.base.upcase};
                super::parent::next_scoped_in(seed,current,binding,times,&mut w.parent,shadow,true)?;
                require(shadow.selected==Some((0,lcn[1]))&&shadow.target==a.after&&shadow.index==b.after&&
                    shadow.parent==*current.parent,Error::Changed)?;
                let blocks=[super::parent::Block{lcn:lcn[1],bytes:&b.after}];
                let successor=super::parent::Snapshot{target:&a.after,parent:current.parent,pages:&blocks,upcase:s.base.upcase};
                require(super::parent::admit_scoped(seed,successor,binding,&mut w.parent,true)?.times==times,Error::Changed)?;
            },
            _=>{
                let sg=sw.page(lcn[0])?;let cp=cur.page(lcn[0])?;let cm=cur.page(lcn[1])?;
                let from_dirty=actual==V2Action::ClearDirty;
                self.guard.raw.next_into(sg,cp,cm,from_dirty,&mut a.after)?;
                super::next_guard_in(sg,cp,cm,from_dirty,&mut w.guard,&mut shadow.target)?;
                require(shadow.target==a.after,Error::Changed)?;
                b.after.copy_from_slice(&a.after);
            }
        }
        for (i,p) in self.pair.iter_mut().enumerate(){
            p.offset=region[i].start as u64;p.physical=lcn[i].checked_mul(GROUP as u64).ok_or(Error::Shape)?;
            require(p.after!=*cur.page(lcn[i])?,Error::Changed)?;
        }
        self.active=Some(actual);self.requested=Some(action);Ok(token)
    }
    pub fn pending(&self)->Result<(&[MetaDelta;2],[&[u8;GROUP];2],u64)>{
        require(self.active.is_some()&&matches!(self.book.state,TxState::Pending(_)),Error::State)?;
        let before=[0usize,1].map(|i|self.current().page(self.pair[i].physical/GROUP as u64));
        Ok((&self.pair,[before[0].as_ref().map_err(|_|Error::Identity)?,before[1].as_ref().map_err(|_|Error::Identity)?],self.book.last))
    }
    /// Private expected publication from a full *host-memory* observed
    /// successor. Real kernel must still supply old actual sink completion,
    /// fence/readback/errseq and lock/drain checks; no device ACK here.
    pub fn publish_model(&mut self,action:V2Action,token:u64,observed:&[u8])->Result<()>{
        let result=self.publish_inner(action,token,observed);
        if result.is_err(){self.poison();}result
    }
    fn publish_inner(&mut self,action:V2Action,token:u64,observed:&[u8])->Result<()>{
        let active=self.active.ok_or(Error::State)?;
        require(self.requested==Some(action)&&observed.len()==self.live.len(),Error::State)?;
        let code=match active{V2Action::SetDirty=>0,V2Action::Times{..}=>1,V2Action::ClearDirty=>2};
        let (_,next)=self.book.finishing(code,token)?;
        let lcns=self.registered.snapshot().wire.lcns;
        let lcn=[self.pair[0].physical/GROUP as u64,self.pair[1].physical/GROUP as u64];
        let region=[self.region(lcn[0])?,self.region(lcn[1])?];
        for (i,&l) in lcns.iter().enumerate(){
            let at=i*GROUP;
            let expected=if l==lcn[0]{&self.pair[0].after[..]}else if l==lcn[1]{&self.pair[1].after[..]}else{&self.live[at..at+GROUP]};
            require(&observed[at..at+GROUP]==expected,Error::Changed)?;
        }
        commit_leased(self.live,region,[self.pair[0].physical,self.pair[1].physical],&self.pair)?;
        if let V2Action::Times{target,rank,times}=active{self.targets[target].rank=rank;self.targets[target].last=Some(times);self.offered[target]=None;}
        if active==V2Action::ClearDirty{self.closed=true;}
        self.book.state=next;self.active=None;self.requested=None;Ok(())
    }
}

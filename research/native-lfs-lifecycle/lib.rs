// SPDX-License-Identifier: GPL-2.0-only
//! Static, bounded checkpoint dependency graph and in-memory promotion
//! wire shape. This is not a recovery engine or native LFS writer.
#![no_std]
use native_lfs_wire::{self as wire, ActionHeader, AttributeName, Checkpoint, DirtyPage,
    Geometry, Magic, OpenAttribute, PagePlace, RecordHeader, RecordPage, Restart,
    TableHeader, ALLOCATED, PAGE, RECORD_HEADER, DATA_OFF};
use native_lfs_placement::{self as place, EndPolicy, PayloadSpec, Placement, Root, Retention};

pub const MAX_RECORD:usize=8192;
const MAX_CHAIN:usize=1024;
const MAX_DIRTY:usize=128;
const CIRC:u8=1;
const TAIL2:u8=2;
const TAIL3:u8=4;

#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub enum Error {Geometry,Wire,Layout,Missing,Conflict,Unsupported,TraceGap,Link,
    Table,Limit,InvalidRoots,NoCoverage,NoShape}
pub type Result<T>=core::result::Result<T,Error>;
fn require(ok:bool,e:Error)->Result<()>{if ok{Ok(())}else{Err(e)}}
fn w<T>(r:wire::Result<T>)->Result<T>{r.map_err(|_|Error::Wire)}
fn p<T>(r:place::Result<T>)->Result<T>{r.map_err(|_|Error::Layout)}
fn r32(b:&[u8],off:usize)->Result<u32>{
    let s=b.get(off..off.checked_add(4).ok_or(Error::Geometry)?).ok_or(Error::Geometry)?;
    Ok(u32::from_le_bytes(s.try_into().map_err(|_|Error::Geometry)?))
}

#[derive(Clone,Copy)]
enum Kind{Empty,Restart(Restart),Record(RecordPage)}
/// Only construct via exact USA validation (or entire static FF page).
/// A catalogue must contain **every** page at its physical position.
pub struct Slot {
    g:Geometry,physical:usize,kind:Kind,decoded:[u8;PAGE],
}
impl Slot {
    pub fn decode(g:Geometry,physical:usize,raw:&[u8])->Result<Self>{
        require(raw.len()==PAGE&&physical<g.pages(),Error::Geometry)?;
        let (kind,decoded)=if raw.iter().all(|&x|x==255){
            require(physical>=2,Error::InvalidRoots)?;
            (Kind::Empty,[255;PAGE])
        }else if physical<2{
            let d=w(wire::unprotect(raw,Magic::Restart))?;
            (Kind::Restart(w(Restart::decode(&d,g))?),d)
        }else{
            let d=w(wire::unprotect(raw,Magic::Record))?;
            (Kind::Record(w(RecordPage::decode(&d,physical,g))?),d)
        };
        Ok(Self{g,physical,kind,decoded})
    }
}
#[derive(Clone,Copy)]
pub struct Catalogue<'a>{g:Geometry,slots:&'a[Slot],tail_target:usize}
impl<'a> Catalogue<'a>{
    pub fn new(g:Geometry,slots:&'a[Slot])->Result<Self>{
        require(slots.len()==g.pages(),Error::Geometry)?;
        for (i,s) in slots.iter().enumerate(){require(s.g==g&&s.physical==i,Error::Geometry)?;}
        let (a,b)=match (slots[2].kind,slots[3].kind){
            (Kind::Record(a),Kind::Record(b))=>(a,b),
            _=>return Err(Error::Unsupported),
        };
        let t=p(place::TailObservation::from_pair(g,a,b))?;
        // Bounded observed profile: two validated copies addressing the
        // same logical destination and epoch, not generic tail selection.
        require(t.destinations[0]==t.destinations[1] &&
                w(g.decode(t.last_end_lsns[0]))?.page==t.destinations[0] &&
                w(g.decode(t.last_end_lsns[1]))?.page==t.destinations[1] &&
                w(g.decode(t.last_end_lsns[0]))?.seq==w(g.decode(t.last_end_lsns[1]))?.seq,
                Error::Unsupported)?;
        Ok(Self{g,slots,tail_target:t.destinations[0]})
    }
    fn restart(self,i:usize)->Result<Restart>{
        match self.slots.get(i).map(|s|s.kind){
            Some(Kind::Restart(r))=>Ok(r),_=>Err(Error::InvalidRoots),
        }
    }
    fn page(self,i:usize)->Result<RecordPage>{
        match self.slots.get(i).map(|s|s.kind){
            Some(Kind::Record(r))=>Ok(r),_=>Err(Error::Missing),
        }
    }
    /// Candidate copy eligibility is deliberately restricted to the same
    /// sequence epoch and the known native record-end/prefix shape.
    /// No recovery decision or preference between disagreeing copies.
    fn claims(self,r:RecordPage,lsn:u64,pg:usize,seq:u64,end:usize,final_fragment:bool)
              ->Result<bool>{
        if r.logical()!=pg{return Ok(false);}
        let last=match r.place{
            PagePlace::Circular{..}=>r.last_or_destination,
            PagePlace::Tail{..}=>r.last_end_lsn,
        };
        if last==0||last<lsn||w(self.g.decode(last))?.seq!=seq{return Ok(false);}
        if let PagePlace::Tail{..}=r.place{
            if end>r.next_offset as usize||r.flags&1==0{return Ok(false);}
        }
        if final_fragment&&(r.flags&1==0||r.last_end_lsn<lsn){return Ok(false);}
        Ok(true)
    }
    fn span(self,lsn:u64,pg:usize,seq:u64,off:usize,n:usize,final_fragment:bool)
            ->Result<(&'a[u8],u8)>{
        let end=off.checked_add(n).ok_or(Error::Geometry)?;
        require(pg>=4&&pg<self.g.pages()&&off>=DATA_OFF&&end<=PAGE&&n>0,Error::Geometry)?;
        let mut bytes:Option<&'a[u8]>=None;let mut mask=0;
        for (i,bit) in [(pg,CIRC),(2,TAIL2),(3,TAIL3)]{
            let Some(s)=self.slots.get(i) else{return Err(Error::Missing);};
            let Kind::Record(r)=s.kind else{continue;};
            if !self.claims(r,lsn,pg,seq,end,final_fragment)?{continue;}
            let b=&s.decoded[off..end];
            if let Some(expected)=bytes{require(expected==b,Error::Conflict)?;}
            else{bytes=Some(b);}
            mask|=bit;
        }
        Ok((bytes.ok_or(Error::Missing)?,mask))
    }
    /// Observe a record across all eligible physical copies, rejecting any
    /// disagreement. Read exact client bytes into caller scratch, no disk I/O.
    pub fn record(self,lsn:u64,scratch:&mut [u8])->Result<Observed>{
        let loc=w(self.g.decode(lsn))?;
        let (header,_)=self.span(lsn,loc.page,loc.seq,loc.offset,RECORD_HEADER,false)?;
        let h=w(RecordHeader::decode(header,self.g))?;
        require(h.lsn==lsn&&h.client_len as usize<=MAX_RECORD&&
                h.client_len as usize<=scratch.len(),Error::Geometry)?;
        let plan=p(place::layout(self.g,loc,
            PayloadSpec{client_bytes:h.client_len,policy:EndPolicy::Pack}))?;
        require(plan.end().epoch.sequence==loc.seq,Error::Unsupported)?;
        if plan.page_count()>1{require(h.flags&1!=0,Error::Wire)?;}
        let mut coverage=Coverage::default();
        for (j,f) in plan.fragments().enumerate(){
            let (exact,mask)=self.span(lsn,f.epoch().page,f.epoch().sequence,
                                      f.offset(),f.exclusive()-f.offset(),j+1==plan.page_count())?;
            if f.header_bytes()!=0{require(&exact[..f.header_bytes()]==header,Error::Conflict)?;}
            let begin=f.payload_offset();let end=begin+f.payload_bytes();
            scratch[begin..end].copy_from_slice(&exact[f.header_bytes()..f.header_bytes()+f.payload_bytes()]);
            coverage.add(mask,f.epoch().page==self.tail_target)?;
        }
        Ok(Observed{header:h,placement:plan,coverage})
    }
}

#[derive(Clone,Copy,Debug,Default,Eq,PartialEq)]
pub struct Coverage {
    pub fragments:u32,pub circular:u32,pub tail2:u32,pub tail3:u32,
    pub unique_tail2:u32,pub unique_tail3:u32,
    pub target_fragments:u32,pub target_missing2:u32,pub target_missing3:u32,
}
impl Coverage {
    fn add(&mut self,mask:u8,target:bool)->Result<()>{
        require(mask>0,Error::Missing)?;
        self.fragments+=1;self.circular+=u32::from(mask&CIRC!=0);
        self.tail2+=u32::from(mask&TAIL2!=0);self.tail3+=u32::from(mask&TAIL3!=0);
        self.unique_tail2+=u32::from(mask==TAIL2);self.unique_tail3+=u32::from(mask==TAIL3);
        if target{
            self.target_fragments+=1;
            self.target_missing2+=u32::from(mask&TAIL2==0);
            self.target_missing3+=u32::from(mask&TAIL3==0);
        }
        Ok(())
    }
    fn merge(&mut self,o:Self){
        self.fragments+=o.fragments;self.circular+=o.circular;self.tail2+=o.tail2;
        self.tail3+=o.tail3;self.unique_tail2+=o.unique_tail2;self.unique_tail3+=o.unique_tail3;
        self.target_fragments+=o.target_fragments;self.target_missing2+=o.target_missing2;
        self.target_missing3+=o.target_missing3;
    }
}
#[derive(Clone,Copy,Debug)]
pub struct Observed{pub header:RecordHeader,pub placement:Placement,pub coverage:Coverage}
#[derive(Clone,Copy,Debug,Default,Eq,PartialEq)]
pub struct RootFacts {
    pub physical:usize,pub oldest:u64,pub current:u64,pub checkpoint_start:u64,
    pub records:u32,pub checkpoint_tables:u32,pub open_entries:u32,pub name_entries:u32,
    pub dirty_entries:u32,pub transaction_entries:u32,pub historical_open_links:u32,
    pub internal_client_links:u32,pub preceding_client_links:u32,pub coverage:Coverage,
}
struct Dependencies{lsns:[u64;MAX_DIRTY],used:usize}
impl Dependencies{
    fn new()->Self{Self{lsns:[0;MAX_DIRTY],used:0}}
    fn add(&mut self,lsn:u64)->Result<()>{
        require(lsn!=0&&self.used<MAX_DIRTY,Error::Limit)?;
        self.lsns[self.used]=lsn;self.used+=1;Ok(())
    }
    fn as_slice(&self)->&[u64]{&self.lsns[..self.used]}
}
#[derive(Clone,Copy)]
struct OpenSlots{capacity:u16,allocated:u64}
impl OpenSlots{
    fn empty()->Self{Self{capacity:0,allocated:0}}
    fn index(self,offset:u32)->Result<u32>{
        require(offset>=24&&(offset-24)%40==0,Error::Table)?;
        let i=(offset-24)/40;
        require(i<self.capacity as u32&&self.allocated&(1u64<<i)!=0,Error::Table)?;
        Ok(i)
    }
}
fn check_root(c:Catalogue<'_>,physical:usize,deps:&mut Dependencies,
              scratch:&mut [u8;MAX_RECORD])->Result<(Root,RootFacts)>{
    let rr=c.restart(physical)?;
    // Strict observed active root shape; no dirty-state guesses.
    require(rr.current==rr.client_restart&&rr.current!=0&&rr.last_client_len==112&&
            rr.flags==0&&rr.chkdsk_lsn==0&&rr.in_use==0&&rr.free==u16::MAX,
            Error::InvalidRoots)?;
    let o=c.record(rr.client_restart,scratch)?;
    require(o.header.record_type==2&&o.header.transaction==0&&o.header.prev==0&&
            o.header.undo_next==0&&o.header.client_sequence==rr.client_sequence&&
            o.header.client_len==112,Error::InvalidRoots)?;
    let checkpoint=w(Checkpoint::decode(&scratch[..112],c.g,rr.client_restart))?;
    require(checkpoint.oldest==rr.client_oldest,Error::InvalidRoots)?;
    // No native active transaction-table capture was qualified. Do not
    // reinterpret a transaction table or infer undo completion.
    require(checkpoint.table_lsns[3]==0&&checkpoint.table_lengths[3]==0,Error::Unsupported)?;
    let root=Root{restart:rr,checkpoint,checkpoint_lsn:rr.client_restart};
    let mut facts=RootFacts{physical,oldest:rr.client_oldest,current:rr.current,
        checkpoint_start:checkpoint.start,..RootFacts::default()};
    let mut slots=OpenSlots::empty();
    let dep_start=deps.used;
    for i in 0..3{
        let lsn=checkpoint.table_lsns[i];let len=checkpoint.table_lengths[i];
        if lsn==0{require(len==0,Error::Link)?;continue;}
        let t=c.record(lsn,scratch)?;
        require(t.header.record_type==1&&t.header.client_sequence==rr.client_sequence,Error::Table)?;
        let b=&scratch[..t.header.client_len as usize];
        let h=w(ActionHeader::decode(b))?;
        require(h.redo==29+i as u16&&h.undo==0&&h.redo_len as u32==len&&h.undo_len==0,
                Error::Table)?;
        let data=w(h.redo_bytes(b))?;
        facts.checkpoint_tables+=1;
        if i==0{
            let hdr=w(TableHeader::decode(data))?;
            require(hdr.entry_size==40&&hdr.capacity<=64,Error::Unsupported)?;
            slots.capacity=hdr.capacity;
            for k in 0..hdr.capacity as usize{
                let b=w(hdr.entry(data,k))?;
                if r32(b,0)?==ALLOCATED{
                    slots.allocated|=1u64<<k;
                    let a=w(OpenAttribute::decode(b))?;
                    facts.open_entries+=1;
                    // Observation only. We do not decide whether an old
                    // OpenNonresidentAttribute record can be reclaimed.
                    if a.open_lsn!=0{
                        w(c.g.decode(a.open_lsn))?;
                        require(a.open_lsn<=rr.current,Error::Link)?;
                        if a.open_lsn<rr.client_oldest{facts.historical_open_links+=1;}
                        else{deps.add(a.open_lsn)?;}
                    }
                }
            }
            slots.index(24)?;
            let mft=w(OpenAttribute::decode(w(hdr.at_offset(data,24))?))?;
            require(mft.ty==0x80&&mft.file_reference==1u64<<48,Error::Unsupported)?;
        }else if i==1{
            let mut off=0;let mut names=0u64;
            while off<data.len(){
                let Some((name,n))=w(AttributeName::decode_prefix(&data[off..]))? else{break;};
                let index=slots.index(name.slot as u32)?;
                require(index!=0&&names&(1u64<<index)==0,Error::Table)?;
                names|=1u64<<index;off+=n;facts.name_entries+=1;
            }
        }else{
            let hdr=w(TableHeader::decode(data))?;
            require(hdr.entry_size as usize==32+8*(PAGE/checkpoint.cluster_bytes as usize),
                    Error::Unsupported)?;
            for k in 0..hdr.capacity as usize{
                let b=w(hdr.entry(data,k))?;
                if r32(b,0)?==ALLOCATED{
                    let dp=w(DirtyPage::decode(b))?;
                    slots.index(dp.target_attr)?;
                    require(dp.oldest>=rr.client_oldest&&dp.oldest<=rr.current,
                            Error::Link)?;
                    w(c.g.decode(dp.oldest))?;deps.add(dp.oldest)?;facts.dirty_entries+=1;
                }
            }
        }
    }
    // Complete forward interval from this root's declared oldest to current.
    // Only the observed packed/no-wrap interval is supported, not a generic
    // historical log walker. Any gap or earlier claimed replica mismatch
    // stops the graph; no hidden page promotion or recovery is performed.
    let mut starts=[0u64;MAX_CHAIN];let mut used=0;let mut lsn=rr.client_oldest;
    let epoch=w(c.g.decode(lsn))?.seq;
    loop{
        require(used<MAX_CHAIN,Error::Limit)?;
        require(w(c.g.decode(lsn))?.seq==epoch&&lsn<=rr.current,Error::TraceGap)?;
        let a=c.record(lsn,scratch)?;
        require(a.header.client_sequence==rr.client_sequence,Error::Link)?;
        for link in [a.header.prev,a.header.undo_next]{
            if link==0{continue;}
            if link<rr.client_oldest{facts.preceding_client_links+=1;}
            else{require(starts[..used].contains(&link),Error::Link)?;facts.internal_client_links+=1;}
        }
        starts[used]=lsn;used+=1;facts.coverage.merge(a.coverage);
        if lsn==rr.current{break;}
        let next=a.placement.next_lsn();
        require(next>lsn&&next<=rr.current,Error::TraceGap)?;lsn=next;
    }
    facts.records=used as u32;
    require(starts[..used].contains(&checkpoint.start),Error::Link)?;
    for &x in &checkpoint.table_lsns{
        if x!=0{require(starts[..used].contains(&x),Error::Link)?;}
    }
    for &x in &deps.as_slice()[dep_start..]{
        require(starts[..used].contains(&x),Error::Link)?;
    }
    Ok((root,facts))
}

pub struct Manifest<'a>{catalogue:Catalogue<'a>,facts:[RootFacts;2],retention:Retention}
impl<'a> Manifest<'a>{
    pub fn inspect(catalogue:Catalogue<'a>,scratch:&mut [u8;MAX_RECORD])->Result<Self>{
        let mut deps=Dependencies::new();
        let (r0,f0)=check_root(catalogue,0,&mut deps,scratch)?;
        let (r1,f1)=check_root(catalogue,1,&mut deps,scratch)?;
        let retention=p(Retention::from_both_active_roots(catalogue.g,[r0,r1],deps.as_slice()))?;
        Ok(Self{catalogue,facts:[f0,f1],retention})
    }
    pub const fn facts(&self)->[RootFacts;2]{self.facts}
    pub fn oldest(&self)->u64{self.retention.oldest()}
    pub fn current(&self)->u64{self.retention.latest_current()}
    pub const fn target(&self)->usize{self.catalogue.tail_target}
    /// Pure candidate bytes for the specific same-epoch partial-page
    /// transformation in Linux's LFS reader. No destination is authorized
    /// for writing, even if it is entirely FF. Retain both source copies.
    /// Caller supplies the USA tag, not a durable generation decision.
    pub fn promotion_shape(&self,source_slot:usize,tag:u16,
                           scratch:&mut[u8;MAX_RECORD])->Result<PromotionShape>{
        require(source_slot==2||source_slot==3,Error::NoShape)?;
        let target=self.target();
        require(matches!(self.catalogue.slots[target].kind,Kind::Empty),Error::Unsupported)?;
        let stats=self.facts;
        for f in stats{
            require(f.coverage.target_fragments>0&&
                    if source_slot==2{f.coverage.target_missing2==0}
                    else{f.coverage.target_missing3==0},Error::NoCoverage)?;
        }
        let tail=self.catalogue.page(source_slot)?;
        let current=self.catalogue.record(self.current(),scratch)?;
        require(tail.logical()==target&&tail.last_end_lsn==self.current()&&
                current.placement.end().epoch.page==target&&
                tail.next_offset as usize==current.placement.end().exclusive&&
                tail.flags==1&&tail.position==1&&tail.count==1,Error::NoShape)?;
        // Reader reference: for v1.1 promotion it changes the offset/LSN
        // union to last_end_lsn and count/pos to 1 before USA protection.
        // This is the wire transform only, not its execution/recovery policy.
        let circle=RecordPage{place:PagePlace::Circular{physical:target},
            last_or_destination:tail.last_end_lsn,flags:tail.flags,count:1,position:1,
            next_offset:tail.next_offset,last_end_lsn:tail.last_end_lsn};
        let old=&self.catalogue.slots[source_slot].decoded;
        let mut decoded=*old;w(circle.encode(&mut decoded,self.catalogue.g))?;
        let raw=w(wire::protect(&decoded,Magic::Record,tag))?;
        let again=w(wire::unprotect(&raw,Magic::Record))?;
        require(w(RecordPage::decode(&again,target,self.catalogue.g))?==circle&&
                again[DATA_OFF..]==old[DATA_OFF..],Error::Wire)?;
        Ok(PromotionShape{source_slot,logical_destination:target,bytes:raw})
    }
    /// This API has no path to Approved. Unknown native publication authority
    /// cannot be supplied by a caller boolean or a field-valid snapshot.
    pub fn publication_blockers(&self,transition:Transition)->u32{
        let mut b=ORDER_UNKNOWN|DURABILITY_UNKNOWN;
        match transition{
            Transition::OpenUninitialized=>b|=BOOTSTRAP_UNKNOWN,
            Transition::WriteTail|Transition::Promote=>b|=BOTH_ROOTS_HELD|TAIL_PROTOCOL_UNKNOWN,
            Transition::PublishRestart=>b|=BOTH_ROOTS_HELD|RESTART_PROTOCOL_UNKNOWN|TRANSACTION_PROTOCOL_UNKNOWN,
            Transition::Reclaim=>b|=BOTH_ROOTS_HELD|RETENTION_ADVANCE_UNKNOWN|TRANSACTION_PROTOCOL_UNKNOWN,
            Transition::CleanClose=>b|=BOTH_ROOTS_HELD|RESTART_PROTOCOL_UNKNOWN|VOLUME_CLOSE_UNKNOWN|TRANSACTION_PROTOCOL_UNKNOWN,
        }
        if self.facts.iter().any(|r|r.dirty_entries>0){b|=DIRTY_REFERENCES;}
        if matches!(transition,Transition::Reclaim|Transition::CleanClose)&&
            self.facts.iter().any(|r|r.historical_open_links>0||r.preceding_client_links>0){
            b|=HISTORICAL_LINK_AUTHORITY_UNKNOWN;
        }
        b
    }
}
pub struct PromotionShape{pub source_slot:usize,pub logical_destination:usize,bytes:[u8;PAGE]}
impl PromotionShape{pub fn bytes(&self)->&[u8;PAGE]{&self.bytes}}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub enum Transition{OpenUninitialized,WriteTail,Promote,PublishRestart,Reclaim,CleanClose}
pub const ORDER_UNKNOWN:u32=1;
pub const DURABILITY_UNKNOWN:u32=2;
pub const BOOTSTRAP_UNKNOWN:u32=4;
pub const BOTH_ROOTS_HELD:u32=8;
pub const TAIL_PROTOCOL_UNKNOWN:u32=16;
pub const RESTART_PROTOCOL_UNKNOWN:u32=32;
pub const RETENTION_ADVANCE_UNKNOWN:u32=64;
pub const VOLUME_CLOSE_UNKNOWN:u32=128;
pub const DIRTY_REFERENCES:u32=256;


pub const TRANSACTION_PROTOCOL_UNKNOWN:u32=512;
pub const HISTORICAL_LINK_AUTHORITY_UNKNOWN:u32=1024;

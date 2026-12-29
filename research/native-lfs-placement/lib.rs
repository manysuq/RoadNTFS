// SPDX-License-Identifier: GPL-2.0-only
//! Pure LFS v1.1 wire placement and conservative page retention.
//! No I/O, no allocation, no journal/cache/lock state, no writer, no durable
//! reservation, no automatic oldest-LSN frontier advance, no tail selection.
#![no_std]

use native_lfs_wire::{Checkpoint, Geometry, Location, PagePlace, RecordPage, Restart,
    PAGE, DATA_OFF, RECORD_HEADER, FIRST_RECORD_PAGE};

#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub enum Error { Geometry, Overflow, SequenceExhausted, RingOverlap, Retention,
    Full, InvalidCursor, InvalidRoot, InvalidTail, EmptyBatch }
pub type Result<T> = core::result::Result<T,Error>;
fn require(ok:bool,e:Error)->Result<()> {if ok{Ok(())}else{Err(e)}}
fn wire<T>(r:native_lfs_wire::Result<T>)->Result<T>{r.map_err(|_|Error::Geometry)}
const DATA_CAP:usize=PAGE-DATA_OFF;
fn ring_pages(g:Geometry)->usize{g.pages()-FIRST_RECORD_PAGE}
fn seq_max(g:Geometry)->u64{(1u64<<g.seq_bits())-1}

#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct PageEpoch {pub sequence:u64,pub page:usize}
impl PageEpoch{
    fn from(loc:Location)->Self {Self{sequence:loc.seq,page:loc.page}}
    pub fn ordinal(self,g:Geometry)->Result<u128>{
        require(self.page>=FIRST_RECORD_PAGE && self.page<g.pages() &&
                self.sequence<=seq_max(g),Error::Geometry)?;
        Ok(self.sequence as u128 * ring_pages(g) as u128 +
           (self.page-FIRST_RECORD_PAGE) as u128)
    }
    fn advance(self,g:Geometry,delta:usize)->Result<Self>{
        let ord=self.ordinal(g)?.checked_add(delta as u128).ok_or(Error::Overflow)?;
        let n=ring_pages(g) as u128;
        let s=ord/n;
        require(s<=seq_max(g) as u128,Error::SequenceExhausted)?;
        Ok(Self{sequence:s as u64,page:FIRST_RECORD_PAGE+(ord%n) as usize})
    }
    pub fn at(self,offset:usize)->Location{Location{seq:self.sequence,page:self.page,offset}}
}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub enum EndPolicy {
    /// Continue after the aligned record; advance if a whole header will not fit.
    Pack,
    /// Explicitly designate the final page sealed and move to the next page.
    /// No actual page seal or write is performed.
    Seal,
}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct PageEnd {pub epoch:PageEpoch,pub exclusive:usize}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct PayloadSpec {pub client_bytes:u32,pub policy:EndPolicy}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct Placement {
    start:Location,
    lsn:u64,
    client_bytes:u32,
    pad_bytes:u8,
    page_count:usize,
    end:PageEnd,
    next:Location,
    next_lsn:u64,
    /// Unused trailing bytes skipped if advancing to another page.
    skipped_suffix:usize,
    g:Geometry,
}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct Fragment {
    epoch:PageEpoch,
    offset:usize,
    header_bytes:usize,
    payload_offset:usize,
    payload_bytes:usize,
    pad_bytes:usize,
}
impl Fragment{
    pub const fn epoch(self)->PageEpoch{self.epoch}
    pub const fn offset(self)->usize{self.offset}
    pub const fn header_bytes(self)->usize{self.header_bytes}
    pub const fn payload_offset(self)->usize{self.payload_offset}
    pub const fn payload_bytes(self)->usize{self.payload_bytes}
    pub const fn pad_bytes(self)->usize{self.pad_bytes}
    pub fn exclusive(self)->usize{
        self.offset+self.header_bytes+self.payload_bytes+self.pad_bytes
    }
}
/// Pure placement, independent of capacity authority, retention or write
/// state. The caller must not interpret a successful layout as safe reuse.
pub fn layout(g:Geometry,start:Location,spec:PayloadSpec)->Result<Placement>{
    let lsn=wire(g.encode(start))?;
    let n=usize::try_from(spec.client_bytes).map_err(|_|Error::Overflow)?;
    require(n>0 && n as u64<=g.bytes(),Error::Geometry)?;
    let aligned=n.checked_add(7).ok_or(Error::Overflow)?&!7;
    let pad=aligned-n;
    let total=RECORD_HEADER.checked_add(aligned).ok_or(Error::Overflow)?;
    let first=PAGE-start.offset;
    let (page_count,end_off)=if total<=first{
        (1,start.offset+total)
    }else{
        let rem=total-first;
        let pages=(rem-1)/DATA_CAP+1;
        (1+pages,DATA_OFF+(rem-(pages-1)*DATA_CAP))
    };
    require(page_count<=ring_pages(g),Error::RingOverlap)?;
    let epoch=PageEpoch::from(start);
    let last=epoch.advance(g,page_count-1)?;
    let end=PageEnd{epoch:last,exclusive:end_off};
    let (next,skipped_suffix)=if spec.policy==EndPolicy::Seal||end_off>PAGE-RECORD_HEADER{
        (last.advance(g,1)?.at(DATA_OFF),PAGE-end_off)
    }else{(last.at(end_off),0)};
    // Never wrap the sequence counter. A placement requiring an
    // unrepresentable next cursor is deliberately rejected.
    let next_lsn=wire(g.encode(next))?;
    require(next_lsn>lsn,Error::SequenceExhausted)?;
    Ok(Placement{start,lsn,client_bytes:spec.client_bytes,pad_bytes:pad as u8,
        page_count,end,next,next_lsn,skipped_suffix,g})
}
pub struct Fragments {p:Placement,index:usize,consumed:usize}
impl Placement{
    pub const fn start(self)->Location{self.start}
    pub const fn lsn(self)->u64{self.lsn}
    pub const fn client_bytes(self)->u32{self.client_bytes}
    pub const fn pad_bytes(self)->u8{self.pad_bytes}
    pub const fn page_count(self)->usize{self.page_count}
    pub const fn end(self)->PageEnd{self.end}
    pub const fn next(self)->Location{self.next}
    pub const fn next_lsn(self)->u64{self.next_lsn}
    pub const fn skipped_suffix(self)->usize{self.skipped_suffix}
    pub fn fragments(self)->Fragments{Fragments{p:self,index:0,consumed:0}}
    /// A partial final logical page needs a future publication decision.
    /// This is **not** a proof a tail is needed or can be made durable, nor
    /// does it choose which existing tail copy may be overwritten.
    pub fn tail_consideration(self)->Option<TailConsideration>{
        if self.end.exclusive==PAGE{None}else{
            Some(TailConsideration{logical:self.end.epoch,exclusive:self.end.exclusive,
                                   reserved_physical_slots:[2,3]})
        }
    }
}
impl Iterator for Fragments{
    type Item=Fragment;
    fn next(&mut self)->Option<Self::Item>{
        if self.index>=self.p.page_count{return None;}
        // layout() already proved each page epoch is representable.
        let epoch=PageEpoch::from(self.p.start).advance(self.p.g,self.index)
            .expect("validated placement");
        let (offset,header_bytes)=if self.index==0{
            (self.p.start.offset,RECORD_HEADER)
        }else{(DATA_OFF,0)};
        let capacity=PAGE-offset-header_bytes;
        let remaining=self.p.client_bytes as usize-self.consumed;
        let payload_bytes=remaining.min(capacity);
        let last=self.index+1==self.p.page_count;
        let pad_bytes=if last{self.p.pad_bytes as usize}else{0};
        let f=Fragment{epoch,offset,header_bytes,payload_offset:self.consumed,
            payload_bytes,pad_bytes};
        // Every span is bounded by the arithmetic layout; no page write.
        self.consumed+=payload_bytes;self.index+=1;Some(f)
    }
}

#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct TailConsideration {
    pub logical:PageEpoch,pub exclusive:usize,pub reserved_physical_slots:[usize;2],
}
/// Read-only observation of the two v1.1 tail slots; neither is granted
/// replaceability. Both may be necessary for two distinct restart roots.
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct TailObservation {
    pub destinations:[usize;2],pub last_end_lsns:[u64;2],
    pub next_offsets:[u16;2],
}
impl TailObservation{
    pub fn from_pair(g:Geometry,first:RecordPage,second:RecordPage)->Result<Self>{
        for (i,p) in [first,second].into_iter().enumerate(){
            match p.place{
                PagePlace::Tail{physical,..} if physical==i+2=>{},
                _=>return Err(Error::InvalidTail),
            }
            // Validate the typed field shape, not native publication history.
            let mut scratch=[0u8;PAGE];
            p.encode(&mut scratch,g).map_err(|_|Error::InvalidTail)?;
            require(p.last_end_lsn!=0 && p.flags==1 && p.count==1 && p.position==1,
                    Error::InvalidTail)?;
        }
        Ok(Self{destinations:[first.logical(),second.logical()],
            last_end_lsns:[first.last_end_lsn,second.last_end_lsn],
            next_offsets:[first.next_offset,second.next_offset]})
    }
}

#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct Root {
    pub restart:Restart,
    pub checkpoint:Checkpoint,
    pub checkpoint_lsn:u64,
}
impl Root {
    /// Validate the bounded field and link shape only. The caller must have
    /// independently resolved the referenced records, not invented roots.
    fn validate(self,g:Geometry)->Result<()>{
        require(self.restart.free==u16::MAX&&self.restart.in_use==0&&
                self.restart.chkdsk_lsn==0&&self.restart.flags==0&&
                self.restart.client_restart==self.checkpoint_lsn&&
                self.restart.client_oldest==self.checkpoint.oldest&&
                // The verified profile has a client restart record as the
                // current record. Reject trailing/current action records until
                // their independent publication context is modeled.
                self.restart.current!=0&&self.checkpoint_lsn==self.restart.current&&
                self.restart.last_client_len==112,
                Error::InvalidRoot)?;
        let mut scratch=[0u8;PAGE];
        self.restart.encode(&mut scratch,g).map_err(|_|Error::InvalidRoot)?;
        let mut cp=[0u8;112];
        self.checkpoint.encode(&mut cp,g,self.checkpoint_lsn).map_err(|_|Error::InvalidRoot)?;
        Ok(())
    }
}
/// Conservative minimum over *both* active checkpoint roots and every
/// additional caller-provided unresolved dependency. The complete input
/// set is a caller precondition, not inferred from zero/FF or page flags.
/// The minimum cannot be moved forward by this API.
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct Retention {
    g:Geometry,
    oldest:u64,
    latest_current:u64,
    latest_client_bytes:u32,
}
impl Retention{
    pub fn from_both_active_roots(g:Geometry,roots:[Root;2],
                                   unresolved:&[u64])->Result<Self>{
        for r in roots{r.validate(g)?;}
        require(roots[0].restart.client_sequence==roots[1].restart.client_sequence &&
                roots[0].checkpoint.cluster_bytes==roots[1].checkpoint.cluster_bytes &&
                roots[0].restart.current!=roots[1].restart.current,Error::InvalidRoot)?;
        let latest=if roots[0].restart.current>roots[1].restart.current{roots[0]}else{roots[1]};
        let mut oldest=latest.restart.current;
        for r in roots{
            for x in [r.restart.current,r.restart.client_oldest,r.checkpoint_lsn,
                      r.checkpoint.start,r.checkpoint.oldest]{
                wire(g.decode(x))?;oldest=oldest.min(x);
            }
            for x in r.checkpoint.table_lsns{
                if x!=0{wire(g.decode(x))?;oldest=oldest.min(x);}
            }
        }
        for &x in unresolved{
            wire(g.decode(x))?;
            require(x<=latest.restart.current,Error::Retention)?;
            oldest=oldest.min(x);
        }
        let first=PageEpoch::from(wire(g.decode(oldest))?).ordinal(g)?;
        let last=PageEpoch::from(wire(g.decode(latest.restart.current))?).ordinal(g)?;
        require(last>=first && last-first<ring_pages(g) as u128,Error::Retention)?;
        // Validate the latest record's span and ensure the represented
        // latest history doesn't itself already alias the retained frontier.
        let span=layout(g,wire(g.decode(latest.restart.current))?,
            PayloadSpec{client_bytes:latest.restart.last_client_len,policy:EndPolicy::Pack})?;
        let end=span.end.epoch.ordinal(g)?;
        require(end-first<ring_pages(g) as u128,Error::Retention)?;
        Ok(Self{g,oldest,latest_current:latest.restart.current,
            latest_client_bytes:latest.restart.last_client_len})
    }
    pub fn oldest(self)->u64{self.oldest}
    pub fn latest_current(self)->u64{self.latest_current}
    pub fn oldest_epoch(self)->Result<PageEpoch>{Ok(PageEpoch::from(wire(self.g.decode(self.oldest))?))}
    /// Derive the first purely proposed append cursor after the latest
    /// described current record, using an explicit end policy. May be full.
    /// Not evidence of quiescence, durable publication, or a valid writer.
    pub fn start(self,policy:EndPolicy)->Result<Planner>{
        let span=layout(self.g,wire(self.g.decode(self.latest_current))?,
            PayloadSpec{client_bytes:self.latest_client_bytes,policy})?;
        Ok(Planner{retention:self,cursor:span.next})
    }
}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct Planner{retention:Retention,cursor:Location}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct Reservation{
    pub placement:Placement,
    pub remaining_next:usize,
    next:Planner,
}
impl Reservation{pub fn next(self)->Planner{self.next}}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct Batch{
    pub records:usize,pub client_bytes:u64,pub first_lsn:u64,pub last_lsn:u64,
    pub next_lsn:u64,pub remaining_next:usize,
    next:Planner,
}
impl Batch{pub fn next(self)->Planner{self.next}}
impl Planner{
    pub fn cursor(self)->Location{self.cursor}
    pub fn cursor_lsn(self)->Result<u64>{wire(self.retention.g.encode(self.cursor))}
    /// Whole circular page epochs only (including the current partial page).
    /// A zero result refuses appended records. It does not expose a byte
    /// quota or estimate the actual log transaction consumption.
    pub fn remaining_pages(self)->Result<usize>{
        let g=self.retention.g;
        let old=self.retention.oldest_epoch()?.ordinal(g)?;
        let now=PageEpoch::from(self.cursor).ordinal(g)?;
        require(now>=old,Error::InvalidCursor)?;
        let distance=now-old;
        // A next cursor exactly one full ring from the oldest may be
        // reported, but it is not writable. Further distance is inconsistent.
        let n=ring_pages(g) as u128;
        require(distance<=n,Error::InvalidCursor)?;
        Ok((n-distance) as usize)
    }
    pub fn reserve(self,spec:PayloadSpec)->Result<Reservation>{
        let available=self.remaining_pages()?;
        require(available>0,Error::Full)?;
        let g=self.retention.g;
        let lsn=self.cursor_lsn()?;
        require(lsn>self.retention.latest_current&&lsn>=self.retention.oldest,
                Error::InvalidCursor)?;
        let p=layout(g,self.cursor,spec)?;
        // Preserve the complete page containing the oldest required LSN.
        // Never allow a new page epoch to alias it, even if its first bytes
        // appear unused or only a tail contains the actual record.
        require(p.page_count<=available,Error::Full)?;
        let next=Self{retention:self.retention,cursor:p.next};
        let remaining_next=next.remaining_pages()?;
        Ok(Reservation{placement:p,remaining_next,next})
    }
    /// Validate the entire list before exposing its new cursor. self is
    /// immutable and copied; if any element fails, no partial reservation
    /// state or output is produced. Caller must serialize future real appends.
    pub fn reserve_batch(self,specs:&[PayloadSpec])->Result<Batch>{
        require(!specs.is_empty(),Error::EmptyBatch)?;
        let mut p=self;
        let first=self.cursor_lsn()?;
        let mut bytes=0u64;let mut last=0;
        for &s in specs{
            let r=p.reserve(s)?;
            bytes=bytes.checked_add(s.client_bytes as u64).ok_or(Error::Overflow)?;
            last=r.placement.lsn;p=r.next();
        }
        Ok(Batch{records:specs.len(),client_bytes:bytes,first_lsn:first,last_lsn:last,
            next_lsn:p.cursor_lsn()?,remaining_next:p.remaining_pages()?,next:p})
    }
}


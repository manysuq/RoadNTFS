// SPDX-License-Identifier: GPL-2.0-only
//! Host-only bounded wire and abstract no-steal model. No storage backend,
//! mount/replay, native publication decision, reclamation, or kernel API.
#![no_std]
use native_lfs_wire::{ActionHeader,Geometry,Location,Magic,PagePlace,RecordHeader,RecordPage,PAGE,SECTOR,DATA_OFF,RECORD_HEADER};
use native_lfs_placement::{layout,EndPolicy,PayloadSpec};
pub type Group=[u8;PAGE];
const FILE:usize=1024;
const USA:usize=48;
const SI:usize=56;
const VALUE:usize=80;
const PATCH:usize=88;
const SUFFIX:usize=40;
const ACTION:usize=120;
const PAGE_NO:usize=48;
const TAG:u16=0x1234;
const LOG_TAG:u16=0x3456;
const MTIME:u64=132_000_000_000_000_111;
const CTIME:u64=132_000_000_000_000_222;
pub const NEXT_MTIME:u64=132_000_000_000_123_456;
pub const NEXT_CTIME:u64=132_000_000_000_123_789;

#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub enum Error { Shape, Wire, Identity, UnknownHome, MissingProof, Order }
type Result<T>=core::result::Result<T,Error>;
fn req(ok:bool,e:Error)->Result<()> {if ok{Ok(())}else{Err(e)}}
fn u16at(b:&[u8],p:usize)->u16{u16::from_le_bytes(b[p..p+2].try_into().unwrap())}
fn u32at(b:&[u8],p:usize)->u32{u32::from_le_bytes(b[p..p+4].try_into().unwrap())}
fn u64at(b:&[u8],p:usize)->u64{u64::from_le_bytes(b[p..p+8].try_into().unwrap())}
fn put16(b:&mut[u8],p:usize,x:u16){b[p..p+2].copy_from_slice(&x.to_le_bytes());}
fn put32(b:&mut[u8],p:usize,x:u32){b[p..p+4].copy_from_slice(&x.to_le_bytes());}
fn put64(b:&mut[u8],p:usize,x:u64){b[p..p+8].copy_from_slice(&x.to_le_bytes());}
fn wire<T>(v:native_lfs_wire::Result<T>)->Result<T>{v.map_err(|_|Error::Wire)}
fn geometry()->Geometry{Geometry::new(2*1024*1024).unwrap()}
fn loc(page:usize,offset:usize)->Location{Location{seq:2,page,offset}}
fn lsn()->u64{geometry().encode(loc(PAGE_NO,DATA_OFF)).unwrap()}
fn previous()->u64{geometry().encode(loc(PAGE_NO-1,DATA_OFF)).unwrap()}

/// Validates the fixed FILE shape and all two USA trailers. Original
/// complete expected byte identity comes from the test fixture, not USA.
pub fn decode_file(group:&Group)->Result<[u8;FILE]>{
    let b=&group[..FILE];
    req(&b[..4]==b"FILE"&&u16at(b,4) as usize==USA&&u16at(b,6)==3,Error::Shape)?;
    let tag=u16at(b,USA);
    req(tag!=0&&tag!=u16::MAX&&u16at(b,510)==tag&&u16at(b,1022)==tag,Error::Shape)?;
    let mut f=[0u8;FILE];f.copy_from_slice(b);
    for i in 1..=2 {let v=u16at(b,USA+2*i);put16(&mut f,i*SECTOR-2,v);}
    req(u16at(&f,16)==1&&u16at(&f,18)==1&&u16at(&f,20) as usize==SI&&
        u16at(&f,22)==1&&u32at(&f,24)==136&&u32at(&f,28)==FILE as u32&&
        u64at(&f,32)==0&&u32at(&f,44)==64,Error::Identity)?;
    req(u32at(&f,SI)==0x10&&u32at(&f,SI+4)==72&&f[SI+8]==0&&f[SI+9]==0&&
        u16at(&f,SI+10)==0&&u16at(&f,SI+12)==0&&u32at(&f,SI+16)==48&&
        u16at(&f,SI+20)==24&&u32at(&f,128)==u32::MAX,Error::Shape)?;
    Ok(f)
}
fn protect_file(mut f:[u8;FILE],tag:u16)->Result<[u8;FILE]>{
    req(tag!=0&&tag!=u16::MAX,Error::Shape)?;
    put16(&mut f,USA,tag);
    for i in 1..=2 {let v=u16at(&f,i*SECTOR-2);put16(&mut f,USA+2*i,v);put16(&mut f,i*SECTOR-2,tag);}
    Ok(f)
}
/// Entire synthetic group: target slot plus opaque bystanders, not a disk.
pub fn fixture()->Group{
    let mut g=[0u8;PAGE];
    for(i,b)in g.iter_mut().enumerate(){*b=(i*37+11) as u8;}
    let mut f=[0u8;FILE];f.copy_from_slice(&g[..FILE]);f[..136].fill(0);
    f[..4].copy_from_slice(b"FILE");put16(&mut f,4,USA as u16);put16(&mut f,6,3);
    put16(&mut f,16,1);put16(&mut f,18,1);put16(&mut f,20,SI as u16);put16(&mut f,22,1);
    put32(&mut f,24,136);put32(&mut f,28,FILE as u32);put32(&mut f,44,64);
    put32(&mut f,SI,0x10);put32(&mut f,SI+4,72);put32(&mut f,SI+16,48);put16(&mut f,SI+20,24);
    put64(&mut f,VALUE,131_000_000_000_000_001);
    put64(&mut f,PATCH,MTIME);put64(&mut f,PATCH+8,CTIME);
    put64(&mut f,VALUE+24,131_000_000_000_000_444);
    for i in VALUE+32..VALUE+48 {f[i]=(i*7+3) as u8;}
    put32(&mut f,128,u32::MAX);
    g[..FILE].copy_from_slice(&protect_file(f,TAG).unwrap());g
}
fn action_header()->ActionHeader{ActionHeader{redo:7,undo:7,redo_offset:40,redo_len:40,
    undo_offset:80,undo_len:40,target_attr:24,lcn_count:1,record_offset:SI as u16,
    attr_offset:32,cluster_block_offset:0,target_blocks:2,target_vcn:16}}
fn record_header()->RecordHeader{RecordHeader{lsn:lsn(),prev:previous(),undo_next:0,client_len:ACTION as u32,
    client_sequence:1,client_index:0,record_type:1,transaction:24,flags:0}}
fn page_header()->Result<RecordPage>{
    let p=layout(geometry(),loc(PAGE_NO,DATA_OFF),PayloadSpec{client_bytes:ACTION as u32,policy:EndPolicy::Pack}).map_err(|_|Error::Wire)?;
    req(p.page_count()==1&&p.end().exclusive==DATA_OFF+RECORD_HEADER+ACTION&&p.lsn()==lsn(),Error::Wire)?;
    Ok(RecordPage{place:PagePlace::Circular{physical:PAGE_NO},last_or_destination:lsn(),
        flags:1,count:1,position:1,next_offset:p.end().exclusive as u16,last_end_lsn:lsn()})
}
fn postimage(old:&Group,redo:&[u8])->Result<Group>{
    let mut f=decode_file(old)?;
    req(redo.len()==SUFFIX&&redo[16..]==f[PATCH+16..PATCH+SUFFIX]&&u64at(&f,8)==0&&u16at(&f,USA)==TAG,Error::Identity)?;
    f[PATCH..PATCH+SUFFIX].copy_from_slice(redo);put64(&mut f,8,lsn());
    let mut post=*old;post[..FILE].copy_from_slice(&protect_file(f,TAG+1)?);Ok(post)
}

/// Model-only decision identity, NOT a native record or wire format.
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct Decision {pub update_lsn:u64,pub previous_lsn:u64,pub file_reference:u64,pub transaction:u32,pub client_sequence:u16}
fn decision()->Decision{Decision{update_lsn:lsn(),previous_lsn:previous(),file_reference:(1u64<<48)|64,
    transaction:24,client_sequence:1}}

pub struct Plan{before:Group,after:Group,intent:Group}
impl Plan{
    /// This model admits only the independently declared synthetic fixture.
    /// No generic native-write authorization from fixed byte offsets.
    pub fn new(before:&Group)->Result<Self>{
        req(*before==fixture(),Error::Identity)?;
        let f=decode_file(before)?;
        let mut redo=[0u8;SUFFIX];redo.copy_from_slice(&f[PATCH..PATCH+SUFFIX]);
        put64(&mut redo,0,NEXT_MTIME);put64(&mut redo,8,NEXT_CTIME);
        let after=postimage(before,&redo)?;
        let mut raw=[0u8;PAGE];
        wire(page_header()?.encode(&mut raw,geometry()))?;
        wire(record_header().encode(&mut raw[DATA_OFF..DATA_OFF+RECORD_HEADER],geometry()))?;
        wire(action_header().encode(&mut raw[DATA_OFF+RECORD_HEADER..DATA_OFF+RECORD_HEADER+ACTION],
            &[20],&redo,&f[PATCH..PATCH+SUFFIX]))?;
        let intent=wire(native_lfs_wire::protect(&raw,Magic::Record,LOG_TAG))?;
        let p=Self{before:*before,after,intent};p.verify_intent(&intent)?;Ok(p)
    }
    pub const fn before(&self)->&Group{&self.before}
    pub const fn after(&self)->&Group{&self.after}
    pub const fn intent(&self)->&Group{&self.intent}
    pub fn decision(&self)->Decision{decision()}
    /// Exact separately decoded and bound native intent; no append/reuse.
    /// A valid wire record is not a native-reachability proof.
    pub fn verify_intent(&self,raw:&Group)->Result<Group>{
        let decoded=wire(native_lfs_wire::unprotect(raw,Magic::Record))?;
        let p=wire(RecordPage::decode(&decoded,PAGE_NO,geometry()))?;
        req(p==page_header()?,Error::Identity)?;
        let h=wire(RecordHeader::decode(&decoded[DATA_OFF..],geometry()))?;
        wire(h.verify_location(geometry(),p,DATA_OFF))?;
        req(h==record_header(),Error::Identity)?;
        let a=&decoded[DATA_OFF+RECORD_HEADER..DATA_OFF+RECORD_HEADER+ACTION];
        let head=wire(ActionHeader::decode(a))?;
        req(head==action_header()&&wire(head.lcn(a,0))?==20,Error::Identity)?;
        let before=decode_file(&self.before)?;
        let undo=wire(head.undo_bytes(a))?;let redo=wire(head.redo_bytes(a))?;
        req(undo==&before[PATCH..PATCH+SUFFIX]&&redo.len()==SUFFIX&&
            u64at(redo,0)==NEXT_MTIME&&u64at(redo,8)==NEXT_CTIME&&redo[16..]==undo[16..],Error::Identity)?;
        let after=postimage(&self.before,redo)?;
        req(after==self.after&&*raw==self.intent,Error::Identity)?;
        Ok(after)
    }
}

/// Synthetic block persistence state only. It never writes storage.
#[derive(Clone)]
pub struct Durable {pub log:Group,pub decision:Option<Decision>,pub home:Group}
impl Durable{pub fn initial(p:&Plan)->Self{Self{log:[0xff;PAGE],decision:None,home:*p.before()}}}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub enum RecoveryKind{Old,Redo,Already}
pub struct Recovery{pub kind:RecoveryKind,pub exact:Group}
fn exact_sectors(current:&Group,before:&Group,after:&Group)->bool{
    (0..PAGE/SECTOR).all(|s|{
        let r=s*SECTOR..(s+1)*SECTOR;
        current[r.clone()]==before[r.clone()]||current[r.clone()]==after[r]
    })
}
/// Partial journal without a reachable decision cannot authorize a home
/// mutation. With a matching abstract decision, validate actual intent
/// and exact per-sector alternatives before reconstructing all bytes.
/// No permission to clear/reclaim any log or to expose a native mount.
pub fn restart(p:&Plan,d:&Durable)->Result<Recovery>{
    match d.decision{
        None=>{
            req(d.home==p.before,Error::UnknownHome)?;
            Ok(Recovery{kind:RecoveryKind::Old,exact:p.before})
        }
        Some(token)=>{
            req(token==p.decision(),Error::MissingProof)?;
            let exact=p.verify_intent(&d.log)?;
            req(exact_sectors(&d.home,&p.before,&exact),Error::UnknownHome)?;
            Ok(Recovery{kind:if d.home==exact{RecoveryKind::Already}else{RecoveryKind::Redo},exact})
        }
    }
}

/// Enumerate independent stable sector subsets of one submitted page.
pub fn mix(old:&Group,new:&Group,mask:u8)->Group{
    let mut x=*old;
    for s in 0..PAGE/SECTOR {
        if mask&(1<<s)!=0 {let r=s*SECTOR..(s+1)*SECTOR;x[r.clone()].copy_from_slice(&new[r]);}
    }x
}

#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub enum Phase{Prepared,IntentStable,DecisionStable,HomeStable,Acked,Poisoned}
#[derive(Clone,Copy)]
pub struct Checked{pub completion:bool,pub fence:bool,pub errseq:bool}
impl Checked{pub fn good(self)->bool{self.completion&&self.fence&&self.errseq}}
pub struct Runtime{state:Phase}
impl Runtime{
    pub fn new(p:&Plan,actual:&Group,data_already_durable:bool)->Result<Self>{
        req(data_already_durable&&actual==p.before(),Error::MissingProof)?;
        Ok(Self{state:Phase::Prepared})
    }
    pub const fn phase(&self)->Phase{self.state}
    pub fn may_write_home(&self)->bool{self.state==Phase::DecisionStable}
    pub fn observe(&mut self,p:&Plan,d:&Durable,checked:Checked)->Result<()>{
        if self.state==Phase::Acked||self.state==Phase::Poisoned{return Err(Error::Order);}
        let next=if checked.good()&&p.verify_intent(&d.log).is_ok(){
            match self.state{
                Phase::Prepared if d.decision.is_none()&&d.home==p.before=>Some(Phase::IntentStable),
                Phase::IntentStable if d.decision==Some(p.decision())&&d.home==p.before=>Some(Phase::DecisionStable),
                Phase::DecisionStable if d.decision==Some(p.decision())&&d.home==p.after=>Some(Phase::HomeStable),
                _=>None,
            }
        }else{None};
        if let Some(state)=next{self.state=state;Ok(())}else{self.state=Phase::Poisoned;Err(Error::Order)}
    }
    pub fn acknowledge(&mut self)->bool{
        if self.state==Phase::HomeStable{self.state=Phase::Acked;true}
        else {if self.state!=Phase::Acked{self.state=Phase::Poisoned;}false}
    }
}

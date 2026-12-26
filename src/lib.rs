//! Bounded synthetic protocol model, not an NTFS driver or disk tool.
//! No device paths, file I/O, or real filesystem access. Block numbers are
//! model addresses. Production implementation requires caller-owned kernel
//! workspaces and independent NTFS metadata/mapping admission.
#![no_std]
#![forbid(unsafe_code)]
extern crate alloc;
#[cfg(test)]
extern crate std;
use alloc::{collections::{BTreeMap, BTreeSet}, vec::Vec};

pub const B: usize = 4096;
const CRC_AT: usize = B - 4;
pub const MAX_GROUP: usize = 8;
pub const MAX_SLOTS: usize = 64;
pub const MAX_IMAGES: usize = 32;
const HM: &[u8; 8] = b"RNTFGH03";
const DM: &[u8; 8] = b"RNTFGD03";
const GM: &[u8; 8] = b"RNTFGM03";
pub type Block = [u8; B];
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Error { Invalid, Corrupt, Full, Io, Latched, Overflow }
pub type Res<T> = Result<T, Error>;
pub trait Io {
    fn read(&mut self, block: u64) -> Res<Block>;
    fn write(&mut self, block: u64, data: &Block) -> Res<()>;
    fn flush(&mut self) -> Res<()>;
}
fn crc32c(buf: &[u8]) -> u32 {
    let mut c = !0u32;
    for &b in buf { c ^= b as u32; for _ in 0..8 { c = (c>>1) ^ (0x82f63b78 & 0u32.wrapping_sub(c&1)); } }
    !c
}
fn u32at(b: &Block, at: usize) -> u32 { u32::from_le_bytes(b[at..at+4].try_into().unwrap()) }
fn u64at(b: &Block, at: usize) -> u64 { u64::from_le_bytes(b[at..at+8].try_into().unwrap()) }
fn p32(b: &mut Block, at: usize, v: u32) {b[at..at+4].copy_from_slice(&v.to_le_bytes());}
fn p64(b: &mut Block, at: usize, v: u64) {b[at..at+8].copy_from_slice(&v.to_le_bytes());}
fn seal(b: &mut Block) {let c=crc32c(&b[..CRC_AT]);p32(b,CRC_AT,c);}
fn valid(b: &Block, magic: &[u8;8]) -> bool {&b[..8]==magic && u32at(b,CRC_AT)==crc32c(&b[..CRC_AT])}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Layout { id: u64, slots: usize, images: usize, total: u64 }
impl Layout {
    pub fn new(id:u64, slots:usize, images:usize, total:u64)->Res<Self>{
        let l=Self{id,slots,images,total};
        if id==0 || slots<2 || slots>MAX_SLOTS || images==0 || images>MAX_IMAGES || l.home_base()? >= total {return Err(Error::Invalid);}
        Ok(l)
    }
    pub fn home_base(self)->Res<u64>{Ok(2+(self.slots as u64).checked_mul(self.images as u64+2).ok_or(Error::Overflow)?)}
    fn desc(self,seq:u64)->Res<u64>{ if seq==0{return Err(Error::Invalid);} Ok(2+((seq-1)%(self.slots as u64))*(self.images as u64+2)) }
    fn marker(self,seq:u64)->Res<u64>{ Ok(self.desc(seq)?+1+self.images as u64) }
    fn is_home(self,p:u64)->bool{p>=self.home_base().unwrap_or(u64::MAX)&&p<self.total}
    fn prefix(self,magic:&[u8;8])->Block{let mut b=[0;B];b[..8].copy_from_slice(magic);p64(&mut b,8,self.id);p32(&mut b,16,self.slots as u32);p32(&mut b,20,self.images as u32);p64(&mut b,24,self.total);b}
    fn identity(self,b:&Block)->Res<()>{if u64at(b,8)!=self.id||u32at(b,16) as usize!=self.slots||u32at(b,20) as usize!=self.images||u64at(b,24)!=self.total {Err(Error::Corrupt)}else{Ok(())}}
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct Tail {generation:u64,retired:u64}
impl Tail {
    fn encode(self,l:Layout)->Block{let mut b=l.prefix(HM);p64(&mut b,32,self.generation);p64(&mut b,40,self.retired);seal(&mut b);b}
    fn decode(b:&Block,l:Layout)->Res<Option<Self>>{if !valid(b,HM){return Ok(None);}l.identity(b)?;let t=Self{generation:u64at(b,32),retired:u64at(b,40)};if t.generation==0 {return Err(Error::Corrupt);}t.retired.checked_add(l.slots as u64).ok_or(Error::Overflow)?;Ok(Some(t))}
}
#[derive(Clone, Debug)]
pub struct FileMap {pub owner:u64,pub generation:u64,pub len:u64,pub blocks:Vec<u64>}
#[derive(Clone, Debug)]
pub struct Mapper { layout:Layout, files:BTreeMap<u64,FileMap> }
impl Mapper {
    pub fn new(l:Layout,files:Vec<FileMap>)->Res<Self>{
        let mut m=BTreeMap::new();let mut unique=BTreeSet::new();
        for f in files{
            let needed=f.len.checked_add(B as u64-1).ok_or(Error::Overflow)?/(B as u64);
            if f.owner==0||f.generation==0||f.len==0||needed!=f.blocks.len() as u64||m.contains_key(&f.owner){return Err(Error::Invalid);}
            for &p in &f.blocks{if !l.is_home(p)||!unique.insert(p){return Err(Error::Invalid);}}
            m.insert(f.owner,f);
        }
        if m.is_empty(){return Err(Error::Invalid);}Ok(Self{layout:l,files:m})
    }
    fn plan(&self,l:Layout,owner:u64,generation:u64,off:u64,len:u64)->Res<Vec<u64>>{
        let f=self.files.get(&owner).ok_or(Error::Invalid)?;if f.generation!=generation||len==0{return Err(Error::Invalid);}
        let end=off.checked_add(len).ok_or(Error::Overflow)?;if end>f.len{return Err(Error::Invalid);}
        let first=off/(B as u64);let last=end.checked_add(B as u64-1).ok_or(Error::Overflow)?/(B as u64);
        let count=last.checked_sub(first).ok_or(Error::Invalid)?;if count==0||count>l.images as u64{return Err(Error::Invalid);}
        let p=f.blocks.get(usize::try_from(first).map_err(|_|Error::Overflow)?..usize::try_from(last).map_err(|_|Error::Overflow)?).ok_or(Error::Invalid)?;
        if p.iter().any(|&a|!l.is_home(a)){return Err(Error::Invalid);}Ok(p.to_vec())
    }
    pub fn physical(&self,owner:u64,logical:usize)->Res<u64>{self.files.get(&owner).and_then(|f|f.blocks.get(logical)).copied().ok_or(Error::Invalid)}
}
#[derive(Clone, Debug)]
pub struct Request {pub owner:u64,pub generation:u64,pub offset:u64,pub bytes:Vec<u8>}
#[derive(Clone, Debug, Eq, PartialEq)]
struct Record {seq:u64,first:u64,index:usize,count:usize,owner:u64,generation:u64,offset:u64,len:u64,plan:Vec<u64>,images:Vec<Block>}
impl Record {
    fn encode(&self,l:Layout)->Res<Block>{
        if self.plan.is_empty()||self.plan.len()>l.images||self.plan.len()!=self.images.len()||self.index>=self.count||self.count>MAX_GROUP|| self.seq!=self.first.checked_add(self.index as u64).ok_or(Error::Overflow)?{return Err(Error::Invalid);}
        let mut b=l.prefix(DM);p64(&mut b,32,self.seq);p64(&mut b,40,self.first);p32(&mut b,48,self.index as u32);p32(&mut b,52,self.count as u32);p64(&mut b,56,self.owner);p64(&mut b,64,self.generation);p64(&mut b,72,self.offset);p64(&mut b,80,self.len);p32(&mut b,88,self.plan.len() as u32);
        for(i,(&p,data))in self.plan.iter().zip(&self.images).enumerate(){let at=96+16*i;p64(&mut b,at,p);p32(&mut b,at+8,crc32c(data));}seal(&mut b);Ok(b)
    }
    fn decode(io:&mut impl Io,l:Layout,m:&Mapper,first:u64,index:usize,count:usize,hash:u32)->Res<Self>{
        let seq=first.checked_add(index as u64).ok_or(Error::Overflow)?;let at=l.desc(seq)?;let b=io.read(at)?;
        if !valid(&b,DM)||u32at(&b,CRC_AT)!=hash {return Err(Error::Corrupt);}l.identity(&b)?;
        if u64at(&b,32)!=seq||u64at(&b,40)!=first||u32at(&b,48) as usize!=index||u32at(&b,52) as usize!=count{return Err(Error::Corrupt);}
        let owner=u64at(&b,56);let generation=u64at(&b,64);let offset=u64at(&b,72);let len=u64at(&b,80);let n=u32at(&b,88) as usize;
        let plan=m.plan(l,owner,generation,offset,len).map_err(|_|Error::Corrupt)?;if n!=plan.len(){return Err(Error::Corrupt);}
        let mut images=Vec::with_capacity(n);
        for(i,&p)in plan.iter().enumerate(){let a=96+16*i;if u64at(&b,a)!=p{return Err(Error::Corrupt);}let data=io.read(at+1+i as u64)?;if crc32c(&data)!=u32at(&b,a+8){return Err(Error::Corrupt);}images.push(data);}
        let r=Self{seq,first,index,count,owner,generation,offset,len,plan,images};if r.encode(l)?!=b{return Err(Error::Corrupt);}Ok(r)
    }
}
#[derive(Clone, Debug, Eq, PartialEq)]
struct Group {first:u64,records:Vec<Record>,hashes:Vec<u32>}
impl Group {
    fn end(&self)->Res<u64>{self.first.checked_add((self.records.len() as u64).checked_sub(1).ok_or(Error::Invalid)?).ok_or(Error::Overflow)}
    fn marker(&self,l:Layout)->Res<Block>{let n=self.records.len();if n==0||n>MAX_GROUP||n!=self.hashes.len()||self.first==0{return Err(Error::Invalid);}let mut b=l.prefix(GM);p64(&mut b,32,self.first);p32(&mut b,40,n as u32);for(i,&h) in self.hashes.iter().enumerate(){p32(&mut b,48+i*4,h);}seal(&mut b);Ok(b)}
    fn marker_info(b:&Block,l:Layout)->Res<Option<(u64,Vec<u32>)>>{
        if !valid(b,GM){return Ok(None);}l.identity(b)?;let first=u64at(b,32);let n=u32at(b,40) as usize;
        if first==0||n==0||n>MAX_GROUP||n>l.slots{return Err(Error::Corrupt);}first.checked_add(n as u64-1).ok_or(Error::Overflow)?;
        let hashes=(0..n).map(|i|u32at(b,48+i*4)).collect();
        // Reserved bytes must stay canonical, avoid silently accepting newer formats.
        if b[44..48].iter().chain(b[48+n*4..CRC_AT].iter()).any(|&v|v!=0){return Err(Error::Corrupt);}Ok(Some((first,hashes)))
    }
}
#[derive(Debug)]
pub struct State {layout:Layout,mapper:Mapper,tail:Tail,tail_slot:u64,pending:Vec<Group>,poisoned:bool,inflight:bool,applied:bool}
#[derive(Clone,Debug)]
pub struct Snapshot {tail:Tail,slot:u64,groups:Vec<Group>}
#[derive(Debug)]
pub struct Applied(Snapshot);
impl State {
    pub fn format(io:&mut impl Io,l:Layout,m:Mapper)->Res<Self>{
        if m.layout!=l{return Err(Error::Invalid);}
        for p in 0..l.home_base()?{if io.read(p)?.iter().any(|&x|x!=0){return Err(Error::Invalid);}}
        io.write(0,&Tail{generation:1,retired:0}.encode(l))?;io.flush()?;
        io.write(1,&Tail{generation:2,retired:0}.encode(l))?;io.flush()?;Self::open(io,l,m)
    }
    pub fn open(io:&mut impl Io,l:Layout,m:Mapper)->Res<Self>{
        if m.layout!=l{return Err(Error::Invalid);}
        let a=Tail::decode(&io.read(0)?,l)?;let b=Tail::decode(&io.read(1)?,l)?;
        let (tail,tail_slot)=match(a,b){
            (None,None)=>return Err(Error::Corrupt),(Some(t),None)=>(t,0),(None,Some(t))=>(t,1),
            (Some(a),Some(b))=>{let(old,new,ix)=if a.generation<b.generation{(a,b,1)}else{(b,a,0)};if old.generation.checked_add(1)!=Some(new.generation)||old.retired>new.retired||new.retired-old.retired>l.slots as u64{return Err(Error::Corrupt);}(new,ix)}
        };
        let limit=tail.retired.checked_add(l.slots as u64).ok_or(Error::Overflow)?;
        let mut markers=BTreeMap::new();
        for i in 1..=l.slots as u64 {
            let slot=l.marker(i)?;let b=io.read(slot)?;
            if let Some((first,h))=Group::marker_info(&b,l)?{
                if l.marker(first)?!=slot{return Err(Error::Corrupt);}
                if first<=tail.retired{if first.checked_add(h.len() as u64-1).ok_or(Error::Overflow)?>tail.retired{return Err(Error::Corrupt);}continue;}
                if first>limit||first.checked_add(h.len() as u64-1).ok_or(Error::Overflow)?>limit||markers.insert(first,h).is_some(){return Err(Error::Corrupt);}
            }
        }
        let mut next=tail.retired.checked_add(1).ok_or(Error::Overflow)?;let mut pending=Vec::new();
        // Validate ALL committed members and all later markers before offering
        // any checkpoint/replay I/O. Gap/overlap cannot be mistaken for empty.
        for(first,hashes)in markers{
            if first!=next{return Err(Error::Corrupt);}let count=hashes.len();let mut records=Vec::with_capacity(count);
            for(i,&h)in hashes.iter().enumerate(){records.push(Record::decode(io,l,&m,first,i,count,h)?);}
            let g=Group{first,records,hashes};next=g.end()?.checked_add(1).ok_or(Error::Overflow)?;pending.push(g);
        }
        tail.generation.checked_add(pending.iter().map(|g|g.records.len() as u64).sum::<u64>()).ok_or(Error::Overflow)?;
        Ok(Self{layout:l,mapper:m,tail,tail_slot,pending,poisoned:false,inflight:false,applied:false})
    }
    pub fn retired(&self)->u64{self.tail.retired}
    pub fn pending_records(&self)->usize{self.pending.iter().map(|g|g.records.len()).sum()}
    pub fn pending_groups(&self)->usize{self.pending.len()}
    pub fn committed(&self)->u64{self.tail.retired+self.pending_records() as u64}
    pub fn poisoned(&self)->bool{self.poisoned}
    fn block_visible(&self,io:&mut impl Io,p:u64)->Res<Block>{for g in self.pending.iter().rev(){for r in g.records.iter().rev(){if let Some(i)=r.plan.iter().position(|&x|x==p){return Ok(r.images[i]);}}}io.read(p)}
    pub fn read_block(&self,io:&mut impl Io,owner:u64,logical:usize)->Res<Block>{if self.poisoned{return Err(Error::Latched);}self.block_visible(io,self.mapper.physical(owner,logical)?)}
    pub fn append_group(&mut self,io:&mut impl Io,requests:&[Request])->Res<(u64,u64)>{
        if self.poisoned{return Err(Error::Latched);}let n=requests.len();if n==0||n>MAX_GROUP||n>self.layout.slots{return Err(Error::Invalid);}
        if n>self.layout.slots-self.pending_records(){return Err(Error::Full);}
        self.tail.generation.checked_add((self.pending_records()+n) as u64).ok_or(Error::Overflow)?;
        let first=self.committed().checked_add(1).ok_or(Error::Overflow)?;let last=first.checked_add(n as u64-1).ok_or(Error::Overflow)?;
        if last.checked_add(self.layout.slots as u64).is_none(){return Err(Error::Overflow);}
        let mut records:Vec<Record>=Vec::with_capacity(n);let mut descs=Vec::with_capacity(n);let mut hashes=Vec::with_capacity(n);
        // Prepare in arrival order. Earlier provisional group postimages win
        // over prior committed overlay; thus overlapping partial RMW is exact.
        for(i,q)in requests.iter().enumerate(){
            let len=u64::try_from(q.bytes.len()).map_err(|_|Error::Overflow)?;let plan=self.mapper.plan(self.layout,q.owner,q.generation,q.offset,len)?;
            let mut images=Vec::with_capacity(plan.len());let offset=(q.offset % B as u64) as usize;
            for &p in &plan {
                let prev=records.iter().rev().find_map(|r|r.plan.iter().position(|&v|v==p).map(|ix|r.images[ix]));
                let data=match prev{Some(v)=>v,None=>self.block_visible(io,p)?};images.push(data);
            }
            for(j,&v)in q.bytes.iter().enumerate(){let at=offset+j;images[at/B][at%B]=v;}
            let r=Record{seq:first+i as u64,first,index:i,count:n,owner:q.owner,generation:q.generation,offset:q.offset,len,plan,images};let b=r.encode(self.layout)?;hashes.push(u32at(&b,CRC_AT));descs.push(b);records.push(r);
        }
        let g=Group{first,records,hashes};let marker=g.marker(self.layout)?;
        let attempt=(||->Res<()>{for(r,d)in g.records.iter().zip(&descs){let at=self.layout.desc(r.seq)?;io.write(at,d)?;for(i,b)in r.images.iter().enumerate(){io.write(at+1+i as u64,b)?;}}io.flush()?;io.write(self.layout.marker(first)?,&marker)?;io.flush()})();
        if let Err(e)=attempt{self.poisoned=true;return Err(e);}
        self.pending.push(g);Ok((first,last))
    }
    pub fn capture(&mut self,groups:usize)->Res<Snapshot>{
        if self.poisoned{return Err(Error::Latched);}if self.inflight||groups==0||groups>self.pending.len(){return Err(Error::Invalid);}
        let s=Snapshot{tail:self.tail,slot:self.tail_slot,groups:self.pending[..groups].to_vec()};self.inflight=true;self.applied=false;Ok(s)
    }
    fn exact_prefix(&self,s:&Snapshot)->bool{self.inflight&&self.tail==s.tail&&self.tail_slot==s.slot&&self.pending.get(..s.groups.len())==Some(&s.groups[..])&&!s.groups.is_empty()}
    pub fn apply(&mut self,io:&mut impl Io,s:Snapshot)->Res<Applied>{self.apply_with_hook(io,s,|_,_,_|Ok(()))}
    /// Interleave serialized suffix append at each unlocked checkpoint I/O
    /// boundary. No alias to mutable live records or cache retained in snapshot.
    pub fn apply_with_hook<D:Io,F:FnMut(usize,&mut Self,&mut D)->Res<()>>(&mut self,io:&mut D,s:Snapshot,mut hook:F)->Res<Applied>{
        if self.poisoned {return Err(Error::Latched);}if self.applied||!self.exact_prefix(&s){return Err(Error::Invalid);}
        let mut latest=BTreeMap::new();for g in &s.groups{for r in &g.records{for(&p,b)in r.plan.iter().zip(&r.images){latest.insert(p,b);}}}
        let attempt=(||->Res<()>{for(i,(p,b))in latest.iter().enumerate(){hook(i,self,io)?;if self.poisoned{return Err(Error::Latched);}io.write(*p,b)?;}hook(latest.len(),self,io)?;if self.poisoned{return Err(Error::Latched);}io.flush()?;hook(latest.len()+1,self,io)?;if self.poisoned{return Err(Error::Latched);}Ok(())})();
        if let Err(e)=attempt{self.poisoned=true;return Err(e);}self.applied=true;Ok(Applied(s))
    }
    /// Retirement only accepts the applied token for the exact whole group
    /// prefix at current tail. Never expose a suffix whose first marker is gone.
    pub fn retire(&mut self,io:&mut impl Io,applied:Applied)->Res<u64>{
        if self.poisoned{return Err(Error::Latched);}let s=applied.0;if !self.applied||!self.exact_prefix(&s){return Err(Error::Invalid);}
        let retired=s.groups.last().ok_or(Error::Invalid)?.end()?;let gen=self.tail.generation.checked_add(1).ok_or(Error::Overflow)?;let t=Tail{generation:gen,retired};let slot=1-self.tail_slot;
        let attempt=(||->Res<()>{io.write(slot,&t.encode(self.layout))?;io.flush()})();if let Err(e)=attempt{self.poisoned=true;return Err(e);}
        self.pending.drain(..s.groups.len());self.tail=t;self.tail_slot=slot;self.inflight=false;self.applied=false;Ok(retired)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{println, vec};
    #[derive(Clone,Copy,Debug)]
    enum Cut {Before,VolatileAfter,DurableAfter,Torn}
    #[derive(Clone)]
    struct Sim {durable:BTreeMap<u64,Block>, dirty:BTreeMap<u64,Block>, eager:bool, step:usize, writes:usize, flushes:usize, fault:Option<(usize,Cut)>,read_fail:Option<u64>}
    impl Sim {
        fn new(eager:bool)->Self{Self{durable:BTreeMap::new(),dirty:BTreeMap::new(),eager,step:0,writes:0,flushes:0,fault:None,read_fail:None}}
        fn next(&mut self)->Option<Cut>{self.step+=1;match self.fault{Some((n,c))if n==self.step=>Some(c),_=>None}}
        fn before(&self,p:u64)->Block{self.durable.get(&p).copied().unwrap_or([0;B])}
        fn torn(&mut self,p:u64,b:&Block){let mut old=self.before(p);old[..B/2].copy_from_slice(&b[..B/2]);self.durable.insert(p,old);}
        fn arm(&mut self,n:usize,c:Cut){self.step=0;self.fault=Some((n,c));}
        fn crash(mut self)->Self{self.dirty.clear();self.step=0;self.fault=None;self.read_fail=None;self}
        fn persist(&mut self){let dirty=std::mem::take(&mut self.dirty);self.durable.extend(dirty);}
    }
    impl Io for Sim {
        fn read(&mut self,p:u64)->Res<Block>{if self.read_fail==Some(p){return Err(Error::Io);}Ok(self.dirty.get(&p).copied().unwrap_or_else(||self.before(p)))}
        fn write(&mut self,p:u64,b:&Block)->Res<()>{self.writes+=1;match self.next(){
            Some(Cut::Before)=>Err(Error::Io),
            Some(Cut::Torn)=>{self.torn(p,b);Err(Error::Io)},
            Some(Cut::DurableAfter)=>{self.durable.insert(p,*b);Err(Error::Io)},
            Some(Cut::VolatileAfter)=>{self.dirty.insert(p,*b);Err(Error::Io)},
            None=>{if self.eager{self.durable.insert(p,*b);}else{self.dirty.insert(p,*b);}Ok(())}
        }}
        fn flush(&mut self)->Res<()>{self.flushes+=1;match self.next(){
            Some(Cut::Before)=>Err(Error::Io),
            Some(Cut::Torn)=>{let mut all=std::mem::take(&mut self.dirty).into_iter();if let Some((p,b))=all.next(){self.torn(p,&b);}for(p,b)in all.take(2){self.durable.insert(p,b);}Err(Error::Io)},
            Some(Cut::VolatileAfter)=>{self.persist();Err(Error::Io)},
            Some(Cut::DurableAfter)=>{self.persist();Err(Error::Io)},
            None=>{self.persist();Ok(())}
        }}
    }
    type Oracle=BTreeMap<u64,Vec<u8>>;
    fn fixture(eager:bool)->(Layout,Mapper,Sim,State,Oracle){
        let l=Layout::new(0x1234,8,4,256).unwrap();let base=l.home_base().unwrap();
        let m=Mapper::new(l,vec![FileMap{owner:1,generation:11,len:(3*B) as u64,blocks:vec![base+1,base+5,base+2]},FileMap{owner:2,generation:22,len:(2*B) as u64,blocks:vec![base+3,base+7]}]).unwrap();
        let mut io=Sim::new(eager);let mut oracle=Oracle::new();
        for(&owner,f)in &m.files{let mut bytes=Vec::new();for(i,&p)in f.blocks.iter().enumerate(){let b=[owner as u8*10+i as u8;B];io.durable.insert(p,b);bytes.extend(b);}oracle.insert(owner,bytes);}
        let s=State::format(&mut io,l,m.clone()).unwrap();(l,m,io,s,oracle)
    }
    fn q(owner:u64,off:usize,len:usize,v:u8)->Request{Request{owner,generation:owner*11,offset:off as u64,bytes:vec![v;len]}}
    fn oracle_apply(o:&mut Oracle,qs:&[Request]){for q in qs{let b=o.get_mut(&q.owner).unwrap();let a=q.offset as usize;b[a..a+q.bytes.len()].copy_from_slice(&q.bytes);}}
    fn check_visible(s:&State,io:&mut Sim,o:&Oracle){for(&owner,f)in &s.mapper.files{for i in 0..f.blocks.len(){assert_eq!(s.read_block(io,owner,i).unwrap(),o[&owner][i*B..(i+1)*B]);}}}
    fn check_home(m:&Mapper,io:&Sim,o:&Oracle){for(&owner,f)in &m.files{for(i,&p)in f.blocks.iter().enumerate(){assert_eq!(io.before(p),o[&owner][i*B..(i+1)*B]);}}}
    fn settle(s:&mut State,io:&mut Sim){if s.pending_groups()>0{let snap=s.capture(s.pending_groups()).unwrap();let a=s.apply(io,snap).unwrap();s.retire(io,a).unwrap();}}
    fn prefix()->Vec<Request>{vec![q(1,9,B+23,31),q(2,B+5,30,44)]}
    fn epoch()->Vec<Request>{vec![q(1,B-11,41,81),q(1,B+7,53,92),q(2,17,B+9,103)]}
    #[test]
    fn multi_owner_and_overlapping_partial_rmw_one_epoch(){
        let(l,m,mut io,mut s,mut old)=fixture(false);let a=prefix();let b=epoch();
        assert_eq!(s.append_group(&mut io,&a),Ok((1,2)));oracle_apply(&mut old,&a);check_visible(&s,&mut io,&old);
        assert_eq!(s.append_group(&mut io,&b),Ok((3,5)));oracle_apply(&mut old,&b);check_visible(&s,&mut io,&old);
        // Exactly two durable certificates, only first slots 1 and 3.
        for n in 1..=5{assert_eq!(valid(&io.before(l.marker(n).unwrap()),GM),n==1||n==3);}
        let mut io=io.crash();let mut r=State::open(&mut io,l,m.clone()).unwrap();assert_eq!(r.pending_groups(),2);assert_eq!(r.committed(),5);check_visible(&r,&mut io,&old);settle(&mut r,&mut io);check_home(&m,&io,&old);assert_eq!(r.retired(),5);
    }
    #[test]
    fn every_group_append_persistence_cut_keeps_prior_ack_and_whole_new_or_none(){
        let mut cuts=0;let mut ambiguous=0;
        for eager in [false,true] {
            let(l,m,mut base,mut s,mut old)=fixture(eager);let a=prefix();s.append_group(&mut base,&a).unwrap();oracle_apply(&mut old,&a);
            let b=epoch();let mut want=old.clone();oracle_apply(&mut want,&b);
            let mut probe=base.clone();let mut ps=State::open(&mut probe,l,m.clone()).unwrap();probe.step=0;ps.append_group(&mut probe,&b).unwrap();let steps=probe.step;
            for i in 1..=steps {for c in [Cut::Before,Cut::VolatileAfter,Cut::DurableAfter,Cut::Torn]{
                let mut io=base.clone();let mut t=State::open(&mut io,l,m.clone()).unwrap();io.arm(i,c);assert_eq!(t.append_group(&mut io,&b),Err(Error::Io));assert!(t.poisoned());assert_eq!(t.append_group(&mut io,&b),Err(Error::Latched));
                let mut io=io.crash();let mut r=State::open(&mut io,l,m.clone()).unwrap();let chosen=match r.committed(){2=>&old,5=>{ambiguous+=1;&want},v=>panic!("partial epoch {v} eager={eager} cut={i} {c:?}")};
                check_visible(&r,&mut io,chosen);settle(&mut r,&mut io);check_home(&m,&io,chosen);cuts+=1;
            }}
        }
        assert!(ambiguous>0);println!("{cuts} group append persistence cuts, {ambiguous} complete unacknowledged epoch recoveries; prior ACK always preserved");
    }
    #[test]
    fn immutable_prefix_suffix_interleaves_every_home_boundary(){
        for point in 0..=7 {
            let(l,m,mut io,mut s,mut o)=fixture(false);let a=prefix();let b=epoch();s.append_group(&mut io,&a).unwrap();oracle_apply(&mut o,&a);s.append_group(&mut io,&b).unwrap();oracle_apply(&mut o,&b);
            let p=s.capture(1).unwrap();let suffix=vec![q(1,B+1,B+21,170),q(2,5,17,180)];let expected_count=p.groups.iter().flat_map(|g|g.records.iter()).flat_map(|r|r.plan.iter()).collect::<BTreeSet<_>>().len();
            if point>expected_count+1{continue;}let mut appended=false;
            let applied=s.apply_with_hook(&mut io,p,|i,state,dev|{if i==point{state.append_group(dev,&suffix)?;appended=true;}Ok(())}).unwrap();assert!(appended);oracle_apply(&mut o,&suffix);
            assert_eq!(s.retire(&mut io,applied),Ok(2));assert_eq!(s.pending_records(),5);assert_eq!(s.pending_groups(),2);check_visible(&s,&mut io,&o);
            let mut io=io.crash();let mut r=State::open(&mut io,l,m.clone()).unwrap();assert_eq!(r.retired(),2);assert_eq!(r.committed(),7);check_visible(&r,&mut io,&o);settle(&mut r,&mut io);check_home(&m,&io,&o);
        }
    }
    #[test]
    fn every_checkpoint_cut_retirement_is_whole_group_with_durable_suffix(){
        let mut cuts=0;
        for eager in [false,true]{
            let(l,m,mut base,mut s,mut want)=fixture(eager);s.append_group(&mut base,&prefix()).unwrap();oracle_apply(&mut want,&prefix());s.append_group(&mut base,&epoch()).unwrap();oracle_apply(&mut want,&epoch());
            let suffix=vec![q(2,3,111,200)];s.append_group(&mut base,&suffix).unwrap();oracle_apply(&mut want,&suffix);
            let mut p=base.clone();let mut t=State::open(&mut p,l,m.clone()).unwrap();let snap=t.capture(2).unwrap();p.step=0;let applied=t.apply(&mut p,snap).unwrap();t.retire(&mut p,applied).unwrap();let steps=p.step;
            for i in 1..=steps{for c in [Cut::Before,Cut::VolatileAfter,Cut::DurableAfter,Cut::Torn]{
                let mut io=base.clone();let mut s=State::open(&mut io,l,m.clone()).unwrap();let snap=s.capture(2).unwrap();io.arm(i,c);
                let result=match s.apply(&mut io,snap){Ok(a)=>s.retire(&mut io,a).map(|_|()),Err(e)=>Err(e)};assert_eq!(result,Err(Error::Io));assert!(s.poisoned());assert_eq!(s.append_group(&mut io,&suffix),Err(Error::Latched));
                let mut io=io.crash();let mut r=State::open(&mut io,l,m.clone()).unwrap();assert!(matches!(r.retired(),0|5));assert_eq!(r.committed(),6);check_visible(&r,&mut io,&want);settle(&mut r,&mut io);check_home(&m,&io,&want);cuts+=1;
            }}
        }println!("{cuts} checkpoint home/flush/alternate-tail cuts with durable suffix: never partial group retirement");
    }
    #[test]
    fn ring_wrap_stale_nonfirst_marker_and_capacity_backpressure(){
        let(l,m,mut io,mut s,mut o)=fixture(false);let a=vec![q(1,0,B,1),q(1,B,7,2),q(2,0,B,3)];let b=vec![q(2,3,8,4),q(1,1,B,5),q(1,2*B,B,6)];
        s.append_group(&mut io,&a).unwrap();oracle_apply(&mut o,&a);s.append_group(&mut io,&b).unwrap();oracle_apply(&mut o,&b);
        let c=vec![q(1,0,B,7),q(2,0,B,8),q(1,9,23,9),q(2,B+9,10,10)];let steps=io.step;assert_eq!(s.append_group(&mut io,&c),Err(Error::Full));assert_eq!(steps,io.step);
        let snap=s.capture(1).unwrap();let a=s.apply(&mut io,snap).unwrap();assert_eq!(s.retire(&mut io,a),Ok(3));assert_eq!(s.append_group(&mut io,&c),Ok((7,10)));oracle_apply(&mut o,&c);
        // Sequence 1's old group marker is still present in physical slot
        // sequence 9 (non-first member); old absolute seq must be ignored.
        assert_eq!(l.marker(1).unwrap(),l.marker(9).unwrap());let mk=io.before(l.marker(9).unwrap());assert_eq!(u64at(&mk,32),1);assert!(valid(&mk,GM));
        let mut io=io.crash();let mut r=State::open(&mut io,l,m.clone()).unwrap();assert_eq!(r.retired(),3);assert_eq!(r.committed(),10);assert_eq!(r.pending_groups(),2);check_visible(&r,&mut io,&o);settle(&mut r,&mut io);check_home(&m,&io,&o);
    }
    #[test]
    fn reject_gap_overlap_partial_tail_corruption_and_read_eio_before_replay(){
        let(l,m,mut io,mut s,_)=fixture(false);s.append_group(&mut io,&prefix()).unwrap();s.append_group(&mut io,&epoch()).unwrap();
        // Later valid certificate must not permit recovery to skip missing earlier certificate.
        let mut gap=io.clone().crash();gap.durable.insert(l.marker(1).unwrap(),[0;B]);assert!(matches!(State::open(&mut gap,l,m.clone()),Err(Error::Corrupt)));
        // Forged overlapping marker with internally valid CRC and identity.
        let mut overlap=io.clone().crash();let mut b=overlap.before(l.marker(1).unwrap());p64(&mut b,32,2);seal(&mut b);overlap.durable.insert(l.marker(2).unwrap(),b);assert!(matches!(State::open(&mut overlap,l,m.clone()),Err(Error::Corrupt)));
        // Tail advanced to a point INSIDE an existing group is not legal.
        let mut partial=io.clone().crash();partial.durable.insert(0,Tail{generation:3,retired:1}.encode(l));assert!(matches!(State::open(&mut partial,l,m.clone()),Err(Error::Corrupt)));
        let mut leap=io.clone().crash();leap.durable.insert(0,Tail{generation:3,retired:l.slots as u64+1}.encode(l));assert!(matches!(State::open(&mut leap,l,m.clone()),Err(Error::Corrupt)));
        // Valid marker and damaged data cannot be silently discarded.
        let mut broken=io.clone().crash();let p=l.desc(4).unwrap()+1;let mut data=broken.before(p);data[0]^=1;broken.durable.insert(p,data);assert!(matches!(State::open(&mut broken,l,m.clone()),Err(Error::Corrupt)));
        // Re-seal descriptor and group marker around another valid-looking
        // physical block; independent owner/range plan must still reject it.
        let mut forged=io.clone().crash();let p=l.desc(4).unwrap();let mut d=forged.before(p);p64(&mut d,96,l.home_base().unwrap()+15);seal(&mut d);forged.durable.insert(p,d);let p=l.marker(3).unwrap();let mut mk=forged.before(p);p32(&mut mk,48+4,u32at(&d,CRC_AT));seal(&mut mk);forged.durable.insert(p,mk);assert!(matches!(State::open(&mut forged,l,m.clone()),Err(Error::Corrupt)));
        let mut fail=io.crash();fail.read_fail=Some(l.marker(1).unwrap());assert!(matches!(State::open(&mut fail,l,m),Err(Error::Io)));
    }
    #[test]
    fn malformed_admission_overflow_and_cross_owner_alias_no_persistent_io(){
        let(l,m,mut io,mut s,_)=fixture(false);let step=io.step;
        assert_eq!(s.append_group(&mut io,&[]),Err(Error::Invalid));assert_eq!(s.append_group(&mut io,&[q(1,0,0,3)]),Err(Error::Invalid));
        let mut wrong=q(1,0,1,1);wrong.generation=99;assert_eq!(s.append_group(&mut io,&[wrong]),Err(Error::Invalid));
        let mut wrong=q(1,0,1,1);wrong.offset=u64::MAX;assert_eq!(s.append_group(&mut io,&[wrong]),Err(Error::Overflow));assert_eq!(s.append_group(&mut io,&[q(2,2*B,1,1)]),Err(Error::Invalid));assert_eq!(io.step,step);
        let p=l.home_base().unwrap();assert!(Mapper::new(l,vec![FileMap{owner:1,generation:11,len:B as u64,blocks:vec![p]},FileMap{owner:2,generation:22,len:B as u64,blocks:vec![p]}]).is_err());
        let mut io=io.crash();io.durable.insert(0,Tail{generation:u64::MAX-1,retired:0}.encode(l));io.durable.insert(1,Tail{generation:u64::MAX,retired:0}.encode(l));let mut t=State::open(&mut io,l,m).unwrap();assert_eq!(t.append_group(&mut io,&[q(1,0,1,1)]),Err(Error::Overflow));assert_eq!(io.step,0);
    }
    #[test]
    fn suffix_append_failure_during_unlocked_checkpoint_never_retires_prefix(){
        let mut cuts=0;let mut ambiguous=0;
        for eager in [false,true] {
            let(l,m,mut base,mut s,mut old)=fixture(eager);let prefix=prefix();let suffix=epoch();s.append_group(&mut base,&prefix).unwrap();oracle_apply(&mut old,&prefix);let mut want=old.clone();oracle_apply(&mut want,&suffix);
            let mut probe=base.clone();let mut r=State::open(&mut probe,l,m.clone()).unwrap();probe.step=0;r.append_group(&mut probe,&suffix).unwrap();let steps=probe.step;
            // Prefix has three distinct physical targets; 0=before any home,
            // 1=after first home write, 4=after the durable home flush.
            for point in [0,1,4]{for at in 1..=steps{for c in [Cut::Before,Cut::VolatileAfter,Cut::DurableAfter,Cut::Torn]{
                let mut io=base.clone();let mut t=State::open(&mut io,l,m.clone()).unwrap();let snap=t.capture(1).unwrap();let mut hit=false;
                let res=t.apply_with_hook(&mut io,snap,|i,state,dev|{if i==point{hit=true;dev.arm(at,c);state.append_group(dev,&suffix)?;}Ok(())});assert!(hit);assert!(matches!(res,Err(Error::Io)));assert!(t.poisoned());
                let mut io=io.crash();let mut r=State::open(&mut io,l,m.clone()).unwrap();assert_eq!(r.retired(),0);let chosen=match r.committed(){2=>&old,5=>{ambiguous+=1;&want},v=>panic!("partial interleaved commit {v}")};check_visible(&r,&mut io,chosen);settle(&mut r,&mut io);check_home(&m,&io,chosen);cuts+=1;
            }}}
        }
        assert!(ambiguous>0);println!("{cuts} suffix append cuts interleaving checkpoint before/during/after home flush, {ambiguous} whole unacked new epochs; old tail retained");
    }
    #[test]
    fn every_wrapped_slot_reuse_append_cut_keeps_unretired_group(){
        let mut cuts=0;
        for eager in [false,true]{
            let(l,m,mut base,mut s,mut old)=fixture(eager);let a=vec![q(1,0,B,1),q(1,B,7,2),q(2,0,B,3)];let b=vec![q(2,3,8,4),q(1,1,B,5),q(1,2*B,B,6)];
            s.append_group(&mut base,&a).unwrap();oracle_apply(&mut old,&a);s.append_group(&mut base,&b).unwrap();oracle_apply(&mut old,&b);
            let snap=s.capture(1).unwrap();let ap=s.apply(&mut base,snap).unwrap();s.retire(&mut base,ap).unwrap();assert_eq!(s.retired(),3);
            let c=vec![q(1,0,B,7),q(2,0,B,8),q(1,9,23,9),q(2,B+9,10,10)];let mut want=old.clone();oracle_apply(&mut want,&c);
            let mut p=base.clone();let mut r=State::open(&mut p,l,m.clone()).unwrap();p.step=0;r.append_group(&mut p,&c).unwrap();let steps=p.step;
            for at in 1..=steps{for k in [Cut::Before,Cut::VolatileAfter,Cut::DurableAfter,Cut::Torn]{
                let mut io=base.clone();let mut s=State::open(&mut io,l,m.clone()).unwrap();io.arm(at,k);assert_eq!(s.append_group(&mut io,&c),Err(Error::Io));assert!(s.poisoned());
                let mut io=io.crash();let mut r=State::open(&mut io,l,m.clone()).unwrap();assert_eq!(r.retired(),3);let chosen=match r.committed(){6=>&old,10=>&want,v=>panic!("partial wrap group {v}")};check_visible(&r,&mut io,chosen);settle(&mut r,&mut io);check_home(&m,&io,chosen);cuts+=1;
            }}
        }println!("{cuts} wrapped reuse append cuts with stale non-first certificates, unretired prior epoch preserved");
    }
    #[test]
    fn maximum_group_eight_32_block_members_two_barriers_exact_mapping(){
        let l=Layout::new(0xBEEF,32,32,4096).unwrap();let base=l.home_base().unwrap();let mut io=Sim::new(false);let mut fs=Vec::new();let mut req=Vec::new();let mut o=Oracle::new();
        for owner in 1..=8u64{let blocks=(0..32u64).map(|i|base+i*8+owner-1).collect::<Vec<_>>();for &p in &blocks{io.durable.insert(p,[0x27;B]);}fs.push(FileMap{owner,generation:owner*11,len:(32*B) as u64,blocks});req.push(q(owner,0,32*B,owner as u8+50));o.insert(owner,vec![0x27;32*B]);}
        let m=Mapper::new(l,fs).unwrap();let mut s=State::format(&mut io,l,m.clone()).unwrap();let f=io.flushes;let w=io.writes;assert_eq!(s.append_group(&mut io,&req),Ok((1,8)));assert_eq!(io.flushes-f,2);assert_eq!(io.writes-w,8*(32+1)+1);oracle_apply(&mut o,&req);check_visible(&s,&mut io,&o);
        assert!(valid(&io.before(l.marker(1).unwrap()),GM));for n in 2..=8{assert!(!valid(&io.before(l.marker(n).unwrap()),GM));}
        let mut io=io.crash();let mut r=State::open(&mut io,l,m.clone()).unwrap();assert_eq!(r.pending_groups(),1);assert_eq!(r.pending_records(),8);check_visible(&r,&mut io,&o);settle(&mut r,&mut io);check_home(&m,&io,&o);
        println!("max epoch 8 owners ×32 scattered blocks: 256 complete postimages, 8 exact member descriptors, 1 certificate, two persistence barriers vs sixteen independent; no throughput measurement");
    }
    #[test]
    fn no_partial_applied_token_or_invalid_member_can_publish(){
        let(_,_,mut io,mut s,_)=fixture(false);let begin=io.writes;let mut bad=prefix();bad[1].generation=999;assert_eq!(s.append_group(&mut io,&bad),Err(Error::Invalid));assert_eq!(begin,io.writes);
        assert_eq!(s.append_group(&mut io,&prefix()),Ok((1,2)));let snap=s.capture(1).unwrap();let mut forged=snap.clone();forged.groups[0].records.truncate(1);forged.groups[0].hashes.truncate(1);let before=io.writes;assert_eq!(s.retire(&mut io,Applied(forged)),Err(Error::Invalid));assert_eq!(io.writes,before);assert_eq!(s.retired(),0);
        let duplicate=snap.clone();let applied=s.apply(&mut io,snap).unwrap();let before=io.writes;
        assert!(matches!(s.apply(&mut io,duplicate),Err(Error::Invalid)));assert_eq!(before,io.writes);
        assert_eq!(s.retire(&mut io,applied),Ok(2));
    }
    #[test]
    fn partial_final_block_preserves_nonlogical_slack(){
        let l=Layout::new(77,8,4,256).unwrap();let p=l.home_base().unwrap()+1;let m=Mapper::new(l,vec![FileMap{owner:1,generation:11,len:17,blocks:vec![p]}]).unwrap();let mut io=Sim::new(false);io.durable.insert(p,[0xD5;B]);let mut s=State::format(&mut io,l,m).unwrap();
        assert_eq!(s.append_group(&mut io,&[q(1,14,3,0x33),q(1,15,2,0x44)]),Ok((1,2)));let b=s.read_block(&mut io,1,0).unwrap();assert_eq!(&b[14..17],&[0x33,0x44,0x44]);assert!(b[17..].iter().all(|&x|x==0xD5));settle(&mut s,&mut io);assert_eq!(io.before(p),b);
    }
}

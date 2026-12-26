// SPDX-License-Identifier: GPL-2.0-only
//! Experimental same-anchor packed strict DATA redo epochs. Separate packed
//! binary/format, not native NTFS $LogFile or old fixed-slot redo. C owns all
//! large zero-initialized storage; no allocator/user pointers in kernel Rust.
use super::journal::{self, crc32c, Io};
use super::{u16_at,u32_at,u64_at,Res,EINVAL,EIO,EUCLEAN,OVERFLOW,EOPNOTSUPP};
pub(crate) const BLOCK:usize=journal::BLOCK;
pub(crate) const MAX:usize=journal::MAX_BLOCKS;
pub(crate) const EPOCH_MAX:usize=8;
pub(crate) const DIRECTORY:usize=14;
pub(crate) const POOL:usize=258;
const RECORDS:usize=DIRECTORY*EPOCH_MAX;
const FINAL_MAX:usize=EPOCH_MAX*MAX;
pub(crate) const BYTES:u64=((2+DIRECTORY+POOL)*BLOCK)as u64;
pub(crate) const WORK:usize=MAX*BLOCK;
pub(crate) const CACHE:usize=POOL*BLOCK;
const VERSION:u32=1;
const TAIL_MAGIC:&[u8;8]=b"RNTFPT01";
const CERT_MAGIC:&[u8;8]=b"RNTFPC01";
const HEADER_MAGIC:&[u8;8]=b"RNTFPH01";
const CRC_AT:usize=BLOCK-4;
const BASE:usize=128;
const MEM_BYTES:usize=40;
const ITEM_BYTES:usize=16;
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub(crate) struct Desc {pub base:u64,pub volume_bytes:u64,pub serial:u64,pub number:u64,pub sequence:u16}
impl Desc{
    fn check(&self)->Res<()>{if self.base<16*1024||self.base%BLOCK as u64!=0||self.number<16||self.sequence==0||self.base.checked_add(BYTES).ok_or(OVERFLOW)?>self.volume_bytes{return Err(EINVAL);}Ok(())}
    fn block(&self,i:usize)->Res<u64>{if i>=2+DIRECTORY+POOL{return Err(EIO);}self.base.checked_add((i*BLOCK)as u64).ok_or(OVERFLOW)}
    fn target(&self,off:u64)->Res<()>{let end=off.checked_add(BLOCK as u64).ok_or(OVERFLOW)?;if off<16*1024||off%BLOCK as u64!=0||end>self.volume_bytes||(off<self.base.checked_add(BYTES).ok_or(OVERFLOW)?&&self.base<end){return Err(EUCLEAN);}Ok(())}
    fn directory(&self,seq:u64)->Res<u64>{self.block(2+(seq.checked_sub(1).ok_or(EUCLEAN)?%DIRECTORY as u64)as usize)}
    fn payload(&self,cursor:u64)->Res<u64>{self.block(2+DIRECTORY+(cursor%POOL as u64)as usize)}
}
fn plus(a:u64,b:u64)->Res<u64>{a.checked_add(b).ok_or(OVERFLOW)}
fn put16(b:&mut[u8],p:usize,v:u16)->Res<()>{b.get_mut(p..p+2).ok_or(EINVAL)?.copy_from_slice(&v.to_le_bytes());Ok(())}
fn put32(b:&mut[u8],p:usize,v:u32)->Res<()>{b.get_mut(p..p+4).ok_or(EINVAL)?.copy_from_slice(&v.to_le_bytes());Ok(())}
fn put64(b:&mut[u8],p:usize,v:u64)->Res<()>{b.get_mut(p..p+8).ok_or(EINVAL)?.copy_from_slice(&v.to_le_bytes());Ok(())}
fn zeros(b:&[u8],start:usize,end:usize)->Res<()>{if b.get(start..end).ok_or(EUCLEAN)?.iter().any(|&v|v!=0){Err(EUCLEAN)}else{Ok(())}}
// Real native volume/anchor identity extends the synthetic model identity.
fn common(d:&Desc,b:&mut[u8],magic:&[u8;8])->Res<()>{if b.len()!=BLOCK&&b.len()!=2*BLOCK{return Err(EINVAL);}b.fill(0);b.get_mut(..8).ok_or(EINVAL)?.copy_from_slice(magic);put32(b,8,VERSION)?;put64(b,16,d.base)?;put64(b,24,BYTES)?;put64(b,32,d.volume_bytes)?;put64(b,40,d.serial)?;put64(b,48,d.number)?;put16(b,56,d.sequence)?;put32(b,112,DIRECTORY as u32)?;put32(b,116,POOL as u32)}
fn verify_common(d:&Desc,b:&[u8],magic:&[u8;8])->Res<()>{if (b.len()!=BLOCK&&b.len()!=2*BLOCK)||b.get(..8).ok_or(EUCLEAN)?!=magic||u32_at(b,8)?!=VERSION||u64_at(b,16)?!=d.base||u64_at(b,24)?!=BYTES||u64_at(b,32)?!=d.volume_bytes||u64_at(b,40)?!=d.serial||u64_at(b,48)?!=d.number||u16_at(b,56)?!=d.sequence||u32_at(b,112)?!=DIRECTORY as u32||u32_at(b,116)?!=POOL as u32{return Err(EUCLEAN);}zeros(b,12,16)?;zeros(b,58,64)}
fn seal(b:&mut[u8])->Res<()>{if b.len()!=BLOCK{return Err(EINVAL);}let crc=crc32c(b.get(..CRC_AT).ok_or(EINVAL)?);put32(b,CRC_AT,crc)}
fn sealed(b:&[u8])->Res<bool>{if b.len()!=BLOCK{return Err(EINVAL);}Ok(u32_at(b,CRC_AT)?==crc32c(b.get(..CRC_AT).ok_or(EINVAL)?))}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
struct Tail{generation:u64,epoch:u64,member:u64,payload:u64}
const EMPTY_TAIL:Tail=Tail{generation:0,epoch:0,member:0,payload:0};
impl Tail{
    fn valid(self)->Res<()>{if self.generation==0||self.member<self.epoch||(self.epoch==0&&(self.member!=0||self.payload!=0))||self.payload<plus(self.member,self.epoch).map_err(|_|EUCLEAN)?{return Err(EUCLEAN);}if self.epoch.checked_mul(EPOCH_MAX as u64).is_some_and(|m|self.member>m)||self.member.checked_mul(MAX as u64).and_then(|x|x.checked_add(self.epoch.checked_mul(2)?)).is_some_and(|m|self.payload>m){return Err(EUCLEAN);}Ok(())}
    fn follows(self,old:Self)->Res<()>{if old.generation.checked_add(1)!=Some(self.generation){return Err(EUCLEAN);}let e=self.epoch.checked_sub(old.epoch).ok_or(EUCLEAN)?;let m=self.member.checked_sub(old.member).ok_or(EUCLEAN)?;let p=self.payload.checked_sub(old.payload).ok_or(EUCLEAN)?;if e==0{if old.generation==1&&self.generation==2&&self.epoch==0&&m==0&&p==0{return Ok(());}return Err(EUCLEAN);}if e>DIRECTORY as u64||m<e||m>e*EPOCH_MAX as u64||p<m+e||p>POOL as u64||p>m*MAX as u64+2*e{return Err(EUCLEAN);}Ok(())}
    fn encode(self,d:&Desc,b:&mut[u8])->Res<()>{self.valid()?;common(d,b,TAIL_MAGIC)?;put64(b,64,self.generation)?;put64(b,72,self.epoch)?;put64(b,80,self.member)?;put64(b,88,self.payload)?;seal(b)}
    fn decode(d:&Desc,b:&[u8])->Res<Option<Self>>{if !sealed(b)?{return Ok(None);}verify_common(d,b,TAIL_MAGIC)?;zeros(b,96,112)?;zeros(b,120,CRC_AT)?;let t=Self{generation:u64_at(b,64)?,epoch:u64_at(b,72)?,member:u64_at(b,80)?,payload:u64_at(b,88)?};t.valid()?;Ok(Some(t))}
}
fn header_len(m:usize,d:usize)->Res<usize>{if !(1..=EPOCH_MAX).contains(&m)||d<m||d>m*MAX||d>FINAL_MAX{return Err(EINVAL);}let bytes=BASE.checked_add(m.checked_mul(MEM_BYTES).ok_or(OVERFLOW)?).and_then(|x|x.checked_add(d.checked_mul(ITEM_BYTES)?)).ok_or(OVERFLOW)?;let h=bytes.div_ceil(BLOCK);if !(1..=2).contains(&h){return Err(EINVAL);}Ok(h)}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
struct Cert{epoch:u64,first:u64,start:u64,members:usize,data:usize,headers:usize,total:usize,header_crc:u32}
const EMPTY_CERT:Cert=Cert{epoch:0,first:0,start:0,members:0,data:0,headers:0,total:0,header_crc:0};
impl Cert{
    fn end(self)->Res<u64>{plus(self.start,self.total as u64)}
    fn last(self)->Res<u64>{plus(self.first,self.members.checked_sub(1).ok_or(EUCLEAN)? as u64)}
    fn valid(self)->Res<()>{if self.epoch==0||self.first==0||header_len(self.members,self.data).map_err(|_|EUCLEAN)?!=self.headers||self.headers.checked_add(self.data)!=Some(self.total)||self.total>POOL{return Err(EUCLEAN);}self.end()?;self.last()?;Ok(())}
    fn fields(self,b:&mut[u8])->Res<()>{put64(b,64,self.epoch)?;put64(b,72,self.first)?;put64(b,80,self.start)?;put32(b,88,self.members as u32)?;put32(b,92,self.data as u32)?;put32(b,96,self.headers as u32)?;put32(b,100,self.total as u32)}
    fn from_fields(b:&[u8],crc:u32)->Res<Self>{let c=Self{epoch:u64_at(b,64)?,first:u64_at(b,72)?,start:u64_at(b,80)?,members:u32_at(b,88)? as usize,data:u32_at(b,92)? as usize,headers:u32_at(b,96)? as usize,total:u32_at(b,100)? as usize,header_crc:crc};c.valid()?;Ok(c)}
    fn encode(self,d:&Desc,b:&mut[u8])->Res<()>{self.valid()?;common(d,b,CERT_MAGIC)?;self.fields(b)?;put32(b,104,self.header_crc)?;seal(b)}
    fn decode(d:&Desc,b:&[u8])->Res<Option<Self>>{if !sealed(b)?{return Ok(None);}verify_common(d,b,CERT_MAGIC)?;zeros(b,108,112)?;zeros(b,120,CRC_AT)?;Self::from_fields(b,u32_at(b,104)?).map(Some)}
}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub(crate) struct Record{pub seq:u64,pub owner:u64,pub owner_seq:u16,pub off:u64,pub len:u64,pub count:usize,payload:u64,targets:[u64;MAX],checks:[u32;MAX]}
const EMPTY:Record=Record{seq:0,owner:0,owner_seq:0,off:0,len:0,count:0,payload:0,targets:[0;MAX],checks:[0;MAX]};
impl Record{
    pub(crate) fn plan(&self)->Res<&[u64]>{self.targets.get(..self.count).ok_or(EUCLEAN)}
    fn validate(&self,d:&Desc)->Res<()>{if self.seq==0||self.owner<16||self.owner==d.number||self.owner_seq==0||self.len==0||self.len>WORK as u64||self.count==0||self.count>MAX{return Err(EUCLEAN);}let start=self.off&!(BLOCK as u64-1);let end=plus(plus(self.off,self.len)?,BLOCK as u64-1)?&!(BLOCK as u64-1);if end.checked_sub(start).ok_or(EUCLEAN)?!=self.count as u64*BLOCK as u64{return Err(EUCLEAN);}plus(self.payload,self.count as u64)?;let p=self.plan()?;for(i,&t)in p.iter().enumerate(){d.target(t)?;if p.get(..i).ok_or(EUCLEAN)?.contains(&t){return Err(EUCLEAN);}}Ok(())}
    fn compatible(&self,prior:&[Record])->Res<()>{let start=self.off&!(BLOCK as u64-1);let end=plus(start,(self.count*BLOCK)as u64)?;for p in prior{if p.owner==self.owner{let a=p.off&!(BLOCK as u64-1);let z=plus(a,(p.count*BLOCK)as u64)?;if p.owner_seq!=self.owner_seq||(start<z&&a<end){return Err(EUCLEAN);}}for t in self.plan()?{if p.plan()?.contains(t){return Err(EUCLEAN);}}}Ok(())}
    fn validate_data(&self,b:&[u8])->Res<()>{if b.len()!=self.count*BLOCK{return Err(EINVAL);}for(i,x)in b.chunks_exact(BLOCK).enumerate(){if crc32c(x)!=*self.checks.get(i).ok_or(EUCLEAN)?{return Err(EUCLEAN);}}Ok(())}
    fn validate_cached(&self,cache:&[u8])->Res<()>{for i in 0..self.count{if crc32c(cache_block(cache,plus(self.payload,i as u64)?)?)!=*self.checks.get(i).ok_or(EUCLEAN)?{return Err(EUCLEAN);}}Ok(())}
}
pub(crate) struct EpochMember<'a>{pub owner:u64,pub owner_seq:u16,pub off:u64,pub len:u64,pub plan:&'a[u64],pub new_data:&'a[u8]}
fn cache_at(cursor:u64)->usize{(cursor%POOL as u64)as usize*BLOCK}
fn cache_block(cache:&[u8],cursor:u64)->Res<&[u8]>{if cache.len()!=CACHE{return Err(EINVAL);}let at=cache_at(cursor);cache.get(at..at+BLOCK).ok_or(EUCLEAN)}
fn cache_block_mut(cache:&mut[u8],cursor:u64)->Res<&mut[u8]>{if cache.len()!=CACHE{return Err(EINVAL);}let at=cache_at(cursor);cache.get_mut(at..at+BLOCK).ok_or(EUCLEAN)}
fn encode_header(d:&Desc,c:Cert,records:&[Record],h:&mut[u8])->Res<()>{c.valid()?;if h.len()!=c.headers*BLOCK||records.len()!=c.members{return Err(EINVAL);}common(d,h,HEADER_MAGIC)?;c.fields(h)?;let mut item=BASE+c.members*MEM_BYTES;let mut seen=0;let mut cursor=plus(c.start,c.headers as u64)?;for(i,r)in records.iter().enumerate(){r.validate(d)?;if r.seq!=plus(c.first,i as u64)?||r.payload!=cursor{return Err(EUCLEAN);}let p=BASE+i*MEM_BYTES;put64(h,p,r.owner)?;put64(h,p+8,r.owner_seq as u64)?;put64(h,p+16,r.off)?;put64(h,p+24,r.len)?;put32(h,p+32,r.count as u32)?;for(j,&t)in r.plan()?.iter().enumerate(){put64(h,item,t)?;put32(h,item+8,*r.checks.get(j).ok_or(EUCLEAN)?)?;item+=ITEM_BYTES;seen+=1;}cursor=plus(cursor,r.count as u64)?;}if seen!=c.data||cursor!=c.end()?{return Err(EUCLEAN);}Ok(())}

/// All fields have all-zero valid representation. C allocates this state
/// once; in production never construct it by value on the kernel stack.
pub(crate) struct State{pub desc:Desc,tail:Tail,tail_slot:usize,count:usize,epoch_count:usize,skipped:u64,peak_epochs:u64,peak_members:u64,peak_payload:u64,total_epochs:u64,total_headers:u64,total_payload:u64,retire_calls:u64,records:[Record;RECORDS],epochs:[Cert;DIRECTORY],header:[u8;2*BLOCK]}
impl State{
    #[cfg(test)]fn empty(d:Desc)->Self{Self{desc:d,tail:EMPTY_TAIL,tail_slot:0,count:0,epoch_count:0,skipped:0,peak_epochs:0,peak_members:0,peak_payload:0,total_epochs:0,total_headers:0,total_payload:0,retire_calls:0,records:[EMPTY;RECORDS],epochs:[EMPTY_CERT;DIRECTORY],header:[0;2*BLOCK]}}
    pub(crate) fn pending(&self)->Res<&[Record]>{self.records.get(..self.count).ok_or(EUCLEAN)}
    fn pending_epochs(&self)->Res<&[Cert]>{self.epochs.get(..self.epoch_count).ok_or(EUCLEAN)}
    pub(crate) fn count(&self)->usize{self.count}
    pub(crate) fn skipped(&self)->u64{self.skipped}
    pub(crate) fn stat(&self,i:usize)->u64{match i{0=>self.peak_epochs,1=>self.peak_members,2=>self.peak_payload,3=>self.total_epochs,4=>self.total_headers,5=>self.total_payload,6=>self.retire_calls,_=>0}}
    fn next(&self)->Res<(u64,u64,u64)>{if let Some(c)=self.pending_epochs()?.last(){Ok((plus(c.epoch,1)?,plus(c.last()?,1)?,c.end()?))}else{Ok((plus(self.tail.epoch,1)?,plus(self.tail.member,1)?,self.tail.payload))}}
    fn occupied(&self)->Res<usize>{let(_,_,end)=self.next()?;let n=usize::try_from(end.checked_sub(self.tail.payload).ok_or(EUCLEAN)?).map_err(|_|OVERFLOW)?;if n>POOL{return Err(EUCLEAN);}Ok(n)}
    pub(crate) fn can_admit(&self,members:usize,data:usize)->Res<bool>{let h=header_len(members,data)?;Ok(self.epoch_count<DIRECTORY&&self.count.checked_add(members).ok_or(OVERFLOW)?<=RECORDS&&self.occupied()?.checked_add(h+data).ok_or(OVERFLOW)?<=POOL)}
    pub(crate) fn should_checkpoint(&self)->Res<bool>{Ok(self.epoch_count>=DIRECTORY/2||self.occupied()?>=POOL/2)}
    pub(crate) fn open(&mut self,_io:&mut impl Io,_d:Desc,_init:bool,_scratch:&mut[u8])->Res<()>{Err(EOPNOTSUPP)} // packed-only experimental binary
    pub(crate) fn open_mode(&mut self,io:&mut impl Io,d:Desc,init:bool,epoch:bool,scratch:&mut[u8])->Res<()>{if !epoch||scratch.len()!=BLOCK{return Err(EINVAL);}d.check()?;self.desc=d;self.count=0;self.epoch_count=0;self.skipped=0;self.peak_epochs=0;self.peak_members=0;self.peak_payload=0;self.total_epochs=0;self.total_headers=0;self.total_payload=0;self.retire_calls=0;self.tail=EMPTY_TAIL;for r in &mut self.records{*r=EMPTY;}self.epochs.fill(EMPTY_CERT);
        if init{for i in 0..2+DIRECTORY+POOL{io.read(d.block(i)?,scratch)?;if scratch.iter().any(|&v|v!=0){return Err(EUCLEAN);}}for i in 0..2{let t=Tail{generation:i as u64+1,epoch:0,member:0,payload:0};t.encode(&d,scratch)?;io.write(d.block(i)?,scratch)?;io.flush()?;self.tail=t;self.tail_slot=i;}return Ok(());}
        io.read(d.block(0)?,scratch)?;let a=Tail::decode(&d,scratch)?;io.read(d.block(1)?,scratch)?;let b=Tail::decode(&d,scratch)?;
        if a.is_some_and(|t|(t.generation-1)%2!=0)||b.is_some_and(|t|(t.generation-1)%2!=1){return Err(EUCLEAN);}
        let(t,slot)=match(a,b){(Some(a),Some(b))if a.generation>b.generation=>{a.follows(b)?;(a,0)},(Some(a),Some(b))=>{b.follows(a)?;(b,1)},(Some(a),None)=>(a,0),(None,Some(b))=>(b,1),(None,None)=>return Err(EUCLEAN)};self.tail=t;self.tail_slot=slot;
        let limit=plus(t.epoch,DIRECTORY as u64)?;for i in 0..DIRECTORY{let p=d.block(2+i)?;io.read(p,scratch)?;if let Some(c)=Cert::decode(&d,scratch)?{if d.directory(c.epoch)?!=p{return Err(EUCLEAN);}if c.epoch>t.epoch{if c.epoch>limit{return Err(EUCLEAN);}let at=(c.epoch-t.epoch-1)as usize;let e=self.epochs.get_mut(at).ok_or(EUCLEAN)?;if e.epoch!=0{return Err(EUCLEAN);}*e=c;}
            else if c.epoch==t.epoch{if c.last()?!=t.member||c.end()?!=t.payload{return Err(EUCLEAN);}}
            else if c.last()?>=t.member||c.end()?>=t.payload{return Err(EUCLEAN);}}}
        let mut gap=false;let mut epoch=t.epoch;let mut member=t.member;let mut cursor=t.payload;let end=plus(t.payload,POOL as u64)?;
        for i in 0..DIRECTORY{let c=*self.epochs.get(i).ok_or(EUCLEAN)?;if c.epoch==0{gap=true;continue;}if gap||c.epoch!=plus(epoch,1)?||c.first!=plus(member,1)?||c.start!=cursor||c.end()?>end{return Err(EUCLEAN);}self.load_epoch(io,c,scratch)?;self.epoch_count+=1;epoch=c.epoch;member=c.last()?;cursor=c.end()?;}
        self.tail.generation.checked_add(self.epoch_count as u64).ok_or(OVERFLOW)?;Ok(())
    }
    fn load_epoch(&mut self,io:&mut impl Io,c:Cert,scratch:&mut[u8])->Res<()>{let d=self.desc;let h=self.header.get_mut(..c.headers*BLOCK).ok_or(EUCLEAN)?;for i in 0..c.headers{io.read(d.payload(plus(c.start,i as u64)?)?,h.get_mut(i*BLOCK..(i+1)*BLOCK).ok_or(EUCLEAN)?)?;}if crc32c(h)!=c.header_crc{return Err(EUCLEAN);}verify_common(&d,h,HEADER_MAGIC)?;if Cert::from_fields(h,c.header_crc)?!=c{return Err(EUCLEAN);}zeros(h,104,112)?;zeros(h,120,BASE)?;
        let old=self.count;let mut cursor=plus(c.start,c.headers as u64)?;let mut item=BASE+c.members*MEM_BYTES;let mut found=0usize;
        for i in 0..c.members{let p=BASE+i*MEM_BYTES;let mut r=EMPTY;r.seq=plus(c.first,i as u64)?;r.owner=u64_at(h,p)?;r.owner_seq=u16::try_from(u64_at(h,p+8)?).map_err(|_|EUCLEAN)?;r.off=u64_at(h,p+16)?;r.len=u64_at(h,p+24)?;r.count=u32_at(h,p+32)? as usize;r.payload=cursor;zeros(h,p+36,p+40)?;if r.count==0||r.count>MAX{return Err(EUCLEAN);}found=found.checked_add(r.count).ok_or(OVERFLOW)?;if found>c.data{return Err(EUCLEAN);}
            for k in 0..r.count{*r.targets.get_mut(k).ok_or(EUCLEAN)?=u64_at(h,item)?;*r.checks.get_mut(k).ok_or(EUCLEAN)?=u32_at(h,item+8)?;zeros(h,item+12,item+16)?;if cursor>=c.end()?{return Err(EUCLEAN);}io.read(d.payload(cursor)?,scratch)?;if crc32c(scratch)!=*r.checks.get(k).ok_or(EUCLEAN)?{return Err(EUCLEAN);}cursor=plus(cursor,1)?;item+=ITEM_BYTES;}
            r.validate(&d)?;r.compatible(self.records.get(old..old+i).ok_or(EUCLEAN)?)?;*self.records.get_mut(old+i).ok_or(EUCLEAN)?=r;
        }
        if found!=c.data||cursor!=c.end()?{return Err(EUCLEAN);}zeros(h,item,h.len())?;self.count=old.checked_add(c.members).ok_or(OVERFLOW)?;Ok(())
    }
    pub(crate) fn append(&mut self,_io:&mut impl Io,_owner:u64,_seq:u16,_off:u64,_len:u64,_plan:&[u64],_data:&[u8],_scratch:&mut[u8])->Res<()>{Err(EOPNOTSUPP)} // sync old ABI is intentionally not exposed
    pub(crate) fn append_cached(&mut self,io:&mut impl Io,owner:u64,seq:u16,off:u64,len:u64,plan:&[u64],data:&[u8],scratch:&mut[u8],cache:&mut[u8])->Res<()>{let m=EpochMember{owner,owner_seq:seq,off,len,plan,new_data:data};self.append_epoch_cached_bundled(io,&[m],scratch,cache,None)}
    pub(crate) fn append_epoch_cached_bundled(&mut self,io:&mut impl Io,members:&[EpochMember<'_>],scratch:&mut[u8],cache:&mut[u8],bundle:Option<&mut[u8]>)->Res<()>{let n=members.len();if bundle.is_some()||cache.len()!=CACHE||scratch.len()!=BLOCK||!(1..=EPOCH_MAX).contains(&n){return Err(EINVAL);}let total=members.iter().try_fold(0usize,|x,m|x.checked_add(m.plan.len()).ok_or(OVERFLOW))?;if !self.can_admit(n,total)?{return Err(EINVAL);}let occupied=self.occupied()?;let h=header_len(n,total)?;let(epoch,first,start)=self.next()?;let mut c=Cert{epoch,first,start,members:n,data:total,headers:h,total:h+total,header_crc:0};c.valid()?;plus(self.tail.generation,self.epoch_count as u64+1)?;plus(epoch,DIRECTORY as u64)?;plus(c.last()?,RECORDS as u64)?;plus(c.end()?,POOL as u64)?;
        let old=self.count;let mut cursor=plus(start,h as u64)?;
        for(i,m)in members.iter().enumerate(){if m.plan.is_empty()||m.plan.len()>MAX||m.new_data.len()!=m.plan.len().checked_mul(BLOCK).ok_or(OVERFLOW)?{return Err(EINVAL);}let mut r=EMPTY;r.seq=plus(first,i as u64)?;r.owner=m.owner;r.owner_seq=m.owner_seq;r.off=m.off;r.len=m.len;r.count=m.plan.len();r.payload=cursor;r.targets.get_mut(..r.count).ok_or(EINVAL)?.copy_from_slice(m.plan);r.validate(&self.desc)?;r.compatible(self.records.get(old..old+i).ok_or(EUCLEAN)?)?;
            for(k,b)in m.new_data.chunks_exact(BLOCK).enumerate(){*r.checks.get_mut(k).ok_or(EUCLEAN)?=crc32c(b);cache_block_mut(cache,cursor)?.copy_from_slice(b);cursor=plus(cursor,1)?;}*self.records.get_mut(old+i).ok_or(EUCLEAN)?=r;}
        if cursor!=c.end()?{return Err(EUCLEAN);}let header=self.header.get_mut(..h*BLOCK).ok_or(EUCLEAN)?;encode_header(&self.desc,c,self.records.get(old..old+n).ok_or(EUCLEAN)?,header)?;c.header_crc=crc32c(header);for(i,b)in header.chunks_exact(BLOCK).enumerate(){cache_block_mut(cache,plus(start,i as u64)?)?.copy_from_slice(b);}
        c.encode(&self.desc,scratch)?;*self.epochs.get_mut(self.epoch_count).ok_or(EUCLEAN)?=c; // draft beyond live count
        // Protected pooled cache mirrors payload blocks including compact
        // header. At most two physical runs on wrap; each raw completion
        // batch remains <=MAX, no giant stack or arbitrary span ABI.
        cursor=start;let mut remaining=c.total;while remaining>0{let at=cache_at(cursor);let blocks=remaining.min(MAX).min((CACHE-at)/BLOCK);if blocks==0{return Err(EUCLEAN);}let bytes=blocks*BLOCK;io.write_run(self.desc.payload(cursor)?,cache.get(at..at+bytes).ok_or(EUCLEAN)?)?;cursor=plus(cursor,blocks as u64)?;remaining-=blocks;}
        if cursor!=c.end()?{return Err(EUCLEAN);} // separate payload flush, one cert, cert flush
        io.publish_redo_marker(self.desc.directory(epoch)?,scratch)?;self.count=old+n;self.epoch_count+=1;self.peak_epochs=self.peak_epochs.max(self.epoch_count as u64);self.peak_members=self.peak_members.max(self.count as u64);self.peak_payload=self.peak_payload.max((occupied+c.total)as u64);self.total_epochs=self.total_epochs.saturating_add(1);self.total_headers=self.total_headers.saturating_add(h as u64);self.total_payload=self.total_payload.saturating_add(c.total as u64);Ok(())
    }
    pub(crate) fn read_visible(&self,io:&mut impl Io,cache:&[u8],mut off:u64,mut out:&mut[u8])->Res<()>{if cache.len()!=CACHE||plus(off,out.len()as u64)?>self.desc.volume_bytes{return Err(EINVAL);}while !out.is_empty(){let block=off&!(BLOCK as u64-1);let inner=(off-block)as usize;let n=out.len().min(BLOCK-inner);let(part,rest)=out.split_at_mut(n);let mut found=false;for r in self.pending()?.iter().rev(){if let Some(i)=r.plan()?.iter().position(|&x|x==block){let data=cache_block(cache,plus(r.payload,i as u64)?)?;if crc32c(data)!=*r.checks.get(i).ok_or(EUCLEAN)?{return Err(EUCLEAN);}part.copy_from_slice(data.get(inner..inner+n).ok_or(EUCLEAN)?);found=true;break;}}if !found{io.read(off,part)?;}out=rest;off=plus(off,n as u64)?;}Ok(())}
    fn write_cached_home(&self,io:&mut impl Io,cache:&[u8],coalesce:bool)->Res<u64>{let records=self.pending()?;for r in records{r.validate_cached(cache)?;}let mut skipped=0;for(i,r)in records.iter().enumerate(){if coalesce&&r.plan()?.iter().all(|t|records.get(i+1..).is_some_and(|suffix|suffix.iter().any(|p|p.plan().is_ok_and(|plan|plan.contains(t))))){skipped+=1;continue;}let mut j=0usize;while j<r.count{let cursor=plus(r.payload,j as u64)?;let at=cache_at(cursor);let n=(r.count-j).min((CACHE-at)/BLOCK);if n==0{return Err(EUCLEAN);}io.write_blocks(r.plan()?.get(j..j+n).ok_or(EUCLEAN)?,cache.get(at..at+n*BLOCK).ok_or(EUCLEAN)?)?;j+=n;}}
        io.flush()?;Ok(skipped)
    }
    fn retire_prefix(&mut self,io:&mut impl Io,scratch:&mut[u8],epochs:usize)->Res<()>{if epochs==0||epochs>self.epoch_count||scratch.len()!=BLOCK{return Err(EINVAL);}let prefix=self.pending_epochs()?.get(..epochs).ok_or(EUCLEAN)?;let n=prefix.iter().try_fold(0usize,|x,c|x.checked_add(c.members).ok_or(OVERFLOW))?;if n>self.count{return Err(EUCLEAN);}let c=*prefix.last().ok_or(EUCLEAN)?;let t=Tail{generation:plus(self.tail.generation,1)?,epoch:c.epoch,member:c.last()?,payload:c.end()?};t.follows(self.tail)?;let slot=1-self.tail_slot;t.encode(&self.desc,scratch)?;io.write(self.desc.block(slot)?,scratch)?;io.flush()?;
        for i in n..self.count{let r=*self.records.get(i).ok_or(EUCLEAN)?;*self.records.get_mut(i-n).ok_or(EUCLEAN)?=r;}for i in epochs..self.epoch_count{let c=*self.epochs.get(i).ok_or(EUCLEAN)?;*self.epochs.get_mut(i-epochs).ok_or(EUCLEAN)?=c;}self.count-=n;self.epoch_count-=epochs;self.tail=t;self.tail_slot=slot;self.retire_calls=self.retire_calls.saturating_add(1);Ok(())
    }
    pub(crate) fn checkpoint_cached(&mut self,io:&mut impl Io,cache:&[u8],scratch:&mut[u8],coalesce:bool)->Res<()>{if self.count==0{return Ok(());}let skipped=self.write_cached_home(io,cache,coalesce)?;self.retire_prefix(io,scratch,self.epoch_count)?;self.skipped=self.skipped.saturating_add(skipped);Ok(())}
    pub(crate) fn checkpoint_one(&mut self,_io:&mut impl Io,_data:&[u8],_scratch:&mut[u8])->Res<()>{Err(EOPNOTSUPP)}
    pub(crate) fn recover_all(&mut self,io:&mut impl Io,work:&mut[u8],scratch:&mut[u8])->Res<()>{
        // FULL independent parser/map proof happened after open. Even empty
        // selected tail after ambiguous warm flush must stabilize before reuse.
        if work.len()<WORK||scratch.len()!=BLOCK{return Err(EINVAL);}io.flush()?;if self.count==0{return Ok(());}for r in self.pending()?{let b=work.get_mut(..r.count*BLOCK).ok_or(EINVAL)?;for(i,x)in b.chunks_exact_mut(BLOCK).enumerate(){io.read(self.desc.payload(plus(r.payload,i as u64)?)?,x)?;}r.validate_data(b)?;io.write_blocks(r.plan()?,b)?;}io.flush()?;self.retire_prefix(io,scratch,self.epoch_count)
    }
}
#[derive(Clone,Copy)]struct HomeItem{target:u64,source:u64}
#[cfg(test)]
const EMPTY_HOME:HomeItem=HomeItem{target:0,source:0};
pub(crate) struct Snapshot{state:State,ready:bool,complete:bool,skipped:u64,omitted:u64,batches:u64,final_plan:[HomeItem;FINAL_MAX]}
impl Snapshot{
    #[cfg(test)]fn empty(d:Desc)->Self{Self{state:State::empty(d),ready:false,complete:false,skipped:0,omitted:0,batches:0,final_plan:[EMPTY_HOME;FINAL_MAX]}}
    pub(crate) fn limit(&self)->u64{self.state.desc.volume_bytes}
    pub(crate) fn merged_omitted(&self)->u64{self.omitted}
    pub(crate) fn merged_batches(&self)->u64{self.batches}
    pub(crate) fn capture(&mut self,live:&State,cache:&[u8],owned:&mut[u8])->Res<()>{if self.ready||self.complete||live.count==0||cache.len()!=CACHE||owned.len()!=CACHE{return Err(EINVAL);}self.state.desc=live.desc;self.state.tail=live.tail;self.state.tail_slot=live.tail_slot;self.state.count=live.count;self.state.epoch_count=live.epoch_count;self.state.records.copy_from_slice(&live.records);self.state.epochs.copy_from_slice(&live.epochs);for r in live.pending()?{let mut j=0;while j<r.count{let at=cache_at(plus(r.payload,j as u64)?);let n=(r.count-j).min((CACHE-at)/BLOCK);if n==0{return Err(EUCLEAN);}let bytes=n*BLOCK;owned.get_mut(at..at+bytes).ok_or(EUCLEAN)?.copy_from_slice(cache.get(at..at+bytes).ok_or(EUCLEAN)?);j+=n;}}self.skipped=0;self.omitted=0;self.batches=0;self.ready=true;Ok(())}
    pub(crate) fn write_home(&mut self,io:&mut impl Io,owned:&[u8],coalesce:bool)->Res<()>{if !self.ready||self.complete{return Err(EINVAL);}self.ready=false;self.skipped=self.state.write_cached_home(io,owned,coalesce)?;self.complete=true;Ok(())}
    pub(crate) fn write_home_merged(&mut self,io:&mut impl Io,owned:&[u8],work:&mut[u8])->Res<()>{if !self.ready||self.complete||owned.len()!=CACHE||work.len()!=WORK{return Err(EINVAL);}self.ready=false;let records=self.state.pending()?;let mut total=0usize;for r in records{r.validate_cached(owned)?;total=total.checked_add(r.count).ok_or(OVERFLOW)?;}if total==0||total>FINAL_MAX{return Err(EUCLEAN);}let mut used=0usize;let mut skipped=0u64;for r in records.iter().rev(){let before=used;for(i,&target)in r.plan()?.iter().enumerate(){if self.final_plan.get(..used).ok_or(EUCLEAN)?.iter().any(|x|x.target==target){continue;}*self.final_plan.get_mut(used).ok_or(EUCLEAN)?=HomeItem{target,source:plus(r.payload,i as u64)?};used+=1;}if used==before{skipped+=1;}}
        // Independent source cursor survives pool wrap. Sort exact unique
        // home targets; bounded completion groups, snapshot-only data.
        for i in 1..used{let item=*self.final_plan.get(i).ok_or(EUCLEAN)?;let mut j=i;while j>0&&self.final_plan.get(j-1).ok_or(EUCLEAN)?.target>item.target{let before=*self.final_plan.get(j-1).ok_or(EUCLEAN)?;*self.final_plan.get_mut(j).ok_or(EUCLEAN)?=before;j-=1;}*self.final_plan.get_mut(j).ok_or(EUCLEAN)?=item;}
        let mut at=0usize;let mut plan=[0u64;MAX];while at<used{let n=(used-at).min(MAX);for i in 0..n{let item=self.final_plan.get(at+i).ok_or(EUCLEAN)?;*plan.get_mut(i).ok_or(EUCLEAN)?=item.target;work.get_mut(i*BLOCK..(i+1)*BLOCK).ok_or(EUCLEAN)?.copy_from_slice(cache_block(owned,item.source)?);}io.write_blocks(plan.get(..n).ok_or(EUCLEAN)?,work.get(..n*BLOCK).ok_or(EUCLEAN)?)?;at+=n;}
        io.flush()?;self.skipped=skipped;self.omitted=(total-used)as u64;self.batches=used.div_ceil(MAX)as u64;self.complete=true;Ok(())
    }
    pub(crate) fn retire(&mut self,live:&mut State,io:&mut impl Io,scratch:&mut[u8])->Res<()>{let n=self.state.count;let e=self.state.epoch_count;if self.ready||!self.complete||n==0||e==0||live.desc!=self.state.desc||live.tail!=self.state.tail||live.tail_slot!=self.state.tail_slot||live.pending()?.get(..n)!=Some(self.state.pending()?)||live.pending_epochs()?.get(..e)!=Some(self.state.pending_epochs()?){return Err(EUCLEAN);}self.complete=false;live.retire_prefix(io,scratch,e)?;live.skipped=live.skipped.saturating_add(self.skipped);Ok(())}
}

#[cfg(test)]
mod tests{
use super::*;
use std::{collections::BTreeMap,vec,vec::Vec};
#[derive(Clone,Copy)]enum Cut{Before,After,Torn}
#[derive(Clone)]struct Sim{live:BTreeMap<u64,Vec<u8>>,durable:BTreeMap<u64,Vec<u8>>,step:usize,fail:Option<(usize,Cut)>,eager:bool}
impl Sim{
 fn new()->Self{Self{live:BTreeMap::new(),durable:BTreeMap::new(),step:0,fail:None,eager:false}}
 fn cut(&mut self)->Option<Cut>{self.step+=1;self.fail.and_then(|(i,c)|(i==self.step).then_some(c))}
 fn crash(mut self)->Self{self.live=self.durable.clone();self.step=0;self.fail=None;self}
 fn block(&self,p:u64)->Vec<u8>{self.live.get(&p).cloned().unwrap_or_else(||vec![0;BLOCK])}
 fn arm(&mut self,i:usize,c:Cut){self.step=0;self.fail=Some((i,c));}
}
impl Io for Sim{
 fn read(&mut self,p:u64,b:&mut[u8])->Res<()>{if p%BLOCK as u64!=0||b.len()!=BLOCK{return Err(EINVAL);}b.copy_from_slice(&self.block(p));Ok(())}
 fn write(&mut self,p:u64,b:&[u8])->Res<()>{if p%BLOCK as u64!=0||b.len()!=BLOCK{return Err(EINVAL);}match self.cut(){Some(Cut::Before)=>Err(EIO),Some(Cut::After)=>{self.live.insert(p,b.to_vec());self.durable.insert(p,b.to_vec());Err(EIO)},Some(Cut::Torn)=>{let mut old=self.durable.get(&p).cloned().unwrap_or_else(||vec![0;BLOCK]);old[..BLOCK/2].copy_from_slice(&b[..BLOCK/2]);self.durable.insert(p,old);self.live.insert(p,b.to_vec());Err(EIO)},None=>{self.live.insert(p,b.to_vec());if self.eager{self.durable.insert(p,b.to_vec());}Ok(())}}}
 fn flush(&mut self)->Res<()>{match self.cut(){Some(Cut::Before)=>Err(EIO),Some(Cut::After)=>{self.durable=self.live.clone();Err(EIO)},Some(Cut::Torn)=>{if let Some((&p,b))=self.live.iter().find(|(p,b)|self.durable.get(p)!=Some(*b)){let mut old=self.durable.get(&p).cloned().unwrap_or_else(||vec![0;BLOCK]);old[..BLOCK/2].copy_from_slice(&b[..BLOCK/2]);self.durable.insert(p,old);}Err(EIO)},None=>{self.durable=self.live.clone();Ok(())}}}
}
fn desc()->Desc{Desc{base:4*1024*1024,volume_bytes:16*1024*1024,serial:37,number:77,sequence:1}}
fn home(i:usize,k:usize)->u64{256*1024+(((i*MAX+k)*17)%257*BLOCK)as u64}
fn fixture()->(Sim,State,Vec<u8>){let mut io=Sim::new();let d=desc();let mut j=State::empty(d);j.open_mode(&mut io,d,true,true,&mut vec![0;BLOCK]).unwrap();io.step=0;(io,j,vec![0;CACHE])}
fn reopen(io:&mut Sim)->Res<State>{let d=desc();let mut j=State::empty(d);j.open_mode(io,d,false,true,&mut vec![0;BLOCK])?;Ok(j)}
fn group(j:&mut State,io:&mut impl Io,cache:&mut[u8],n:usize,counts:&[usize],step:u8)->Res<()>{let plans:Vec<Vec<u64>>=(0..n).map(|i|(0..counts[i]).map(|k|home(i,k)).collect()).collect();let data:Vec<Vec<u8>>=(0..n).map(|i|vec![step.wrapping_add(i as u8);counts[i]*BLOCK]).collect();let members:Vec<EpochMember<'_>>=(0..n).map(|i|EpochMember{owner:90+i as u64,owner_seq:1,off:0,len:(counts[i]*BLOCK)as u64,plan:&plans[i],new_data:&data[i]}).collect();j.append_epoch_cached_bundled(io,&members,&mut vec![0;BLOCK],cache,None)}
fn verify(io:&Sim,n:usize,counts:&[usize],step:u8){for i in 0..n{for k in 0..counts[i]{assert_eq!(io.block(home(i,k)),vec![step.wrapping_add(i as u8);BLOCK]);}}}
fn settle(mut io:Sim)->Sim{let mut j=reopen(&mut io).unwrap();j.recover_all(&mut io,&mut vec![0;WORK],&mut vec![0;BLOCK]).unwrap();assert_eq!(j.count(),0);io}
#[test]fn packed_kernel_max_and_exact_capacity(){let(mut io,mut j,mut c)=fixture();let sizes=[32;8];assert_eq!(BYTES,274*BLOCK as u64);assert_eq!(CACHE,258*BLOCK);group(&mut j,&mut io,&mut c,8,&sizes,10).unwrap();assert_eq!((j.count,j.epoch_count,j.occupied().unwrap(),io.step),(8,1,258,261));assert!(!j.can_admit(1,1).unwrap());let mut raw=io.crash();let j2=reopen(&mut raw).unwrap();assert_eq!((j2.count,j2.epoch_count),(8,1));let io=settle(raw);verify(&io,8,&sizes,10);}
#[test]fn packed_kernel_wrapped_payload_all_append_cuts(){let(mut io,mut j,mut cache)=fixture();let prior=[32,32,32,32,32,32,32,30];group(&mut j,&mut io,&mut cache,8,&prior,3).unwrap();j.checkpoint_cached(&mut io,&cache,&mut vec![0;BLOCK],true).unwrap();assert_eq!(j.tail.payload,256);let base=io.crash();let next=[1;8];let mut cuts=0;for eager in [false,true]{let mut c=base.clone();let mut z=reopen(&mut c).unwrap();c.step=0;c.eager=eager;group(&mut z,&mut c,&mut vec![0;CACHE],8,&next,31).unwrap();assert_eq!(c.step,12);for i in 1..=c.step{for cut in [Cut::Before,Cut::After,Cut::Torn]{cuts+=1;let mut t=base.clone();let mut z=reopen(&mut t).unwrap();t.eager=eager;t.arm(i,cut);assert_eq!(group(&mut z,&mut t,&mut vec![0;CACHE],8,&next,31),Err(EIO));let mut t=t.crash();let z=reopen(&mut t).unwrap();let n=z.count();assert!(n==0||n==8);let t=settle(t);verify(&t,8,&next,if n==0{3}else{31});}}}std::println!("actual packed kernel wrapped append cuts={cuts}");}
#[test]fn packed_kernel_14_epochs_and_concurrent_snapshot_suffix(){let(mut io,mut j,mut cache)=fixture();let sizes=[1;8];for i in 0..7{group(&mut j,&mut io,&mut cache,8,&sizes,10+i).unwrap();}assert_eq!((j.count(),j.epoch_count,j.occupied().unwrap()),(56,7,63));assert!(j.should_checkpoint().unwrap());let mut s=Snapshot::empty(desc());let mut owned=vec![0;CACHE];s.capture(&j,&cache,&mut owned).unwrap();for i in 0..7{group(&mut j,&mut io,&mut cache,8,&sizes,20+i).unwrap();}assert_eq!((j.count(),j.epoch_count,j.occupied().unwrap()),(112,14,126));assert!(!j.can_admit(1,1).unwrap());s.write_home_merged(&mut io,&owned,&mut vec![0;WORK]).unwrap();verify(&io,8,&sizes,16);assert_eq!((s.merged_omitted(),s.merged_batches()),(48,1));let mut out=vec![0;BLOCK];j.read_visible(&mut io,&cache,home(0,0),&mut out).unwrap();assert_eq!(out,vec![26;BLOCK]);s.retire(&mut j,&mut io,&mut vec![0;BLOCK]).unwrap();assert_eq!((j.count(),j.epoch_count,j.tail.epoch,j.tail.member),(56,7,7,56));let io=settle(io.crash());verify(&io,8,&sizes,26);}
#[test]fn packed_kernel_warm_empty_tail_guard_before_reuse(){let(mut io,mut j,mut cache)=fixture();group(&mut j,&mut io,&mut cache,8,&[32;8],7).unwrap();let mut s=Snapshot::empty(desc());let mut owned=vec![0;CACHE];s.capture(&j,&cache,&mut owned).unwrap();s.write_home_merged(&mut io,&owned,&mut vec![0;WORK]).unwrap();io.arm(2,Cut::Before);assert_eq!(s.retire(&mut j,&mut io,&mut vec![0;BLOCK]),Err(EIO));let mut z=reopen(&mut io).unwrap();assert_eq!(z.count(),0);io.arm(1,Cut::Before);assert_eq!(z.recover_all(&mut io,&mut vec![0;WORK],&mut vec![0;BLOCK]),Err(EIO));let old=io.clone().crash();let r=settle(old);verify(&r,8,&[32;8],7);io.step=0;io.fail=None;z.recover_all(&mut io,&mut vec![0;WORK],&mut vec![0;BLOCK]).unwrap();io.arm(1,Cut::After);assert_eq!(group(&mut z,&mut io,&mut vec![0;CACHE],1,&[1;8],55),Err(EIO));let r=settle(io.crash());verify(&r,8,&[32;8],7);}
#[test]
fn packed_partial_wrapped_suffix_and_exact_boundary_bytes(){
    let(mut io,mut j,mut cache)=fixture();
    group(&mut j,&mut io,&mut cache,8,&[32,32,32,32,32,32,32,24],3).unwrap();
    j.checkpoint_cached(&mut io,&cache,&mut vec![0;BLOCK],true).unwrap();
    assert_eq!(j.tail.payload,250);
    let plans=[[home(0,0),home(0,1),home(0,2)],[home(0,4),home(0,5),home(0,6)]];
    let old=[vec![0x71;3*BLOCK],vec![0x42;3*BLOCK]];
    let full=[EpochMember{owner:90,owner_seq:1,off:0,len:3*BLOCK as u64,plan:&plans[0],new_data:&old[0]},EpochMember{owner:90,owner_seq:1,off:4*BLOCK as u64,len:3*BLOCK as u64,plan:&plans[1],new_data:&old[1]}];
    j.append_epoch_cached_bundled(&mut io,&full,&mut vec![0;BLOCK],&mut cache,None).unwrap();
    assert_eq!(j.next().unwrap().2,257);
    let mut snap=Snapshot::empty(desc());let mut owned=vec![0;CACHE];snap.capture(&j,&cache,&mut owned).unwrap();
    let mut patched=[vec![0;3*BLOCK],vec![0;3*BLOCK]];
    for i in 0..2 {for k in 0..3{j.read_visible(&mut io,&cache,plans[i][k],&mut patched[i][k*BLOCK..(k+1)*BLOCK]).unwrap();}assert_eq!(patched[i],old[i]);patched[i][BLOCK-7..2*BLOCK+10].fill(0x99+i as u8);}
    let partial=[EpochMember{owner:90,owner_seq:1,off:(BLOCK-7)as u64,len:(BLOCK+17)as u64,plan:&plans[0],new_data:&patched[0]},EpochMember{owner:90,owner_seq:1,off:(5*BLOCK-7)as u64,len:(BLOCK+17)as u64,plan:&plans[1],new_data:&patched[1]}];
    // All ordinary failure cuts in the wrapped seven-block payload and two
    // ordered barriers with an already durable older full-image epoch.
    let base=io.clone().crash();let mut cuts=0;
    for eager in [false,true] {let mut probe=base.clone();let mut live=reopen(&mut probe).unwrap();probe.step=0;probe.eager=eager;live.append_epoch_cached_bundled(&mut probe,&partial,&mut vec![0;BLOCK],&mut cache.clone(),None).unwrap();assert_eq!(probe.step,10);
      for cutpoint in 1..=probe.step{for cut in [Cut::Before,Cut::After,Cut::Torn]{cuts+=1;let mut t=base.clone();let mut live=reopen(&mut t).unwrap();t.eager=eager;t.arm(cutpoint,cut);assert_eq!(live.append_epoch_cached_bundled(&mut t,&partial,&mut vec![0;BLOCK],&mut cache.clone(),None),Err(EIO));let mut t=t.crash();let z=reopen(&mut t).unwrap();assert!(z.count()==2||z.count()==4);let wanted=if z.count()==2{&old}else{&patched};let r=settle(t);for i in 0..2{for k in 0..3{assert_eq!(r.block(plans[i][k]),wanted[i][k*BLOCK..(k+1)*BLOCK]);}}}}}
    std::println!("packed partial wrapped append cuts={cuts}");
    j.append_epoch_cached_bundled(&mut io,&partial,&mut vec![0;BLOCK],&mut cache,None).unwrap();assert_eq!(j.next().unwrap().2,264);
    snap.write_home_merged(&mut io,&owned,&mut vec![0;WORK]).unwrap();
    for i in 0..2{for k in 0..3{assert_eq!(io.block(plans[i][k]),old[i][k*BLOCK..(k+1)*BLOCK]);let mut b=vec![0;BLOCK];j.read_visible(&mut io,&cache,plans[i][k],&mut b).unwrap();assert_eq!(b,patched[i][k*BLOCK..(k+1)*BLOCK]);}}
    snap.retire(&mut j,&mut io,&mut vec![0;BLOCK]).unwrap();assert_eq!(j.count(),2);let r=settle(io.crash());for i in 0..2{for k in 0..3{assert_eq!(r.block(plans[i][k]),patched[i][k*BLOCK..(k+1)*BLOCK]);}}
}
#[test]
fn packed_partial_rounded_conflict_and_crossowner_alias_rejected_pre_io(){
    let(mut io,mut j,mut cache)=fixture();let p=[home(0,0)];let q=[home(0,1)];let a=vec![0x11;BLOCK];let b=vec![0x22;BLOCK];
    for (owner,off,other) in [(90,111,&q),(91,7,&p)] {
      let m=[EpochMember{owner:90,owner_seq:1,off:7,len:17,plan:&p,new_data:&a},EpochMember{owner,owner_seq:1,off,len:17,plan:other,new_data:&b}];
      assert_eq!(j.append_epoch_cached_bundled(&mut io,&m,&mut vec![0;BLOCK],&mut cache,None),Err(EUCLEAN));assert_eq!((io.step,j.count()),(0,0));
    }
}

}

// SPDX-License-Identifier: GPL-2.0-only
//! Experimental same-anchor packed strict DATA redo epochs. Separate packed
//! binary/format, not native NTFS $LogFile or old fixed-slot redo. C owns all
//! large zero-initialized storage; no allocator/user pointers in kernel Rust.
use super::journal::{self, Io};
#[cfg(test)]
use super::journal::crc32c;
#[cfg(not(test))]
extern "C" {
    fn rntfs_packed_crc32c_native(data:*const u8,len:usize)->u32;
    fn rntfs_packed_crc32c_report();
}
// Same reflected Castagnoli polynomial, initial/final inversion and byte
// stream. Only packed v2 calls the kernel implementation; legacy undo and
// all other parser/core code retain the existing portable Rust CRC.
#[cfg(not(test))]
fn crc32c(data:&[u8])->u32{
    // SAFETY: immutable initialized Rust slice remains alive for this call;
    // C passes its exact pointer/length to the kernel CRC library.
    unsafe{rntfs_packed_crc32c_native(data.as_ptr(),data.len())}
}
#[cfg(not(test))]
pub(crate) fn verify_native_crc(work:&mut[u8])->Res<()>{
    if work.len()!=2*BLOCK{return Err(EINVAL);}
    if crc32c(b"")!=0||crc32c(b"123456789")!=0xe3069283{return Err(EUCLEAN);}
    for (i,b) in work.iter_mut().enumerate(){*b=((i*17)^(i>>3)^(i*31>>7))as u8;}
    for off in [0usize,1,3,7]{for len in [0usize,1,7,8,15,16,31,32,63,64,127,255,1024,4092,4096,8192]{
        if let Some(data)=work.get(off..off+len){if crc32c(data)!=journal::crc32c(data){return Err(EUCLEAN);}}
    }}
    work.fill(0);
    unsafe{rntfs_packed_crc32c_report();}Ok(())
}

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
const VERSION:u32=2;
const TAIL_MAGIC:&[u8;8]=b"RNTFPT02";
const CERT_MAGIC:&[u8;8]=b"RNTFPC02";
const HEADER_MAGIC:&[u8;8]=b"RNTFPH02";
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
// A shadow retirement may leave stale HOME blocks. The selected tail
// therefore independently witnesses ALL already-durable retained epochs
// needed for its skipped HOME writes. A missing/torn terminal certificate
// inside this required frontier is an error, never an uncommitted suffix.
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
struct Required{epoch:u64,member:u64,payload:u64,fingerprints:[u32;DIRECTORY]}
const NO_REQUIRED:Required=Required{epoch:0,member:0,payload:0,fingerprints:[0;DIRECTORY]};
impl Required{
    fn count(self,retired:u64)->Res<usize>{
        if self.epoch==0{return if self==NO_REQUIRED{Ok(0)}else{Err(EUCLEAN)};}
        let n=usize::try_from(self.epoch.checked_sub(retired).ok_or(EUCLEAN)?).map_err(|_|EUCLEAN)?;
        if !(1..DIRECTORY).contains(&n)||self.fingerprints.get(n..).ok_or(EUCLEAN)?.iter().any(|&v|v!=0){return Err(EUCLEAN);}Ok(n)
    }
    fn valid(self,epoch:u64,member:u64,payload:u64)->Res<()>{
        let n=self.count(epoch)?;if n==0{return Ok(());}
        let e=n as u64;let m=self.member.checked_sub(member).ok_or(EUCLEAN)?;let p=self.payload.checked_sub(payload).ok_or(EUCLEAN)?;
        if m<e||m>e*EPOCH_MAX as u64||p<m+e||p>POOL as u64||p>m*MAX as u64+2*e{return Err(EUCLEAN);}Ok(())
    }
    fn at(self,retired:u64,epoch:u64)->Res<Option<u32>>{
        let n=self.count(retired)?;if n==0||epoch>self.epoch{return Ok(None);}
        let i=usize::try_from(epoch.checked_sub(plus(retired,1)?).ok_or(EUCLEAN)?).map_err(|_|EUCLEAN)?;
        if i>=n{return Err(EUCLEAN);}Ok(Some(*self.fingerprints.get(i).ok_or(EUCLEAN)?))
    }
    fn matches(self,retired:u64,c:Cert)->Res<()>{
        if let Some(fp)=self.at(retired,c.epoch)?{if fp!=c.fingerprint{return Err(EUCLEAN);}
            if c.epoch==self.epoch&&(c.last()?!=self.member||c.end()?!=self.payload){return Err(EUCLEAN);}}
        Ok(())
    }
    fn trim(self,old:u64,new:u64)->Res<Self>{
        let n=self.count(old)?;if new<old{return Err(EUCLEAN);}if n==0||new>=self.epoch{return Ok(NO_REQUIRED);}
        let drop=usize::try_from(new-old).map_err(|_|EUCLEAN)?;let mut r=Self{fingerprints:[0;DIRECTORY],..self};
        r.fingerprints.get_mut(..n-drop).ok_or(EUCLEAN)?.copy_from_slice(self.fingerprints.get(drop..n).ok_or(EUCLEAN)?);r.count(new)?;Ok(r)
    }
    fn from_suffix(certs:&[Cert])->Res<Self>{
        if !(1..DIRECTORY).contains(&certs.len()){return Err(EUCLEAN);}let last=*certs.last().ok_or(EUCLEAN)?;
        let mut r=Self{epoch:last.epoch,member:last.last()?,payload:last.end()?,fingerprints:[0;DIRECTORY]};
        for (i,c) in certs.iter().enumerate(){c.valid()?;*r.fingerprints.get_mut(i).ok_or(EUCLEAN)?=c.fingerprint;}
        Ok(r)
    }
}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
struct Tail{generation:u64,epoch:u64,member:u64,payload:u64,required:Required}
const EMPTY_TAIL:Tail=Tail{generation:0,epoch:0,member:0,payload:0,required:NO_REQUIRED};
impl Tail{
    fn valid(self)->Res<()>{if self.generation==0||self.member<self.epoch||(self.epoch==0&&(self.member!=0||self.payload!=0||self.required!=NO_REQUIRED))||self.payload<plus(self.member,self.epoch).map_err(|_|EUCLEAN)?{return Err(EUCLEAN);}if self.epoch.checked_mul(EPOCH_MAX as u64).is_some_and(|m|self.member>m)||self.member.checked_mul(MAX as u64).and_then(|x|x.checked_add(self.epoch.checked_mul(2)?)).is_some_and(|m|self.payload>m){return Err(EUCLEAN);}self.required.valid(self.epoch,self.member,self.payload)}
    fn follows(self,old:Self)->Res<()>{
        self.valid()?;old.valid()?;
        if old.generation.checked_add(1)!=Some(self.generation){return Err(EUCLEAN);}let e=self.epoch.checked_sub(old.epoch).ok_or(EUCLEAN)?;let m=self.member.checked_sub(old.member).ok_or(EUCLEAN)?;let p=self.payload.checked_sub(old.payload).ok_or(EUCLEAN)?;
        if e==0{if old.generation==1&&self.generation==2&&self.epoch==0&&m==0&&p==0{return Ok(());}return Err(EUCLEAN);}
        if e>DIRECTORY as u64||m<e||m>e*EPOCH_MAX as u64||p<m+e||p>POOL as u64||p>m*MAX as u64+2*e{return Err(EUCLEAN);}
        if self.required.epoch!=0{
            let re=self.required.epoch.checked_sub(old.epoch).ok_or(EUCLEAN)?;let rm=self.required.member.checked_sub(old.member).ok_or(EUCLEAN)?;let rp=self.required.payload.checked_sub(old.payload).ok_or(EUCLEAN)?;
            if re==0||re>DIRECTORY as u64||rm<re||rm>re*EPOCH_MAX as u64||rp<rm+re||rp>POOL as u64||rp>rm*MAX as u64+2*re{return Err(EUCLEAN);}
        }
        // A successor cannot discard an unretired portion of an earlier
        // durable witness or change its content. If it extends the head,
        // open additionally validates the old exact intermediate frontier.
        if old.required.epoch>self.epoch{
            if self.required.epoch<old.required.epoch{return Err(EUCLEAN);}
            for i in plus(self.epoch,1)?..=old.required.epoch{
                if self.required.at(self.epoch,i)?!=old.required.at(old.epoch,i)?{return Err(EUCLEAN);}
            }
            if self.required.epoch==old.required.epoch&&(self.required.member!=old.required.member||self.required.payload!=old.required.payload){return Err(EUCLEAN);}
        }
        Ok(())
    }
    fn encode(self,d:&Desc,b:&mut[u8])->Res<()>{self.valid()?;common(d,b,TAIL_MAGIC)?;put64(b,64,self.generation)?;put64(b,72,self.epoch)?;put64(b,80,self.member)?;put64(b,88,self.payload)?;put64(b,120,self.required.epoch)?;put64(b,128,self.required.member)?;put64(b,136,self.required.payload)?;for(i,&fp)in self.required.fingerprints.iter().enumerate(){put32(b,144+4*i,fp)?;}seal(b)}
    fn decode(d:&Desc,b:&[u8])->Res<Option<Self>>{if !sealed(b)?{return Ok(None);}verify_common(d,b,TAIL_MAGIC)?;zeros(b,96,112)?;zeros(b,144+4*DIRECTORY,CRC_AT)?;let mut fingerprints=[0u32;DIRECTORY];for(i,fp)in fingerprints.iter_mut().enumerate(){*fp=u32_at(b,144+4*i)?;}let t=Self{generation:u64_at(b,64)?,epoch:u64_at(b,72)?,member:u64_at(b,80)?,payload:u64_at(b,88)?,required:Required{epoch:u64_at(b,120)?,member:u64_at(b,128)?,payload:u64_at(b,136)?,fingerprints}};t.valid()?;Ok(Some(t))}
}
fn header_len(m:usize,d:usize)->Res<usize>{if !(1..=EPOCH_MAX).contains(&m)||d<m||d>m*MAX||d>FINAL_MAX{return Err(EINVAL);}let bytes=BASE.checked_add(m.checked_mul(MEM_BYTES).ok_or(OVERFLOW)?).and_then(|x|x.checked_add(d.checked_mul(ITEM_BYTES)?)).ok_or(OVERFLOW)?;let h=bytes.div_ceil(BLOCK);if !(1..=2).contains(&h){return Err(EINVAL);}Ok(h)}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
struct Cert{epoch:u64,first:u64,start:u64,members:usize,data:usize,headers:usize,total:usize,header_crc:u32,fingerprint:u32}
const EMPTY_CERT:Cert=Cert{epoch:0,first:0,start:0,members:0,data:0,headers:0,total:0,header_crc:0,fingerprint:0};
impl Cert{
    fn end(self)->Res<u64>{plus(self.start,self.total as u64)}
    fn last(self)->Res<u64>{plus(self.first,self.members.checked_sub(1).ok_or(EUCLEAN)? as u64)}
    fn valid(self)->Res<()>{if self.epoch==0||self.first==0||header_len(self.members,self.data).map_err(|_|EUCLEAN)?!=self.headers||self.headers.checked_add(self.data)!=Some(self.total)||self.total>POOL{return Err(EUCLEAN);}self.end()?;self.last()?;Ok(())}
    fn fields(self,b:&mut[u8])->Res<()>{put64(b,64,self.epoch)?;put64(b,72,self.first)?;put64(b,80,self.start)?;put32(b,88,self.members as u32)?;put32(b,92,self.data as u32)?;put32(b,96,self.headers as u32)?;put32(b,100,self.total as u32)}
    fn from_fields(b:&[u8],crc:u32,fingerprint:u32)->Res<Self>{let c=Self{epoch:u64_at(b,64)?,first:u64_at(b,72)?,start:u64_at(b,80)?,members:u32_at(b,88)? as usize,data:u32_at(b,92)? as usize,headers:u32_at(b,96)? as usize,total:u32_at(b,100)? as usize,header_crc:crc,fingerprint};c.valid()?;Ok(c)}
    fn encode(self,d:&Desc,b:&mut[u8])->Res<()>{self.valid()?;common(d,b,CERT_MAGIC)?;self.fields(b)?;put32(b,104,self.header_crc)?;seal(b)}
    fn decode(d:&Desc,b:&[u8])->Res<Option<Self>>{if !sealed(b)?{return Ok(None);}verify_common(d,b,CERT_MAGIC)?;zeros(b,108,112)?;zeros(b,120,CRC_AT)?;Self::from_fields(b,u32_at(b,104)?,u32_at(b,CRC_AT)?).map(Some)}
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

// Temporary bounded reverse frontier index, never serialized or published.
// First encounter in reverse epoch order is the target's latest writer.
#[derive(Clone,Copy)]
struct CoverItem{target:u64,owner:u64,logical:u64,owner_seq:u16}
#[cfg(test)]
const EMPTY_COVER:CoverItem=CoverItem{target:0,owner:0,logical:0,owner_seq:0};

#[derive(Clone,Copy)]
struct ShadowPlan{tail:Tail,slot:usize,records:usize,epochs:usize,blocks:usize}
const EMPTY_SHADOW_PLAN:ShadowPlan=ShadowPlan{tail:EMPTY_TAIL,slot:0,records:0,epochs:0,blocks:0};

/// All fields have all-zero valid representation. C allocates this state
/// once; in production never construct it by value on the kernel stack.
pub(crate) struct State{pub desc:Desc,tail:Tail,tail_slot:usize,count:usize,epoch_count:usize,skipped:u64,peak_epochs:u64,peak_members:u64,peak_payload:u64,total_epochs:u64,total_headers:u64,total_payload:u64,retire_calls:u64,shadow_retires:u64,shadow_blocks:u64,shadow_fusions:u64,records:[Record;RECORDS],epochs:[Cert;DIRECTORY],header:[u8;2*BLOCK],coverage:[CoverItem;FINAL_MAX]}
impl State{
    #[cfg(test)]fn empty(d:Desc)->Self{Self{desc:d,tail:EMPTY_TAIL,tail_slot:0,count:0,epoch_count:0,skipped:0,peak_epochs:0,peak_members:0,peak_payload:0,total_epochs:0,total_headers:0,total_payload:0,retire_calls:0,shadow_retires:0,shadow_blocks:0,shadow_fusions:0,records:[EMPTY;RECORDS],epochs:[EMPTY_CERT;DIRECTORY],header:[0;2*BLOCK],coverage:[EMPTY_COVER;FINAL_MAX]}}
    pub(crate) fn pending(&self)->Res<&[Record]>{self.records.get(..self.count).ok_or(EUCLEAN)}
    fn pending_epochs(&self)->Res<&[Cert]>{self.epochs.get(..self.epoch_count).ok_or(EUCLEAN)}
    pub(crate) fn count(&self)->usize{self.count}
    pub(crate) fn skipped(&self)->u64{self.skipped}
    pub(crate) fn stat(&self,i:usize)->u64{match i{0=>self.peak_epochs,1=>self.peak_members,2=>self.peak_payload,3=>self.total_epochs,4=>self.total_headers,5=>self.total_payload,6=>self.retire_calls,7=>self.shadow_retires,8=>self.shadow_blocks,9=>self.shadow_fusions,_=>0}}
    fn next(&self)->Res<(u64,u64,u64)>{if let Some(c)=self.pending_epochs()?.last(){Ok((plus(c.epoch,1)?,plus(c.last()?,1)?,c.end()?))}else{Ok((plus(self.tail.epoch,1)?,plus(self.tail.member,1)?,self.tail.payload))}}
    fn occupied(&self)->Res<usize>{let(_,_,end)=self.next()?;let n=usize::try_from(end.checked_sub(self.tail.payload).ok_or(EUCLEAN)?).map_err(|_|OVERFLOW)?;if n>POOL{return Err(EUCLEAN);}Ok(n)}
    pub(crate) fn can_admit(&self,members:usize,data:usize)->Res<bool>{let h=header_len(members,data)?;Ok(self.epoch_count<DIRECTORY&&self.count.checked_add(members).ok_or(OVERFLOW)?<=RECORDS&&self.occupied()?.checked_add(h+data).ok_or(OVERFLOW)?<=POOL)}
    pub(crate) fn should_checkpoint(&self,highwater:bool)->Res<bool>{let (dir,payload)=if highwater{(12,3*POOL/4)}else{(DIRECTORY/2,POOL/2)};Ok(self.epoch_count>=dir||self.occupied()?>=payload)}
    pub(crate) fn open(&mut self,_io:&mut impl Io,_d:Desc,_init:bool,_scratch:&mut[u8])->Res<()>{Err(EOPNOTSUPP)} // packed-only experimental binary
    pub(crate) fn open_mode(&mut self,io:&mut impl Io,d:Desc,init:bool,epoch:bool,scratch:&mut[u8])->Res<()>{if !epoch||scratch.len()!=BLOCK{return Err(EINVAL);}d.check()?;self.desc=d;self.count=0;self.epoch_count=0;self.skipped=0;self.peak_epochs=0;self.peak_members=0;self.peak_payload=0;self.total_epochs=0;self.total_headers=0;self.total_payload=0;self.retire_calls=0;self.shadow_retires=0;self.shadow_blocks=0;self.shadow_fusions=0;self.tail=EMPTY_TAIL;for r in &mut self.records{*r=EMPTY;}self.epochs.fill(EMPTY_CERT);
        if init{for i in 0..2+DIRECTORY+POOL{io.read(d.block(i)?,scratch)?;if scratch.iter().any(|&v|v!=0){return Err(EUCLEAN);}}for i in 0..2{let t=Tail{generation:i as u64+1,epoch:0,member:0,payload:0,required:NO_REQUIRED};t.encode(&d,scratch)?;io.write(d.block(i)?,scratch)?;io.flush()?;self.tail=t;self.tail_slot=i;}return Ok(());}
        io.read(d.block(0)?,scratch)?;let a=Tail::decode(&d,scratch)?;io.read(d.block(1)?,scratch)?;let b=Tail::decode(&d,scratch)?;
        if a.is_some_and(|t|(t.generation-1)%2!=0)||b.is_some_and(|t|(t.generation-1)%2!=1){return Err(EUCLEAN);}
        let(t,slot,older)=match(a,b){(Some(a),Some(b))if a.generation>b.generation=>{a.follows(b)?;(a,0,Some(b))},(Some(a),Some(b))=>{b.follows(a)?;(b,1,Some(a))},(Some(a),None)=>(a,0,None),(None,Some(b))=>(b,1,None),(None,None)=>return Err(EUCLEAN)};self.tail=t;self.tail_slot=slot;
        let limit=plus(t.epoch,DIRECTORY as u64)?;for i in 0..DIRECTORY{let p=d.block(2+i)?;io.read(p,scratch)?;if let Some(c)=Cert::decode(&d,scratch)?{if d.directory(c.epoch)?!=p{return Err(EUCLEAN);}if c.epoch>t.epoch{if c.epoch>limit{return Err(EUCLEAN);}let at=(c.epoch-t.epoch-1)as usize;let e=self.epochs.get_mut(at).ok_or(EUCLEAN)?;if e.epoch!=0{return Err(EUCLEAN);}*e=c;}
            else if c.epoch==t.epoch{if c.last()?!=t.member||c.end()?!=t.payload{return Err(EUCLEAN);}}
            else if c.last()?>=t.member||c.end()?>=t.payload{return Err(EUCLEAN);}}}
        let mut gap=false;let mut epoch=t.epoch;let mut member=t.member;let mut cursor=t.payload;let end=plus(t.payload,POOL as u64)?;
        for i in 0..DIRECTORY{let c=*self.epochs.get(i).ok_or(EUCLEAN)?;if c.epoch==0{gap=true;continue;}if gap||c.epoch!=plus(epoch,1)?||c.first!=plus(member,1)?||c.start!=cursor||c.end()?>end{return Err(EUCLEAN);}t.required.matches(t.epoch,c)?;
            if let Some(o)=older{if o.required.epoch>t.epoch{o.required.matches(o.epoch,c)?;}}
            self.load_epoch(io,c,scratch)?;self.epoch_count+=1;epoch=c.epoch;member=c.last()?;cursor=c.end()?;}
        if t.required.epoch>epoch{return Err(EUCLEAN);}
        self.tail.generation.checked_add(self.epoch_count as u64).ok_or(OVERFLOW)?;Ok(())
    }
    fn load_epoch(&mut self,io:&mut impl Io,c:Cert,scratch:&mut[u8])->Res<()>{let d=self.desc;let h=self.header.get_mut(..c.headers*BLOCK).ok_or(EUCLEAN)?;for i in 0..c.headers{io.read(d.payload(plus(c.start,i as u64)?)?,h.get_mut(i*BLOCK..(i+1)*BLOCK).ok_or(EUCLEAN)?)?;}if crc32c(h)!=c.header_crc{return Err(EUCLEAN);}verify_common(&d,h,HEADER_MAGIC)?;if Cert::from_fields(h,c.header_crc,c.fingerprint)?!=c{return Err(EUCLEAN);}zeros(h,104,112)?;zeros(h,120,BASE)?;
        let old=self.count;let mut cursor=plus(c.start,c.headers as u64)?;let mut item=BASE+c.members*MEM_BYTES;let mut found=0usize;
        for i in 0..c.members{let p=BASE+i*MEM_BYTES;let mut r=EMPTY;r.seq=plus(c.first,i as u64)?;r.owner=u64_at(h,p)?;r.owner_seq=u16::try_from(u64_at(h,p+8)?).map_err(|_|EUCLEAN)?;r.off=u64_at(h,p+16)?;r.len=u64_at(h,p+24)?;r.count=u32_at(h,p+32)? as usize;r.payload=cursor;zeros(h,p+36,p+40)?;if r.count==0||r.count>MAX{return Err(EUCLEAN);}found=found.checked_add(r.count).ok_or(OVERFLOW)?;if found>c.data{return Err(EUCLEAN);}
            for k in 0..r.count{*r.targets.get_mut(k).ok_or(EUCLEAN)?=u64_at(h,item)?;*r.checks.get_mut(k).ok_or(EUCLEAN)?=u32_at(h,item+8)?;zeros(h,item+12,item+16)?;if cursor>=c.end()?{return Err(EUCLEAN);}io.read(d.payload(cursor)?,scratch)?;if crc32c(scratch)!=*r.checks.get(k).ok_or(EUCLEAN)?{return Err(EUCLEAN);}cursor=plus(cursor,1)?;item+=ITEM_BYTES;}
            r.validate(&d)?;r.compatible(self.records.get(old..old+i).ok_or(EUCLEAN)?)?;*self.records.get_mut(old+i).ok_or(EUCLEAN)?=r;
        }
        if found!=c.data||cursor!=c.end()?{return Err(EUCLEAN);}zeros(h,item,h.len())?;self.count=old.checked_add(c.members).ok_or(OVERFLOW)?;Ok(())
    }
    pub(crate) fn append(&mut self,_io:&mut impl Io,_owner:u64,_seq:u16,_off:u64,_len:u64,_plan:&[u64],_data:&[u8],_scratch:&mut[u8])->Res<()>{Err(EOPNOTSUPP)} // sync old ABI is intentionally not exposed
    pub(crate) fn append_cached(&mut self,io:&mut impl Io,owner:u64,seq:u16,off:u64,len:u64,plan:&[u64],data:&[u8],scratch:&mut[u8],cache:&mut[u8],pool_batch:bool,fusion:Option<Fusion<'_>>)->Res<()>{let m=EpochMember{owner,owner_seq:seq,off,len,plan,new_data:data};self.append_epoch_cached_fused(io,&[m],scratch,cache,None,pool_batch,fusion)}
    #[cfg(test)]
    pub(crate) fn append_epoch_cached_bundled(&mut self,io:&mut impl Io,members:&[EpochMember<'_>],scratch:&mut[u8],cache:&mut[u8],bundle:Option<&mut[u8]>)->Res<()>{self.append_epoch_cached_fused(io,members,scratch,cache,bundle,false,None)}
    /// A fusion borrows the otherwise idle snapshot and merge workspace under
    /// the live writer lock. It must fit the OLD free ring, without relying on
    /// the tail to be published in this transaction. No disk-format changes.
    pub(crate) fn append_epoch_cached_fused(&mut self,io:&mut impl Io,members:&[EpochMember<'_>],scratch:&mut[u8],cache:&mut[u8],bundle:Option<&mut[u8]>,pool_batch:bool,fusion:Option<Fusion<'_>>)->Res<()>{let n=members.len();if bundle.is_some()||cache.len()!=CACHE||scratch.len()!=BLOCK||!(1..=EPOCH_MAX).contains(&n){return Err(EINVAL);}let total=members.iter().try_fold(0usize,|x,m|x.checked_add(m.plan.len()).ok_or(OVERFLOW))?;if !self.can_admit(n,total)?{return Err(EINVAL);}let occupied=self.occupied()?;let h=header_len(n,total)?;let(epoch,first,start)=self.next()?;let mut c=Cert{epoch,first,start,members:n,data:total,headers:h,total:h+total,header_crc:0,fingerprint:0};c.valid()?;plus(self.tail.generation,self.epoch_count as u64+1)?;plus(epoch,DIRECTORY as u64)?;plus(c.last()?,RECORDS as u64)?;plus(c.end()?,POOL as u64)?;
        let pre_shadow=if fusion.as_ref().is_some_and(|f|f.shadow_only){self.shadow_plan(cache)?}else{None};
        let old=self.count;let old_epochs=self.epoch_count;let mut cursor=plus(start,h as u64)?;
        for(i,m)in members.iter().enumerate(){if m.plan.is_empty()||m.plan.len()>MAX||m.new_data.len()!=m.plan.len().checked_mul(BLOCK).ok_or(OVERFLOW)?{return Err(EINVAL);}let mut r=EMPTY;r.seq=plus(first,i as u64)?;r.owner=m.owner;r.owner_seq=m.owner_seq;r.off=m.off;r.len=m.len;r.count=m.plan.len();r.payload=cursor;r.targets.get_mut(..r.count).ok_or(EINVAL)?.copy_from_slice(m.plan);r.validate(&self.desc)?;r.compatible(self.records.get(old..old+i).ok_or(EUCLEAN)?)?;
            for(k,b)in m.new_data.chunks_exact(BLOCK).enumerate(){*r.checks.get_mut(k).ok_or(EUCLEAN)?=crc32c(b);cache_block_mut(cache,cursor)?.copy_from_slice(b);cursor=plus(cursor,1)?;}*self.records.get_mut(old+i).ok_or(EUCLEAN)?=r;}
        if cursor!=c.end()?{return Err(EUCLEAN);}let header=self.header.get_mut(..h*BLOCK).ok_or(EUCLEAN)?;encode_header(&self.desc,c,self.records.get(old..old+n).ok_or(EUCLEAN)?,header)?;c.header_crc=crc32c(header);for(i,b)in header.chunks_exact(BLOCK).enumerate(){cache_block_mut(cache,plus(start,i as u64)?)?.copy_from_slice(b);}
        c.encode(&self.desc,scratch)?;c.fingerprint=u32_at(scratch,CRC_AT)?;*self.epochs.get_mut(self.epoch_count).ok_or(EUCLEAN)?=c; // draft beyond live count
        // Check the whole draft run and both publication offsets before
        // any HOME I/O. The pooled cache mirrors absolute payload cursors.
        let cert_off=self.desc.directory(epoch)?;
        self.payload_runs(io,cache,c,false)?;
        let (pending_fusion,pending_shadow)=if let Some(f)=fusion {
            if f.shadow_only {
                // The proof ran before constructing the draft; only
                // previously acknowledged suffix, not the new marker.
                // In particular a tail-alone outcome must preserve every
                // prior ACK even if the draft certificate never persists.
                if f.snapshot.ready||f.snapshot.complete||f.snapshot.shadow_ready||f.work.len()!=WORK||f.owned.len()!=CACHE{return Err(EUCLEAN);}
                if let Some(p)=pre_shadow{
                    if p.records>=old||p.epochs>=old_epochs{return Err(EUCLEAN);}
                    let plan=[self.desc.block(p.slot)?,cert_off];if plan[0]>=plan[1]{return Err(EUCLEAN);}
                    let pubbytes=f.work.get_mut(..2*BLOCK).ok_or(EUCLEAN)?;p.tail.encode(&self.desc,pubbytes.get_mut(..BLOCK).ok_or(EUCLEAN)?)?;
                    pubbytes.get_mut(BLOCK..).ok_or(EUCLEAN)?.copy_from_slice(scratch);
                    (None,Some((f,p,plan)))
                }else{(None,None)}
            }else{
            if old==0||old_epochs==0||f.work.len()!=WORK||f.owned.len()!=CACHE{return Err(EINVAL);}
            let prior=*self.pending_epochs()?.last().ok_or(EUCLEAN)?;
            let next_tail=Tail{generation:plus(self.tail.generation,1)?,epoch:prior.epoch,member:prior.last()?,payload:prior.end()?,required:self.tail.required.trim(self.tail.epoch,prior.epoch)?};
            next_tail.follows(self.tail)?;
            let slot=1usize.checked_sub(self.tail_slot).ok_or(EUCLEAN)?;
            let plan=[self.desc.block(slot)?,cert_off];
            if plan[0]==plan[1]||plan[0]>plan[1]{return Err(EUCLEAN);}
            f.snapshot.capture(self,cache,f.owned)?;
            // Store a prevalidated second publication in snapshot-owned
            // header memory, distinct from both live cert and merge work.
            next_tail.encode(&self.desc,f.snapshot.state.header.get_mut(..BLOCK).ok_or(EUCLEAN)?)?;
            // Only completed raw HOME writes. NOT stable yet. Retain the
            // old live prefix and every protected payload until FF2.
            f.snapshot.write_home_merged_blocks(io,f.owned,f.work)?;
            (Some((f,next_tail,slot,plan)),None)
            }
        }else{(None,None)};
        // Exact entire protected payload window only: no tail/cert/HOME.
        // Preflight above checked every run, and the callback must complete
        // all issued I/O before the original, unchanged durability edges.
        if pool_batch&&c.total>MAX {
            io.write_packed_pool(self.desc.block(2+DIRECTORY)?,POOL,c.start,c.total,cache)?;
        }else{self.payload_runs(io,cache,c,true)?;}
        if let Some((f,p,plan))=pending_shadow {
            // Old required suffix already stable before this call, and new
            // payload becomes stable before either publication. Tail and
            // certificate may survive independently in either order.
            io.flush()?;io.write_blocks(&plan,f.work.get(..2*BLOCK).ok_or(EUCLEAN)?)?;io.flush()?;
            self.publish_append(old,n,h,c,occupied);self.apply_shadow(p,true)?;
        }else if let Some((f,next_tail,slot,plan))=pending_fusion {
            // First shared durability edge: both old HOME and new payload
            // complete, then stable. Independent old tail and new cert may
            // persist in either order; every combination is recoverable.
            io.flush()?;f.snapshot.complete=true;
            let pubbytes=f.work.get_mut(..2*BLOCK).ok_or(EUCLEAN)?;
            pubbytes.get_mut(..BLOCK).ok_or(EUCLEAN)?.copy_from_slice(f.snapshot.state.header.get(..BLOCK).ok_or(EUCLEAN)?);
            pubbytes.get_mut(BLOCK..).ok_or(EUCLEAN)?.copy_from_slice(scratch);
            io.write_blocks(&plan,pubbytes)?;io.flush()?;
            // Only after both publications' successful barrier, account
            // physical peak before retiring old; no further persistent I/O.
            self.publish_append(old,n,h,c,occupied);
            self.apply_retired_prefix(next_tail,slot,old,old_epochs)?;
            self.skipped=self.skipped.saturating_add(f.snapshot.skipped);
            f.snapshot.complete=false;
        }else{
            io.publish_redo_marker(cert_off,scratch)?;
            self.publish_append(old,n,h,c,occupied);
        }
        Ok(())
    }
    fn payload_runs(&self,io:&mut impl Io,cache:&[u8],c:Cert,write:bool)->Res<()>{
        let mut cursor=c.start;let mut remaining=c.total;
        while remaining>0{let at=cache_at(cursor);let blocks=remaining.min(MAX).min((CACHE-at)/BLOCK);if blocks==0{return Err(EUCLEAN);}let bytes=blocks*BLOCK;let off=self.desc.payload(cursor)?;let data=cache.get(at..at+bytes).ok_or(EUCLEAN)?;if write{io.write_run(off,data)?;}cursor=plus(cursor,blocks as u64)?;remaining-=blocks;}
        if cursor!=c.end()?{return Err(EUCLEAN);}Ok(())
    }
    fn publish_append(&mut self,old:usize,n:usize,h:usize,c:Cert,occupied:usize){self.count=old+n;self.epoch_count+=1;self.peak_epochs=self.peak_epochs.max(self.epoch_count as u64);self.peak_members=self.peak_members.max(self.count as u64);self.peak_payload=self.peak_payload.max((occupied+c.total)as u64);self.total_epochs=self.total_epochs.saturating_add(1);self.total_headers=self.total_headers.saturating_add(h as u64);self.total_payload=self.total_payload.saturating_add(c.total as u64);}

    pub(crate) fn read_visible(&self,io:&mut impl Io,cache:&[u8],mut off:u64,mut out:&mut[u8])->Res<()>{if cache.len()!=CACHE||plus(off,out.len()as u64)?>self.desc.volume_bytes{return Err(EINVAL);}while !out.is_empty(){let block=off&!(BLOCK as u64-1);let inner=(off-block)as usize;let n=out.len().min(BLOCK-inner);let(part,rest)=out.split_at_mut(n);let mut found=false;for r in self.pending()?.iter().rev(){if let Some(i)=r.plan()?.iter().position(|&x|x==block){let data=cache_block(cache,plus(r.payload,i as u64)?)?;if crc32c(data)!=*r.checks.get(i).ok_or(EUCLEAN)?{return Err(EUCLEAN);}part.copy_from_slice(data.get(inner..inner+n).ok_or(EUCLEAN)?);found=true;break;}}if !found{io.read(off,part)?;}out=rest;off=plus(off,n as u64)?;}Ok(())}
    fn write_cached_home(&self,io:&mut impl Io,cache:&[u8],coalesce:bool)->Res<u64>{self.validate_required_live()?;let records=self.pending()?;for r in records{r.validate_cached(cache)?;}let mut skipped=0;for(i,r)in records.iter().enumerate(){if coalesce&&r.plan()?.iter().all(|t|records.get(i+1..).is_some_and(|suffix|suffix.iter().any(|p|p.plan().is_ok_and(|plan|plan.contains(t))))){skipped+=1;continue;}let mut j=0usize;while j<r.count{let cursor=plus(r.payload,j as u64)?;let at=cache_at(cursor);let n=(r.count-j).min((CACHE-at)/BLOCK);if n==0{return Err(EUCLEAN);}io.write_blocks(r.plan()?.get(j..j+n).ok_or(EUCLEAN)?,cache.get(at..at+n*BLOCK).ok_or(EUCLEAN)?)?;j+=n;}}
        io.flush()?;Ok(skipped)
    }
    // Coverage is over exact rounded physical DATA blocks, but must also
    // match original owner, sequence and logical block. A partial write's
    // postimage is a *full* block with the previous edges already merged.
    #[cfg(test)] // prior partition oracle, kept independent of the new frontier
    fn covers(prefix:&[Record],suffix:&[Record])->Res<bool>{
        let mut all=true;
        for r in prefix{for(i,&target)in r.plan()?.iter().enumerate(){
            let logical=plus(r.off&!(BLOCK as u64-1),(i*BLOCK)as u64)?;let mut covered=false;
            for q in suffix{for(j,&p)in q.plan()?.iter().enumerate(){if target==p{
                let other=plus(q.off&!(BLOCK as u64-1),(j*BLOCK)as u64)?;
                if r.owner!=q.owner||r.owner_seq!=q.owner_seq||logical!=other{return Err(EUCLEAN);}covered=true;
            }}}
            if !covered{all=false;}
        }}Ok(all)
    }
    fn validate_required_live(&self)->Res<()>{
        let need=self.tail.required.count(self.tail.epoch)?;let epochs=self.pending_epochs()?;
        if need>epochs.len(){return Err(EUCLEAN);}
        for (i,c) in epochs.iter().take(need).enumerate(){if c.epoch!=plus(self.tail.epoch,(i+1)as u64)?{return Err(EUCLEAN);}self.tail.required.matches(self.tail.epoch,*c)?;}
        Ok(())
    }
    fn validate_shadow_material(&mut self,cache:&[u8])->Res<()>{
        if cache.len()!=CACHE{return Err(EINVAL);}self.validate_required_live()?;let d=self.desc;let records=self.records.get(..self.count).ok_or(EUCLEAN)?;let epochs=self.epochs.get(..self.epoch_count).ok_or(EUCLEAN)?;
        let mut at=0usize;for c in epochs{
            let end=at.checked_add(c.members).ok_or(OVERFLOW)?;let rs=records.get(at..end).ok_or(EUCLEAN)?;let h=self.header.get_mut(..c.headers*BLOCK).ok_or(EUCLEAN)?;
            encode_header(&d,*c,rs,h)?;if crc32c(h)!=c.header_crc{return Err(EUCLEAN);}
            for(i,b)in h.chunks_exact(BLOCK).enumerate(){if cache_block(cache,plus(c.start,i as u64)?)?!=b{return Err(EUCLEAN);}}
            for r in rs{r.validate_cached(cache)?;}
            // Independently recompute the canonical marker fingerprint.
            let marker=self.header.get_mut(..BLOCK).ok_or(EUCLEAN)?;c.encode(&d,marker)?;if u32_at(marker,CRC_AT)?!=c.fingerprint{return Err(EUCLEAN);}
            at=end;
        }if at!=self.count{return Err(EUCLEAN);}Ok(())
    }
    // For each target let L be the latest *complete epoch's* index.
    // Retiring prefix [0,e) is safe exactly when every target has L>=e:
    // if L<e, its last image would disappear; conversely every retired
    // image has a retained latest image. Hence maximal e=min(L).
    // Reverse scan observes each L on first insertion. All same-physical
    // occurrences must bind the identical owner+sequence+rounded logical
    // block (even if no retirement is possible). Do not use any draft.
    // Work is bounded by 256 live data blocks, and owned by heap State.
    fn covered_prefix(&mut self)->Res<(usize,usize)>{
        let records=self.records.get(..self.count).ok_or(EUCLEAN)?;
        let epochs=self.epochs.get(..self.epoch_count).ok_or(EUCLEAN)?;
        if epochs.len()<2{return Ok((0,0));}
        let mut end=records.len();let mut used=0usize;let mut total=0usize;
        let mut frontier=None;
        for (e,c) in epochs.iter().enumerate().rev(){
            c.valid()?;
            let start=end.checked_sub(c.members).ok_or(EUCLEAN)?;
            let mut data=0usize;
            for r in records.get(start..end).ok_or(EUCLEAN)?{
                if r.count==0{return Err(EUCLEAN);}
                data=data.checked_add(r.count).ok_or(OVERFLOW)?;
                for (i,&target) in r.plan()?.iter().enumerate(){
                    let logical=plus(r.off&!(BLOCK as u64-1),(i*BLOCK)as u64)?;
                    if let Some(item)=self.coverage.get(..used).ok_or(EUCLEAN)?.iter().find(|x|x.target==target){
                        if item.owner!=r.owner||item.owner_seq!=r.owner_seq||item.logical!=logical{return Err(EUCLEAN);}
                    }else{
                        *self.coverage.get_mut(used).ok_or(EUCLEAN)?=CoverItem{target,owner:r.owner,logical,owner_seq:r.owner_seq};
                        used+=1;
                        frontier=Some((e,start));
                    }
                }
            }
            if data!=c.data{return Err(EUCLEAN);}
            total=total.checked_add(data).ok_or(OVERFLOW)?;
            if total>FINAL_MAX{return Err(EUCLEAN);}
            end=start;
        }
        if end!=0||used==0{return Err(EUCLEAN);}
        frontier.ok_or(EUCLEAN)
    }
    fn shadow_plan(&mut self,cache:&[u8])->Res<Option<ShadowPlan>>{
        if cache.len()!=CACHE{return Err(EINVAL);}if self.epoch_count<2{return Ok(None);}
        let(e,n)=self.covered_prefix()?;if e==0{return Ok(None);}if n==0||n>=self.count{return Err(EUCLEAN);}
        self.validate_shadow_material(cache)?;
        let all=self.pending_epochs()?;let last=*all.get(e-1).ok_or(EUCLEAN)?;let req=Required::from_suffix(all.get(e..).ok_or(EUCLEAN)?)?;
        let tail=Tail{generation:plus(self.tail.generation,1)?,epoch:last.epoch,member:last.last()?,payload:last.end()?,required:req};tail.follows(self.tail)?;
        let blocks=self.pending()?.get(..n).ok_or(EUCLEAN)?.iter().try_fold(0usize,|x,r|x.checked_add(r.count).ok_or(OVERFLOW))?;
        let slot=1usize.checked_sub(self.tail_slot).ok_or(EUCLEAN)?;self.desc.block(slot)?;
        Ok(Some(ShadowPlan{tail,slot,records:n,epochs:e,blocks}))
    }
    // Entire retirement prefix is already superseded by independently
    // acknowledged durable suffix. No HOME write/flush is necessary; the
    // alternate tail's witness is the only publication, then durable FF.
    // Never call with a prepared/in-flight ordinary checkpoint.
    pub(crate) fn shadow_retire(&mut self,io:&mut impl Io,cache:&[u8],scratch:&mut[u8])->Res<bool>{self.shadow_retire_for(io,cache,scratch,None)}
    pub(crate) fn shadow_retire_for(&mut self,io:&mut impl Io,cache:&[u8],scratch:&mut[u8],admit:Option<(usize,usize)>)->Res<bool>{
        if scratch.len()!=BLOCK{return Err(EINVAL);}let Some(p)=self.shadow_plan(cache)? else{return Ok(false);};
        if let Some((members,data))=admit{
            // Don't pay a redundant tail FF if, even after this exact
            // retirement, the caller still needs a normal full drain.
            let h=header_len(members,data)?;
            let occupied=usize::try_from(self.next()?.2.checked_sub(p.tail.payload).ok_or(EUCLEAN)?).map_err(|_|OVERFLOW)?;
            if self.epoch_count-p.epochs>=DIRECTORY||self.count.checked_sub(p.records).ok_or(EUCLEAN)?.checked_add(members).ok_or(OVERFLOW)?>RECORDS||occupied.checked_add(h+data).ok_or(OVERFLOW)?>POOL{return Ok(false);}
        }
        p.tail.encode(&self.desc,scratch)?;io.write(self.desc.block(p.slot)?,scratch)?;io.flush()?;
        self.apply_shadow(p,false)?;Ok(true)
    }
    fn apply_shadow(&mut self,p:ShadowPlan,fused:bool)->Res<()>{
        self.apply_retired_prefix(p.tail,p.slot,p.records,p.epochs)?;self.shadow_retires=self.shadow_retires.saturating_add(1);self.shadow_blocks=self.shadow_blocks.saturating_add(p.blocks as u64);if fused{self.shadow_fusions=self.shadow_fusions.saturating_add(1);}Ok(())
    }
    fn retire_prefix(&mut self,io:&mut impl Io,scratch:&mut[u8],epochs:usize)->Res<()>{if epochs==0||epochs>self.epoch_count||scratch.len()!=BLOCK{return Err(EINVAL);}self.validate_required_live()?;let prefix=self.pending_epochs()?.get(..epochs).ok_or(EUCLEAN)?;let n=prefix.iter().try_fold(0usize,|x,c|x.checked_add(c.members).ok_or(OVERFLOW))?;if n>self.count{return Err(EUCLEAN);}let c=*prefix.last().ok_or(EUCLEAN)?;let t=Tail{generation:plus(self.tail.generation,1)?,epoch:c.epoch,member:c.last()?,payload:c.end()?,required:self.tail.required.trim(self.tail.epoch,c.epoch)?};t.follows(self.tail)?;let slot=1-self.tail_slot;t.encode(&self.desc,scratch)?;io.write(self.desc.block(slot)?,scratch)?;io.flush()?;
        self.apply_retired_prefix(t,slot,n,epochs)
    }
    fn apply_retired_prefix(&mut self,t:Tail,slot:usize,n:usize,epochs:usize)->Res<()>{
        if n>self.count||epochs>self.epoch_count{return Err(EUCLEAN);}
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
pub(crate) struct Snapshot{state:State,ready:bool,complete:bool,shadow_ready:bool,shadow:ShadowPlan,skipped:u64,omitted:u64,batches:u64,final_plan:[HomeItem;FINAL_MAX]}
/// Mount-owned disjoint initialized buffers, no alias to live CACHE or draft.
pub(crate) struct Fusion<'a>{pub snapshot:&'a mut Snapshot,pub owned:&'a mut[u8],pub work:&'a mut[u8],pub shadow_only:bool}
impl Snapshot{
    #[cfg(test)]fn empty(d:Desc)->Self{Self{state:State::empty(d),ready:false,complete:false,shadow_ready:false,shadow:EMPTY_SHADOW_PLAN,skipped:0,omitted:0,batches:0,final_plan:[EMPTY_HOME;FINAL_MAX]}}
    pub(crate) fn limit(&self)->u64{self.state.desc.volume_bytes}
    pub(crate) fn merged_omitted(&self)->u64{self.omitted}
    pub(crate) fn merged_batches(&self)->u64{self.batches}
    pub(crate) fn capture(&mut self,live:&State,cache:&[u8],owned:&mut[u8])->Res<()>{self.capture_mode(live,cache,owned,false)}
    pub(crate) fn capture_shadow(&mut self,live:&State,cache:&[u8],owned:&mut[u8])->Res<()>{self.capture_mode(live,cache,owned,true)}
    fn capture_mode(&mut self,live:&State,cache:&[u8],owned:&mut[u8],full:bool)->Res<()>{
        if self.ready||self.complete||self.shadow_ready||live.count==0||cache.len()!=CACHE||owned.len()!=CACHE{return Err(EINVAL);}
        live.validate_required_live()?;
        self.state.desc=live.desc;self.state.tail=live.tail;self.state.tail_slot=live.tail_slot;self.state.count=live.count;self.state.epoch_count=live.epoch_count;
        self.state.records.copy_from_slice(&live.records);self.state.epochs.copy_from_slice(&live.epochs);
        if full{
            // Capture the exact occupied protected pool, including every
            // header. At most two independent modulo spans. No live cache
            // borrow after unlocking; later drafts occupy old-free cells.
            let start=cache_at(live.tail.payload);let bytes=live.occupied()?.checked_mul(BLOCK).ok_or(OVERFLOW)?;
            if bytes==0||bytes>CACHE{return Err(EUCLEAN);}let first=bytes.min(CACHE-start);let second=bytes-first;
            if first==0||second>start{return Err(EUCLEAN);}
            let a=owned.get_mut(start..start+first).ok_or(EUCLEAN)?;let b=cache.get(start..start+first).ok_or(EUCLEAN)?;
            if a.len()!=b.len(){return Err(EUCLEAN);}a.copy_from_slice(b);
            let a=owned.get_mut(..second).ok_or(EUCLEAN)?;let b=cache.get(..second).ok_or(EUCLEAN)?;
            if a.len()!=b.len(){return Err(EUCLEAN);}a.copy_from_slice(b);
        }else{
            for r in live.pending()?{let mut j=0;while j<r.count{let at=cache_at(plus(r.payload,j as u64)?);let n=(r.count-j).min((CACHE-at)/BLOCK);if n==0{return Err(EUCLEAN);}let bytes=n*BLOCK;owned.get_mut(at..at+bytes).ok_or(EUCLEAN)?.copy_from_slice(cache.get(at..at+bytes).ok_or(EUCLEAN)?);j+=n;}}
        }
        self.skipped=0;self.omitted=0;self.batches=0;self.shadow=EMPTY_SHADOW_PLAN;self.ready=true;Ok(())
    }
    // Entire expensive coverage/material proof runs on the immutable
    // private snapshot, with no live State/cache borrow and no I/O.
    // No coverage leaves the same snapshot ready for ordinary HOME.
    pub(crate) fn shadow_prepare(&mut self,owned:&[u8])->Res<bool>{
        if !self.ready||self.complete||self.shadow_ready||owned.len()!=CACHE{return Err(EINVAL);}
        match self.state.shadow_plan(owned){
            Ok(Some(p))=>{self.shadow=p;self.shadow_ready=true;self.ready=false;Ok(true)},
            Ok(None)=>Ok(false),
            Err(e)=>{self.ready=false;self.shadow=EMPTY_SHADOW_PLAN;Err(e)},
        }
    }
    fn captured_matches(&self,live:&State)->Res<()>{
        let n=self.state.count;let e=self.state.epoch_count;
        if n==0||e==0||live.desc!=self.state.desc||live.tail!=self.state.tail||live.tail_slot!=self.state.tail_slot||live.pending()?.get(..n)!=Some(self.state.pending()?)||live.pending_epochs()?.get(..e)!=Some(self.state.pending_epochs()?){return Err(EUCLEAN);}Ok(())
    }
    // Worker relocks the serializer before this call. Compare *all* captured
    // records/epochs, including every retained covering suffix, not merely
    // the retiring prefix. Later ordinary appends can extend but never
    // overwrite/reuse any captured protected cells while tail unchanged.
    pub(crate) fn shadow_retire(&mut self,live:&mut State,io:&mut impl Io,scratch:&mut[u8])->Res<()>{
        if self.ready||self.complete||!self.shadow_ready||scratch.len()!=BLOCK{return Err(EUCLEAN);}
        self.captured_matches(live)?;live.validate_required_live()?;let p=self.shadow;
        if p.records==0||p.records>=self.state.count||p.epochs==0||p.epochs>=self.state.epoch_count||p.slot!=1usize.checked_sub(live.tail_slot).ok_or(EUCLEAN)?{return Err(EUCLEAN);}
        let epochs=self.state.pending_epochs()?;let prefix=epochs.get(..p.epochs).ok_or(EUCLEAN)?;let last=*prefix.last().ok_or(EUCLEAN)?;
        let n=prefix.iter().try_fold(0usize,|x,c|x.checked_add(c.members).ok_or(OVERFLOW))?;
        let blocks=self.state.pending()?.get(..p.records).ok_or(EUCLEAN)?.iter().try_fold(0usize,|x,r|x.checked_add(r.count).ok_or(OVERFLOW))?;
        let req=Required::from_suffix(epochs.get(p.epochs..).ok_or(EUCLEAN)?)?;
        if n!=p.records||blocks!=p.blocks||p.tail.epoch!=last.epoch||p.tail.member!=last.last()?||p.tail.payload!=last.end()?||p.tail.required!=req{return Err(EUCLEAN);}
        p.tail.follows(live.tail)?;let off=live.desc.block(p.slot)?;p.tail.encode(&live.desc,scratch)?;
        // Consume readiness before attempting durable publication. Caller
        // latches any ambiguous error; no reuse or retry on failed mount.
        self.shadow_ready=false;io.write(off,scratch)?;io.flush()?;
        live.apply_shadow(p,false)?;self.shadow=EMPTY_SHADOW_PLAN;Ok(())
    }
    pub(crate) fn write_home(&mut self,io:&mut impl Io,owned:&[u8],coalesce:bool)->Res<()>{if !self.ready||self.complete||self.shadow_ready{return Err(EINVAL);}self.ready=false;self.skipped=self.state.write_cached_home(io,owned,coalesce)?;self.complete=true;Ok(())}
    pub(crate) fn write_home_merged(&mut self,io:&mut impl Io,owned:&[u8],work:&mut[u8])->Res<()>{self.write_home_merged_blocks(io,owned,work)?;io.flush()?;self.complete=true;Ok(())}
    /// Completion-only phase; `complete` remains false until a successful
    /// durability barrier. Ordinary retirement never accepts this alone.
    fn write_home_merged_blocks(&mut self,io:&mut impl Io,owned:&[u8],work:&mut[u8])->Res<()>{if !self.ready||self.complete||self.shadow_ready||owned.len()!=CACHE||work.len()!=WORK{return Err(EINVAL);}self.ready=false;let records=self.state.pending()?;let mut total=0usize;for r in records{r.validate_cached(owned)?;total=total.checked_add(r.count).ok_or(OVERFLOW)?;}if total==0||total>FINAL_MAX{return Err(EUCLEAN);}let mut used=0usize;let mut skipped=0u64;for r in records.iter().rev(){let before=used;for(i,&target)in r.plan()?.iter().enumerate(){if self.final_plan.get(..used).ok_or(EUCLEAN)?.iter().any(|x|x.target==target){continue;}*self.final_plan.get_mut(used).ok_or(EUCLEAN)?=HomeItem{target,source:plus(r.payload,i as u64)?};used+=1;}if used==before{skipped+=1;}}
        // Independent source cursor survives pool wrap. Sort exact unique
        // home targets; bounded completion groups, snapshot-only data.
        for i in 1..used{let item=*self.final_plan.get(i).ok_or(EUCLEAN)?;let mut j=i;while j>0&&self.final_plan.get(j-1).ok_or(EUCLEAN)?.target>item.target{let before=*self.final_plan.get(j-1).ok_or(EUCLEAN)?;*self.final_plan.get_mut(j).ok_or(EUCLEAN)?=before;j-=1;}*self.final_plan.get_mut(j).ok_or(EUCLEAN)?=item;}
        let mut at=0usize;let mut plan=[0u64;MAX];while at<used{let n=(used-at).min(MAX);for i in 0..n{let item=self.final_plan.get(at+i).ok_or(EUCLEAN)?;*plan.get_mut(i).ok_or(EUCLEAN)?=item.target;work.get_mut(i*BLOCK..(i+1)*BLOCK).ok_or(EUCLEAN)?.copy_from_slice(cache_block(owned,item.source)?);}io.write_blocks(plan.get(..n).ok_or(EUCLEAN)?,work.get(..n*BLOCK).ok_or(EUCLEAN)?)?;at+=n;}
        self.skipped=skipped;self.omitted=(total-used)as u64;self.batches=used.div_ceil(MAX)as u64;Ok(())
    }
    pub(crate) fn retire(&mut self,live:&mut State,io:&mut impl Io,scratch:&mut[u8])->Res<()>{let e=self.state.epoch_count;if self.ready||!self.complete||self.shadow_ready{return Err(EUCLEAN);}self.captured_matches(live)?;self.complete=false;live.retire_prefix(io,scratch,e)?;live.skipped=live.skipped.saturating_add(self.skipped);Ok(())}
}

#[cfg(test)]
mod tests{
use super::*;
use std::{collections::{BTreeMap,BTreeSet},vec,vec::Vec};
#[derive(Clone,Copy)]enum Cut{Before,After,Torn}
#[derive(Clone)]struct Sim{live:BTreeMap<u64,Vec<u8>>,durable:BTreeMap<u64,Vec<u8>>,step:usize,fail:Option<(usize,Cut)>,eager:bool,reverse:bool,complete_all:bool}
impl Sim{
 fn new()->Self{Self{live:BTreeMap::new(),durable:BTreeMap::new(),step:0,fail:None,eager:false,reverse:false,complete_all:false}}
 fn cut(&mut self)->Option<Cut>{self.step+=1;self.fail.and_then(|(i,c)|(i==self.step).then_some(c))}
 fn crash(mut self)->Self{self.live=self.durable.clone();self.step=0;self.fail=None;self}
 fn block(&self,p:u64)->Vec<u8>{self.live.get(&p).cloned().unwrap_or_else(||vec![0;BLOCK])}
 fn arm(&mut self,i:usize,c:Cut){self.step=0;self.fail=Some((i,c));}
}
impl Io for Sim{
 fn read(&mut self,p:u64,b:&mut[u8])->Res<()>{if p%BLOCK as u64!=0||b.len()!=BLOCK{return Err(EINVAL);}b.copy_from_slice(&self.block(p));Ok(())}
 fn write(&mut self,p:u64,b:&[u8])->Res<()>{if p%BLOCK as u64!=0||b.len()!=BLOCK{return Err(EINVAL);}match self.cut(){Some(Cut::Before)=>Err(EIO),Some(Cut::After)=>{self.live.insert(p,b.to_vec());self.durable.insert(p,b.to_vec());Err(EIO)},Some(Cut::Torn)=>{let mut old=self.durable.get(&p).cloned().unwrap_or_else(||vec![0;BLOCK]);old[..BLOCK/2].copy_from_slice(&b[..BLOCK/2]);self.durable.insert(p,old);self.live.insert(p,b.to_vec());Err(EIO)},None=>{self.live.insert(p,b.to_vec());if self.eager{self.durable.insert(p,b.to_vec());}Ok(())}}}
 fn write_packed_pool(&mut self,base:u64,pool:usize,start:u64,count:usize,cache:&[u8])->Res<()>{if pool!=POOL||count<=MAX||count>pool||cache.len()!=CACHE{return Err(EINVAL);}let mut rc=Ok(());for k in 0..count{let i=if self.reverse{count-1-k}else{k};let idx=((start+i as u64)%pool as u64)as usize;if let Err(e)=self.write(base+idx as u64*BLOCK as u64,&cache[idx*BLOCK..(idx+1)*BLOCK]){if !self.complete_all{return Err(e);}rc=Err(e);}}rc}
 fn write_blocks(&mut self,plan:&[u64],data:&[u8])->Res<()>{if plan.is_empty()||plan.len()*BLOCK!=data.len(){return Err(EINVAL);}for k in 0..plan.len(){let i=if self.reverse{plan.len()-1-k}else{k};self.write(plan[i],&data[i*BLOCK..(i+1)*BLOCK])?;}Ok(())}
 fn flush(&mut self)->Res<()>{match self.cut(){Some(Cut::Before)=>Err(EIO),Some(Cut::After)=>{self.durable=self.live.clone();Err(EIO)},Some(Cut::Torn)=>{if let Some((&p,b))=self.live.iter().find(|(p,b)|self.durable.get(p)!=Some(*b)){let mut old=self.durable.get(&p).cloned().unwrap_or_else(||vec![0;BLOCK]);old[..BLOCK/2].copy_from_slice(&b[..BLOCK/2]);self.durable.insert(p,old);}Err(EIO)},None=>{self.durable=self.live.clone();Ok(())}}}
}
fn desc()->Desc{Desc{base:4*1024*1024,volume_bytes:16*1024*1024,serial:37,number:77,sequence:1}}
fn home(i:usize,k:usize)->u64{256*1024+(((i*MAX+k)*17)%257*BLOCK)as u64}
fn fixture()->(Sim,State,Vec<u8>){let mut io=Sim::new();let d=desc();let mut j=State::empty(d);j.open_mode(&mut io,d,true,true,&mut vec![0;BLOCK]).unwrap();io.step=0;(io,j,vec![0;CACHE])}
fn reopen(io:&mut Sim)->Res<State>{let d=desc();let mut j=State::empty(d);j.open_mode(io,d,false,true,&mut vec![0;BLOCK])?;Ok(j)}
fn group(j:&mut State,io:&mut impl Io,cache:&mut[u8],n:usize,counts:&[usize],step:u8)->Res<()>{group_inner(j,io,cache,n,counts,step,None)}
fn group_inner(j:&mut State,io:&mut impl Io,cache:&mut[u8],n:usize,counts:&[usize],step:u8,fusion:Option<Fusion<'_>>)->Res<()>{let plans:Vec<Vec<u64>>=(0..n).map(|i|(0..counts[i]).map(|k|home(i,k)).collect()).collect();let data:Vec<Vec<u8>>=(0..n).map(|i|vec![step.wrapping_add(i as u8);counts[i]*BLOCK]).collect();let members:Vec<EpochMember<'_>>=(0..n).map(|i|EpochMember{owner:90+i as u64,owner_seq:1,off:0,len:(counts[i]*BLOCK)as u64,plan:&plans[i],new_data:&data[i]}).collect();j.append_epoch_cached_fused(io,&members,&mut vec![0;BLOCK],cache,None,false,fusion)}
fn verify(io:&Sim,n:usize,counts:&[usize],step:u8){for i in 0..n{for k in 0..counts[i]{assert_eq!(io.block(home(i,k)),vec![step.wrapping_add(i as u8);BLOCK]);}}}
fn settle(mut io:Sim)->Sim{let mut j=reopen(&mut io).unwrap();j.recover_all(&mut io,&mut vec![0;WORK],&mut vec![0;BLOCK]).unwrap();assert_eq!(j.count(),0);io}
#[test]fn packed_kernel_max_and_exact_capacity(){let(mut io,mut j,mut c)=fixture();let sizes=[32;8];assert_eq!(BYTES,274*BLOCK as u64);assert_eq!(CACHE,258*BLOCK);group(&mut j,&mut io,&mut c,8,&sizes,10).unwrap();assert_eq!((j.count,j.epoch_count,j.occupied().unwrap(),io.step),(8,1,258,261));assert!(!j.can_admit(1,1).unwrap());let mut raw=io.crash();let j2=reopen(&mut raw).unwrap();assert_eq!((j2.count,j2.epoch_count),(8,1));let io=settle(raw);verify(&io,8,&sizes,10);}
#[test]fn packed_kernel_wrapped_payload_all_append_cuts(){let(mut io,mut j,mut cache)=fixture();let prior=[32,32,32,32,32,32,32,30];group(&mut j,&mut io,&mut cache,8,&prior,3).unwrap();j.checkpoint_cached(&mut io,&cache,&mut vec![0;BLOCK],true).unwrap();assert_eq!(j.tail.payload,256);let base=io.crash();let next=[1;8];let mut cuts=0;for eager in [false,true]{let mut c=base.clone();let mut z=reopen(&mut c).unwrap();c.step=0;c.eager=eager;group(&mut z,&mut c,&mut vec![0;CACHE],8,&next,31).unwrap();assert_eq!(c.step,12);for i in 1..=c.step{for cut in [Cut::Before,Cut::After,Cut::Torn]{cuts+=1;let mut t=base.clone();let mut z=reopen(&mut t).unwrap();t.eager=eager;t.arm(i,cut);assert_eq!(group(&mut z,&mut t,&mut vec![0;CACHE],8,&next,31),Err(EIO));let mut t=t.crash();let z=reopen(&mut t).unwrap();let n=z.count();assert!(n==0||n==8);let t=settle(t);verify(&t,8,&next,if n==0{3}else{31});}}}std::println!("actual packed kernel wrapped append cuts={cuts}");}
#[test]fn packed_kernel_14_epochs_and_concurrent_snapshot_suffix(){let(mut io,mut j,mut cache)=fixture();let sizes=[1;8];for i in 0..7{group(&mut j,&mut io,&mut cache,8,&sizes,10+i).unwrap();}assert_eq!((j.count(),j.epoch_count,j.occupied().unwrap()),(56,7,63));assert!(j.should_checkpoint(false).unwrap());let mut s=Snapshot::empty(desc());let mut owned=vec![0;CACHE];s.capture(&j,&cache,&mut owned).unwrap();for i in 0..7{group(&mut j,&mut io,&mut cache,8,&sizes,20+i).unwrap();}assert_eq!((j.count(),j.epoch_count,j.occupied().unwrap()),(112,14,126));assert!(!j.can_admit(1,1).unwrap());s.write_home_merged(&mut io,&owned,&mut vec![0;WORK]).unwrap();verify(&io,8,&sizes,16);assert_eq!((s.merged_omitted(),s.merged_batches()),(48,1));let mut out=vec![0;BLOCK];j.read_visible(&mut io,&cache,home(0,0),&mut out).unwrap();assert_eq!(out,vec![26;BLOCK]);s.retire(&mut j,&mut io,&mut vec![0;BLOCK]).unwrap();assert_eq!((j.count(),j.epoch_count,j.tail.epoch,j.tail.member),(56,7,7,56));let io=settle(io.crash());verify(&io,8,&sizes,26);}
#[test]fn packed_kernel_highwater_exact_triggers(){let(mut io,mut j,mut c)=fixture();let sizes=[1;8];for i in 0..12{group(&mut j,&mut io,&mut c,8,&sizes,10+i).unwrap();assert_eq!(j.should_checkpoint(false).unwrap(),i>=6);assert_eq!(j.should_checkpoint(true).unwrap(),i>=11);}assert!(j.can_admit(8,8).unwrap());let(mut io,mut j,mut c)=fixture();group(&mut j,&mut io,&mut c,6,&[32;8],10).unwrap();assert_eq!(j.occupied().unwrap(),193);assert!(j.should_checkpoint(true).unwrap());}
fn live_cache(io:&Sim)->Vec<u8>{let d=desc();let mut b=vec![0;CACHE];for i in 0..POOL{b[i*BLOCK..(i+1)*BLOCK].copy_from_slice(&io.block(d.payload(i as u64).unwrap()));}b}
fn fuse_group(j:&mut State,io:&mut impl Io,cache:&mut[u8],n:usize,counts:&[usize],step:u8)->Res<()>{let mut snap=Snapshot::empty(desc());let mut owned=vec![0;CACHE];let mut work=vec![0;WORK];group_inner(j,io,cache,n,counts,step,Some(Fusion{snapshot:&mut snap,owned:&mut owned,work:&mut work,shadow_only:false}))}
#[test]fn packed_kernel_fused_four_publication_outcomes(){let(mut io,mut j,mut c)=fixture();let sizes=[1;8];for i in 0..5{group(&mut j,&mut io,&mut c,8,&sizes,10+i).unwrap();}let base=io.crash();let mut cases=BTreeSet::new();let mut cuts=0;for eager in [false,true]{for reverse in [false,true]{let mut t=base.clone();let mut z=reopen(&mut t).unwrap();let mut cache=live_cache(&t);t.eager=eager;t.reverse=reverse;t.step=0;fuse_group(&mut z,&mut t,&mut cache,8,&sizes,55).unwrap();assert_eq!((t.step,z.tail.member,z.count,z.epoch_count,z.retire_calls),(21,40,8,1,1));verify(&t,8,&sizes,14);let mut out=vec![0;BLOCK];z.read_visible(&mut t,&cache,home(0,0),&mut out).unwrap();assert_eq!(out,vec![55;BLOCK]);verify(&settle(t.crash()),8,&sizes,55);
 for i in 1..=21{for cut in [Cut::Before,Cut::After,Cut::Torn]{cuts+=1;let mut t=base.clone();let mut z=reopen(&mut t).unwrap();let mut cache=live_cache(&t);t.eager=eager;t.reverse=reverse;t.arm(i,cut);assert_eq!(fuse_group(&mut z,&mut t,&mut cache,8,&sizes,55),Err(EIO));let mut t=t.crash();let r=reopen(&mut t).unwrap();let a=r.tail.member+r.count as u64;assert!([0,40].contains(&r.tail.member)&&[40,48].contains(&a));cases.insert((r.tail.member,a));verify(&settle(t),8,&sizes,if a==48{55}else{14});}}}}
 assert_eq!(cases,BTreeSet::from([(0,40),(0,48),(40,40),(40,48)]));std::println!("actual packed fused four outcomes, cut count={cuts}");}
#[test]fn packed_kernel_fused_warm_each_lone_publication(){let(mut io,mut j,mut c)=fixture();let sizes=[1;8];for i in 0..7{group(&mut j,&mut io,&mut c,8,&sizes,10+i).unwrap();}let base=io.crash();for reverse in [false,true]{let mut t=base.clone();let mut z=reopen(&mut t).unwrap();let mut cache=live_cache(&t);t.reverse=reverse;t.arm(20,Cut::Before);assert_eq!(fuse_group(&mut z,&mut t,&mut cache,8,&sizes,55),Err(EIO));let mut f=t.clone();let mut r=reopen(&mut f).unwrap();f.arm(1,Cut::Before);assert_eq!(r.recover_all(&mut f,&mut vec![0;WORK],&mut vec![0;BLOCK]),Err(EIO));verify(&settle(f.crash()),8,&sizes,16);let mut r=reopen(&mut t).unwrap();assert_eq!((r.tail.member,r.tail.member+r.count as u64),if reverse{(0,64)}else{(56,56)});t.step=0;t.fail=None;r.recover_all(&mut t,&mut vec![0;WORK],&mut vec![0;BLOCK]).unwrap();verify(&t,8,&sizes,if reverse{55}else{16});group(&mut r,&mut t,&mut vec![0;CACHE],8,&sizes,88).unwrap();verify(&settle(t.crash()),8,&sizes,88);}}
#[test]fn packed_kernel_fusion_cannot_spend_retiring_slots(){let(mut io,mut j,mut c)=fixture();let sizes=[1;8];for i in 0..14{group(&mut j,&mut io,&mut c,8,&sizes,10+i).unwrap();}io.step=0;assert_eq!(fuse_group(&mut j,&mut io,&mut c,8,&sizes,55),Err(EINVAL));assert_eq!(io.step,0);assert_eq!((j.count,j.epoch_count),(112,14));verify(&settle(io.crash()),8,&sizes,23);}
fn pool_group(j:&mut State,io:&mut impl Io,cache:&mut[u8],n:usize,counts:&[usize],step:u8)->Res<()>{let plans:Vec<Vec<u64>>=(0..n).map(|i|(0..counts[i]).map(|k|home(i,k)).collect()).collect();let data:Vec<Vec<u8>>=(0..n).map(|i|vec![step.wrapping_add(i as u8);counts[i]*BLOCK]).collect();let members:Vec<EpochMember<'_>>=(0..n).map(|i|EpochMember{owner:90+i as u64,owner_seq:1,off:0,len:(counts[i]*BLOCK)as u64,plan:&plans[i],new_data:&data[i]}).collect();j.append_epoch_cached_fused(io,&members,&mut vec![0;BLOCK],cache,None,true,None)}
#[test]fn packed_kernel_pool_batch_wrap_all_cuts(){let(mut io,mut j,mut c)=fixture();let prior=[32,32,32,32,32,32,32,30];group(&mut j,&mut io,&mut c,8,&prior,3).unwrap();j.checkpoint_cached(&mut io,&c,&mut vec![0;BLOCK],true).unwrap();assert_eq!(j.tail.payload,256);let base=io.crash();let next=[4;8];let mut cuts=0;for eager in [false,true]{for reverse in [false,true]{let mut t=base.clone();let mut z=reopen(&mut t).unwrap();t.eager=eager;t.reverse=reverse;t.step=0;pool_group(&mut z,&mut t,&mut vec![0;CACHE],8,&next,55).unwrap();assert_eq!(t.step,36);verify(&settle(t.crash()),8,&next,55);for i in 1..=36{for cut in [Cut::Before,Cut::After,Cut::Torn]{cuts+=1;let mut t=base.clone();let mut z=reopen(&mut t).unwrap();t.eager=eager;t.reverse=reverse;t.arm(i,cut);assert_eq!(pool_group(&mut z,&mut t,&mut vec![0;CACHE],8,&next,55),Err(EIO));let mut t=t.crash();let r=reopen(&mut t).unwrap();assert!([0,8].contains(&r.count()));let v=if r.count()==8{55}else{3};verify(&settle(t),8,&next,v);}}}}std::println!("packed pool batch wrap cut cases={cuts}");}
#[test]fn packed_kernel_pool_batch_all_completed_after_error_no_cert(){let sizes=[4;8];for reverse in [false,true]{for fault in [1,17,33]{let(mut io,mut j,mut c)=fixture();io.reverse=reverse;io.eager=true;io.complete_all=true;io.arm(fault,Cut::Before);assert_eq!(pool_group(&mut j,&mut io,&mut c,8,&sizes,73),Err(EIO));assert_eq!(io.step,33);assert_eq!(j.count(),0);let mut raw=io.crash();assert_eq!(reopen(&mut raw).unwrap().count(),0);let r=settle(raw);for i in 0..8{for k in 0..4{assert_eq!(r.block(home(i,k)),vec![0;BLOCK]);}}}}}
#[test]fn packed_kernel_pool_batch_max258(){let(mut io,mut j,mut c)=fixture();let counts=[32;8];io.reverse=true;pool_group(&mut j,&mut io,&mut c,8,&counts,70).unwrap();assert_eq!((j.count,j.occupied().unwrap(),io.step),(8,258,261));assert!(!j.can_admit(1,1).unwrap());verify(&settle(io.crash()),8,&counts,70);}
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


fn shadow_member(j:&mut State,io:&mut impl Io,cache:&mut[u8],owner:u64,seq:u16,off:u64,len:usize,plan:&[u64],data:&[u8])->Res<()>{
    let m=EpochMember{owner,owner_seq:seq,off,len:len as u64,plan,new_data:data};
    j.append_epoch_cached_bundled(io,&[m],&mut vec![0;BLOCK],cache,None)
}
#[test]
fn shadow_standalone_exact_tail_and_all_recovery_recuts(){
    let(mut io,mut j,mut c)=fixture();let sizes=[1;8];
    for i in 0..4{group(&mut j,&mut io,&mut c,8,&sizes,10+i).unwrap();}
    let base=io.crash();let mut cases=BTreeSet::new();let mut cuts=0;let mut recuts=0;
    for eager in [false,true]{for point in 0..=2{for cut in [Cut::Before,Cut::After,Cut::Torn]{
        let mut t=base.clone();let mut r=reopen(&mut t).unwrap();let cache=live_cache(&t);t.eager=eager;t.step=0;
        if point!=0{t.arm(point,cut);cuts+=1;assert_eq!(r.shadow_retire(&mut t,&cache,&mut vec![0;BLOCK]),Err(EIO));}
        else{assert!(r.shadow_retire(&mut t,&cache,&mut vec![0;BLOCK]).unwrap());assert_eq!(t.step,2);assert_eq!((r.stat(7),r.stat(8),r.stat(9)),(1,24,0));}
        let mut cold=t.crash();for k in 0..8{assert_eq!(cold.block(home(k,0)),vec![0;BLOCK]);}
        let r=reopen(&mut cold).unwrap();assert!([0,24].contains(&r.tail.member));cases.insert(r.tail.member);
        assert_eq!(r.tail.member+r.count as u64,32);
        if r.tail.member==24{assert_eq!((r.tail.required.epoch,r.tail.required.member,r.tail.required.payload),(4,32,36));assert_eq!(r.tail.required.fingerprints[0],r.pending_epochs().unwrap()[0].fingerprint);}
        let mut complete=cold.clone();let mut q=reopen(&mut complete).unwrap();complete.step=0;q.recover_all(&mut complete,&mut vec![0;WORK],&mut vec![0;BLOCK]).unwrap();let steps=complete.step;
        assert_eq!(q.tail.required,NO_REQUIRED);verify(&complete,8,&sizes,13);
        for step in 1..=steps{for cut in [Cut::Before,Cut::After,Cut::Torn]{recuts+=1;let mut probe=cold.clone();let mut q=reopen(&mut probe).unwrap();probe.arm(step,cut);assert_eq!(q.recover_all(&mut probe,&mut vec![0;WORK],&mut vec![0;BLOCK]),Err(EIO));verify(&settle(probe.crash()),8,&sizes,13);}}
    }}}
    assert_eq!(cases,BTreeSet::from([0,24]));std::println!("shadow standalone tail cuts={cuts}, recovery recuts={recuts}");
}
#[test]
fn shadow_repeated_wrap_and_warm_guard_before_any_reuse(){
    let(mut io,mut j,mut c)=fixture();let sizes=[32;8];
    group(&mut j,&mut io,&mut c,1,&sizes,1).unwrap();
    for i in 2..=40u8{
        group(&mut j,&mut io,&mut c,1,&sizes,i).unwrap();io.step=0;
        assert!(j.shadow_retire(&mut io,&c,&mut vec![0;BLOCK]).unwrap());assert_eq!(io.step,2);
        assert_eq!((j.tail.member,j.count(),j.tail.required.member),(u64::from(i-1),1,u64::from(i)));
        assert_eq!(j.tail.payload,u64::from(i-1)*33);
        for k in 0..32{assert_eq!(io.block(home(0,k)),vec![0;BLOCK]);}
        if i%7==0{verify(&settle(io.clone().crash()),1,&sizes,i);}
    }
    group(&mut j,&mut io,&mut c,1,&sizes,41).unwrap();io.arm(2,Cut::Before);
    assert_eq!(j.shadow_retire(&mut io,&c,&mut vec![0;BLOCK]),Err(EIO));
    // New alternate tail is visible to a warm remount but not stabilized.
    let mut warm=reopen(&mut io).unwrap();assert_eq!((warm.tail.member,warm.tail.required.member),(40,41));
    io.arm(1,Cut::Before);assert_eq!(warm.recover_all(&mut io,&mut vec![0;WORK],&mut vec![0;BLOCK]),Err(EIO));assert_eq!(io.step,1);
    verify(&settle(io.clone().crash()),1,&sizes,41);io.fail=None;io.step=0;
    warm.recover_all(&mut io,&mut vec![0;WORK],&mut vec![0;BLOCK]).unwrap();assert_eq!(warm.tail.required,NO_REQUIRED);verify(&io,1,&sizes,41);
    group(&mut warm,&mut io,&mut c,1,&sizes,42).unwrap();verify(&settle(io.crash()),1,&sizes,42);
}
#[test]
fn shadow_partial_full_postimages_and_inherited_required_suffix(){
    let(mut io,mut j,mut c)=fixture();let p=[home(0,0),home(0,1),home(0,2)];let z=[home(1,0)];let old=vec![0x31;3*BLOCK];
    shadow_member(&mut j,&mut io,&mut c,90,1,0,3*BLOCK,&p,&old).unwrap();let mut new=vec![0;3*BLOCK];
    for k in 0..3{j.read_visible(&mut io,&c,p[k],&mut new[k*BLOCK..(k+1)*BLOCK]).unwrap();}new[BLOCK-7..2*BLOCK+10].fill(0xa6);
    shadow_member(&mut j,&mut io,&mut c,90,1,(BLOCK-7)as u64,BLOCK+17,&p,&new).unwrap();
    shadow_member(&mut j,&mut io,&mut c,91,1,0,BLOCK,&z,&vec![0x77;BLOCK]).unwrap();
    assert!(j.shadow_retire(&mut io,&c,&mut vec![0;BLOCK]).unwrap());assert_eq!((j.tail.epoch,j.tail.required.epoch,j.count()),(1,3,2));
    for k in 0..3{assert_eq!(io.block(p[k]),vec![0;BLOCK]);}
    let r=settle(io.clone().crash());for k in 0..3{assert_eq!(r.block(p[k]),new[k*BLOCK..(k+1)*BLOCK]);}assert_eq!(r.block(z[0]),vec![0x77;BLOCK]);
    // Ordinary HOME retirement of only first retained member must preserve
    // the still-unretired required point and exact fingerprint for epoch3.
    io.write_blocks(&p,&new).unwrap();io.flush().unwrap();let oldtail=j.tail;let remaining_fp=oldtail.required.fingerprints[1];
    j.retire_prefix(&mut io,&mut vec![0;BLOCK],1).unwrap();assert_eq!((j.tail.epoch,j.tail.required.epoch,j.tail.required.fingerprints[0]),(2,3,remaining_fp));
    let mut bad=j.tail;bad.required=NO_REQUIRED;assert_eq!(bad.follows(oldtail),Err(EUCLEAN));
    let mut cold=io.clone().crash();let mut r=reopen(&mut cold).unwrap();assert_eq!(r.tail.required,j.tail.required);r.recover_all(&mut cold,&mut vec![0;WORK],&mut vec![0;BLOCK]).unwrap();assert_eq!(r.tail.required,NO_REQUIRED);
    for k in 0..3{assert_eq!(cold.block(p[k]),new[k*BLOCK..(k+1)*BLOCK]);}assert_eq!(cold.block(z[0]),vec![0x77;BLOCK]);
}
#[test]
fn shadow_required_terminal_corruption_fails_closed_before_home(){
    let(mut io,mut j,mut c)=fixture();let p=[home(0,0)];let z=[home(1,0)];
    shadow_member(&mut j,&mut io,&mut c,90,1,0,BLOCK,&p,&vec![0x11;BLOCK]).unwrap();
    shadow_member(&mut j,&mut io,&mut c,90,1,0,BLOCK,&p,&vec![0x22;BLOCK]).unwrap();
    shadow_member(&mut j,&mut io,&mut c,91,1,0,BLOCK,&z,&vec![0x33;BLOCK]).unwrap();
    assert!(j.shadow_retire(&mut io,&c,&mut vec![0;BLOCK]).unwrap());assert_eq!(j.tail.required.epoch,3);
    let d=desc();let cert3=*j.pending_epochs().unwrap().last().unwrap();let raw=io.clone().crash();
    for at in [d.directory(2).unwrap(),d.directory(3).unwrap(),d.payload(cert3.start).unwrap(),d.payload(cert3.start+cert3.headers as u64).unwrap()]{
        let mut probe=raw.clone();let mut b=probe.block(at);b[0]^=1;probe.live.insert(at,b.clone());probe.durable.insert(at,b);assert!(matches!(reopen(&mut probe),Err(EUCLEAN)));assert_eq!(probe.step,0);
    }
    // A genuinely optional *newer* attempted terminal epoch is distinct:
    // its invalid marker is not a reason to discard the required suffix.
    io.arm(4,Cut::Torn);assert_eq!(shadow_member(&mut j,&mut io,&mut c,90,1,0,BLOCK,&p,&vec![0x44;BLOCK]),Err(EIO));let mut optional=io.crash();
    let r=reopen(&mut optional).unwrap();assert_eq!((r.tail.required.epoch,r.count()),(3,2));let r=settle(optional);assert_eq!(r.block(p[0]),vec![0x22;BLOCK]);assert_eq!(r.block(z[0]),vec![0x33;BLOCK]);
}
#[test]
fn shadow_disjoint_and_mapping_mismatch_do_not_retire(){
    let(mut io,mut j,mut c)=fixture();let p=[home(0,0)];let q=[home(1,0)];let a=vec![0x21;BLOCK];let b=vec![0x32;BLOCK];
    shadow_member(&mut j,&mut io,&mut c,90,1,0,BLOCK,&p,&a).unwrap();shadow_member(&mut j,&mut io,&mut c,91,1,0,BLOCK,&q,&b).unwrap();io.step=0;
    assert!(!j.shadow_retire(&mut io,&c,&mut vec![0;BLOCK]).unwrap());assert_eq!(io.step,0);assert_eq!(j.tail.epoch,0);
    // A fixed mapping cannot change owner/sequence/logical identity for a
    // physical block. The coverage proof refuses rather than relying on it.
    for (owner,seq,off) in [(91,1,0),(90,2,0),(90,1,BLOCK as u64)]{
        let mut t=io.clone();let mut r=reopen(&mut t).unwrap();let mut cache=live_cache(&t);shadow_member(&mut r,&mut t,&mut cache,owner,seq,off,BLOCK,&p,&b).unwrap();t.step=0;
        assert_eq!(r.shadow_retire(&mut t,&cache,&mut vec![0;BLOCK]),Err(EUCLEAN));assert_eq!(t.step,0);
    }
}
#[test]
fn shadow_incompatible_v1_tail_and_bad_cached_witness_refused(){
    let(mut io,mut j,mut c)=fixture();let d=desc();let mut raw=io.clone().crash();for slot in 0..2{let pos=d.block(slot).unwrap();let mut b=raw.block(pos);b[..8].copy_from_slice(b"RNTFPT01");put32(&mut b,8,1).unwrap();seal(&mut b).unwrap();raw.live.insert(pos,b.clone());raw.durable.insert(pos,b);}assert!(matches!(reopen(&mut raw),Err(EUCLEAN)));
    let sizes=[1;8];group(&mut j,&mut io,&mut c,8,&sizes,13).unwrap();group(&mut j,&mut io,&mut c,8,&sizes,14).unwrap();let second=j.pending_epochs().unwrap()[1];
    for cursor in [second.start,second.start+second.headers as u64]{let mut bad=c.clone();bad[cache_at(cursor)]^=1;io.step=0;assert_eq!(j.shadow_retire(&mut io,&bad,&mut vec![0;BLOCK]),Err(EUCLEAN));assert_eq!(io.step,0);}
}

fn shadow_fuse_group(j:&mut State,io:&mut impl Io,cache:&mut[u8],n:usize,counts:&[usize],step:u8)->Res<()>{
    let mut snap=Snapshot::empty(desc());let mut owned=vec![0;CACHE];let mut work=vec![0;WORK];
    group_inner(j,io,cache,n,counts,step,Some(Fusion{snapshot:&mut snap,owned:&mut owned,work:&mut work,shadow_only:true}))
}
#[test]
fn shadow_fused_four_publication_outcomes_and_warm_recuts(){
    let(mut io,mut j,mut c)=fixture();let sizes=[1;8];group(&mut j,&mut io,&mut c,8,&sizes,10).unwrap();group(&mut j,&mut io,&mut c,8,&sizes,11).unwrap();let base=io.crash();
    let mut cuts=0;let mut cases=BTreeSet::new();let mut recuts=0;
    for eager in [false,true]{for reverse in [false,true]{
        let mut t=base.clone();let mut r=reopen(&mut t).unwrap();let mut cache=live_cache(&t);t.eager=eager;t.reverse=reverse;t.step=0;
        shadow_fuse_group(&mut r,&mut t,&mut cache,8,&sizes,12).unwrap();assert_eq!(t.step,13);assert_eq!((r.tail.member,r.tail.required.member,r.count(),r.stat(7),r.stat(8),r.stat(9)),(8,16,16,1,8,1));
        for k in 0..8{assert_eq!(t.block(home(k,0)),vec![0;BLOCK]);}verify(&settle(t.crash()),8,&sizes,12);
        for step in 1..=13{for cut in [Cut::Before,Cut::After,Cut::Torn]{
            cuts+=1;let mut t=base.clone();let mut r=reopen(&mut t).unwrap();let mut cache=live_cache(&t);t.eager=eager;t.reverse=reverse;t.arm(step,cut);
            assert_eq!(shadow_fuse_group(&mut r,&mut t,&mut cache,8,&sizes,12),Err(EIO));
            // Warm remount must first stabilize the exact selected frontier;
            // no publication/reuse before the first successful guard.
            let mut warm=t.clone();let mut w=reopen(&mut warm).unwrap();warm.arm(1,Cut::Before);assert_eq!(w.recover_all(&mut warm,&mut vec![0;WORK],&mut vec![0;BLOCK]),Err(EIO));assert_eq!(warm.step,1);recuts+=1;
            let mut cold=t.crash();let r=reopen(&mut cold).unwrap();let head=r.tail.member+r.count as u64;assert!([0,8].contains(&r.tail.member)&&[16,24].contains(&head));cases.insert((r.tail.member,head));
            assert_eq!(r.tail.required.member,if r.tail.member==8{16}else{0});for k in 0..8{assert_eq!(cold.block(home(k,0)),vec![0;BLOCK]);}
            verify(&settle(cold),8,&sizes,if head==24{12}else{11});
        }}
    }}assert_eq!(cases,BTreeSet::from([(0,16),(0,24),(8,16),(8,24)]));std::println!("shadow fused cuts={cuts}, warm guard recuts={recuts}");
}
#[test]
fn shadow_fused_draft_only_coverage_not_admitted_and_max_nofit(){
    let(mut io,mut j,mut c)=fixture();let p=[home(0,0)];let q=[home(1,0)];let a=vec![0x21;BLOCK];let b=vec![0x32;BLOCK];
    shadow_member(&mut j,&mut io,&mut c,90,1,0,BLOCK,&p,&a).unwrap();shadow_member(&mut j,&mut io,&mut c,91,1,0,BLOCK,&q,&b).unwrap();io.step=0;
    shadow_fuse_group(&mut j,&mut io,&mut c,1,&[1;8],77).unwrap();assert_eq!((io.step,j.tail.epoch,j.count(),j.stat(9)),(5,0,3,0));
    let(mut io,mut j,mut c)=fixture();for i in 0..14{group(&mut j,&mut io,&mut c,8,&[1;8],10+i).unwrap();}io.step=0;
    assert_eq!(shadow_fuse_group(&mut j,&mut io,&mut c,8,&[1;8],99),Err(EINVAL));assert_eq!(io.step,0);
    assert!(!j.shadow_retire_for(&mut io,&c,&mut vec![0;BLOCK],Some((8,256))).unwrap());assert_eq!(io.step,0);
    assert!(j.shadow_retire_for(&mut io,&c,&mut vec![0;BLOCK],Some((8,32))).unwrap());assert_eq!(io.step,2);assert!(j.can_admit(8,32).unwrap());
}


// Populate only the validated-metadata shape consumed by covered_prefix.
// This helper deliberately does NOT exercise material validation or writes;
// all prior crash/CRC/warm tests still exercise the full shadow path.
fn frontier_history(j:&mut State,masks:&[u32]){
    j.count=0;j.epoch_count=masks.len();let mut cursor=0u64;
    for (e,&mask) in masks.iter().enumerate(){
        let first=j.count as u64+1;let mut members=0usize;
        for target in 0..32{
            if mask&(1u32<<target)==0{continue;}
            let mut r=EMPTY;
            r.seq=j.count as u64+1;r.owner=36+(target/8)as u64;r.owner_seq=1;
            // Deliberately vary partial byte offsets and lengths while retaining
            // the same full rounded logical block and fragmented physical map.
            r.off=(target%8*BLOCK)as u64+(e%17)as u64;
            r.len=(BLOCK-e%17)as u64;r.count=1;r.payload=cursor+1+members as u64;
            r.targets[0]=0x100000+(target*2*BLOCK)as u64;
            j.records[j.count]=r;j.count+=1;members+=1;
        }
        assert!((1..=8).contains(&members));
        let c=Cert{epoch:e as u64+1,first,start:cursor,members,data:members,headers:1,total:members+1,header_crc:0,fingerprint:0};
        j.epochs[e]=c;cursor+=c.total as u64;
    }
}
fn frontier_old_oracle(j:&State)->Res<(usize,usize)>{
    let mut n=j.count;
    for e in (1..j.epoch_count).rev(){
        n=n.checked_sub(j.epochs[e].members).ok_or(EUCLEAN)?;
        if State::covers(j.pending()?.get(..n).ok_or(EUCLEAN)?,j.pending()?.get(n..).ok_or(EUCLEAN)?)?{return Ok((e,n));}
    }Ok((0,0))
}
#[test]
fn shadow_frontier_exhaustive_complete_epoch_equivalence(){
    let mut j=State::empty(desc());let mut histories=0usize;
    for len in 2u32..=4{
        for seq in 0..15usize.pow(len){
            let mut z=seq;let mut masks=[0u32;4];
            for x in masks.iter_mut().take(len as usize){*x=(z%15+1)as u32;z/=15;}
            frontier_history(&mut j,&masks[..len as usize]);
            let got=j.covered_prefix().unwrap();let expected=frontier_old_oracle(&j).unwrap();
            assert_eq!(got,expected,"masks {:?}",&masks[..len as usize]);
            let mut independent=(0,0);
            for e in 1..len as usize{
                let a=masks[..e].iter().fold(0,|x,&y|x|y);
                let b=masks[e..len as usize].iter().fold(0,|x,&y|x|y);
                if a&!b==0{independent=(e,masks[..e].iter().map(|m|m.count_ones()as usize).sum());}
            }
            assert_eq!(got,independent);histories+=1;
        }
    }
    assert_eq!(histories,54225);std::println!("frontier exhaustive histories={histories}");
}
#[test]
fn shadow_frontier_full_directory_fragmented_random_history(){
    let mut j=State::empty(desc());let mut rng=0x9e3779b97f4a7c15u64;
    for iteration in 0..20000u64{
        let mut masks=[0u32;DIRECTORY];let len=2+iteration as usize%(DIRECTORY-1);
        for m in masks.iter_mut().take(len){
            rng^=rng<<13;rng^=rng>>7;rng^=rng<<17;
            let mut v=(rng as u32)|1;
            while v.count_ones()>8{v&=v-1;}
            *m=v;
        }
        // Force both long hot and disjoint histories in addition to mixed.
        if iteration%11==0{masks[..len].fill(0x0000f00f);}
        if iteration%13==0{for (i,m) in masks[..len].iter_mut().enumerate(){*m=1u32<<i;}}
        frontier_history(&mut j,&masks[..len]);
        assert_eq!(j.covered_prefix().unwrap(),frontier_old_oracle(&j).unwrap());
    }
    assert!(core::mem::size_of::<State>()<128*1024&&core::mem::size_of::<Snapshot>()<128*1024);
    std::println!("frontier mixed histories=20000 state={} snapshot={}",core::mem::size_of::<State>(),core::mem::size_of::<Snapshot>());
}
#[test]
fn shadow_frontier_mismatch_even_when_no_prefix_and_bounds(){
    let mut j=State::empty(desc());
    for mutation in 0..3{
        frontier_history(&mut j,&[3,1,1]); // distinct target1 only in epoch0 => no prefix
        assert_eq!(j.covered_prefix(),Ok((0,0)));
        let r=&mut j.records[3];
        match mutation{0=>r.owner+=1,1=>r.owner_seq+=1,_=>r.off+=BLOCK as u64}
        assert_eq!(j.covered_prefix(),Err(EUCLEAN));
    }
    frontier_history(&mut j,&[3,3]);j.epochs[1].members+=1;assert_eq!(j.covered_prefix(),Err(EUCLEAN));
    frontier_history(&mut j,&[3,3]);j.epochs[1].data+=1;j.epochs[1].total+=1;assert_eq!(j.covered_prefix(),Err(EUCLEAN));
    // Maximal 256 live data images over two complete epochs. Each has
    // 4 full 32-block records; last occurrence is in epoch1 for all 128.
    j.count=8;j.epoch_count=2;
    for e in 0..2{
        j.epochs[e]=Cert{epoch:e as u64+1,first:(e*4+1)as u64,start:(e*129)as u64,members:4,data:128,headers:1,total:129,header_crc:0,fingerprint:0};
        for n in 0..4{
            let mut r=EMPTY;r.seq=(e*4+n+1)as u64;r.owner=36+n as u64;r.owner_seq=1;r.count=32;r.len=(32*BLOCK)as u64;r.payload=(e*129+1+n*32)as u64;
            for i in 0..32{r.targets[i]=0x100000+((n*32+i)*BLOCK)as u64;}
            j.records[e*4+n]=r;
        }
    }
    assert_eq!(j.covered_prefix(),Ok((1,4)));
    // Distinct 256 targets fill every scratch entry; no stale item reuse.
    for r in &mut j.records[4..8]{for t in &mut r.targets{*t+=128*BLOCK as u64;}}
    assert_eq!(j.covered_prefix(),Ok((0,0)));
    frontier_history(&mut j,&[1,1]);assert_eq!(j.covered_prefix(),Ok((1,1)));
}

#[test]
fn shadow_async_exact_captured_suffix_all_tail_cuts_and_recuts(){
    let(mut io,mut j,mut c)=fixture();let sizes=[1;8];group(&mut j,&mut io,&mut c,8,&sizes,10).unwrap();group(&mut j,&mut io,&mut c,8,&sizes,11).unwrap();let base=io.crash();
    let mut cases=BTreeSet::new();let mut cuts=0;let mut recuts=0;
    for eager in [false,true]{for point in 0..=2{for cut in [Cut::Before,Cut::After,Cut::Torn]{
        let mut t=base.clone();let mut live=reopen(&mut t).unwrap();let mut cache=live_cache(&t);let mut snap=Snapshot::empty(desc());let mut owned=vec![0;CACHE];
        snap.capture_shadow(&live,&cache,&mut owned).unwrap();assert!(snap.shadow_prepare(&owned).unwrap());
        // A later original group commits to previously free space while
        // the proof is outstanding. It cannot change the captured suffix.
        group(&mut live,&mut t,&mut cache,8,&sizes,12).unwrap();let mut seen=vec![0;BLOCK];live.read_visible(&mut t,&cache,home(0,0),&mut seen).unwrap();assert_eq!(seen,vec![12;BLOCK]);
        t.eager=eager;t.step=0;if point==0{snap.shadow_retire(&mut live,&mut t,&mut vec![0;BLOCK]).unwrap();assert_eq!(t.step,2);assert_eq!((live.tail.member,live.tail.required.member,live.count(),live.stat(7),live.stat(8),live.stat(9)),(8,16,16,1,8,0));}
        else{cuts+=1;t.arm(point,cut);assert_eq!(snap.shadow_retire(&mut live,&mut t,&mut vec![0;BLOCK]),Err(EIO));let mut w=t.clone();let mut r=reopen(&mut w).unwrap();w.arm(1,Cut::Before);assert_eq!(r.recover_all(&mut w,&mut vec![0;WORK],&mut vec![0;BLOCK]),Err(EIO));assert_eq!(w.step,1);recuts+=1;}
        let mut cold=t.crash();for k in 0..8{assert_eq!(cold.block(home(k,0)),vec![0;BLOCK]);}let r=reopen(&mut cold).unwrap();assert!([0,8].contains(&r.tail.member));cases.insert(r.tail.member);assert_eq!(r.tail.member+r.count as u64,24);
        if r.tail.member==8{assert_eq!((r.tail.required.epoch,r.tail.required.member),(2,16));assert_eq!(r.tail.required.fingerprints[0],r.pending_epochs().unwrap()[0].fingerprint);}verify(&settle(cold),8,&sizes,12);
    }}}
    assert_eq!(cases,BTreeSet::from([0,8]));std::println!("off-lock captured suffix tail cuts={cuts}, warm guard recuts={recuts}");
}
#[test]
fn shadow_async_no_coverage_ordinary_home_and_stale_capture_refusal(){
    let(mut io,mut j,mut c)=fixture();let p=[home(0,0)];let q=[home(1,0)];let a=vec![0x21;BLOCK];let b=vec![0x32;BLOCK];
    shadow_member(&mut j,&mut io,&mut c,90,1,0,BLOCK,&p,&a).unwrap();shadow_member(&mut j,&mut io,&mut c,91,1,0,BLOCK,&q,&b).unwrap();let mut snap=Snapshot::empty(desc());let mut owned=vec![0;CACHE];snap.capture_shadow(&j,&c,&mut owned).unwrap();assert!(!snap.shadow_prepare(&owned).unwrap());
    shadow_member(&mut j,&mut io,&mut c,90,1,0,BLOCK,&p,&vec![0x43;BLOCK]).unwrap();snap.write_home_merged(&mut io,&owned,&mut vec![0;WORK]).unwrap();snap.retire(&mut j,&mut io,&mut vec![0;BLOCK]).unwrap();assert_eq!(j.tail.required,NO_REQUIRED);assert_eq!(j.count(),1);let r=settle(io.clone().crash());assert_eq!(r.block(p[0]),vec![0x43;BLOCK]);assert_eq!(r.block(q[0]),b);
    shadow_member(&mut j,&mut io,&mut c,90,1,0,BLOCK,&p,&vec![0x54;BLOCK]).unwrap();snap.capture_shadow(&j,&c,&mut owned).unwrap();assert!(snap.shadow_prepare(&owned).unwrap());
    // A changed captured frontier cannot retire (ordinary C worker excludes
    // this; model explicitly checks the relock invariant before any I/O).
    j.checkpoint_cached(&mut io,&c,&mut vec![0;BLOCK],true).unwrap();io.step=0;assert_eq!(snap.shadow_retire(&mut j,&mut io,&mut vec![0;BLOCK]),Err(EUCLEAN));assert_eq!(io.step,0);
}
#[test]
fn shadow_async_full_pool_and_exact_modulo_header_capture(){
    let(mut io,mut j,mut c)=fixture();let sizes=[32;8];
    // Position an empty tail at 231 so the next 33-block cert spans wrap.
    for step in 0..7{group(&mut j,&mut io,&mut c,1,&sizes,step).unwrap();j.checkpoint_cached(&mut io,&c,&mut vec![0;BLOCK],true).unwrap();}
    assert_eq!(j.tail.payload,231);group(&mut j,&mut io,&mut c,1,&sizes,7).unwrap();group(&mut j,&mut io,&mut c,1,&sizes,8).unwrap();
    let mut snap=Snapshot::empty(desc());let mut owned=vec![0;CACHE];snap.capture_shadow(&j,&c,&mut owned).unwrap();assert!(snap.shadow_prepare(&owned).unwrap());
    // Fill old-free pool while pinned snapshot is outstanding; must not
    // spend its retiring prefix until a durable witnessed tail succeeds.
    for step in 9..14{group(&mut j,&mut io,&mut c,1,&sizes,step).unwrap();}
    assert!(!j.can_admit(1,32).unwrap());snap.shadow_retire(&mut j,&mut io,&mut vec![0;BLOCK]).unwrap();assert!(j.can_admit(1,32).unwrap());assert_eq!((j.tail.member,j.tail.required.member,j.count()),(8,9,6));
    group(&mut j,&mut io,&mut c,1,&sizes,14).unwrap();verify(&settle(io.crash()),1,&sizes,14);
}
#[test]
fn shadow_async_header_corruption_and_readiness_rejected(){
    let(mut io,mut j,mut c)=fixture();let sizes=[1;8];group(&mut j,&mut io,&mut c,8,&sizes,10).unwrap();group(&mut j,&mut io,&mut c,8,&sizes,11).unwrap();let mut owned=vec![0;CACHE];let mut snap=Snapshot::empty(desc());
    assert!(matches!(snap.shadow_prepare(&owned),Err(EINVAL)));snap.capture_shadow(&j,&c,&mut owned).unwrap();let at=cache_at(j.pending_epochs().unwrap()[1].start);owned[at]^=1;assert_eq!(snap.shadow_prepare(&owned),Err(EUCLEAN));io.step=0;assert_eq!(snap.shadow_retire(&mut j,&mut io,&mut vec![0;BLOCK]),Err(EUCLEAN));assert_eq!(io.step,0);
}

}

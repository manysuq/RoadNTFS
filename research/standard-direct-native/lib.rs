// SPDX-License-Identifier: GPL-2.0-only
//! Pure byte-level prerequisite for an explicit unlogged Standard laboratory.
//! Only known 512-byte-sector/1KiB FILE/4KiB-group shapes are considered.
//! No I/O, mount option, writer authorization, or durability claim.
#![no_std]

const RECORD:usize=1024;
pub const GROUP:usize=4096;
const SI:u32=0x10;
const ATTR_LIST:u32=0x20;
const VOLUME_INFO:u32=0x70;
const DATA:u32=0x80;

#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub enum Error { Shape, Unsupported, Fixup, Identity, Changed, State }
pub type Result<T>=core::result::Result<T,Error>;
fn require(b:bool,e:Error)->Result<()>{if b{Ok(())}else{Err(e)}}
fn w16(b:&mut[u8],i:usize,x:u16){b[i..i+2].copy_from_slice(&x.to_le_bytes());}
fn w64(b:&mut[u8],i:usize,x:u64){b[i..i+8].copy_from_slice(&x.to_le_bytes());}
fn u16le(b:&[u8],i:usize)->Result<u16>{
    b.get(i..i+2).and_then(|v|v.try_into().ok()).map(u16::from_le_bytes).ok_or(Error::Shape)
}
fn u32le(b:&[u8],i:usize)->Result<u32>{
    b.get(i..i+4).and_then(|v|v.try_into().ok()).map(u32::from_le_bytes).ok_or(Error::Shape)
}
fn u64le(b:&[u8],i:usize)->Result<u64>{
    b.get(i..i+8).and_then(|v|v.try_into().ok()).map(u64::from_le_bytes).ok_or(Error::Shape)
}

struct File{
    decoded:[u8;RECORD],usa:usize,tag:u16,first:usize,used:usize,
    number:u32,sequence:u16,
}
impl File{
    const EMPTY:Self=Self{decoded:[0;RECORD],usa:0,tag:0,first:0,used:0,number:0,sequence:0};
    fn parse(raw:&[u8])->Result<Self>{Self::parse_kind(raw,1)}
    fn parse_kind(raw:&[u8],flags:u16)->Result<Self>{
        let mut out=Self::EMPTY;
        Self::parse_kind_into(raw,flags,&mut out)?;
        Ok(out)
    }
    fn parse_kind_into(raw:&[u8],flags:u16,out:&mut Self)->Result<()>{
        require((flags==1||flags==3)&&raw.len()==RECORD,Error::Identity)?;
        out.decoded.copy_from_slice(raw);
        let d=&mut out.decoded;
        require(&d[..4]==b"FILE",Error::Shape)?;
        let usa=usize::from(u16le(d,4)?);
        let seq=u16le(d,16)?;
        let first=usize::from(u16le(d,20)?);
        let used=u32le(d,24)? as usize;
        // NTFS 3.1 record number at +44 must not overlap the USA.
        require(u16le(d,6)?==3&&usa>=48&&usa%2==0&&usa+6<=first&&
            first%8==0&&first<=RECORD-4&&used>=first+4&&used<=RECORD&&
            u32le(d,28)? as usize==RECORD,Error::Shape)?;
        require(seq!=0&&u16le(d,22)?==flags&&u64le(d,32)?==0,Error::Identity)?;
        let tag=u16le(d,usa)?;
        require(tag!=0&&tag!=u16::MAX,Error::Fixup)?;
        for (i,t) in [510usize,1022].into_iter().enumerate(){
            require(u16le(d,t)?==tag,Error::Fixup)?;
            let replaced=u16le(d,usa+2+2*i)?;
            w16(d,t,replaced);
        }
        let number=u32le(d,44)?;
        out.usa=usa;out.tag=tag;out.first=first;out.used=used;
        out.number=number;out.sequence=seq;
        Ok(())
    }
    fn attrs(&self,mut visit:impl FnMut(usize,u32,&[u8])->Result<()>)->Result<()> {
        let d=&self.decoded;let mut pos=self.first;
        loop {
            require(pos+4<=self.used,Error::Shape)?;
            let kind=u32le(d,pos)?;
            if kind==u32::MAX{
                require((4..=8).contains(&(self.used-pos)),Error::Shape)?;
                return Ok(())
            }
            require(kind!=0&&pos+16<=self.used,Error::Shape)?;
            let len=u32le(d,pos+4)? as usize;
            require(len>=24&&len%8==0&&len<=self.used-pos,Error::Shape)?;
            let raw=&d[pos..pos+len];
            match raw[8]{0=>{},1=>require(len>=64,Error::Shape)?,_=>return Err(Error::Shape)}
            visit(pos,kind,raw)?;
            pos+=len;
        }
    }
    fn safe_field(&self,at:usize,len:usize)->Result<()> {
        let end=at.checked_add(len).ok_or(Error::Shape)?;
        require(at>=self.first&&end<=self.used&&
            [510usize,1022].iter().all(|&x|end<=x||at>=x+2),Error::Unsupported)
    }
    fn si(&self,id:u32,seq:u16)->Result<usize>{
        require(self.number==id&&id>=16&&self.sequence==seq&&
                u16le(&self.decoded,18)?==1,Error::Identity)?;
        let mut found=None;let mut data=0;
        self.attrs(|pos,kind,a|{
            if kind==ATTR_LIST{return Err(Error::Unsupported)}
            if kind==SI{
                require(found.is_none(),Error::Shape)?;
                let (off,len)=resident_value(a)?;
                require(matches!(len,48|72),Error::Unsupported)?;
                let v=&a[off..off+len];
                for i in [0,8,16,24]{require(u64le(v,i)?<=i64::MAX as u64,Error::Shape)?;}
                // Reject read-only, system, reparse, compressed, encrypted.
                require(u32le(v,32)?&(1|4|0x400|0x800|0x4000)==0,Error::Unsupported)?;
                let at=pos+off+8;
                self.safe_field(at,16)?;
                found=Some(at);
            }
            if kind==DATA{
                data+=1;
                require(data==1&&a[8]==1&&a[9]==0&&u16le(a,12)?==0&&
                    u16le(a,34)?==0&&u64le(a,16)?==0,Error::Unsupported)?;
                let alloc=u64le(a,40)?;let size=u64le(a,48)?;
                require(size>0&&size%4096==0&&alloc==size&&u64le(a,56)?==size,Error::Unsupported)?;
            }else if a[8]!=0{return Err(Error::Unsupported)}
            Ok(())
        })?;
        require(data==1,Error::Unsupported)?;
        found.ok_or(Error::Shape)
    }
    fn volume(&self)->Result<usize>{
        require(self.number==3,Error::Identity)?;
        let mut at=None;
        self.attrs(|pos,kind,a|{
            if kind==ATTR_LIST{return Err(Error::Unsupported)}
            if kind==VOLUME_INFO{
                require(at.is_none(),Error::Shape)?;
                let(off,len)=resident_value(a)?;
                require(len==12&&a[off+8..off+10]==[3,1],Error::Unsupported)?;
                let x=pos+off+10;self.safe_field(x,2)?;at=Some(x);
            }
            Ok(())
        })?;
        at.ok_or(Error::Shape)
    }
    fn compare_except(&self,base:&Self,at:usize,len:usize)->Result<()>{
        require(self.usa==base.usa&&self.first==base.first&&self.used==base.used&&
            self.number==base.number&&self.sequence==base.sequence,Error::Identity)?;
        self.safe_field(at,len)?;base.safe_field(at,len)?;
        // Both strict decoders verified the actual encoded trailer words.
        // Do not ignore USA replacement entries or restored sector trailers.
        // Their content remains identical because mutable fields cannot
        // overlap them. The only other mutable bytes are the USA tag itself.
        for i in 0..RECORD{
            if (self.usa..self.usa+2).contains(&i)||(at..at+len).contains(&i){continue}
            require(self.decoded[i]==base.decoded[i],Error::Changed)?;
        }
        Ok(())
    }
    fn seal_in_place(&mut self)->Result<()>{
        let tag=if self.tag==u16::MAX-1{1}else{self.tag+1};
        w16(&mut self.decoded,self.usa,tag);
        for (i,t) in [510usize,1022].into_iter().enumerate(){
            let old=u16le(&self.decoded,t)?;
            w16(&mut self.decoded,self.usa+2+2*i,old);
            w16(&mut self.decoded,t,tag);
        }
        Ok(())
    }
    fn reseal_to(&mut self,out:&mut[u8],verify:&mut Self)->Result<()>{
        require(out.len()==RECORD,Error::Shape)?;
        self.seal_in_place()?;
        Self::parse_kind_into(&self.decoded,u16le(&self.decoded,22)?,verify)?;
        out.copy_from_slice(&self.decoded);Ok(())
    }
    fn reseal(mut self)->Result<[u8;RECORD]>{
        self.seal_in_place()?;
        // Fail closed on accidental malformed output.
        let _=Self::parse_kind(&self.decoded,u16le(&self.decoded,22)?)?;
        Ok(self.decoded)
    }
}

fn resident_value(a:&[u8])->Result<(usize,usize)> {
    require(a[8]==0&&a[9]==0&&u16le(a,12)?==0,Error::Unsupported)?;
    let len=u32le(a,16)? as usize;
    let off=usize::from(u16le(a,20)?);
    require(off>=24&&off%8==0&&off<=a.len()&&len<=a.len()-off,Error::Shape)?;
    Ok((off,len))
}

fn checked_group(seed:&[u8;GROUP],current:&[u8;GROUP],slot:usize)->Result<(File,File)>{
    require(slot<4,Error::Identity)?;
    let off=slot*RECORD;
    // All nonselected bytes in both whole native blocks remain exact.
    require(current[..off]==seed[..off]&&current[off+RECORD..]==seed[off+RECORD..],Error::Changed)?;
    Ok((File::parse(&seed[off..off+RECORD])?,File::parse(&current[off..off+RECORD])?))
}

#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct Times{pub mtime:u64,pub ctime:u64}
fn check_time(t:Times)->Result<()>{
    require(t.mtime<=i64::MAX as u64&&t.ctime<=i64::MAX as u64,Error::Shape)
}
fn si_pair(seed:&[u8;GROUP],current:&[u8;GROUP],id:u32,seq:u16)->Result<(File,usize,usize)>{
    // This is a relative slot only. The caller must independently resolve
    // the actual native MFT mapping and bind the exact group to enrollment.
    let slot=id as usize%4;
    let (b,c)=checked_group(seed,current,slot)?;
    let off=b.si(id,seq)?;
    require(c.si(id,seq)?==off,Error::Changed)?;
    c.compare_except(&b,off,16)?;
    Ok((c,off,slot))
}

/// Allowed SI shape at a possible later clean admission; no authority
/// over actual disk owner, bitmap, journal, dirty flag, or other histories.
pub fn check_si(seed:&[u8;GROUP],current:&[u8;GROUP],id:u32,seq:u16)->Result<Times>{
    let(c,at,_)=si_pair(seed,current,id,seq)?;
    Ok(Times{mtime:u64le(&c.decoded,at)?,ctime:u64le(&c.decoded,at+8)?})
}
pub fn next_si(seed:&[u8;GROUP],current:&[u8;GROUP],id:u32,seq:u16,t:Times)->Result<[u8;GROUP]>{
    check_time(t)?;
    let(mut c,at,slot)=si_pair(seed,current,id,seq)?;
    w64(&mut c.decoded,at,t.mtime);w64(&mut c.decoded,at+8,t.ctime);
    let mut out=*current;
    out[slot*RECORD..(slot+1)*RECORD].copy_from_slice(&c.reseal()?);
    require(check_si(seed,&out,id,seq)?==t,Error::Changed)?;
    Ok(out)
}

/// Caller-owned scratch for exact guard admission without several File
/// value copies on the kernel stack. Convenience functions remain research.
pub struct GuardWorkspace {base:File,current:File}
impl GuardWorkspace{pub const EMPTY:Self=Self{base:File::EMPTY,current:File::EMPTY};}
pub fn check_guard_in(seed:&[u8;GROUP],primary:&[u8;GROUP],mirror:&[u8;GROUP],dirty:bool,
    w:&mut GuardWorkspace)->Result<()>{
    require(primary==mirror&&primary[..3*RECORD]==seed[..3*RECORD],Error::Changed)?;
    File::parse_kind_into(&seed[3*RECORD..],1,&mut w.base)?;
    File::parse_kind_into(&primary[3*RECORD..],1,&mut w.current)?;
    let at=w.base.volume()?;
    require(u16le(&w.base.decoded,at)?==0&&w.current.volume()?==at,Error::State)?;
    require(u16le(&w.current.decoded,at)?==u16::from(dirty),Error::State)?;
    w.current.compare_except(&w.base,at,2)
}
pub fn check_guard(seed:&[u8;GROUP],primary:&[u8;GROUP],mirror:&[u8;GROUP],dirty:bool)->Result<()>{
    let mut w=GuardWorkspace::EMPTY;
    check_guard_in(seed,primary,mirror,dirty,&mut w)
}
/// Proposed next in-memory image for each mirrored native guard. The caller
/// must independently establish the quiescent runtime conditions for
/// clearing a dirty flag: this function does not authorize either write.
pub fn next_guard_in(seed:&[u8;GROUP],primary:&[u8;GROUP],mirror:&[u8;GROUP],
    from_dirty:bool,w:&mut GuardWorkspace,out:&mut[u8;GROUP])->Result<()>{
    check_guard_in(seed,primary,mirror,from_dirty,w)?;
    let at=w.current.volume()?;
    w16(&mut w.current.decoded,at,u16::from(!from_dirty));
    out.copy_from_slice(primary);
    w.current.reseal_to(&mut out[3*RECORD..],&mut w.base)?;
    check_guard_in(seed,out,out,!from_dirty,w)
}
pub fn next_guard(seed:&[u8;GROUP],primary:&[u8;GROUP],mirror:&[u8;GROUP],from_dirty:bool)->Result<[u8;GROUP]>{
    let mut w=GuardWorkspace::EMPTY;let mut out=[0;GROUP];
    next_guard_in(seed,primary,mirror,from_dirty,&mut w,&mut out)?;
    Ok(out)
}

pub mod parent;

pub mod authority;

pub mod capture;

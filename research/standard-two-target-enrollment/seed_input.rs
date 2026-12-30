// SPDX-License-Identifier: GPL-2.0-only
//! Canonical seed framing for the isolated fixture readers. No device I/O.
use super::v2_enrolled_ffi as e;
use super::direct_native::authority as a;
pub const MAX_INPUT:usize=32*1024*1024;
pub const PAGE:usize=4096;
pub const VOLUME:u64=128*1024*1024;
type R<T>=Result<T,&'static str>;
fn b(x:&[u8])->e::Bytes{e::Bytes{p:x.as_ptr(),n:x.len()}}
struct Cur<'a>{x:&'a[u8],i:usize}
impl<'a> Cur<'a>{
    fn take(&mut self,n:usize)->R<&'a[u8]>{
        let end=self.i.checked_add(n).ok_or("seed range")?;
        let data=self.x.get(self.i..end).ok_or("short seed")?;
        self.i=end;Ok(data)
    }
    fn q(&mut self)->R<u64>{Ok(u64::from_le_bytes(self.take(8)?.try_into().unwrap()))}
    fn count(&mut self,max:usize)->R<usize>{
        let n=usize::try_from(self.q()?).map_err(|_|"seed count")?;
        if n==0||n>max{return Err("seed count")}Ok(n)
    }
    fn tag(&mut self,tag:u64)->R<()>{if self.q()?!=tag{return Err("seed tag")}Ok(())}
    fn field(&mut self,i:u64)->R<&'a[u8]>{self.tag(i)?;let n=self.count(MAX_INPUT)?;self.take(n)}
    fn indexes(&mut self,i:u64)->R<Vec<e::BlockDesc>>{
        self.tag(i)?;let n=self.count(128)?;let mut result=Vec::with_capacity(n);
        for _ in 0..n{let lcn=self.q()?;let data=self.field(i+1)?;
            if lcn>=VOLUME/PAGE as u64||data.len()!=PAGE{return Err("index shape")}
            result.push(e::BlockDesc{lcn,data:b(data)});
        }Ok(result)
    }
}
pub struct Data<'a>{
    pub ids:[u64;18],pub raw:&'a[u8],pub field:[e::Bytes;8],pub index:[Vec<e::BlockDesc>;3],
    pub lcns:Vec<u64>,pub wire:Vec<u8>
}
impl<'a> Data<'a>{
    pub fn parse(raw:&'a[u8])->R<Self>{
        if raw.len()>MAX_INPUT{return Err("seed size")}
        let mut c=Cur{x:raw,i:0};
        if c.take(a::V2_DOMAIN.len())?!=a::V2_DOMAIN{return Err("seed domain")}
        let mut ids=[0;18];for id in &mut ids{*id=c.q()?;}
        let mut field=[e::Bytes{p:core::ptr::null(),n:0};8];
        for(i,bf)in field.iter_mut().enumerate(){*bf=b(c.field(i as u64+1)?);}
        let index=[c.indexes(9)?,c.indexes(11)?,c.indexes(13)?];
        c.tag(15)?;let n=c.count(a::V2_NGROUP)?;
        let mut lcns=Vec::with_capacity(n);
        let mut wire=Vec::with_capacity(n.checked_mul(PAGE).ok_or("wire size")?);
        for _ in 0..n{
            let l=c.q()?;
            if l>=VOLUME/PAGE as u64||lcns.last().is_some_and(|&prev|prev>=l){return Err("wire ordering")}
            lcns.push(l);let x=c.field(16)?;
            if x.len()!=PAGE{return Err("wire page")}
            wire.extend_from_slice(x);
        }
        if c.i!=raw.len()||lcns.first()!=Some(&0){return Err("wire framing")}
        Ok(Self{ids,raw,field,index,lcns,wire})
    }
    pub fn input(&self,s:[u8;32],en:[u8;32])->e::Input{
        e::Input{ids:self.ids,raw:b(self.raw),fields:self.field,
            index:core::array::from_fn(|i|e::Blocks{p:self.index[i].as_ptr(),n:self.index[i].len()}),
            lcns:self.lcns.as_ptr(),count:self.lcns.len(),wire:b(&self.wire),pin_seed:s,pin_en:en}
    }
}


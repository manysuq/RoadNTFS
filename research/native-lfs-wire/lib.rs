// SPDX-License-Identifier: GPL-2.0-only
//! Bounded LFS 1.1 wire codec, independent of I/O and NTFS mutation.
//! Structure encoders preserve unknown/reserved bytes in caller-supplied
//! buffers. They do not allocate LSNs, open/recover a log, or publish pages.
#![no_std]

pub const PAGE: usize = 4096;
pub const SECTOR: usize = 512;
pub const FIRST_RECORD_PAGE: usize = 4;
pub const DATA_OFF: usize = 64;
pub const RECORD_HEADER: usize = 48;
const USA_COUNT: usize = PAGE / SECTOR + 1;
const NONE_CLIENT: u16 = u16::MAX;
pub const ALLOCATED: u32 = u32::MAX;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Error {
    Bounds,
    Overflow,
    Geometry,
    Signature,
    Usa,
    Client,
    Link,
    Record,
    Table,
}
pub type Result<T> = core::result::Result<T, Error>;

fn range(b: &[u8], at: usize, n: usize) -> Result<&[u8]> {
    b.get(at..at.checked_add(n).ok_or(Error::Overflow)?).ok_or(Error::Bounds)
}
fn range_mut(b: &mut [u8], at: usize, n: usize) -> Result<&mut [u8]> {
    b.get_mut(at..at.checked_add(n).ok_or(Error::Overflow)?).ok_or(Error::Bounds)
}
fn r16(b: &[u8], at: usize) -> Result<u16> {
    Ok(u16::from_le_bytes(range(b,at,2)?.try_into().map_err(|_|Error::Bounds)?))
}
fn r32(b: &[u8], at: usize) -> Result<u32> {
    Ok(u32::from_le_bytes(range(b,at,4)?.try_into().map_err(|_|Error::Bounds)?))
}
fn r64(b: &[u8], at: usize) -> Result<u64> {
    Ok(u64::from_le_bytes(range(b,at,8)?.try_into().map_err(|_|Error::Bounds)?))
}
fn w16(b: &mut [u8], at: usize, x: u16) -> Result<()> {
    range_mut(b,at,2)?.copy_from_slice(&x.to_le_bytes()); Ok(())
}
fn w32(b: &mut [u8], at: usize, x: u32) -> Result<()> {
    range_mut(b,at,4)?.copy_from_slice(&x.to_le_bytes()); Ok(())
}
fn w64(b: &mut [u8], at: usize, x: u64) -> Result<()> {
    range_mut(b,at,8)?.copy_from_slice(&x.to_le_bytes()); Ok(())
}
fn require(ok: bool, e: Error) -> Result<()> { if ok { Ok(()) } else { Err(e) } }

/// Fixed 4 KiB LFS pages, 512-byte USA stride, version 1.1 only.
/// This is a geometry check, not a supported-volume or storage capability.
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Geometry {
    bytes: u64,
    seq_bits: u32,
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Location {
    pub seq: u64,
    pub page: usize,
    pub offset: usize,
}
impl Geometry {
    pub fn new(bytes: u64) -> Result<Self> {
        require(bytes >= 64 * PAGE as u64 && bytes <= u32::MAX as u64 &&
                bytes % PAGE as u64 == 0, Error::Geometry)?;
        // The native validators count every significant bit of the file size,
        // including the high bit for powers of two. 2 MiB => 67 - 22 = 45.
        let seq_bits = 67 - (64 - bytes.leading_zeros());
        Ok(Self{bytes,seq_bits})
    }
    pub const fn bytes(self) -> u64 { self.bytes }
    pub const fn seq_bits(self) -> u32 { self.seq_bits }
    pub const fn offset_bits(self) -> u32 { 64 - self.seq_bits }
    pub fn pages(self) -> usize { (self.bytes/PAGE as u64) as usize }
    pub fn encode(self, loc: Location) -> Result<u64> {
        require(loc.page >= FIRST_RECORD_PAGE && loc.page < self.pages() &&
                loc.offset >= DATA_OFF && loc.offset <= PAGE-RECORD_HEADER &&
                loc.offset % 8 == 0 && loc.seq < (1u64<<self.seq_bits),
                Error::Geometry)?;
        let abs = (loc.page as u64)*PAGE as u64 + loc.offset as u64;
        Ok((loc.seq << self.offset_bits()) | (abs>>3))
    }
    pub fn decode(self, raw: u64) -> Result<Location> {
        require(raw != 0,Error::Link)?;
        let abs = (raw & ((1u64<<self.offset_bits())-1))*8;
        let loc = Location {seq: raw>>self.offset_bits(),page:(abs/PAGE as u64) as usize,
                           offset:(abs%PAGE as u64) as usize};
        require(self.encode(loc)? == raw, Error::Link)?;
        Ok(loc)
    }
    pub fn check_link(self, raw: u64) -> Result<()> {
        if raw != 0 { self.decode(raw)?; } Ok(())
    }
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub enum Magic { Restart, Record }
impl Magic {
    fn bytes(self) -> &'static [u8;4] {
        match self { Self::Restart=>b"RSTR",Self::Record=>b"RCRD" }
    }
    pub const fn usa_offset(self) -> usize {
        match self { Self::Restart=>30,Self::Record=>40 }
    }
}
/// Decode all sector tags into a separate page. No partially decoded
/// output is returned on a validation error. Does not mutate source bytes.
pub fn unprotect(raw: &[u8], magic: Magic) -> Result<[u8;PAGE]> {
    require(raw.len()==PAGE,Error::Bounds)?;
    require(range(raw,0,4)?==magic.bytes(),Error::Signature)?;
    let off=magic.usa_offset();
    require(r16(raw,4)? as usize==off && r16(raw,6)? as usize==USA_COUNT,
            Error::Usa)?;
    let seq=r16(raw,off)?;
    require(seq!=0 && seq!=u16::MAX,Error::Usa)?;
    // Check *all* sector tags before copying anything.
    for i in 1..USA_COUNT {
        require(r16(raw,i*SECTOR-2)?==seq,Error::Usa)?;
    }
    let mut out=[0u8;PAGE]; out.copy_from_slice(raw);
    for i in 1..USA_COUNT {
        w16(&mut out,i*SECTOR-2,r16(raw,off+2*i)?)?;
    }
    Ok(out)
}
/// Protect an already-decoded in-memory page with an explicit caller-supplied
/// tag. Does not choose/advance a durable generation or perform I/O.
pub fn protect(decoded: &[u8], magic: Magic, seq:u16) -> Result<[u8;PAGE]> {
    require(decoded.len()==PAGE,Error::Bounds)?;
    require(range(decoded,0,4)?==magic.bytes(),Error::Signature)?;
    require(seq!=0 && seq!=u16::MAX,Error::Usa)?;
    let off=magic.usa_offset();
    let mut out=[0u8;PAGE]; out.copy_from_slice(decoded);
    w16(&mut out,4,off as u16)?; w16(&mut out,6,USA_COUNT as u16)?;
    w16(&mut out,off,seq)?;
    for i in 1..USA_COUNT {
        w16(&mut out,off+2*i,r16(decoded,i*SECTOR-2)?)?;
        w16(&mut out,i*SECTOR-2,seq)?;
    }
    Ok(out)
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub struct Restart {
    pub chkdsk_lsn:u64,
    pub current:u64,
    pub free:u16,
    pub in_use:u16,
    pub flags:u16,
    pub seq_bits:u32,
    pub log_bytes:u64,
    pub last_client_len:u32,
    pub revision:u32,
    pub client_oldest:u64,
    pub client_restart:u64,
    pub client_sequence:u16,
}
impl Restart {
    pub fn decode(b:&[u8],g:Geometry)->Result<Self> {
        require(b.len()==PAGE && range(b,0,4)?==b"RSTR",Error::Signature)?;
        require(r32(b,16)?==PAGE as u32 && r32(b,20)?==PAGE as u32 &&
                r16(b,24)?==48 && r16(b,26)?==1 && r16(b,28)?==1,
                Error::Geometry)?;
        let a=48;
        require(r16(b,a+8)?==1 && r16(b,a+20)?==224 && r16(b,a+22)?==64 &&
                r16(b,a+36)?==RECORD_HEADER as u16 &&
                r16(b,a+38)?==DATA_OFF as u16,Error::Geometry)?;
        let c=a+64;
        require(r16(b,c+16)?==NONE_CLIENT && r16(b,c+18)?==NONE_CLIENT &&
                r32(b,c+28)?==8 && range(b,c+32,8)?==b"N\0T\0F\0S\0",Error::Client)?;
        let s=Self{
            chkdsk_lsn:r64(b,8)?, current:r64(b,a)?,free:r16(b,a+10)?,
            in_use:r16(b,a+12)?,flags:r16(b,a+14)?,seq_bits:r32(b,a+16)?,
            log_bytes:r64(b,a+24)?,last_client_len:r32(b,a+32)?,revision:r32(b,a+40)?,
            client_oldest:r64(b,c)?,client_restart:r64(b,c+8)?,
            client_sequence:r16(b,c+20)?,
        };
        s.validate(g)?;Ok(s)
    }
    fn validate(self,g:Geometry)->Result<()> {
        require(self.log_bytes==g.bytes() && self.seq_bits==g.seq_bits(),
                Error::Geometry)?;
        match (self.free,self.in_use) {
            (NONE_CLIENT,0)=>{
                require(self.current!=0 && self.client_oldest!=0 &&
                        self.client_restart!=0 && self.client_oldest<=self.client_restart &&
                        self.client_restart<=self.current, Error::Link)?;
                g.decode(self.current)?;g.decode(self.client_oldest)?;
                g.decode(self.client_restart)?;
            }
            // Field shape only: do not infer a valid shutdown from these flags.
            (0,NONE_CLIENT)=>{
                require(self.client_restart==0 && self.client_oldest==0,Error::Client)?;
            }
            _=>return Err(Error::Client),
        }
        Ok(())
    }
    /// Writes defined fields into a decoded scratch buffer. Other bytes are
    /// preserved. The caller must separately call protect() to serialize USA.
    pub fn encode(self,b:&mut [u8],g:Geometry)->Result<()> {
        require(b.len()==PAGE,Error::Bounds)?;self.validate(g)?;
        range_mut(b,0,4)?.copy_from_slice(b"RSTR");
        w64(b,8,self.chkdsk_lsn)?;w32(b,16,PAGE as u32)?;
        w32(b,20,PAGE as u32)?;w16(b,24,48)?;w16(b,26,1)?;w16(b,28,1)?;
        let a=48;
        w64(b,a,self.current)?;w16(b,a+8,1)?;w16(b,a+10,self.free)?;
        w16(b,a+12,self.in_use)?;w16(b,a+14,self.flags)?;w32(b,a+16,self.seq_bits)?;
        w16(b,a+20,224)?;w16(b,a+22,64)?;w64(b,a+24,self.log_bytes)?;
        w32(b,a+32,self.last_client_len)?;w16(b,a+36,RECORD_HEADER as u16)?;
        w16(b,a+38,DATA_OFF as u16)?;w32(b,a+40,self.revision)?;
        let c=a+64;
        w64(b,c,self.client_oldest)?;w64(b,c+8,self.client_restart)?;
        w16(b,c+16,NONE_CLIENT)?;w16(b,c+18,NONE_CLIENT)?;
        w16(b,c+20,self.client_sequence)?;w32(b,c+28,8)?;
        range_mut(b,c+32,8)?.copy_from_slice(b"N\0T\0F\0S\0");
        Ok(())
    }
}

#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub enum PagePlace { Circular{physical:usize},Tail{physical:usize,destination:usize} }
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct RecordPage {
    pub place:PagePlace,
    /// LSN for circular pages, logical byte destination for tail pages.
    pub last_or_destination:u64,
    pub flags:u32,
    pub count:u16,
    pub position:u16,
    pub next_offset:u16,
    pub last_end_lsn:u64,
}
impl RecordPage {
    pub fn decode(b:&[u8],physical:usize,g:Geometry)->Result<Self> {
        require(b.len()==PAGE && range(b,0,4)?==b"RCRD",Error::Signature)?;
        let last=r64(b,8)?;
        let place=if physical==2||physical==3 {
            require(last%PAGE as u64==0,Error::Geometry)?;
            PagePlace::Tail{physical,destination:usize::try_from(last/PAGE as u64)
                .map_err(|_|Error::Bounds)?}
        } else { PagePlace::Circular{physical} };
        let s=Self{place,last_or_destination:last,flags:r32(b,16)?,count:r16(b,20)?,
            position:r16(b,22)?,next_offset:r16(b,24)?,last_end_lsn:r64(b,32)?};
        s.validate(g)?;Ok(s)
    }
    pub fn physical(self)->usize {
        match self.place {PagePlace::Circular{physical}|PagePlace::Tail{physical,..}=>physical}
    }
    pub fn logical(self)->usize {
        match self.place {PagePlace::Circular{physical}=>physical,
                          PagePlace::Tail{destination,..}=>destination}
    }
    fn validate(self,g:Geometry)->Result<()> {
        require(self.logical()>=FIRST_RECORD_PAGE && self.logical()<g.pages() &&
                self.position>0 && self.position<=self.count &&
                self.next_offset as usize>=DATA_OFF &&
                self.next_offset as usize<=PAGE &&
                self.next_offset%8==0,Error::Geometry)?;
        match self.place {
            PagePlace::Circular{physical}=>{
                require(physical>=FIRST_RECORD_PAGE && physical<g.pages(),Error::Geometry)?;
                g.check_link(self.last_or_destination)?;
            }
            PagePlace::Tail{physical,destination}=>{
                require((physical==2||physical==3) &&
                        self.last_or_destination==destination as u64*PAGE as u64,
                        Error::Geometry)?;
            }
        }
        g.check_link(self.last_end_lsn)?;
        Ok(())
    }
    pub fn encode(self,b:&mut [u8],g:Geometry)->Result<()> {
        require(b.len()==PAGE,Error::Bounds)?;self.validate(g)?;
        range_mut(b,0,4)?.copy_from_slice(b"RCRD");
        w64(b,8,self.last_or_destination)?;w32(b,16,self.flags)?;
        w16(b,20,self.count)?;w16(b,22,self.position)?;
        w16(b,24,self.next_offset)?;w64(b,32,self.last_end_lsn)?;Ok(())
    }
}

#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct RecordHeader {
    pub lsn:u64,pub prev:u64,pub undo_next:u64,pub client_len:u32,
    pub client_sequence:u16,pub client_index:u16,pub record_type:u32,
    pub transaction:u32,pub flags:u16,
}
impl RecordHeader {
    pub fn decode(b:&[u8],g:Geometry)->Result<Self> {
        require(b.len()>=RECORD_HEADER,Error::Bounds)?;
        let s=Self{lsn:r64(b,0)?,prev:r64(b,8)?,undo_next:r64(b,16)?,
            client_len:r32(b,24)?,client_sequence:r16(b,28)?,
            client_index:r16(b,30)?,record_type:r32(b,32)?,
            transaction:r32(b,36)?,flags:r16(b,40)?};
        s.validate(g)?;Ok(s)
    }
    fn validate(self,g:Geometry)->Result<()> {
        g.decode(self.lsn)?;g.check_link(self.prev)?;g.check_link(self.undo_next)?;
        require((self.prev==0||self.prev<self.lsn) &&
                (self.undo_next==0||self.undo_next<self.lsn),Error::Link)?;
        require(self.client_index==0 && (self.record_type==1||self.record_type==2)
                && self.client_len>0 && self.client_len as u64<=g.bytes(),
                Error::Record)
    }
    pub fn verify_location(self,g:Geometry,p:RecordPage,off:usize)->Result<()> {
        let loc=g.decode(self.lsn)?;
        require(loc.page==p.logical() && loc.offset==off,Error::Link)
    }
    pub fn encode(self,b:&mut [u8],g:Geometry)->Result<()> {
        require(b.len()>=RECORD_HEADER,Error::Bounds)?;self.validate(g)?;
        w64(b,0,self.lsn)?;w64(b,8,self.prev)?;w64(b,16,self.undo_next)?;
        w32(b,24,self.client_len)?;w16(b,28,self.client_sequence)?;
        w16(b,30,self.client_index)?;w32(b,32,self.record_type)?;
        w32(b,36,self.transaction)?;w16(b,40,self.flags)?;Ok(())
    }
}

#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct ActionHeader {
    pub redo:u16,pub undo:u16,pub redo_offset:u16,pub redo_len:u16,
    pub undo_offset:u16,pub undo_len:u16,pub target_attr:u16,pub lcn_count:u16,
    pub record_offset:u16,pub attr_offset:u16,pub cluster_block_offset:u16,
    pub target_blocks:u16,pub target_vcn:i64,
}
impl ActionHeader {
    pub fn decode(b:&[u8])->Result<Self> {
        let s=Self{redo:r16(b,0)?,undo:r16(b,2)?,redo_offset:r16(b,4)?,
            redo_len:r16(b,6)?,undo_offset:r16(b,8)?,undo_len:r16(b,10)?,
            target_attr:r16(b,12)?,lcn_count:r16(b,14)?,record_offset:r16(b,16)?,
            attr_offset:r16(b,18)?,cluster_block_offset:r16(b,20)?,
            target_blocks:r16(b,22)?,target_vcn:r64(b,24)? as i64};
        s.validate(b.len())?;Ok(s)
    }
    fn validate(self,len:usize)->Result<()> {
        let floor=32+(self.lcn_count as usize)*8;
        require(floor<=len,Error::Bounds)?;
        for (off,n) in [(self.redo_offset,self.redo_len),(self.undo_offset,self.undo_len)] {
            if n>0 {
                require(off as usize>=floor && off%8==0 &&
                        off as usize+n as usize<=len,Error::Bounds)?;
            }
        }
        if self.redo_len>0&&self.undo_len>0 {
            let r=self.redo_offset as usize;let u=self.undo_offset as usize;
            require(r+self.redo_len as usize<=u || u+self.undo_len as usize<=r ||
                    (r==u&&self.redo_len==self.undo_len),Error::Record)?;
        }
        Ok(())
    }
    pub fn redo_bytes(self,b:&[u8])->Result<&[u8]> {
        self.validate(b.len())?;
        if self.redo_len==0 {Ok(&[])}else{range(b,self.redo_offset as usize,self.redo_len as usize)}
    }
    pub fn undo_bytes(self,b:&[u8])->Result<&[u8]> {
        self.validate(b.len())?;
        if self.undo_len==0 {Ok(&[])}else{range(b,self.undo_offset as usize,self.undo_len as usize)}
    }
    pub fn lcn(self,b:&[u8],i:usize)->Result<i64> {
        self.validate(b.len())?;require(i<self.lcn_count as usize,Error::Bounds)?;
        Ok(r64(b,32+i*8)? as i64)
    }
    pub fn encode_header(self,b:&mut[u8])->Result<()> {
        self.validate(b.len())?;
        for (i,v) in [self.redo,self.undo,self.redo_offset,self.redo_len,
                      self.undo_offset,self.undo_len,self.target_attr,self.lcn_count,
                      self.record_offset,self.attr_offset,self.cluster_block_offset,
                      self.target_blocks].into_iter().enumerate() {w16(b,i*2,v)?;}
        w64(b,24,self.target_vcn as u64)?;Ok(())
    }
    pub fn encode(self,b:&mut[u8],lcns:&[i64],redo:&[u8],undo:&[u8])->Result<()> {
        self.validate(b.len())?;
        require(lcns.len()==self.lcn_count as usize && redo.len()==self.redo_len as usize &&
                undo.len()==self.undo_len as usize,Error::Bounds)?;
        if self.redo_len>0 && self.redo_offset==self.undo_offset && self.undo_len>0 {
            require(redo==undo,Error::Record)?;
        }
        self.encode_header(b)?;
        for (i,lcn) in lcns.iter().enumerate(){w64(b,32+i*8,*lcn as u64)?;}
        if !redo.is_empty(){range_mut(b,self.redo_offset as usize,redo.len())?.copy_from_slice(redo);}
        if !undo.is_empty(){range_mut(b,self.undo_offset as usize,undo.len())?.copy_from_slice(undo);}
        Ok(())
    }
}

#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct Checkpoint {
    pub start:u64,pub table_lsns:[u64;4],pub table_lengths:[u32;4],
    pub usn_restart_offset:i64,pub last_lsn:u64,pub cluster_bytes:u32,
    pub reserved:u32,pub usn_reference:u64,pub usn_base:i64,pub oldest:u64,
}
impl Checkpoint {
    pub fn decode(b:&[u8],g:Geometry,record_lsn:u64)->Result<Self>{
        require(b.len()==112 && r32(b,0)?==1 && r32(b,4)?==0,Error::Geometry)?;
        let mut s=Self{start:r64(b,8)?,table_lsns:[0;4],table_lengths:[0;4],
            usn_restart_offset:r64(b,64)? as i64,last_lsn:r64(b,72)?,
            cluster_bytes:r32(b,80)?,reserved:r32(b,84)?,usn_reference:r64(b,88)?,
            usn_base:r64(b,96)? as i64,oldest:r64(b,104)?};
        for i in 0..4{s.table_lsns[i]=r64(b,16+8*i)?;
                       s.table_lengths[i]=r32(b,48+4*i)?;}
        s.validate(g,record_lsn)?;Ok(s)
    }
    fn validate(self,g:Geometry,record_lsn:u64)->Result<()> {
        g.decode(record_lsn)?;g.decode(self.start)?;g.decode(self.oldest)?;
        require(self.start<record_lsn && self.oldest<=record_lsn &&
                (self.cluster_bytes==512||self.cluster_bytes==4096),Error::Geometry)?;
        for i in 0..4 {
            let l=self.table_lsns[i];let n=self.table_lengths[i];
            require((l==0)==(n==0),Error::Link)?;
            if l!=0{g.decode(l)?;require(self.start<=l&&l<record_lsn&&n as u64<=g.bytes(),Error::Link)?;}
        }
        Ok(())
    }
    pub fn encode(self,b:&mut[u8],g:Geometry,record_lsn:u64)->Result<()> {
        require(b.len()==112,Error::Bounds)?;self.validate(g,record_lsn)?;
        w32(b,0,1)?;w32(b,4,0)?;w64(b,8,self.start)?;
        for i in 0..4{w64(b,16+i*8,self.table_lsns[i])?;w32(b,48+i*4,self.table_lengths[i])?;}
        w64(b,64,self.usn_restart_offset as u64)?;w64(b,72,self.last_lsn)?;
        w32(b,80,self.cluster_bytes)?;w32(b,84,self.reserved)?;
        w64(b,88,self.usn_reference)?;w64(b,96,self.usn_base as u64)?;w64(b,104,self.oldest)?;Ok(())
    }
}

#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct TableHeader {
    pub entry_size:u16,pub capacity:u16,pub allocated:u16,pub reserved:[u16;3],
    pub free_goal:u32,pub first_free:u32,pub last_free:u32,
}
impl TableHeader {
    fn extent(self)->Result<usize>{
        require(self.entry_size>=8 && self.entry_size%8==0 &&
                self.capacity>0 && self.allocated<=self.capacity,Error::Table)?;
        let n=(self.entry_size as usize).checked_mul(self.capacity as usize).ok_or(Error::Overflow)?;
        24usize.checked_add(n).ok_or(Error::Overflow)
    }
    pub fn entry(self,b:&[u8],index:usize)->Result<&[u8]>{
        require(index<self.capacity as usize&&b.len()==self.extent()?,Error::Table)?;
        range(b,24+index*self.entry_size as usize,self.entry_size as usize)
    }
    fn index(self,offset:u32)->Result<usize>{
        self.extent()?;
        let off=offset as usize;let size=self.entry_size as usize;
        require(off>=24&&(off-24)%size==0&&(off-24)/size<self.capacity as usize,
                Error::Table)?;Ok((off-24)/size)
    }
    pub fn at_offset(self,b:&[u8],off:u32)->Result<&[u8]>{self.entry(b,self.index(off)?)}
    pub fn validate(self,b:&[u8])->Result<()>{
        require(b.len()==self.extent()?,Error::Table)?;
        let mut allocated=0;
        for i in 0..self.capacity as usize{
            if r32(self.entry(b,i)?,0)?==ALLOCATED{allocated+=1;}
        }
        require(allocated==self.allocated as usize,Error::Table)?;
        let mut off=self.first_free;
        let free=self.capacity-self.allocated;
        let mut count=0;let mut last=0;
        while off!=0{
            // A cycle or overlong chain cannot exhaust this bounded count.
            require(count<free,Error::Table)?;
            let n=r32(self.at_offset(b,off)?,0)?;
            require(n!=ALLOCATED,Error::Table)?;
            last=off;off=n;count+=1;
        }
        require(count==free && last==self.last_free,Error::Table)
    }
    pub fn decode(b:&[u8])->Result<Self>{
        let s=Self{entry_size:r16(b,0)?,capacity:r16(b,2)?,allocated:r16(b,4)?,
            reserved:[r16(b,6)?,r16(b,8)?,r16(b,10)?],free_goal:r32(b,12)?,
            first_free:r32(b,16)?,last_free:r32(b,20)?};
        s.validate(b)?;Ok(s)
    }
    pub fn encode(self,b:&mut[u8])->Result<()>{
        // Entries must already have been laid out; no table allocation policy.
        self.validate(b)?;
        w16(b,0,self.entry_size)?;w16(b,2,self.capacity)?;w16(b,4,self.allocated)?;
        for i in 0..3{w16(b,6+2*i,self.reserved[i])?;}
        w32(b,12,self.free_goal)?;w32(b,16,self.first_free)?;w32(b,20,self.last_free)?;Ok(())
    }
}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct OpenAttribute {
    pub bytes_per_index:u32,pub ty:u32,pub flags_raw:u32,
    pub file_reference:u64,pub open_lsn:u64,pub opaque:u64,
}
impl OpenAttribute {
    pub fn decode(b:&[u8])->Result<Self>{
        require(b.len()==40 && r32(b,0)?==ALLOCATED,Error::Table)?;
        Ok(Self{bytes_per_index:r32(b,4)?,ty:r32(b,8)?,flags_raw:r32(b,12)?,
                file_reference:r64(b,16)?,open_lsn:r64(b,24)?,opaque:r64(b,32)?})
    }
    pub fn encode(self,b:&mut[u8])->Result<()>{
        require(b.len()==40,Error::Bounds)?;
        w32(b,0,ALLOCATED)?;w32(b,4,self.bytes_per_index)?;w32(b,8,self.ty)?;
        w32(b,12,self.flags_raw)?;w64(b,16,self.file_reference)?;
        w64(b,24,self.open_lsn)?;w64(b,32,self.opaque)?;Ok(())
    }
}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct DirtyPage {
    pub target_attr:u32,pub transfer_len:u32,pub lcn_count:u32,
    pub vcn:u64,pub oldest:u64,
}
impl DirtyPage {
    fn validate(self,b:&[u8])->Result<()>{
        let n=usize::try_from(self.lcn_count).map_err(|_|Error::Bounds)?;
        require(b.len()>=32&&(b.len()-32)%8==0&&n<=(b.len()-32)/8,Error::Table)
    }
    pub fn decode(b:&[u8])->Result<Self>{
        require(b.len()>=32&&r32(b,0)?==ALLOCATED,Error::Table)?;
        let s=Self{target_attr:r32(b,4)?,transfer_len:r32(b,8)?,lcn_count:r32(b,12)?,
            vcn:r64(b,16)?,oldest:r64(b,24)?};s.validate(b)?;Ok(s)
    }
    pub fn lcn(self,b:&[u8],i:usize)->Result<u64>{
        self.validate(b)?;require(i<self.lcn_count as usize,Error::Bounds)?;r64(b,32+i*8)
    }
    pub fn encode(self,b:&mut[u8],lcns:&[u64])->Result<()>{
        self.validate(b)?;require(lcns.len()==self.lcn_count as usize,Error::Bounds)?;
        w32(b,0,ALLOCATED)?;w32(b,4,self.target_attr)?;w32(b,8,self.transfer_len)?;
        w32(b,12,self.lcn_count)?;w64(b,16,self.vcn)?;w64(b,24,self.oldest)?;
        for (i,lcn) in lcns.iter().enumerate(){w64(b,32+8*i,*lcn)?;}Ok(())
    }
}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct Transaction {
    pub state:u8,pub reserved:[u8;3],pub first:u64,pub prev:u64,
    pub undo_next:u64,pub undo_records:u32,pub undo_len:u32,
}
impl Transaction {
    pub fn decode(b:&[u8],g:Geometry)->Result<Self>{
        require(b.len()==40&&r32(b,0)?==ALLOCATED,Error::Table)?;
        let s=Self{state:b[4],reserved:[b[5],b[6],b[7]],first:r64(b,8)?,
            prev:r64(b,16)?,undo_next:r64(b,24)?,undo_records:r32(b,32)?,undo_len:r32(b,36)?};
        s.validate(g)?;Ok(s)
    }
    fn validate(self,g:Geometry)->Result<()>{
        require((1..=3).contains(&self.state)&&self.first!=0&&self.prev>=self.first,
                Error::Table)?;
        g.decode(self.first)?;g.decode(self.prev)?;g.check_link(self.undo_next)?;Ok(())
    }
    pub fn encode(self,b:&mut[u8],g:Geometry)->Result<()>{
        require(b.len()==40,Error::Bounds)?;self.validate(g)?;
        w32(b,0,ALLOCATED)?;b[4]=self.state;b[5..8].copy_from_slice(&self.reserved);
        w64(b,8,self.first)?;w64(b,16,self.prev)?;w64(b,24,self.undo_next)?;
        w32(b,32,self.undo_records)?;w32(b,36,self.undo_len)?;Ok(())
    }
}


/// One v1.1 attribute-name entry (UTF-16LE bytes, then a NUL code unit).
/// This does not interpret UTF-16 or allocate names.
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct AttributeName<'a> {
    pub slot:u16,
    pub utf16le:&'a [u8],
}
impl<'a> AttributeName<'a> {
    pub fn encoded_len(self)->Result<usize>{
        require(self.slot!=0 && !self.utf16le.is_empty() &&
                self.utf16le.len()%2==0 && self.utf16le.len()<=u16::MAX as usize,
                Error::Table)?;
        Ok(6+self.utf16le.len())
    }
    /// Accept an all-zero trailing terminator/padding as end, otherwise a
    /// complete entry only. Return the number of bytes consumed by the entry.
    pub fn decode_prefix(b:&'a[u8])->Result<Option<(Self,usize)>>{
        if b.iter().all(|&x|x==0){return Ok(None);}
        let slot=r16(b,0)?;
        let n=r16(b,2)? as usize;
        let s=Self{slot,utf16le:range(b,4,n)?};
        let extent=s.encoded_len()?;
        require(range(b,4+n,2)?==[0,0],Error::Table)?;
        Ok(Some((s,extent)))
    }
    pub fn encode(self,b:&mut[u8])->Result<usize>{
        let n=self.encoded_len()?;
        require(b.len()>=n,Error::Bounds)?;
        w16(b,0,self.slot)?;w16(b,2,self.utf16le.len() as u16)?;
        range_mut(b,4,self.utf16le.len())?.copy_from_slice(self.utf16le);
        w16(b,n-2,0)?;Ok(n)
    }
}

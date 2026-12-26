//! Combined durable head+tail packed redo architecture, pure in-memory model.
//! No device, filesystem, kernel, unsafe or external dependency. Two
//! persistence edges retained; fixed directory, exact absolute cursors.
#![no_std]
#![forbid(unsafe_code)]
extern crate alloc;
#[cfg(test)]
extern crate std;
use alloc::{
    collections::{BTreeMap, BTreeSet, VecDeque},
    vec,
    vec::Vec,
};

pub const B: usize = 4096;
pub const DIRECTORY: usize = 14;
pub const POOL: usize = 258;
pub const LOG_BLOCKS: usize = 2 + DIRECTORY + POOL; // exactly old v3 274 blocks
pub const MEMBERS: usize = 8;
pub const PER_MEMBER: usize = 32;
pub const DATA_MAX: usize = MEMBERS * PER_MEMBER;
const VERSION: u32 = 2;
const TAIL_MAGIC: &[u8; 8] = b"RNTFWT02";
const DESC_MAGIC: &[u8; 8] = b"RNTFWD02";
const HEADER_MAGIC: &[u8; 8] = b"RNTFWH02";
const BASE: usize = 128;
const MEMBER_BYTES: usize = 40;
const ITEM_BYTES: usize = 16;
const CRC: usize = B - 4;
pub type Block = [u8; B];
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Error {
    Invalid,
    Corrupt,
    Io,
    Full,
    Overflow,
    Latched,
}
pub type Res<T> = Result<T, Error>;
pub trait Io {
    fn read(&mut self, p: u64) -> Res<Block>;
    fn write(&mut self, p: u64, b: &Block) -> Res<()>;
    fn flush(&mut self) -> Res<()>;
    fn write_payloads(&mut self, blocks: &[(u64, &Block)]) -> Res<()> {
        if blocks.is_empty() || blocks.len() > POOL + 1 {
            return Err(Error::Invalid);
        }
        for (p, b) in blocks {
            self.write(*p, b)?;
        }
        Ok(())
    }
}
fn plus(a: u64, b: u64) -> Res<u64> {
    a.checked_add(b).ok_or(Error::Overflow)
}
fn bytes(b: &[u8], p: usize, n: usize) -> Res<&[u8]> {
    b.get(p..p.checked_add(n).ok_or(Error::Overflow)?)
        .ok_or(Error::Corrupt)
}
fn put(b: &mut [u8], p: usize, x: &[u8]) -> Res<()> {
    b.get_mut(p..p.checked_add(x.len()).ok_or(Error::Overflow)?)
        .ok_or(Error::Invalid)?
        .copy_from_slice(x);
    Ok(())
}
fn u32_at(b: &[u8], p: usize) -> Res<u32> {
    Ok(u32::from_le_bytes(
        bytes(b, p, 4)?.try_into().map_err(|_| Error::Corrupt)?,
    ))
}
fn u64_at(b: &[u8], p: usize) -> Res<u64> {
    Ok(u64::from_le_bytes(
        bytes(b, p, 8)?.try_into().map_err(|_| Error::Corrupt)?,
    ))
}
fn p32(b: &mut [u8], p: usize, x: u32) -> Res<()> {
    put(b, p, &x.to_le_bytes())
}
fn p64(b: &mut [u8], p: usize, x: u64) -> Res<()> {
    put(b, p, &x.to_le_bytes())
}
fn zeros(b: &[u8], start: usize, end: usize) -> Res<()> {
    if b.get(start..end)
        .ok_or(Error::Corrupt)?
        .iter()
        .any(|&v| v != 0)
    {
        Err(Error::Corrupt)
    } else {
        Ok(())
    }
}
const fn crc_table() -> [u32; 256] {
    let mut t = [0; 256];
    let mut i = 0;
    while i < 256 {
        let mut x = i as u32;
        let mut j = 0;
        while j < 8 {
            x = (x >> 1) ^ if x & 1 != 0 { 0x82f63b78 } else { 0 };
            j += 1;
        }
        t[i] = x;
        i += 1;
    }
    t
}
const TABLE: [u32; 256] = crc_table();
pub fn crc32c(b: &[u8]) -> u32 {
    let mut x = !0u32;
    for &v in b {
        x = (x >> 8) ^ TABLE[((x ^ v as u32) & 255) as usize];
    }
    !x
}
fn seal(b: &mut Block) -> Res<()> {
    let c = crc32c(&b[..CRC]);
    p32(b, CRC, c)
}
fn sealed(b: &Block) -> Res<bool> {
    Ok(u32_at(b, CRC)? == crc32c(&b[..CRC]))
}

/// The physical model maps the exact 274 log blocks at `base`, not a
/// caller-controlled raw device. All home blocks are outside this range.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Layout {
    pub id: u64,
    pub base: u64,
    pub total: u64,
}
impl Layout {
    pub fn new(id: u64, base: u64, total: u64) -> Res<Self> {
        if id == 0 || total == 0 || plus(base, LOG_BLOCKS as u64)? > total {
            return Err(Error::Invalid);
        }
        Ok(Self { id, base, total })
    }
    fn validate(self) -> Res<()> {
        Self::new(self.id, self.base, self.total).map(|_| ())
    }
    fn tail(self, slot: usize) -> Res<u64> {
        if slot > 1 {
            return Err(Error::Invalid);
        }
        plus(self.base, slot as u64)
    }
    fn directory(self, seq: u64) -> Res<u64> {
        if seq == 0 {
            return Err(Error::Invalid);
        }
        plus(self.base, 2 + (seq - 1) % DIRECTORY as u64)
    }
    fn payload(self, cursor: u64) -> Res<u64> {
        plus(self.base, 2 + DIRECTORY as u64 + cursor % POOL as u64)
    }
    fn home(self, p: u64) -> Res<()> {
        if p >= self.total || (p >= self.base && p < plus(self.base, LOG_BLOCKS as u64)?) {
            return Err(Error::Invalid);
        }
        Ok(())
    }
}
fn common(l: Layout, b: &mut [u8], magic: &[u8; 8]) -> Res<()> {
    b.fill(0);
    put(b, 0, magic)?;
    p32(b, 8, VERSION)?;
    p64(b, 16, l.id)?;
    p64(b, 24, l.base)?;
    p64(b, 32, l.total)?;
    p32(b, 40, DIRECTORY as u32)?;
    p32(b, 44, POOL as u32)
}
fn verify_common(l: Layout, b: &[u8], magic: &[u8; 8]) -> Res<()> {
    if bytes(b, 0, 8)? != magic
        || u32_at(b, 8)? != VERSION
        || u64_at(b, 16)? != l.id
        || u64_at(b, 24)? != l.base
        || u64_at(b, 32)? != l.total
        || u32_at(b, 40)? != DIRECTORY as u32
        || u32_at(b, 44)? != POOL as u32
    {
        return Err(Error::Corrupt);
    }
    zeros(b, 12, 16)?;
    zeros(b, 48, 64)
}
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct FileMap {
    pub owner: u64,
    pub generation: u64,
    pub blocks: Vec<u64>,
}
#[derive(Clone, Debug)]
pub struct Mapper {
    layout: Layout,
    files: Vec<FileMap>,
}
impl Mapper {
    pub fn new(l: Layout, files: Vec<FileMap>) -> Res<Self> {
        l.validate()?;
        let mut owners = BTreeSet::new();
        let mut targets = BTreeSet::new();
        for f in &files {
            if f.owner == 0 || f.generation == 0 || f.blocks.is_empty() || !owners.insert(f.owner) {
                return Err(Error::Invalid);
            }
            for &p in &f.blocks {
                l.home(p)?;
                if !targets.insert(p) {
                    return Err(Error::Invalid);
                }
            }
        }
        Ok(Self { layout: l, files })
    }
    pub fn plan(&self, owner: u64, generation: u64, off: u64, len: u64) -> Res<&[u64]> {
        let (start, count) = rounded(off, len)?;
        let f = self
            .files
            .iter()
            .find(|f| f.owner == owner && f.generation == generation)
            .ok_or(Error::Invalid)?;
        f.blocks
            .get(start..start.checked_add(count).ok_or(Error::Overflow)?)
            .ok_or(Error::Invalid)
    }
    pub fn physical(&self, owner: u64, index: usize) -> Res<u64> {
        self.files
            .iter()
            .find(|f| f.owner == owner)
            .and_then(|f| f.blocks.get(index).copied())
            .ok_or(Error::Invalid)
    }
}
fn rounded(off: u64, len: u64) -> Res<(usize, usize)> {
    if len == 0 || len > (PER_MEMBER * B) as u64 {
        return Err(Error::Invalid);
    }
    let start = off / B as u64;
    let end = plus(plus(off, len)?, B as u64 - 1)? / B as u64;
    let n = usize::try_from(end.checked_sub(start).ok_or(Error::Invalid)?)
        .map_err(|_| Error::Overflow)?;
    if !(1..=PER_MEMBER).contains(&n) {
        return Err(Error::Invalid);
    }
    Ok((usize::try_from(start).map_err(|_| Error::Overflow)?, n))
}
/// Exact logical request and independently prepared full rounded postimages.
/// Caller merges partial edges from newest visible overlay under serializer,
/// analogous to kernel C/Rust mapping plan; model validates their exact span.
#[derive(Clone, Debug)]
pub struct Request {
    pub owner: u64,
    pub generation: u64,
    pub off: u64,
    pub len: u64,
    pub data: Vec<Block>,
}
#[derive(Clone, Debug, PartialEq, Eq)]
struct Rec {
    owner: u64,
    generation: u64,
    off: u64,
    len: u64,
    targets: Vec<u64>,
    data: Vec<Block>,
}
/// The exact absolute end of an epoch; seal is the independently sealed
/// directory descriptor's CRC, chained from the preceding descriptor.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Point {
    epoch: u64,
    member: u64,
    payload: u64,
    seal: u32,
}
const ZERO: Point = Point {
    epoch: 0,
    member: 0,
    payload: 0,
    seal: 0,
};
impl Point {
    fn valid(self) -> Res<()> {
        if self.epoch == 0 {
            return if self == ZERO {
                Ok(())
            } else {
                Err(Error::Corrupt)
            };
        }
        if self.member < self.epoch
            || self.payload < self.member
            || self
                .epoch
                .checked_mul(MEMBERS as u64)
                .is_some_and(|max| self.member > max)
            || self
                .member
                .checked_mul(PER_MEMBER as u64)
                .and_then(|v| v.checked_add(self.epoch.checked_mul(2)?))
                .is_some_and(|max| self.payload > max)
        {
            return Err(Error::Corrupt);
        }
        Ok(())
    }
    fn put(self, b: &mut [u8], at: usize) -> Res<()> {
        self.valid()?;
        p64(b, at, self.epoch)?;
        p64(b, at + 8, self.member)?;
        p64(b, at + 16, self.payload)?;
        p32(b, at + 24, self.seal)
    }
    fn get(b: &[u8], at: usize) -> Res<Self> {
        let p = Self {
            epoch: u64_at(b, at)?,
            member: u64_at(b, at + 8)?,
            payload: u64_at(b, at + 16)?,
            seal: u32_at(b, at + 24)?,
        };
        zeros(b, at + 28, at + 32)?;
        p.valid()?;
        Ok(p)
    }
}
/// Exact monotone movement. Empty movements keep the CRC boundary identical.
fn movement(old: Point, new: Point, max_epochs: u64) -> Res<(u64, u64, u64)> {
    old.valid()?;
    new.valid()?;
    let e = new.epoch.checked_sub(old.epoch).ok_or(Error::Corrupt)?;
    let m = new.member.checked_sub(old.member).ok_or(Error::Corrupt)?;
    let p = new.payload.checked_sub(old.payload).ok_or(Error::Corrupt)?;
    if e == 0 {
        return if old == new {
            Ok((0, 0, 0))
        } else {
            Err(Error::Corrupt)
        };
    }
    if e > max_epochs
        || m < e
        || m > e * MEMBERS as u64
        || p < m
        || p > POOL as u64
        || p > m * PER_MEMBER as u64 + 2 * e
    {
        return Err(Error::Corrupt);
    }
    Ok((e, m, p))
}
/// This is the ONLY commit/retirement witness. A valid prepared descriptor
/// beyond head is not a commit. Two alternating blocks; never overwrite
/// selected current witness until a newer witness is durable.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Witness {
    generation: u64,
    tail: Point,
    head: Point,
}
impl Witness {
    fn valid(self) -> Res<()> {
        if self.generation == 0
            || (self.head == ZERO && self.generation > 2)
            || self.head.epoch > self.generation.saturating_sub(2)
        {
            return Err(Error::Corrupt);
        }
        movement(self.tail, self.head, DIRECTORY as u64)?;
        Ok(())
    }
    fn follows(self, old: Self) -> Res<()> {
        self.valid()?;
        old.valid()?;
        if old.generation.checked_add(1) != Some(self.generation) {
            return Err(Error::Corrupt);
        }
        let (he, _, hp) = movement(old.head, self.head, 1)?;
        let (te, _, _) = movement(old.tail, self.tail, DIRECTORY as u64)?;
        movement(self.tail, old.head, DIRECTORY as u64)?; // cannot retire newly appended data
        if he == 0 && te == 0 {
            return if old.generation == 1
                && self.generation == 2
                && self.head == ZERO
                && self.tail == ZERO
            {
                Ok(())
            } else {
                Err(Error::Corrupt)
            };
        }
        if he > 0 {
            let (oe, _, op) = movement(old.tail, old.head, DIRECTORY as u64)?;
            // Fused append must fit the OLD free ring, not space released
            // by the proposed new tail. Both ordinary and fused use this.
            if oe >= DIRECTORY as u64 || plus(op, hp)? > POOL as u64 {
                return Err(Error::Corrupt);
            }
        }
        Ok(())
    }
    fn encode(self, l: Layout) -> Res<Block> {
        self.valid()?;
        let mut b = [0; B];
        common(l, &mut b, TAIL_MAGIC)?;
        p64(&mut b, 64, self.generation)?;
        self.tail.put(&mut b, 72)?;
        self.head.put(&mut b, 104)?;
        seal(&mut b)?;
        Ok(b)
    }
    fn decode(b: &Block, l: Layout) -> Res<Option<Self>> {
        if !sealed(b)? {
            return Ok(None);
        }
        verify_common(l, b, TAIL_MAGIC)?;
        zeros(b, 136, CRC)?;
        let w = Self {
            generation: u64_at(b, 64)?,
            tail: Point::get(b, 72)?,
            head: Point::get(b, 104)?,
        };
        w.valid()?;
        Ok(Some(w))
    }
}
fn metadata_size(m: usize, d: usize) -> Res<usize> {
    if !(1..=MEMBERS).contains(&m) || d < m || d > m * PER_MEMBER || d > DATA_MAX {
        return Err(Error::Invalid);
    }
    BASE.checked_add(m.checked_mul(MEMBER_BYTES).ok_or(Error::Overflow)?)
        .and_then(|x| x.checked_add(d.checked_mul(ITEM_BYTES)?))
        .ok_or(Error::Overflow)
}
fn header_len(m: usize, d: usize) -> Res<usize> {
    let n = metadata_size(m, d)?;
    if n <= CRC {
        return Ok(0);
    }
    let h = n.div_ceil(B);
    if !(1..=2).contains(&h) {
        return Err(Error::Invalid);
    }
    Ok(h)
}
/// Directory descriptors are NOT independently committed. They and the
/// complete data are durable before the alternate witness can publish head.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Desc {
    epoch: u64,
    first: u64,
    start: u64,
    members: usize,
    data: usize,
    headers: usize,
    total: usize,
    header_crc: u32,
    previous: u32,
    fingerprint: u32,
}
impl Desc {
    fn end(self) -> Res<u64> {
        plus(self.start, self.total as u64)
    }
    fn last(self) -> Res<u64> {
        plus(
            self.first,
            self.members.checked_sub(1).ok_or(Error::Corrupt)? as u64,
        )
    }
    fn point(self) -> Res<Point> {
        Ok(Point {
            epoch: self.epoch,
            member: self.last()?,
            payload: self.end()?,
            seal: self.fingerprint,
        })
    }
    fn valid(self) -> Res<()> {
        if self.epoch == 0
            || self.first == 0
            || header_len(self.members, self.data).map_err(|_| Error::Corrupt)? != self.headers
            || self.headers.checked_add(self.data) != Some(self.total)
            || self.total > POOL
            || (self.headers == 0 && self.header_crc != 0)
        {
            return Err(Error::Corrupt);
        }
        self.end()?;
        self.last()?;
        Ok(())
    }
    fn follows(self, p: Point) -> Res<()> {
        self.valid()?;
        if self.epoch != plus(p.epoch, 1)?
            || self.first != plus(p.member, 1)?
            || self.start != p.payload
            || self.previous != p.seal
        {
            return Err(Error::Corrupt);
        }
        Ok(())
    }
    fn fields(self, b: &mut [u8]) -> Res<()> {
        p64(b, 64, self.epoch)?;
        p64(b, 72, self.first)?;
        p64(b, 80, self.start)?;
        p32(b, 88, self.members as u32)?;
        p32(b, 92, self.data as u32)?;
        p32(b, 96, self.headers as u32)?;
        p32(b, 100, self.total as u32)?;
        p32(b, 108, self.previous)
    }
    fn from_fields(b: &[u8], head_crc: u32, fingerprint: u32) -> Res<Self> {
        let d = Self {
            epoch: u64_at(b, 64)?,
            first: u64_at(b, 72)?,
            start: u64_at(b, 80)?,
            members: u32_at(b, 88)? as usize,
            data: u32_at(b, 92)? as usize,
            headers: u32_at(b, 96)? as usize,
            total: u32_at(b, 100)? as usize,
            header_crc: head_crc,
            previous: u32_at(b, 108)?,
            fingerprint,
        };
        d.valid()?;
        Ok(d)
    }
    fn decode(b: &Block, l: Layout) -> Res<Self> {
        if !sealed(b)? {
            return Err(Error::Corrupt);
        }
        verify_common(l, b, DESC_MAGIC)?;
        zeros(b, 112, BASE)?;
        let d = Self::from_fields(b, u32_at(b, 104)?, u32_at(b, CRC)?)?;
        if d.headers != 0 {
            zeros(b, BASE, CRC)?;
        }
        Ok(d)
    }
}
#[derive(Clone, Debug, PartialEq, Eq)]
struct Epoch {
    desc: Desc,
    records: Vec<Rec>,
}
impl Epoch {
    fn from_requests(map: &Mapper, prev: Point, requests: &[Request]) -> Res<Self> {
        if !(1..=MEMBERS).contains(&requests.len()) {
            return Err(Error::Invalid);
        }
        let mut used = BTreeSet::new();
        let mut records = Vec::with_capacity(requests.len());
        let mut data = 0usize;
        for q in requests {
            let targets = map.plan(q.owner, q.generation, q.off, q.len)?;
            if targets.len() != q.data.len() {
                return Err(Error::Invalid);
            }
            for &p in targets {
                if !used.insert(p) {
                    return Err(Error::Invalid);
                }
            }
            data = data.checked_add(q.data.len()).ok_or(Error::Overflow)?;
            records.push(Rec {
                owner: q.owner,
                generation: q.generation,
                off: q.off,
                len: q.len,
                targets: targets.to_vec(),
                data: q.data.clone(),
            });
        }
        let headers = header_len(records.len(), data)?;
        let desc = Desc {
            epoch: plus(prev.epoch, 1)?,
            first: plus(prev.member, 1)?,
            start: prev.payload,
            members: records.len(),
            data,
            headers,
            total: data + headers,
            header_crc: 0,
            previous: prev.seal,
            fingerprint: 0,
        };
        desc.follows(prev)?;
        Ok(Self { desc, records })
    }
    fn metadata(&self, b: &mut [u8]) -> Res<()> {
        let d = self.desc;
        let mut item = BASE + d.members * MEMBER_BYTES;
        let mut seen = 0;
        if self.records.len() != d.members {
            return Err(Error::Invalid);
        }
        for (i, r) in self.records.iter().enumerate() {
            let n = r.targets.len();
            if !(1..=PER_MEMBER).contains(&n)
                || r.data.len() != n
                || rounded(r.off, r.len)?.1 != n
                || r.owner == 0
                || r.generation == 0
            {
                return Err(Error::Invalid);
            }
            let p = BASE + i * MEMBER_BYTES;
            p64(b, p, r.owner)?;
            p64(b, p + 8, r.generation)?;
            p64(b, p + 16, r.off)?;
            p64(b, p + 24, r.len)?;
            p32(b, p + 32, n as u32)?;
            for (&target, block) in r.targets.iter().zip(&r.data) {
                p64(b, item, target)?;
                p32(b, item + 8, crc32c(block))?;
                item += ITEM_BYTES;
                seen += 1;
            }
        }
        if seen != d.data || item != metadata_size(d.members, d.data)? {
            return Err(Error::Invalid);
        }
        Ok(())
    }
    fn prepare(&mut self, l: Layout) -> Res<(Vec<u8>, Block)> {
        let mut h = vec![0; self.desc.headers * B];
        let mut dir = [0; B];
        if self.desc.headers != 0 {
            common(l, &mut h, HEADER_MAGIC)?;
            self.desc.fields(&mut h)?;
            self.metadata(&mut h)?;
            self.desc.header_crc = crc32c(&h);
        }
        common(l, &mut dir, DESC_MAGIC)?;
        self.desc.fields(&mut dir)?;
        p32(&mut dir, 104, self.desc.header_crc)?;
        if self.desc.headers == 0 {
            self.metadata(&mut dir[..CRC])?;
        }
        self.desc.valid()?;
        seal(&mut dir)?;
        self.desc.fingerprint = u32_at(&dir, CRC)?;
        Ok((h, dir))
    }
    fn load(io: &mut impl Io, l: Layout, map: &Mapper, prev: Point, dir: &Block) -> Res<Self> {
        let d = Desc::decode(dir, l)?;
        d.follows(prev)?;
        let h = if d.headers == 0 {
            dir[..CRC].to_vec()
        } else {
            let mut h = Vec::with_capacity(d.headers * B);
            for i in 0..d.headers {
                h.extend_from_slice(&io.read(l.payload(plus(d.start, i as u64)?)?)?);
            }
            if crc32c(&h) != d.header_crc {
                return Err(Error::Corrupt);
            }
            verify_common(l, &h, HEADER_MAGIC)?;
            zeros(&h, 104, 108)?;
            zeros(&h, 112, BASE)?;
            if Desc::from_fields(&h, d.header_crc, d.fingerprint)? != d {
                return Err(Error::Corrupt);
            }
            h
        };
        let mut records = Vec::with_capacity(d.members);
        let mut used = BTreeSet::new();
        let mut item = BASE + d.members * MEMBER_BYTES;
        let mut cursor = plus(d.start, d.headers as u64)?;
        let mut found = 0usize;
        for i in 0..d.members {
            let p = BASE + i * MEMBER_BYTES;
            let owner = u64_at(&h, p)?;
            let generation = u64_at(&h, p + 8)?;
            let off = u64_at(&h, p + 16)?;
            let len = u64_at(&h, p + 24)?;
            let n = u32_at(&h, p + 32)? as usize;
            zeros(&h, p + 36, p + 40)?;
            if !(1..=PER_MEMBER).contains(&n)
                || rounded(off, len).map_err(|_| Error::Corrupt)?.1 != n
            {
                return Err(Error::Corrupt);
            }
            found = found.checked_add(n).ok_or(Error::Overflow)?;
            if found > d.data {
                return Err(Error::Corrupt);
            }
            let targets = map
                .plan(owner, generation, off, len)
                .map_err(|_| Error::Corrupt)?;
            let mut data = Vec::with_capacity(n);
            for &target in targets {
                if u64_at(&h, item)? != target || !used.insert(target) {
                    return Err(Error::Corrupt);
                }
                zeros(&h, item + 12, item + 16)?;
                if cursor >= d.end()? {
                    return Err(Error::Corrupt);
                }
                let b = io.read(l.payload(cursor)?)?;
                if crc32c(&b) != u32_at(&h, item + 8)? {
                    return Err(Error::Corrupt);
                }
                data.push(b);
                cursor = plus(cursor, 1)?;
                item += ITEM_BYTES;
            }
            records.push(Rec {
                owner,
                generation,
                off,
                len,
                targets: targets.to_vec(),
                data,
            });
        }
        if found != d.data || cursor != d.end()? {
            return Err(Error::Corrupt);
        }
        zeros(&h, item, h.len())?;
        Ok(Self { desc: d, records })
    }
    fn writes<'a>(&'a self, l: Layout, h: &'a [u8], dir: &'a Block) -> Res<Vec<(u64, &'a Block)>> {
        let mut cursor = self.desc.start;
        let mut v = Vec::with_capacity(self.desc.total + 1);
        for b in h.chunks_exact(B) {
            let b: &Block = b.try_into().map_err(|_| Error::Corrupt)?;
            v.push((l.payload(cursor)?, b));
            cursor = plus(cursor, 1)?;
        }
        for r in &self.records {
            for b in &r.data {
                v.push((l.payload(cursor)?, b));
                cursor = plus(cursor, 1)?;
            }
        }
        if cursor != self.desc.end()? || v.len() != self.desc.total {
            return Err(Error::Corrupt);
        }
        v.push((l.directory(self.desc.epoch)?, dir));
        Ok(v)
    }
}
#[derive(Debug)]
pub struct Snapshot {
    tail: Point,
    epochs: Vec<Epoch>,
}
pub struct Applied(Snapshot);
pub struct State {
    layout: Layout,
    map: Mapper,
    witness: Witness,
    slot: usize,
    pending: VecDeque<Epoch>,
    failed: bool,
    inflight: u8,
}
impl State {
    fn empty(l: Layout, map: Mapper, witness: Witness, slot: usize) -> Self {
        Self {
            layout: l,
            map,
            witness,
            slot,
            pending: VecDeque::new(),
            failed: false,
            inflight: 0,
        }
    }
    pub fn format(io: &mut impl Io, l: Layout, map: Mapper) -> Res<Self> {
        l.validate()?;
        if map.layout != l {
            return Err(Error::Invalid);
        }
        for i in 0..LOG_BLOCKS {
            if io.read(plus(l.base, i as u64)?)?.iter().any(|&v| v != 0) {
                return Err(Error::Corrupt);
            }
        }
        for i in 0..2 {
            let w = Witness {
                generation: i as u64 + 1,
                tail: ZERO,
                head: ZERO,
            };
            io.write(l.tail(i)?, &w.encode(l)?)?;
            io.flush()?;
        }
        Ok(Self::empty(
            l,
            map,
            Witness {
                generation: 2,
                tail: ZERO,
                head: ZERO,
            },
            1,
        ))
    }
    pub fn open(io: &mut impl Io, l: Layout, map: Mapper) -> Res<Self> {
        l.validate()?;
        if map.layout != l {
            return Err(Error::Invalid);
        }
        let a = Witness::decode(&io.read(l.tail(0)?)?, l)?;
        let b = Witness::decode(&io.read(l.tail(1)?)?, l)?;
        if a.is_some_and(|w| (w.generation - 1) % 2 != 0)
            || b.is_some_and(|w| (w.generation - 1) % 2 != 1)
        {
            return Err(Error::Corrupt);
        }
        let (w, slot, older) = match (a, b) {
            (Some(a), Some(b)) if a.generation > b.generation => {
                a.follows(b)?;
                (a, 0, Some(b))
            }
            (Some(a), Some(b)) => {
                b.follows(a)?;
                (b, 1, Some(a))
            }
            (Some(a), None) => (a, 0, None),
            (None, Some(b)) => (b, 1, None),
            (None, None) => return Err(Error::Corrupt),
        };
        // A sole generation-one witness proves interrupted initialization,
        // never a completed format, and is not accepted for writable open.
        if w.generation == 1 {
            return Err(Error::Corrupt);
        }
        // A retired directory may have been legitimately reused by a
        // later prepared epoch. Never require old retired metadata, but
        // if a sealed exact-boundary descriptor remains, check its seal.
        if w.tail.epoch != 0 {
            let retired = io.read(l.directory(w.tail.epoch)?)?;
            if sealed(&retired)?
                && bytes(&retired, 0, 8)? == DESC_MAGIC
                && u64_at(&retired, 64)? == w.tail.epoch
                && Desc::decode(&retired, l)?.point()? != w.tail
            {
                return Err(Error::Corrupt);
            }
        }
        let mut s = Self::empty(l, map, w, slot);
        let mut prev = w.tail;
        let (count, _, _) = movement(w.tail, w.head, DIRECTORY as u64)?;
        for _ in 0..count {
            let epoch = plus(prev.epoch, 1)?;
            let dir = io.read(l.directory(epoch)?)?;
            let e = Epoch::load(io, l, &s.map, prev, &dir)?;
            prev = e.desc.point()?;
            if prev.payload > w.head.payload
                || prev.member > w.head.member
                || older.is_some_and(|o| o.head.epoch == prev.epoch && o.head != prev)
            {
                return Err(Error::Corrupt);
            }
            s.pending.push_back(e);
        }
        if prev != w.head {
            return Err(Error::Corrupt);
        }
        plus(w.generation, count)?;
        // Valid volatile head OR retired tail can be visible on warm reopen.
        // Freeze both before exposing pending data or allowing any reuse.
        io.flush()?;
        Ok(s)
    }
    fn active(&self) -> Res<()> {
        if self.failed {
            Err(Error::Latched)
        } else {
            Ok(())
        }
    }
    pub fn pending_epochs(&self) -> usize {
        self.pending.len()
    }
    pub fn pending_members(&self) -> usize {
        self.pending.iter().map(|e| e.desc.members).sum()
    }
    pub fn retired_member(&self) -> u64 {
        self.witness.tail.member
    }
    pub fn committed_member(&self) -> u64 {
        self.witness.head.member
    }
    pub fn payload_occupied(&self) -> usize {
        self.pending.iter().map(|e| e.desc.total).sum()
    }
    pub fn can_admit(&self, members: usize, data: usize) -> Res<bool> {
        self.active()?;
        let h = header_len(members, data)?;
        Ok(self.pending.len() < DIRECTORY
            && self
                .payload_occupied()
                .checked_add(h + data)
                .ok_or(Error::Overflow)?
                <= POOL)
    }
    fn next_witness(&self, head: Point, tail: Point) -> Res<(Witness, usize, Block)> {
        let w = Witness {
            generation: plus(self.witness.generation, 1)?,
            head,
            tail,
        };
        w.follows(self.witness)?;
        let (slot, b) = (1 - self.slot, w.encode(self.layout)?);
        Ok((w, slot, b))
    }
    fn prepare_append(&self, requests: &[Request]) -> Res<(Epoch, Vec<u8>, Block)> {
        self.active()?;
        let mut e = Epoch::from_requests(&self.map, self.witness.head, requests)?;
        if !self.can_admit(e.desc.members, e.desc.data)? {
            return Err(Error::Full);
        }
        let (h, d) = e.prepare(self.layout)?;
        let p = e.desc.point()?;
        // A commit itself uses a generation, reserve another for every
        // pending epoch's worst-case later one-by-one retirement.
        plus(
            plus(self.witness.generation, 1)?,
            self.pending.len() as u64 + 1,
        )?;
        plus(p.epoch, DIRECTORY as u64)?;
        plus(p.member, (DIRECTORY * MEMBERS) as u64)?;
        plus(p.payload, POOL as u64)?;
        Ok((e, h, d))
    }
    pub fn append(&mut self, io: &mut impl Io, requests: &[Request]) -> Res<u64> {
        let (e, h, d) = self.prepare_append(requests)?;
        let (w, slot, header) = self.next_witness(e.desc.point()?, self.witness.tail)?;
        let writes = e.writes(self.layout, &h, &d)?;
        let result = io
            .write_payloads(&writes)
            .and_then(|_| io.flush())
            .and_then(|_| io.write(self.layout.tail(slot)?, &header))
            .and_then(|_| io.flush());
        if let Err(err) = result {
            self.failed = true;
            return Err(err);
        }
        self.witness = w;
        self.slot = slot;
        self.pending.push_back(e);
        Ok(w.head.member)
    }
    pub fn visible(&self, io: &mut impl Io, owner: u64, index: usize) -> Res<Block> {
        self.active()?;
        let p = self.map.physical(owner, index)?;
        for e in self.pending.iter().rev() {
            for r in e.records.iter().rev() {
                if let Some(i) = r.targets.iter().position(|&x| x == p) {
                    return r.data.get(i).copied().ok_or(Error::Corrupt);
                }
            }
        }
        io.read(p)
    }
    pub fn capture(&mut self, n: usize) -> Res<Snapshot> {
        self.active()?;
        if self.inflight != 0 || n == 0 || n > self.pending.len() {
            return Err(Error::Invalid);
        }
        self.inflight = 1;
        Ok(Snapshot {
            tail: self.witness.tail,
            epochs: self.pending.iter().take(n).cloned().collect(),
        })
    }
    fn same_prefix(&self, s: &Snapshot, phase: u8) -> Res<()> {
        if self.inflight != phase
            || s.tail != self.witness.tail
            || s.epochs.is_empty()
            || s.epochs.len() > self.pending.len()
            || !self.pending.iter().zip(&s.epochs).all(|(a, b)| a == b)
        {
            return Err(Error::Corrupt);
        }
        Ok(())
    }
    fn latest_home<'a>(&self, s: &'a Snapshot) -> Res<BTreeMap<u64, &'a Block>> {
        let mut v = BTreeMap::new();
        for e in &s.epochs {
            for r in &e.records {
                for (&p, b) in r.targets.iter().zip(&r.data) {
                    self.layout.home(p)?;
                    v.insert(p, b);
                }
            }
        }
        Ok(v)
    }
    pub fn apply(&mut self, io: &mut impl Io, s: Snapshot) -> Res<Applied> {
        self.active()?;
        let validated = self.same_prefix(&s, 1).and_then(|_| self.latest_home(&s));
        let home = match validated {
            Ok(h) => h,
            Err(e) => {
                self.failed = true;
                return Err(e);
            }
        };
        let result = (|| {
            for (p, b) in home {
                io.write(p, b)?;
            }
            io.flush()
        })();
        if let Err(e) = result {
            self.failed = true;
            return Err(e);
        }
        self.inflight = 2;
        Ok(Applied(s))
    }
    pub fn retire(&mut self, io: &mut impl Io, a: Applied) -> Res<()> {
        self.active()?;
        let s = a.0;
        let tail = match self
            .same_prefix(&s, 2)
            .and_then(|_| s.epochs.last().ok_or(Error::Corrupt)?.desc.point())
        {
            Ok(t) => t,
            Err(e) => {
                self.failed = true;
                return Err(e);
            }
        };
        // Appends may have changed current head AND alternate slot since
        // capture. Publish current head with exactly the captured tail.
        let (w, slot, b) = match self.next_witness(self.witness.head, tail) {
            Ok(v) => v,
            Err(e) => {
                self.failed = true;
                return Err(e);
            }
        };
        if let Err(e) = io
            .write(self.layout.tail(slot)?, &b)
            .and_then(|_| io.flush())
        {
            self.failed = true;
            return Err(e);
        }
        self.witness = w;
        self.slot = slot;
        for _ in s.epochs {
            self.pending.pop_front().ok_or(Error::Corrupt)?;
        }
        self.inflight = 0;
        Ok(())
    }
    pub fn fused_checkpoint_append(
        &mut self,
        io: &mut impl Io,
        s: Snapshot,
        requests: &[Request],
    ) -> Res<u64> {
        self.active()?;
        if let Err(e) = self.same_prefix(&s, 1) {
            self.failed = true;
            return Err(e);
        }
        let prepared = (|| {
            let (e, h, d) = self.prepare_append(requests)?;
            let (w, slot, b) = self.next_witness(
                e.desc.point()?,
                s.epochs.last().ok_or(Error::Corrupt)?.desc.point()?,
            )?;
            Ok((e, h, d, w, slot, b))
        })();
        let (e, h, d, w, slot, b) = match prepared {
            Ok(v) => v,
            Err(e) => {
                self.inflight = 0;
                if e == Error::Corrupt {
                    self.failed = true;
                }
                return Err(e);
            }
        };
        let validated = self
            .latest_home(&s)
            .and_then(|home| Ok((home, e.writes(self.layout, &h, &d)?)));
        let (home, writes) = match validated {
            Ok(v) => v,
            Err(e) => {
                self.failed = true;
                return Err(e);
            }
        };
        // Old HOME + new prepared descriptor/full data complete, then FF1;
        // one witness publishes BOTH head and tail, then FF2. Until FF2
        // protected old live range is never reused, including on errors.
        let result = (|| {
            for (p, v) in home {
                io.write(p, v)?;
            }
            io.write_payloads(&writes)?;
            io.flush()?;
            io.write(self.layout.tail(slot)?, &b)?;
            io.flush()
        })();
        if let Err(e) = result {
            self.failed = true;
            return Err(e);
        }
        self.witness = w;
        self.slot = slot;
        for _ in s.epochs {
            self.pending.pop_front().ok_or(Error::Corrupt)?;
        }
        self.pending.push_back(e);
        self.inflight = 0;
        Ok(w.head.member)
    }
    pub fn checkpoint(&mut self, io: &mut impl Io, n: usize) -> Res<()> {
        let s = self.capture(n)?;
        let a = self.apply(io, s)?;
        self.retire(io, a)
    }
    pub fn drain(&mut self, io: &mut impl Io) -> Res<()> {
        self.active()?;
        if self.inflight != 0 {
            return Err(Error::Invalid);
        }
        if self.pending.is_empty() {
            Ok(())
        } else {
            self.checkpoint(io, self.pending.len())
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    use std::println;
    #[derive(Clone, Copy, Debug)]
    enum Cut {
        Before,
        Volatile,
        Durable,
        Torn,
    }
    #[derive(Clone)]
    struct Sim {
        live: BTreeMap<u64, Block>,
        stable: BTreeMap<u64, Block>,
        step: usize,
        writes: usize,
        flushes: usize,
        fail: Option<(usize, Cut)>,
        read_fail: Option<u64>,
        eager: bool,
        reverse: bool,
    }
    impl Sim {
        fn new() -> Self {
            Self {
                live: BTreeMap::new(),
                stable: BTreeMap::new(),
                step: 0,
                writes: 0,
                flushes: 0,
                fail: None,
                read_fail: None,
                eager: false,
                reverse: false,
            }
        }
        fn cut(&mut self) -> Option<Cut> {
            self.step += 1;
            self.fail.and_then(|(i, c)| (i == self.step).then_some(c))
        }
        fn raw(&self, p: u64) -> Block {
            self.stable.get(&p).copied().unwrap_or([0; B])
        }
        fn warm(&self, p: u64) -> Block {
            self.live.get(&p).copied().unwrap_or([0; B])
        }
        fn reset(&mut self) {
            self.step = 0;
            self.writes = 0;
            self.flushes = 0;
            self.fail = None;
            self.read_fail = None;
        }
        fn arm(&mut self, i: usize, c: Cut) {
            self.reset();
            self.fail = Some((i, c));
        }
        fn crash(mut self) -> Self {
            self.live = self.stable.clone();
            self.reset();
            self
        }
        fn torn(&mut self, p: u64, b: &Block) {
            let mut old = self.raw(p);
            old[..B / 2].copy_from_slice(&b[..B / 2]);
            self.stable.insert(p, old);
        }
    }
    impl Io for Sim {
        fn read(&mut self, p: u64) -> Res<Block> {
            if self.read_fail == Some(p) {
                Err(Error::Io)
            } else {
                Ok(self.warm(p))
            }
        }
        fn write(&mut self, p: u64, b: &Block) -> Res<()> {
            self.writes += 1;
            match self.cut() {
                Some(Cut::Before) => Err(Error::Io),
                Some(Cut::Volatile) => {
                    self.live.insert(p, *b);
                    Err(Error::Io)
                }
                Some(Cut::Durable) => {
                    self.live.insert(p, *b);
                    self.stable.insert(p, *b);
                    Err(Error::Io)
                }
                Some(Cut::Torn) => {
                    self.live.insert(p, *b);
                    self.torn(p, b);
                    Err(Error::Io)
                }
                None => {
                    self.live.insert(p, *b);
                    if self.eager {
                        self.stable.insert(p, *b);
                    }
                    Ok(())
                }
            }
        }
        fn flush(&mut self) -> Res<()> {
            self.flushes += 1;
            match self.cut() {
                Some(Cut::Before | Cut::Volatile) => Err(Error::Io),
                Some(Cut::Durable) => {
                    self.stable = self.live.clone();
                    Err(Error::Io)
                }
                Some(Cut::Torn) => {
                    let diff: Vec<_> = self
                        .live
                        .iter()
                        .filter(|(p, b)| self.stable.get(p) != Some(*b))
                        .map(|(&p, b)| (p, *b))
                        .take(3)
                        .collect();
                    for (i, (p, b)) in diff.into_iter().enumerate() {
                        if i == 0 {
                            self.torn(p, &b);
                        } else {
                            self.stable.insert(p, b);
                        }
                    }
                    Err(Error::Io)
                }
                None => {
                    self.stable = self.live.clone();
                    Ok(())
                }
            }
        }
        fn write_payloads(&mut self, blocks: &[(u64, &Block)]) -> Res<()> {
            let mut r = Ok(());
            for i in 0..blocks.len() {
                let j = if self.reverse {
                    blocks.len() - 1 - i
                } else {
                    i
                };
                let (p, b) = blocks[j];
                if let Err(e) = self.write(p, b) {
                    r = Err(e);
                }
            }
            r
        }
    }
    type Oracle = BTreeMap<u64, Block>;
    fn block(i: usize, k: usize, step: usize) -> Block {
        let mut b = [0; B];
        for (j, v) in b.iter_mut().enumerate() {
            *v = ((i * 19 + k * 27 + step * 13 + j * 17) % 251 + 1) as u8;
        }
        b
    }
    fn fixture() -> (Layout, Mapper, Sim, State, Oracle, u64) {
        let l = Layout::new(0x410, 4, 2048).unwrap();
        let home = l.base + LOG_BLOCKS as u64 + 32;
        let files: Vec<_> = (0..8)
            .map(|i| FileMap {
                owner: i as u64 + 1,
                generation: i as u64 + 10,
                blocks: (0..32)
                    .map(|k| home + (((i * 32 + k) * 17) % 257) as u64)
                    .collect(),
            })
            .collect();
        let map = Mapper::new(l, files.clone()).unwrap();
        let mut io = Sim::new();
        let mut old = Oracle::new();
        for (i, f) in files.iter().enumerate() {
            for (k, &p) in f.blocks.iter().enumerate() {
                let b = block(i, k, 0);
                io.live.insert(p, b);
                io.stable.insert(p, b);
                old.insert(p, b);
            }
        }
        let guard = home + 300;
        io.live.insert(guard, [0xbd; B]);
        io.stable.insert(guard, [0xbd; B]);
        let s = State::format(&mut io, l, map.clone()).unwrap();
        io.reset();
        (l, map, io, s, old, guard)
    }
    fn group(n: usize, count: usize, step: usize) -> Vec<Request> {
        (0..n)
            .map(|i| Request {
                owner: i as u64 + 1,
                generation: i as u64 + 10,
                off: 0,
                len: (count * B) as u64,
                data: (0..count).map(|k| block(i, k, step)).collect(),
            })
            .collect()
    }
    fn want(map: &Mapper, old: &Oracle, qs: &[Request]) -> Oracle {
        let mut o = old.clone();
        for q in qs {
            for (&p, b) in map
                .plan(q.owner, q.generation, q.off, q.len)
                .unwrap()
                .iter()
                .zip(&q.data)
            {
                o.insert(p, *b);
            }
        }
        o
    }
    fn raw(io: &Sim, w: &Oracle, guard: u64) {
        assert_eq!(io.raw(guard), [0xbd; B]);
        for (&p, b) in w {
            assert_eq!(io.raw(p), *b, "home {p}");
        }
    }
    fn visible(s: &State, io: &mut Sim, map: &Mapper, w: &Oracle) {
        for f in &map.files {
            for (i, p) in f.blocks.iter().enumerate() {
                assert_eq!(s.visible(io, f.owner, i).unwrap(), w[p]);
            }
        }
    }
    fn settle(l: Layout, map: &Mapper, mut io: Sim, w: &Oracle, g: u64) {
        let mut s = State::open(&mut io, l, map.clone()).unwrap();
        visible(&s, &mut io, map, w);
        s.drain(&mut io).unwrap();
        raw(&io, w, g);
        assert_eq!(s.pending_epochs(), 0);
    }
    const CUTS: [Cut; 4] = [Cut::Before, Cut::Volatile, Cut::Durable, Cut::Torn];

    #[test]
    fn exact_geometry_inline_external_threshold_and_maximum() {
        assert_eq!(LOG_BLOCKS, 274);
        assert_eq!(
            (
                header_len(8, 227),
                header_len(8, 228),
                header_len(8, 229),
                header_len(8, 256)
            ),
            (Ok(0), Ok(1), Ok(2), Ok(2))
        );
        assert_eq!(header_len(1, 33), Err(Error::Invalid));
        for (total, headers) in [(227, 0), (228, 1), (229, 2), (256, 2)] {
            let (l, map, mut io, mut s, old, g) = fixture();
            let mut q = group(8, 32, 1);
            let n = total - 224;
            q[7].data.truncate(n);
            q[7].len = (n * B) as u64;
            let new = want(&map, &old, &q);
            assert_eq!(s.append(&mut io, &q), Ok(8));
            assert_eq!(s.payload_occupied(), total + headers);
            assert_eq!((io.writes, io.flushes), (total + headers + 2, 2));
            let d = Desc::decode(&io.raw(l.directory(1).unwrap()), l).unwrap();
            assert_eq!(
                (d.data, d.headers, d.fingerprint),
                (total, headers, s.witness.head.seal)
            );
            raw(&io, &old, g);
            visible(&s, &mut io, &map, &new);
            if total == 256 {
                assert!(!s.can_admit(1, 1).unwrap());
            }
            settle(l, &map, io.crash(), &new, g);
        }
    }
    #[test]
    fn append_all_ordered_eager_torn_cuts_after_wrap() {
        let (l, map, mut io, mut s, old, g) = fixture();
        let mut q = group(8, 32, 1);
        q[7].data.truncate(30);
        q[7].len = (30 * B) as u64;
        let prior = want(&map, &old, &q);
        s.append(&mut io, &q).unwrap();
        s.drain(&mut io).unwrap();
        assert_eq!(s.witness.tail.payload, 256);
        let base = io.crash();
        let next = group(8, 1, 2);
        let new = want(&map, &prior, &next);
        let mut cuts = 0;
        let mut whole = 0;
        for eager in [false, true] {
            for reverse in [false, true] {
                let mut c = base.clone();
                let mut z = State::open(&mut c, l, map.clone()).unwrap();
                c.reset();
                c.eager = eager;
                c.reverse = reverse;
                z.append(&mut c, &next).unwrap();
                assert_eq!(c.step, 12);
                assert_eq!(z.witness.head.payload, 264);
                for i in 1..=c.step {
                    for cut in CUTS {
                        cuts += 1;
                        let mut t = base.clone();
                        let mut z = State::open(&mut t, l, map.clone()).unwrap();
                        t.eager = eager;
                        t.reverse = reverse;
                        t.arm(i, cut);
                        assert_eq!(z.append(&mut t, &next), Err(Error::Io));
                        assert_eq!(z.pending_epochs(), 0);
                        let mut t = t.crash();
                        let r = State::open(&mut t, l, map.clone()).unwrap();
                        let e = match r.pending_members() {
                            0 => &prior,
                            8 => {
                                whole += 1;
                                &new
                            }
                            x => panic!("partial epoch {x}"),
                        };
                        settle(l, &map, t, e, g);
                    }
                }
            }
        }
        assert!(whole > 0);
        println!("combined ordered/reverse/eager/torn wrapped append cuts={cuts}, complete unacked={whole}");
    }
    #[test]
    fn directory_capacity_and_stale_prepared_reuse() {
        let (l, map, mut io, mut s, mut old, g) = fixture();
        for i in 0..DIRECTORY {
            let q = group(1, 1, i + 1);
            old = want(&map, &old, &q);
            s.append(&mut io, &q).unwrap();
        }
        assert_eq!((s.pending_epochs(), s.payload_occupied()), (14, 14));
        let step = io.step;
        assert_eq!(s.append(&mut io, &group(1, 1, 90)), Err(Error::Full));
        assert_eq!(io.step, step);
        s.drain(&mut io).unwrap();
        assert_eq!(s.witness.tail.epoch, 14);
        let base = io.crash();
        let q = group(1, 1, 91);
        let new = want(&map, &old, &q);
        let mut cuts = 0;
        for i in 1..=5 {
            for cut in CUTS {
                cuts += 1;
                let mut t = base.clone();
                let mut z = State::open(&mut t, l, map.clone()).unwrap();
                t.arm(i, cut);
                assert_eq!(z.append(&mut t, &q), Err(Error::Io));
                let mut t = t.crash();
                let z = State::open(&mut t, l, map.clone()).unwrap();
                settle(
                    l,
                    &map,
                    t,
                    if z.pending_epochs() == 0 { &old } else { &new },
                    g,
                );
            }
        }
        println!("combined directory wrap cuts={cuts}");
    }
    #[test]
    fn valid_head_missing_or_corrupt_descriptor_payload_is_fail_closed() {
        let (l, map, mut io, mut s, old, g) = fixture();
        let q = group(8, 1, 1);
        s.append(&mut io, &q).unwrap();
        let base = io.crash();
        let p = l.directory(1).unwrap();
        for mode in 0..6 {
            let mut t = base.clone();
            let mut d = t.raw(p);
            match mode {
                0 => d.fill(0),
                1 => d[BASE] ^= 1,
                2 => {
                    d[BASE] ^= 1;
                    seal(&mut d).unwrap();
                }
                3 => {
                    p32(&mut d, 108, 0xdead).unwrap();
                    seal(&mut d).unwrap();
                }
                4 => {
                    p32(&mut d, 96, 1).unwrap();
                    seal(&mut d).unwrap();
                }
                5 => {
                    d[CRC - 1] = 1;
                    seal(&mut d).unwrap();
                }
                _ => unreachable!(),
            }
            t.stable.insert(p, d);
            t.live.insert(p, d);
            assert!(matches!(
                State::open(&mut t, l, map.clone()),
                Err(Error::Corrupt)
            ));
            assert_eq!((t.writes, t.flushes), (0, 0));
            raw(&t, &old, g);
        }
        let mut t = base.clone();
        let p0 = l.payload(0).unwrap();
        let mut d = t.raw(p0);
        d[123] ^= 1;
        t.stable.insert(p0, d);
        t.live.insert(p0, d);
        assert!(matches!(
            State::open(&mut t, l, map.clone()),
            Err(Error::Corrupt)
        ));
        assert_eq!((t.writes, t.flushes), (0, 0));
        let mut t = base.clone();
        t.read_fail = Some(p);
        assert!(matches!(
            State::open(&mut t, l, map.clone()),
            Err(Error::Io)
        ));
        assert_eq!((t.writes, t.flushes), (0, 0));
        // Independent witness also protects an external full metadata header.
        let (l, map, mut io, mut s, _, _) = fixture();
        s.append(&mut io, &group(8, 32, 2)).unwrap();
        let mut t = io.crash();
        let p = l.payload(0).unwrap();
        let mut b = t.raw(p);
        b[200] ^= 1;
        t.live.insert(p, b);
        t.stable.insert(p, b);
        assert!(matches!(State::open(&mut t, l, map), Err(Error::Corrupt)));
        assert_eq!((t.writes, t.flushes), (0, 0));
    }
    #[test]
    fn complete_prepared_descriptor_beyond_authoritative_head_is_not_committed() {
        let (l, map, mut io, mut s, old, g) = fixture();
        let q = group(8, 1, 1);
        io.arm(11, Cut::Before);
        assert_eq!(s.append(&mut io, &q), Err(Error::Io));
        let mut t = io.crash();
        assert!(Desc::decode(&t.raw(l.directory(1).unwrap()), l).is_ok());
        let mut z = State::open(&mut t, l, map.clone()).unwrap();
        assert_eq!(z.pending_epochs(), 0);
        visible(&z, &mut t, &map, &old);
        let next = group(8, 1, 9);
        let new = want(&map, &old, &next);
        z.append(&mut t, &next).unwrap();
        settle(l, &map, t.crash(), &new, g);
    }
    #[test]
    fn selected_warm_head_and_empty_tail_stabilized_before_reuse() {
        let (l, map, mut io, mut s, old, g) = fixture();
        let q = group(8, 1, 1);
        let new = want(&map, &old, &q);
        io.arm(12, Cut::Before);
        assert_eq!(s.append(&mut io, &q), Err(Error::Io));
        let mut t = io.clone();
        t.arm(1, Cut::Before);
        assert!(matches!(
            State::open(&mut t, l, map.clone()),
            Err(Error::Io)
        ));
        assert_eq!((t.writes, t.flushes), (0, 1));
        raw(&t, &old, g);
        settle(l, &map, t.crash(), &old, g);
        io.reset();
        let z = State::open(&mut io, l, map.clone()).unwrap();
        assert_eq!((z.pending_members(), io.writes, io.flushes), (8, 0, 1));
        settle(l, &map, io.crash(), &new, g);
        let (l, map, mut io, mut s, old, g) = fixture();
        let q = group(8, 32, 2);
        let new = want(&map, &old, &q);
        s.append(&mut io, &q).unwrap();
        let snap = s.capture(1).unwrap();
        let a = s.apply(&mut io, snap).unwrap();
        io.arm(2, Cut::Before);
        assert_eq!(s.retire(&mut io, a), Err(Error::Io));
        let mut bad = io.clone();
        let p = l.payload(0).unwrap();
        bad.stable.insert(p, [0xab; B]);
        let mut bad = bad.crash();
        assert!(matches!(
            State::open(&mut bad, l, map.clone()),
            Err(Error::Corrupt)
        ));
        let mut failed = io.clone();
        failed.arm(1, Cut::Before);
        assert!(matches!(
            State::open(&mut failed, l, map.clone()),
            Err(Error::Io)
        ));
        assert_eq!((failed.writes, failed.flushes), (0, 1));
        settle(l, &map, failed.crash(), &new, g);
        io.reset();
        let mut z = State::open(&mut io, l, map.clone()).unwrap();
        assert_eq!(
            (
                z.pending_members(),
                z.retired_member(),
                io.writes,
                io.flushes
            ),
            (0, 8, 0, 1)
        );
        io.arm(1, Cut::Durable);
        assert_eq!(z.append(&mut io, &group(1, 1, 5)), Err(Error::Io));
        settle(l, &map, io.crash(), &new, g);
    }
    #[test]
    fn captured_prefix_retirement_uses_current_head_and_slot() {
        let (l, map, mut io, mut s, old, g) = fixture();
        let q1 = group(8, 1, 1);
        let q2 = group(8, 1, 2);
        s.append(&mut io, &q1).unwrap();
        let slot = s.slot;
        let snap = s.capture(1).unwrap();
        s.append(&mut io, &q2).unwrap();
        assert_ne!(s.slot, slot);
        let head = s.witness.head;
        let a = s.apply(&mut io, snap).unwrap();
        let prior = want(&map, &old, &q1);
        raw(&io, &prior, g);
        let latest = want(&map, &old, &q2);
        visible(&s, &mut io, &map, &latest);
        s.retire(&mut io, a).unwrap();
        assert_eq!(s.witness.head, head);
        assert_eq!((s.retired_member(), s.pending_members()), (8, 8));
        settle(l, &map, io.crash(), &latest, g);
    }
    #[test]
    fn fused_single_witness_all_ordinary_cuts_with_durable_suffix() {
        let (l, map, mut io, mut s, old, g) = fixture();
        let q1 = group(8, 1, 1);
        let q2 = group(8, 1, 2);
        let q3 = group(8, 1, 3);
        s.append(&mut io, &q1).unwrap();
        s.append(&mut io, &q2).unwrap();
        let earlier = want(&map, &old, &q2);
        let latest = want(&map, &old, &q3);
        let base = io.crash();
        let mut cuts = 0;
        let mut oldchosen = 0;
        let mut newchosen = 0;
        for eager in [false, true] {
            for reverse in [false, true] {
                let mut c = base.clone();
                let mut z = State::open(&mut c, l, map.clone()).unwrap();
                let snap = z.capture(1).unwrap();
                c.reset();
                c.eager = eager;
                c.reverse = reverse;
                z.fused_checkpoint_append(&mut c, snap, &q3).unwrap();
                assert_eq!((c.step, c.writes, c.flushes), (20, 18, 2));
                assert_eq!(
                    (
                        z.retired_member(),
                        z.committed_member(),
                        z.pending_members()
                    ),
                    (8, 24, 16)
                );
                for i in 1..=c.step {
                    for cut in CUTS {
                        cuts += 1;
                        let mut t = base.clone();
                        let mut z = State::open(&mut t, l, map.clone()).unwrap();
                        let snap = z.capture(1).unwrap();
                        t.eager = eager;
                        t.reverse = reverse;
                        t.arm(i, cut);
                        assert_eq!(z.fused_checkpoint_append(&mut t, snap, &q3), Err(Error::Io));
                        let mut t = t.crash();
                        let z = State::open(&mut t, l, map.clone()).unwrap();
                        let wanted = match (z.retired_member(), z.committed_member()) {
                            (0, 16) => {
                                oldchosen += 1;
                                &earlier
                            }
                            (8, 24) => {
                                newchosen += 1;
                                &latest
                            }
                            x => panic!("partial combined frontier {x:?}"),
                        };
                        settle(l, &map, t, wanted, g);
                    }
                }
            }
        }
        assert!(oldchosen > 0 && newchosen > 0);
        println!("combined fused cuts={cuts}, old={oldchosen}, new={newchosen}; one witness vs independently persisted two publications");
        let mut t = base.clone();
        let mut z = State::open(&mut t, l, map.clone()).unwrap();
        let snap = z.capture(1).unwrap();
        t.arm(20, Cut::Before);
        assert_eq!(z.fused_checkpoint_append(&mut t, snap, &q3), Err(Error::Io));
        let mut fail = t.clone();
        fail.arm(1, Cut::Before);
        assert!(matches!(
            State::open(&mut fail, l, map.clone()),
            Err(Error::Io)
        ));
        assert_eq!((fail.writes, fail.flushes), (0, 1));
        settle(l, &map, fail.crash(), &earlier, g);
        t.reset();
        let z = State::open(&mut t, l, map.clone()).unwrap();
        assert_eq!((z.retired_member(), z.committed_member()), (8, 24));
        settle(l, &map, t.crash(), &latest, g);
    }
    #[test]
    fn fused_full_old_capacity_preflight_never_writes_home_or_descriptor() {
        let (l, map, mut io, mut s, old, g) = fixture();
        let q = group(8, 32, 1);
        let new = want(&map, &old, &q);
        s.append(&mut io, &q).unwrap();
        let snap = s.capture(1).unwrap();
        io.reset();
        assert_eq!(
            s.fused_checkpoint_append(&mut io, snap, &group(1, 1, 2)),
            Err(Error::Full)
        );
        assert_eq!((io.writes, io.flushes), (0, 0));
        raw(&io, &old, g);
        s.drain(&mut io).unwrap();
        settle(l, &map, io.crash(), &new, g);
    }
    #[test]
    fn exact_partial_edges_and_rounded_alias_refusal() {
        let (l, map, mut io, mut s, old, g) = fixture();
        let q = group(1, 1, 1);
        s.append(&mut io, &q).unwrap();
        let mut a = s.visible(&mut io, 1, 0).unwrap();
        let mut b = s.visible(&mut io, 2, 0).unwrap();
        a[101..130].fill(0xae);
        b[B - 59..B - 1].fill(0xd1);
        let qs = [
            Request {
                owner: 1,
                generation: 10,
                off: 101,
                len: 29,
                data: vec![a],
            },
            Request {
                owner: 2,
                generation: 11,
                off: (B - 59) as u64,
                len: 58,
                data: vec![b],
            },
        ];
        let expected = want(&map, &want(&map, &old, &q), &qs);
        s.append(&mut io, &qs).unwrap();
        raw(&io, &old, g);
        visible(&s, &mut io, &map, &expected);
        let step = io.step;
        let dup = [
            qs[0].clone(),
            Request {
                off: 200,
                len: 1,
                ..qs[0].clone()
            },
        ];
        assert_eq!(s.append(&mut io, &dup), Err(Error::Invalid));
        assert_eq!(io.step, step);
        settle(l, &map, io.crash(), &expected, g);
    }
    #[test]
    fn repeat_recovery_cuts_keep_acknowledged_full_prefix() {
        let (l, map, mut io, mut s, old, g) = fixture();
        for i in 1..=3 {
            s.append(&mut io, &group(8, 1, i)).unwrap();
        }
        let expected = want(&map, &old, &group(8, 1, 3));
        let base = io.crash();
        let mut c = base.clone();
        let mut z = State::open(&mut c, l, map.clone()).unwrap();
        z.drain(&mut c).unwrap();
        let operations = c.step;
        assert_eq!(operations, 12);
        let mut cuts = 0;
        for i in 1..=operations {
            for cut in CUTS {
                let mut t = base.clone();
                t.arm(i, cut);
                assert_eq!(
                    State::open(&mut t, l, map.clone()).and_then(|mut s| s.drain(&mut t)),
                    Err(Error::Io)
                );
                let first = t.crash();
                let mut ctrl = first.clone();
                let mut r = State::open(&mut ctrl, l, map.clone()).unwrap();
                r.drain(&mut ctrl).unwrap();
                for j in 1..=ctrl.step {
                    for again in CUTS {
                        cuts += 1;
                        let mut t = first.clone();
                        t.arm(j, again);
                        assert_eq!(
                            State::open(&mut t, l, map.clone()).and_then(|mut s| s.drain(&mut t)),
                            Err(Error::Io)
                        );
                        settle(l, &map, t.crash(), &expected, g);
                    }
                }
            }
        }
        println!("combined recovery recuts={cuts}");
    }
    #[test]
    fn generation_reserve_and_format_discrimination() {
        let (l, map, mut io, _, _, _) = fixture();
        let p = Point {
            epoch: 1,
            member: 1,
            payload: 1,
            seal: 0xdead,
        };
        let a = Witness {
            generation: u64::MAX - 4,
            tail: ZERO,
            head: p,
        };
        let b = Witness {
            generation: u64::MAX - 3,
            tail: p,
            head: p,
        };
        for (slot, w) in [(0, a), (1, b)] {
            let x = w.encode(l).unwrap();
            let p = l.tail(slot).unwrap();
            io.live.insert(p, x);
            io.stable.insert(p, x);
        }
        let mut s = State::open(&mut io, l, map.clone()).unwrap();
        assert_eq!(s.append(&mut io, &group(1, 1, 2)), Ok(2));
        s.drain(&mut io).unwrap();
        assert_eq!(s.witness.generation, u64::MAX - 1);
        let mut io = io.crash();
        let mut s = State::open(&mut io, l, map.clone()).unwrap();
        io.reset();
        assert_eq!(s.append(&mut io, &group(1, 1, 3)), Err(Error::Overflow));
        assert_eq!(io.step, 0);
        let (mut t, slot) = (io.crash(), s.slot);
        let p = l.tail(slot).unwrap();
        let mut b = t.raw(p);
        put(&mut b, 0, b"RNTFPT01").unwrap();
        p32(&mut b, 8, 1).unwrap();
        seal(&mut b).unwrap();
        t.live.insert(p, b);
        t.stable.insert(p, b);
        assert!(matches!(
            State::open(&mut t, l, map.clone()),
            Err(Error::Corrupt)
        ));
        assert!(matches!(State::format(&mut t, l, map), Err(Error::Corrupt)));
        assert_eq!((t.writes, t.flushes), (0, 0));
    }
    #[test]
    fn malformed_even_crc_valid_frontier_and_old_free_transition_rejected() {
        let (l, map, mut io, mut s, _, _) = fixture();
        s.append(&mut io, &group(8, 1, 1)).unwrap();
        let base = io.crash();
        let p = l.tail(s.slot).unwrap();
        for mode in 0..4 {
            let mut t = base.clone();
            let mut b = t.raw(p);
            match mode {
                0 => p64(&mut b, 64, s.witness.generation + 2).unwrap(),
                1 => p64(&mut b, 112, 7).unwrap(),
                2 => p64(&mut b, 120, 0).unwrap(),
                3 => p32(&mut b, 128, s.witness.head.seal ^ 1).unwrap(),
                _ => unreachable!(),
            }
            seal(&mut b).unwrap();
            t.live.insert(p, b);
            t.stable.insert(p, b);
            assert!(matches!(
                State::open(&mut t, l, map.clone()),
                Err(Error::Corrupt)
            ));
            assert_eq!((t.writes, t.flushes), (0, 0));
        }
        let p = Point {
            epoch: 1,
            member: 8,
            payload: 258,
            seal: 1,
        };
        let old = Witness {
            generation: 3,
            tail: ZERO,
            head: p,
        };
        let new = Witness {
            generation: 4,
            tail: p,
            head: Point {
                epoch: 2,
                member: 9,
                payload: 259,
                seal: 2,
            },
        };
        assert!(new.valid().is_ok());
        assert_eq!(new.follows(old), Err(Error::Corrupt));
    }
    #[test]
    fn crc_valid_intermediate_and_retired_boundary_witness_mismatch_fail_closed() {
        let (l, map, mut io, mut s, _, _) = fixture();
        for i in 1..=3 {
            s.append(&mut io, &group(8, 1, i)).unwrap();
        }
        let mut t = io.crash();
        let p = l.tail(1 - s.slot).unwrap();
        let mut b = t.raw(p);
        let old = Witness::decode(&b, l).unwrap().unwrap();
        assert_eq!(old.head.epoch, 2);
        p32(&mut b, 128, old.head.seal ^ 1).unwrap();
        seal(&mut b).unwrap();
        let wrong = Witness::decode(&b, l).unwrap().unwrap();
        assert!(s.witness.follows(wrong).is_ok());
        t.stable.insert(p, b);
        t.live.insert(p, b);
        assert!(matches!(
            State::open(&mut t, l, map.clone()),
            Err(Error::Corrupt)
        ));
        assert_eq!((t.writes, t.flushes), (0, 0));
        let (l, map, mut io, mut s, _, _) = fixture();
        s.append(&mut io, &group(1, 1, 1)).unwrap();
        s.drain(&mut io).unwrap();
        let mut t = io.crash();
        let p = l.directory(s.witness.tail.epoch).unwrap();
        let mut b = t.raw(p);
        let good = Desc::decode(&b, l).unwrap();
        p32(&mut b, 108, good.previous ^ 1).unwrap();
        seal(&mut b).unwrap();
        let wrong = Desc::decode(&b, l).unwrap();
        assert_eq!(wrong.epoch, s.witness.tail.epoch);
        assert_ne!(wrong.point().unwrap(), s.witness.tail);
        t.stable.insert(p, b);
        t.live.insert(p, b);
        assert!(matches!(State::open(&mut t, l, map), Err(Error::Corrupt)));
        assert_eq!((t.writes, t.flushes), (0, 0));
    }
    #[test]
    fn generation_and_interrupted_initialization_witness_bounds() {
        let (l, map, mut io, _, _, _) = fixture();
        let wrong = Witness {
            generation: 3,
            tail: ZERO,
            head: Point {
                epoch: 2,
                member: 2,
                payload: 2,
                seal: 1,
            },
        };
        assert_eq!(wrong.valid(), Err(Error::Corrupt));
        let wrong = Witness {
            generation: 5,
            tail: ZERO,
            head: ZERO,
        };
        assert_eq!(wrong.valid(), Err(Error::Corrupt));
        let p = l.tail(1).unwrap();
        io.stable.insert(p, [0; B]);
        io.live.insert(p, [0; B]);
        io.reset();
        assert!(matches!(State::open(&mut io, l, map), Err(Error::Corrupt)));
        assert_eq!((io.writes, io.flushes), (0, 0));
    }
    #[test]
    fn mismatched_snapshot_is_terminal_before_home_io() {
        let (l, map, mut io, mut s, _, _) = fixture();
        s.append(&mut io, &group(1, 1, 1)).unwrap();
        let mut wrong = s.capture(1).unwrap();
        wrong.tail.seal ^= 1;
        io.reset();
        assert!(matches!(s.apply(&mut io, wrong), Err(Error::Corrupt)));
        assert_eq!(s.append(&mut io, &group(1, 1, 2)), Err(Error::Latched));
        assert_eq!((io.writes, io.flushes), (0, 0));
        drop(map);
        let _ = l;
    }
    #[test]
    fn matched_model_block_flush_cost_no_hidden_drain() {
        for (count, expected, old_writes, old_flush) in
            [(1, (178, 36, 2), 178, 36), (4, (610, 36, 2), 643, 38)]
        {
            let (_l, map, mut io, mut s, mut want_data, g) = fixture();
            let mut drains = 0;
            let mut peak = 0;
            for i in 0..16 {
                let q = group(8, count, i + 1);
                want_data = want(&map, &want_data, &q);
                if !s.can_admit(8, 8 * count).unwrap() {
                    s.drain(&mut io).unwrap();
                    drains += 1;
                }
                s.append(&mut io, &q).unwrap();
                peak = peak.max(s.pending_epochs());
            }
            s.drain(&mut io).unwrap();
            drains += 1;
            raw(&io, &want_data, g);
            assert_eq!((io.writes, io.flushes, drains), expected);
            println!("16x8x{}KiB strict model same274 old packed writes/flush={old_writes}/{old_flush}, combined={}/{}, peak epochs={peak}, drains={drains}",count*4,io.writes,io.flushes);
        }
    }
}

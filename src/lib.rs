//! Same-capacity strict shadow-aware retirement with authoritative required
//! retained suffix witness. Independent pure in-memory model.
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
const TAIL_MAGIC: &[u8; 8] = b"RNTFST02";
const CERT_MAGIC: &[u8; 8] = b"RNTFSC02";
const HEADER_MAGIC: &[u8; 8] = b"RNTFSH02";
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
        if blocks.is_empty() || blocks.len() > POOL {
            return Err(Error::Invalid);
        }
        for (p, b) in blocks {
            self.write(*p, b)?;
        }
        Ok(())
    }
    /// Inactive old-prefix tail and sole new epoch cert are independent
    /// publications after the shared first durable barrier. No reuse here.
    fn write_publications(&mut self, blocks: &[(u64, &Block); 2]) -> Res<()> {
        if blocks[0].0 == blocks[1].0 {
            return Err(Error::Invalid);
        }
        self.write(blocks[0].0, blocks[0].1)?;
        self.write(blocks[1].0, blocks[1].1)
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
/// Required independently committed suffix of a shadow retirement. Every
/// certificate fingerprint, not just terminal, is authoritative here.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Required {
    epoch: u64,
    member: u64,
    payload: u64,
    count: usize,
    crcs: [u32; DIRECTORY],
}
const NO_REQUIRED: Required = Required {
    epoch: 0,
    member: 0,
    payload: 0,
    count: 0,
    crcs: [0; DIRECTORY],
};
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Tail {
    generation: u64,
    epoch: u64,
    member: u64,
    payload: u64,
    required: Required,
}
impl Tail {
    fn valid(self) -> Res<()> {
        if self.generation == 0
            || self.member < self.epoch
            || (self.epoch == 0
                && (self.member != 0 || self.payload != 0 || self.required != NO_REQUIRED))
            || self.payload < plus(self.member, self.epoch).map_err(|_| Error::Corrupt)?
        {
            return Err(Error::Corrupt);
        }
        if self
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
        let r = self.required;
        if r.count == 0 {
            if r != NO_REQUIRED {
                return Err(Error::Corrupt);
            }
        } else {
            let e = r.epoch.checked_sub(self.epoch).ok_or(Error::Corrupt)?;
            let m = r.member.checked_sub(self.member).ok_or(Error::Corrupt)?;
            let p = r.payload.checked_sub(self.payload).ok_or(Error::Corrupt)?;
            if r.count >= DIRECTORY
                || e != r.count as u64
                || m < e
                || m > e * MEMBERS as u64
                || p < m + e
                || p > POOL as u64
                || p > m * PER_MEMBER as u64 + 2 * e
                || r.crcs
                    .get(r.count..)
                    .ok_or(Error::Corrupt)?
                    .iter()
                    .any(|&v| v != 0)
            {
                return Err(Error::Corrupt);
            }
        }
        Ok(())
    }
    fn next_after(self, old: Self) -> Res<()> {
        self.valid()?;
        old.valid()?;
        if old.generation.checked_add(1) != Some(self.generation) {
            return Err(Error::Corrupt);
        }
        let e = self.epoch.checked_sub(old.epoch).ok_or(Error::Corrupt)?;
        let m = self.member.checked_sub(old.member).ok_or(Error::Corrupt)?;
        let p = self
            .payload
            .checked_sub(old.payload)
            .ok_or(Error::Corrupt)?;
        // A shadow witness describes only the PRE-existing old live range.
        // Both independently valid tail shapes can otherwise claim a
        // required suffix that could not have fit the prior protected pool.
        if self.required != NO_REQUIRED {
            let re = self
                .required
                .epoch
                .checked_sub(old.epoch)
                .ok_or(Error::Corrupt)?;
            let rm = self
                .required
                .member
                .checked_sub(old.member)
                .ok_or(Error::Corrupt)?;
            let rp = self
                .required
                .payload
                .checked_sub(old.payload)
                .ok_or(Error::Corrupt)?;
            if re == 0
                || re > DIRECTORY as u64
                || rm < re
                || rm > re * MEMBERS as u64
                || rp < rm + re
                || rp > POOL as u64
                || rp > rm * PER_MEMBER as u64 + 2 * re
            {
                return Err(Error::Corrupt);
            }
        }
        // A later tail can drop old required witnesses ONLY for epochs it
        // has itself retired. Any retained required overlap must agree.
        if old.required.epoch > self.epoch {
            let skipped = usize::try_from(e).map_err(|_| Error::Corrupt)?;
            let remain = old
                .required
                .count
                .checked_sub(skipped)
                .ok_or(Error::Corrupt)?;
            if self.required.epoch < old.required.epoch
                || self.required.count < remain
                || self.required.crcs.get(..remain).ok_or(Error::Corrupt)?
                    != old
                        .required
                        .crcs
                        .get(skipped..old.required.count)
                        .ok_or(Error::Corrupt)?
                || (self.required.epoch == old.required.epoch
                    && (self.required.member != old.required.member
                        || self.required.payload != old.required.payload))
            {
                return Err(Error::Corrupt);
            }
        }
        if e == 0 {
            if old.generation == 1
                && self.generation == 2
                && self.epoch == 0
                && m == 0
                && p == 0
                && old.required == NO_REQUIRED
                && self.required == NO_REQUIRED
            {
                return Ok(());
            }
            return Err(Error::Corrupt);
        }
        if e > DIRECTORY as u64
            || m < e
            || m > e * MEMBERS as u64
            || p < m + e
            || p > POOL as u64
            || p > m * PER_MEMBER as u64 + 2 * e
        {
            return Err(Error::Corrupt);
        }
        Ok(())
    }
    fn encode(self, l: Layout) -> Res<Block> {
        self.valid()?;
        let mut b = [0; B];
        common(l, &mut b, TAIL_MAGIC)?;
        p64(&mut b, 64, self.generation)?;
        p64(&mut b, 72, self.epoch)?;
        p64(&mut b, 80, self.member)?;
        p64(&mut b, 88, self.payload)?;
        p32(&mut b, 96, self.required.count as u32)?;
        p64(&mut b, 104, self.required.epoch)?;
        p64(&mut b, 112, self.required.member)?;
        p64(&mut b, 120, self.required.payload)?;
        for (i, &v) in self.required.crcs.iter().enumerate() {
            p32(&mut b, 128 + i * 4, v)?;
        }
        seal(&mut b)?;
        Ok(b)
    }
    fn decode(b: &Block, l: Layout) -> Res<Option<Self>> {
        if !sealed(b)? {
            return Ok(None);
        }
        verify_common(l, b, TAIL_MAGIC)?;
        zeros(b, 100, 104)?;
        zeros(b, 128 + DIRECTORY * 4, CRC)?;
        let mut crcs = [0u32; DIRECTORY];
        for (i, v) in crcs.iter_mut().enumerate() {
            *v = u32_at(b, 128 + i * 4)?;
        }
        let required = Required {
            epoch: u64_at(b, 104)?,
            member: u64_at(b, 112)?,
            payload: u64_at(b, 120)?,
            count: u32_at(b, 96)? as usize,
            crcs,
        };
        let t = Self {
            generation: u64_at(b, 64)?,
            epoch: u64_at(b, 72)?,
            member: u64_at(b, 80)?,
            payload: u64_at(b, 88)?,
            required,
        };
        t.valid()?;
        Ok(Some(t))
    }
}
fn header_len(m: usize, d: usize) -> Res<usize> {
    if !(1..=MEMBERS).contains(&m) || d < m || d > m * PER_MEMBER || d > DATA_MAX {
        return Err(Error::Invalid);
    }
    let n = BASE
        .checked_add(m.checked_mul(MEMBER_BYTES).ok_or(Error::Overflow)?)
        .and_then(|x| x.checked_add(d.checked_mul(ITEM_BYTES)?))
        .ok_or(Error::Overflow)?;
    let h = n.div_ceil(B);
    if !(1..=2).contains(&h) {
        return Err(Error::Invalid);
    }
    Ok(h)
}
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct Cert {
    epoch: u64,
    first: u64,
    start: u64,
    members: usize,
    data: usize,
    headers: usize,
    total: usize,
    header_crc: u32,
}
impl Cert {
    fn end(self) -> Res<u64> {
        plus(self.start, self.total as u64)
    }
    fn last(self) -> Res<u64> {
        if self.members == 0 {
            return Err(Error::Corrupt);
        }
        plus(self.first, self.members as u64 - 1)
    }
    fn valid(self) -> Res<()> {
        if self.epoch == 0
            || self.first == 0
            || header_len(self.members, self.data)? != self.headers
            || self.headers.checked_add(self.data) != Some(self.total)
            || self.total > POOL
        {
            return Err(Error::Corrupt);
        }
        self.end()?;
        self.last()?;
        Ok(())
    }
    fn fields(self, b: &mut [u8]) -> Res<()> {
        p64(b, 64, self.epoch)?;
        p64(b, 72, self.first)?;
        p64(b, 80, self.start)?;
        p32(b, 88, self.members as u32)?;
        p32(b, 92, self.data as u32)?;
        p32(b, 96, self.headers as u32)?;
        p32(b, 100, self.total as u32)
    }
    fn from_fields(b: &[u8], header_crc: u32) -> Res<Self> {
        let c = Self {
            epoch: u64_at(b, 64)?,
            first: u64_at(b, 72)?,
            start: u64_at(b, 80)?,
            members: u32_at(b, 88)? as usize,
            data: u32_at(b, 92)? as usize,
            headers: u32_at(b, 96)? as usize,
            total: u32_at(b, 100)? as usize,
            header_crc,
        };
        c.valid().map_err(|_| Error::Corrupt)?;
        Ok(c)
    }
    fn encode(self, l: Layout) -> Res<Block> {
        self.valid()?;
        let mut b = [0; B];
        common(l, &mut b, CERT_MAGIC)?;
        self.fields(&mut b)?;
        p32(&mut b, 104, self.header_crc)?;
        seal(&mut b)?;
        Ok(b)
    }
    fn decode(b: &Block, l: Layout) -> Res<Option<Self>> {
        if !sealed(b)? {
            return Ok(None);
        }
        verify_common(l, b, CERT_MAGIC)?;
        zeros(b, 108, CRC)?;
        Self::from_fields(b, u32_at(b, 104)?).map(Some)
    }
}
#[derive(Clone, Debug, PartialEq, Eq)]
struct Epoch {
    cert: Cert,
    records: Vec<Rec>,
}
impl Epoch {
    fn from_requests(
        map: &Mapper,
        epoch: u64,
        first: u64,
        start: u64,
        requests: &[Request],
    ) -> Res<Self> {
        if !(1..=MEMBERS).contains(&requests.len()) {
            return Err(Error::Invalid);
        }
        let mut records = Vec::with_capacity(requests.len());
        let mut used = BTreeSet::new();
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
        let cert = Cert {
            epoch,
            first,
            start,
            members: records.len(),
            data,
            headers,
            total: headers + data,
            header_crc: 0,
        };
        cert.valid()?;
        Ok(Self { cert, records })
    }
    fn encode_header(&self, l: Layout) -> Res<Vec<u8>> {
        let c = self.cert;
        c.valid()?;
        let mut out = vec![0; c.headers * B];
        common(l, &mut out, HEADER_MAGIC)?;
        c.fields(&mut out)?;
        let mut item = BASE + c.members * MEMBER_BYTES;
        let mut seen = 0;
        if self.records.len() != c.members {
            return Err(Error::Invalid);
        }
        for (i, r) in self.records.iter().enumerate() {
            let p = BASE + i * MEMBER_BYTES;
            let n = r.targets.len();
            if !(1..=PER_MEMBER).contains(&n)
                || r.data.len() != n
                || rounded(r.off, r.len)?.1 != n
                || r.owner == 0
                || r.generation == 0
            {
                return Err(Error::Invalid);
            }
            p64(&mut out, p, r.owner)?;
            p64(&mut out, p + 8, r.generation)?;
            p64(&mut out, p + 16, r.off)?;
            p64(&mut out, p + 24, r.len)?;
            p32(&mut out, p + 32, n as u32)?;
            for (&target, block) in r.targets.iter().zip(&r.data) {
                p64(&mut out, item, target)?;
                p32(&mut out, item + 8, crc32c(block))?;
                item += ITEM_BYTES;
                seen += 1;
            }
        }
        if seen != c.data {
            return Err(Error::Invalid);
        }
        Ok(out)
    }
    fn decode(io: &mut impl Io, l: Layout, map: &Mapper, c: Cert) -> Res<Self> {
        c.valid()?;
        let mut h = Vec::with_capacity(c.headers * B);
        for i in 0..c.headers {
            h.extend_from_slice(&io.read(l.payload(plus(c.start, i as u64)?)?)?);
        }
        if h.len() != c.headers * B || crc32c(&h) != c.header_crc {
            return Err(Error::Corrupt);
        }
        verify_common(l, &h, HEADER_MAGIC)?;
        if Cert::from_fields(&h, c.header_crc)? != c {
            return Err(Error::Corrupt);
        }
        zeros(&h, 104, BASE)?;
        let mut used = BTreeSet::new();
        let mut item = BASE + c.members * MEMBER_BYTES;
        let mut cursor = plus(c.start, c.headers as u64)?;
        let mut found = 0;
        let mut records = Vec::with_capacity(c.members);
        for i in 0..c.members {
            let p = BASE + i * MEMBER_BYTES;
            let owner = u64_at(&h, p)?;
            let generation = u64_at(&h, p + 8)?;
            let off = u64_at(&h, p + 16)?;
            let n = u32_at(&h, p + 32)? as usize;
            let len = u64_at(&h, p + 24)?;
            if !(1..=PER_MEMBER).contains(&n)
                || rounded(off, len).map_err(|_| Error::Corrupt)?.1 != n
            {
                return Err(Error::Corrupt);
            }
            zeros(&h, p + 36, p + 40)?;
            found = usize::checked_add(found, n).ok_or(Error::Overflow)?;
            if found > c.data {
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
                if cursor >= c.end()? {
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
        if found != c.data || cursor != c.end()? {
            return Err(Error::Corrupt);
        }
        zeros(&h, item, h.len())?;
        Ok(Self { cert: c, records })
    }
}
#[derive(Debug)]
pub struct Snapshot {
    tail: Tail,
    tail_slot: usize,
    epochs: Vec<Epoch>,
}
pub struct Applied(Snapshot);
pub struct State {
    layout: Layout,
    map: Mapper,
    tail: Tail,
    tail_slot: usize,
    pending: VecDeque<Epoch>,
    failed: bool,
    inflight: u8,
}
impl State {
    fn empty(l: Layout, map: Mapper, tail: Tail, slot: usize) -> Self {
        Self {
            layout: l,
            map,
            tail,
            tail_slot: slot,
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
            let t = Tail {
                generation: i as u64 + 1,
                epoch: 0,
                member: 0,
                payload: 0,
                required: NO_REQUIRED,
            };
            io.write(l.tail(i)?, &t.encode(l)?)?;
            io.flush()?;
        }
        Ok(Self::empty(
            l,
            map,
            Tail {
                generation: 2,
                epoch: 0,
                member: 0,
                payload: 0,
                required: NO_REQUIRED,
            },
            1,
        ))
    }
    /// Independently validate the full pending directory/payload chain before
    /// any stabilization or home mutation. Read EIO is never end-of-log.
    pub fn open(io: &mut impl Io, l: Layout, map: Mapper) -> Res<Self> {
        l.validate()?;
        if map.layout != l {
            return Err(Error::Invalid);
        }
        let a = Tail::decode(&io.read(l.tail(0)?)?, l)?;
        let b = Tail::decode(&io.read(l.tail(1)?)?, l)?;
        if a.is_some_and(|t| (t.generation - 1) % 2 != 0)
            || b.is_some_and(|t| (t.generation - 1) % 2 != 1)
        {
            return Err(Error::Corrupt);
        }
        let (tail, slot, older) = match (a, b) {
            (Some(a), Some(b)) if a.generation > b.generation => {
                a.next_after(b)?;
                (a, 0, Some(b))
            }
            (Some(a), Some(b)) => {
                b.next_after(a)?;
                (b, 1, Some(a))
            }
            (Some(a), None) => (a, 0, None),
            (None, Some(b)) => (b, 1, None),
            (None, None) => return Err(Error::Corrupt),
        };
        let mut certs = Vec::new();
        let limit = plus(tail.epoch, DIRECTORY as u64)?;
        for i in 0..DIRECTORY {
            let p = plus(l.base, 2 + i as u64)?;
            if let Some(c) = Cert::decode(&io.read(p)?, l)? {
                if l.directory(c.epoch)? != p {
                    return Err(Error::Corrupt);
                }
                if c.epoch > tail.epoch {
                    if c.epoch > limit {
                        return Err(Error::Corrupt);
                    }
                    certs.push(c);
                } else if c.epoch == tail.epoch {
                    if c.last()? != tail.member || c.end()? != tail.payload {
                        return Err(Error::Corrupt);
                    }
                } else if c.last()? >= tail.member || c.end()? >= tail.payload {
                    return Err(Error::Corrupt);
                }
            }
        }
        certs.sort_unstable_by_key(|c| c.epoch);
        let mut s = Self::empty(l, map, tail, slot);
        let mut epoch = tail.epoch;
        let mut member = tail.member;
        let mut cursor = tail.payload;
        let end = plus(tail.payload, POOL as u64)?;
        for c in certs {
            if c.epoch != plus(epoch, 1)?
                || c.first != plus(member, 1)?
                || c.start != cursor
                || c.end()? > end
            {
                return Err(Error::Corrupt);
            }
            let r = Epoch::decode(io, l, &s.map, c)?;
            epoch = c.epoch;
            member = c.last()?;
            cursor = c.end()?;
            s.pending.push_back(r);
        }
        // A missing/torn terminal certificate is an ordinary optional end
        // ONLY if it is strictly beyond the durable required frontier.
        // All required records, plans, headers and data were loaded above.
        s.verify_required(tail.required)?;
        if let Some(old) = older {
            if old.required.epoch > tail.epoch {
                let i = usize::try_from(old.required.epoch - tail.epoch - 1)
                    .map_err(|_| Error::Corrupt)?;
                let c = s.pending.get(i).ok_or(Error::Corrupt)?.cert;
                if c.last()? != old.required.member || c.end()? != old.required.payload {
                    return Err(Error::Corrupt);
                }
            }
        }
        s.tail
            .generation
            .checked_add(s.pending.len() as u64)
            .ok_or(Error::Overflow)?;
        // A warm failed cert OR tail flush can leave valid volatile bytes.
        // Stabilize selected tail and whole verified log BEFORE replay,
        // admission or reuse, even if the selected tail looks empty.
        io.flush()?;
        Ok(s)
    }
    fn fingerprint(&self, c: Cert) -> Res<u32> {
        u32_at(&c.encode(self.layout)?, CRC)
    }
    fn verify_required(&self, r: Required) -> Res<()> {
        if r.count == 0 {
            return if r == NO_REQUIRED {
                Ok(())
            } else {
                Err(Error::Corrupt)
            };
        }
        if r.count > self.pending.len() {
            return Err(Error::Corrupt);
        }
        for (i, e) in self.pending.iter().take(r.count).enumerate() {
            if self.fingerprint(e.cert)? != r.crcs[i] {
                return Err(Error::Corrupt);
            }
        }
        let c = self.pending.get(r.count - 1).ok_or(Error::Corrupt)?.cert;
        if (c.epoch, c.last()?, c.end()?) != (r.epoch, r.member, r.payload) {
            return Err(Error::Corrupt);
        }
        Ok(())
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
        self.pending.iter().map(|e| e.cert.members).sum()
    }
    pub fn retired_member(&self) -> u64 {
        self.tail.member
    }
    pub fn committed_member(&self) -> u64 {
        self.pending
            .back()
            .map(|e| e.cert.first + e.cert.members as u64 - 1)
            .unwrap_or(self.tail.member)
    }
    pub fn payload_occupied(&self) -> usize {
        self.pending.iter().map(|e| e.cert.total).sum()
    }
    fn next(&self) -> Res<(u64, u64, u64)> {
        if let Some(e) = self.pending.back() {
            Ok((
                plus(e.cert.epoch, 1)?,
                plus(e.cert.last()?, 1)?,
                e.cert.end()?,
            ))
        } else {
            Ok((
                plus(self.tail.epoch, 1)?,
                plus(self.tail.member, 1)?,
                self.tail.payload,
            ))
        }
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
    pub fn append(&mut self, io: &mut impl Io, requests: &[Request]) -> Res<u64> {
        self.active()?;
        let (seq, first, start) = self.next()?;
        let mut e = Epoch::from_requests(&self.map, seq, first, start, requests)?;
        if !self.can_admit(e.cert.members, e.cert.data)? {
            return Err(Error::Full);
        }
        // Reserve one generation for every pending epoch (possible partial retirement).
        plus(self.tail.generation, self.pending.len() as u64 + 1)?;
        plus(seq, DIRECTORY as u64)?;
        plus(e.cert.last()?, (DIRECTORY * MEMBERS) as u64)?;
        plus(e.cert.end()?, POOL as u64)?;
        let h = e.encode_header(self.layout)?;
        e.cert.header_crc = crc32c(&h);
        let marker = e.cert.encode(self.layout)?;
        let mut cursor = start;
        let mut payload = Vec::with_capacity(e.cert.total);
        for b in h.chunks_exact(B) {
            let block: &Block = b.try_into().map_err(|_| Error::Corrupt)?;
            payload.push((self.layout.payload(cursor)?, block));
            cursor = plus(cursor, 1)?;
        }
        for r in &e.records {
            for b in &r.data {
                payload.push((self.layout.payload(cursor)?, b));
                cursor = plus(cursor, 1)?;
            }
        }
        if cursor != e.cert.end()? || payload.len() != e.cert.total {
            return Err(Error::Corrupt);
        }
        let result = (|| {
            io.write_payloads(&payload)?;
            io.flush()?;
            io.write(self.layout.directory(seq)?, &marker)?;
            io.flush()?;
            Ok(())
        })();
        if let Err(err) = result {
            self.failed = true;
            return Err(err);
        }
        let ack = e.cert.last()?;
        self.pending.push_back(e);
        Ok(ack)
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
            tail: self.tail,
            tail_slot: self.tail_slot,
            epochs: self.pending.iter().take(n).cloned().collect(),
        })
    }
    fn same_prefix(&self, s: &Snapshot, phase: u8) -> Res<()> {
        if self.inflight != phase
            || s.tail != self.tail
            || s.tail_slot != self.tail_slot
            || s.epochs.is_empty()
            || s.epochs.len() > self.pending.len()
            || !self.pending.iter().zip(&s.epochs).all(|(a, b)| a == b)
        {
            return Err(Error::Corrupt);
        }
        Ok(())
    }
    pub fn apply(&mut self, io: &mut impl Io, s: Snapshot) -> Res<Applied> {
        self.active()?;
        if let Err(e) = self.same_prefix(&s, 1) {
            self.failed = true;
            return Err(e);
        }
        // Newest committed image for each distinct physical home in only
        // the immutable captured prefix. Any live suffix remains overlay.
        let mut latest = BTreeMap::new();
        for e in &s.epochs {
            for r in &e.records {
                for (&p, b) in r.targets.iter().zip(&r.data) {
                    latest.insert(p, b);
                }
            }
        }
        let result = (|| {
            for (p, b) in latest {
                self.layout.home(p)?;
                io.write(p, b)?;
            }
            io.flush()
        })();
        if let Err(err) = result {
            self.failed = true;
            return Err(err);
        }
        self.inflight = 2;
        Ok(Applied(s))
    }
    /// Full records, including rounded-partial postimages, must have an
    /// exact later retained target with same owner/sequence/logical block.
    /// Independently validate immutable map and cached record/header CRC
    /// before using the coverage proof. No future draft may supply cover.
    fn covered(&self, n: usize) -> Res<bool> {
        self.active()?;
        if n == 0 || n >= self.pending.len() {
            return Ok(false);
        }
        self.verify_required(self.tail.required)?;
        let mut suffix = BTreeSet::new();
        for (i, e) in self.pending.iter().enumerate() {
            if crc32c(&e.encode_header(self.layout)?) != e.cert.header_crc {
                return Err(Error::Corrupt);
            }
            for r in &e.records {
                let plan = self
                    .map
                    .plan(r.owner, r.generation, r.off, r.len)
                    .map_err(|_| Error::Corrupt)?;
                if plan != r.targets || r.targets.len() != r.data.len() {
                    return Err(Error::Corrupt);
                }
                if i >= n {
                    for (j, &p) in r.targets.iter().enumerate() {
                        suffix.insert((
                            r.owner,
                            r.generation,
                            plus(r.off / B as u64, j as u64)?,
                            p,
                        ));
                    }
                }
            }
        }
        for e in self.pending.iter().take(n) {
            for r in &e.records {
                for (j, &p) in r.targets.iter().enumerate() {
                    if !suffix.contains(&(
                        r.owner,
                        r.generation,
                        plus(r.off / B as u64, j as u64)?,
                        p,
                    )) {
                        return Ok(false);
                    }
                }
            }
        }
        Ok(true)
    }
    /// Required witness is exact ordered chain of all retained certificates
    /// through pre-existing durable head when shadow; ordinary HOME retirement
    /// drops only stabilized prefix from an inherited requirement.
    fn retirement_tail(&self, n: usize, shadow: bool) -> Res<Tail> {
        if n == 0 || n > self.pending.len() {
            return Err(Error::Invalid);
        }
        if shadow && !self.covered(n)? {
            return Err(Error::Invalid);
        }
        self.verify_required(self.tail.required)?;
        let c = self.pending.get(n - 1).ok_or(Error::Corrupt)?.cert;
        let through = if shadow {
            self.pending.back().ok_or(Error::Corrupt)?.cert.epoch
        } else {
            self.tail.required.epoch
        };
        let mut required = NO_REQUIRED;
        if through > c.epoch {
            for e in self
                .pending
                .iter()
                .skip(n)
                .take_while(|e| e.cert.epoch <= through)
            {
                *required
                    .crcs
                    .get_mut(required.count)
                    .ok_or(Error::Corrupt)? = self.fingerprint(e.cert)?;
                required.count += 1;
                required.epoch = e.cert.epoch;
                required.member = e.cert.last()?;
                required.payload = e.cert.end()?;
            }
            if required.epoch != through {
                return Err(Error::Corrupt);
            }
        }
        let t = Tail {
            generation: plus(self.tail.generation, 1)?,
            epoch: c.epoch,
            member: c.last()?,
            payload: c.end()?,
            required,
        };
        t.next_after(self.tail)?;
        Ok(t)
    }
    pub fn largest_shadow_prefix(&self) -> Res<usize> {
        self.active()?;
        for n in (1..self.pending.len()).rev() {
            if self.covered(n)? {
                return Ok(n);
            }
        }
        Ok(0)
    }
    /// One authoritative alternate tail + flush; no HOME writes or HOME
    /// flush, coverage only by already durable retained epochs. No reuse
    /// until tail durable; latest overlay unchanged.
    pub fn shadow_retire(&mut self, io: &mut impl Io, n: usize) -> Res<()> {
        self.active()?;
        if self.inflight != 0 {
            return Err(Error::Invalid);
        }
        let t = match self.retirement_tail(n, true) {
            Ok(t) => t,
            Err(e) => {
                if e == Error::Corrupt {
                    self.failed = true;
                }
                return Err(e);
            }
        };
        let slot = 1 - self.tail_slot;
        let b = t.encode(self.layout)?;
        if let Err(e) = io
            .write(self.layout.tail(slot)?, &b)
            .and_then(|_| io.flush())
        {
            self.failed = true;
            return Err(e);
        }
        self.tail = t;
        self.tail_slot = slot;
        for _ in 0..n {
            self.pending.pop_front().ok_or(Error::Corrupt)?;
        }
        Ok(())
    }
    pub fn retire(&mut self, io: &mut impl Io, a: Applied) -> Res<()> {
        self.active()?;
        let s = a.0;
        let t = match self
            .same_prefix(&s, 2)
            .and_then(|_| self.retirement_tail(s.epochs.len(), false))
        {
            Ok(t) => t,
            Err(e) => {
                self.failed = true;
                return Err(e);
            }
        };
        let slot = 1 - self.tail_slot;
        let b = t.encode(self.layout)?;
        let result = io
            .write(self.layout.tail(slot)?, &b)
            .and_then(|_| io.flush());
        if let Err(err) = result {
            self.failed = true;
            return Err(err);
        }
        self.tail = t;
        self.tail_slot = slot;
        for _ in &s.epochs {
            self.pending.pop_front().ok_or(Error::Corrupt)?;
        }
        self.inflight = 0;
        Ok(())
    }
    /// Optional synchronous opportunistic fusion. Snapshot old prefix is
    /// captured but HOME has NOT yet been touched. New epoch must fit old
    /// free directory AND pool before any retirement. No split retry after
    /// any persistent attempt; two shared barriers, no weaker ACK.
    pub fn fused_checkpoint_append(
        &mut self,
        io: &mut impl Io,
        s: Snapshot,
        requests: &[Request],
    ) -> Res<u64> {
        self.fused_inner(io, s, requests, false)
    }
    pub fn fused_shadow_append(
        &mut self,
        io: &mut impl Io,
        s: Snapshot,
        requests: &[Request],
    ) -> Res<u64> {
        self.fused_inner(io, s, requests, true)
    }
    fn fused_inner(
        &mut self,
        io: &mut impl Io,
        s: Snapshot,
        requests: &[Request],
        shadow: bool,
    ) -> Res<u64> {
        self.active()?;
        if let Err(e) = self.same_prefix(&s, 1) {
            self.failed = true;
            return Err(e);
        }
        let prepared = (|| {
            let (seq, first, start) = self.next()?;
            let mut e = Epoch::from_requests(&self.map, seq, first, start, requests)?;
            if !self.can_admit(e.cert.members, e.cert.data)? {
                return Err(Error::Full);
            }
            plus(self.tail.generation, self.pending.len() as u64 + 1)?;
            plus(seq, DIRECTORY as u64)?;
            plus(e.cert.last()?, (DIRECTORY * MEMBERS) as u64)?;
            plus(e.cert.end()?, POOL as u64)?;
            let header = e.encode_header(self.layout)?;
            e.cert.header_crc = crc32c(&header);
            let marker = e.cert.encode(self.layout)?;
            let ack = e.cert.last()?;
            let t = self.retirement_tail(s.epochs.len(), shadow)?;
            let slot = 1 - self.tail_slot;
            let tail = t.encode(self.layout)?;
            let tp = self.layout.tail(slot)?;
            let cp = self.layout.directory(seq)?;
            if tp == cp || t.payload > start || t.epoch >= seq {
                return Err(Error::Corrupt);
            }
            Ok((e, header, marker, ack, t, slot, tail, tp, cp))
        })();
        let (e, header, marker, ack, t, slot, tail, tp, cp) = match prepared {
            Ok(v) => v,
            Err(err) => {
                self.inflight = 0;
                if err == Error::Corrupt {
                    self.failed = true;
                }
                return Err(err);
            }
        };
        let mut latest = BTreeMap::new();
        if !shadow {
            for epoch in &s.epochs {
                for r in &epoch.records {
                    for (&p, b) in r.targets.iter().zip(&r.data) {
                        latest.insert(p, b);
                    }
                }
            }
        }
        let plan = (|| {
            for &p in latest.keys() {
                self.layout.home(p)?;
            }
            let mut cursor = e.cert.start;
            let mut v = Vec::with_capacity(e.cert.total);
            for b in header.chunks_exact(B) {
                let block: &Block = b.try_into().map_err(|_| Error::Corrupt)?;
                v.push((self.layout.payload(cursor)?, block));
                cursor = plus(cursor, 1)?;
            }
            for r in &e.records {
                for b in &r.data {
                    v.push((self.layout.payload(cursor)?, b));
                    cursor = plus(cursor, 1)?;
                }
            }
            if cursor != e.cert.end()? || v.len() != e.cert.total {
                return Err(Error::Corrupt);
            }
            Ok(v)
        })();
        let payload = match plan {
            Ok(v) => v,
            Err(err) => {
                self.inflight = 0;
                if err == Error::Corrupt {
                    self.failed = true;
                }
                return Err(err);
            }
        };
        // Both independently owned disjoint phases complete; no HOME from
        // pending new epoch. Until the first shared flush all old log is
        // still protected by the durable OLD tail. Then both publications
        // can persist in either order. The new cert was allocated in space
        // free under that OLD tail, so all four outcomes remain replayable.
        let result = (|| {
            for (p, b) in latest {
                io.write(p, b)?;
            }
            io.write_payloads(&payload)?;
            io.flush()?;
            io.write_publications(&[(tp, &tail), (cp, &marker)])?;
            io.flush()
        })();
        if let Err(err) = result {
            self.failed = true;
            return Err(err);
        }
        // Both tail and cert durable. No second write/flush, no old slots
        // reusable earlier; existing suffix preserved and new epoch appears
        // after it. Acknowledged new callers can now return.
        self.tail = t;
        self.tail_slot = slot;
        for _ in &s.epochs {
            self.pending.pop_front().ok_or(Error::Corrupt)?;
        }
        self.pending.push_back(e);
        self.inflight = 0;
        Ok(ack)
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
        let n = self.pending.len();
        if n == 0 {
            Ok(())
        } else {
            self.checkpoint(io, n)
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
        fn write_publications(&mut self, blocks: &[(u64, &Block); 2]) -> Res<()> {
            self.write_payloads(blocks)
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
    fn exact_same_capacity_and_maximum_bounds() {
        assert_eq!(LOG_BLOCKS, 274);
        assert_eq!(header_len(8, 8), Ok(1));
        assert_eq!(header_len(8, 256), Ok(2));
        assert_eq!(header_len(1, 33), Err(Error::Invalid));
        let (l, map, mut io, mut s, old, g) = fixture();
        let q = group(8, 32, 1);
        let new = want(&map, &old, &q);
        assert_eq!(s.append(&mut io, &q), Ok(8));
        assert_eq!(
            (
                s.pending_epochs(),
                s.pending_members(),
                s.payload_occupied(),
                io.writes,
                io.flushes
            ),
            (1, 8, 258, 259, 2)
        );
        assert_eq!(s.append(&mut io, &group(1, 1, 2)), Err(Error::Full));
        raw(&io, &old, g);
        visible(&s, &mut io, &map, &new);
        settle(l, &map, io.crash(), &new, g);
    }

    #[test]
    fn packed_small_epoch_forward_reverse_all_cuts_and_shared_pool_wrap() {
        let (l, map, mut io, mut s, old, g) = fixture();
        let mut initial = group(8, 32, 1);
        initial[7].data.truncate(30);
        initial[7].len = (30 * B) as u64;
        let prior = want(&map, &old, &initial);
        s.append(&mut io, &initial).unwrap();
        s.drain(&mut io).unwrap();
        assert_eq!(s.tail.payload, 256);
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
                assert_eq!(z.pending.back().unwrap().cert.start, 256);
                assert_eq!(
                    (l.payload(256).unwrap(), l.payload(258).unwrap()),
                    (
                        l.base + 2 + DIRECTORY as u64 + 256,
                        l.base + 2 + DIRECTORY as u64
                    )
                );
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
                        let z = State::open(&mut t, l, map.clone()).unwrap();
                        let expect = match z.pending_members() {
                            0 => &prior,
                            8 => {
                                whole += 1;
                                &new
                            }
                            x => panic!("partial epoch {x}"),
                        };
                        settle(l, &map, t, expect, g);
                    }
                }
            }
        }
        assert!(whole > 0);
        println!("packed wrapped payload append cuts={cuts}, complete unacked={whole}");
    }

    #[test]
    fn directory_wrap_stale_cert_and_capacity_preflight() {
        let (l, map, mut io, mut s, old, g) = fixture();
        let mut expected = old;
        for i in 0..DIRECTORY {
            let q = group(1, 1, i + 1);
            expected = want(&map, &expected, &q);
            s.append(&mut io, &q).unwrap();
        }
        assert_eq!(s.pending_epochs(), 14);
        assert_eq!(s.payload_occupied(), 28);
        let steps = io.step;
        assert_eq!(s.append(&mut io, &group(1, 1, 90)), Err(Error::Full));
        assert_eq!(io.step, steps);
        s.drain(&mut io).unwrap();
        assert_eq!(s.tail.epoch, 14);
        let base = io.crash();
        let q = group(1, 1, 91);
        let new = want(&map, &expected, &q);
        let mut cuts = 0;
        for i in 1..=5 {
            for cut in CUTS {
                cuts += 1;
                let mut t = base.clone();
                let mut r = State::open(&mut t, l, map.clone()).unwrap();
                t.arm(i, cut);
                assert_eq!(r.append(&mut t, &q), Err(Error::Io));
                let mut t = t.crash();
                let r = State::open(&mut t, l, map.clone()).unwrap();
                let w = if r.pending_epochs() == 0 {
                    &expected
                } else {
                    &new
                };
                settle(l, &map, t, w, g);
            }
        }
        println!("packed directory reuse cuts={cuts}");
        let mut t = base.clone();
        let mut r = State::open(&mut t, l, map.clone()).unwrap();
        let mut bad = group(2, 1, 2);
        bad[1] = bad[0].clone();
        t.reset();
        assert_eq!(r.append(&mut t, &bad), Err(Error::Invalid));
        assert_eq!(t.step, 0);
    }

    #[test]
    fn immutable_prefix_suffix_checkpoint_and_all_cuts() {
        let (l, map, mut io, mut s, old, g) = fixture();
        let q1 = group(8, 1, 1);
        let q2 = group(8, 1, 2);
        let q3 = group(8, 1, 3);
        s.append(&mut io, &q1).unwrap();
        s.append(&mut io, &q2).unwrap();
        let base = io.crash();
        let final_w = want(&map, &old, &q3);
        let prefix = want(&map, &old, &q2);
        let mut c = base.clone();
        let mut z = State::open(&mut c, l, map.clone()).unwrap();
        let snap = z.capture(2).unwrap();
        z.append(&mut c, &q3).unwrap();
        c.reset();
        let applied = z.apply(&mut c, snap).unwrap();
        raw(&c, &prefix, g);
        visible(&z, &mut c, &map, &final_w);
        z.retire(&mut c, applied).unwrap();
        assert_eq!(
            (z.pending_members(), z.retired_member(), c.step),
            (8, 16, 11)
        );
        let mut cuts = 0;
        for i in 1..=c.step {
            for cut in CUTS {
                cuts += 1;
                let mut t = base.clone();
                let mut z = State::open(&mut t, l, map.clone()).unwrap();
                let snap = z.capture(2).unwrap();
                z.append(&mut t, &q3).unwrap();
                t.arm(i, cut);
                let result = z.apply(&mut t, snap).and_then(|a| z.retire(&mut t, a));
                assert_eq!(result, Err(Error::Io));
                settle(l, &map, t.crash(), &final_w, g);
            }
        }
        println!("packed concurrent suffix checkpoint cuts={cuts}");
    }

    #[test]
    fn warm_marker_and_retired_tail_stabilized_before_reuse() {
        let (l, map, mut io, mut s, old, g) = fixture();
        let next = group(8, 32, 1);
        let acknowledged = want(&map, &old, &next);
        s.append(&mut io, &next).unwrap();
        let snap = s.capture(1).unwrap();
        let a = s.apply(&mut io, snap).unwrap();
        raw(&io, &acknowledged, g);
        io.arm(2, Cut::Before);
        assert_eq!(s.retire(&mut io, a), Err(Error::Io));
        let failed_tail = io.clone();
        // Counterfactual without guard: old durable tail still references full pool, while
        // a new reused first payload sector becomes durable independently of volatile tail.
        let mut bad = failed_tail.clone();
        let p = l.payload(0).unwrap();
        bad.stable.insert(p, [0xab; B]);
        let mut bad = bad.crash();
        assert!(matches!(
            State::open(&mut bad, l, map.clone()),
            Err(Error::Corrupt)
        ));
        // Existing durable old tail remains fully recoverable when guard itself fails.
        let mut failed = failed_tail.clone();
        failed.arm(1, Cut::Before);
        assert!(matches!(
            State::open(&mut failed, l, map.clone()),
            Err(Error::Io)
        ));
        assert_eq!((failed.writes, failed.flushes), (0, 1));
        settle(l, &map, failed.crash(), &acknowledged, g);
        let mut warm = failed_tail;
        warm.reset();
        let mut z = State::open(&mut warm, l, map.clone()).unwrap();
        assert_eq!(
            (
                z.pending_epochs(),
                z.retired_member(),
                warm.writes,
                warm.flushes
            ),
            (0, 8, 0, 1)
        );
        warm.arm(1, Cut::Durable);
        assert_eq!(z.append(&mut warm, &group(1, 1, 5)), Err(Error::Io));
        settle(l, &map, warm.crash(), &acknowledged, g);
        // Also complete volatile certificate, no acknowledged new epoch yet.
        let (l, map, mut io, mut s, old, g) = fixture();
        let q = group(8, 1, 2);
        let new = want(&map, &old, &q);
        io.arm(12, Cut::Before);
        assert_eq!(s.append(&mut io, &q), Err(Error::Io));
        let mut t = io.clone();
        t.arm(1, Cut::Before);
        assert!(matches!(
            State::open(&mut t, l, map.clone()),
            Err(Error::Io)
        ));
        raw(&t, &old, g);
        settle(l, &map, t.crash(), &old, g);
        io.reset();
        let z = State::open(&mut io, l, map.clone()).unwrap();
        assert_eq!((z.pending_members(), io.writes, io.flushes), (8, 0, 1));
        settle(l, &map, io.crash(), &new, g);
    }

    #[test]
    fn invalid_tail_boundaries_io_errors_and_format_discrimination() {
        let (l, map, mut io, mut s, _, _) = fixture();
        s.append(&mut io, &group(8, 1, 1)).unwrap();
        s.drain(&mut io).unwrap();
        let latest = s.tail;
        let slot = s.tail_slot;
        let base = io.crash();
        for bad in [
            Tail {
                member: 7,
                ..latest
            },
            Tail {
                payload: latest.payload + 1,
                ..latest
            },
            Tail {
                generation: latest.generation + 2,
                ..latest
            },
        ] {
            let mut t = base.clone();
            let b = bad.encode(l).unwrap();
            let p = l.tail(slot).unwrap();
            t.live.insert(p, b);
            t.stable.insert(p, b);
            assert!(matches!(
                State::open(&mut t, l, map.clone()),
                Err(Error::Corrupt)
            ));
            assert_eq!((t.writes, t.flushes), (0, 0));
        }
        let mut t = base.clone();
        t.read_fail = Some(l.directory(1).unwrap());
        assert!(matches!(
            State::open(&mut t, l, map.clone()),
            Err(Error::Io)
        ));
        assert_eq!((t.writes, t.flushes), (0, 0));
        let mut t = base.clone();
        assert!(matches!(
            State::format(&mut t, l, map.clone()),
            Err(Error::Corrupt)
        ));
        assert_eq!((t.writes, t.flushes), (0, 0));
    }

    #[test]
    fn capacity_only_cost_same_requests_hot_small_and_wide() {
        for count in [1, 4, 32] {
            let (_l, map, mut io, mut s, mut expected, g) = fixture();
            let mut drains = 0;
            let mut occupancy = 0;
            let mut epoch_count = 0;
            for i in 0..18 {
                let q = group(8, count, i + 1);
                expected = want(&map, &expected, &q);
                if !s.can_admit(8, 8 * count).unwrap() {
                    s.drain(&mut io).unwrap();
                    drains += 1;
                }
                s.append(&mut io, &q).unwrap();
                occupancy = occupancy.max(s.payload_occupied());
                epoch_count = epoch_count.max(s.pending_epochs());
            }
            s.drain(&mut io).unwrap();
            drains += 1;
            raw(&io, &expected, g);
            let data = 8 * count;
            let fixed_writes = 18 * (8 + data + 1 + data + 1);
            let fixed_flush = 4 * 18;
            let max_pending = match count {
                1 => 14,
                4 => 7,
                32 => 1,
                _ => 0,
            };
            assert_eq!(epoch_count, max_pending);
            assert_eq!(io.flushes, 2 * 18 + 2 * drains);
            println!("8x{}KiB 18 epochs: fixed cap8 writes={fixed_writes} flushes={fixed_flush}, packed same274 cap{epoch_count} writes={} flushes={} drains={drains}, peak payload={occupancy}",count*4,io.writes,io.flushes);
            if count == 1 {
                assert_eq!((io.writes, io.flushes, drains), (198, 40, 2));
            }
            if count == 4 {
                assert_eq!((io.writes, io.flushes, drains), (711, 42, 3));
            }
            if count == 32 {
                assert_eq!(io.flushes, fixed_flush);
            }
        }
    }
    #[test]
    fn exact_partial_edges_use_latest_overlay_and_disjoint_rounded_members() {
        let (l, map, mut io, mut s, old, g) = fixture();
        let prior = group(1, 1, 1);
        s.append(&mut io, &prior).unwrap();
        let mut a = s.visible(&mut io, 1, 0).unwrap();
        let b = s.visible(&mut io, 2, 0).unwrap();
        a[101..130].fill(0xae);
        let mut b = b;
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
        let expected = want(&map, &want(&map, &old, &prior), &qs);
        s.append(&mut io, &qs).unwrap();
        assert_eq!(s.visible(&mut io, 1, 0).unwrap(), a);
        raw(&io, &old, g);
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
    fn repeated_recovery_cuts_preserve_full_prefix() {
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
                let result = State::open(&mut t, l, map.clone()).and_then(|mut s| s.drain(&mut t));
                assert_eq!(result, Err(Error::Io));
                let first = t.crash();
                let mut ctrl = first.clone();
                let mut r = State::open(&mut ctrl, l, map.clone()).unwrap();
                r.drain(&mut ctrl).unwrap();
                let ops = ctrl.step;
                for j in 1..=ops {
                    for again in CUTS {
                        cuts += 1;
                        let mut t = first.clone();
                        t.arm(j, again);
                        let result =
                            State::open(&mut t, l, map.clone()).and_then(|mut s| s.drain(&mut t));
                        assert_eq!(result, Err(Error::Io));
                        settle(l, &map, t.crash(), &expected, g);
                    }
                }
            }
        }
        println!("packed recovery recuts={cuts}");
    }

    #[test]
    fn generation_budget_exhaustion_never_accepts_unretirable_epoch() {
        let (l, map, mut io, _, _, _) = fixture();
        for (slot, t) in [
            (
                0,
                Tail {
                    generation: u64::MAX - 2,
                    epoch: 1,
                    member: 1,
                    payload: 2,
                    required: NO_REQUIRED,
                },
            ),
            (
                1,
                Tail {
                    generation: u64::MAX - 1,
                    epoch: 2,
                    member: 2,
                    payload: 4,
                    required: NO_REQUIRED,
                },
            ),
        ] {
            let b = t.encode(l).unwrap();
            let p = l.tail(slot).unwrap();
            io.live.insert(p, b);
            io.stable.insert(p, b);
        }
        let mut s = State::open(&mut io, l, map.clone()).unwrap();
        assert_eq!(s.append(&mut io, &group(1, 1, 8)), Ok(3));
        let step = io.step;
        assert_eq!(s.append(&mut io, &group(1, 1, 9)), Err(Error::Overflow));
        assert_eq!(io.step, step);
        s.drain(&mut io).unwrap();
        assert_eq!(s.tail.generation, u64::MAX);
        let mut io = io.crash();
        let mut s = State::open(&mut io, l, map.clone()).unwrap();
        assert_eq!(s.retired_member(), 3);
        let step = io.step;
        assert_eq!(s.append(&mut io, &group(1, 1, 10)), Err(Error::Overflow));
        assert_eq!(io.step, step);
    }

    #[test]
    fn cost_nonoverlapping_targets_no_coalescing_bonus() {
        let (_l, map, mut io, mut s, mut expected, g) = fixture();
        for i in 0..18 {
            let mut q = group(8, 1, i + 1);
            for x in &mut q {
                x.off = (i * B) as u64;
            }
            expected = want(&map, &expected, &q);
            if !s.can_admit(8, 8).unwrap() {
                s.drain(&mut io).unwrap();
            }
            s.append(&mut io, &q).unwrap();
        }
        s.drain(&mut io).unwrap();
        raw(&io, &expected, g);
        assert_eq!((io.writes, io.flushes), (326, 40));
        println!("nonoverlapping 18×8×4K: fixed468/72 packed326/40, no home coalescing bonus");
    }
    #[test]
    fn fused_four_outcomes_all_cut_phases_with_existing_suffix() {
        let (l, map, mut io, mut s, old, g) = fixture();
        for i in 1..=5 {
            s.append(&mut io, &group(8, 1, i)).unwrap();
        }
        let prior = want(&map, &old, &group(8, 1, 5));
        let prefix = want(&map, &old, &group(8, 1, 3));
        let q = group(8, 1, 6);
        let new = want(&map, &old, &q);
        let base = io.crash();
        let mut c = base.clone();
        let mut z = State::open(&mut c, l, map.clone()).unwrap();
        let snap = z.capture(3).unwrap();
        c.reset();
        assert_eq!(z.fused_checkpoint_append(&mut c, snap, &q), Ok(48));
        assert_eq!(
            (z.retired_member(), z.pending_members(), c.flushes, c.step),
            (24, 24, 2, 21)
        );
        raw(&c, &prefix, g);
        visible(&z, &mut c, &map, &new);
        settle(l, &map, c.crash(), &new, g);
        let mut cases = BTreeSet::new();
        let mut cuts = 0;
        for eager in [false, true] {
            for reverse in [false, true] {
                for i in 1..=21 {
                    for cut in CUTS {
                        cuts += 1;
                        let mut t = base.clone();
                        let mut z = State::open(&mut t, l, map.clone()).unwrap();
                        let snap = z.capture(3).unwrap();
                        t.eager = eager;
                        t.reverse = reverse;
                        t.arm(i, cut);
                        assert_eq!(z.fused_checkpoint_append(&mut t, snap, &q), Err(Error::Io));
                        assert_eq!(z.append(&mut t, &q), Err(Error::Latched));
                        let mut t = t.crash();
                        let r = State::open(&mut t, l, map.clone()).unwrap();
                        let retired = r.retired_member();
                        let ack = r.committed_member();
                        assert!([0, 24].contains(&retired) && [40, 48].contains(&ack));
                        cases.insert((retired, ack));
                        settle(l, &map, t, if ack == 48 { &new } else { &prior }, g);
                    }
                }
            }
        }
        assert_eq!(
            cases,
            BTreeSet::from([(0, 40), (0, 48), (24, 40), (24, 48)])
        );
        println!("fused four partial-publication outcomes proven, ordinary cuts={cuts}");
    }
    #[test]
    fn fused_warm_ambiguous_second_flush_and_recovery_recuts() {
        let (l, map, mut io, mut s, old, g) = fixture();
        for i in 1..=7 {
            s.append(&mut io, &group(8, 1, i)).unwrap();
        }
        let prior = want(&map, &old, &group(8, 1, 7));
        let q = group(8, 1, 8);
        let new = want(&map, &old, &q);
        let snap = s.capture(7).unwrap();
        io.arm(21, Cut::Before);
        assert_eq!(s.fused_checkpoint_append(&mut io, snap, &q), Err(Error::Io));
        // Both complete volatile publications visible; first recovery guard
        // failure performs no home writes, then cold OLD prefix exact.
        let mut failed = io.clone();
        failed.arm(1, Cut::Before);
        assert!(matches!(
            State::open(&mut failed, l, map.clone()),
            Err(Error::Io)
        ));
        assert_eq!((failed.writes, failed.flushes), (0, 1));
        settle(l, &map, failed.crash(), &prior, g);
        io.reset();
        let r = State::open(&mut io, l, map.clone()).unwrap();
        assert_eq!(
            (
                r.retired_member(),
                r.committed_member(),
                io.writes,
                io.flushes
            ),
            (56, 64, 0, 1)
        );
        let base = io.crash();
        let mut cuts = 0;
        for i in 1..=12 {
            for cut in CUTS {
                cuts += 1;
                let mut t = base.clone();
                t.arm(i, cut);
                assert_eq!(
                    State::open(&mut t, l, map.clone()).and_then(|mut s| s.drain(&mut t)),
                    Err(Error::Io)
                );
                settle(l, &map, t.crash(), &new, g);
            }
        }
        println!("fused warm ambiguous both publications, recovery recuts={cuts}");
    }
    #[test]
    fn fused_warm_each_lone_publication_stabilizes_before_reuse() {
        let (l, map, mut io, mut s, old, g) = fixture();
        for i in 1..=7 {
            s.append(&mut io, &group(8, 1, i)).unwrap();
        }
        let prior = want(&map, &old, &group(8, 1, 7));
        let q = group(8, 1, 8);
        let new = want(&map, &old, &q);
        let base = io.crash();
        for reverse in [false, true] {
            let mut t = base.clone();
            let mut s = State::open(&mut t, l, map.clone()).unwrap();
            let snap = s.capture(7).unwrap();
            t.reverse = reverse;
            t.arm(20, Cut::Before); // exactly one complete volatile publication
            assert_eq!(s.fused_checkpoint_append(&mut t, snap, &q), Err(Error::Io));
            let mut f = t.clone();
            f.arm(1, Cut::Before);
            assert!(matches!(
                State::open(&mut f, l, map.clone()),
                Err(Error::Io)
            ));
            assert_eq!((f.writes, f.flushes), (0, 1));
            settle(l, &map, f.crash(), &prior, g);
            t.reset();
            let mut r = State::open(&mut t, l, map.clone()).unwrap();
            assert_eq!(
                (r.retired_member(), r.committed_member()),
                if reverse { (0, 64) } else { (56, 56) }
            );
            r.drain(&mut t).unwrap();
            raw(&t, if reverse { &new } else { &prior }, g);
            r.append(&mut t, &group(8, 1, 9)).unwrap();
            let final_data = want(&map, &old, &group(8, 1, 9));
            settle(l, &map, t.crash(), &final_data, g);
        }
    }
    #[test]
    fn fused_preflight_full_no_home_mutation_and_exact_cost() {
        let (l, map, mut io, mut s, old, g) = fixture();
        for i in 1..=14 {
            s.append(&mut io, &group(8, 1, i)).unwrap();
        }
        let snap = s.capture(7).unwrap();
        io.reset();
        assert_eq!(
            s.fused_checkpoint_append(&mut io, snap, &group(8, 1, 15)),
            Err(Error::Full)
        );
        assert_eq!((io.writes, io.flushes), (0, 0));
        s.drain(&mut io).unwrap();
        let prior = want(&map, &old, &group(8, 1, 14));
        raw(&io, &prior, g);
        let base = io.crash();
        let q = group(8, 1, 17);
        let after = want(&map, &prior, &q);
        let mut stats = Vec::new();
        for fused in [false, true] {
            let mut t = base.clone();
            let mut s = State::open(&mut t, l, map.clone()).unwrap();
            s.append(&mut t, &group(8, 1, 16)).unwrap();
            t.reset();
            if fused {
                let snap = s.capture(1).unwrap();
                s.fused_checkpoint_append(&mut t, snap, &q).unwrap();
            } else {
                s.checkpoint(&mut t, 1).unwrap();
                s.append(&mut t, &q).unwrap();
            }
            s.drain(&mut t).unwrap();
            raw(&t, &after, g);
            stats.push((t.writes, t.flushes));
        }
        assert_eq!(stats[0].0, stats[1].0);
        assert_eq!((stats[0].1, stats[1].1), (6, 4));
        println!(
            "matched retire+append+final drain separate {:?}, fused {:?}",
            stats[0], stats[1]
        );
    }

    #[test]
    fn shadow_only_exact_prior_targets_no_home_and_required_terminal_fail_closed() {
        let (l, map, mut io, mut s, old, g) = fixture();
        let q1 = group(8, 1, 1);
        let q2 = group(8, 1, 2);
        s.append(&mut io, &q1).unwrap();
        s.append(&mut io, &q2).unwrap();
        let expected = want(&map, &old, &q2);
        assert_eq!(s.largest_shadow_prefix(), Ok(1));
        io.reset();
        s.shadow_retire(&mut io, 1).unwrap();
        assert_eq!((io.writes, io.flushes), (1, 1));
        assert_eq!(
            (
                s.retired_member(),
                s.pending_members(),
                s.tail.required.count,
                s.tail.required.epoch
            ),
            (8, 8, 1, 2)
        );
        raw(&io, &old, g);
        visible(&s, &mut io, &map, &expected);
        let base = io.crash();
        let p = l.directory(2).unwrap();
        for mode in 0..4 {
            let mut t = base.clone();
            let mut b = t.raw(p);
            match mode {
                0 => b.fill(0),
                1 => b[100] ^= 1,
                2 => {
                    p32(&mut b, 104, 0xdead).unwrap();
                    seal(&mut b).unwrap();
                }
                3 => {
                    p64(&mut b, 80, 10).unwrap();
                    seal(&mut b).unwrap();
                }
                _ => unreachable!(),
            }
            t.stable.insert(p, b);
            t.live.insert(p, b);
            assert!(matches!(
                State::open(&mut t, l, map.clone()),
                Err(Error::Corrupt)
            ));
            assert_eq!((t.writes, t.flushes), (0, 0));
            raw(&t, &old, g);
        }
        let mut t = base.clone();
        t.read_fail = Some(p);
        assert!(matches!(
            State::open(&mut t, l, map.clone()),
            Err(Error::Io)
        ));
        assert_eq!((t.writes, t.flushes), (0, 0));
        let mut t = base.clone();
        let p0 = l.payload(10).unwrap();
        let mut b = t.raw(p0);
        b[0] ^= 1;
        t.stable.insert(p0, b);
        t.live.insert(p0, b);
        assert!(matches!(
            State::open(&mut t, l, map.clone()),
            Err(Error::Corrupt)
        ));
        assert_eq!((t.writes, t.flushes), (0, 0));
        // Optional later torn unacknowledged cert beyond required head can
        // end the log; the required earlier suffix may never disappear.
        let mut t = base.clone();
        let mut z = State::open(&mut t, l, map.clone()).unwrap();
        t.arm(11, Cut::Torn);
        assert_eq!(z.append(&mut t, &group(8, 1, 3)), Err(Error::Io));
        settle(l, &map, t.crash(), &expected, g);
        settle(l, &map, base, &expected, g);
    }
    #[test]
    fn shadow_standalone_tail_cuts_and_warm_guard_before_reuse() {
        let (l, map, mut io, mut s, old, g) = fixture();
        s.append(&mut io, &group(8, 1, 1)).unwrap();
        let q = group(8, 1, 2);
        s.append(&mut io, &q).unwrap();
        let expected = want(&map, &old, &q);
        let base = io.crash();
        let mut outcomes = BTreeSet::new();
        let mut cuts = 0;
        for eager in [false, true] {
            for i in 1..=2 {
                for cut in CUTS {
                    cuts += 1;
                    let mut t = base.clone();
                    let mut z = State::open(&mut t, l, map.clone()).unwrap();
                    t.eager = eager;
                    t.arm(i, cut);
                    assert_eq!(z.shadow_retire(&mut t, 1), Err(Error::Io));
                    assert_eq!(z.pending_members(), 16);
                    let mut t = t.crash();
                    let r = State::open(&mut t, l, map.clone()).unwrap();
                    outcomes.insert(r.retired_member());
                    raw(&t, &old, g);
                    settle(l, &map, t, &expected, g);
                }
            }
        }
        assert_eq!(outcomes, BTreeSet::from([0, 8]));
        println!("shadow standalone tail cuts={cuts}");
        let mut t = base.clone();
        let mut z = State::open(&mut t, l, map.clone()).unwrap();
        t.arm(2, Cut::Before);
        assert_eq!(z.shadow_retire(&mut t, 1), Err(Error::Io));
        let mut fail = t.clone();
        fail.arm(1, Cut::Before);
        assert!(matches!(
            State::open(&mut fail, l, map.clone()),
            Err(Error::Io)
        ));
        assert_eq!((fail.writes, fail.flushes), (0, 1));
        settle(l, &map, fail.crash(), &expected, g);
        t.reset();
        let mut r = State::open(&mut t, l, map.clone()).unwrap();
        assert_eq!(
            (
                r.retired_member(),
                r.tail.required.epoch,
                t.writes,
                t.flushes
            ),
            (8, 2, 0, 1)
        );
        // Durable shadow tail must precede reuse. Repeated appends may
        // overwrite old retired pool/directory, never required live suffix.
        for i in 3..=17 {
            let q = group(8, 1, i);
            if !r.can_admit(8, 8).unwrap() {
                let n = r.largest_shadow_prefix().unwrap();
                assert!(n > 0);
                r.shadow_retire(&mut t, n).unwrap();
            }
            r.append(&mut t, &q).unwrap();
        }
        let latest = want(&map, &old, &group(8, 1, 17));
        settle(l, &map, t.crash(), &latest, g);
    }
    #[test]
    fn fused_shadow_four_outcomes_only_preexisting_durable_suffix_covers() {
        let (l, map, mut io, mut s, old, g) = fixture();
        s.append(&mut io, &group(8, 1, 1)).unwrap();
        s.append(&mut io, &group(8, 1, 2)).unwrap();
        let prior = want(&map, &old, &group(8, 1, 2));
        let q = group(8, 1, 3);
        let new = want(&map, &old, &q);
        let base = io.crash();
        let mut outcomes = BTreeSet::new();
        let mut cuts = 0;
        for eager in [false, true] {
            for reverse in [false, true] {
                let mut c = base.clone();
                let mut z = State::open(&mut c, l, map.clone()).unwrap();
                let snap = z.capture(1).unwrap();
                c.reset();
                c.eager = eager;
                c.reverse = reverse;
                z.fused_shadow_append(&mut c, snap, &q).unwrap();
                assert_eq!((c.step, c.writes, c.flushes), (13, 11, 2));
                assert_eq!(
                    (
                        z.retired_member(),
                        z.committed_member(),
                        z.tail.required.epoch
                    ),
                    (8, 24, 2)
                );
                raw(&c, &old, g);
                for i in 1..=c.step {
                    for cut in CUTS {
                        cuts += 1;
                        let mut t = base.clone();
                        let mut z = State::open(&mut t, l, map.clone()).unwrap();
                        let snap = z.capture(1).unwrap();
                        t.eager = eager;
                        t.reverse = reverse;
                        t.arm(i, cut);
                        assert_eq!(z.fused_shadow_append(&mut t, snap, &q), Err(Error::Io));
                        let mut t = t.crash();
                        let r = State::open(&mut t, l, map.clone()).unwrap();
                        let points = (r.retired_member(), r.committed_member());
                        outcomes.insert(points);
                        if points.0 == 8 {
                            assert_eq!(r.tail.required.epoch, 2);
                        } else {
                            assert_eq!(r.tail.required, NO_REQUIRED);
                        }
                        raw(&t, &old, g);
                        settle(l, &map, t, if points.1 == 24 { &new } else { &prior }, g);
                    }
                }
            }
        }
        assert_eq!(
            outcomes,
            BTreeSet::from([(0, 16), (0, 24), (8, 16), (8, 24)])
        );
        println!("fused shadow cuts={cuts}; all four outcomes, no HOME");
        // Draft covers missing target, but not already durable suffix. A
        // tail-only publication would otherwise lose old acknowledged data.
        let (l, map, mut io, mut s, old, g) = fixture();
        let q1 = group(2, 1, 1);
        s.append(&mut io, &q1).unwrap();
        s.append(&mut io, &group(1, 1, 2)).unwrap();
        assert_eq!(s.largest_shadow_prefix(), Ok(0));
        let snap = s.capture(1).unwrap();
        io.reset();
        assert_eq!(
            s.fused_shadow_append(&mut io, snap, &group(2, 1, 3)),
            Err(Error::Invalid)
        );
        assert_eq!((io.writes, io.flushes), (0, 0));
        raw(&io, &old, g);
        let latest = want(&map, &want(&map, &old, &q1), &group(1, 1, 2));
        settle(l, &map, io.crash(), &latest, g);
    }
    #[test]
    fn requirement_inheritance_normal_partial_drop_only_stable_or_shadow_successor() {
        let (l, map, mut io, mut s, old, g) = fixture();
        for i in 1..=4 {
            s.append(&mut io, &group(8, 1, i)).unwrap();
        }
        s.shadow_retire(&mut io, 1).unwrap();
        let req = s.tail.required;
        assert_eq!((req.count, req.epoch), (3, 4));
        s.checkpoint(&mut io, 1).unwrap();
        let r = s.tail.required;
        assert_eq!((r.count, r.epoch), (2, 4));
        assert_eq!(&r.crcs[..2], &req.crcs[1..3]);
        raw(&io, &want(&map, &old, &group(8, 1, 2)), g);
        let mut bad = io.clone().crash();
        let mut wrong = s.tail;
        wrong.required = NO_REQUIRED;
        let b = wrong.encode(l).unwrap();
        let p = l.tail(s.tail_slot).unwrap();
        bad.stable.insert(p, b);
        bad.live.insert(p, b);
        assert!(matches!(
            State::open(&mut bad, l, map.clone()),
            Err(Error::Corrupt)
        ));
        assert_eq!((bad.writes, bad.flushes), (0, 0));
        let mut bad = io.clone().crash();
        let mut wrong = s.tail;
        wrong.required.crcs[0] ^= 1;
        let b = wrong.encode(l).unwrap();
        bad.stable.insert(p, b);
        bad.live.insert(p, b);
        assert!(matches!(
            State::open(&mut bad, l, map.clone()),
            Err(Error::Corrupt)
        ));
        assert_eq!((bad.writes, bad.flushes), (0, 0));
        s.shadow_retire(&mut io, 1).unwrap();
        assert_eq!((s.tail.required.count, s.tail.required.epoch), (1, 4));
        assert_eq!(s.tail.required.crcs[0], req.crcs[2]);
        raw(&io, &want(&map, &old, &group(8, 1, 2)), g);
        s.append(&mut io, &group(8, 1, 5)).unwrap();
        s.checkpoint(&mut io, 1).unwrap();
        assert_eq!(s.tail.required, NO_REQUIRED);
        raw(&io, &want(&map, &old, &group(8, 1, 4)), g);
        let expected = want(&map, &old, &group(8, 1, 5));
        settle(l, &map, io.crash(), &expected, g);
    }
    #[test]
    fn shadow_full_group_union_partial_edges_disjoint_and_no_fit() {
        let (l, map, mut io, mut s, old, g) = fixture();
        let p = group(2, 1, 1);
        s.append(&mut io, &p).unwrap();
        let mut a = s.visible(&mut io, 1, 0).unwrap();
        a[101..130].fill(0xae);
        let r = Request {
            owner: 1,
            generation: 10,
            off: 101,
            len: 29,
            data: vec![a],
        };
        s.append(&mut io, core::slice::from_ref(&r)).unwrap();
        assert_eq!(s.largest_shadow_prefix(), Ok(0));
        io.reset();
        assert_eq!(s.shadow_retire(&mut io, 1), Err(Error::Invalid));
        assert_eq!((io.writes, io.flushes), (0, 0));
        let b = group(2, 1, 2).pop().unwrap();
        s.append(&mut io, core::slice::from_ref(&b)).unwrap();
        assert_eq!(s.largest_shadow_prefix(), Ok(1));
        s.shadow_retire(&mut io, 1).unwrap();
        let latest = want(&map, &want(&map, &old, &p), &[r, b]);
        raw(&io, &old, g);
        settle(l, &map, io.crash(), &latest, g);
        // Seven 33-block epochs fill 231 of 258. A fused next 33-block
        // request cannot spend slots its proposed tail would retire.
        let (l, map, mut io, mut s, old, g) = fixture();
        for i in 1..=7 {
            s.append(&mut io, &group(8, 4, i)).unwrap();
        }
        assert_eq!(s.payload_occupied(), 231);
        assert_eq!(s.largest_shadow_prefix(), Ok(6));
        let snap = s.capture(6).unwrap();
        io.reset();
        assert_eq!(
            s.fused_shadow_append(&mut io, snap, &group(8, 4, 8)),
            Err(Error::Full)
        );
        assert_eq!((io.writes, io.flushes), (0, 0));
        s.shadow_retire(&mut io, 6).unwrap();
        assert_eq!(s.payload_occupied(), 33);
        let q = group(8, 4, 8);
        s.append(&mut io, &q).unwrap();
        let latest = want(&map, &old, &q);
        settle(l, &map, io.crash(), &latest, g);
    }
    #[test]
    fn shadow_required_recovery_recuts_and_reciprocal_format_refusal() {
        let (l, map, mut io, mut s, old, g) = fixture();
        for i in 1..=3 {
            s.append(&mut io, &group(8, 1, i)).unwrap();
        }
        s.shadow_retire(&mut io, 2).unwrap();
        let expected = want(&map, &old, &group(8, 1, 3));
        let base = io.crash();
        let mut c = base.clone();
        let mut z = State::open(&mut c, l, map.clone()).unwrap();
        z.drain(&mut c).unwrap();
        let ops = c.step;
        let mut cuts = 0;
        for i in 1..=ops {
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
        println!("required shadow recovery recuts={cuts}");
        let mut t = base.clone();
        let p = l.tail(s.tail_slot).unwrap();
        let mut b = t.raw(p);
        put(&mut b, 0, b"RNTFPT01").unwrap();
        p32(&mut b, 8, 1).unwrap();
        b[96..CRC].fill(0);
        seal(&mut b).unwrap();
        t.stable.insert(p, b);
        t.live.insert(p, b);
        assert!(matches!(
            State::open(&mut t, l, map.clone()),
            Err(Error::Corrupt)
        ));
        assert!(matches!(State::format(&mut t, l, map), Err(Error::Corrupt)));
        assert_eq!((t.writes, t.flushes), (0, 0));
    }
    #[test]
    fn shadow_hot_model_cost_and_disjoint_control_no_hidden_drain() {
        // Same 16 groups8×16KiB. Trigger after six live epochs, normal or
        // opportunistic shadow/fused. Full final HOME + tail included.
        let mut results = Vec::new();
        for policy in 0..3 {
            let (_l, map, mut io, mut s, old, g) = fixture();
            for i in 1..=16 {
                let q = group(8, 4, i);
                if s.pending_epochs() >= 6 {
                    if policy == 0 {
                        s.drain(&mut io).unwrap();
                    } else if policy == 1 {
                        let n = s.largest_shadow_prefix().unwrap();
                        assert!(n > 0);
                        s.shadow_retire(&mut io, n).unwrap();
                    } else {
                        let n = s.largest_shadow_prefix().unwrap();
                        assert!(n > 0);
                        let snap = s.capture(n).unwrap();
                        s.fused_shadow_append(&mut io, snap, &q).unwrap();
                        continue;
                    }
                }
                s.append(&mut io, &q).unwrap();
            }
            s.drain(&mut io).unwrap();
            raw(&io, &want(&map, &old, &group(8, 4, 16)), g);
            results.push((io.writes, io.flushes));
        }
        assert!(
            results[1].0 < results[0].0
                && results[1].1 < results[0].1
                && results[2].1 < results[1].1
        );
        println!("hot 16×8×16KiB including full final drain, normal/shadow/fused writes+flush={results:?}");
        let (l, map, mut io, mut s, old, g) = fixture();
        let mut want_data = old.clone();
        for i in 0..8 {
            let mut q = group(1, 1, i + 1);
            q[0].off = i as u64 * B as u64;
            want_data = want(&map, &want_data, &q);
            s.append(&mut io, &q).unwrap();
        }
        assert_eq!(s.largest_shadow_prefix(), Ok(0));
        let step = io.step;
        assert_eq!(s.shadow_retire(&mut io, 1), Err(Error::Invalid));
        assert_eq!(io.step, step);
        settle(l, &map, io.crash(), &want_data, g);
    }

    #[test]
    fn shadow_required_fingerprint_refuses_internally_valid_substitute() {
        let (l, map, mut io, mut s, old, g) = fixture();
        let prior = group(8, 1, 1);
        s.append(&mut io, &prior).unwrap();
        s.append(&mut io, &group(8, 1, 2)).unwrap();
        s.shadow_retire(&mut io, 1).unwrap();
        let orig = io.crash();
        // Construct a completely self-consistent different epoch from a
        // separate fixture with same identities, cursor and geometry.
        let (_, _, mut alt, mut state, _, _) = fixture();
        state.append(&mut alt, &prior).unwrap();
        state.append(&mut alt, &group(8, 1, 99)).unwrap();
        let alt = alt.crash();
        let mut t = orig.clone();
        let p = l.directory(2).unwrap();
        let b = alt.raw(p);
        let c = Cert::decode(&b, l).unwrap().unwrap();
        assert_eq!(
            (c.epoch, c.first, c.start, c.members, c.total),
            (2, 9, 9, 8, 9)
        );
        assert_ne!(u32_at(&b, CRC).unwrap(), s.tail.required.crcs[0]);
        t.stable.insert(p, b);
        t.live.insert(p, b);
        for j in 9..18 {
            let p = l.payload(j).unwrap();
            let b = alt.raw(p);
            t.stable.insert(p, b);
            t.live.insert(p, b);
        }
        let e = Epoch::decode(&mut t, l, &map, c).unwrap();
        assert_eq!(e.cert, c);
        assert!(matches!(
            State::open(&mut t, l, map.clone()),
            Err(Error::Corrupt)
        ));
        assert_eq!((t.writes, t.flushes), (0, 0));
        raw(&t, &old, g);
        settle(l, &map, orig, &want(&map, &old, &group(8, 1, 2)), g);
    }
    #[test]
    fn warm_fused_shadow_each_lone_publication_requires_prior_suffix() {
        let (l, map, mut io, mut s, old, g) = fixture();
        s.append(&mut io, &group(8, 1, 1)).unwrap();
        s.append(&mut io, &group(8, 1, 2)).unwrap();
        let prior = want(&map, &old, &group(8, 1, 2));
        let q = group(8, 1, 3);
        let new = want(&map, &old, &q);
        let base = io.crash();
        for reverse in [false, true] {
            let mut t = base.clone();
            let mut z = State::open(&mut t, l, map.clone()).unwrap();
            let snap = z.capture(1).unwrap();
            t.reverse = reverse;
            t.arm(12, Cut::Before);
            assert_eq!(z.fused_shadow_append(&mut t, snap, &q), Err(Error::Io));
            let mut fail = t.clone();
            fail.arm(1, Cut::Before);
            assert!(matches!(
                State::open(&mut fail, l, map.clone()),
                Err(Error::Io)
            ));
            assert_eq!((fail.writes, fail.flushes), (0, 1));
            raw(&fail, &old, g);
            settle(l, &map, fail.crash(), &prior, g);
            t.reset();
            let mut r = State::open(&mut t, l, map.clone()).unwrap();
            assert_eq!(
                (r.retired_member(), r.committed_member()),
                if reverse { (0, 24) } else { (8, 16) }
            );
            assert_eq!(r.tail.required.epoch, if reverse { 0 } else { 2 });
            visible(&r, &mut t, &map, if reverse { &new } else { &prior });
            raw(&t, &old, g);
            r.drain(&mut t).unwrap();
            raw(&t, if reverse { &new } else { &prior }, g);
            r.append(&mut t, &group(8, 1, 4)).unwrap();
            settle(l, &map, t.crash(), &want(&map, &old, &group(8, 1, 4)), g);
        }
    }

    #[test]
    fn crc_valid_impossible_old_required_live_window_refuses() {
        let (l, map, mut io, _, _, _) = fixture();
        let old = Tail {
            generation: 2,
            epoch: 0,
            member: 0,
            payload: 0,
            required: NO_REQUIRED,
        };
        let mut crcs = [0; DIRECTORY];
        crcs[0] = 1;
        let new = Tail {
            generation: 3,
            epoch: 1,
            member: 1,
            payload: 2,
            required: Required {
                epoch: 2,
                member: 9,
                payload: 260,
                count: 1,
                crcs,
            },
        };
        assert!(new.valid().is_ok());
        assert_eq!(new.next_after(old), Err(Error::Corrupt));
        let p = l.tail(0).unwrap();
        let b = new.encode(l).unwrap();
        io.stable.insert(p, b);
        io.live.insert(p, b);
        io.reset();
        assert!(matches!(State::open(&mut io, l, map), Err(Error::Corrupt)));
        assert_eq!((io.writes, io.flushes), (0, 0));
    }
}

// SPDX-License-Identifier: GPL-2.0-only
//! Experimental fixed-mapping ordinary DATA redo ring. NOT native NTFS $LogFile.
//! No allocation in kernel Rust, no pointers to user buffers, separate from undo.
use super::journal::{self, crc32c, Io};
use super::{u16_at, u32_at, u64_at, Res, EINVAL, EIO, EUCLEAN, OVERFLOW};
pub(crate) const BLOCK: usize = journal::BLOCK;
pub(crate) const MAX: usize = journal::MAX_BLOCKS;
// Experimental separate wide32 format: capacity is not admission width.
pub(crate) const SLOTS: usize = 32;
const SLOT_BLOCKS: usize = MAX + 2;
pub(crate) const BYTES: u64 = ((2 + SLOTS * SLOT_BLOCKS) * BLOCK) as u64;
pub(crate) const WORK: usize = MAX * BLOCK;
pub(crate) const CACHE: usize = SLOTS * WORK;
const TAIL_MAGIC: &[u8; 8] = b"RNTFSR02";
const DATA_MAGIC: &[u8; 8] = b"RNTFRD02";
const COMMIT_MAGIC: &[u8; 8] = b"RNTFRC02";
// Explicit incompatible wide32 epoch format. Exact larger anchor must
// be entirely zero on init; narrow v2/v3 are not reinterpreted.
const EPOCH_TAIL_MAGIC: &[u8; 8] = b"RNTFSW32";
const EPOCH_DATA_MAGIC: &[u8; 8] = b"RNTFRW32";
const EPOCH_COMMIT_MAGIC: &[u8; 8] = b"RNTFCW32";
pub(crate) const EPOCH_MAX: usize = 8;
const VERSION: u32 = 1;
const CRC_AT: usize = BLOCK - 4;
const ITEMS_AT: usize = 128;
const ITEM_SIZE: usize = 16;

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct Desc {
    pub base: u64,
    pub volume_bytes: u64,
    pub serial: u64,
    pub number: u64,
    pub sequence: u16,
}
impl Desc {
    fn check(&self) -> Res<()> {
        if self.base < 16 * 1024
            || self.base % BLOCK as u64 != 0
            || self.number < 16
            || self.sequence == 0
            || self.base.checked_add(BYTES).ok_or(OVERFLOW)? > self.volume_bytes
        {
            return Err(EINVAL);
        }
        Ok(())
    }
    fn block(&self, i: usize) -> Res<u64> {
        let off = (i as u64).checked_mul(BLOCK as u64).ok_or(OVERFLOW)?;
        if off.checked_add(BLOCK as u64).ok_or(OVERFLOW)? > BYTES {
            return Err(EIO);
        }
        self.base.checked_add(off).ok_or(OVERFLOW)
    }
    fn target(&self, off: u64) -> Res<()> {
        let end = off.checked_add(BLOCK as u64).ok_or(OVERFLOW)?;
        if off < 16 * 1024
            || off % BLOCK as u64 != 0
            || end > self.volume_bytes
            || (off < self.base.checked_add(BYTES).ok_or(OVERFLOW)? && self.base < end)
        {
            return Err(EUCLEAN);
        }
        Ok(())
    }
    fn desc_at(&self, seq: u64) -> Res<u64> {
        self.block(2 + slot(seq)? * SLOT_BLOCKS)
    }
    fn payload_at(&self, seq: u64) -> Res<u64> {
        self.block(3 + slot(seq)? * SLOT_BLOCKS)
    }
    fn marker_at(&self, i: usize) -> Res<u64> {
        if i >= SLOTS {
            return Err(EINVAL);
        }
        self.block(2 + i * SLOT_BLOCKS + 1 + MAX)
    }
}
fn slot(seq: u64) -> Res<usize> {
    Ok((seq.checked_sub(1).ok_or(EINVAL)? % SLOTS as u64) as usize)
}
fn put16(b: &mut [u8], at: usize, v: u16) -> Res<()> {
    b.get_mut(at..at + 2)
        .ok_or(EINVAL)?
        .copy_from_slice(&v.to_le_bytes());
    Ok(())
}
fn put32(b: &mut [u8], at: usize, v: u32) -> Res<()> {
    b.get_mut(at..at + 4)
        .ok_or(EINVAL)?
        .copy_from_slice(&v.to_le_bytes());
    Ok(())
}
fn put64(b: &mut [u8], at: usize, v: u64) -> Res<()> {
    b.get_mut(at..at + 8)
        .ok_or(EINVAL)?
        .copy_from_slice(&v.to_le_bytes());
    Ok(())
}
fn zeros(b: &[u8], start: usize, end: usize) -> Res<()> {
    if b.get(start..end).ok_or(EUCLEAN)?.iter().any(|v| *v != 0) {
        return Err(EUCLEAN);
    }
    Ok(())
}
fn common(d: &Desc, b: &mut [u8], magic: &[u8; 8]) -> Res<()> {
    if b.len() != BLOCK {
        return Err(EINVAL);
    }
    b.fill(0);
    b.get_mut(..8).ok_or(EINVAL)?.copy_from_slice(magic);
    put32(b, 8, VERSION)?;
    put64(b, 16, d.base)?;
    put64(b, 24, BYTES)?;
    put64(b, 32, d.volume_bytes)?;
    put64(b, 40, d.serial)?;
    put64(b, 48, d.number)?;
    put16(b, 56, d.sequence)
}
fn verify_common(d: &Desc, b: &[u8], magic: &[u8; 8]) -> Res<()> {
    if b.len() != BLOCK
        || b.get(..8).ok_or(EUCLEAN)? != magic
        || u32_at(b, 8)? != VERSION
        || u64_at(b, 16)? != d.base
        || u64_at(b, 24)? != BYTES
        || u64_at(b, 32)? != d.volume_bytes
        || u64_at(b, 40)? != d.serial
        || u64_at(b, 48)? != d.number
        || u16_at(b, 56)? != d.sequence
    {
        return Err(EUCLEAN);
    }
    zeros(b, 12, 16)?;
    zeros(b, 58, 64)
}
fn seal(b: &mut [u8]) -> Res<()> {
    let c = crc32c(b.get(..CRC_AT).ok_or(EINVAL)?);
    put32(b, CRC_AT, c)
}
fn sealed(b: &[u8]) -> Res<bool> {
    if b.len() != BLOCK {
        return Err(EINVAL);
    }
    Ok(u32_at(b, CRC_AT)? == crc32c(b.get(..CRC_AT).ok_or(EINVAL)?))
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct Tail {
    generation: u64,
    retired: u64,
}
fn tail_encode(d: &Desc, t: Tail, epoch: bool, b: &mut [u8]) -> Res<()> {
    common(d, b, if epoch { EPOCH_TAIL_MAGIC } else { TAIL_MAGIC })?;
    put64(b, 64, t.generation)?;
    put64(b, 72, t.retired)?;
    put32(b, 80, SLOTS as u32)?;
    put32(b, 84, MAX as u32)?;
    seal(b)
}
fn tail_decode(d: &Desc, epoch: bool, b: &[u8]) -> Res<Option<Tail>> {
    if !sealed(b)? {
        return Ok(None);
    }
    verify_common(d, b, if epoch { EPOCH_TAIL_MAGIC } else { TAIL_MAGIC })?;
    let t = Tail {
        generation: u64_at(b, 64)?,
        retired: u64_at(b, 72)?,
    };
    if t.generation == 0 || u32_at(b, 80)? != SLOTS as u32 || u32_at(b, 84)? != MAX as u32 {
        return Err(EUCLEAN);
    }
    zeros(b, 88, CRC_AT)?;
    Ok(Some(t))
}

#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct Record {
    pub seq: u64,
    pub owner: u64,
    pub owner_seq: u16,
    pub off: u64,
    pub len: u64,
    pub count: usize,
    targets: [u64; MAX],
    checks: [u32; MAX],
}
const EMPTY: Record = Record {
    seq: 0,
    owner: 0,
    owner_seq: 0,
    off: 0,
    len: 0,
    count: 0,
    targets: [0; MAX],
    checks: [0; MAX],
};
impl Record {
    pub(crate) fn plan(&self) -> Res<&[u64]> {
        self.targets.get(..self.count).ok_or(EUCLEAN)
    }
    fn validate(&self, d: &Desc) -> Res<()> {
        if self.seq == 0
            || self.owner < 16
            || self.owner == d.number
            || self.owner_seq == 0
            || self.len == 0
            || self.len > WORK as u64
            || self.count == 0
            || self.count > MAX
        {
            return Err(EUCLEAN);
        }
        let start = self.off & !(BLOCK as u64 - 1);
        let end = self
            .off
            .checked_add(self.len)
            .ok_or(OVERFLOW)?
            .checked_add(BLOCK as u64 - 1)
            .ok_or(OVERFLOW)?
            & !(BLOCK as u64 - 1);
        if end.checked_sub(start).ok_or(EUCLEAN)? != self.count as u64 * BLOCK as u64 {
            return Err(EUCLEAN);
        }
        let plan = self.plan()?;
        for (i, t) in plan.iter().enumerate() {
            d.target(*t)?;
            if plan.get(..i).ok_or(EUCLEAN)?.contains(t) {
                return Err(EUCLEAN);
            }
        }
        Ok(())
    }
    fn encode(&self, d: &Desc, b: &mut [u8]) -> Res<()> {
        self.encode_mode(d, None, b)
    }
    fn encode_mode(&self, d: &Desc, link: Option<EpochLink>, b: &mut [u8]) -> Res<()> {
        self.validate(d)?;
        if let Some(g) = link { g.validate(self.seq)?; }
        common(d, b, if link.is_some() { EPOCH_DATA_MAGIC } else { DATA_MAGIC })?;
        put64(b, 64, self.seq)?;
        put64(b, 72, self.owner)?;
        put16(b, 80, self.owner_seq)?;
        put64(b, 88, self.off)?;
        put64(b, 96, self.len)?;
        put32(b, 104, self.count as u32)?;
        if let Some(g) = link {
            put64(b, 108, g.first)?;
            put16(b, 116, g.index as u16)?;
            put16(b, 118, g.members as u16)?;
        }
        for (i, t) in self.plan()?.iter().enumerate() {
            let at = ITEMS_AT + ITEM_SIZE * i;
            put64(b, at, *t)?;
            put32(b, at + 8, *self.checks.get(i).ok_or(EUCLEAN)?)?;
        }
        seal(b)
    }
    fn decode(d: &Desc, b: &[u8], c: Marker) -> Res<Self> {
        Self::decode_mode(d, b, c, None)
    }
    fn decode_mode(d: &Desc, b: &[u8], c: Marker, link: Option<EpochLink>) -> Res<Self> {
        if !sealed(b)? || u32_at(b, CRC_AT)? != c.desc_crc {
            return Err(EUCLEAN);
        }
        verify_common(d, b, if link.is_some() { EPOCH_DATA_MAGIC } else { DATA_MAGIC })?;
        let mut r = EMPTY;
        r.seq = u64_at(b, 64)?;
        r.owner = u64_at(b, 72)?;
        r.owner_seq = u16_at(b, 80)?;
        r.off = u64_at(b, 88)?;
        r.len = u64_at(b, 96)?;
        r.count = u32_at(b, 104)? as usize;
        if r.seq != c.seq || r.count != c.count || r.count > MAX {
            return Err(EUCLEAN);
        }
        zeros(b, 82, 88)?;
        if let Some(g) = link {
            g.validate(r.seq)?;
            if u64_at(b, 108)? != g.first || u16_at(b, 116)? as usize != g.index ||
                u16_at(b, 118)? as usize != g.members { return Err(EUCLEAN); }
            zeros(b, 120, ITEMS_AT)?;
        } else { zeros(b, 108, ITEMS_AT)?; }
        for i in 0..r.count {
            let at = ITEMS_AT + ITEM_SIZE * i;
            *r.targets.get_mut(i).ok_or(EUCLEAN)? = u64_at(b, at)?;
            *r.checks.get_mut(i).ok_or(EUCLEAN)? = u32_at(b, at + 8)?;
            zeros(b, at + 12, at + 16)?;
        }
        zeros(b, ITEMS_AT + ITEM_SIZE * r.count, CRC_AT)?;
        r.validate(d)?;
        Ok(r)
    }
    fn validate_data(&self, data: &[u8]) -> Res<()> {
        if data.len() != self.count.checked_mul(BLOCK).ok_or(OVERFLOW)? {
            return Err(EINVAL);
        }
        for (i, chunk) in data.chunks_exact(BLOCK).enumerate() {
            if crc32c(chunk) != *self.checks.get(i).ok_or(EUCLEAN)? {
                return Err(EUCLEAN);
            }
        }
        Ok(())
    }
}
#[derive(Clone, Copy, Debug)]
struct Marker {
    seq: u64,
    count: usize,
    desc_crc: u32,
}
fn marker_encode(d: &Desc, c: Marker, b: &mut [u8]) -> Res<()> {
    common(d, b, COMMIT_MAGIC)?;
    put64(b, 64, c.seq)?;
    put32(b, 72, c.count as u32)?;
    put32(b, 76, c.desc_crc)?;
    seal(b)
}
fn marker_decode(d: &Desc, b: &[u8]) -> Res<Option<Marker>> {
    if !sealed(b)? {
        return Ok(None);
    }
    verify_common(d, b, COMMIT_MAGIC)?;
    let c = Marker {
        seq: u64_at(b, 64)?,
        count: u32_at(b, 72)? as usize,
        desc_crc: u32_at(b, 76)?,
    };
    if c.seq == 0 || c.count == 0 || c.count > MAX {
        return Err(EUCLEAN);
    }
    zeros(b, 80, CRC_AT)?;
    Ok(Some(c))
}

#[derive(Clone, Copy, Debug)]
struct EpochLink { first:u64, index:usize, members:usize }
impl EpochLink {
    fn validate(self, seq:u64)->Res<()> {
        if self.first==0 || self.members==0 || self.members>EPOCH_MAX || self.index>=self.members ||
            self.first.checked_add(self.index as u64)!=Some(seq) { return Err(EUCLEAN); }
        Ok(())
    }
}
#[derive(Clone, Copy, Debug)]
struct EpochCertificate { first:u64, members:usize, hashes:[u32;EPOCH_MAX] }
impl EpochCertificate {
    fn end(&self)->Res<u64>{self.first.checked_add((self.members as u64).checked_sub(1).ok_or(EUCLEAN)?).ok_or(OVERFLOW)}
    fn encode(&self,d:&Desc,b:&mut [u8])->Res<()> {
        if self.first==0 || self.members==0 || self.members>EPOCH_MAX {return Err(EINVAL);}
        self.end()?;
        common(d,b,EPOCH_COMMIT_MAGIC)?;
        put64(b,64,self.first)?;put32(b,72,self.members as u32)?;
        for (i,&hash) in self.hashes.get(..self.members).ok_or(EINVAL)?.iter().enumerate(){put32(b,80+i*4,hash)?;}
        seal(b)
    }
    fn decode(d:&Desc,b:&[u8])->Res<Option<Self>> {
        if !sealed(b)? {return Ok(None);}
        verify_common(d,b,EPOCH_COMMIT_MAGIC)?;
        let mut c=Self{first:u64_at(b,64)?,members:u32_at(b,72)? as usize,hashes:[0;EPOCH_MAX]};
        if c.first==0 || c.members==0 || c.members>EPOCH_MAX{return Err(EUCLEAN);}
        c.end()?;zeros(b,76,80)?;
        for (i,h) in c.hashes.get_mut(..c.members).ok_or(EUCLEAN)?.iter_mut().enumerate(){*h=u32_at(b,80+i*4)?;}
        zeros(b,80+c.members*4,CRC_AT)?;
        Ok(Some(c))
    }
}
/// C has copied each original caller input and independently proven the
/// exact ordinary mapping before constructing this borrowed member. A2
/// permits distinct owners but all group physical targets must be disjoint;
/// same owner still requires identical sequence and disjoint logical range.
pub(crate) struct EpochMember<'a> {
    pub owner:u64,pub owner_seq:u16,pub off:u64,pub len:u64,
    pub plan:&'a [u64],pub new_data:&'a [u8],
}
fn epoch_member_compatible(r:&Record, earlier:&[Record])->Res<()> {
    if earlier.is_empty(){return Ok(());}
    if r.off%BLOCK as u64!=0 || r.len!=r.count as u64*BLOCK as u64{return Err(EUCLEAN);}
    for p in earlier {
        if (p.owner==r.owner && p.owner_seq!=r.owner_seq) || p.off%BLOCK as u64!=0 ||
            p.len!=p.count as u64*BLOCK as u64 {return Err(EUCLEAN);}
        let old_end=p.off.checked_add(p.len).ok_or(OVERFLOW)?;
        let end=r.off.checked_add(r.len).ok_or(OVERFLOW)?;
        // Distinct regular files may have equal logical offsets. Their
        // physical ownership is independently proven at admission/replay;
        // reject every cross-member physical alias regardless of owner.
        if p.owner==r.owner && p.off<end && r.off<old_end{return Err(EUCLEAN);}
        for t in r.plan()? {if p.plan()?.contains(t){return Err(EUCLEAN);}}
    }
    Ok(())
}

// All fields are integers/arrays: all-zero C-owned state is representation
// valid. Initialize in place, not a multi-KiB Rust stack temporary.
pub(crate) struct State {
    pub desc: Desc,
    tail: Tail,
    tail_slot: usize,
    count: usize,
    skipped: u64,
    // Integer-only zero-initialized C-owned storage remains representation valid.
    epoch: bool,
    group_end: [bool; SLOTS],
    records: [Record; SLOTS],
}
impl State {
    #[cfg(test)]
    fn empty(d: Desc) -> Self {
        Self {
            desc: d,
            tail: Tail {
                generation: 0,
                retired: 0,
            },
            tail_slot: 0,
            count: 0,
            skipped: 0,
            epoch: false,
            group_end: [false; SLOTS],
            records: [EMPTY; SLOTS],
        }
    }
    pub(crate) fn pending(&self) -> Res<&[Record]> {
        self.records.get(..self.count).ok_or(EUCLEAN)
    }
    pub(crate) fn count(&self) -> usize {
        self.count
    }
    pub(crate) fn skipped(&self) -> u64 {
        self.skipped
    }

    pub(crate) fn open(
        &mut self,
        io: &mut impl Io,
        d: Desc,
        init: bool,
        scratch: &mut [u8],
    ) -> Res<()> {
        self.open_mode(io,d,init,false,scratch)
    }
    pub(crate) fn open_mode(
        &mut self,io:&mut impl Io,d:Desc,init:bool,epoch:bool,scratch:&mut [u8],
    )->Res<()> {
        d.check()?;
        if scratch.len() != BLOCK {
            return Err(EINVAL);
        }
        self.desc = d;
        self.count = 0;
        self.skipped = 0;
        self.epoch = epoch;
        self.group_end.fill(false);
        for r in &mut self.records {
            *r = EMPTY;
        }
        if init {
            // Explicit format only on entirely new zero log, never old format
            // reinterpretation or implicit recovery of failed initialization.
            for i in 0..(2 + SLOTS * SLOT_BLOCKS) {
                io.read(d.block(i)?, scratch)?;
                if scratch.iter().any(|x| *x != 0) {
                    return Err(EUCLEAN);
                }
            }
            for i in 0..2 {
                let t = Tail {
                    generation: (i + 1) as u64,
                    retired: 0,
                };
                tail_encode(&d, t, epoch, scratch)?;
                io.write(d.block(i)?, scratch)?;
                io.flush()?;
                self.tail = t;
                self.tail_slot = i;
            }
            return Ok(());
        }
        io.read(d.block(0)?, scratch)?;
        let a = tail_decode(&d, epoch, scratch)?;
        io.read(d.block(1)?, scratch)?;
        let b = tail_decode(&d, epoch, scratch)?;
        let (tail, i) = match (a, b) {
            (Some(a), Some(b)) => {
                let (old, new, i) = if a.generation.checked_add(1) == Some(b.generation) {
                    (a, b, 1)
                } else if b.generation.checked_add(1) == Some(a.generation) {
                    (b, a, 0)
                } else {
                    return Err(EUCLEAN);
                };
                if new.retired < old.retired || new.retired - old.retired > SLOTS as u64 {
                    return Err(EUCLEAN);
                }
                (new, i)
            }
            (Some(a), None) => (a, 0),
            (None, Some(b)) => (b, 1),
            (None, None) => return Err(EUCLEAN),
        };
        self.tail = tail;
        self.tail_slot = i;
        if epoch {self.load_epochs(io,&d,tail,scratch)?;} else {
        for i in 0..SLOTS {
            io.read(d.marker_at(i)?, scratch)?;
            let Some(c) = marker_decode(&d, scratch)? else {
                continue;
            };
            if slot(c.seq)? != i {
                return Err(EUCLEAN);
            }
            if c.seq <= tail.retired {
                continue;
            }
            let n = c.seq - tail.retired;
            if n > SLOTS as u64 {
                return Err(EUCLEAN);
            }
            io.read(d.desc_at(c.seq)?, scratch)?;
            let r = Record::decode(&d, scratch, c)?;
            // Validate every postimage before external allocation proof and
            // before a single home replay write.
            let payload = d.payload_at(c.seq)?;
            for k in 0..r.count {
                io.read(
                    payload
                        .checked_add(k as u64 * BLOCK as u64)
                        .ok_or(OVERFLOW)?,
                    scratch,
                )?;
                if crc32c(scratch) != *r.checks.get(k).ok_or(EUCLEAN)? {
                    return Err(EUCLEAN);
                }
            }
            let at = usize::try_from(n - 1).map_err(|_| OVERFLOW)?;
            let old = self.records.get_mut(at).ok_or(EUCLEAN)?;
            if old.seq != 0 {
                return Err(EUCLEAN);
            }
            *old = r;
            *self.group_end.get_mut(at).ok_or(EUCLEAN)?=true;
            self.count = self.count.max(at + 1);
        }
        }
        for (i, r) in self.pending()?.iter().enumerate() {
            if tail.retired.checked_add((i + 1) as u64) != Some(r.seq) {
                return Err(EUCLEAN);
            }
        }
        tail.generation
            .checked_add(self.count as u64)
            .ok_or(OVERFLOW)?;
        Ok(())
    }
    /// Scan every fixed marker slot; a missing/torn terminal certificate is
    /// uncommitted, a valid later/overlapping one or partial-retired epoch
    /// is corruption. Do not write any home block during this scan.
    fn load_epochs(&mut self,io:&mut impl Io,d:&Desc,tail:Tail,scratch:&mut [u8])->Res<()> {
        let limit=tail.retired.checked_add(SLOTS as u64).ok_or(OVERFLOW)?;
        // Avoid a SLOTS-sized full certificate stack array. Store only the
        // checked first-slot member count and sealed fingerprint, then reread
        // the exact selected cert in this unexposed exclusive attach. A second
        // read error or inconsistent cert fails closed before home replay.
        let mut members=[0u8;SLOTS];let mut fingerprints=[0u32;SLOTS];
        for i in 0..SLOTS {
            io.read(d.marker_at(i)?,scratch)?;
            let Some(c)=EpochCertificate::decode(d,scratch)? else {continue;};
            if slot(c.first)?!=i{return Err(EUCLEAN);}
            if c.first<=tail.retired {if c.end()?>tail.retired{return Err(EUCLEAN);}continue;}
            if c.end()?>limit{return Err(EUCLEAN);}
            let at=usize::try_from(c.first-tail.retired-1).map_err(|_|OVERFLOW)?;
            let v=members.get_mut(at).ok_or(EUCLEAN)?;
            if *v!=0{return Err(EUCLEAN);}*v=u8::try_from(c.members).map_err(|_|OVERFLOW)?;
            *fingerprints.get_mut(at).ok_or(EUCLEAN)?=u32_at(scratch,CRC_AT)?;
        }
        let mut at=0usize;
        while at<SLOTS {
            let n=*members.get(at).ok_or(EUCLEAN)? as usize;
            if n==0 {
                if members.get(at..).ok_or(EUCLEAN)?.iter().any(|&v|v!=0){return Err(EUCLEAN);}break;
            }
            let end=at.checked_add(n).ok_or(OVERFLOW)?;
            if end>SLOTS || members.get(at+1..end).ok_or(EUCLEAN)?.iter().any(|&v|v!=0){return Err(EUCLEAN);}
            let first=tail.retired.checked_add(at as u64).and_then(|v|v.checked_add(1)).ok_or(OVERFLOW)?;
            io.read(d.marker_at(slot(first)?)?,scratch)?;
            let c=EpochCertificate::decode(d,scratch)?.ok_or(EUCLEAN)?;
            if c.first!=first || c.members!=n || u32_at(scratch,CRC_AT)?!=*fingerprints.get(at).ok_or(EUCLEAN)?{return Err(EUCLEAN);}
            for i in 0..c.members {
                let seq=c.first.checked_add(i as u64).ok_or(OVERFLOW)?;
                io.read(d.desc_at(seq)?,scratch)?;
                let count=u32_at(scratch,104)? as usize;
                let link=EpochLink{first:c.first,index:i,members:c.members};
                let r=Record::decode_mode(d,scratch,Marker{seq,count,desc_crc:*c.hashes.get(i).ok_or(EUCLEAN)?},Some(link))?;
                let ix=at+i;
                if c.members>1 {epoch_member_compatible(&r,self.records.get(at..ix).ok_or(EUCLEAN)?)?;}
                let payload=d.payload_at(seq)?;
                for k in 0..r.count {
                    io.read(payload.checked_add(k as u64*BLOCK as u64).ok_or(OVERFLOW)?,scratch)?;
                    if crc32c(scratch)!=*r.checks.get(k).ok_or(EUCLEAN)?{return Err(EUCLEAN);}
                }
                *self.records.get_mut(ix).ok_or(EUCLEAN)?=r;
                *self.group_end.get_mut(ix).ok_or(EUCLEAN)?=i+1==c.members;
            }
            self.count=end;at=end;
        }
        Ok(())
    }
    /// Caller validates current ordinary mapping and independently computes
    /// exact plan. No home writes here. C retains mount failure latch on
    /// any attempted persistent error; never retry ambiguous append.
    pub(crate) fn append(
        &mut self,
        io: &mut impl Io,
        owner: u64,
        owner_seq: u16,
        off: u64,
        len: u64,
        plan: &[u64],
        new_data: &[u8],
        scratch: &mut [u8],
    ) -> Res<()> {
        if self.epoch || self.count >= SLOTS
            || scratch.len() != BLOCK
            || plan.len() > MAX
            || new_data.len() != plan.len().checked_mul(BLOCK).ok_or(OVERFLOW)?
        {
            return Err(EINVAL);
        }
        let seq = self
            .tail
            .retired
            .checked_add(self.count as u64)
            .and_then(|n| n.checked_add(1))
            .ok_or(OVERFLOW)?;
        self.tail
            .generation
            .checked_add(self.count as u64 + 1)
            .ok_or(OVERFLOW)?;
        let mut r = EMPTY;
        r.seq = seq;
        r.owner = owner;
        r.owner_seq = owner_seq;
        r.off = off;
        r.len = len;
        r.count = plan.len();
        r.targets
            .get_mut(..plan.len())
            .ok_or(EINVAL)?
            .copy_from_slice(plan);
        for (i, b) in new_data.chunks_exact(BLOCK).enumerate() {
            *r.checks.get_mut(i).ok_or(EINVAL)? = crc32c(b);
        }
        r.encode(&self.desc, scratch)?;
        let c = Marker {
            seq,
            count: r.count,
            desc_crc: u32_at(scratch, CRC_AT)?,
        };
        // Payload/descriptor fully durable before separate marker publication.
        io.write_record(self.desc.desc_at(seq)?, scratch, new_data)?;
        marker_encode(&self.desc, c, scratch)?;
        io.publish_redo_marker(self.desc.marker_at(slot(seq)?)?, scratch)?;
        *self.records.get_mut(self.count).ok_or(EUCLEAN)? = r;
        *self.group_end.get_mut(self.count).ok_or(EUCLEAN)?=true;
        self.count += 1;
        Ok(())
    }
    /// Fixed preallocated postimage cache: one bounded WORK window per
    /// physical log slot. Populate a not-live slot before durable append;
    /// record publication under the mount writer lock makes it visible.
    pub(crate) fn append_cached(
        &mut self,
        io: &mut impl Io,
        owner: u64,
        owner_seq: u16,
        off: u64,
        len: u64,
        plan: &[u64],
        new_data: &[u8],
        scratch: &mut [u8],
        cache: &mut [u8],
    ) -> Res<()> {
        if self.epoch {
            let member=EpochMember{owner,owner_seq,off,len,plan,new_data};
            return self.append_epoch_cached(io,&[member],scratch,cache);
        }
        if cache.len() != CACHE || self.count >= SLOTS || new_data.len() > WORK {
            return Err(EINVAL);
        }
        let seq = self
            .tail
            .retired
            .checked_add(self.count as u64)
            .and_then(|n| n.checked_add(1))
            .ok_or(OVERFLOW)?;
        let at = slot(seq)?.checked_mul(WORK).ok_or(OVERFLOW)?;
        let end = at.checked_add(new_data.len()).ok_or(OVERFLOW)?;
        cache
            .get_mut(at..end)
            .ok_or(EINVAL)?
            .copy_from_slice(new_data);
        self.append(io, owner, owner_seq, off, len, plan, new_data, scratch)
    }
    /// Preflight all members using bounded draft records *beyond* live count,
    /// and reserve their free cache slots. All payload writes complete before
    /// one group certificate, then publish the entire epoch to live overlay.
    /// C latches every persistent error; there is never a split retry.
    pub(crate) fn append_epoch_cached(&mut self,io:&mut impl Io,members:&[EpochMember<'_>],
        scratch:&mut [u8],cache:&mut [u8])->Res<()> {
        self.append_epoch_cached_bundled(io,members,scratch,cache,None)
    }
    /// A1b: pack only descriptors + postimages into one bounded completion
    /// batch across physical log slots. A large group uses its original
    /// per-member completion phases, selected before the first I/O. The
    /// marker is never a member of this batch: both durability edges remain.
    pub(crate) fn append_epoch_cached_bundled(&mut self,io:&mut impl Io,members:&[EpochMember<'_>],
        scratch:&mut [u8],cache:&mut [u8],bundle:Option<&mut [u8]>)->Res<()> {
        let n=members.len();let old=self.count;
        if !self.epoch || n==0 || n>EPOCH_MAX || old>SLOTS || n>SLOTS-old || cache.len()!=CACHE || scratch.len()!=BLOCK{return Err(EINVAL);}
        if bundle.as_ref().is_some_and(|b|b.len()!=WORK){return Err(EINVAL);}
        let total=members.iter().try_fold(n,|sum,m|sum.checked_add(m.plan.len()).ok_or(OVERFLOW))?;
        let first=self.tail.retired.checked_add(old as u64).and_then(|v|v.checked_add(1)).ok_or(OVERFLOW)?;
        let last=first.checked_add(n as u64-1).ok_or(OVERFLOW)?;
        last.checked_add(SLOTS as u64).ok_or(OVERFLOW)?;
        self.tail.generation.checked_add((old+n) as u64).ok_or(OVERFLOW)?;
        let mut cert=EpochCertificate{first,members:n,hashes:[0;EPOCH_MAX]};
        for (i,m) in members.iter().enumerate() {
            if m.plan.len()>MAX || m.new_data.len()!=m.plan.len().checked_mul(BLOCK).ok_or(OVERFLOW)? {return Err(EINVAL);}
            let mut r=EMPTY;
            r.seq=first.checked_add(i as u64).ok_or(OVERFLOW)?;r.owner=m.owner;r.owner_seq=m.owner_seq;r.off=m.off;r.len=m.len;r.count=m.plan.len();
            r.targets.get_mut(..r.count).ok_or(EINVAL)?.copy_from_slice(m.plan);
            for (j,b) in m.new_data.chunks_exact(BLOCK).enumerate(){*r.checks.get_mut(j).ok_or(EINVAL)?=crc32c(b);}
            if n>1 {epoch_member_compatible(&r,self.records.get(old..old+i).ok_or(EUCLEAN)?)?;}
            r.encode_mode(&self.desc,Some(EpochLink{first,index:i,members:n}),scratch)?;
            *cert.hashes.get_mut(i).ok_or(EUCLEAN)?=u32_at(scratch,CRC_AT)?;
            let at=slot(r.seq)?.checked_mul(WORK).ok_or(OVERFLOW)?;
            cache.get_mut(at..at.checked_add(m.new_data.len()).ok_or(OVERFLOW)?).ok_or(EINVAL)?.copy_from_slice(m.new_data);
            *self.records.get_mut(old+i).ok_or(EUCLEAN)?=r;
            *self.group_end.get_mut(old+i).ok_or(EUCLEAN)?=i+1==n;
        }
        if n>1&&io.multi_redo_spans(){
            // Use distinct initialized mount workspace for ALL descriptor
            // bytes; immutable live cache holds data. Nothing borrowed by
            // the checkpoint worker, no large stack buffer, no retention
            // beyond the synchronous completion callback.
            let work=bundle.ok_or(EINVAL)?;
            for i in 0..n {
                let r=self.records.get(old+i).ok_or(EUCLEAN)?;
                let d=work.get_mut(i*BLOCK..(i+1)*BLOCK).ok_or(EINVAL)?;
                r.encode_mode(&self.desc,Some(EpochLink{first,index:i,members:n}),d)?;
                if u32_at(d,CRC_AT)?!=*cert.hashes.get(i).ok_or(EUCLEAN)?{return Err(EUCLEAN);}
            }
            let mut spans=[super::journal::RedoSpan{off:0,descriptor:&[],payload:&[]};EPOCH_MAX];
            for i in 0..n {
                let r=self.records.get(old+i).ok_or(EUCLEAN)?;
                let data=self.cached_data(r,cache)?;r.validate_data(data)?;
                let d=work.get(i*BLOCK..(i+1)*BLOCK).ok_or(EUCLEAN)?;
                *spans.get_mut(i).ok_or(EUCLEAN)?=super::journal::RedoSpan{off:self.desc.desc_at(r.seq)?,descriptor:d,payload:data};
            }
            io.write_redo_spans(spans.get(..n).ok_or(EUCLEAN)?)?;
        }else if let Some(work)=bundle.filter(|_|n>1&&total<=MAX) {
            let mut offsets=[0u64;MAX];
            let mut used=0usize;
            for i in 0..n {
                let r=self.records.get(old+i).ok_or(EUCLEAN)?;
                r.encode_mode(&self.desc,Some(EpochLink{first,index:i,members:n}),scratch)?;
                if u32_at(scratch,CRC_AT)?!=*cert.hashes.get(i).ok_or(EUCLEAN)?{return Err(EUCLEAN);}
                let data=self.cached_data(r,cache)?;r.validate_data(data)?;
                let off=self.desc.desc_at(r.seq)?;
                let blocks=r.count.checked_add(1).ok_or(OVERFLOW)?;
                let end=used.checked_add(blocks).ok_or(OVERFLOW)?;
                if end>total{return Err(EUCLEAN);}
                for (j,p) in offsets.get_mut(used..end).ok_or(EUCLEAN)?.iter_mut().enumerate(){
                    *p=off.checked_add((j as u64).checked_mul(BLOCK as u64).ok_or(OVERFLOW)?).ok_or(OVERFLOW)?;
                }
                let start=used.checked_mul(BLOCK).ok_or(OVERFLOW)?;
                let mid=start.checked_add(BLOCK).ok_or(OVERFLOW)?;
                let limit=end.checked_mul(BLOCK).ok_or(OVERFLOW)?;
                let descriptor_out=work.get_mut(start..mid).ok_or(EUCLEAN)?;
                if descriptor_out.len()!=scratch.len(){return Err(EUCLEAN);}
                descriptor_out.copy_from_slice(scratch);
                let payload_out=work.get_mut(mid..limit).ok_or(EUCLEAN)?;
                if payload_out.len()!=data.len(){return Err(EUCLEAN);}
                payload_out.copy_from_slice(data);
                used=end;
            }
            if used!=total{return Err(EUCLEAN);}
            let plan=offsets.get(..used).ok_or(EUCLEAN)?;
            // Every address is an exact descriptor/payload slot block, never
            // a marker. Refuse any alias even on a ring wrap before I/O.
            for i in 0..used {
                let p=plan.get(i).ok_or(EUCLEAN)?;
                if plan.get(..i).ok_or(EUCLEAN)?.contains(p){return Err(EUCLEAN);}
            }
            io.write_blocks(plan,work.get(..used.checked_mul(BLOCK).ok_or(OVERFLOW)?).ok_or(EUCLEAN)?)?;
        }else{
            for i in 0..n {
                let r=self.records.get(old+i).ok_or(EUCLEAN)?;
                r.encode_mode(&self.desc,Some(EpochLink{first,index:i,members:n}),scratch)?;
                if u32_at(scratch,CRC_AT)?!=*cert.hashes.get(i).ok_or(EUCLEAN)?{return Err(EUCLEAN);}
                let data=self.cached_data(r,cache)?;r.validate_data(data)?;
                io.write_record(self.desc.desc_at(r.seq)?,scratch,data)?;
            }
        }
        cert.encode(&self.desc,scratch)?;
        io.publish_redo_marker(self.desc.marker_at(slot(first)?)?,scratch)?;
        self.count=old+n;Ok(())
    }
    fn cached_data<'a>(&self, r: &Record, cache: &'a [u8]) -> Res<&'a [u8]> {
        if cache.len() != CACHE {
            return Err(EINVAL);
        }
        let at = slot(r.seq)?.checked_mul(WORK).ok_or(OVERFLOW)?;
        let len = r.count.checked_mul(BLOCK).ok_or(OVERFLOW)?;
        cache
            .get(at..at.checked_add(len).ok_or(OVERFLOW)?)
            .ok_or(EIO)
    }
    /// Logical visible DATA bytes. Pending physical targets are exclusive
    /// proved ordinary DATA allocations and mapping cannot mutate while
    /// this mode is active. Raw I/O fallback never sees a changed log.
    /// No use for metadata or recovery: those continue raw Io::read.
    pub(crate) fn read_visible(
        &self,
        io: &mut impl Io,
        cache: &[u8],
        mut off: u64,
        mut out: &mut [u8],
    ) -> Res<()> {
        if cache.len() != CACHE
            || off.checked_add(out.len() as u64).ok_or(OVERFLOW)? > self.desc.volume_bytes
        {
            return Err(EINVAL);
        }
        while !out.is_empty() {
            let block = off & !(BLOCK as u64 - 1);
            let inner = usize::try_from(off - block).map_err(|_| OVERFLOW)?;
            let n = out.len().min(BLOCK - inner);
            let (part, rest) = out.split_at_mut(n);
            let mut found = false;
            for r in self.pending()?.iter().rev() {
                if let Some(i) = r.plan()?.iter().position(|t| *t == block) {
                    let all = self.cached_data(r, cache)?;
                    let start = i.checked_mul(BLOCK).ok_or(OVERFLOW)?;
                    let data = all
                        .get(start..start.checked_add(BLOCK).ok_or(OVERFLOW)?)
                        .ok_or(EIO)?;
                    if crc32c(data) != *r.checks.get(i).ok_or(EUCLEAN)? {
                        return Err(EUCLEAN);
                    }
                    part.copy_from_slice(data.get(inner..inner + n).ok_or(EIO)?);
                    found = true;
                    break;
                }
            }
            if !found {
                io.read(off, part)?;
            }
            out = rest;
            off = off.checked_add(n as u64).ok_or(OVERFLOW)?;
        }
        Ok(())
    }
    /// Background checkpoint with immutable already committed RAM
    /// postimages; each physical transaction finishes before the next,
    /// one durable home flush for the ordered prefix, then tail publication.
    /// If either phase fails, old durable tail and all records retained.
    pub(crate) fn checkpoint_cached(
        &mut self,
        io: &mut impl Io,
        cache: &[u8],
        scratch: &mut [u8],
        coalesce: bool,
    ) -> Res<()> {
        if cache.len() != CACHE || scratch.len() != BLOCK {
            return Err(EINVAL);
        }
        if self.count == 0 {
            return Ok(());
        }
        let skipped = self.write_cached_home(io, cache, coalesce)?;
        self.retire_prefix(io, scratch, self.count)?;
        self.skipped = self.skipped.saturating_add(skipped);
        Ok(())
    }

    /// Apply exactly this immutable pending prefix, and only its home
    /// blocks. No tail or cache-slot reuse; those require a separate
    /// retirement proof against the live serializer state.
    fn write_cached_home(&self, io: &mut impl Io, cache: &[u8], coalesce: bool) -> Res<u64> {
        if cache.len() != CACHE || self.count == 0 {
            return Err(EINVAL);
        }
        let mut skipped = 0u64;
        let records = self.pending()?;
        // Fail before even a first home write if any committed cached
        // postimage no longer matches its record. All durable log records
        // remain available independently until durable tail publication.
        for r in records {
            r.validate_data(self.cached_data(r, cache)?)?;
        }
        for (i, r) in records.iter().enumerate() {
            let mut covered = coalesce;
            if covered {
                // A whole older record may omit home I/O only if EVERY
                // distinct target has a newer complete postimage in this
                // same durable prefix. Partially shadowed records remain
                // ordered and fully written. No metadata or mapping change.
                for target in r.plan()? {
                    let mut newer = false;
                    for later in records.get(i + 1..).ok_or(EUCLEAN)? {
                        if later.plan()?.contains(target) {
                            newer = true;
                            break;
                        }
                    }
                    if !newer {
                        covered = false;
                        break;
                    }
                }
            }
            if covered {
                skipped = skipped.saturating_add(1);
                continue;
            }
            let data = self.cached_data(r, cache)?;
            io.write_blocks(r.plan()?, data)?;
        }
        io.flush()?;
        Ok(skipped)
    }

    fn retire_all(&mut self, io: &mut impl Io, scratch: &mut [u8]) -> Res<()> {
        if self.count == 0 {
            return Ok(());
        }
        self.retire_prefix(io, scratch, self.count)
    }
    fn retire_prefix(&mut self, io: &mut impl Io, scratch: &mut [u8], n: usize) -> Res<()> {
        if n == 0 || n > self.count || self.count > SLOTS || scratch.len() != BLOCK {
            return Err(EINVAL);
        }
        if self.epoch && self.group_end.get(n-1)!=Some(&true){return Err(EUCLEAN);}
        let last = self.pending()?.get(n - 1).ok_or(EUCLEAN)?.seq;
        let t = Tail {
            generation: self.tail.generation.checked_add(1).ok_or(OVERFLOW)?,
            retired: last,
        };
        let next = 1usize.checked_sub(self.tail_slot).ok_or(EUCLEAN)?;
        tail_encode(&self.desc, t, self.epoch, scratch)?;
        io.write(self.desc.block(next)?, scratch)?;
        io.flush()?;
        self.tail = t;
        self.tail_slot = next;
        // A retiring prefix owns its old slots until the durable tail.
        // Suffix metadata moves, physical cache windows remain seq-indexed.
        // Fixed bounded forward move avoids any dynamic-range panic path
        // after successful durable tail publication (kernel no_std).
        for i in 0..SLOTS {
            let src = i + n;
            self.records[i] = if src < SLOTS && src < self.count {
                self.records[src]
            } else { EMPTY };
            self.group_end[i] = src < SLOTS && src < self.count && self.group_end[src];
        }
        self.count -= n;
        Ok(())
    }
    /// M2 synchronous fast path: newly appended sole record has same
    /// immutable caller postimages, so no unnecessary log reread. Still
    /// both home and tail durability phases; later async layer moves these.
    pub(crate) fn checkpoint_one(
        &mut self,
        io: &mut impl Io,
        data: &[u8],
        scratch: &mut [u8],
    ) -> Res<()> {
        if self.epoch || self.count != 1 {
            return Err(EUCLEAN);
        }
        let r = self.pending()?.first().ok_or(EUCLEAN)?;
        r.validate_data(data)?;
        io.write_blocks(r.plan()?, data)?;
        io.flush()?;
        self.retire_all(io, scratch)
    }
    /// Recovery: *all* records independently proven by caller, already
    /// checked complete before replay; reread exact log bytes, apply each
    /// ordered record and wait all targets before next. Home flush before
    /// durable retirement. On error retain original tail/replay history.
    /// Recovery may follow a failed marker flush and warm remount without
    /// power loss. A complete record read from the coherent device cache is
    /// NOT necessarily stable. After open validated the entire pending log
    /// and the caller independently verified all current mappings, establish
    /// its durability before a single home write or slot reuse. The chosen
    /// retired tail can itself be cache-visible after failed tail flush:
    /// even count==0 must stabilize it before any formerly occupied slot can
    /// be overwritten. Otherwise a second cut can leave the durable older
    /// tail pointing at overwritten previously acknowledged descriptors.
    /// If this flush fails, no home/tail mutation or writer exposure. Cold
    /// reboot may already be stable; non-init recovery is conservative.
    pub(crate) fn recover_all(
        &mut self,
        io: &mut impl Io,
        work: &mut [u8],
        scratch: &mut [u8],
    ) -> Res<()> {
        if work.len() < WORK || scratch.len() != BLOCK {
            return Err(EINVAL);
        }
        io.flush()?;
        self.checkpoint_all(io, work, scratch)
    }

    /// Checkpoint already-durable records. A mount/recovery caller must
    /// use recover_all, not this stable-log-only helper.
    pub(crate) fn checkpoint_all(
        &mut self,
        io: &mut impl Io,
        work: &mut [u8],
        scratch: &mut [u8],
    ) -> Res<()> {
        if work.len() < WORK || scratch.len() != BLOCK {
            return Err(EINVAL);
        }
        if self.count == 0 {
            return Ok(());
        }
        for r in self.pending()? {
            let data = work
                .get_mut(..r.count.checked_mul(BLOCK).ok_or(OVERFLOW)?)
                .ok_or(EIO)?;
            io.read(self.desc.payload_at(r.seq)?, data)?;
            r.validate_data(data)?;
            io.write_blocks(r.plan()?, data)?;
        }
        io.flush()?;
        self.retire_all(io, scratch)
    }
}

/// Immutable bounded checkpoint copy, separately owned heap storage in
/// kernel C. No alias to live State or mutable live cache while doing I/O.
/// Capture/retirement are serialized with append/overlay; write_home may
/// execute concurrently with appends into the remaining free slots.
const FINAL_MAX: usize = SLOTS * MAX;
#[derive(Clone, Copy)]
struct HomeItem { target: u64, source: usize }
#[cfg(test)]
const EMPTY_HOME: HomeItem = HomeItem { target: 0, source: 0 };
pub(crate) struct Snapshot {
    state: State,
    ready: bool,
    complete: bool,
    skipped: u64,
    omitted: u64,
    batches: u64,
    // Fixed heap-owned workspace, never on a kernel stack. Entries are
    // exact source offsets in this snapshot's separate immutable cache.
    final_plan: [HomeItem; FINAL_MAX],
}
impl Snapshot {
    #[cfg(test)]
    fn empty(d: Desc) -> Self {
        Self { state: State::empty(d), ready: false, complete: false, skipped: 0,
            omitted: 0, batches: 0, final_plan: [EMPTY_HOME; FINAL_MAX] }
    }
    pub(crate) fn limit(&self) -> u64 { self.state.desc.volume_bytes }
    pub(crate) fn merged_omitted(&self) -> u64 { self.omitted }
    pub(crate) fn merged_batches(&self) -> u64 { self.batches }
    pub(crate) fn capture(&mut self, live: &State, cache: &[u8], owned: &mut [u8]) -> Res<()> {
        if self.ready || self.complete || cache.len() != CACHE || owned.len() != CACHE || live.count == 0 {
            return Err(EINVAL);
        }
        let records = live.pending()?;
        self.state.desc = live.desc;
        self.state.tail = live.tail;
        self.state.tail_slot = live.tail_slot;
        self.state.count = live.count;
        self.state.epoch=live.epoch;
        self.state.group_end.copy_from_slice(&live.group_end);
        self.state.records.copy_from_slice(&live.records);
        self.skipped = 0;
        self.omitted = 0;
        self.batches = 0;
        for r in records {
            let at = slot(r.seq)?.checked_mul(WORK).ok_or(OVERFLOW)?;
            let source = live.cached_data(r, cache)?;
            owned.get_mut(at..at.checked_add(source.len()).ok_or(OVERFLOW)?)
                .ok_or(EINVAL)?.copy_from_slice(source);
        }
        self.ready = true;
        Ok(())
    }
    /// No access to live state/cache here. The old durable tail stays
    /// valid; every captured record remains in the live ordered overlay.
    pub(crate) fn write_home(&mut self, io: &mut impl Io, owned: &[u8], coalesce: bool) -> Res<()> {
        if !self.ready || self.complete { return Err(EINVAL); }
        self.ready = false; // no retry of ambiguous I/O
        self.skipped = self.state.write_cached_home(io, owned, coalesce)?;
        self.complete = true;
        Ok(())
    }
    /// Optional final-postimage completion batches. Every complete record
    /// is CRC checked before *any* home I/O, even if entirely shadowed.
    /// Choose the newest prefix source per unique physical target; distinct
    /// final images commute. Sort the verified target plan, pack each ≤MAX
    /// batch into separate owned work, wait all and flush. Original log and
    /// live overlay remain intact until the exact durable prefix tail.
    pub(crate) fn write_home_merged(&mut self, io: &mut impl Io, owned: &[u8], work: &mut [u8]) -> Res<()> {
        if !self.ready || self.complete || owned.len()!=CACHE || work.len()!=WORK {
            return Err(EINVAL);
        }
        self.ready=false;
        let records=self.state.pending()?;
        if records.is_empty() {return Err(EINVAL);}
        let mut total=0usize;
        for r in records {
            r.validate_data(self.state.cached_data(r,owned)?)?;
            total=total.checked_add(r.count).ok_or(OVERFLOW)?;
        }
        if total==0 || total>FINAL_MAX {return Err(EUCLEAN);}
        // Hot-prefix fast path: when the newest entire record covers all
        // earlier targets, its exact verified plan and immutable source
        // order already suffice. No packing or sorting needed; existing
        // write_blocks sorts BH locks independently and preserves sources.
        let newest=records.last().ok_or(EUCLEAN)?;
        let newest_plan=newest.plan()?;
        let mut all_covered=true;
        for r in records.iter().take(records.len()-1) {
            for target in r.plan()? {
                if !newest_plan.contains(target) {all_covered=false;break;}
            }
            if !all_covered {break;}
        }
        if all_covered {
            io.write_blocks(newest_plan,self.state.cached_data(newest,owned)?)?;
            io.flush()?;
            self.skipped=(records.len()-1) as u64;
            self.omitted=(total-newest.count) as u64;
            self.batches=1;
            self.complete=true;
            return Ok(());
        }
        let mut n=0usize;let mut skipped=0u64;
        for r in records.iter().rev() {
            let base=slot(r.seq)?.checked_mul(WORK).ok_or(OVERFLOW)?;
            let mut selected=0usize;
            for (i,&target) in r.plan()?.iter().enumerate() {
                if self.final_plan.get(..n).ok_or(EUCLEAN)?.iter().any(|e|e.target==target) {continue;}
                let source=base.checked_add(i.checked_mul(BLOCK).ok_or(OVERFLOW)?).ok_or(OVERFLOW)?;
                owned.get(source..source.checked_add(BLOCK).ok_or(OVERFLOW)?).ok_or(EUCLEAN)?;
                *self.final_plan.get_mut(n).ok_or(EUCLEAN)?=HomeItem{target,source};
                n+=1;selected+=1;
            }
            if selected==0 {skipped=skipped.saturating_add(1);}
        }
        if n==0 || n>total {return Err(EUCLEAN);}
        // Bounded insertion sort, no heap allocation or generic sorting
        // stack; all source/target checks precede persistent writes.
        for i in 1..n {
            let item=*self.final_plan.get(i).ok_or(EUCLEAN)?;
            let mut j=i;
            while j>0 {
                let prev=*self.final_plan.get(j-1).ok_or(EUCLEAN)?;
                if prev.target<=item.target {break;}
                *self.final_plan.get_mut(j).ok_or(EUCLEAN)?=prev;
                j-=1;
            }
            *self.final_plan.get_mut(j).ok_or(EUCLEAN)?=item;
        }
        let sorted=self.final_plan.get(..n).ok_or(EUCLEAN)?;
        if sorted.windows(2).any(|p|p[0].target>=p[1].target) {return Err(EUCLEAN);}
        let mut plan=[0u64;MAX];let mut batches=0u64;
        for chunk in sorted.chunks(MAX) {
            for (i,item) in chunk.iter().enumerate() {
                let at=i.checked_mul(BLOCK).ok_or(OVERFLOW)?;
                *plan.get_mut(i).ok_or(EUCLEAN)?=item.target;
                work.get_mut(at..at.checked_add(BLOCK).ok_or(OVERFLOW)?).ok_or(EUCLEAN)?
                    .copy_from_slice(owned.get(item.source..item.source.checked_add(BLOCK).ok_or(OVERFLOW)?).ok_or(EUCLEAN)?);
            }
            io.write_blocks(plan.get(..chunk.len()).ok_or(EUCLEAN)?,
                work.get(..chunk.len().checked_mul(BLOCK).ok_or(OVERFLOW)?).ok_or(EUCLEAN)?)?;
            batches=batches.saturating_add(1);
        }
        io.flush()?;
        self.skipped=skipped;
        self.omitted=(total-n) as u64;
        self.batches=batches;
        self.complete=true;
        Ok(())
    }
    /// Match exact prefix after concurrency, never retire a newer suffix.
    /// Called only under live serializer, after successful home flush.
    pub(crate) fn retire(&mut self, live: &mut State, io: &mut impl Io, scratch: &mut [u8]) -> Res<()> {
        let count = self.state.count;
        if self.ready || !self.complete || count == 0 || live.desc != self.state.desc ||
            live.tail != self.state.tail || live.tail_slot != self.state.tail_slot || live.epoch!=self.state.epoch ||
            live.group_end.get(..count)!=self.state.group_end.get(..count) ||
            live.pending()?.get(..count) != Some(self.state.pending()?) {
            return Err(EUCLEAN);
        }
        self.complete = false; // never repeat an attempted tail publication
        live.retire_prefix(io, scratch, count)?;
        live.skipped = live.skipped.saturating_add(self.skipped);
        Ok(())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{collections::BTreeMap, vec, vec::Vec};
    #[derive(Clone, Copy, Debug)]
    enum Cut {
        Before,
        After,
        Torn,
    }
    #[derive(Clone)]
    struct Sim {
        live: BTreeMap<u64, Vec<u8>>,
        durable: BTreeMap<u64, Vec<u8>>,
        step: usize,
        fail: Option<(usize, Cut)>,
    }
    impl Sim {
        fn new() -> Self {
            Self {
                live: BTreeMap::new(),
                durable: BTreeMap::new(),
                step: 0,
                fail: None,
            }
        }
        fn cut(&mut self) -> Option<Cut> {
            self.step += 1;
            match self.fail {
                Some((n, c)) if n == self.step => Some(c),
                _ => None,
            }
        }
        fn crash(mut self) -> Self {
            self.live = self.durable.clone();
            self.step = 0;
            self.fail = None;
            self
        }
        fn block(&self, off: u64) -> Vec<u8> {
            self.durable
                .get(&off)
                .cloned()
                .unwrap_or_else(|| vec![0; BLOCK])
        }
    }
    impl Io for Sim {
        fn read(&mut self, off: u64, b: &mut [u8]) -> Res<()> {
            for (i, c) in b.chunks_mut(BLOCK).enumerate() {
                if let Some(data) = self.live.get(&(off + i as u64 * BLOCK as u64)) {
                    c.copy_from_slice(&data[..c.len()]);
                } else {
                    c.fill(0);
                }
            }
            Ok(())
        }
        fn write(&mut self, off: u64, b: &[u8]) -> Res<()> {
            assert_eq!(b.len(), BLOCK);
            match self.cut() {
                Some(Cut::Before) => Err(EIO),
                Some(Cut::After) => {
                    self.live.insert(off, b.to_vec());
                    self.durable.insert(off, b.to_vec());
                    Err(EIO)
                }
                Some(Cut::Torn) => {
                    let mut old = self.block(off);
                    old[..BLOCK / 2].copy_from_slice(&b[..BLOCK / 2]);
                    self.live.insert(off, old.clone());
                    self.durable.insert(off, old);
                    Err(EIO)
                }
                None => {
                    self.live.insert(off, b.to_vec());
                    Ok(())
                }
            }
        }
        fn flush(&mut self) -> Res<()> {
            match self.cut() {
                Some(Cut::Before) => Err(EIO),
                Some(Cut::After) | Some(Cut::Torn) => {
                    self.durable = self.live.clone();
                    Err(EIO)
                }
                None => {
                    self.durable = self.live.clone();
                    Ok(())
                }
            }
        }
    }
    fn desc() -> Desc {
        Desc {
            base: 8 * 1024 * 1024,
            volume_bytes: 16 * 1024 * 1024,
            serial: 123,
            number: 80,
            sequence: 1,
        }
    }
    const A: u64 = 64 * 1024;
    const B: u64 = 128 * 1024;
    const C: u64 = 192 * 1024;
    fn seed() -> Sim {
        let d = desc();
        let mut io = Sim::new();
        let mut j = State::empty(d);
        let mut b = vec![0; BLOCK];
        j.open(&mut io, d, true, &mut b).unwrap();
        io.crash()
    }
    fn open(io: &mut Sim) -> State {
        let mut j = State::empty(desc());
        let mut scratch = vec![0; BLOCK];
        j.open(io, desc(), false, &mut scratch).unwrap();
        j
    }
    fn append(j: &mut State, io: &mut impl Io, plan: &[u64], v: u8) -> Res<()> {
        j.append(
            io,
            90,
            1,
            0,
            (plan.len() * BLOCK) as u64,
            plan,
            &vec![v; plan.len() * BLOCK],
            &mut vec![0; BLOCK],
        )
    }
    fn settle(mut io: Sim) -> Sim {
        io = io.crash();
        let mut j = open(&mut io);
        j.checkpoint_all(&mut io, &mut vec![0; WORK], &mut vec![0; BLOCK])
            .unwrap();
        let mut io = io.crash();
        assert_eq!(open(&mut io).count(), 0);
        io
    }
    fn want(io: &Sim, a: u8, b: u8, c: u8) {
        assert_eq!(io.block(A), vec![a; BLOCK]);
        assert_eq!(io.block(B), vec![b; BLOCK]);
        assert_eq!(io.block(C), vec![c; BLOCK]);
    }
    #[test]
    fn redo_two_barriers_then_home_checkpoint_and_wrap() {
        let mut io = seed();
        let mut j = open(&mut io);
        append(&mut j, &mut io, &[A, B], 1).unwrap();
        want(&io, 0, 0, 0);
        append(&mut j, &mut io, &[B, C], 2).unwrap();
        want(&io, 0, 0, 0);
        io = settle(io);
        want(&io, 1, 2, 2);
        for round in 3..6u8 {
            let mut j = open(&mut io);
            for _ in 0..SLOTS {
                append(&mut j, &mut io, &[A], round).unwrap();
            }
            assert!(append(&mut j, &mut io, &[C], 9).is_err());
            io = settle(io);
            want(&io, round, 2, 2);
        }
        let mut j = open(&mut io);
        append(&mut j, &mut io, &[A], 10).unwrap();
        j.checkpoint_one(&mut io, &vec![10; BLOCK], &mut vec![0; BLOCK])
            .unwrap();
        want(&io, 10, 2, 2);
    }
    #[test]
    fn redo_cut_each_append_and_checkpoint_with_prior_ack() {
        let mut base = seed();
        let mut j = open(&mut base);
        append(&mut j, &mut base, &[A, B], 1).unwrap();
        let base = base.crash();
        let mut r = base.clone();
        let mut j = open(&mut r);
        append(&mut j, &mut r, &[B, C], 2).unwrap();
        let n = r.step;
        for step in 1..=n {
            for cut in [Cut::Before, Cut::After, Cut::Torn] {
                let mut io = base.clone();
                io.fail = Some((step, cut));
                let mut j = open(&mut io);
                assert!(append(&mut j, &mut io, &[B, C], 2).is_err());
                want(&io, 0, 0, 0);
                let out = settle(io);
                assert_eq!(out.block(A), vec![1; BLOCK]);
                if out.block(B) == vec![1; BLOCK] {
                    want(&out, 1, 1, 0);
                } else {
                    want(&out, 1, 2, 2);
                }
            }
        }
        let both = r.crash();
        let mut refio = both.clone();
        let mut j = open(&mut refio);
        j.checkpoint_all(&mut refio, &mut vec![0; WORK], &mut vec![0; BLOCK])
            .unwrap();
        for step in 1..=refio.step {
            for cut in [Cut::Before, Cut::After, Cut::Torn] {
                let mut io = both.clone();
                io.fail = Some((step, cut));
                let mut j = open(&mut io);
                assert!(j
                    .checkpoint_all(&mut io, &mut vec![0; WORK], &mut vec![0; BLOCK])
                    .is_err());
                let out = settle(io);
                want(&out, 1, 2, 2);
            }
        }
    }
    #[test]
    fn redo_cached_overlay_newest_partial_and_checkpoint_order() {
        let mut io = seed();
        let mut j = open(&mut io);
        let mut cache = vec![0; CACHE];
        let mut scratch = vec![0; BLOCK];
        j.append_cached(
            &mut io,
            90,
            1,
            0,
            2 * BLOCK as u64,
            &[A, B],
            &vec![1; 2 * BLOCK],
            &mut scratch,
            &mut cache,
        )
        .unwrap();
        j.append_cached(
            &mut io,
            90,
            1,
            0,
            2 * BLOCK as u64,
            &[B, C],
            &vec![2; 2 * BLOCK],
            &mut scratch,
            &mut cache,
        )
        .unwrap();
        want(&io, 0, 0, 0);
        let mut out = vec![0; 33];
        j.read_visible(&mut io, &cache, B + 5, &mut out).unwrap();
        assert_eq!(out, vec![2; 33]);
        j.read_visible(&mut io, &cache, A + 5, &mut out).unwrap();
        assert_eq!(out, vec![1; 33]);
        j.read_visible(&mut io, &cache, 32 * 1024, &mut out)
            .unwrap();
        assert_eq!(out, vec![0; 33]);
        j.checkpoint_cached(&mut io, &cache, &mut scratch, false)
            .unwrap();
        want(&io, 1, 2, 2);
        assert_eq!(j.count(), 0);
    }
    #[test]
    fn redo_checkpoint_coalesces_only_wholly_shadowed_and_all_cuts() {
        let mut io = seed();
        let mut j = open(&mut io);
        let mut cache = vec![0; CACHE];
        let mut scratch = vec![0; BLOCK];
        for (plan, v) in [(&[A, B][..], 1), (&[A, B][..], 2), (&[B, C][..], 3)] {
            j.append_cached(
                &mut io,
                90,
                1,
                0,
                2 * BLOCK as u64,
                plan,
                &vec![v; 2 * BLOCK],
                &mut scratch,
                &mut cache,
            )
            .unwrap();
        }
        // Only first record wholly superseded; second still owns A.
        let base = io.clone().crash();
        let mut completed = base.clone();
        let mut tested = open(&mut completed);
        tested
            .checkpoint_cached(&mut completed, &cache, &mut scratch, true)
            .unwrap();
        want(&completed, 2, 3, 3);
        assert_eq!(tested.skipped(), 1);
        assert_eq!(completed.step, 7); // 4 whole home + flush + tail + flush
        for step in 1..=completed.step {
            for cut in [Cut::Before, Cut::After, Cut::Torn] {
                let mut d = base.clone();
                d.fail = Some((step, cut));
                let mut t = open(&mut d);
                assert!(t
                    .checkpoint_cached(&mut d, &cache, &mut scratch, true)
                    .is_err());
                assert_eq!(t.skipped(), 0);
                let out = settle(d);
                want(&out, 2, 3, 3);
            }
        }
        // All earlier images for identical span skipped, final full image.
        let mut io = seed();
        let mut j = open(&mut io);
        let mut cache = vec![0; CACHE];
        for v in [4, 5, 6] {
            j.append_cached(
                &mut io,
                90,
                1,
                0,
                2 * BLOCK as u64,
                &[A, B],
                &vec![v; 2 * BLOCK],
                &mut scratch,
                &mut cache,
            )
            .unwrap();
        }
        let mut io = io.crash();
        let mut j = open(&mut io);
        j.checkpoint_cached(&mut io, &cache, &mut scratch, true)
            .unwrap();
        want(&io, 6, 6, 0);
        assert_eq!(j.skipped(), 2);
        assert_eq!(io.step, 5);
    }
    struct PartialBatch<'a> {
        sim: &'a mut Sim,
        mask: u64,
    }
    impl Io for PartialBatch<'_> {
        fn read(&mut self, off: u64, b: &mut [u8]) -> Res<()> {
            self.sim.read(off, b)
        }
        fn write(&mut self, off: u64, b: &[u8]) -> Res<()> {
            self.sim.write(off, b)
        }
        fn flush(&mut self) -> Res<()> {
            self.sim.flush()
        }
        fn write_record(&mut self, off: u64, desc: &[u8], data: &[u8]) -> Res<()> {
            for (i, chunk) in core::iter::once(desc)
                .chain(data.chunks_exact(BLOCK))
                .enumerate()
            {
                if self.mask & (1 << i) != 0 {
                    let at = off + i as u64 * BLOCK as u64;
                    self.sim.live.insert(at, chunk.to_vec());
                    self.sim.durable.insert(at, chunk.to_vec());
                }
            }
            Err(EIO)
        }
    }
    #[test]
    fn redo_batched_payload_nonprefix_completion_never_publishes_marker() {
        let mut io = seed();
        let mut j = open(&mut io);
        append(&mut j, &mut io, &[A, B], 1).unwrap();
        let base = io.crash();
        for mask in 0..8u64 {
            let mut d = base.clone();
            let mut j = open(&mut d);
            let mut batch = PartialBatch { sim: &mut d, mask };
            assert_eq!(
                j.append(
                    &mut batch,
                    90,
                    1,
                    0,
                    2 * BLOCK as u64,
                    &[B, C],
                    &vec![2; 2 * BLOCK],
                    &mut vec![0; BLOCK]
                ),
                Err(EIO)
            );
            want(&d, 0, 0, 0);
            let out = settle(d);
            want(&out, 1, 1, 0);
        }
    }
    fn cached(j: &mut State, io: &mut impl Io, cache: &mut [u8], plan: &[u64], value: u8) {
        j.append_cached(io, 90, 1, 0, (plan.len()*BLOCK) as u64, plan,
                        &vec![value; plan.len()*BLOCK], &mut vec![0;BLOCK], cache).unwrap();
    }
    struct Interleave<'a> {
        io: &'a mut Sim, live: &'a mut State, cache: &'a mut [u8], step: usize, fire: usize,
    }
    impl Interleave<'_> {
        fn event(&mut self) {
            self.step += 1;
            if self.step == self.fire {
                cached(self.live, self.io, self.cache, &[B,C], 3);
                let mut out = vec![0;BLOCK];
                self.live.read_visible(self.io, self.cache, B, &mut out).unwrap();
                assert_eq!(out,vec![3;BLOCK]);
            }
        }
    }
    impl Io for Interleave<'_> {
        fn read(&mut self, off:u64, buf:&mut [u8])->Res<()> {self.io.read(off,buf)}
        fn write(&mut self, off:u64, buf:&[u8])->Res<()> {self.event();self.io.write(off,buf)}
        fn flush(&mut self)->Res<()> {self.event();self.io.flush()}
    }
    #[test]
    fn redo_snapshot_interleaved_append_prefix_retire_and_overlay() {
        // Suffix append before each of two physical home writes, the
        // home flush, or after the flush, while old prefix is still live.
        for fire in 1..=4 {
            let mut io=seed();let mut live=open(&mut io);
            let mut cache=vec![0;CACHE];let mut owned=vec![0;CACHE];
            cached(&mut live,&mut io,&mut cache,&[A,B],1);
            cached(&mut live,&mut io,&mut cache,&[A,B],2);
            let mut snap=Snapshot::empty(desc());assert_eq!(snap.limit(),desc().volume_bytes);
            snap.capture(&live,&cache,&mut owned).unwrap();
            assert!(snap.retire(&mut live,&mut io,&mut vec![0;BLOCK]).is_err());
            {
                let mut interleave=Interleave{io:&mut io,live:&mut live,cache:&mut cache,step:0,fire};
                snap.write_home(&mut interleave,&owned,true).unwrap();
                assert_eq!(interleave.step,3);
            }
            if fire==4 {cached(&mut live,&mut io,&mut cache,&[B,C],3);}
            assert_eq!(live.count(),3);assert_eq!(live.tail.retired,0);want(&io,2,2,0);
            let mut visible=vec![0;BLOCK];
            live.read_visible(&mut io,&cache,B,&mut visible).unwrap();assert_eq!(visible,vec![3;BLOCK]);
            snap.retire(&mut live,&mut io,&mut vec![0;BLOCK]).unwrap();
            assert_eq!(live.count(),1);assert_eq!(live.pending().unwrap()[0].seq,3);
            assert_eq!(live.tail.retired,2);assert_eq!(live.skipped(),1);
            live.read_visible(&mut io,&cache,B,&mut visible).unwrap();assert_eq!(visible,vec![3;BLOCK]);
            want(&settle(io.clone()),2,3,3);
            // Prefix slots now reusable, still-live suffix must survive
            // absolute ring wrap and retain its newest block until drain.
            for _ in 1..SLOTS {cached(&mut live,&mut io,&mut cache,&[A],4);}
            assert_eq!(live.count(),SLOTS);
            live.checkpoint_cached(&mut io,&cache,&mut vec![0;BLOCK],true).unwrap();
            want(&io,4,3,3);assert_eq!(open(&mut io).count(),0);
        }
    }
    #[test]
    fn redo_snapshot_all_home_and_tail_cuts_with_durable_suffix() {
        for step in 1..=5 {
            for cut in [Cut::Before,Cut::After,Cut::Torn] {
                let mut io=seed();let mut live=open(&mut io);
                let mut cache=vec![0;CACHE];let mut owned=vec![0;CACHE];
                cached(&mut live,&mut io,&mut cache,&[A,B],1);
                cached(&mut live,&mut io,&mut cache,&[A,B],2);
                let mut snap=Snapshot::empty(desc());snap.capture(&live,&cache,&mut owned).unwrap();
                cached(&mut live,&mut io,&mut cache,&[B,C],3);
                io.step=0;io.fail=Some((step,cut));
                let rc=snap.write_home(&mut io,&owned,true);
                let rc=rc.and_then(|_|snap.retire(&mut live,&mut io,&mut vec![0;BLOCK]));
                assert_eq!(rc,Err(EIO));assert_eq!(live.count(),3);assert_eq!(live.tail.retired,0);
                let before=io.step;
                assert!(snap.write_home(&mut io,&owned,true).is_err());
                assert!(snap.retire(&mut live,&mut io,&mut vec![0;BLOCK]).is_err());
                assert_eq!(io.step,before);want(&settle(io),2,3,3);
            }
        }
    }
    #[test]
    fn redo_snapshot_never_retires_stale_prefix() {
        let mut io=seed();let mut live=open(&mut io);
        let mut cache=vec![0;CACHE];let mut owned=vec![0;CACHE];
        cached(&mut live,&mut io,&mut cache,&[A],1);
        let mut snap=Snapshot::empty(desc());snap.capture(&live,&cache,&mut owned).unwrap();
        assert!(snap.capture(&live,&cache,&mut owned).is_err());
        snap.write_home(&mut io,&owned,true).unwrap();
        live.checkpoint_cached(&mut io,&cache,&mut vec![0;BLOCK],true).unwrap();
        cached(&mut live,&mut io,&mut cache,&[A],2);let before=io.step;
        assert_eq!(snap.retire(&mut live,&mut io,&mut vec![0;BLOCK]),Err(EUCLEAN));
        assert_eq!(io.step,before);assert_eq!(live.count(),1);assert_eq!(live.tail.retired,1);
        want(&settle(io),2,0,0);
    }

    #[test]
    fn redo_snapshot_full_ring_retains_prefix_until_durable_retire() {
        let mut io=seed();let mut live=open(&mut io);
        let mut cache=vec![0;CACHE];let mut owned=vec![0;CACHE];
        for value in 1..=SLOTS/2 {cached(&mut live,&mut io,&mut cache,&[A],value as u8);}
        let mut snap=Snapshot::empty(desc());snap.capture(&live,&cache,&mut owned).unwrap();
        for value in SLOTS/2+1..=SLOTS {cached(&mut live,&mut io,&mut cache,&[B],value as u8);}
        let before=io.step;
        assert_eq!(live.append_cached(&mut io,90,1,0,BLOCK as u64,&[C],&vec![9;BLOCK],&mut vec![0;BLOCK],&mut cache),Err(EINVAL));
        assert_eq!(io.step,before);assert_eq!(live.count(),SLOTS);
        snap.write_home(&mut io,&owned,true).unwrap();
        // Home flush alone has not freed the captured prefix slots.
        let before=io.step;
        assert_eq!(live.append_cached(&mut io,90,1,0,BLOCK as u64,&[C],&vec![9;BLOCK],&mut vec![0;BLOCK],&mut cache),Err(EINVAL));
        assert_eq!(io.step,before);
        snap.retire(&mut live,&mut io,&mut vec![0;BLOCK]).unwrap();
        assert_eq!(live.count(),SLOTS/2);assert_eq!(live.tail.retired,(SLOTS/2) as u64);
        cached(&mut live,&mut io,&mut cache,&[C],99);
        want(&settle(io),(SLOTS/2) as u8,SLOTS as u8,99);
    }

    struct CountBatches<'a> { io: &'a mut Sim, batches: Vec<Vec<u64>> }
    impl Io for CountBatches<'_> {
        fn read(&mut self,off:u64,buf:&mut[u8])->Res<()>{self.io.read(off,buf)}
        fn write(&mut self,off:u64,buf:&[u8])->Res<()>{self.io.write(off,buf)}
        fn flush(&mut self)->Res<()>{self.io.flush()}
        fn write_blocks(&mut self,plan:&[u64],buf:&[u8])->Res<()>{
            assert!(plan.len()<=MAX && plan.iter().enumerate().all(|(i,t)|!plan[..i].contains(t)));
            assert_eq!(buf.len(),plan.len()*BLOCK);self.batches.push(plan.to_vec());
            for (&target,bytes) in plan.iter().zip(buf.chunks_exact(BLOCK)) {self.io.write(target,bytes)?;}
            Ok(())
        }
    }
    #[test]
    fn redo_merged_latest_postimages_and_concurrent_suffix() {
        assert!(core::mem::size_of::<Snapshot>()<=65536);
        let mut io=seed();let mut live=open(&mut io);let mut cache=vec![0;CACHE];
        let mut owned=vec![0;CACHE];let mut work=vec![0;WORK];
        cached(&mut live,&mut io,&mut cache,&[B,A],1);
        cached(&mut live,&mut io,&mut cache,&[C,B],2);
        cached(&mut live,&mut io,&mut cache,&[C],3);
        let mut snap=Snapshot::empty(desc());snap.capture(&live,&cache,&mut owned).unwrap();
        cached(&mut live,&mut io,&mut cache,&[A],4);
        {let mut counted=CountBatches{io:&mut io,batches:vec![]};snap.write_home_merged(&mut counted,&owned,&mut work).unwrap();
         assert_eq!(counted.batches,vec![vec![A,B,C]]);}
        assert_eq!(snap.merged_omitted(),2);assert_eq!(snap.merged_batches(),1);
        want(&io,1,2,3);assert_eq!(live.count(),4);assert_eq!(live.tail.retired,0);
        snap.retire(&mut live,&mut io,&mut vec![0;BLOCK]).unwrap();
        assert_eq!(live.count(),1);assert_eq!(live.tail.retired,3);assert_eq!(live.skipped(),0);
        want(&settle(io),4,2,3);
    }
    #[test]
    fn redo_merged_all_home_and_tail_cuts_with_suffix() {
        for step in 1..=6 {for cut in [Cut::Before,Cut::After,Cut::Torn] {
            let mut io=seed();let mut live=open(&mut io);let mut cache=vec![0;CACHE];
            let mut owned=vec![0;CACHE];let mut work=vec![0;WORK];
            cached(&mut live,&mut io,&mut cache,&[A,B],1);
            cached(&mut live,&mut io,&mut cache,&[B,C],2);
            cached(&mut live,&mut io,&mut cache,&[C],3);
            let mut snap=Snapshot::empty(desc());snap.capture(&live,&cache,&mut owned).unwrap();
            cached(&mut live,&mut io,&mut cache,&[A],4);
            io.step=0;io.fail=Some((step,cut));
            let rc=snap.write_home_merged(&mut io,&owned,&mut work).and_then(|_|snap.retire(&mut live,&mut io,&mut vec![0;BLOCK]));
            assert_eq!(rc,Err(EIO));assert_eq!(live.count(),4);assert_eq!(live.tail.retired,0);
            want(&settle(io),4,2,3);
        }}
    }
    #[test]
    fn redo_merged_bounded_full_unique_plan_and_shadowed_crc() {
        let mut io=seed();let mut live=open(&mut io);let mut cache=vec![0;CACHE];
        let mut owned=vec![0;CACHE];let mut work=vec![0;WORK];
        for r in 0..SLOTS {
            let targets:[u64;MAX]=core::array::from_fn(|i| A+((r*MAX+i)*BLOCK) as u64);
            cached(&mut live,&mut io,&mut cache,&targets,(r+1) as u8);
        }
        let mut snap=Snapshot::empty(desc());snap.capture(&live,&cache,&mut owned).unwrap();
        {let mut counted=CountBatches{io:&mut io,batches:vec![]};snap.write_home_merged(&mut counted,&owned,&mut work).unwrap();
         assert_eq!(counted.batches.len(),SLOTS);assert!(counted.batches.iter().all(|p|p.len()==MAX));}
        assert_eq!(snap.merged_omitted(),0);assert_eq!(snap.merged_batches(),SLOTS as u64);
        snap.retire(&mut live,&mut io,&mut vec![0;BLOCK]).unwrap();
        for i in 0..FINAL_MAX {assert_eq!(io.block(A+(i*BLOCK) as u64),vec![(i/MAX+1) as u8;BLOCK]);}
        cached(&mut live,&mut io,&mut cache,&[A],9);cached(&mut live,&mut io,&mut cache,&[A],10);
        snap.capture(&live,&cache,&mut owned).unwrap();let older=live.pending().unwrap()[0].seq;
        owned[slot(older).unwrap()*WORK]^=1;let before=io.step;
        assert_eq!(snap.write_home_merged(&mut io,&owned,&mut work),Err(EUCLEAN));
        assert_eq!(io.step,before);assert_eq!(live.count(),2);
        assert_eq!(settle(io).block(A),vec![10;BLOCK]);
    }

    #[test]
    fn redo_merged_direct_newest_covers_all_without_packing() {
        let mut io=seed();let mut live=open(&mut io);let mut cache=vec![0;CACHE];
        let mut owned=vec![0;CACHE];let mut work=vec![0x99;WORK];
        cached(&mut live,&mut io,&mut cache,&[A],1);
        cached(&mut live,&mut io,&mut cache,&[B,A],2);
        let mut snap=Snapshot::empty(desc());snap.capture(&live,&cache,&mut owned).unwrap();
        {let mut counted=CountBatches{io:&mut io,batches:vec![]};snap.write_home_merged(&mut counted,&owned,&mut work).unwrap();
         assert_eq!(counted.batches,vec![vec![B,A]]);}
        assert_eq!(work,vec![0x99;WORK]);assert_eq!(snap.merged_omitted(),1);assert_eq!(snap.merged_batches(),1);
        snap.retire(&mut live,&mut io,&mut vec![0;BLOCK]).unwrap();
        assert_eq!(live.skipped(),1);want(&io,2,2,0);
    }

    // Model the Linux PREFLUSH/FUA contract as the same two ordered
    // persistence edges, not one unordered flush. The concrete kernel
    // override must wait successful payload completions before calling it.
    struct FuaContract<'a> { io: &'a mut Sim, calls: usize }
    impl Io for FuaContract<'_> {
        fn read(&mut self,off:u64,buf:&mut[u8])->Res<()>{self.io.read(off,buf)}
        fn write(&mut self,off:u64,buf:&[u8])->Res<()>{self.io.write(off,buf)}
        fn flush(&mut self)->Res<()>{self.io.flush()}
        fn publish_redo_marker(&mut self,off:u64,marker:&[u8])->Res<()> {
            assert_eq!(self.io.step,3); // descriptor + two completed payload writes
            self.calls+=1;
            self.io.flush()?;
            self.io.write(off,marker)?;
            self.io.flush()
        }
    }
    #[test]
    fn redo_marker_fua_contract_all_payload_preflush_marker_postflush_cuts() {
        for step in 1..=6 {for cut in [Cut::Before,Cut::After,Cut::Torn] {
            let mut io=seed();let mut live=open(&mut io);io.step=0;io.fail=Some((step,cut));
            {let mut f=FuaContract{io:&mut io,calls:0};
             assert_eq!(append(&mut live,&mut f,&[A,B],1),Err(EIO));
             assert_eq!(f.calls,usize::from(step>=4));}
            assert_eq!(live.count(),0);want(&io,0,0,0);
            let mut crashed=io.clone().crash();let count=open(&mut crashed).count();
            assert!(count<=1);let recovered=settle(io);
            want(&recovered,count as u8,count as u8,0);
        }}
        let mut io=seed();let mut live=open(&mut io);io.step=0;
        {let mut f=FuaContract{io:&mut io,calls:0};append(&mut live,&mut f,&[A,B],1).unwrap();assert_eq!(f.calls,1);}
        assert_eq!(io.step,6);want(&io,0,0,0);want(&settle(io),1,1,0);
    }


    fn epoch_seed()->Sim {
        let d=desc();let mut io=Sim::new();let mut j=State::empty(d);let mut scratch=vec![0;BLOCK];
        j.open_mode(&mut io,d,true,true,&mut scratch).unwrap();io.crash()
    }
    fn epoch_open(io:&mut Sim)->Res<State>{
        let mut j=State::empty(desc());j.open_mode(io,desc(),false,true,&mut vec![0;BLOCK])?;Ok(j)
    }
    fn epoch_pair(j:&mut State,io:&mut impl Io,cache:&mut [u8],x:u8,y:u8)->Res<()> {
        let a=vec![x;BLOCK];let c=vec![y;BLOCK];let p=[A];let q=[C];
        let m=[EpochMember{owner:90,owner_seq:1,off:0,len:BLOCK as u64,plan:&p,new_data:&a},
            EpochMember{owner:90,owner_seq:1,off:2*BLOCK as u64,len:BLOCK as u64,plan:&q,new_data:&c}];
        j.append_epoch_cached(io,&m,&mut vec![0;BLOCK],cache)
    }
    fn epoch_settle(io:Sim)->Sim{
        let mut io=io.crash();let mut j=epoch_open(&mut io).unwrap();j.checkpoint_all(&mut io,&mut vec![0;WORK],&mut vec![0;BLOCK]).unwrap();
        let mut io=io.crash();assert_eq!(epoch_open(&mut io).unwrap().count(),0);io
    }
    #[test]
    fn redo_epoch_pair_one_certificate_v3_incompatible_and_exact_raw_replay(){
        let mut io=epoch_seed();let mut j=epoch_open(&mut io).unwrap();let mut cache=vec![0;CACHE];
        epoch_pair(&mut j,&mut io,&mut cache,4,7).unwrap();assert_eq!(j.count(),2);assert_eq!(&j.group_end[..2],&[false,true]);want(&io,0,0,0);
        let c=EpochCertificate::decode(&desc(),&io.block(desc().marker_at(0).unwrap())).unwrap().unwrap();assert_eq!(c.first,1);assert_eq!(c.members,2);
        assert_eq!(EpochCertificate::decode(&desc(),&io.block(desc().marker_at(1).unwrap())).unwrap().is_none(),true);
        let mut wrong=State::empty(desc());assert!(wrong.open(&mut io,desc(),false,&mut vec![0;BLOCK]).is_err());
        let settled=epoch_settle(io);want(&settled,4,0,7);
        let mut old=seed();assert!(epoch_open(&mut old).is_err());
    }
    #[test]
    fn redo_epoch_pair_all_append_persistence_cuts_whole_group_or_none(){
        let mut base=epoch_seed();let mut p=epoch_open(&mut base).unwrap();cached(&mut p,&mut base,&mut vec![0;CACHE],&[B],3);let base=base.crash();
        let mut complete=base.clone();let mut j=epoch_open(&mut complete).unwrap();complete.step=0;epoch_pair(&mut j,&mut complete,&mut vec![0;CACHE],8,9).unwrap();let steps=complete.step;
        let mut ambiguous=0;
        for step in 1..=steps {for cut in [Cut::Before,Cut::After,Cut::Torn]{
            let mut io=base.clone();let mut j=epoch_open(&mut io).unwrap();io.step=0;io.fail=Some((step,cut));assert!(epoch_pair(&mut j,&mut io,&mut vec![0;CACHE],8,9).is_err());assert_eq!(j.count(),1);
            let mut io=io.crash();let j=epoch_open(&mut io).unwrap();let count=j.count();assert!(count==1||count==3);
            let io=epoch_settle(io);if count==1{want(&io,0,3,0);}else{ambiguous+=1;want(&io,8,3,9);}
        }}assert!(ambiguous>0);
    }
    #[test]
    fn redo_epoch_group_boundary_partial_retire_and_malformed_compatibility_refuse(){
        let mut io=epoch_seed();let mut j=epoch_open(&mut io).unwrap();let mut cache=vec![0;CACHE];epoch_pair(&mut j,&mut io,&mut cache,4,7).unwrap();let step=io.step;
        assert!(j.retire_prefix(&mut io,&mut vec![0;BLOCK],1).is_err());assert_eq!(step,io.step);assert_eq!(j.count(),2);
        let data=vec![1;BLOCK];let p=[A];let members=[EpochMember{owner:90,owner_seq:1,off:0,len:BLOCK as u64,plan:&p,new_data:&data},EpochMember{owner:90,owner_seq:1,off:2*BLOCK as u64,len:BLOCK as u64,plan:&p,new_data:&data}];
        assert!(j.append_epoch_cached(&mut io,&members,&mut vec![0;BLOCK],&mut cache).is_err());assert_eq!(step,io.step);assert_eq!(j.count(),2);
        let mut split=io.clone().crash();let mut b=vec![0;BLOCK];tail_encode(&desc(),Tail{generation:3,retired:1},true,&mut b).unwrap();split.durable.insert(desc().block(0).unwrap(),b.clone());split.live.insert(desc().block(0).unwrap(),b);assert!(epoch_open(&mut split).is_err());
        cached(&mut j,&mut io,&mut cache,&[B],3);let mut gap=io.crash();gap.live.insert(desc().marker_at(0).unwrap(),vec![0;BLOCK]);gap.durable.insert(desc().marker_at(0).unwrap(),vec![0;BLOCK]);assert!(epoch_open(&mut gap).is_err());
    }
    #[test]
    fn redo_epoch_snapshot_durable_suffix_whole_boundary_and_wrap(){
        let mut io=epoch_seed();let mut j=epoch_open(&mut io).unwrap();let mut cache=vec![0;CACHE];epoch_pair(&mut j,&mut io,&mut cache,4,7).unwrap();
        let mut snap=Snapshot::empty(desc());let mut owned=vec![0;CACHE];snap.capture(&j,&cache,&mut owned).unwrap();cached(&mut j,&mut io,&mut cache,&[B],3);
        snap.write_home(&mut io,&owned,true).unwrap();snap.retire(&mut j,&mut io,&mut vec![0;BLOCK]).unwrap();assert_eq!(j.tail.retired,2);assert_eq!(j.count(),1);
        for i in 0..(SLOTS-2)/2{epoch_pair(&mut j,&mut io,&mut cache,10+i as u8,20+i as u8).unwrap();}assert_eq!(j.count(),SLOTS-1);assert!(epoch_pair(&mut j,&mut io,&mut cache,90,91).is_err());
        let mut io=io.crash();let mut j=epoch_open(&mut io).unwrap();assert_eq!(j.tail.retired,2);assert_eq!(j.count(),SLOTS-1);j.checkpoint_all(&mut io,&mut vec![0;WORK],&mut vec![0;BLOCK]).unwrap();want(&io,10+((SLOTS-2)/2-1) as u8,3,20+((SLOTS-2)/2-1) as u8);
    }

    // The test adapter can complete log blocks in reverse order; an EIO
    // doesn't cancel the remaining already-submitted blocks. The actual
    // C buffer-head helper also waits every submitted completion on failure.
    struct EpochBundleIo<'a>{io:&'a mut Sim,batches:usize,records:usize,reverse:bool,last:Vec<u64>}
    impl Io for EpochBundleIo<'_>{
        fn read(&mut self,off:u64,b:&mut [u8])->Res<()>{self.io.read(off,b)}
        fn write(&mut self,off:u64,b:&[u8])->Res<()>{self.io.write(off,b)}
        fn flush(&mut self)->Res<()>{self.io.flush()}
        fn write_record(&mut self,off:u64,d:&[u8],b:&[u8])->Res<()>{self.records+=1;self.io.write_record(off,d,b)}
        fn write_blocks(&mut self,plan:&[u64],b:&[u8])->Res<()>{
            assert!(plan.len()<=MAX);assert_eq!(plan.len()*BLOCK,b.len());
            self.batches+=1;self.last=plan.to_vec();let mut result=Ok(());
            for i in 0..plan.len(){
                let j=if self.reverse{plan.len()-1-i}else{i};
                if let Err(e)=self.io.write(plan[j],&b[j*BLOCK..(j+1)*BLOCK]){result=Err(e);}
            }
            result
        }
    }
    fn epoch_pair_bundled(j:&mut State,io:&mut impl Io,cache:&mut [u8],x:u8,y:u8)->Res<()>{
        let a=vec![x;BLOCK];let c=vec![y;BLOCK];let p=[A];let q=[C];
        let m=[EpochMember{owner:90,owner_seq:1,off:0,len:BLOCK as u64,plan:&p,new_data:&a},
            EpochMember{owner:90,owner_seq:1,off:2*BLOCK as u64,len:BLOCK as u64,plan:&q,new_data:&c}];
        j.append_epoch_cached_bundled(io,&m,&mut vec![0;BLOCK],cache,Some(&mut vec![0;WORK]))
    }
    #[test]
    fn redo_epoch_bundle_forward_reverse_all_cuts_no_partial_publication(){
        let mut base=epoch_seed();let mut j=epoch_open(&mut base).unwrap();cached(&mut j,&mut base,&mut vec![0;CACHE],&[B],3);let base=base.crash();
        for reverse in [false,true]{
            let mut complete=base.clone();let mut j=epoch_open(&mut complete).unwrap();complete.step=0;
            {let mut q=EpochBundleIo{io:&mut complete,batches:0,records:0,reverse,last:vec![]};
             epoch_pair_bundled(&mut j,&mut q,&mut vec![0;CACHE],8,9).unwrap();
             assert_eq!((q.batches,q.records),(1,0));
             assert_eq!(q.last,vec![desc().desc_at(2).unwrap(),desc().desc_at(2).unwrap()+BLOCK as u64,desc().desc_at(3).unwrap(),desc().desc_at(3).unwrap()+BLOCK as u64]);}
            assert_eq!(complete.step,7);assert_eq!(j.count(),3);want(&complete,0,0,0);want(&epoch_settle(complete),8,3,9);
            let mut ambiguous=0;
            for step in 1..=7{for cut in [Cut::Before,Cut::After,Cut::Torn]{
                let mut io=base.clone();let mut j=epoch_open(&mut io).unwrap();io.step=0;io.fail=Some((step,cut));
                {let mut q=EpochBundleIo{io:&mut io,batches:0,records:0,reverse,last:vec![]};
                 assert_eq!(epoch_pair_bundled(&mut j,&mut q,&mut vec![0;CACHE],8,9),Err(EIO));
                 assert_eq!((q.batches,q.records),(1,0));}
                assert_eq!(j.count(),1);let mut io=io.crash();let count=epoch_open(&mut io).unwrap().count();
                assert!(count==1||count==3);let io=epoch_settle(io);
                if count==1{want(&io,0,3,0);}else{ambiguous+=1;want(&io,8,3,9);}
            }}assert!(ambiguous>0);
        }
    }
    #[test]
    fn redo_epoch_bundle_exact_max_and_large_fallback_before_io(){
        for len in [15usize,16]{
            let mut io=epoch_seed();let mut j=epoch_open(&mut io).unwrap();
            let a=vec![4;len*BLOCK];let b=vec![7;len*BLOCK];
            let p:Vec<u64>=(0..len).map(|i|256*1024+i as u64*BLOCK as u64).collect();
            let q:Vec<u64>=(0..len).map(|i|512*1024+i as u64*BLOCK as u64).collect();
            let m=[EpochMember{owner:90,owner_seq:1,off:0,len:a.len() as u64,plan:&p,new_data:&a},
                EpochMember{owner:90,owner_seq:1,off:a.len() as u64,len:b.len() as u64,plan:&q,new_data:&b}];
            {let mut qio=EpochBundleIo{io:&mut io,batches:0,records:0,reverse:true,last:vec![]};
             j.append_epoch_cached_bundled(&mut qio,&m,&mut vec![0;BLOCK],&mut vec![0;CACHE],Some(&mut vec![0;WORK])).unwrap();
             if len==15{assert_eq!((qio.batches,qio.records,qio.last.len()),(1,0,MAX));}else{assert_eq!((qio.batches,qio.records),(0,2));}}
            assert_eq!(j.count(),2);let c=EpochCertificate::decode(&desc(),&io.block(desc().marker_at(0).unwrap())).unwrap().unwrap();assert_eq!(c.members,2);
            let io=epoch_settle(io);for off in p{assert_eq!(io.block(off),vec![4;BLOCK]);}for off in q{assert_eq!(io.block(off),vec![7;BLOCK]);}
        }
    }
    #[test]
    fn redo_epoch_bundle_ring_wrap_nonmonotonic_plan_same_certificate(){
        let mut io=epoch_seed();let mut j=epoch_open(&mut io).unwrap();let mut cache=vec![0;CACHE];
        for i in 0..SLOTS-1{cached(&mut j,&mut io,&mut cache,&[B],(i+1) as u8);}
        j.checkpoint_cached(&mut io,&cache,&mut vec![0;BLOCK],true).unwrap();assert_eq!(j.tail.retired,(SLOTS-1) as u64);
        {let mut q=EpochBundleIo{io:&mut io,batches:0,records:0,reverse:true,last:vec![]};
         epoch_pair_bundled(&mut j,&mut q,&mut cache,8,9).unwrap();assert_eq!(q.batches,1);assert!(q.last[2]<q.last[0]);}
        let c=EpochCertificate::decode(&desc(),&io.block(desc().marker_at(SLOTS-1).unwrap())).unwrap().unwrap();assert_eq!((c.first,c.members),(SLOTS as u64,2));
        let io=epoch_settle(io);want(&io,8,(SLOTS-1) as u8,9);
    }

    // Reopen with no power loss after failed final marker flush. The full
    // valid certificate is in the device's live read view, but not stable.
    // Replaying it without a pre-home flush can leave a partly updated home
    // with no certificate after the next actual power cut.
    fn volatile_marker_fixture(epoch: bool) -> Sim {
        let mut io = if epoch { epoch_seed() } else { seed() };
        let mut control = io.clone();
        let mut j = if epoch { epoch_open(&mut control).unwrap() } else { open(&mut control) };
        control.step = 0;
        if epoch {
            epoch_pair(&mut j,&mut control,&mut vec![0; CACHE], 8, 9).unwrap();
        } else {
            append(&mut j,&mut control,&[A,C],8).unwrap();
        }
        let last = control.step;
        let mut j = if epoch { epoch_open(&mut io).unwrap() } else { open(&mut io) };
        io.step = 0;
        io.fail = Some((last, Cut::Before));
        let result = if epoch {
            epoch_pair(&mut j,&mut io,&mut vec![0; CACHE], 8, 9)
        } else {
            append(&mut j,&mut io,&[A,C],8)
        };
        assert_eq!(result,Err(EIO));
        assert_eq!(j.count(),0);
        let marker=desc().marker_at(0).unwrap();
        assert_ne!(io.live.get(&marker),io.durable.get(&marker));
        want(&io,0,0,0);
        io.fail=None;
        io
    }

    #[test]
    fn redo_warm_recovery_persists_visible_marker_before_home_or_fails_untouched() {
        let mut cuts=0;
        for epoch in [false,true] {
            let base=volatile_marker_fixture(epoch);
            let expected_count=if epoch {2}else{1};

            // Contract witness: stable-log-only checkpoint_all is unsafe
            // for a warm open with no recovery barrier. This is precisely
            // why actual attach must take the recover_all entrypoint.
            let mut witness=base.clone();
            let mut r=if epoch {epoch_open(&mut witness).unwrap()}else{open(&mut witness)};
            assert_eq!(r.count(),expected_count);
            witness.step=0;witness.fail=Some((1,Cut::After));
            assert_eq!(r.checkpoint_all(&mut witness,&mut vec![0;WORK],&mut vec![0;BLOCK]),Err(EIO));
            let mut witness=witness.crash();
            let r=if epoch {epoch_open(&mut witness).unwrap()}else{open(&mut witness)};
            assert_eq!(r.count(),0);
            want(&witness,8,0,0); // complete unacknowledged epoch lost with partial home

            let mut complete=base.clone();
            let mut r=if epoch {epoch_open(&mut complete).unwrap()}else{open(&mut complete)};
            assert_eq!(r.count(),expected_count);
            complete.step=0;
            r.recover_all(&mut complete,&mut vec![0;WORK],&mut vec![0;BLOCK]).unwrap();
            let steps=complete.step;
            want(&complete,8,0,if epoch{9}else{8});

            for step in 1..=steps {
                for cut in [Cut::Before,Cut::After,Cut::Torn] {
                    cuts+=1;
                    let mut io=base.clone();
                    let mut r=if epoch {epoch_open(&mut io).unwrap()}else{open(&mut io)};
                    io.step=0;io.fail=Some((step,cut));
                    assert_eq!(r.recover_all(&mut io,&mut vec![0;WORK],&mut vec![0;BLOCK]),Err(EIO));
                    if step==1 {
                        want(&io,0,0,0); // failed replay barrier: never any home mutation
                    }
                    let mut io=io.crash();
                    let mut r=if epoch {epoch_open(&mut io).unwrap()}else{open(&mut io)};
                    if step==1 && matches!(cut,Cut::Before) {
                        assert_eq!(r.count(),0);
                        want(&io,0,0,0);
                    } else {
                        r.recover_all(&mut io,&mut vec![0;WORK],&mut vec![0;BLOCK]).unwrap();
                        want(&io,8,0,if epoch{9}else{8});
                    }
                }
            }

            // Every non-init attach, even empty, stabilizes the selected retired tail.
            let mut clean=if epoch {epoch_seed()}else{seed()};
            let mut r=if epoch {epoch_open(&mut clean).unwrap()}else{open(&mut clean)};
            let step=clean.step;
            r.recover_all(&mut clean,&mut vec![0;WORK],&mut vec![0;BLOCK]).unwrap();
            assert_eq!(clean.step,step+1);
        }
        std::println!("warm recovery recuts={cuts}");
    }

    #[test]
    fn redo_warm_empty_tail_must_stabilize_before_slot_reuse_and_recut(){
        let mut cuts=0;
        for epoch in [false,true] {
            let mut io=if epoch{epoch_seed()}else{seed()};let mut j=if epoch{epoch_open(&mut io).unwrap()}else{open(&mut io)};
            let mut cache=vec![0;CACHE];
            for i in 0..SLOTS {cached(&mut j,&mut io,&mut cache,&[A],i as u8+1);}
            assert_eq!(j.count(),SLOTS);let base=io.crash();
            let mut control=base.clone();let mut j=if epoch{epoch_open(&mut control).unwrap()}else{open(&mut control)};
            j.checkpoint_all(&mut control,&mut vec![0;WORK],&mut vec![0;BLOCK]).unwrap();let last=control.step;
            assert_eq!(j.tail.retired,SLOTS as u64);assert_eq!(j.count(),0);
            let mut volatile=base.clone();let mut j=if epoch{epoch_open(&mut volatile).unwrap()}else{open(&mut volatile)};
            volatile.fail=Some((last,Cut::Before));
            assert_eq!(j.checkpoint_all(&mut volatile,&mut vec![0;WORK],&mut vec![0;BLOCK]),Err(EIO));
            assert_eq!(volatile.block(A),vec![SLOTS as u8;BLOCK]);
            let tail=desc().block(0).unwrap();assert_ne!(volatile.live.get(&tail),volatile.durable.get(&tail));
            volatile.fail=None;volatile.step=0;
            // Old guard skipped flush on an empty warm open. Next append
            // reuses slot1; a durable descriptor cut destroys the older
            // tail's only replayable acknowledged record, causing EUCLEAN.
            let mut witness=volatile.clone();let mut j=if epoch{epoch_open(&mut witness).unwrap()}else{open(&mut witness)};
            assert_eq!(j.count(),0);assert_eq!(j.tail.retired,SLOTS as u64);
            j.checkpoint_all(&mut witness,&mut vec![0;WORK],&mut vec![0;BLOCK]).unwrap();assert_eq!(witness.step,0);
            witness.fail=Some((1,Cut::After));
            assert_eq!(j.append_cached(&mut witness,90,1,0,BLOCK as u64,&[B],&vec![99;BLOCK],&mut vec![0;BLOCK],&mut cache),Err(EIO));
            let mut witness=witness.crash();let mut bad=State::empty(desc());
            assert_eq!(bad.open_mode(&mut witness,desc(),false,epoch,&mut vec![0;BLOCK]),Err(EUCLEAN));
            assert_eq!(witness.block(A),vec![SLOTS as u8;BLOCK]);
            // Guard failure must refuse mount before any further mutation.
            for cut in [Cut::Before,Cut::After,Cut::Torn] {
                cuts+=1;let mut io=volatile.clone();let mut j=if epoch{epoch_open(&mut io).unwrap()}else{open(&mut io)};
                io.fail=Some((1,cut));assert_eq!(j.recover_all(&mut io,&mut vec![0;WORK],&mut vec![0;BLOCK]),Err(EIO));assert_eq!(io.step,1);
                let mut io=io.crash();let mut j=if epoch{epoch_open(&mut io).unwrap()}else{open(&mut io)};
                assert!(j.count()==0||j.count()==SLOTS);j.recover_all(&mut io,&mut vec![0;WORK],&mut vec![0;BLOCK]).unwrap();want(&io,SLOTS as u8,0,0);
            }
            // Every cut of a next reused-slot append after the new guard
            // retains previous ACKed home and allows complete old/new recovery.
            let mut test=volatile.clone();let mut j=if epoch{epoch_open(&mut test).unwrap()}else{open(&mut test)};
            j.recover_all(&mut test,&mut vec![0;WORK],&mut vec![0;BLOCK]).unwrap();assert_eq!(test.step,1);
            j.append_cached(&mut test,90,1,0,BLOCK as u64,&[B],&vec![99;BLOCK],&mut vec![0;BLOCK],&mut cache).unwrap();let last=test.step;
            for step in 2..=last {for cut in [Cut::Before,Cut::After,Cut::Torn]{
                cuts+=1;let mut io=volatile.clone();let mut j=if epoch{epoch_open(&mut io).unwrap()}else{open(&mut io)};
                j.recover_all(&mut io,&mut vec![0;WORK],&mut vec![0;BLOCK]).unwrap();assert_eq!(io.step,1);
                io.fail=Some((step,cut));assert_eq!(j.append_cached(&mut io,90,1,0,BLOCK as u64,&[B],&vec![99;BLOCK],&mut vec![0;BLOCK],&mut cache),Err(EIO));
                let mut io=io.crash();let mut j=if epoch{epoch_open(&mut io).unwrap()}else{open(&mut io)};
                let n=j.count();assert!(n<=1);j.recover_all(&mut io,&mut vec![0;WORK],&mut vec![0;BLOCK]).unwrap();want(&io,SLOTS as u8,if n==1{99}else{0},0);
            }}
        }
        assert_eq!(cuts,36);std::println!("warm empty retired-tail recovery/reuse recuts={cuts}");
    }

    fn epoch_distinct_owner_pair(j:&mut State,io:&mut impl Io,cache:&mut [u8])->Res<()> {
        let pa=[A];let pb=[C];
        let a=vec![51;BLOCK];let b=vec![73;BLOCK];
        let members=[
            EpochMember{owner:90,owner_seq:1,off:0,len:BLOCK as u64,plan:&pa,new_data:&a},
            EpochMember{owner:91,owner_seq:7,off:0,len:BLOCK as u64,plan:&pb,new_data:&b},
        ];
        j.append_epoch_cached(io,&members,&mut vec![0;BLOCK],cache)
    }

    #[test]
    fn redo_epoch_distinct_owners_same_logical_range_exact_certificate_and_cuts() {
        let mut io=epoch_seed();let mut j=epoch_open(&mut io).unwrap();
        let mut cache=vec![0;CACHE];
        cached(&mut j,&mut io,&mut cache,&[B],3);
        let base=io.crash();
        let mut complete=base.clone();let mut j=epoch_open(&mut complete).unwrap();
        complete.step=0;epoch_distinct_owner_pair(&mut j,&mut complete,&mut vec![0;CACHE]).unwrap();
        let steps=complete.step;
        assert_eq!(j.count(),3);
        assert_eq!((j.pending().unwrap()[1].owner,j.pending().unwrap()[1].owner_seq),(90,1));
        assert_eq!((j.pending().unwrap()[2].owner,j.pending().unwrap()[2].owner_seq),(91,7));
        assert_eq!(j.pending().unwrap()[1].off,j.pending().unwrap()[2].off);
        let mut io=complete.crash();let mut j=epoch_open(&mut io).unwrap();
        assert_eq!(j.count(),3);
        j.recover_all(&mut io,&mut vec![0;WORK],&mut vec![0;BLOCK]).unwrap();
        want(&io,51,3,73);
        let mut cuts=0;
        for step in 1..=steps {for cut in [Cut::Before,Cut::After,Cut::Torn]{
            cuts+=1;let mut io=base.clone();let mut j=epoch_open(&mut io).unwrap();
            io.step=0;io.fail=Some((step,cut));
            assert!(epoch_distinct_owner_pair(&mut j,&mut io,&mut vec![0;CACHE]).is_err());
            let mut io=io.crash();let mut r=epoch_open(&mut io).unwrap();
            let count=r.count();assert!(count==1||count==3);
            r.recover_all(&mut io,&mut vec![0;WORK],&mut vec![0;BLOCK]).unwrap();
            if count==1{want(&io,0,3,0);}else{want(&io,51,3,73);}
        }}
        std::println!("multiowner epoch append recuts={cuts}");
    }

    #[test]
    fn redo_epoch_distinct_owner_alias_and_same_owner_sequence_refused_pre_io() {
        let mut io=epoch_seed();let mut j=epoch_open(&mut io).unwrap();
        let mut cache=vec![0;CACHE];let pa=[A];let pb=[C];let data=vec![9;BLOCK];
        let initial=io.step;
        let a=EpochMember{owner:90,owner_seq:1,off:0,len:BLOCK as u64,plan:&pa,new_data:&data};
        let b=EpochMember{owner:91,owner_seq:7,off:0,len:BLOCK as u64,plan:&pa,new_data:&data};
        assert_eq!(j.append_epoch_cached(&mut io,&[a,b],&mut vec![0;BLOCK],&mut cache),Err(EUCLEAN));
        let a=EpochMember{owner:90,owner_seq:1,off:0,len:BLOCK as u64,plan:&pa,new_data:&data};
        let b=EpochMember{owner:90,owner_seq:2,off:2*BLOCK as u64,len:BLOCK as u64,plan:&pb,new_data:&data};
        assert_eq!(j.append_epoch_cached(&mut io,&[a,b],&mut vec![0;BLOCK],&mut cache),Err(EUCLEAN));
        assert_eq!(j.count(),0);assert_eq!(io.step,initial);
        epoch_distinct_owner_pair(&mut j,&mut io,&mut cache).unwrap();
        let io=epoch_settle(io);want(&io,51,0,73);
    }

    #[test]
    fn redo_epoch_vector_eight_member_bundle_all_persistence_cuts(){
        let mut base=epoch_seed();let mut j=epoch_open(&mut base).unwrap();let mut cache=vec![0;CACHE];
        cached(&mut j,&mut base,&mut cache,&[B],3);j.checkpoint_cached(&mut base,&cache,&mut vec![0;BLOCK],true).unwrap();let base=base.crash();
        let plans:Vec<Vec<u64>>=(0..8).map(|i|vec![256*1024+i*BLOCK as u64]).collect();
        let data:Vec<Vec<u8>>=(0..8).map(|i|vec![i as u8+10;BLOCK]).collect();
        let m:Vec<_>=(0..8).map(|i|EpochMember{owner:90+i as u64,owner_seq:1,off:0,len:BLOCK as u64,plan:&plans[i],new_data:&data[i]}).collect();
        for reverse in [false,true]{
            let mut io=base.clone();let mut j=epoch_open(&mut io).unwrap();io.step=0;
            {let mut q=EpochBundleIo{io:&mut io,batches:0,records:0,reverse,last:vec![]};
             j.append_epoch_cached_bundled(&mut q,&m,&mut vec![0;BLOCK],&mut vec![0;CACHE],Some(&mut vec![0;WORK])).unwrap();
             assert_eq!((q.batches,q.records,q.last.len()),(1,0,16));}
            assert_eq!(j.count(),8);assert_eq!(&j.group_end[..EPOCH_MAX],&[false,false,false,false,false,false,false,true]);assert!(j.group_end[EPOCH_MAX..].iter().all(|&x|!x));assert_eq!(io.step,19);
            let cert=EpochCertificate::decode(&desc(),&io.block(desc().marker_at(1).unwrap())).unwrap().unwrap();assert_eq!((cert.first,cert.members),(2,8));
            for i in 0..8{assert_eq!(io.block(plans[i][0]),vec![0;BLOCK]);}
            let step=io.step;assert!(j.retire_prefix(&mut io,&mut vec![0;BLOCK],7).is_err());assert_eq!(io.step,step);
            let settled=epoch_settle(io);for i in 0..8{assert_eq!(settled.block(plans[i][0]),data[i]);}assert_eq!(settled.block(B),vec![3;BLOCK]);
            let mut ambiguity=0;
            for step in 1..=19{for cut in [Cut::Before,Cut::After,Cut::Torn]{
                let mut io=base.clone();let mut j=epoch_open(&mut io).unwrap();io.step=0;io.fail=Some((step,cut));
                {let mut q=EpochBundleIo{io:&mut io,batches:0,records:0,reverse,last:vec![]};
                 assert_eq!(j.append_epoch_cached_bundled(&mut q,&m,&mut vec![0;BLOCK],&mut vec![0;CACHE],Some(&mut vec![0;WORK])),Err(EIO));
                 assert_eq!((q.batches,q.records),(1,0));}
                assert_eq!(j.count(),0);let mut crash=io.crash();let count=epoch_open(&mut crash).unwrap().count();assert!(count==0||count==8);
                let settled=epoch_settle(crash);assert_eq!(settled.block(B),vec![3;BLOCK]);
                for i in 0..8{assert_eq!(settled.block(plans[i][0]),if count==8{data[i].clone()}else{vec![0;BLOCK]});}
                ambiguity+=usize::from(count==8);
            }}assert!(ambiguity>0);
        }
    }
    #[test]
    fn redo_epoch_vector_maximum_eight_times_thirty_two_preflight_fallback(){
        let mut io=epoch_seed();let mut j=epoch_open(&mut io).unwrap();let mut cache=vec![0;CACHE];
        for i in 0..SLOTS-1{cached(&mut j,&mut io,&mut cache,&[B],(i+1) as u8);}
        let plans:Vec<Vec<u64>>=(0..8).map(|i|(0..MAX).map(|k|256*1024+(i*MAX+k) as u64*BLOCK as u64).collect()).collect();
        let data:Vec<Vec<u8>>=(0..8).map(|i|vec![i as u8+10;WORK]).collect();
        let mut m:Vec<_>=(0..8).map(|i|EpochMember{owner:90+i as u64,owner_seq:1,off:0,len:WORK as u64,plan:&plans[i],new_data:&data[i]}).collect();
        let step=io.step;assert!(j.append_epoch_cached_bundled(&mut io,&m,&mut vec![0;BLOCK],&mut cache,Some(&mut vec![0;WORK])).is_err());assert_eq!(io.step,step);
        j.checkpoint_cached(&mut io,&cache,&mut vec![0;BLOCK],true).unwrap();assert_eq!(j.tail.retired,(SLOTS-1) as u64);
        // Last member physically aliases a distinct owner; all preflight
        // must fail before even the first descriptor is written.
        m[7].plan=&plans[0];let step=io.step;
        assert!(j.append_epoch_cached_bundled(&mut io,&m,&mut vec![0;BLOCK],&mut cache,Some(&mut vec![0;WORK])).is_err());assert_eq!(io.step,step);assert_eq!(j.count(),0);
        m[7].plan=&plans[7];
        {let mut q=EpochBundleIo{io:&mut io,batches:0,records:0,reverse:false,last:vec![]};
         j.append_epoch_cached_bundled(&mut q,&m,&mut vec![0;BLOCK],&mut cache,Some(&mut vec![0;WORK])).unwrap();assert_eq!((q.batches,q.records),(0,8));}
        assert_eq!(j.count(),8);let c=EpochCertificate::decode(&desc(),&io.block(desc().marker_at(SLOTS-1).unwrap())).unwrap().unwrap();assert_eq!((c.first,c.members),(SLOTS as u64,8));
        let settled=epoch_settle(io);for i in 0..8{for p in &plans[i]{assert_eq!(settled.block(*p),vec![i as u8+10;BLOCK]);}}assert_eq!(settled.block(B),vec![(SLOTS-1) as u8;BLOCK]);
    }

    struct EpochMultiIo<'a>{io:&'a mut Sim,batches:usize,records:usize,reverse:bool,last:Vec<u64>}
    impl Io for EpochMultiIo<'_>{
        fn read(&mut self,off:u64,b:&mut [u8])->Res<()>{self.io.read(off,b)}
        fn write(&mut self,off:u64,b:&[u8])->Res<()>{self.io.write(off,b)}
        fn flush(&mut self)->Res<()>{self.io.flush()}
        fn write_record(&mut self,off:u64,d:&[u8],b:&[u8])->Res<()>{self.records+=1;self.io.write_record(off,d,b)}
        fn multi_redo_spans(&self)->bool{true}
        fn write_redo_spans(&mut self,spans:&[super::super::journal::RedoSpan<'_>])->Res<()>{
            super::super::journal::verify_redo_spans(spans)?;
            self.batches+=1;self.last.clear();let mut result=Ok(());
            let mut list=Vec::new();
            for s in spans {
                list.push((s.off,s.descriptor));
                for (i,p) in s.payload.chunks_exact(BLOCK).enumerate(){list.push((s.off+((i+1)*BLOCK)as u64,p));}
            }
            for i in 0..list.len(){let j=if self.reverse{list.len()-1-i}else{i};
                let (off,data)=list[j];self.last.push(off);if let Err(e)=self.io.write(off,data){result=Err(e);}}
            result
        }
    }
    #[test]
    fn redo_epoch_multibio_eight_member_all_cuts(){
        let mut base=epoch_seed();let mut j=epoch_open(&mut base).unwrap();let mut cache=vec![0;CACHE];
        cached(&mut j,&mut base,&mut cache,&[B],3);j.checkpoint_cached(&mut base,&cache,&mut vec![0;BLOCK],true).unwrap();let base=base.crash();
        let plans:Vec<Vec<u64>>=(0..8).map(|i|vec![256*1024+i*BLOCK as u64]).collect();
        let data:Vec<Vec<u8>>=(0..8).map(|i|vec![i as u8+10;BLOCK]).collect();
        let m:Vec<_>=(0..8).map(|i|EpochMember{owner:90+i as u64,owner_seq:1,off:0,len:BLOCK as u64,plan:&plans[i],new_data:&data[i]}).collect();
        for reverse in [false,true]{
            let mut io=base.clone();let mut j=epoch_open(&mut io).unwrap();io.step=0;
            {let mut q=EpochMultiIo{io:&mut io,batches:0,records:0,reverse,last:vec![]};
             j.append_epoch_cached_bundled(&mut q,&m,&mut vec![0;BLOCK],&mut vec![0;CACHE],Some(&mut vec![0;WORK])).unwrap();
             assert_eq!((q.batches,q.records,q.last.len()),(1,0,16));}
            assert_eq!(j.count(),8);assert_eq!(&j.group_end[..EPOCH_MAX],&[false,false,false,false,false,false,false,true]);assert!(j.group_end[EPOCH_MAX..].iter().all(|&x|!x));assert_eq!(io.step,19);
            let cert=EpochCertificate::decode(&desc(),&io.block(desc().marker_at(1).unwrap())).unwrap().unwrap();assert_eq!((cert.first,cert.members),(2,8));
            for i in 0..8{assert_eq!(io.block(plans[i][0]),vec![0;BLOCK]);}
            let step=io.step;assert!(j.retire_prefix(&mut io,&mut vec![0;BLOCK],7).is_err());assert_eq!(io.step,step);
            let settled=epoch_settle(io);for i in 0..8{assert_eq!(settled.block(plans[i][0]),data[i]);}assert_eq!(settled.block(B),vec![3;BLOCK]);
            let mut ambiguity=0;
            for step in 1..=19{for cut in [Cut::Before,Cut::After,Cut::Torn]{
                let mut io=base.clone();let mut j=epoch_open(&mut io).unwrap();io.step=0;io.fail=Some((step,cut));
                {let mut q=EpochMultiIo{io:&mut io,batches:0,records:0,reverse,last:vec![]};
                 assert_eq!(j.append_epoch_cached_bundled(&mut q,&m,&mut vec![0;BLOCK],&mut vec![0;CACHE],Some(&mut vec![0;WORK])),Err(EIO));
                 assert_eq!((q.batches,q.records),(1,0));}
                assert_eq!(j.count(),0);let mut crash=io.crash();let count=epoch_open(&mut crash).unwrap().count();assert!(count==0||count==8);
                let settled=epoch_settle(crash);assert_eq!(settled.block(B),vec![3;BLOCK]);
                for i in 0..8{assert_eq!(settled.block(plans[i][0]),if count==8{data[i].clone()}else{vec![0;BLOCK]});}
                ambiguity+=usize::from(count==8);
            }}assert!(ambiguity>0);
        }
    }
    #[test]
    fn redo_epoch_multibio_max_264_blocks_wrap(){
        let mut io=epoch_seed();let mut j=epoch_open(&mut io).unwrap();let mut cache=vec![0;CACHE];
        for i in 0..SLOTS-1{cached(&mut j,&mut io,&mut cache,&[B],(i+1) as u8);}
        let plans:Vec<Vec<u64>>=(0..8).map(|i|(0..MAX).map(|k|256*1024+(i*MAX+k) as u64*BLOCK as u64).collect()).collect();
        let data:Vec<Vec<u8>>=(0..8).map(|i|vec![i as u8+10;WORK]).collect();
        let mut m:Vec<_>=(0..8).map(|i|EpochMember{owner:90+i as u64,owner_seq:1,off:0,len:WORK as u64,plan:&plans[i],new_data:&data[i]}).collect();
        let step=io.step;assert!(j.append_epoch_cached_bundled(&mut io,&m,&mut vec![0;BLOCK],&mut cache,Some(&mut vec![0;WORK])).is_err());assert_eq!(io.step,step);
        j.checkpoint_cached(&mut io,&cache,&mut vec![0;BLOCK],true).unwrap();assert_eq!(j.tail.retired,(SLOTS-1) as u64);
        // Last member physically aliases a distinct owner; all preflight
        // must fail before even the first descriptor is written.
        m[7].plan=&plans[0];let step=io.step;
        assert!(j.append_epoch_cached_bundled(&mut io,&m,&mut vec![0;BLOCK],&mut cache,Some(&mut vec![0;WORK])).is_err());assert_eq!(io.step,step);assert_eq!(j.count(),0);
        m[7].plan=&plans[7];
        {let mut q=EpochMultiIo{io:&mut io,batches:0,records:0,reverse:false,last:vec![]};
         j.append_epoch_cached_bundled(&mut q,&m,&mut vec![0;BLOCK],&mut cache,Some(&mut vec![0;WORK])).unwrap();assert_eq!((q.batches,q.records,q.last.len()),(1,0,264));}
        assert_eq!(j.count(),8);let c=EpochCertificate::decode(&desc(),&io.block(desc().marker_at(SLOTS-1).unwrap())).unwrap().unwrap();assert_eq!((c.first,c.members),(SLOTS as u64,8));
        let settled=epoch_settle(io);for i in 0..8{for p in &plans[i]{assert_eq!(settled.block(*p),vec![i as u8+10;BLOCK]);}}assert_eq!(settled.block(B),vec![(SLOTS-1) as u8;BLOCK]);
    }


    fn wide_eight(j:&mut State,io:&mut impl Io,cache:&mut [u8],value:u8)->Res<()> {
        let vals:Vec<Vec<u8>>=(0..EPOCH_MAX).map(|i|vec![value+i as u8;BLOCK]).collect();
        let plans:Vec<Vec<u64>>=(0..EPOCH_MAX).map(|i|vec![256*1024+i as u64*BLOCK as u64]).collect();
        let m:Vec<_>=(0..EPOCH_MAX).map(|i|EpochMember{owner:90,owner_seq:1,off:i as u64*BLOCK as u64,len:BLOCK as u64,plan:&plans[i],new_data:&vals[i]}).collect();
        j.append_epoch_cached_bundled(io,&m,&mut vec![0;BLOCK],cache,Some(&mut vec![0;WORK]))
    }
    #[test]
    fn redo_wide_four_complete_epochs_snapshot_suffix_full_wait_and_wrap_cuts(){
        assert_eq!((SLOTS,EPOCH_MAX,FINAL_MAX),(32,8,1024));assert_eq!(BYTES,1090*BLOCK as u64);
        for cut_case in 0..=33 {
            let mut io=epoch_seed();let mut j=epoch_open(&mut io).unwrap();let mut cache=vec![0;CACHE];let mut owned=vec![0;CACHE];let mut work=vec![0;WORK];
            wide_eight(&mut j,&mut io,&mut cache,10).unwrap();wide_eight(&mut j,&mut io,&mut cache,30).unwrap();assert_eq!(j.count(),16);
            let mut snap=Snapshot::empty(desc());snap.capture(&j,&cache,&mut owned).unwrap();
            wide_eight(&mut j,&mut io,&mut cache,50).unwrap();wide_eight(&mut j,&mut io,&mut cache,70).unwrap();assert_eq!(j.count(),32);
            let step=io.step;assert!(wide_eight(&mut j,&mut io,&mut cache,90).is_err());assert!(j.retire_prefix(&mut io,&mut vec![0;BLOCK],15).is_err());assert_eq!(io.step,step);
            for i in 0..EPOCH_MAX {let mut out=vec![0;BLOCK];let pos=256*1024+i as u64*BLOCK as u64;j.read_visible(&mut io,&cache,pos,&mut out).unwrap();assert_eq!(out,vec![70+i as u8;BLOCK]);}
            // Eight final HOME writes plus home flush, tail write, tail flush.
            io.step=0;if cut_case>0{let c=[Cut::Before,Cut::After,Cut::Torn][(cut_case-1)%3];io.fail=Some(((cut_case-1)/3+1,c));}
            let rc=snap.write_home_merged(&mut io,&owned,&mut work).and_then(|_|snap.retire(&mut j,&mut io,&mut vec![0;BLOCK]));
            if cut_case>0{assert_eq!(rc,Err(EIO));let settled=epoch_settle(io);for i in 0..EPOCH_MAX{assert_eq!(settled.block(256*1024+i as u64*BLOCK as u64),vec![70+i as u8;BLOCK]);}continue;}
            rc.unwrap();assert_eq!(io.step,11);assert_eq!(j.tail.retired,16);assert_eq!(j.count(),16);
            wide_eight(&mut j,&mut io,&mut cache,90).unwrap();wide_eight(&mut j,&mut io,&mut cache,110).unwrap();assert_eq!(j.count(),32);
            // Physical reused slots at seq33 and41, still no alias with live17..32.
            let mut crash=io.crash();let j=epoch_open(&mut crash).unwrap();assert_eq!(j.tail.retired,16);assert_eq!(j.count(),32);
            let settled=epoch_settle(crash);for i in 0..EPOCH_MAX{assert_eq!(settled.block(256*1024+i as u64*BLOCK as u64),vec![110+i as u8;BLOCK]);}
        }
        std::println!("wide32 immutable prefix/full suffix recovery recuts=33, 48 absolute members wrap exact");
    }
    struct SecondRead<'a>{io:&'a mut Sim,at:u64,reads:usize,fail:bool}
    impl Io for SecondRead<'_>{
        fn read(&mut self,off:u64,b:&mut[u8])->Res<()>{self.io.read(off,b)?;if off==self.at{self.reads+=1;if self.reads==2{if self.fail{return Err(EIO);}b[80]^=1;seal(b)?;}}Ok(())}
        fn write(&mut self,off:u64,b:&[u8])->Res<()>{self.io.write(off,b)}
        fn flush(&mut self)->Res<()>{self.io.flush()}
    }
    #[test]
    fn redo_wide_second_certificate_read_error_or_changed_fingerprint_refused(){
        let mut io=epoch_seed();let mut j=epoch_open(&mut io).unwrap();wide_eight(&mut j,&mut io,&mut vec![0;CACHE],10).unwrap();let mut io=io.crash();
        for fail in [true,false]{let before=io.step;let mut q=SecondRead{io:&mut io,at:desc().marker_at(0).unwrap(),reads:0,fail};let mut j=State::empty(desc());
            assert_eq!(j.open_mode(&mut q,desc(),false,true,&mut vec![0;BLOCK]),Err(if fail{EIO}else{EUCLEAN}));assert_eq!(q.reads,2);assert_eq!(q.io.step,before);}
        assert_eq!(epoch_open(&mut io).unwrap().count(),8);assert_eq!(core::mem::size_of::<State>()<=65536,true);assert_eq!(core::mem::size_of::<Snapshot>()<=65536,true);
    }

}

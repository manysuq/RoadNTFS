// SPDX-License-Identifier: GPL-2.0-only
//! Experimental fixed whole-file 128KiB two-bank selector. Incompatible
//! private format, same ordinary unordered/torn two-edge durability model.
//! NO ring, snapshots, group commit, metadata mutation, or background HOME.
//! C owns all large initialized disjoint allocations and writer lock.
use super::journal::{self, crc32c, Io};
#[cfg(test)]
use super::EIO;
use super::{u16_at, u32_at, u64_at, Res, EINVAL, EOPNOTSUPP, EUCLEAN, OVERFLOW};
pub(crate) const BLOCK: usize = journal::BLOCK;
pub(crate) const MAX: usize = journal::MAX_BLOCKS;
pub(crate) const WORK: usize = MAX * BLOCK;
pub(crate) const CACHE: usize = 2 * WORK;
pub(crate) const EPOCH_MAX: usize = 8; // unsupported old ABI shape, never accepted
                                       // Preserve existing anchor reservation but only use 68 exact blocks;
                                       // unused remainder must start zero and is never mutated.
const ANCHOR_BLOCKS: usize = 274;
pub(crate) const BYTES: u64 = (ANCHOR_BLOCKS * BLOCK) as u64;
const MAGIC: &[u8; 8] = b"RNTFBK02";
const DESC_MAGIC: &[u8; 8] = b"RNTFBD02";
const CRC_AT: usize = BLOCK - 4;
const VERSION: u32 = 2;
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct Desc {
    pub base: u64,
    pub volume_bytes: u64,
    pub serial: u64,
    pub number: u64,
    pub sequence: u16,
}
fn plus(a: u64, b: u64) -> Res<u64> {
    a.checked_add(b).ok_or(OVERFLOW)
}
fn put16(b: &mut [u8], p: usize, v: u16) -> Res<()> {
    b.get_mut(p..p + 2)
        .ok_or(EINVAL)?
        .copy_from_slice(&v.to_le_bytes());
    Ok(())
}
fn put32(b: &mut [u8], p: usize, v: u32) -> Res<()> {
    b.get_mut(p..p + 4)
        .ok_or(EINVAL)?
        .copy_from_slice(&v.to_le_bytes());
    Ok(())
}
fn put64(b: &mut [u8], p: usize, v: u64) -> Res<()> {
    b.get_mut(p..p + 8)
        .ok_or(EINVAL)?
        .copy_from_slice(&v.to_le_bytes());
    Ok(())
}
fn zeros(b: &[u8], start: usize, end: usize) -> Res<()> {
    if b.get(start..end).ok_or(EUCLEAN)?.iter().any(|&v| v != 0) {
        Err(EUCLEAN)
    } else {
        Ok(())
    }
}
impl Desc {
    fn check(&self) -> Res<()> {
        if self.base < 16 * 1024
            || self.base % BLOCK as u64 != 0
            || self.number < 16
            || self.sequence == 0
            || plus(self.base, BYTES)? > self.volume_bytes
        {
            return Err(EINVAL);
        }
        Ok(())
    }
    fn block(&self, i: usize) -> Res<u64> {
        if i >= ANCHOR_BLOCKS {
            return Err(EUCLEAN);
        }
        plus(self.base, (i * BLOCK) as u64)
    }
    fn descriptor(&self, slot: usize) -> Res<u64> {
        if slot > 1 {
            return Err(EUCLEAN);
        }
        self.block(2 + slot * (MAX + 1))
    }
    fn bank(&self, slot: usize) -> Res<u64> {
        plus(self.descriptor(slot)?, BLOCK as u64)
    }
    fn target(&self, off: u64) -> Res<()> {
        let end = plus(off, BLOCK as u64)?;
        if off < 16 * 1024
            || off % BLOCK as u64 != 0
            || end > self.volume_bytes
            || (off < plus(self.base, BYTES)? && self.base < end)
        {
            return Err(EUCLEAN);
        }
        Ok(())
    }
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
pub(crate) struct Record {
    pub owner: u64,
    pub owner_seq: u16,
    pub off: u64,
    pub len: u64,
    pub count: usize,
    targets: [u64; MAX],
    checks: [u32; MAX],
}
const EMPTY: Record = Record {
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
        if self.owner < 16
            || self.owner == d.number
            || self.owner_seq == 0
            || self.off != 0
            || self.len != WORK as u64
            || self.count != MAX
        {
            return Err(EUCLEAN);
        }
        for (i, &p) in self.plan()?.iter().enumerate() {
            d.target(p)?;
            if self.plan()?.get(..i).ok_or(EUCLEAN)?.contains(&p) {
                return Err(EUCLEAN);
            }
        }
        Ok(())
    }
    fn validate_data(&self, bytes: &[u8]) -> Res<()> {
        if self.count != MAX || bytes.len() != WORK {
            return Err(EUCLEAN);
        }
        for (i, b) in bytes.chunks_exact(BLOCK).enumerate() {
            if crc32c(b) != *self.checks.get(i).ok_or(EUCLEAN)? {
                return Err(EUCLEAN);
            }
        }
        Ok(())
    }
}
// Keep the rich mapping/postimage descriptor physically independent of
// the authoritative publication selector. A valid selected selector with
// a bad descriptor seal or data CRC MUST fail closed, never old fallback.
fn identity_encode(d: &Desc, b: &mut [u8], magic: &[u8; 8]) -> Res<()> {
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
fn identity_decode(d: &Desc, b: &[u8], magic: &[u8; 8]) -> Res<()> {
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
fn generation_ok(g: u64, slot: usize) -> Res<()> {
    if g == 0 || slot > 1 || (g - 1) % 2 != slot as u64 {
        return Err(EUCLEAN);
    }
    Ok(())
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct Selector {
    generation: u64,
    slot: usize,
    active: bool,
    descriptor_crc: u32,
}
impl Selector {
    fn encode(&self, d: &Desc, b: &mut [u8]) -> Res<()> {
        generation_ok(self.generation, self.slot)?;
        if !self.active && self.descriptor_crc != 0 {
            return Err(EUCLEAN);
        }
        identity_encode(d, b, MAGIC)?;
        put64(b, 64, self.generation)?;
        put64(b, 72, self.slot as u64)?;
        put64(b, 80, d.descriptor(self.slot)?)?;
        put64(b, 88, d.bank(self.slot)?)?;
        put32(b, 96, u32::from(self.active))?;
        put32(b, 100, self.descriptor_crc)?;
        let c = crc32c(b.get(..CRC_AT).ok_or(EINVAL)?);
        put32(b, CRC_AT, c)
    }
    fn decode(d: &Desc, b: &[u8], slot: usize) -> Res<Option<Self>> {
        if b.len() != BLOCK {
            return Err(EINVAL);
        }
        // This is the ONLY seal whose failure can be a torn terminal.
        // Device read EIO is propagated separately.
        if crc32c(b.get(..CRC_AT).ok_or(EUCLEAN)?) != u32_at(b, CRC_AT)? {
            return Ok(None);
        }
        identity_decode(d, b, MAGIC)?;
        let generation = u64_at(b, 64)?;
        generation_ok(generation, slot)?;
        if u64_at(b, 72)? != slot as u64
            || u64_at(b, 80)? != d.descriptor(slot)?
            || u64_at(b, 88)? != d.bank(slot)?
        {
            return Err(EUCLEAN);
        }
        let active = match u32_at(b, 96)? {
            0 => false,
            1 => true,
            _ => return Err(EUCLEAN),
        };
        let descriptor_crc = u32_at(b, 100)?;
        if !active && descriptor_crc != 0 {
            return Err(EUCLEAN);
        }
        zeros(b, 104, CRC_AT)?;
        Ok(Some(Self {
            generation,
            slot,
            active,
            descriptor_crc,
        }))
    }
}
impl Record {
    fn descriptor_encode(&self, d: &Desc, generation: u64, slot: usize, b: &mut [u8]) -> Res<u32> {
        generation_ok(generation, slot)?;
        self.validate(d)?;
        identity_encode(d, b, DESC_MAGIC)?;
        put64(b, 64, generation)?;
        put64(b, 72, slot as u64)?;
        put64(b, 80, d.descriptor(slot)?)?;
        put64(b, 88, d.bank(slot)?)?;
        put64(b, 96, self.owner)?;
        put64(b, 104, self.owner_seq as u64)?;
        put64(b, 112, self.off)?;
        put64(b, 120, self.len)?;
        put32(b, 128, self.count as u32)?;
        for (i, &p) in self.plan()?.iter().enumerate() {
            let at = 144 + i * 16;
            put64(b, at, p)?;
            put32(b, at + 8, *self.checks.get(i).ok_or(EUCLEAN)?)?;
        }
        // Bind actual content checksum, NOT the constant residue of a
        // full already CRC-sealed block.
        let c = crc32c(b.get(..CRC_AT).ok_or(EINVAL)?);
        put32(b, CRC_AT, c)?;
        Ok(c)
    }
    fn descriptor_decode(d: &Desc, s: &Selector, b: &[u8]) -> Res<Self> {
        if !s.active || b.len() != BLOCK {
            return Err(EUCLEAN);
        }
        let c = u32_at(b, CRC_AT)?;
        if c != s.descriptor_crc || crc32c(b.get(..CRC_AT).ok_or(EUCLEAN)?) != c {
            return Err(EUCLEAN);
        }
        identity_decode(d, b, DESC_MAGIC)?;
        if u64_at(b, 64)? != s.generation
            || u64_at(b, 72)? != s.slot as u64
            || u64_at(b, 80)? != d.descriptor(s.slot)?
            || u64_at(b, 88)? != d.bank(s.slot)?
        {
            return Err(EUCLEAN);
        }
        let mut r = EMPTY;
        r.owner = u64_at(b, 96)?;
        r.owner_seq = u16::try_from(u64_at(b, 104)?).map_err(|_| EUCLEAN)?;
        r.off = u64_at(b, 112)?;
        r.len = u64_at(b, 120)?;
        r.count = u32_at(b, 128)? as usize;
        if r.count != MAX {
            return Err(EUCLEAN);
        }
        zeros(b, 132, 144)?;
        for i in 0..MAX {
            let at = 144 + i * 16;
            *r.targets.get_mut(i).ok_or(EUCLEAN)? = u64_at(b, at)?;
            *r.checks.get_mut(i).ok_or(EUCLEAN)? = u32_at(b, at + 8)?;
            zeros(b, at + 12, at + 16)?;
        }
        zeros(b, 144 + MAX * 16, CRC_AT)?;
        r.validate(d)?;
        Ok(r)
    }
}
#[derive(Clone, Copy, Debug, Eq, PartialEq)]
struct Witness {
    generation: u64,
    slot: usize,
    record: Record,
    descriptor_crc: u32,
}
const EMPTY_WITNESS: Witness = Witness {
    generation: 0,
    slot: 0,
    record: EMPTY,
    descriptor_crc: 0,
};
impl Witness {
    fn clean(generation: u64, slot: usize) -> Self {
        Self {
            generation,
            slot,
            record: EMPTY,
            descriptor_crc: 0,
        }
    }
    fn valid(&self, d: &Desc) -> Res<()> {
        generation_ok(self.generation, self.slot)?;
        if self.record.count == 0 {
            if self.record != EMPTY || self.descriptor_crc != 0 {
                return Err(EUCLEAN);
            }
        } else {
            self.record.validate(d)?;
        }
        Ok(())
    }
    fn encode(&self, d: &Desc, b: &mut [u8]) -> Res<()> {
        self.valid(d)?;
        Selector {
            generation: self.generation,
            slot: self.slot,
            active: self.record.count != 0,
            descriptor_crc: self.descriptor_crc,
        }
        .encode(d, b)
    }
}
// Zero-initialized C-owned allocation, all fields integer/arrays.
pub(crate) struct State {
    pub desc: Desc,
    w: Witness,
    commits: u64,
    cleans: u64,
}
impl State {
    #[cfg(test)]
    fn empty(d: Desc) -> Self {
        Self {
            desc: d,
            w: EMPTY_WITNESS,
            commits: 0,
            cleans: 0,
        }
    }
    pub(crate) fn pending(&self) -> Res<&[Record]> {
        if self.w.record.count == 0 {
            Ok(&[])
        } else {
            self.w.record.validate(&self.desc)?;
            Ok(core::slice::from_ref(&self.w.record))
        }
    }
    pub(crate) fn count(&self) -> usize {
        usize::from(self.w.record.count != 0)
    }
    pub(crate) fn skipped(&self) -> u64 {
        0
    }
    // Separate bank policy stats, not fake packed header/ring stats.
    pub(crate) fn stat(&self, i: usize) -> u64 {
        match i {
            3 => self.commits,
            5 => self.commits.saturating_mul(MAX as u64),
            6 => self.cleans,
            _ => 0,
        }
    }
    pub(crate) fn can_admit(&self, members: usize, data: usize) -> Res<bool> {
        if members != 1 || data == 0 || data > MAX {
            return Err(EINVAL);
        }
        Ok(true)
    }
    pub(crate) fn should_checkpoint(&self, _highwater: bool) -> Res<bool> {
        Ok(false)
    }
    pub(crate) fn open(
        &mut self,
        _io: &mut impl Io,
        _d: Desc,
        _init: bool,
        _scratch: &mut [u8],
    ) -> Res<()> {
        Err(EOPNOTSUPP)
    }
    pub(crate) fn open_mode(
        &mut self,
        io: &mut impl Io,
        d: Desc,
        init: bool,
        epoch: bool,
        scratch: &mut [u8],
    ) -> Res<()> {
        if !epoch || scratch.len() != BLOCK {
            return Err(EINVAL);
        }
        d.check()?;
        self.desc = d;
        self.w = EMPTY_WITNESS;
        self.commits = 0;
        self.cleans = 0;
        if init {
            for i in 0..ANCHOR_BLOCKS {
                io.read(d.block(i)?, scratch)?;
                if scratch.iter().any(|&v| v != 0) {
                    return Err(EUCLEAN);
                }
            }
            for i in 0..2 {
                let w = Witness::clean(i as u64 + 1, i);
                w.encode(&d, scratch)?;
                io.write(d.block(i)?, scratch)?;
                io.flush()?;
                self.w = w;
            }
            return Ok(());
        }
        io.read(d.block(0)?, scratch)?;
        let a = Selector::decode(&d, scratch, 0)?;
        io.read(d.block(1)?, scratch)?;
        let b = Selector::decode(&d, scratch, 1)?;
        let selected = match (a, b) {
            (Some(a), Some(b)) => {
                let (old, new) = if a.generation < b.generation {
                    (a, b)
                } else {
                    (b, a)
                };
                if plus(old.generation, 1)? != new.generation {
                    return Err(EUCLEAN);
                }
                new
            }
            (Some(a), None) | (None, Some(a)) => a,
            (None, None) => return Err(EUCLEAN),
        };
        if selected.generation < 2 {
            return Err(EUCLEAN);
        }
        // Only SELECTED descriptor/bank required. The stale bank may
        // have been partly overwritten while preparing an unacked draft.
        let record = if selected.active {
            io.read(d.descriptor(selected.slot)?, scratch)?;
            Record::descriptor_decode(&d, &selected, scratch)?
        } else {
            EMPTY
        };
        let w = Witness {
            generation: selected.generation,
            slot: selected.slot,
            record,
            descriptor_crc: selected.descriptor_crc,
        };
        w.valid(&d)?;
        if selected.active {
            for i in 0..MAX {
                io.read(plus(d.bank(w.slot)?, (i * BLOCK) as u64)?, scratch)?;
                if crc32c(scratch) != *w.record.checks.get(i).ok_or(EUCLEAN)? {
                    return Err(EUCLEAN);
                }
            }
        }
        self.w = w;
        Ok(())
    }
    // C calls under mount serializer before any RMW or attempted append.
    // First bind whole 128KiB range. Later writes must be within EXACT
    // selected owner/seq and rounded target subset. No mixed live formats.
    pub(crate) fn target_ok(
        &self,
        owner: u64,
        seq: u16,
        off: u64,
        len: u64,
        plan: &[u64],
    ) -> Res<bool> {
        if owner < 16
            || owner == self.desc.number
            || seq == 0
            || len == 0
            || plan.is_empty()
            || plan.len() > MAX
        {
            return Ok(false);
        }
        let end = plus(off, len)?;
        if end > WORK as u64 {
            return Ok(false);
        }
        let start = off & !(BLOCK as u64 - 1);
        let rounded = plus(end, BLOCK as u64 - 1)? & !(BLOCK as u64 - 1);
        if rounded.checked_sub(start) != Some((plan.len() * BLOCK) as u64) {
            return Err(EUCLEAN);
        }
        for (i, &p) in plan.iter().enumerate() {
            self.desc.target(p)?;
            if plan.get(..i).ok_or(EUCLEAN)?.contains(&p) {
                return Err(EUCLEAN);
            }
        }
        let r = self.w.record;
        if r.count == 0 {
            return Ok(off == 0 && len == WORK as u64 && plan.len() == MAX);
        }
        if r.owner != owner || r.owner_seq != seq {
            return Ok(false);
        }
        r.validate(&self.desc)?;
        let first = usize::try_from(start / BLOCK as u64).map_err(|_| OVERFLOW)?;
        if r.plan()?.get(first..first + plan.len()) != Some(plan) {
            return Err(EUCLEAN);
        }
        Ok(true)
    }
    fn next_clean(&self) -> Res<Witness> {
        let slot = 1usize.checked_sub(self.w.slot).ok_or(EUCLEAN)?;
        let w = Witness::clean(plus(self.w.generation, 1)?, slot);
        w.valid(&self.desc)?;
        Ok(w)
    }
    fn publish_clean(&mut self, io: &mut impl Io, w: Witness, scratch: &mut [u8]) -> Res<()> {
        w.encode(&self.desc, scratch)?;
        io.write(self.desc.block(w.slot)?, scratch)?;
        io.flush()?;
        self.w = w;
        self.cleans = self.cleans.saturating_add(1);
        Ok(())
    }
    pub(crate) fn append(
        &mut self,
        _io: &mut impl Io,
        _owner: u64,
        _seq: u16,
        _off: u64,
        _len: u64,
        _plan: &[u64],
        _data: &[u8],
        _scratch: &mut [u8],
    ) -> Res<()> {
        Err(EOPNOTSUPP)
    }
    pub(crate) fn append_cached(
        &mut self,
        io: &mut impl Io,
        owner: u64,
        seq: u16,
        off: u64,
        len: u64,
        plan: &[u64],
        data: &[u8],
        scratch: &mut [u8],
        cache: &mut [u8],
        fusion: Option<Fusion<'_>>,
    ) -> Res<()> {
        if fusion.is_some()
            || cache.len() != CACHE
            || scratch.len() != BLOCK
            || Some(data.len()) != plan.len().checked_mul(BLOCK)
        {
            return Err(EINVAL);
        }
        if !self.target_ok(owner, seq, off, len, plan)? {
            return Err(EOPNOTSUPP);
        }
        let generation = plus(self.w.generation, 1)?;
        // Reserve final clean publication before a new durable ACK.
        plus(generation, 1)?;
        let slot = 1usize.checked_sub(self.w.slot).ok_or(EUCLEAN)?;
        let (active, draft) = cache.split_at_mut(WORK);
        let active: &mut [u8; WORK] = active.try_into().map_err(|_| EINVAL)?;
        let draft: &mut [u8; WORK] = draft.try_into().map_err(|_| EINVAL)?;
        let mut r = self.w.record;
        if r.count != 0 {
            r.validate_data(active)?;
        } // exact current selected cached material
        let full = off == 0 && len == WORK as u64 && plan.len() == MAX;
        let postimage: &[u8; WORK] = if full {
            r.owner = owner;
            r.owner_seq = seq;
            r.off = 0;
            r.len = WORK as u64;
            r.count = MAX;
            r.targets = *<&[u64; MAX]>::try_from(plan).map_err(|_| EINVAL)?;
            data.try_into().map_err(|_| EINVAL)?
        } else {
            // C already merged exact rounded partial edge blocks from our
            // latest overlay under same serializer. Preserve other blocks
            // in a separate private complete draft, never mutate live cache.
            if r.count != MAX {
                return Err(EUCLEAN);
            }
            draft.copy_from_slice(active);
            let start = usize::try_from(off & !(BLOCK as u64 - 1)).map_err(|_| OVERFLOW)?;
            let finish = start.checked_add(data.len()).ok_or(OVERFLOW)?;
            draft
                .get_mut(start..finish)
                .ok_or(EUCLEAN)?
                .copy_from_slice(data);
            &*draft
        };
        r.validate(&self.desc)?;
        for (i, b) in postimage.chunks_exact(BLOCK).enumerate() {
            *r.checks.get_mut(i).ok_or(EUCLEAN)? = crc32c(b);
        }
        let descriptor_crc = r.descriptor_encode(&self.desc, generation, slot, scratch)?;
        let w = Witness {
            generation,
            slot,
            record: r,
            descriptor_crc,
        };
        w.valid(&self.desc)?;
        // The entire inactive descriptor + DATA completion batch is
        // separate from the independent publication selector. A valid
        // selector can never publish incomplete phase-1 bytes.
        let desc_off = self.desc.descriptor(slot)?;
        let marker_off = self.desc.block(slot)?;
        io.write_record(desc_off, scratch, postimage)?;
        w.encode(&self.desc, scratch)?;
        io.publish_redo_marker(marker_off, scratch)?;
        // Fixed-size arrays checked before any I/O: no post-ACK panic.
        *active = *postimage;
        self.w = w;
        self.commits = self.commits.saturating_add(1);
        Ok(())
    }
    pub(crate) fn append_epoch_cached_fused(
        &mut self,
        _io: &mut impl Io,
        _members: &[EpochMember<'_>],
        _scratch: &mut [u8],
        _cache: &mut [u8],
        _bundle: Option<&mut [u8]>,
        _fusion: Option<Fusion<'_>>,
    ) -> Res<()> {
        Err(EOPNOTSUPP)
    }
    pub(crate) fn read_visible(
        &self,
        io: &mut impl Io,
        cache: &[u8],
        mut off: u64,
        mut out: &mut [u8],
    ) -> Res<()> {
        if cache.len() != CACHE || plus(off, out.len() as u64)? > self.desc.volume_bytes {
            return Err(EINVAL);
        }
        while !out.is_empty() {
            let block = off & !(BLOCK as u64 - 1);
            let inner = (off - block) as usize;
            let n = out.len().min(BLOCK - inner);
            let (part, rest) = out.split_at_mut(n);
            let mut found = false;
            if self.w.record.count != 0 {
                if let Some(i) = self.w.record.plan()?.iter().position(|&p| p == block) {
                    let b = cache.get(i * BLOCK..(i + 1) * BLOCK).ok_or(EUCLEAN)?;
                    if crc32c(b) != *self.w.record.checks.get(i).ok_or(EUCLEAN)? {
                        return Err(EUCLEAN);
                    }
                    part.copy_from_slice(b.get(inner..inner + n).ok_or(EUCLEAN)?);
                    found = true;
                }
            }
            if !found {
                io.read(off, part)?;
            }
            off = plus(off, n as u64)?;
            out = rest;
        }
        Ok(())
    }
    pub(crate) fn checkpoint_cached(
        &mut self,
        io: &mut impl Io,
        cache: &[u8],
        scratch: &mut [u8],
        _coalesce: bool,
    ) -> Res<()> {
        if cache.len() != CACHE || scratch.len() != BLOCK {
            return Err(EINVAL);
        }
        if self.count() == 0 {
            return Ok(());
        }
        let w = self.next_clean()?;
        let record = self.w.record;
        let data = cache.get(..WORK).ok_or(EUCLEAN)?;
        record.validate_data(data)?;
        w.encode(&self.desc, scratch)?; // prove next generation BEFORE HOME
        io.write_blocks(record.plan()?, data)?;
        io.flush()?;
        self.publish_clean(io, w, scratch)
    }
    pub(crate) fn checkpoint_one(
        &mut self,
        _io: &mut impl Io,
        _data: &[u8],
        _scratch: &mut [u8],
    ) -> Res<()> {
        Err(EOPNOTSUPP)
    }
    pub(crate) fn recover_all(
        &mut self,
        io: &mut impl Io,
        work: &mut [u8],
        scratch: &mut [u8],
    ) -> Res<()> {
        if work.len() < WORK || scratch.len() != BLOCK {
            return Err(EINVAL);
        }
        // Even selected CLEAN may be visible only in volatile device cache.
        // Parser fully re-proves native target mapping before calling us.
        io.flush()?;
        if self.count() == 0 {
            return Ok(());
        }
        let w = self.next_clean()?;
        let record = self.w.record;
        let data = work.get_mut(..WORK).ok_or(EINVAL)?;
        for (i, b) in data.chunks_exact_mut(BLOCK).enumerate() {
            io.read(plus(self.desc.bank(self.w.slot)?, (i * BLOCK) as u64)?, b)?;
        }
        record.validate_data(data)?;
        w.encode(&self.desc, scratch)?;
        io.write_blocks(record.plan()?, data)?;
        io.flush()?;
        self.publish_clean(io, w, scratch)
    }
}
// Preserve old private parser ABI link shape only. All these entry points
// explicitly refuse at runtime; C bank-only gate forbids their options.
#[allow(dead_code)]
pub(crate) struct EpochMember<'a> {
    pub owner: u64,
    pub owner_seq: u16,
    pub off: u64,
    pub len: u64,
    pub plan: &'a [u64],
    pub new_data: &'a [u8],
}
#[allow(dead_code)]
pub(crate) struct Fusion<'a> {
    pub snapshot: &'a mut Snapshot,
    pub owned: &'a mut [u8],
    pub work: &'a mut [u8],
}
pub(crate) struct Snapshot {
    _unused: u8,
}
impl Snapshot {
    pub(crate) fn limit(&self) -> u64 {
        0
    }
    pub(crate) fn merged_omitted(&self) -> u64 {
        0
    }
    pub(crate) fn merged_batches(&self) -> u64 {
        0
    }
    pub(crate) fn capture(&mut self, _live: &State, _cache: &[u8], _owned: &mut [u8]) -> Res<()> {
        Err(EOPNOTSUPP)
    }
    pub(crate) fn write_home(
        &mut self,
        _io: &mut impl Io,
        _owned: &[u8],
        _coalesce: bool,
    ) -> Res<()> {
        Err(EOPNOTSUPP)
    }
    pub(crate) fn write_home_merged(
        &mut self,
        _io: &mut impl Io,
        _owned: &[u8],
        _work: &mut [u8],
    ) -> Res<()> {
        Err(EOPNOTSUPP)
    }
    pub(crate) fn retire(
        &mut self,
        _live: &mut State,
        _io: &mut impl Io,
        _scratch: &mut [u8],
    ) -> Res<()> {
        Err(EOPNOTSUPP)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeMap;
    use std::vec;
    use std::vec::Vec;
    #[derive(Clone, Copy)]
    enum Cut {
        Before,
        After,
        Torn,
    }
    #[derive(Clone)]
    struct Sim {
        live: BTreeMap<u64, Vec<u8>>,
        disk: BTreeMap<u64, Vec<u8>>,
        step: usize,
        fail: Option<(usize, Cut)>,
        eager: bool,
    }
    impl Sim {
        fn new() -> Self {
            Self {
                live: BTreeMap::new(),
                disk: BTreeMap::new(),
                step: 0,
                fail: None,
                eager: false,
            }
        }
        fn hit(&mut self) -> Option<Cut> {
            self.step += 1;
            self.fail.and_then(|(i, c)| (i == self.step).then_some(c))
        }
        fn block(&self, p: u64) -> Vec<u8> {
            self.live.get(&p).cloned().unwrap_or_else(|| vec![0; BLOCK])
        }
        fn crash(mut self) -> Self {
            self.live = self.disk.clone();
            self.step = 0;
            self.fail = None;
            self
        }
        fn arm(&mut self, n: usize, c: Cut) {
            self.step = 0;
            self.fail = Some((n, c));
        }
    }
    impl Io for Sim {
        fn read(&mut self, off: u64, b: &mut [u8]) -> Res<()> {
            let block = off & !(BLOCK as u64 - 1);
            let inner = (off - block) as usize;
            b.copy_from_slice(self.block(block).get(inner..inner + b.len()).ok_or(EIO)?);
            Ok(())
        }
        fn write(&mut self, off: u64, b: &[u8]) -> Res<()> {
            if b.len() != BLOCK {
                return Err(EINVAL);
            }
            let cut = self.hit();
            if matches!(cut, Some(Cut::Before)) {
                return Err(EIO);
            }
            if matches!(cut, Some(Cut::Torn)) {
                let mut t = self.block(off);
                t[..BLOCK / 2].copy_from_slice(&b[..BLOCK / 2]);
                self.live.insert(off, t.clone());
                self.disk.insert(off, t);
                return Err(EIO);
            }
            self.live.insert(off, b.to_vec());
            if self.eager || cut.is_some() {
                self.disk.insert(off, b.to_vec());
            }
            if cut.is_some() {
                Err(EIO)
            } else {
                Ok(())
            }
        }
        fn flush(&mut self) -> Res<()> {
            let cut = self.hit();
            if matches!(cut, Some(Cut::Before)) {
                return Err(EIO);
            }
            if matches!(cut, Some(Cut::Torn)) {
                if let Some((&p, b)) = self.live.iter().find(|(p, b)| self.disk.get(p) != Some(*b))
                {
                    self.disk.insert(p, b.clone());
                }
                return Err(EIO);
            }
            self.disk = self.live.clone();
            if cut.is_some() {
                Err(EIO)
            } else {
                Ok(())
            }
        }
    }
    fn desc() -> Desc {
        Desc {
            base: 1024 * 1024,
            volume_bytes: 64 * 1024 * 1024,
            serial: 123,
            number: 80,
            sequence: 1,
        }
    }
    fn plan() -> [u64; MAX] {
        core::array::from_fn(|i| 8 * 1024 * 1024 + (2 * i * BLOCK) as u64)
    }
    fn data(seed: u8) -> Vec<u8> {
        (0..WORK)
            .map(|i| ((i * 17 + (i >> 7) + seed as usize * 13) % 251 + 1) as u8)
            .collect()
    }
    fn fixture() -> (Sim, State, Vec<u8>) {
        let mut io = Sim::new();
        let mut j = State::empty(desc());
        j.open_mode(&mut io, desc(), true, true, &mut vec![0; BLOCK])
            .unwrap();
        (io, j, vec![0; CACHE])
    }
    fn reopen(io: &mut Sim) -> Res<State> {
        let mut j = State::empty(desc());
        j.open_mode(io, desc(), false, true, &mut vec![0; BLOCK])?;
        Ok(j)
    }
    fn settle(mut io: Sim) -> Sim {
        let mut j = reopen(&mut io).unwrap();
        j.recover_all(&mut io, &mut vec![0; WORK], &mut vec![0; BLOCK])
            .unwrap();
        io
    }
    fn write(j: &mut State, io: &mut Sim, c: &mut [u8], b: &[u8]) -> Res<()> {
        j.append_cached(
            io,
            36,
            1,
            0,
            WORK as u64,
            &plan(),
            b,
            &mut vec![0; BLOCK],
            c,
            None,
        )
    }
    fn cache(io: &mut Sim, j: &State) -> Vec<u8> {
        let mut c = vec![0; CACHE];
        if j.count() != 0 {
            let bank = desc().bank(j.w.slot).unwrap();
            for (i, b) in c[..WORK].chunks_exact_mut(BLOCK).enumerate() {
                io.read(bank + (i * BLOCK) as u64, b).unwrap();
            }
        }
        c
    }
    fn check_home(io: &Sim, b: &[u8]) {
        for (i, p) in plan().iter().enumerate() {
            assert_eq!(io.block(*p), b[i * BLOCK..(i + 1) * BLOCK]);
        }
    }
    #[test]
    fn bank_actual_core_repeated_cut_and_stale_crc() {
        let (mut io, mut j, mut c) = fixture();
        let a = data(1);
        let b = data(2);
        let z = data(3);
        write(&mut j, &mut io, &mut c, &a).unwrap();
        write(&mut j, &mut io, &mut c, &b).unwrap();
        let base = io.crash();
        let mut cuts = 0;
        for eager in [false, true] {
            for point in 1..=36 {
                for cut in [Cut::Before, Cut::After, Cut::Torn] {
                    let mut t = base.clone();
                    let mut s = reopen(&mut t).unwrap();
                    let mut c = cache(&mut t, &s);
                    t.eager = eager;
                    t.arm(point, cut);
                    assert_eq!(write(&mut s, &mut t, &mut c, &z), Err(EIO));
                    let mut cold = t.crash();
                    let r = reopen(&mut cold).unwrap();
                    let selected = if r.w.generation == 5 {
                        &z
                    } else {
                        assert_eq!(r.w.generation, 4);
                        &b
                    };
                    check_home(&cold, &vec![0; WORK]);
                    check_home(&settle(cold), selected);
                    cuts += 1;
                }
            }
        }
        assert_eq!(cuts, 216);
        std::println!("bank core actual generic write cuts={cuts}");
    }
    #[test]
    fn bank_actual_core_partial_and_eligibility() {
        let (mut io, mut j, mut c) = fixture();
        let full = data(4);
        assert!(!j.target_ok(36, 1, 1, 7, &plan()[..1]).unwrap());
        write(&mut j, &mut io, &mut c, &full).unwrap();
        let p = plan();
        let off = BLOCK as u64 - 7;
        let len = BLOCK + 17;
        let mut expected = full.clone();
        expected[off as usize..off as usize + len].fill(0x5e);
        assert!(j.target_ok(36, 1, off, len as u64, &p[..3]).unwrap());
        assert!(!j.target_ok(37, 1, off, len as u64, &p[..3]).unwrap());
        io.step = 0;
        assert_eq!(
            j.append_cached(
                &mut io,
                37,
                1,
                off,
                len as u64,
                &p[..3],
                &expected[..3 * BLOCK],
                &mut vec![0; BLOCK],
                &mut c,
                None
            ),
            Err(EOPNOTSUPP)
        );
        assert_eq!(io.step, 0);
        j.append_cached(
            &mut io,
            36,
            1,
            off,
            len as u64,
            &p[..3],
            &expected[..3 * BLOCK],
            &mut vec![0; BLOCK],
            &mut c,
            None,
        )
        .unwrap();
        let mut read = vec![0; BLOCK];
        j.read_visible(&mut io, &c, p[1], &mut read).unwrap();
        assert_eq!(read, expected[BLOCK..2 * BLOCK]);
        check_home(&settle(io.crash()), &expected);
    }
    #[test]
    fn bank_actual_core_valid_selected_corrupt_stale_ignored_and_warm_guard() {
        let (mut io, mut j, mut c) = fixture();
        let a = data(1);
        let b = data(2);
        let z = data(3);
        write(&mut j, &mut io, &mut c, &a).unwrap();
        write(&mut j, &mut io, &mut c, &b).unwrap();
        let base = io.crash();
        let mut t = base.clone();
        let s = reopen(&mut t).unwrap();
        let stale = desc().bank(1 - s.w.slot).unwrap();
        t.disk.get_mut(&stale).unwrap()[7] ^= 1;
        check_home(&settle(t.crash()), &b);
        let mut t = base.clone();
        let s = reopen(&mut t).unwrap();
        let active = desc().bank(s.w.slot).unwrap();
        t.disk.get_mut(&active).unwrap()[7] ^= 1;
        let mut t = t.crash();
        assert!(matches!(reopen(&mut t), Err(EUCLEAN)));
        assert_eq!(t.step, 0);
        let mut t = base.clone();
        let s = reopen(&mut t).unwrap();
        let stale = desc().descriptor(1 - s.w.slot).unwrap();
        t.disk.get_mut(&stale).unwrap()[144] ^= 1;
        check_home(&settle(t.crash()), &b);
        let mut t = base.clone();
        let s = reopen(&mut t).unwrap();
        let active = desc().descriptor(s.w.slot).unwrap();
        t.disk.get_mut(&active).unwrap()[144] ^= 1;
        let mut t = t.crash();
        assert!(matches!(reopen(&mut t), Err(EUCLEAN)));
        assert_eq!(t.step, 0);
        let mut t = base.clone();
        let s = reopen(&mut t).unwrap();
        let active = desc().descriptor(s.w.slot).unwrap();
        let x = t.disk.get_mut(&active).unwrap();
        x[144] ^= 1;
        let c = crc32c(&x[..CRC_AT]);
        x[CRC_AT..].copy_from_slice(&c.to_le_bytes());
        assert!(matches!(reopen(&mut t.crash()), Err(EUCLEAN)));
        let mut t = base;
        let mut s = reopen(&mut t).unwrap();
        let mut c = cache(&mut t, &s);
        t.arm(36, Cut::Before);
        assert_eq!(write(&mut s, &mut t, &mut c, &z), Err(EIO));
        let mut failed = t.clone();
        let mut s = reopen(&mut failed).unwrap();
        failed.arm(1, Cut::Before);
        assert_eq!(
            s.recover_all(&mut failed, &mut vec![0; WORK], &mut vec![0; BLOCK]),
            Err(EIO)
        );
        let mut warm = t;
        warm.fail = None;
        let mut r = reopen(&mut warm).unwrap();
        r.recover_all(&mut warm, &mut vec![0; WORK], &mut vec![0; BLOCK])
            .unwrap();
        check_home(&warm, &z);
    }
    #[test]
    fn bank_actual_core_home_recovery_recuts_and_clean() {
        let (mut io, mut j, mut c) = fixture();
        let a = data(9);
        write(&mut j, &mut io, &mut c, &a).unwrap();
        let base = io.crash();
        let mut cuts = 0;
        for eager in [false, true] {
            for point in 1..=36 {
                for cut in [Cut::Before, Cut::After, Cut::Torn] {
                    let mut t = base.clone();
                    let mut s = reopen(&mut t).unwrap();
                    t.eager = eager;
                    t.arm(point, cut);
                    assert_eq!(
                        s.recover_all(&mut t, &mut vec![0; WORK], &mut vec![0; BLOCK]),
                        Err(EIO)
                    );
                    check_home(&settle(t.crash()), &a);
                    cuts += 1;
                }
            }
        }
        assert_eq!(cuts, 216);
        std::println!("bank core recovery recuts={cuts}");
    }
}

// SPDX-License-Identifier: GPL-2.0-only
//! Experimental undo log for preallocated ordinary-data overwrites.
//! NOT the native NTFS $LogFile format. All participants must use explicit
//! rustntfs recovery until the journal is clean. No namespace/metadata txns yet.
use super::{bytes, u16_at, u32_at, u64_at, Res, EINVAL, EIO, EUCLEAN, OVERFLOW};
use core::mem::size_of;

pub(crate) const BLOCK: usize = 4096;
pub(crate) const MAX_BLOCKS: usize = 32;
pub(crate) const JOURNAL_BYTES: u64 = 256 * 1024;
const MAGIC: &[u8; 8] = b"RNTFSU01";
const VERSION: u32 = 3;
const CLEAN: u32 = 0;
const PREPARED: u32 = 1;
const COMMITTED: u32 = 2;
pub(crate) const KIND_DATA: u32 = 1;
pub(crate) const KIND_RESIDENT: u32 = 2;
pub(crate) const KIND_CREATE: u32 = 3;
pub(crate) const KIND_RESIZE: u32 = 4;
// Kinds 5 and 6 reserved by the concurrent name-edit work.
pub(crate) const KIND_ALLOCATE: u32 = 7;
// 8..11 belong to independent namespace/index work.
pub(crate) const KIND_GROW_ONE: u32 = 12;
pub(crate) const KIND_FREE_ONE: u32 = 13;
// 14..18 belong to namespace/index operations.
pub(crate) const KIND_GROW_TWO: u32 = 19;
pub(crate) const KIND_MAPPED_RESIZE: u32 = 20;
pub(crate) const KIND_GROW_MANY: u32 = 21;
const ENTRY_AT: usize = 128;
const ENTRY_SIZE: usize = 16;
const CRC_AT: usize = BLOCK - 4;

#[repr(C)]
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub(crate) struct Desc {
    pub base: u64,
    pub bytes: u64,
    pub volume_bytes: u64,
    pub serial: u64,
    pub number: u64,
    pub sequence: u16,
    pub reserved: [u8; 6],
}
const _: () = assert!(size_of::<Desc>() == 48);

impl Desc {
    fn check(&self) -> Res<()> {
        if self.bytes != JOURNAL_BYTES
            || self.base % BLOCK as u64 != 0
            || self.base < 16 * 1024
            || self.number < 16
            || self.sequence == 0
            || self.base.checked_add(self.bytes).ok_or(OVERFLOW)? > self.volume_bytes
            || self.reserved != [0; 6]
        {
            return Err(EINVAL);
        }
        Ok(())
    }
    fn block(&self, n: usize) -> Res<u64> {
        let rel = (n as u64).checked_mul(BLOCK as u64).ok_or(OVERFLOW)?;
        if rel.checked_add(BLOCK as u64).ok_or(OVERFLOW)? > self.bytes {
            return Err(EIO);
        }
        self.base.checked_add(rel).ok_or(OVERFLOW)
    }
    fn check_target(&self, target: u64, min: u64) -> Res<()> {
        let end = target.checked_add(BLOCK as u64).ok_or(OVERFLOW)?;
        let journal_end = self.base.checked_add(self.bytes).ok_or(OVERFLOW)?;
        if target % BLOCK as u64 != 0
            || target < min
            || end > self.volume_bytes
            || (target < journal_end && self.base < end)
        {
            return Err(EUCLEAN);
        }
        Ok(())
    }
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub(crate) struct Item {
    pub target: u64,
    pub checksum: u32,
    pub new_checksum: u32,
}
const EMPTY_ITEM: Item = Item {
    target: 0,
    checksum: 0,
    new_checksum: 0,
};

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub(crate) struct Header {
    pub generation: u64,
    pub state: u32,
    pub kind: u32,
    pub target_number: u64,
    pub target_sequence: u16,
    pub offset: u64,
    pub length: u64,
    pub argument: u64,
    pub write_offset: u64,
    pub write_length: u32,
    pub count: usize,
    pub items: [Item; MAX_BLOCKS],
}

fn put(out: &mut [u8], at: usize, data: &[u8]) -> Res<()> {
    out.get_mut(at..at.checked_add(data.len()).ok_or(OVERFLOW)?)
        .ok_or(EIO)?
        .copy_from_slice(data);
    Ok(())
}
fn p16(out: &mut [u8], at: usize, n: u16) -> Res<()> {
    put(out, at, &n.to_le_bytes())
}
fn p32(out: &mut [u8], at: usize, n: u32) -> Res<()> {
    put(out, at, &n.to_le_bytes())
}
fn p64(out: &mut [u8], at: usize, n: u64) -> Res<()> {
    put(out, at, &n.to_le_bytes())
}

pub(crate) fn crc32c(data: &[u8]) -> u32 {
    let mut crc = !0u32;
    for b in data {
        crc ^= *b as u32;
        for _ in 0..8 {
            let mask = 0u32.wrapping_sub(crc & 1);
            crc = (crc >> 1) ^ (0x82f63b78 & mask);
        }
    }
    !crc
}

impl Header {
    fn clean(generation: u64) -> Self {
        Self {
            generation,
            state: CLEAN,
            kind: 0,
            target_number: 0,
            target_sequence: 0,
            offset: 0,
            length: 0,
            argument: 0,
            write_offset: 0,
            write_length: 0,
            count: 0,
            items: [EMPTY_ITEM; MAX_BLOCKS],
        }
    }
    pub(crate) fn pending(&self) -> bool {
        self.state != CLEAN
    }
    pub(crate) fn committed(&self) -> bool {
        self.state == COMMITTED
    }
    fn validate(&self, d: &Desc) -> Res<()> {
        d.check()?;
        if self.generation == 0 || self.count > MAX_BLOCKS {
            return Err(EUCLEAN);
        }
        if self.state == CLEAN {
            if self.kind != 0
                || self.target_number != 0
                || self.target_sequence != 0
                || self.offset != 0
                || self.length != 0
                || self.argument != 0
                || self.write_offset != 0
                || self.write_length != 0
                || self.count != 0
            {
                return Err(EUCLEAN);
            }
        } else if self.state == PREPARED || self.state == COMMITTED {
            if self.target_number < 16
                || self.target_number == d.number
                || self.target_sequence == 0
                || self.length == 0
                || self.count == 0
                || self.length > MAX_BLOCKS as u64 * BLOCK as u64
            {
                return Err(EUCLEAN);
            }
            let end = self.offset.checked_add(self.length).ok_or(OVERFLOW)?;
            if !matches!(
                self.kind,
                KIND_RESIZE
                    | KIND_ALLOCATE
                    | KIND_GROW_ONE
                    | KIND_GROW_TWO
                    | KIND_MAPPED_RESIZE
                    | KIND_GROW_MANY
            ) && (self.argument != 0 || self.write_offset != 0 || self.write_length != 0)
            {
                return Err(EUCLEAN);
            }
            if self.kind == KIND_DATA {
                if self.state != PREPARED {
                    return Err(EUCLEAN);
                }
                let start = self.offset & !(BLOCK as u64 - 1);
                let aligned =
                    end.checked_add(BLOCK as u64 - 1).ok_or(OVERFLOW)? & !(BLOCK as u64 - 1);
                if aligned.checked_sub(start).ok_or(EUCLEAN)? / BLOCK as u64 != self.count as u64 {
                    return Err(EUCLEAN);
                }
            } else if self.kind == KIND_RESIDENT {
                // First item is the NTFS dirty-flag MFT block, second the
                // single target resident MFT block. No arbitrary metadata op.
                if self.count != 2 || end > BLOCK as u64 {
                    return Err(EUCLEAN);
                }
            } else if self.kind == KIND_CREATE {
                // offset/length carry parent record number/sequence for
                // namespace operations. Four blocks: dirty, new MFT,
                // MFT bitmap, resident I30 parent. Old+new images in log.
                if self.count != 4
                    || self.target_number < 24
                    || self.offset < 16
                    || self.offset == self.target_number
                    || self.offset == d.number
                    || self.length > u16::MAX as u64
                {
                    return Err(EUCLEAN);
                }
            } else if self.kind == KIND_FREE_ONE {
                // Parent reference and five blocks including an immutable
                // physical data witness; no user input or new size.
                if self.count != 5
                    || self.offset < 16
                    || self.offset == self.target_number
                    || self.offset == d.number
                    || self.length > u16::MAX as u64
                {
                    return Err(EUCLEAN);
                }
            } else if self.kind == KIND_GROW_MANY {
                // N=2..3 old clusters, one new cluster, bitmap, target,
                // parent, dirty. At most 8 blocks; two pictures <=64KiB.
                if !(7..=8).contains(&self.count)
                    || self.offset < 16
                    || self.offset == self.target_number
                    || self.offset == d.number
                    || self.length > u16::MAX as u64
                    || self.argument <= (self.count - 5) as u64 * BLOCK as u64
                    || self.argument > (self.count - 4) as u64 * BLOCK as u64
                    || self
                        .write_offset
                        .checked_add(self.write_length as u64)
                        .ok_or(OVERFLOW)?
                        > self.argument
                    || (self.write_length == 0 && self.write_offset != 0)
                {
                    return Err(EUCLEAN);
                }
            } else if self.kind == KIND_MAPPED_RESIZE {
                if !(5..=7).contains(&self.count)
                    || self.offset < 16
                    || self.offset == self.target_number
                    || self.offset == d.number
                    || self.length > u16::MAX as u64
                    || self.argument == 0
                    || self.argument > (self.count - 3) as u64 * BLOCK as u64
                    || self
                        .write_offset
                        .checked_add(self.write_length as u64)
                        .ok_or(OVERFLOW)?
                        > self.argument
                    || (self.write_length == 0 && self.write_offset != 0)
                {
                    return Err(EUCLEAN);
                }
            } else if matches!(
                self.kind,
                KIND_RESIZE | KIND_ALLOCATE | KIND_GROW_ONE | KIND_GROW_TWO
            ) {
                let allocation = self.kind == KIND_ALLOCATE;
                let grow = self.kind == KIND_GROW_ONE;
                let two = self.kind == KIND_GROW_TWO;
                if self.count
                    != if two {
                        6
                    } else if allocation {
                        5
                    } else if grow {
                        4
                    } else {
                        3
                    }
                    || self.offset < 16
                    || self.offset == self.target_number
                    || self.offset == d.number
                    || self.length > u16::MAX as u64
                    || self.argument > if two { 2 * BLOCK as u64 } else { BLOCK as u64 }
                    || (two && self.argument <= BLOCK as u64)
                    || (allocation && self.argument <= 512)
                    || (grow && self.argument == 0)
                    || self
                        .write_offset
                        .checked_add(self.write_length as u64)
                        .ok_or(OVERFLOW)?
                        > self.argument
                    || (self.write_length == 0 && self.write_offset != 0)
                {
                    return Err(EUCLEAN);
                }
            } else {
                return Err(EUCLEAN);
            }
            let entries = self.items.get(..self.count).ok_or(EIO)?;
            for (i, e) in entries.iter().enumerate() {
                d.check_target(
                    e.target,
                    if self.kind == KIND_CREATE {
                        8192
                    } else {
                        16 * 1024
                    },
                )?;
                if entries
                    .get(..i)
                    .ok_or(EIO)?
                    .iter()
                    .any(|x| x.target == e.target)
                {
                    return Err(EUCLEAN);
                }
            }
        } else {
            return Err(EUCLEAN);
        }
        if self
            .items
            .get(self.count..)
            .ok_or(EIO)?
            .iter()
            .any(|x| *x != EMPTY_ITEM)
        {
            return Err(EUCLEAN);
        }
        Ok(())
    }
    fn encode(&self, d: &Desc, out: &mut [u8]) -> Res<()> {
        if out.len() != BLOCK {
            return Err(EINVAL);
        }
        self.validate(d)?;
        out.fill(0);
        put(out, 0, MAGIC)?;
        p32(out, 8, VERSION)?;
        p32(out, 12, self.state)?;
        p64(out, 16, self.generation)?;
        p64(out, 24, d.serial)?;
        p64(out, 32, d.volume_bytes)?;
        p64(out, 40, d.base)?;
        p64(out, 48, d.bytes)?;
        p64(out, 56, d.number)?;
        p16(out, 64, d.sequence)?;
        p32(out, 68, self.count as u32)?;
        p64(out, 72, self.target_number)?;
        p16(out, 80, self.target_sequence)?;
        p64(out, 88, self.offset)?;
        p64(out, 96, self.length)?;
        p32(out, 104, self.kind)?;
        p64(out, 108, self.argument)?;
        p64(out, 116, self.write_offset)?;
        p32(out, 124, self.write_length)?;
        for (i, e) in self.items.iter().enumerate() {
            let at = ENTRY_AT
                .checked_add(i.checked_mul(ENTRY_SIZE).ok_or(OVERFLOW)?)
                .ok_or(OVERFLOW)?;
            p64(out, at, e.target)?;
            p32(out, at.checked_add(8).ok_or(OVERFLOW)?, e.checksum)?;
            p32(out, at.checked_add(12).ok_or(OVERFLOW)?, e.new_checksum)?;
        }
        let crc = crc32c(out.get(..CRC_AT).ok_or(EIO)?);
        p32(out, CRC_AT, crc)
    }
    fn parse(d: &Desc, b: &[u8]) -> Res<Self> {
        let version = u32_at(b, 8)?;
        if b.len() != BLOCK
            || bytes(b, 0, 8)? != MAGIC
            || (version != 1 && version != 2 && version != VERSION)
            || u32_at(b, CRC_AT)? != crc32c(b.get(..CRC_AT).ok_or(EIO)?)
            || u64_at(b, 24)? != d.serial
            || u64_at(b, 32)? != d.volume_bytes
            || u64_at(b, 40)? != d.base
            || u64_at(b, 48)? != d.bytes
            || u64_at(b, 56)? != d.number
            || u16_at(b, 64)? != d.sequence
        {
            return Err(EUCLEAN);
        }
        if bytes(b, 66, 2)? != [0; 2]
            || bytes(b, 82, 6)? != [0; 6]
            || (version < 3 && bytes(b, 108, 20)? != [0; 20])
        {
            return Err(EUCLEAN);
        }
        let state = u32_at(b, 12)?;
        let kind = if version == 1 {
            if u32_at(b, 104)? != 0 {
                return Err(EUCLEAN);
            }
            if state == CLEAN {
                0
            } else {
                KIND_DATA
            }
        } else {
            u32_at(b, 104)?
        };
        let mut h = Self {
            kind,
            argument: u64_at(b, 108)?,
            write_offset: u64_at(b, 116)?,
            write_length: u32_at(b, 124)?,
            generation: u64_at(b, 16)?,
            state: u32_at(b, 12)?,
            target_number: u64_at(b, 72)?,
            target_sequence: u16_at(b, 80)?,
            offset: u64_at(b, 88)?,
            length: u64_at(b, 96)?,
            count: u32_at(b, 68)? as usize,
            items: [EMPTY_ITEM; MAX_BLOCKS],
        };
        for (i, e) in h.items.iter_mut().enumerate() {
            let at = ENTRY_AT
                .checked_add(i.checked_mul(ENTRY_SIZE).ok_or(OVERFLOW)?)
                .ok_or(OVERFLOW)?;
            e.target = u64_at(b, at)?;
            e.checksum = u32_at(b, at.checked_add(8).ok_or(OVERFLOW)?)?;
            e.new_checksum = u32_at(b, at.checked_add(12).ok_or(OVERFLOW)?)?;
            if version == 1 && e.new_checksum != 0 {
                return Err(EUCLEAN);
            }
        }
        let rest = ENTRY_AT + ENTRY_SIZE * MAX_BLOCKS;
        if b.get(rest..CRC_AT).ok_or(EIO)?.iter().any(|x| *x != 0) {
            return Err(EUCLEAN);
        }
        h.validate(d)?;
        Ok(h)
    }
}

// Invalid/torn checksums may be the interrupted alternating write.
// A checksum-consistent magic-bearing header is NOT a torn slot. Refuse
// semantic corruption/unknown kinds or identity instead of treating such
// a header as absent and possibly selecting an older clean generation.
fn parse_slot(d: &Desc, b: &[u8]) -> Res<Option<Header>> {
    match Header::parse(d, b) {
        Ok(h) => Ok(Some(h)),
        Err(e)
            if b.len() == BLOCK
                && bytes(b, 0, 8)? == MAGIC
                && u32_at(b, CRC_AT)? == crc32c(bytes(b, 0, CRC_AT)?) =>
        {
            Err(e)
        }
        Err(_) => Ok(None),
    }
}

pub(crate) trait Io {
    fn read(&mut self, off: u64, buf: &mut [u8]) -> Res<()>;
    fn write(&mut self, off: u64, buf: &[u8]) -> Res<()>;
    fn flush(&mut self) -> Res<()>;
}

pub(crate) struct Journal {
    pub desc: Desc,
    pub header: Header,
    slot: usize,
}
impl Journal {
    /// Select highest valid header. Initialization is explicit and allowed
    /// solely if both header blocks are entirely zero. Payload is written
    /// and flushed before PREPARED is published, and target blocks are never
    /// touched unless PREPARED itself has completed its flush.
    pub(crate) fn open(io: &mut impl Io, desc: Desc, init: bool, scratch: &mut [u8]) -> Res<Self> {
        desc.check()?;
        if scratch.len() != BLOCK {
            return Err(EINVAL);
        }
        io.read(desc.block(0)?, scratch)?;
        let zero0 = scratch.iter().all(|x| *x == 0);
        let h0 = parse_slot(&desc, scratch)?;
        io.read(desc.block(1)?, scratch)?;
        let zero1 = scratch.iter().all(|x| *x == 0);
        let h1 = parse_slot(&desc, scratch)?;
        let (header, slot) = match (h0, h1) {
            (Some(a), Some(b)) => {
                // Alternating slots have adjacent generations. Equal or
                // disconnected generations indicate invalid journal history.
                if a.generation.checked_add(1) == Some(b.generation) {
                    (b, 1)
                } else if b.generation.checked_add(1) == Some(a.generation) {
                    (a, 0)
                } else {
                    return Err(EUCLEAN);
                }
            }
            (Some(a), None) => (a, 0),
            (None, Some(b)) => (b, 1),
            (None, None) => {
                if !zero0 || !zero1 || !init {
                    return Err(EUCLEAN);
                }
                let a = Header::clean(1);
                a.encode(&desc, scratch)?;
                io.write(desc.block(0)?, scratch)?;
                io.flush()?;
                let b = Header::clean(2);
                b.encode(&desc, scratch)?;
                io.write(desc.block(1)?, scratch)?;
                io.flush()?;
                (b, 1)
            }
        };
        Ok(Self { desc, header, slot })
    }

    fn publish(&mut self, io: &mut impl Io, h: Header, scratch: &mut [u8]) -> Res<()> {
        if h.generation != self.header.generation.checked_add(1).ok_or(OVERFLOW)? {
            return Err(EUCLEAN);
        }
        let next = 1usize.checked_sub(self.slot).ok_or(EUCLEAN)?;
        h.encode(&self.desc, scratch)?;
        io.write(self.desc.block(next)?, scratch)?;
        io.flush()?;
        self.header = h;
        self.slot = next;
        Ok(())
    }
    fn clear(&mut self, io: &mut impl Io, scratch: &mut [u8]) -> Res<()> {
        let generation = self.header.generation.checked_add(1).ok_or(OVERFLOW)?;
        self.publish(io, Header::clean(generation), scratch)
    }
    pub(crate) fn compare_plan(&self, plan: &[u64]) -> Res<()> {
        if !self.header.pending() || plan.len() != self.header.count {
            return Err(EUCLEAN);
        }
        let items = self.header.items.get(..self.header.count).ok_or(EIO)?;
        if !items.iter().zip(plan).all(|(item, p)| item.target == *p) {
            return Err(EUCLEAN);
        }
        Ok(())
    }
    /// Caller has proved that the pending target is an ordinary data stream
    /// on the same volume and computed the same physical plan. Validate ALL
    /// payload checksums before restoring even a single block; recovery is
    /// idempotent while PREPARED remains the latest durable header.
    pub(crate) fn read_old(&self, io: &mut impl Io, index: usize, scratch: &mut [u8]) -> Res<()> {
        if scratch.len() != BLOCK || index >= self.header.count {
            return Err(EINVAL);
        }
        let item = self.header.items.get(index).ok_or(EIO)?;
        io.read(
            self.desc.block(index.checked_add(2).ok_or(OVERFLOW)?)?,
            scratch,
        )?;
        if crc32c(scratch) != item.checksum {
            return Err(EUCLEAN);
        }
        Ok(())
    }
    pub(crate) fn read_new(&self, io: &mut impl Io, index: usize, scratch: &mut [u8]) -> Res<()> {
        if !matches!(
            self.header.kind,
            KIND_CREATE
                | KIND_RESIZE
                | KIND_ALLOCATE
                | KIND_GROW_ONE
                | KIND_FREE_ONE
                | KIND_GROW_TWO
                | KIND_MAPPED_RESIZE
                | KIND_GROW_MANY
        ) || scratch.len() != BLOCK
            || index >= self.header.count
        {
            return Err(EINVAL);
        }
        let item = self.header.items.get(index).ok_or(EIO)?;
        let slot = self
            .header
            .count
            .checked_add(index)
            .and_then(|n| n.checked_add(2))
            .ok_or(OVERFLOW)?;
        io.read(self.desc.block(slot)?, scratch)?;
        if crc32c(scratch) != item.new_checksum {
            return Err(EUCLEAN);
        }
        Ok(())
    }
    pub(crate) fn recover(
        &mut self,
        io: &mut impl Io,
        plan: &[u64],
        scratch: &mut [u8],
    ) -> Res<()> {
        self.compare_plan(plan)?;
        let h = self.header;
        let items = h.items.get(..h.count).ok_or(EIO)?;
        for i in 0..h.count {
            self.read_old(io, i, scratch)?;
            if matches!(
                h.kind,
                KIND_CREATE
                    | KIND_RESIZE
                    | KIND_ALLOCATE
                    | KIND_GROW_ONE
                    | KIND_FREE_ONE
                    | KIND_GROW_TWO
                    | KIND_MAPPED_RESIZE
                    | KIND_GROW_MANY
            ) {
                self.read_new(io, i, scratch)?;
            }
        }
        if h.kind == KIND_FREE_ONE {
            // The fifth item is a read-only witness, not a write target.
            // Parser recovery additionally checks exact full bytes before
            // any replay. Retain the CRC check at this lower layer too.
            let witness = items.get(4).ok_or(EIO)?;
            if witness.checksum != witness.new_checksum {
                return Err(EUCLEAN);
            }
            io.read(witness.target, scratch)?;
            if crc32c(scratch) != witness.checksum {
                return Err(EUCLEAN);
            }
        }
        if h.committed() {
            if !matches!(
                h.kind,
                KIND_RESIDENT
                    | KIND_CREATE
                    | KIND_RESIZE
                    | KIND_ALLOCATE
                    | KIND_GROW_ONE
                    | KIND_FREE_ONE
                    | KIND_GROW_TWO
                    | KIND_MAPPED_RESIZE
                    | KIND_GROW_MANY
            ) {
                return Err(EUCLEAN);
            }
            // COMMITTED proves new target blocks durable. Verify their exact
            // CRC before clearing the dirty marker. Never roll them back.
            for item in items.get(1..).ok_or(EIO)? {
                io.read(item.target, scratch)?;
                if crc32c(scratch) != item.new_checksum {
                    return Err(EUCLEAN);
                }
            }
        } else if h.kind == KIND_DATA {
            for (i, item) in items.iter().enumerate() {
                self.read_old(io, i, scratch)?;
                io.write(item.target, scratch)?;
            }
            io.flush()?;
        } else if h.kind == KIND_ALLOCATE {
            // Undo must remove the mapping and its parent key durably
            // BEFORE restoring the formerly free bitmap bit. Keep the
            // volume dirty until even the old free-cluster bytes are back.
            for i in [3usize, 4, 2, 1] {
                let item = items.get(i).ok_or(EIO)?;
                self.read_old(io, i, scratch)?;
                io.write(item.target, scratch)?;
                if i != 3 {
                    io.flush()?;
                }
            }
        } else if h.kind == KIND_GROW_MANY {
            // Remove newly allocated mapping and duplicated parent size,
            // then release its native bitmap bit, then restore every old
            // data block including the prior bytes of the free cluster.
            let metadata = h.count.checked_sub(2).ok_or(EUCLEAN)?;
            for i in metadata..h.count {
                let item = items.get(i).ok_or(EIO)?;
                self.read_old(io, i, scratch)?;
                io.write(item.target, scratch)?;
            }
            io.flush()?;
            let bitmap = metadata.checked_sub(1).ok_or(EUCLEAN)?;
            let item = items.get(bitmap).ok_or(EIO)?;
            self.read_old(io, bitmap, scratch)?;
            io.write(item.target, scratch)?;
            io.flush()?;
            for i in 1..bitmap {
                let item = items.get(i).ok_or(EIO)?;
                self.read_old(io, i, scratch)?;
                io.write(item.target, scratch)?;
            }
            io.flush()?;
        } else if h.kind == KIND_MAPPED_RESIZE {
            // Restore old size/duplicated index then old initialized bytes
            // of all retained clusters, with allocation bitmap untouched.
            let metadata = h.count.checked_sub(2).ok_or(EUCLEAN)?;
            for i in metadata..h.count {
                let item = items.get(i).ok_or(EIO)?;
                self.read_old(io, i, scratch)?;
                io.write(item.target, scratch)?;
            }
            io.flush()?;
            for i in 1..metadata {
                let item = items.get(i).ok_or(EIO)?;
                self.read_old(io, i, scratch)?;
                io.write(item.target, scratch)?;
            }
            io.flush()?;
        } else if h.kind == KIND_GROW_TWO {
            // Remove the second mapping and duplicated parent size before
            // freeing its bitmap bit. Restore both original data clusters
            // (including the formerly free cluster's old bytes) last.
            for i in [4usize, 5, 3, 1, 2] {
                let item = items.get(i).ok_or(EIO)?;
                self.read_old(io, i, scratch)?;
                io.write(item.target, scratch)?;
                if i != 4 && i != 1 {
                    io.flush()?;
                }
            }
        } else if h.kind == KIND_FREE_ONE {
            // Re-reserve the old allocation durably BEFORE restoring any
            // MFT DATA run or its parent key. Data witness never overwritten.
            for i in [3usize, 1, 2] {
                let item = items.get(i).ok_or(EIO)?;
                self.read_old(io, i, scratch)?;
                io.write(item.target, scratch)?;
                if i != 1 {
                    io.flush()?;
                }
            }
        } else if h.kind == KIND_GROW_ONE {
            // Existing reservation remains set. Restore original size and
            // parent metadata first, then original data bytes before clean.
            for i in [2usize, 3, 1] {
                let item = items.get(i).ok_or(EIO)?;
                self.read_old(io, i, scratch)?;
                io.write(item.target, scratch)?;
                if i != 2 {
                    io.flush()?;
                }
            }
        } else {
            // Restore metadata target(s) and flush before clearing the
            // original dirty marker. Repeated recovery remains idempotent.
            for i in 1..h.count {
                let item = items.get(i).ok_or(EIO)?;
                self.read_old(io, i, scratch)?;
                io.write(item.target, scratch)?;
            }
            io.flush()?;
        }
        if h.kind != KIND_DATA {
            self.read_old(io, 0, scratch)?;
            io.write(items.first().ok_or(EIO)?.target, scratch)?;
            io.flush()?;
        }
        self.clear(io, scratch)
    }

    /// Synchronous undo transaction. The new data consists of full aligned
    /// buffers, with partial-byte RMW already performed by the caller.
    /// On any failure stop; do not overwrite the pending log. Reopen/recover
    /// on a subsequent mount. The caller latches all writes off.
    pub(crate) fn transact(
        &mut self,
        io: &mut impl Io,
        number: u64,
        seq: u16,
        offset: u64,
        length: u64,
        plan: &[u64],
        new_data: &[u8],
        scratch: &mut [u8],
    ) -> Res<()> {
        if self.header.pending() {
            return Err(EUCLEAN);
        }
        if scratch.len() != BLOCK
            || plan.is_empty()
            || plan.len() > MAX_BLOCKS
            || new_data.len() != plan.len().checked_mul(BLOCK).ok_or(OVERFLOW)?
        {
            return Err(EINVAL);
        }
        let generation = self.header.generation.checked_add(1).ok_or(OVERFLOW)?;
        // Reserve both generation increments before issuing any I/O.
        generation.checked_add(1).ok_or(OVERFLOW)?;
        let mut h = Header {
            generation,
            state: PREPARED,
            kind: KIND_DATA,
            target_number: number,
            target_sequence: seq,
            offset,
            length,
            argument: 0,
            write_offset: 0,
            write_length: 0,
            count: plan.len(),
            items: [EMPTY_ITEM; MAX_BLOCKS],
        };
        for ((item, target), new) in h
            .items
            .iter_mut()
            .zip(plan)
            .zip(new_data.chunks_exact(BLOCK))
        {
            item.target = *target;
            item.new_checksum = crc32c(new);
        }
        h.validate(&self.desc)?;
        for (i, item) in h
            .items
            .get_mut(..h.count)
            .ok_or(EIO)?
            .iter_mut()
            .enumerate()
        {
            io.read(item.target, scratch)?;
            item.checksum = crc32c(scratch);
            io.write(self.desc.block(i.checked_add(2).ok_or(OVERFLOW)?)?, scratch)?;
        }
        io.flush()?;
        self.publish(io, h, scratch)?;
        for (item, buf) in h
            .items
            .get(..h.count)
            .ok_or(EIO)?
            .iter()
            .zip(new_data.chunks_exact(BLOCK))
        {
            io.write(item.target, buf)?;
        }
        io.flush()?;
        self.clear(io, scratch)
    }

    /// Metadata variant: first target is a new NTFS dirty flag block; second
    /// target is a validated resident file record block. After PREPARED is
    /// durable, mark dirty durably, apply metadata durably, publish COMMITTED,
    /// restore original dirty flag durably, then CLEAN. COMMITTED recovery
    /// only finalizes dirty flag, whereas PREPARED recovery undoes.
    pub(crate) fn transact_resident(
        &mut self,
        io: &mut impl Io,
        number: u64,
        seq: u16,
        offset: u64,
        length: u64,
        plan: &[u64],
        new_data: &[u8],
        scratch: &mut [u8],
    ) -> Res<()> {
        if self.header.pending() {
            return Err(EUCLEAN);
        }
        if plan.len() != 2 || new_data.len() != 2 * BLOCK || scratch.len() != BLOCK {
            return Err(EINVAL);
        }
        let generation = self.header.generation.checked_add(1).ok_or(OVERFLOW)?;
        generation.checked_add(2).ok_or(OVERFLOW)?;
        let mut h = Header {
            generation,
            state: PREPARED,
            kind: KIND_RESIDENT,
            target_number: number,
            target_sequence: seq,
            offset,
            length,
            argument: 0,
            write_offset: 0,
            write_length: 0,
            count: 2,
            items: [EMPTY_ITEM; MAX_BLOCKS],
        };
        for ((item, target), new) in h
            .items
            .iter_mut()
            .zip(plan)
            .zip(new_data.chunks_exact(BLOCK))
        {
            item.target = *target;
            item.new_checksum = crc32c(new);
        }
        h.validate(&self.desc)?;
        for (i, item) in h.items.get_mut(..2).ok_or(EIO)?.iter_mut().enumerate() {
            io.read(item.target, scratch)?;
            item.checksum = crc32c(scratch);
            io.write(self.desc.block(i.checked_add(2).ok_or(OVERFLOW)?)?, scratch)?;
        }
        io.flush()?;
        self.publish(io, h, scratch)?;
        let items = h.items.get(..2).ok_or(EIO)?;
        io.write(
            items.first().ok_or(EIO)?.target,
            new_data.get(..BLOCK).ok_or(EIO)?,
        )?;
        io.flush()?;
        io.write(
            items.get(1).ok_or(EIO)?.target,
            new_data.get(BLOCK..).ok_or(EIO)?,
        )?;
        io.flush()?;
        let mut committed = h;
        committed.generation = committed.generation.checked_add(1).ok_or(OVERFLOW)?;
        committed.state = COMMITTED;
        self.publish(io, committed, scratch)?;
        self.read_old(io, 0, scratch)?;
        io.write(items.first().ok_or(EIO)?.target, scratch)?;
        io.flush()?;
        self.clear(io, scratch)
    }

    /// Bounded namespace create: four verified distinct metadata blocks,
    /// saved both old and new. New images let recovery independently
    /// reconstruct the operation and validate exact old/new mixtures.
    pub(crate) fn transact_create(
        &mut self,
        io: &mut impl Io,
        number: u64,
        seq: u16,
        parent: u64,
        parent_seq: u16,
        plan: &[u64],
        new_data: &[u8],
        scratch: &mut [u8],
    ) -> Res<()> {
        self.transact_namespace(
            io,
            KIND_CREATE,
            number,
            seq,
            parent,
            parent_seq,
            0,
            0,
            0,
            plan,
            new_data,
            scratch,
        )
    }
    pub(crate) fn transact_resize(
        &mut self,
        io: &mut impl Io,
        number: u64,
        seq: u16,
        parent: u64,
        parent_seq: u16,
        new_size: u64,
        write_offset: u64,
        write_length: u32,
        plan: &[u64],
        new_data: &[u8],
        scratch: &mut [u8],
    ) -> Res<()> {
        self.transact_namespace(
            io,
            KIND_RESIZE,
            number,
            seq,
            parent,
            parent_seq,
            new_size,
            write_offset,
            write_length,
            plan,
            new_data,
            scratch,
        )
    }
    /// One cluster resident-to-nonresident allocation. The physical plan
    /// is [dirty, data, volume bitmap, target record, parent record]. All
    /// old/new blocks are saved, including previously free data bytes.
    pub(crate) fn transact_allocate(
        &mut self,
        io: &mut impl Io,
        number: u64,
        seq: u16,
        parent: u64,
        parent_seq: u16,
        new_size: u64,
        write_offset: u64,
        write_length: u32,
        plan: &[u64],
        new_data: &[u8],
        scratch: &mut [u8],
    ) -> Res<()> {
        self.transact_namespace(
            io,
            KIND_ALLOCATE,
            number,
            seq,
            parent,
            parent_seq,
            new_size,
            write_offset,
            write_length,
            plan,
            new_data,
            scratch,
        )
    }
    pub(crate) fn transact_grow_one(
        &mut self,
        io: &mut impl Io,
        number: u64,
        seq: u16,
        parent: u64,
        parent_seq: u16,
        new_size: u64,
        write_offset: u64,
        write_length: u32,
        plan: &[u64],
        new_data: &[u8],
        scratch: &mut [u8],
    ) -> Res<()> {
        self.transact_namespace(
            io,
            KIND_GROW_ONE,
            number,
            seq,
            parent,
            parent_seq,
            new_size,
            write_offset,
            write_length,
            plan,
            new_data,
            scratch,
        )
    }
    pub(crate) fn transact_free_one(
        &mut self,
        io: &mut impl Io,
        number: u64,
        seq: u16,
        parent: u64,
        parent_seq: u16,
        plan: &[u64],
        new_data: &[u8],
        scratch: &mut [u8],
    ) -> Res<()> {
        self.transact_namespace(
            io,
            KIND_FREE_ONE,
            number,
            seq,
            parent,
            parent_seq,
            0,
            0,
            0,
            plan,
            new_data,
            scratch,
        )
    }

    pub(crate) fn transact_two(
        &mut self,
        io: &mut impl Io,
        number: u64,
        seq: u16,
        parent: u64,
        parent_seq: u16,
        new_size: u64,
        write_offset: u64,
        write_length: u32,
        plan: &[u64],
        new_data: &[u8],
        scratch: &mut [u8],
    ) -> Res<()> {
        self.transact_namespace(
            io,
            KIND_GROW_TWO,
            number,
            seq,
            parent,
            parent_seq,
            new_size,
            write_offset,
            write_length,
            plan,
            new_data,
            scratch,
        )
    }

    pub(crate) fn transact_mapped(
        &mut self,
        io: &mut impl Io,
        number: u64,
        seq: u16,
        parent: u64,
        parent_seq: u16,
        new_size: u64,
        write_offset: u64,
        write_length: u32,
        plan: &[u64],
        new_data: &[u8],
        scratch: &mut [u8],
    ) -> Res<()> {
        self.transact_namespace(
            io,
            KIND_MAPPED_RESIZE,
            number,
            seq,
            parent,
            parent_seq,
            new_size,
            write_offset,
            write_length,
            plan,
            new_data,
            scratch,
        )
    }

    pub(crate) fn transact_many(
        &mut self,
        io: &mut impl Io,
        number: u64,
        seq: u16,
        parent: u64,
        parent_seq: u16,
        new_size: u64,
        write_offset: u64,
        write_length: u32,
        plan: &[u64],
        new_data: &[u8],
        scratch: &mut [u8],
    ) -> Res<()> {
        self.transact_namespace(
            io,
            KIND_GROW_MANY,
            number,
            seq,
            parent,
            parent_seq,
            new_size,
            write_offset,
            write_length,
            plan,
            new_data,
            scratch,
        )
    }

    fn transact_namespace(
        &mut self,
        io: &mut impl Io,
        kind: u32,
        number: u64,
        seq: u16,
        parent: u64,
        parent_seq: u16,
        argument: u64,
        write_offset: u64,
        write_length: u32,
        plan: &[u64],
        new_data: &[u8],
        scratch: &mut [u8],
    ) -> Res<()> {
        let count = match kind {
            KIND_CREATE => 4,
            KIND_RESIZE => 3,
            KIND_ALLOCATE => 5,
            KIND_GROW_ONE => 4,
            KIND_FREE_ONE => 5,
            KIND_GROW_TWO => 6,
            KIND_MAPPED_RESIZE if (5..=7).contains(&plan.len()) => plan.len(),
            KIND_GROW_MANY if (7..=8).contains(&plan.len()) => plan.len(),
            _ => return Err(EINVAL),
        };
        if self.header.pending() {
            return Err(EUCLEAN);
        }
        if plan.len() != count || new_data.len() != count * BLOCK || scratch.len() != BLOCK {
            return Err(EINVAL);
        }
        let generation = self.header.generation.checked_add(1).ok_or(OVERFLOW)?;
        generation.checked_add(2).ok_or(OVERFLOW)?;
        let mut h = Header {
            generation,
            state: PREPARED,
            kind,
            target_number: number,
            target_sequence: seq,
            offset: parent,
            length: parent_seq as u64,
            argument,
            write_offset,
            write_length,
            count,
            items: [EMPTY_ITEM; MAX_BLOCKS],
        };
        for ((item, target), new) in h
            .items
            .iter_mut()
            .zip(plan)
            .zip(new_data.chunks_exact(BLOCK))
        {
            item.target = *target;
            item.new_checksum = crc32c(new);
        }
        h.validate(&self.desc)?;
        for (i, (item, new)) in h
            .items
            .get_mut(..count)
            .ok_or(EIO)?
            .iter_mut()
            .zip(new_data.chunks_exact(BLOCK))
            .enumerate()
        {
            io.read(item.target, scratch)?;
            if kind == KIND_FREE_ONE && i == 4 && scratch != new {
                return Err(EUCLEAN);
            }
            item.checksum = crc32c(scratch);
            io.write(self.desc.block(i.checked_add(2).ok_or(OVERFLOW)?)?, scratch)?;
            io.write(
                self.desc.block(
                    i.checked_add(count)
                        .and_then(|n| n.checked_add(2))
                        .ok_or(OVERFLOW)?,
                )?,
                new,
            )?;
        }
        io.flush()?;
        self.publish(io, h, scratch)?;
        let items = h.items.get(..count).ok_or(EIO)?;
        io.write(
            items.first().ok_or(EIO)?.target,
            new_data.get(..BLOCK).ok_or(EIO)?,
        )?;
        io.flush()?;
        for i in 1..count {
            if kind == KIND_FREE_ONE && i == 4 {
                // Immutable witness: logged and verified, NEVER written.
                continue;
            }
            let at = i.checked_mul(BLOCK).ok_or(OVERFLOW)?;
            io.write(
                items.get(i).ok_or(EIO)?.target,
                new_data
                    .get(at..at.checked_add(BLOCK).ok_or(OVERFLOW)?)
                    .ok_or(EIO)?,
            )?;
            // Allocation ordering is stronger than the namespace-only
            // group: initialize all new data before publishing its bitmap
            // reservation, and reserve it durably before any MFT mapping.
            if (kind == KIND_ALLOCATE && (i == 1 || i == 2))
                || (kind == KIND_GROW_ONE && i == 1)
                || (kind == KIND_FREE_ONE && i == 2)
                || (kind == KIND_GROW_TWO && (i == 2 || i == 3))
                || (kind == KIND_MAPPED_RESIZE && i == count - 3)
                || (kind == KIND_GROW_MANY && (i == count - 4 || i == count - 3))
            {
                io.flush()?;
            }
        }
        io.flush()?;
        let mut committed = h;
        committed.generation = committed.generation.checked_add(1).ok_or(OVERFLOW)?;
        committed.state = COMMITTED;
        self.publish(io, committed, scratch)?;
        self.read_old(io, 0, scratch)?;
        io.write(items.first().ok_or(EIO)?.target, scratch)?;
        io.flush()?;
        self.clear(io, scratch)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{vec, vec::Vec};
    #[derive(Clone, Copy, Debug)]
    enum Cut {
        Before,
        After,
        Torn,
    }
    struct Sim {
        live: Vec<u8>,
        durable: Vec<u8>,
        step: usize,
        fail: Option<(usize, Cut)>,
        forbidden_write: Option<u64>,
    }
    impl Sim {
        fn new() -> Self {
            let mem = vec![0; 1024 * 1024];
            Self {
                live: mem.clone(),
                durable: mem,
                step: 0,
                fail: None,
                forbidden_write: None,
            }
        }
        fn cut(&mut self) -> Option<Cut> {
            self.step += 1;
            match self.fail {
                Some((n, c)) if n == self.step => Some(c),
                _ => None,
            }
        }
        fn crash(&mut self) {
            self.live.clone_from(&self.durable);
            self.step = 0;
            self.fail = None;
        }
    }
    impl Io for Sim {
        fn read(&mut self, off: u64, buf: &mut [u8]) -> Res<()> {
            let i = off as usize;
            buf.copy_from_slice(&self.live[i..i + buf.len()]);
            Ok(())
        }
        fn write(&mut self, off: u64, buf: &[u8]) -> Res<()> {
            assert_ne!(
                self.forbidden_write,
                Some(off),
                "immutable witness was written"
            );
            let i = off as usize;
            match self.cut() {
                Some(Cut::Before) => Err(EIO),
                Some(Cut::After) => {
                    self.live[i..i + buf.len()].copy_from_slice(buf);
                    self.durable[i..i + buf.len()].copy_from_slice(buf);
                    Err(EIO)
                }
                Some(Cut::Torn) => {
                    let n = buf.len() / 2;
                    self.live[i..i + n].copy_from_slice(&buf[..n]);
                    self.durable[i..i + n].copy_from_slice(&buf[..n]);
                    Err(EIO)
                }
                None => {
                    self.live[i..i + buf.len()].copy_from_slice(buf);
                    Ok(())
                }
            }
        }
        fn flush(&mut self) -> Res<()> {
            match self.cut() {
                Some(Cut::Before) => Err(EIO),
                Some(Cut::After) | Some(Cut::Torn) => {
                    self.durable.clone_from(&self.live);
                    Err(EIO)
                }
                None => {
                    self.durable.clone_from(&self.live);
                    Ok(())
                }
            }
        }
    }
    fn desc() -> Desc {
        Desc {
            base: 512 * 1024,
            bytes: JOURNAL_BYTES,
            volume_bytes: 1024 * 1024,
            serial: 0x1234abcd,
            number: 88,
            sequence: 1,
            reserved: [0; 6],
        }
    }
    const TARGET: [u64; 2] = [64 * 1024, 128 * 1024];
    fn seed() -> Sim {
        let mut io = Sim::new();
        io.live[TARGET[0] as usize..TARGET[0] as usize + BLOCK].fill(0x36);
        io.live[TARGET[1] as usize..TARGET[1] as usize + BLOCK].fill(0x87);
        io.durable.clone_from(&io.live);
        let mut scratch = [0; BLOCK];
        Journal::open(&mut io, desc(), true, &mut scratch).unwrap();
        io.crash();
        io
    }
    fn pair(io: &Sim) -> (Vec<u8>, Vec<u8>) {
        (
            io.durable[TARGET[0] as usize..TARGET[0] as usize + BLOCK].to_vec(),
            io.durable[TARGET[1] as usize..TARGET[1] as usize + BLOCK].to_vec(),
        )
    }
    #[test]
    fn checksum_and_identity() {
        assert_eq!(crc32c(b"123456789"), 0xe3069283);
        let mut io = seed();
        let mut buf = [0; BLOCK];
        let mut d = desc();
        d.serial ^= 1;
        assert!(Journal::open(&mut io, d, false, &mut buf).is_err());
    }
    #[test]
    fn every_write_flush_cut_undo_is_atomic() {
        for cut in [Cut::Before, Cut::After, Cut::Torn] {
            for step in 1..=12 {
                let mut io = seed();
                let old = pair(&io);
                let mut scratch = [0; BLOCK];
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                let new = vec![0x4a; BLOCK * 2];
                io.fail = Some((step, cut));
                io.step = 0;
                let result = j.transact(&mut io, 17, 1, 0, 8192, &TARGET, &new, &mut scratch);
                io.crash();
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                if j.header.pending() {
                    j.recover(&mut io, &TARGET, &mut scratch).unwrap();
                }
                let got = pair(&io);
                let committed = (vec![0x4a; BLOCK], vec![0x4a; BLOCK]);
                assert!(got == old || got == committed, "cut {cut:?}, step {step}");
                if result.is_ok() {
                    assert_eq!(got, committed);
                }
                assert!(!j.header.pending());
            }
        }
    }
    #[test]
    fn repeated_cuts_during_undo_are_idempotent() {
        for cut in [Cut::Before, Cut::After, Cut::Torn] {
            for step in 1..=6 {
                let mut io = seed();
                let old = pair(&io);
                let mut scratch = [0; BLOCK];
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                // Error after the first target write persisted.
                io.fail = Some((6, Cut::After));
                io.step = 0;
                assert!(j
                    .transact(
                        &mut io,
                        17,
                        1,
                        0,
                        8192,
                        &TARGET,
                        &vec![0xee; BLOCK * 2],
                        &mut scratch
                    )
                    .is_err());
                io.crash();
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                assert!(j.header.pending());
                io.step = 0;
                io.fail = Some((step, cut));
                let _ = j.recover(&mut io, &TARGET, &mut scratch);
                io.crash();
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                if j.header.pending() {
                    j.recover(&mut io, &TARGET, &mut scratch).unwrap();
                }
                assert_eq!(pair(&io), old);
            }
        }
    }
    #[test]
    fn tampered_payload_or_plan_refused_before_any_restore() {
        let mut io = seed();
        let mut scratch = [0; BLOCK];
        let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
        io.fail = Some((6, Cut::After));
        io.step = 0;
        assert!(j
            .transact(
                &mut io,
                17,
                1,
                0,
                8192,
                &TARGET,
                &vec![0xee; BLOCK * 2],
                &mut scratch
            )
            .is_err());
        io.crash();
        let before = pair(&io);
        let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
        assert_eq!(
            j.recover(&mut io, &[TARGET[0], TARGET[0]], &mut scratch),
            Err(EUCLEAN)
        );
        let p = desc().block(3).unwrap() as usize;
        io.live[p] ^= 1;
        io.durable[p] ^= 1;
        assert_eq!(j.recover(&mut io, &TARGET, &mut scratch), Err(EUCLEAN));
        assert_eq!(pair(&io), before);
    }
    #[test]
    fn journal_only_initializes_zero_headers_and_refuses_bad_targets() {
        let mut io = Sim::new();
        let d = desc();
        let mut scratch = [0; BLOCK];
        assert!(Journal::open(&mut io, d, false, &mut scratch).is_err());
        io.live[d.base as usize] = 1;
        assert!(Journal::open(&mut io, d, true, &mut scratch).is_err());
        let mut io = seed();
        let before = io.durable.clone();
        let mut j = Journal::open(&mut io, d, false, &mut scratch).unwrap();
        assert!(j
            .transact(
                &mut io,
                17,
                1,
                0,
                8192,
                &[TARGET[0], TARGET[0]],
                &vec![1; BLOCK * 2],
                &mut scratch
            )
            .is_err());
        assert!(j
            .transact(
                &mut io,
                17,
                1,
                0,
                8192,
                &[TARGET[0], d.base],
                &vec![1; BLOCK * 2],
                &mut scratch
            )
            .is_err());
        assert_eq!(io.durable, before);
    }
    #[test]
    fn resident_metadata_dirty_commit_all_cuts() {
        for cut in [Cut::Before, Cut::After, Cut::Torn] {
            for step in 1..=17 {
                let mut io = seed();
                let old = pair(&io);
                let mut scratch = [0; BLOCK];
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                let mut new = vec![0xdb; BLOCK * 2];
                new[BLOCK..].fill(0xc7);
                io.fail = Some((step, cut));
                io.step = 0;
                let result =
                    j.transact_resident(&mut io, 17, 1, 13, 37, &TARGET, &new, &mut scratch);
                io.crash();
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                let committed = j.header.committed();
                if j.header.pending() {
                    j.recover(&mut io, &TARGET, &mut scratch).unwrap();
                }
                let got = pair(&io);
                assert_eq!(got.0, old.0, "dirty flag must be restored: {cut:?} {step}");
                assert!(got.1 == old.1 || got.1 == vec![0xc7; BLOCK]);
                if committed || result.is_ok() {
                    assert_eq!(got.1, vec![0xc7; BLOCK]);
                }
                assert!(!j.header.pending());
            }
        }
    }
    #[test]
    fn resident_committed_finalization_and_checksum_fail_closed() {
        let mut io = seed();
        let old = pair(&io);
        let mut scratch = [0; BLOCK];
        let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
        let mut new = vec![0xdb; BLOCK * 2];
        new[BLOCK..].fill(0xc7);
        // Interrupt *after* COMMITTED, before restoring the dirty flag.
        io.fail = Some((12, Cut::Before));
        io.step = 0;
        assert!(j
            .transact_resident(&mut io, 17, 1, 13, 37, &TARGET, &new, &mut scratch)
            .is_err());
        io.crash();
        let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
        assert!(j.header.committed());
        let target = TARGET[1] as usize;
        io.live[target] ^= 1;
        io.durable[target] ^= 1;
        assert_eq!(j.recover(&mut io, &TARGET, &mut scratch), Err(EUCLEAN));
        assert_eq!(pair(&io).0, vec![0xdb; BLOCK]);
        io.live[target] ^= 1;
        io.durable[target] ^= 1;
        j.recover(&mut io, &TARGET, &mut scratch).unwrap();
        assert_eq!(pair(&io), (old.0, vec![0xc7; BLOCK]));
    }
    #[test]
    fn four_block_create_journal_all_cut_points() {
        let plan = [64 * 1024u64, 128 * 1024, 8192, 192 * 1024];
        for cut in [Cut::Before, Cut::After, Cut::Torn] {
            for step in 1..=25 {
                let mut io = seed();
                let mut old = vec![0u8; 4 * BLOCK];
                let mut new = vec![0u8; 4 * BLOCK];
                for (i, p) in plan.iter().enumerate() {
                    let v = *p as usize;
                    old[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
                    new[i * BLOCK..(i + 1) * BLOCK].fill(0xa0 + i as u8);
                }
                let mut scratch = [0; BLOCK];
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                io.step = 0;
                io.fail = Some((step, cut));
                let result = j.transact_create(&mut io, 64, 7, 70, 2, &plan, &new, &mut scratch);
                io.crash();
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                let committed = j.header.committed();
                if j.header.pending() {
                    j.recover(&mut io, &plan, &mut scratch).unwrap();
                }
                let mut got = vec![0u8; 4 * BLOCK];
                for (i, p) in plan.iter().enumerate() {
                    let v = *p as usize;
                    got[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
                }
                assert_eq!(&got[..BLOCK], &old[..BLOCK], "dirty restore {cut:?} {step}");
                assert!(got[BLOCK..] == old[BLOCK..] || got[BLOCK..] == new[BLOCK..]);
                if committed || result.is_ok() {
                    assert_eq!(got[BLOCK..], new[BLOCK..]);
                }
                assert!(!j.header.pending());
            }
        }
    }
    #[test]
    fn three_block_resize_journal_all_cut_points() {
        let plan = [64 * 1024u64, 128 * 1024, 192 * 1024];
        for cut in [Cut::Before, Cut::After, Cut::Torn] {
            for step in 1..=22 {
                let mut io = seed();
                let mut old = vec![0; 3 * BLOCK];
                let mut new = vec![0; 3 * BLOCK];
                for (i, p) in plan.iter().enumerate() {
                    let v = *p as usize;
                    old[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
                    new[i * BLOCK..(i + 1) * BLOCK].fill(0xc0 + i as u8);
                }
                let mut scratch = [0; BLOCK];
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                io.step = 0;
                io.fail = Some((step, cut));
                let result = j.transact_resize(
                    &mut io,
                    63,
                    7,
                    70,
                    2,
                    128,
                    64,
                    64,
                    &plan,
                    &new,
                    &mut scratch,
                );
                io.crash();
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                let committed = j.header.committed();
                if j.header.pending() {
                    j.recover(&mut io, &plan, &mut scratch).unwrap();
                }
                let mut got = vec![0; 3 * BLOCK];
                for (i, p) in plan.iter().enumerate() {
                    let v = *p as usize;
                    got[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
                }
                assert_eq!(&got[..BLOCK], &old[..BLOCK]);
                assert!(got[BLOCK..] == old[BLOCK..] || got[BLOCK..] == new[BLOCK..]);
                if committed || result.is_ok() {
                    assert_eq!(got[BLOCK..], new[BLOCK..]);
                }
                assert!(!j.header.pending());
            }
        }
    }
    #[test]
    fn five_block_allocate_ordering_and_all_cut_points() {
        let plan = [64 * 1024u64, 128 * 1024, 192 * 1024, 224 * 1024, 240 * 1024];
        for cut in [Cut::Before, Cut::After, Cut::Torn] {
            for step in 1..=40 {
                let mut io = seed();
                let mut old = vec![0u8; 5 * BLOCK];
                let mut new = vec![0u8; 5 * BLOCK];
                for (i, p) in plan.iter().enumerate() {
                    let v = *p as usize;
                    old[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
                    new[i * BLOCK..(i + 1) * BLOCK].fill(0xa0 + i as u8);
                }
                let mut scratch = [0; BLOCK];
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                io.step = 0;
                io.fail = Some((step, cut));
                let result = j.transact_allocate(
                    &mut io,
                    63,
                    7,
                    70,
                    2,
                    1024,
                    512,
                    512,
                    &plan,
                    &new,
                    &mut scratch,
                );
                io.crash();
                let new_data = &new[BLOCK..2 * BLOCK];
                let new_bitmap = &new[2 * BLOCK..3 * BLOCK];
                let read = |p: u64| &io.durable[p as usize..p as usize + BLOCK];
                // Any target/parent publication (even torn) must follow
                // durable initialization and reservation of its cluster.
                if read(plan[3]) != &old[3 * BLOCK..4 * BLOCK]
                    || read(plan[4]) != &old[4 * BLOCK..5 * BLOCK]
                {
                    assert_eq!(
                        read(plan[1]),
                        new_data,
                        "data before mapping {cut:?} {step}"
                    );
                    assert_eq!(
                        read(plan[2]),
                        new_bitmap,
                        "bitmap before mapping {cut:?} {step}"
                    );
                }
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                let committed = j.header.committed();
                if j.header.pending() {
                    j.recover(&mut io, &plan, &mut scratch).unwrap();
                }
                let mut got = vec![0u8; 5 * BLOCK];
                for (i, p) in plan.iter().enumerate() {
                    let v = *p as usize;
                    got[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
                }
                assert_eq!(&got[..BLOCK], &old[..BLOCK]);
                assert!(
                    got[BLOCK..] == old[BLOCK..] || got[BLOCK..] == new[BLOCK..],
                    "{cut:?} {step}"
                );
                if committed || result.is_ok() {
                    assert_eq!(got[BLOCK..], new[BLOCK..]);
                }
                assert!(!j.header.pending());
            }
        }
    }

    #[test]
    fn checksum_valid_unknown_kind_does_not_fall_back_to_clean_slot() {
        let mut io = seed();
        let mut scratch = [0; BLOCK];
        io.read(desc().block(1).unwrap(), &mut scratch).unwrap();
        // A CRC-consistent but unsupported header is a semantic failure,
        // not an interrupted/torn publication. The older clean slot is
        // present but must not be used by the current reader.
        p32(&mut scratch, 104, 0xdead).unwrap();
        let crc = crc32c(&scratch[..CRC_AT]);
        p32(&mut scratch, CRC_AT, crc).unwrap();
        io.write(desc().block(1).unwrap(), &scratch).unwrap();
        io.flush().unwrap();
        assert!(Journal::open(&mut io, desc(), false, &mut scratch).is_err());
    }
    #[test]
    fn allocate_repeated_rollback_cuts_never_free_still_mapped_cluster() {
        let plan = [64 * 1024u64, 128 * 1024, 192 * 1024, 224 * 1024, 240 * 1024];
        let mut io = seed();
        let mut old = vec![0u8; 5 * BLOCK];
        let mut new = vec![0u8; 5 * BLOCK];
        for (i, p) in plan.iter().enumerate() {
            let v = *p as usize;
            old[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
            new[i * BLOCK..(i + 1) * BLOCK].fill(0xa0 + i as u8);
        }
        let mut scratch = [0; BLOCK];
        let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
        // 10 payload writes, log flush, PREPARED and flush, dirty+flush,
        // data+flush, bitmap+flush, target+parent+flush, COMMITTED write.
        io.step = 0;
        io.fail = Some((23, Cut::Before));
        assert!(j
            .transact_allocate(
                &mut io,
                63,
                7,
                70,
                2,
                1024,
                512,
                512,
                &plan,
                &new,
                &mut scratch
            )
            .is_err());
        io.crash();
        let pending = io.durable.clone();
        for cut in [Cut::Before, Cut::After, Cut::Torn] {
            for step in 1..=15 {
                let mut io = Sim::new();
                io.live.clone_from(&pending);
                io.durable.clone_from(&pending);
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                assert!(j.header.pending() && !j.header.committed());
                io.step = 0;
                io.fail = Some((step, cut));
                let _ = j.recover(&mut io, &plan, &mut scratch);
                io.crash();
                let read = |p: u64| &io.durable[p as usize..p as usize + BLOCK];
                if read(plan[3]) != &old[3 * BLOCK..4 * BLOCK]
                    || read(plan[4]) != &old[4 * BLOCK..5 * BLOCK]
                {
                    assert_eq!(
                        read(plan[2]),
                        &new[2 * BLOCK..3 * BLOCK],
                        "cluster not freed before mapping gone {cut:?} {step}"
                    );
                    assert_eq!(read(plan[1]), &new[BLOCK..2 * BLOCK]);
                }
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                if j.header.pending() {
                    j.recover(&mut io, &plan, &mut scratch).unwrap();
                }
                assert!(!j.header.pending());
                for (i, p) in plan.iter().enumerate() {
                    let v = *p as usize;
                    assert_eq!(&io.durable[v..v + BLOCK], &old[i * BLOCK..(i + 1) * BLOCK]);
                }
            }
        }
    }

    #[test]
    fn four_block_grow_one_ordering_and_all_cut_points() {
        let plan = [64 * 1024u64, 128 * 1024, 192 * 1024, 224 * 1024];
        for cut in [Cut::Before, Cut::After, Cut::Torn] {
            for step in 1..=34 {
                let mut io = seed();
                let mut old = vec![0u8; 4 * BLOCK];
                let mut new = vec![0u8; 4 * BLOCK];
                for (i, p) in plan.iter().enumerate() {
                    let v = *p as usize;
                    old[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
                    new[i * BLOCK..(i + 1) * BLOCK].fill(0xa0 + i as u8);
                }
                let mut scratch = [0; BLOCK];
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                io.step = 0;
                io.fail = Some((step, cut));
                let result = j.transact_grow_one(
                    &mut io,
                    63,
                    7,
                    70,
                    2,
                    904,
                    900,
                    4,
                    &plan,
                    &new,
                    &mut scratch,
                );
                io.crash();
                let read = |p: u64| &io.durable[p as usize..p as usize + BLOCK];
                if read(plan[2]) != &old[2 * BLOCK..3 * BLOCK]
                    || read(plan[3]) != &old[3 * BLOCK..4 * BLOCK]
                {
                    assert_eq!(
                        read(plan[1]),
                        &new[BLOCK..2 * BLOCK],
                        "initialized before size publication {cut:?} {step}"
                    );
                }
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                let committed = j.header.committed();
                if j.header.pending() {
                    j.recover(&mut io, &plan, &mut scratch).unwrap();
                }
                let mut got = vec![0u8; 4 * BLOCK];
                for (i, p) in plan.iter().enumerate() {
                    let v = *p as usize;
                    got[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
                }
                assert_eq!(&got[..BLOCK], &old[..BLOCK]);
                assert!(
                    got[BLOCK..] == old[BLOCK..] || got[BLOCK..] == new[BLOCK..],
                    "{cut:?} {step}"
                );
                if committed || result.is_ok() {
                    assert_eq!(got[BLOCK..], new[BLOCK..]);
                }
                assert!(!j.header.pending());
            }
        }
    }

    #[test]
    fn grow_one_repeated_rollback_cuts_never_restore_data_before_size() {
        let plan = [64 * 1024u64, 128 * 1024, 192 * 1024, 224 * 1024];
        let mut io = seed();
        let mut old = vec![0u8; 4 * BLOCK];
        let mut new = vec![0u8; 4 * BLOCK];
        for (i, p) in plan.iter().enumerate() {
            let v = *p as usize;
            old[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
            new[i * BLOCK..(i + 1) * BLOCK].fill(0xa0 + i as u8);
        }
        let mut scratch = [0; BLOCK];
        let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
        // Eight payload writes, log flush, PREPARED and flush, dirty+flush,
        // initialized data+flush, target+parent+flush, COMMITTED write.
        io.step = 0;
        io.fail = Some((19, Cut::Before));
        assert!(j
            .transact_grow_one(
                &mut io,
                63,
                7,
                70,
                2,
                904,
                900,
                4,
                &plan,
                &new,
                &mut scratch
            )
            .is_err());
        io.crash();
        let pending = io.durable.clone();
        for cut in [Cut::Before, Cut::After, Cut::Torn] {
            for step in 1..=13 {
                let mut io = Sim::new();
                io.live.clone_from(&pending);
                io.durable.clone_from(&pending);
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                assert!(j.header.pending() && !j.header.committed());
                io.step = 0;
                io.fail = Some((step, cut));
                let _ = j.recover(&mut io, &plan, &mut scratch);
                io.crash();
                let read = |p: u64| &io.durable[p as usize..p as usize + BLOCK];
                if read(plan[2]) != &old[2 * BLOCK..3 * BLOCK]
                    || read(plan[3]) != &old[3 * BLOCK..4 * BLOCK]
                {
                    assert_eq!(
                        read(plan[1]),
                        &new[BLOCK..2 * BLOCK],
                        "mapping not restored {cut:?} {step}"
                    );
                }
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                if j.header.pending() {
                    j.recover(&mut io, &plan, &mut scratch).unwrap();
                }
                assert!(!j.header.pending());
                for (i, p) in plan.iter().enumerate() {
                    let v = *p as usize;
                    assert_eq!(&io.durable[v..v + BLOCK], &old[i * BLOCK..(i + 1) * BLOCK]);
                }
            }
        }
    }

    fn free_model() -> (Sim, [u64; 5], Vec<u8>, Vec<u8>) {
        let plan = [64 * 1024u64, 128 * 1024, 192 * 1024, 224 * 1024, 240 * 1024];
        let mut io = seed();
        let mut old = vec![0u8; 5 * BLOCK];
        let mut new = vec![0u8; 5 * BLOCK];
        // Nonzero immutable physical data, real old/new witness exact.
        io.live[plan[4] as usize..plan[4] as usize + BLOCK].fill(0xc3);
        io.durable.clone_from(&io.live);
        for (i, p) in plan.iter().enumerate() {
            let v = *p as usize;
            old[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
            if i == 4 {
                new[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&old[i * BLOCK..(i + 1) * BLOCK]);
            } else {
                new[i * BLOCK..(i + 1) * BLOCK].fill(0xa0 + i as u8);
            }
        }
        io.forbidden_write = Some(plan[4]);
        (io, plan, old, new)
    }

    #[test]
    fn five_block_free_one_ordering_all_cuts_and_immutable_witness() {
        for cut in [Cut::Before, Cut::After, Cut::Torn] {
            for step in 1..=34 {
                let (mut io, plan, old, new) = free_model();
                let mut scratch = [0; BLOCK];
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                io.step = 0;
                io.fail = Some((step, cut));
                let result = j.transact_free_one(&mut io, 63, 7, 70, 2, &plan, &new, &mut scratch);
                io.crash();
                let read = |p: u64| &io.durable[p as usize..p as usize + BLOCK];
                if read(plan[3]) != &old[3 * BLOCK..4 * BLOCK] {
                    assert_eq!(
                        read(plan[1]),
                        &new[BLOCK..2 * BLOCK],
                        "no free bit before target mapping removed {cut:?} {step}"
                    );
                    assert_eq!(
                        read(plan[2]),
                        &new[2 * BLOCK..3 * BLOCK],
                        "no free bit before parent metadata {cut:?} {step}"
                    );
                }
                assert_eq!(read(plan[4]), &old[4 * BLOCK..]);
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                let committed = j.header.committed();
                if j.header.pending() {
                    j.recover(&mut io, &plan, &mut scratch).unwrap();
                }
                let mut got = vec![0u8; 5 * BLOCK];
                for (i, p) in plan.iter().enumerate() {
                    let v = *p as usize;
                    got[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
                }
                assert_eq!(&got[..BLOCK], &old[..BLOCK]);
                assert!(
                    got[BLOCK..] == old[BLOCK..] || got[BLOCK..] == new[BLOCK..],
                    "{cut:?} {step}"
                );
                if committed || result.is_ok() {
                    assert_eq!(got[BLOCK..], new[BLOCK..]);
                }
                assert!(!j.header.pending());
            }
        }
    }

    #[test]
    fn free_one_repeated_rollback_cuts_reserve_bitmap_before_mapping() {
        let (mut io, plan, old, new) = free_model();
        let mut scratch = [0; BLOCK];
        let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
        // 10 payload writes, log flush, PREPARED and flush, dirty+flush,
        // target+parent+flush, clear bitmap+flush, COMMITTED write.
        io.step = 0;
        io.fail = Some((21, Cut::Before));
        assert!(j
            .transact_free_one(&mut io, 63, 7, 70, 2, &plan, &new, &mut scratch)
            .is_err());
        io.crash();
        let pending = io.durable.clone();
        for cut in [Cut::Before, Cut::After, Cut::Torn] {
            for step in 1..=14 {
                let mut io = Sim::new();
                io.live.clone_from(&pending);
                io.durable.clone_from(&pending);
                io.forbidden_write = Some(plan[4]);
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                assert!(j.header.pending() && !j.header.committed());
                io.step = 0;
                io.fail = Some((step, cut));
                let _ = j.recover(&mut io, &plan, &mut scratch);
                io.crash();
                let read = |p: u64| &io.durable[p as usize..p as usize + BLOCK];
                if read(plan[1]) != &new[BLOCK..2 * BLOCK]
                    || read(plan[2]) != &new[2 * BLOCK..3 * BLOCK]
                {
                    assert_eq!(
                        read(plan[3]),
                        &old[3 * BLOCK..4 * BLOCK],
                        "bitmap must be reserved before restoring mapping {cut:?} {step}"
                    );
                }
                assert_eq!(read(plan[4]), &old[4 * BLOCK..]);
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                if j.header.pending() {
                    j.recover(&mut io, &plan, &mut scratch).unwrap();
                }
                assert!(!j.header.pending());
                for (i, p) in plan.iter().enumerate() {
                    let v = *p as usize;
                    assert_eq!(&io.durable[v..v + BLOCK], &old[i * BLOCK..(i + 1) * BLOCK]);
                }
            }
        }
    }

    #[test]
    fn free_one_refuses_changed_witness_before_replay() {
        let (mut io, plan, _old, new) = free_model();
        let mut scratch = [0; BLOCK];
        let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
        io.step = 0;
        io.fail = Some((21, Cut::Before));
        assert!(j
            .transact_free_one(&mut io, 63, 7, 70, 2, &plan, &new, &mut scratch)
            .is_err());
        io.crash();
        io.live[plan[4] as usize] ^= 0x40;
        io.durable.clone_from(&io.live);
        let before = io.durable.clone();
        let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
        assert_eq!(j.recover(&mut io, &plan, &mut scratch), Err(EUCLEAN));
        assert_eq!(before, io.durable);
        assert!(j.header.pending());
    }

    #[test]
    fn free_one_refuses_dishonest_new_witness_before_prepared() {
        let (mut io, plan, old, mut new) = free_model();
        let mut scratch = [0; BLOCK];
        let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
        new[4 * BLOCK + 12] ^= 0x80;
        assert_eq!(
            j.transact_free_one(&mut io, 63, 7, 70, 2, &plan, &new, &mut scratch),
            Err(EUCLEAN)
        );
        io.crash();
        assert!(!Journal::open(&mut io, desc(), false, &mut scratch)
            .unwrap()
            .header
            .pending());
        for (i, p) in plan.iter().enumerate() {
            let v = *p as usize;
            assert_eq!(&io.durable[v..v + BLOCK], &old[i * BLOCK..(i + 1) * BLOCK]);
        }
    }

    fn two_model() -> (Sim, [u64; 6], Vec<u8>, Vec<u8>) {
        let plan = [
            64 * 1024u64,
            128 * 1024,
            176 * 1024,
            192 * 1024,
            224 * 1024,
            240 * 1024,
        ];
        let io = seed();
        let mut old = vec![0u8; 6 * BLOCK];
        let mut new = vec![0u8; 6 * BLOCK];
        for (i, p) in plan.iter().enumerate() {
            let v = *p as usize;
            old[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
            new[i * BLOCK..(i + 1) * BLOCK].fill(0xa0 + i as u8);
        }
        (io, plan, old, new)
    }

    #[test]
    fn six_block_two_cluster_all_cut_points_and_allocation_order() {
        for cut in [Cut::Before, Cut::After, Cut::Torn] {
            for step in 1..=40 {
                let (mut io, plan, old, new) = two_model();
                let mut scratch = [0; BLOCK];
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                io.step = 0;
                io.fail = Some((step, cut));
                let result = j.transact_two(
                    &mut io,
                    63,
                    7,
                    70,
                    2,
                    4105,
                    4090,
                    15,
                    &plan,
                    &new,
                    &mut scratch,
                );
                io.crash();
                let read = |p: u64| &io.durable[p as usize..p as usize + BLOCK];
                if read(plan[3]) != &old[3 * BLOCK..4 * BLOCK]
                    || read(plan[4]) != &old[4 * BLOCK..5 * BLOCK]
                    || read(plan[5]) != &old[5 * BLOCK..6 * BLOCK]
                {
                    assert_eq!(
                        read(plan[1]),
                        &new[BLOCK..2 * BLOCK],
                        "old data initialized {cut:?} {step}"
                    );
                    assert_eq!(
                        read(plan[2]),
                        &new[2 * BLOCK..3 * BLOCK],
                        "new data initialized {cut:?} {step}"
                    );
                }
                if read(plan[4]) != &old[4 * BLOCK..5 * BLOCK]
                    || read(plan[5]) != &old[5 * BLOCK..6 * BLOCK]
                {
                    assert_eq!(
                        read(plan[3]),
                        &new[3 * BLOCK..4 * BLOCK],
                        "bitmap before second mapping {cut:?} {step}"
                    );
                }
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                let committed = j.header.committed();
                if j.header.pending() {
                    j.recover(&mut io, &plan, &mut scratch).unwrap();
                }
                let mut got = vec![0u8; 6 * BLOCK];
                for (i, p) in plan.iter().enumerate() {
                    let v = *p as usize;
                    got[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
                }
                assert_eq!(&got[..BLOCK], &old[..BLOCK]);
                assert!(
                    got[BLOCK..] == old[BLOCK..] || got[BLOCK..] == new[BLOCK..],
                    "{cut:?} {step}"
                );
                if committed || result.is_ok() {
                    assert_eq!(got[BLOCK..], new[BLOCK..]);
                }
                assert!(!j.header.pending());
            }
        }
    }

    #[test]
    fn two_cluster_repeated_rollback_cuts_never_free_still_mapped_second_cluster() {
        let (mut io, plan, old, new) = two_model();
        let mut scratch = [0; BLOCK];
        let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
        // 12 payload writes, log flush, PREPARED and flush, dirty+flush,
        // both data+flush, bitmap+flush, target+parent+flush, COMMITTED write.
        io.step = 0;
        io.fail = Some((26, Cut::Before));
        assert!(j
            .transact_two(
                &mut io,
                63,
                7,
                70,
                2,
                4105,
                4090,
                15,
                &plan,
                &new,
                &mut scratch
            )
            .is_err());
        io.crash();
        let pending = io.durable.clone();
        for cut in [Cut::Before, Cut::After, Cut::Torn] {
            for step in 1..=16 {
                let mut io = Sim::new();
                io.live.clone_from(&pending);
                io.durable.clone_from(&pending);
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                assert!(j.header.pending() && !j.header.committed());
                io.step = 0;
                io.fail = Some((step, cut));
                let _ = j.recover(&mut io, &plan, &mut scratch);
                io.crash();
                let read = |p: u64| &io.durable[p as usize..p as usize + BLOCK];
                if read(plan[4]) != &old[4 * BLOCK..5 * BLOCK]
                    || read(plan[5]) != &old[5 * BLOCK..6 * BLOCK]
                {
                    assert_eq!(
                        read(plan[3]),
                        &new[3 * BLOCK..4 * BLOCK],
                        "second cluster still mapped {cut:?} {step}"
                    );
                    assert_eq!(read(plan[1]), &new[BLOCK..2 * BLOCK]);
                    assert_eq!(read(plan[2]), &new[2 * BLOCK..3 * BLOCK]);
                }
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                if j.header.pending() {
                    j.recover(&mut io, &plan, &mut scratch).unwrap();
                }
                assert!(!j.header.pending());
                for (i, p) in plan.iter().enumerate() {
                    let v = *p as usize;
                    assert_eq!(&io.durable[v..v + BLOCK], &old[i * BLOCK..(i + 1) * BLOCK]);
                }
            }
        }
    }

    fn mapped_model(n: usize) -> (Sim, Vec<u64>, Vec<u8>, Vec<u8>) {
        let candidates = [
            64 * 1024u64,
            128 * 1024,
            176 * 1024,
            192 * 1024,
            224 * 1024,
            240 * 1024,
            272 * 1024,
        ];
        let count = n + 3;
        let plan = candidates[..count].to_vec();
        let io = seed();
        let mut old = vec![0u8; count * BLOCK];
        let mut new = vec![0u8; count * BLOCK];
        for (i, p) in plan.iter().enumerate() {
            let v = *p as usize;
            old[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
            new[i * BLOCK..(i + 1) * BLOCK].fill(0xa0 + i as u8);
        }
        (io, plan, old, new)
    }

    #[test]
    fn retained_two_to_four_all_cut_points_data_before_size() {
        for n in 2..=4 {
            for cut in [Cut::Before, Cut::After, Cut::Torn] {
                for step in 1..=38 {
                    let (mut io, plan, old, new) = mapped_model(n);
                    let count = plan.len();
                    let mut scratch = [0; BLOCK];
                    let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                    io.step = 0;
                    io.fail = Some((step, cut));
                    let result = j.transact_mapped(
                        &mut io,
                        63,
                        7,
                        70,
                        2,
                        300,
                        0,
                        0,
                        &plan,
                        &new,
                        &mut scratch,
                    );
                    io.crash();
                    let read = |p: u64| &io.durable[p as usize..p as usize + BLOCK];
                    if read(plan[n + 1]) != &old[(n + 1) * BLOCK..(n + 2) * BLOCK]
                        || read(plan[n + 2]) != &old[(n + 2) * BLOCK..(n + 3) * BLOCK]
                    {
                        for i in 1..=n {
                            assert_eq!(
                                read(plan[i]),
                                &new[i * BLOCK..(i + 1) * BLOCK],
                                "n={n} data before size {cut:?} {step}"
                            );
                        }
                    }
                    let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                    let committed = j.header.committed();
                    if j.header.pending() {
                        j.recover(&mut io, &plan, &mut scratch).unwrap();
                    }
                    let mut got = vec![0u8; count * BLOCK];
                    for (i, p) in plan.iter().enumerate() {
                        let v = *p as usize;
                        got[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
                    }
                    assert_eq!(&got[..BLOCK], &old[..BLOCK]);
                    assert!(
                        got[BLOCK..] == old[BLOCK..] || got[BLOCK..] == new[BLOCK..],
                        "n={n} {cut:?} {step}"
                    );
                    if committed || result.is_ok() {
                        assert_eq!(got[BLOCK..], new[BLOCK..]);
                    }
                    assert!(!j.header.pending());
                }
            }
        }
    }

    #[test]
    fn retained_two_to_four_repeated_undo_restores_size_before_data() {
        for n in 2..=4 {
            let (mut io, plan, old, new) = mapped_model(n);
            let mut scratch = [0; BLOCK];
            let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
            // Count*2 payload writes + flush, PREPARED+flush, dirty+flush,
            // N data + flush, two metadata + flush, COMMITTED write.
            io.step = 0;
            io.fail = Some((2 * plan.len() + n + 10, Cut::Before));
            assert!(j
                .transact_mapped(&mut io, 63, 7, 70, 2, 300, 0, 0, &plan, &new, &mut scratch)
                .is_err());
            io.crash();
            let pending = io.durable.clone();
            for cut in [Cut::Before, Cut::After, Cut::Torn] {
                for step in 1..=16 {
                    let mut io = Sim::new();
                    io.live.clone_from(&pending);
                    io.durable.clone_from(&pending);
                    let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                    assert!(j.header.pending() && !j.header.committed());
                    io.step = 0;
                    io.fail = Some((step, cut));
                    let _ = j.recover(&mut io, &plan, &mut scratch);
                    io.crash();
                    let read = |p: u64| &io.durable[p as usize..p as usize + BLOCK];
                    if read(plan[n + 1]) != &old[(n + 1) * BLOCK..(n + 2) * BLOCK]
                        || read(plan[n + 2]) != &old[(n + 2) * BLOCK..(n + 3) * BLOCK]
                    {
                        for i in 1..=n {
                            assert_eq!(
                                read(plan[i]),
                                &new[i * BLOCK..(i + 1) * BLOCK],
                                "n={n} size not restored {cut:?} {step}"
                            );
                        }
                    }
                    let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                    if j.header.pending() {
                        j.recover(&mut io, &plan, &mut scratch).unwrap();
                    }
                    assert!(!j.header.pending());
                    for (i, p) in plan.iter().enumerate() {
                        let v = *p as usize;
                        assert_eq!(&io.durable[v..v + BLOCK], &old[i * BLOCK..(i + 1) * BLOCK]);
                    }
                }
            }
        }
    }

    fn many_model(n: usize) -> (Sim, Vec<u64>, Vec<u8>, Vec<u8>) {
        let candidates = [
            64 * 1024u64,
            128 * 1024,
            176 * 1024,
            192 * 1024,
            224 * 1024,
            240 * 1024,
            272 * 1024,
            288 * 1024,
        ];
        let count = n + 5;
        let plan = candidates[..count].to_vec();
        let io = seed();
        let mut old = vec![0u8; count * BLOCK];
        let mut new = vec![0u8; count * BLOCK];
        for (i, p) in plan.iter().enumerate() {
            let v = *p as usize;
            old[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
            new[i * BLOCK..(i + 1) * BLOCK].fill(0xa0 + i as u8);
        }
        (io, plan, old, new)
    }

    #[test]
    fn many_two_to_three_and_three_to_four_all_cut_points() {
        for n in 2..=3 {
            for cut in [Cut::Before, Cut::After, Cut::Torn] {
                for step in 1..=42 {
                    let (mut io, plan, old, new) = many_model(n);
                    let count = plan.len();
                    let mut scratch = [0; BLOCK];
                    let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                    io.step = 0;
                    io.fail = Some((step, cut));
                    let off = n as u64 * BLOCK as u64;
                    let result = j.transact_many(
                        &mut io,
                        63,
                        7,
                        70,
                        2,
                        off + 15,
                        off,
                        15,
                        &plan,
                        &new,
                        &mut scratch,
                    );
                    io.crash();
                    let read = |p: u64| &io.durable[p as usize..p as usize + BLOCK];
                    if read(plan[n + 2]) != &old[(n + 2) * BLOCK..(n + 3) * BLOCK]
                        || read(plan[n + 3]) != &old[(n + 3) * BLOCK..(n + 4) * BLOCK]
                        || read(plan[n + 4]) != &old[(n + 4) * BLOCK..(n + 5) * BLOCK]
                    {
                        for i in 1..=n + 1 {
                            assert_eq!(
                                read(plan[i]),
                                &new[i * BLOCK..(i + 1) * BLOCK],
                                "n={n} data before reservation {cut:?} {step}"
                            );
                        }
                    }
                    if read(plan[n + 3]) != &old[(n + 3) * BLOCK..(n + 4) * BLOCK]
                        || read(plan[n + 4]) != &old[(n + 4) * BLOCK..(n + 5) * BLOCK]
                    {
                        assert_eq!(
                            read(plan[n + 2]),
                            &new[(n + 2) * BLOCK..(n + 3) * BLOCK],
                            "n={n} reservation before mapping {cut:?} {step}"
                        );
                    }
                    let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                    let committed = j.header.committed();
                    if j.header.pending() {
                        j.recover(&mut io, &plan, &mut scratch).unwrap();
                    }
                    let mut got = vec![0u8; count * BLOCK];
                    for (i, p) in plan.iter().enumerate() {
                        let v = *p as usize;
                        got[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
                    }
                    assert_eq!(&got[..BLOCK], &old[..BLOCK]);
                    assert!(
                        got[BLOCK..] == old[BLOCK..] || got[BLOCK..] == new[BLOCK..],
                        "n={n} {cut:?} {step}"
                    );
                    if committed || result.is_ok() {
                        assert_eq!(got[BLOCK..], new[BLOCK..]);
                    }
                    assert!(!j.header.pending());
                }
            }
        }
    }

    #[test]
    fn many_repeated_undo_never_free_still_mapped_new_cluster() {
        for n in 2..=3 {
            let (mut io, plan, old, new) = many_model(n);
            let mut scratch = [0; BLOCK];
            let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
            // Count*2 payload writes + flush, PREPARED+flush, dirty+flush,
            // N+1 data + flush, bitmap+flush, target+parent+flush, COMMITTED.
            io.step = 0;
            io.fail = Some((2 * plan.len() + n + 13, Cut::Before));
            let off = n as u64 * BLOCK as u64;
            assert!(j
                .transact_many(
                    &mut io,
                    63,
                    7,
                    70,
                    2,
                    off + 15,
                    off,
                    15,
                    &plan,
                    &new,
                    &mut scratch
                )
                .is_err());
            io.crash();
            let pending = io.durable.clone();
            for cut in [Cut::Before, Cut::After, Cut::Torn] {
                for step in 1..=18 {
                    let mut io = Sim::new();
                    io.live.clone_from(&pending);
                    io.durable.clone_from(&pending);
                    let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                    assert!(j.header.pending() && !j.header.committed());
                    io.step = 0;
                    io.fail = Some((step, cut));
                    let _ = j.recover(&mut io, &plan, &mut scratch);
                    io.crash();
                    let read = |p: u64| &io.durable[p as usize..p as usize + BLOCK];
                    if read(plan[n + 3]) != &old[(n + 3) * BLOCK..(n + 4) * BLOCK]
                        || read(plan[n + 4]) != &old[(n + 4) * BLOCK..(n + 5) * BLOCK]
                    {
                        assert_eq!(
                            read(plan[n + 2]),
                            &new[(n + 2) * BLOCK..(n + 3) * BLOCK],
                            "n={n} do not free still mapped {cut:?} {step}"
                        );
                        for i in 1..=n + 1 {
                            assert_eq!(read(plan[i]), &new[i * BLOCK..(i + 1) * BLOCK]);
                        }
                    }
                    let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                    if j.header.pending() {
                        j.recover(&mut io, &plan, &mut scratch).unwrap();
                    }
                    assert!(!j.header.pending());
                    for (i, p) in plan.iter().enumerate() {
                        let v = *p as usize;
                        assert_eq!(&io.durable[v..v + BLOCK], &old[i * BLOCK..(i + 1) * BLOCK]);
                    }
                }
            }
        }
    }
}

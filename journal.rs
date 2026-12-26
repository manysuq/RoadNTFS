// SPDX-License-Identifier: GPL-2.0-only
//! Experimental undo log for preallocated ordinary-data overwrites.
//! NOT the native NTFS $LogFile format. All participants must use explicit
//! rustntfs recovery until the journal is clean. No namespace/metadata txns yet.
use super::{bytes, u16_at, u32_at, u64_at, Res, EINVAL, EIO, EUCLEAN, OVERFLOW};
use core::mem::size_of;

pub(crate) const BLOCK: usize = 4096;
pub(crate) const MAX_BLOCKS: usize = 32;
/// Caller-owned metadata workspace: one header block plus complete old
/// images. Zero/one blocks aren't metadata transactions. New kinds may use
/// this checked size when they opt into the shared batching protocol.
pub(crate) fn metadata_workspace_bytes(count: usize) -> Res<usize> {
    if count < 2 || count > MAX_BLOCKS {
        return Err(EINVAL);
    }
    count
        .checked_add(1)
        .and_then(|n| n.checked_mul(BLOCK))
        .ok_or(OVERFLOW)
}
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
pub(crate) const KIND_RENAME: u32 = 5;
pub(crate) const KIND_UNLINK: u32 = 6;
pub(crate) const KIND_MKDIR: u32 = 8;
pub(crate) const KIND_RMDIR: u32 = 9;
pub(crate) const KIND_ALLOCATE: u32 = 7;
pub(crate) const KIND_MOVE: u32 = 11;
pub(crate) const KIND_GROW_ONE: u32 = 12;
pub(crate) const KIND_FREE_ONE: u32 = 13;
pub(crate) const KIND_INDEX_CREATE: u32 = 10;
pub(crate) const KIND_INDEX_RESIZE: u32 = 14;
pub(crate) const KIND_INDEX_RENAME: u32 = 15;
pub(crate) const KIND_INDEX_UNLINK: u32 = 16;
pub(crate) const KIND_INDEX_PROMOTE: u32 = 17;
pub(crate) const KIND_INDEX_SPLIT: u32 = 18;
pub(crate) const KIND_TIMES: u32 = 26;
pub(crate) const KIND_INDEX_MKDIR: u32 = 22;
pub(crate) const KIND_INDEX_RMDIR: u32 = 23;
pub(crate) const KIND_INDEX_DIR_RENAME: u32 = 24;
pub(crate) const KIND_INDEX_CROSSLEAF_RENAME: u32 = 25;
pub(crate) const KIND_LINK_ADD: u32 = 33;
pub(crate) const KIND_LINK_REMOVE: u32 = 34;
pub(crate) const KIND_GROW_TWO: u32 = 19;
pub(crate) const KIND_MAPPED_RESIZE: u32 = 20;
pub(crate) const KIND_GROW_MANY: u32 = 21;
pub(crate) const KIND_FREE_MANY: u32 = 29;
pub(crate) const KIND_TAIL_FREE: u32 = 30;
pub(crate) const KIND_INDEX_SEPARATOR_RESIZE: u32 = 27;
pub(crate) const KIND_INDEX_SEPARATOR_RENAME: u32 = 28;
pub(crate) const KIND_INDEX_ROOT_PROMOTE: u32 = 31;
pub(crate) const KIND_INDEX_DEEP_SPLIT: u32 = 32;
pub(crate) const KIND_CROSS_LINK_ADD: u32 = 39;
pub(crate) const KIND_CROSS_LINK_REMOVE: u32 = 40;
pub(crate) const KIND_NR_UNLINK:u32=35;
pub(crate) const KIND_INDEX_NR_UNLINK:u32=43;
pub(crate) const KIND_GROW_BULK:u32=46;
pub(crate) const KIND_BULK_RESIZE:u32=47;
pub(crate) const KIND_BULK_FREE:u32=48;
pub(crate) const KIND_PROMOTE_BULK:u32=55;
pub(crate) const KIND_EXTEND_BULK:u32=56;
// Local kind reservation; reconcile IDs before any future branch integration.
pub(crate) const KIND_NR_UNLINK_LARGE:u32=57;
// Local isolated branch ID; reconcile independently developed IDs before integration.
pub(crate) const KIND_INDEX_NR_UNLINK_LARGE:u32=58;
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

const fn crc32c_table() -> [u32; 256] {
    let mut tab = [0; 256];
    let mut i = 0;
    while i < 256 {
        let mut crc = i as u32;
        let mut bit = 0;
        while bit < 8 {
            let mask = 0u32.wrapping_sub(crc & 1);
            crc = (crc >> 1) ^ (0x82f63b78 & mask);
            bit += 1;
        }
        tab[i] = crc;
        i += 1;
    }
    tab
}
const CRC32C_TABLE: [u32; 256] = crc32c_table();

pub(crate) fn crc32c(data: &[u8]) -> u32 {
    let mut crc = !0u32;
    for b in data {
        crc = (crc >> 8) ^ CRC32C_TABLE[(crc as u8 ^ *b) as usize];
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
                    | KIND_MOVE
                    | KIND_GROW_ONE
                    | KIND_INDEX_RESIZE | KIND_INDEX_SEPARATOR_RESIZE
                    | KIND_GROW_TWO
                    | KIND_MAPPED_RESIZE
                    | KIND_GROW_MANY
                    | KIND_GROW_BULK
                    | KIND_PROMOTE_BULK
                    | KIND_EXTEND_BULK
                    | KIND_BULK_RESIZE
                    | KIND_TAIL_FREE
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
            } else if self.kind == KIND_TIMES {
                if self.count != 2 || !(1..=3).contains(&self.offset) || self.length != 1 {
                    return Err(EUCLEAN);
                }
            } else if self.kind == KIND_RESIDENT {
                // First item is the NTFS dirty-flag MFT block, second the
                // single target resident MFT block. No arbitrary metadata op.
                if self.count != 2 || end > BLOCK as u64 {
                    return Err(EUCLEAN);
                }
            } else if matches!(self.kind, KIND_INDEX_PROMOTE | KIND_INDEX_SPLIT | KIND_INDEX_ROOT_PROMOTE | KIND_INDEX_DEEP_SPLIT) {
                // Promote the identified directory itself. Parent/seq
                // fields repeat that identity, not a second file record.
                if self.count != match self.kind {KIND_INDEX_SPLIT=>5,KIND_INDEX_DEEP_SPLIT=>6,_=>4}
                    || self.offset != self.target_number
                    || self.length != self.target_sequence as u64
                {
                    return Err(EUCLEAN);
                }
            } else if matches!(
                self.kind,
                KIND_CREATE | KIND_UNLINK | KIND_MKDIR | KIND_RMDIR | KIND_INDEX_CREATE | KIND_INDEX_UNLINK | KIND_INDEX_MKDIR | KIND_INDEX_RMDIR | KIND_INDEX_CROSSLEAF_RENAME
            ) {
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
            } else if matches!(self.kind,KIND_NR_UNLINK|KIND_INDEX_NR_UNLINK) {
                if !(6..=8).contains(&self.count)||(self.kind==KIND_INDEX_NR_UNLINK&&self.count>7)||self.target_number<24
                    ||self.offset<16||self.offset==self.target_number||self.offset==d.number||self.length>u16::MAX as u64
                {return Err(EUCLEAN);}
            } else if matches!(self.kind,KIND_NR_UNLINK_LARGE|KIND_INDEX_NR_UNLINK_LARGE) {
                if !(8..=16).contains(&self.count)||(self.kind==KIND_NR_UNLINK_LARGE&&self.count<9)||self.target_number<24
                    ||self.offset<16||self.offset==self.target_number||self.offset==d.number||self.length>u16::MAX as u64
                    ||self.argument!=0||self.write_offset!=0||self.write_length!=0
                {return Err(EUCLEAN);}
            } else if self.kind == KIND_FREE_MANY || self.kind == KIND_TAIL_FREE {
                // N=2..4 and one native bitmap block. Full release has
                // N immutable data witnesses; positive tail release has
                // retained data and immutable released suffix.
                if !(6..=8).contains(&self.count)
                    || self.offset < 16
                    || self.offset == self.target_number
                    || self.offset == d.number
                    || self.length > u16::MAX as u64
                    || self.write_offset != 0
                    || self.write_length != 0
                    || (self.kind == KIND_FREE_MANY && self.argument != 0)
                    || (self.kind == KIND_TAIL_FREE
                        && (self.argument == 0
                            || self.argument > (self.count - 5) as u64 * BLOCK as u64))
                {
                    return Err(EUCLEAN);
                }
            } else if matches!(self.kind,KIND_BULK_RESIZE|KIND_BULK_FREE) {
                // 5..12 old clusters, one bitmap image, max16 blocks.
                // Size-zero releases all data; positive shrink may remove
                // suffix, same-count growth keeps immutable bitmap witness.
                if !(9..=16).contains(&self.count)||self.target_number<24
                    || self.offset<16||self.offset==self.target_number||self.offset==d.number||self.length>u16::MAX as u64
                    || (self.kind==KIND_BULK_FREE && (self.argument!=0||self.write_offset!=0||self.write_length!=0))
                    || (self.kind==KIND_BULK_RESIZE && (self.argument==0||self.argument>(self.count-4) as u64*BLOCK as u64
                        ||(self.write_length==0&&self.write_offset!=0)
                        ||(self.write_length!=0&&(self.argument<=(self.count-5) as u64*BLOCK as u64
                            ||self.write_offset.checked_add(self.write_length as u64).ok_or(OVERFLOW)?!=self.argument))))
                {return Err(EUCLEAN);}
             } else if matches!(self.kind,KIND_GROW_BULK|KIND_PROMOTE_BULK|KIND_EXTEND_BULK) {
                // 2..12 total clusters, old resident or old mapped prefix
                // derived strictly from the journal kind and old FILE.
                let min=if self.kind==KIND_PROMOTE_BULK{6}else if self.kind==KIND_EXTEND_BULK{10}else{9};
                if !(min..=16).contains(&self.count)||self.target_number<24
                    || self.offset<16||self.offset==self.target_number||self.offset==d.number||self.length>u16::MAX as u64
                    || self.argument <= (self.count-5) as u64*BLOCK as u64
                    || self.argument > (self.count-4) as u64*BLOCK as u64
                    || (self.write_length==0&&self.write_offset!=0)
                    || (self.write_length!=0&&self.write_offset.checked_add(self.write_length as u64).ok_or(OVERFLOW)?!=self.argument)
                {return Err(EUCLEAN);}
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
            } else if self.kind == KIND_GROW_TWO {
                if self.count != 6
                    || self.offset < 16
                    || self.offset == self.target_number
                    || self.offset == d.number
                    || self.length > u16::MAX as u64
                    || self.argument <= BLOCK as u64
                    || self.argument > 2 * BLOCK as u64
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
                KIND_RESIZE
                    | KIND_RENAME
                    | KIND_ALLOCATE
                    | KIND_GROW_ONE
                    | KIND_INDEX_RESIZE
                    | KIND_INDEX_RENAME | KIND_INDEX_DIR_RENAME | KIND_LINK_ADD | KIND_LINK_REMOVE | KIND_CROSS_LINK_ADD | KIND_CROSS_LINK_REMOVE | KIND_INDEX_SEPARATOR_RESIZE | KIND_INDEX_SEPARATOR_RENAME
            ) {
                let allocation = self.kind == KIND_ALLOCATE;
                let grow = self.kind == KIND_GROW_ONE;
                if self.count
                    != if allocation {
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
                    || self.argument > BLOCK as u64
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
            } else if self.kind == KIND_MOVE {
                // Source parent/sequence use offset/length; destination
                // parent/sequence use argument/write_offset. Four blocks.
                if self.count != 4
                    || self.target_number < 24
                    || self.offset < 16
                    || self.argument < 16
                    || self.argument == self.offset
                    || self.offset == self.target_number
                    || self.argument == self.target_number
                    || self.argument == d.number
                    || self.offset == d.number
                    || self.length > u16::MAX as u64
                    || self.write_offset == 0
                    || self.write_offset > u16::MAX as u64
                    || self.write_length != 0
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
                    if matches!(
                        self.kind,
                        KIND_CREATE | KIND_UNLINK | KIND_MKDIR | KIND_RMDIR | KIND_INDEX_CREATE | KIND_INDEX_UNLINK | KIND_INDEX_MKDIR | KIND_INDEX_RMDIR | KIND_INDEX_CROSSLEAF_RENAME | KIND_NR_UNLINK | KIND_NR_UNLINK_LARGE | KIND_INDEX_NR_UNLINK | KIND_INDEX_NR_UNLINK_LARGE
                    ) {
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
            let k = u32_at(b, 104)?;
            if version == 2 && k > KIND_CREATE {
                return Err(EUCLEAN);
            }
            k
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

fn immutable_item(kind:u32, count:usize, argument:u64, i: usize) -> Res<bool> {
    if i >= count {
        return Err(EUCLEAN);
    }
    match kind {
        KIND_FREE_ONE => Ok(i == 4),
        KIND_FREE_MANY => Ok(i >= 4),
        KIND_NR_UNLINK | KIND_NR_UNLINK_LARGE | KIND_INDEX_NR_UNLINK | KIND_INDEX_NR_UNLINK_LARGE => Ok(i>=5),
        KIND_BULK_RESIZE | KIND_BULK_FREE => {
            let n=count.checked_sub(4).ok_or(EUCLEAN)?;
            if !(5..=12).contains(&n){return Err(EUCLEAN);}
            let keep=if kind==KIND_BULK_FREE {if argument!=0{return Err(EUCLEAN);}0}else{if argument==0{return Err(EUCLEAN);}usize::try_from((argument-1)/BLOCK as u64+1).map_err(|_|OVERFLOW)?};
            if keep>n{return Err(EUCLEAN);}
            Ok((i>keep&&i<=n)||(keep==n&&i==n+1))
        }
        KIND_TAIL_FREE => {
            let n = count.checked_sub(4).ok_or(EUCLEAN)?;
            if argument == 0 {
                return Err(EUCLEAN);
            }
            let keep =
                usize::try_from((argument - 1) / BLOCK as u64 + 1).map_err(|_| OVERFLOW)?;
            if keep >= n {
                return Err(EUCLEAN);
            }
            Ok(i > keep && i <= n)
        }
        _ => Ok(false),
    }
}

/// Immutable descriptor + postimage view, valid through one completed
/// payload phase only. Marker/tail writes are never members.
#[cfg(test)]
#[derive(Clone, Copy)]
pub(crate) struct RedoSpan<'a> {
    pub off:u64, pub descriptor:&'a [u8], pub payload:&'a [u8],
}
#[cfg(test)]
impl RedoSpan<'_> {
    pub(crate) fn end(&self)->Res<u64>{
        if self.descriptor.len()!=BLOCK || self.payload.is_empty() || self.payload.len()%BLOCK!=0 ||
            self.payload.len()>MAX_BLOCKS*BLOCK || self.off%BLOCK as u64!=0{return Err(EINVAL);}
        self.off.checked_add(BLOCK as u64).and_then(|v|v.checked_add(self.payload.len() as u64)).ok_or(OVERFLOW)
    }
}
#[cfg(test)]
pub(crate) fn verify_redo_spans(spans:&[RedoSpan<'_>])->Res<()> {
    if !(2..=8).contains(&spans.len()){return Err(EINVAL);}
    for (i,s) in spans.iter().enumerate(){
        let end=s.end()?;
        for p in spans.get(..i).ok_or(EINVAL)? {if s.off<p.end()?&&p.off<end{return Err(EINVAL);}}
    }
    Ok(())
}
pub(crate) trait Io {
    fn read(&mut self, off: u64, buf: &mut [u8]) -> Res<()>;
    /// Exact old DATA blocks. On any failure contents are not usable and
    /// the caller must never publish an undo picture from this buffer.
    fn read_blocks(&mut self, plan: &[u64], buf: &mut [u8]) -> Res<()> {
        if plan.is_empty() || plan.len().checked_mul(BLOCK).ok_or(OVERFLOW)? != buf.len() {
            return Err(EINVAL);
        }
        for (off, block) in plan.iter().zip(buf.chunks_exact_mut(BLOCK)) {
            self.read(*off, block)?;
        }
        Ok(())
    }
    fn write(&mut self, off: u64, buf: &[u8]) -> Res<()>;
    /// Write one contiguous run of complete blocks. Failure may leave any
    /// subset written; callers must retain PREPARED until undo is possible.
    fn write_run(&mut self, off: u64, buf: &[u8]) -> Res<()> {
        if buf.is_empty() || buf.len() % BLOCK != 0 {
            return Err(EINVAL);
        }
        for (i, block) in buf.chunks_exact(BLOCK).enumerate() {
            let at = off
                .checked_add(i.checked_mul(BLOCK).ok_or(OVERFLOW)? as u64)
                .ok_or(OVERFLOW)?;
            self.write(at, block)?;
        }
        Ok(())
    }
    /// Redo-only descriptor + contiguous postimages in the same payload
    /// completion phase. Default preserves separate ordered calls; a
    /// kernel opt-in can batch them, but the caller must still flush
    /// all payload bytes before separately publishing a commit marker.
    #[cfg(test)]
    fn write_record(&mut self, off:u64, descriptor:&[u8], payload:&[u8])->Res<()>{
        if descriptor.len()!=BLOCK || payload.is_empty() || payload.len()%BLOCK!=0 ||
            payload.len()>MAX_BLOCKS*BLOCK || off%BLOCK as u64!=0 {
            return Err(EINVAL);
        }
        let payload_off=off.checked_add(BLOCK as u64).ok_or(OVERFLOW)?;
        payload_off.checked_add(payload.len() as u64).ok_or(OVERFLOW)?;
        self.write(off,descriptor)?;
        self.write_run(payload_off,payload)
    }
    /// Optional multi-span completion; all ranges are checked before I/O,
    /// the default sequential adapter preserves existing behaviour.
    /// An implementation may submit all spans before any wait, but never
    /// acknowledges durability; separate payload/certificate flushes remain.
    #[cfg(test)]
    fn multi_redo_spans(&self)->bool {false}
    #[cfg(test)]
    fn write_redo_spans(&mut self,spans:&[RedoSpan<'_>])->Res<()> {
        verify_redo_spans(spans)?;
        for s in spans {self.write_record(s.off,s.descriptor,s.payload)?;}
        Ok(())
    }
    /// One packed private payload completion phase, including modulo wrap.
    /// No marker, tail or HOME, and no claim of durability. Default model
    /// keeps bounded sequential writes; kernel can submit the whole pool.
    fn write_packed_pool(&mut self,base:u64,pool:usize,start:u64,count:usize,cache:&[u8])->Res<()> {
        if pool!=258||count<=MAX_BLOCKS||count>pool||base%BLOCK as u64!=0||cache.len()!=pool.checked_mul(BLOCK).ok_or(OVERFLOW)?{return Err(EINVAL);}
        let end=start.checked_add(count as u64).ok_or(OVERFLOW)?;
        let mut cursor=start;
        while cursor<end{let idx=(cursor%pool as u64)as usize;let n=((end-cursor)as usize).min(MAX_BLOCKS).min(pool-idx);if n==0{return Err(EUCLEAN);}let off=base.checked_add((idx*BLOCK)as u64).ok_or(OVERFLOW)?;self.write_run(off,cache.get(idx*BLOCK..(idx+n)*BLOCK).ok_or(EINVAL)?)?;cursor=cursor.checked_add(n as u64).ok_or(OVERFLOW)?;}
        Ok(())
    }
    /// Submit distinct complete targets in one batch. No ordering within
    /// this batch is promised. On failure, PREPARED retains every old image.
    fn write_blocks(&mut self, plan: &[u64], buf: &[u8]) -> Res<()> {
        if plan.is_empty() || plan.len().checked_mul(BLOCK).ok_or(OVERFLOW)? != buf.len() {
            return Err(EINVAL);
        }
        for (off, block) in plan.iter().zip(buf.chunks_exact(BLOCK)) {
            self.write(*off, block)?;
        }
        Ok(())
    }
    /// Redo marker publication contract: all previously completed payload
    /// writes durable before marker writes; marker durable on successful
    /// return. Default uses explicit flush/write/flush, preserving old
    /// model and synchronous paths; optional block-layer PREFLUSH+FUA
    /// can implement the *same* two persistence edges.
    fn publish_redo_marker(&mut self, off:u64, marker:&[u8])->Res<()> {
        if marker.len()!=BLOCK || off%BLOCK as u64!=0 {return Err(EINVAL);}
        off.checked_add(BLOCK as u64).ok_or(OVERFLOW)?;
        self.flush()?;
        self.write(off,marker)?;
        self.flush()
    }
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
                | KIND_RENAME
                | KIND_INDEX_RENAME | KIND_INDEX_DIR_RENAME | KIND_INDEX_SEPARATOR_RENAME
                | KIND_TIMES
                | KIND_UNLINK
                | KIND_MKDIR
                | KIND_RMDIR
                | KIND_ALLOCATE
                | KIND_MOVE
                | KIND_GROW_ONE
                | KIND_FREE_ONE
                | KIND_INDEX_RESIZE | KIND_INDEX_SEPARATOR_RESIZE
                | KIND_INDEX_CREATE
                | KIND_INDEX_UNLINK | KIND_INDEX_MKDIR | KIND_INDEX_RMDIR | KIND_INDEX_CROSSLEAF_RENAME
                | KIND_INDEX_PROMOTE | KIND_INDEX_SPLIT | KIND_INDEX_ROOT_PROMOTE | KIND_INDEX_DEEP_SPLIT | KIND_LINK_ADD | KIND_LINK_REMOVE | KIND_CROSS_LINK_ADD | KIND_CROSS_LINK_REMOVE
                | KIND_GROW_TWO
                | KIND_MAPPED_RESIZE
                | KIND_GROW_MANY
                | KIND_GROW_BULK
                | KIND_PROMOTE_BULK
                | KIND_EXTEND_BULK
                | KIND_BULK_RESIZE
                | KIND_BULK_FREE
                | KIND_FREE_MANY
                | KIND_TAIL_FREE
                | KIND_NR_UNLINK
                | KIND_NR_UNLINK_LARGE
                | KIND_INDEX_NR_UNLINK
                | KIND_INDEX_NR_UNLINK_LARGE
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
                    | KIND_RENAME
                    | KIND_INDEX_RENAME | KIND_INDEX_DIR_RENAME | KIND_INDEX_SEPARATOR_RENAME
                    | KIND_TIMES
                    | KIND_UNLINK
                    | KIND_MKDIR
                    | KIND_RMDIR
                    | KIND_ALLOCATE
                    | KIND_MOVE
                    | KIND_GROW_ONE
                    | KIND_FREE_ONE
                    | KIND_INDEX_RESIZE | KIND_INDEX_SEPARATOR_RESIZE
                    | KIND_INDEX_CREATE
                    | KIND_INDEX_UNLINK | KIND_INDEX_MKDIR | KIND_INDEX_RMDIR | KIND_INDEX_CROSSLEAF_RENAME
                    | KIND_INDEX_PROMOTE | KIND_INDEX_SPLIT | KIND_INDEX_ROOT_PROMOTE | KIND_INDEX_DEEP_SPLIT | KIND_LINK_ADD | KIND_LINK_REMOVE | KIND_CROSS_LINK_ADD | KIND_CROSS_LINK_REMOVE
                        | KIND_GROW_TWO
                    | KIND_MAPPED_RESIZE
                    | KIND_GROW_MANY
                    | KIND_GROW_BULK
                    | KIND_PROMOTE_BULK
                    | KIND_EXTEND_BULK
                    | KIND_BULK_RESIZE
                    | KIND_BULK_FREE
                    | KIND_FREE_MANY
                    | KIND_TAIL_FREE
                    | KIND_NR_UNLINK
                | KIND_NR_UNLINK_LARGE
                | KIND_INDEX_NR_UNLINK
                | KIND_INDEX_NR_UNLINK_LARGE
            ) {
                self.read_new(io, i, scratch)?;
            }
        }
        for (i, witness) in items.iter().enumerate() {
            if immutable_item(h.kind, h.count, h.argument, i)? {
                if witness.checksum != witness.new_checksum {
                    return Err(EUCLEAN);
                }
                io.read(witness.target, scratch)?;
                if crc32c(scratch) != witness.checksum {
                    return Err(EUCLEAN);
                }
            }
        }
        if h.committed() {
            if !matches!(
                h.kind,
                KIND_RESIDENT
                    | KIND_CREATE
                    | KIND_RESIZE
                    | KIND_RENAME
                    | KIND_UNLINK
                    | KIND_MKDIR
                    | KIND_RMDIR
                    | KIND_ALLOCATE
                    | KIND_MOVE
                    | KIND_GROW_ONE
                    | KIND_FREE_ONE
                    | KIND_INDEX_CREATE
                    | KIND_INDEX_UNLINK | KIND_INDEX_MKDIR | KIND_INDEX_RMDIR | KIND_INDEX_CROSSLEAF_RENAME
                    | KIND_INDEX_PROMOTE | KIND_INDEX_SPLIT | KIND_INDEX_ROOT_PROMOTE | KIND_INDEX_DEEP_SPLIT | KIND_LINK_ADD | KIND_LINK_REMOVE | KIND_CROSS_LINK_ADD | KIND_CROSS_LINK_REMOVE
                    | KIND_INDEX_RESIZE | KIND_INDEX_SEPARATOR_RESIZE
                    | KIND_INDEX_RENAME | KIND_INDEX_DIR_RENAME | KIND_INDEX_SEPARATOR_RENAME
                    | KIND_TIMES
                    | KIND_GROW_TWO
                    | KIND_MAPPED_RESIZE
                    | KIND_GROW_MANY
                    | KIND_GROW_BULK
                    | KIND_PROMOTE_BULK
                    | KIND_EXTEND_BULK
                    | KIND_BULK_RESIZE
                    | KIND_BULK_FREE
                    | KIND_FREE_MANY
                    | KIND_TAIL_FREE
                    | KIND_NR_UNLINK
                | KIND_NR_UNLINK_LARGE
                | KIND_INDEX_NR_UNLINK
                | KIND_INDEX_NR_UNLINK_LARGE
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
        } else if matches!(h.kind,KIND_GROW_MANY|KIND_GROW_BULK|KIND_PROMOTE_BULK|KIND_EXTEND_BULK) {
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
        } else if matches!(h.kind,KIND_NR_UNLINK|KIND_NR_UNLINK_LARGE|KIND_INDEX_NR_UNLINK|KIND_INDEX_NR_UNLINK_LARGE) {
            // Reserve old volume allocation bits, then old MFT allocation
            // bit, then restore active target mapping and finally parent
            // index reference. Immutable data witnesses never written.
            for i in [4usize,3,2,1] {
                let item=items.get(i).ok_or(EIO)?;
                self.read_old(io,i,scratch)?;io.write(item.target,scratch)?;io.flush()?;
            }
        } else if matches!(h.kind,KIND_TAIL_FREE|KIND_BULK_RESIZE|KIND_BULK_FREE) {
            // Reserve all old trailing allocation bits, restore retained
            // original data, then restore old mapping/parent. Released
            // witnesses never written.
            let n = h.count.checked_sub(4).ok_or(EUCLEAN)?;
            let keep=if h.kind==KIND_BULK_FREE{0}else{usize::try_from((h.argument-1)/BLOCK as u64+1).map_err(|_|OVERFLOW)?};
            let bitmap = n + 1;
            if keep<n {
                let item=items.get(bitmap).ok_or(EIO)?;self.read_old(io,bitmap,scratch)?;io.write(item.target,scratch)?;io.flush()?;
            }
            for i in 1..=keep {
                let item = items.get(i).ok_or(EIO)?;
                self.read_old(io, i, scratch)?;
                io.write(item.target, scratch)?;
            }
            io.flush()?;
            for i in n + 2..h.count {
                let item = items.get(i).ok_or(EIO)?;
                self.read_old(io, i, scratch)?;
                io.write(item.target, scratch)?;
            }
            io.flush()?;
        } else if matches!(h.kind, KIND_FREE_ONE | KIND_FREE_MANY) {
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
        } else if matches!(h.kind,KIND_INDEX_PROMOTE | KIND_INDEX_SPLIT | KIND_INDEX_ROOT_PROMOTE | KIND_INDEX_DEEP_SPLIT | KIND_INDEX_MKDIR | KIND_INDEX_RMDIR | KIND_INDEX_DIR_RENAME | KIND_INDEX_CROSSLEAF_RENAME | KIND_INDEX_SEPARATOR_RESIZE | KIND_INDEX_SEPARATOR_RENAME) {
            // Undo publication in reverse dependency order. For allocation,
            // remove pointers before freeing storage; for namespace edits
            // restore name/FILE/bitmap ownership in reverse order.
            // Flush each phase before the next dependency.
            for i in (1..h.count).rev() {
                let item = items.get(i).ok_or(EIO)?;
                self.read_old(io, i, scratch)?;
                io.write(item.target, scratch)?;
                io.flush()?;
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

    fn consecutive_end(plan: &[u64], start: usize) -> Res<usize> {
        if start >= plan.len() {
            return Err(EIO);
        }
        let mut end = start.checked_add(1).ok_or(OVERFLOW)?;
        while end < plan.len()
            && plan.get(end - 1).and_then(|p| p.checked_add(BLOCK as u64)) == plan.get(end).copied()
        {
            end = end.checked_add(1).ok_or(OVERFLOW)?;
        }
        Ok(end)
    }

    /// Synchronous undo transaction. The new data consists of full aligned
    /// buffers, with partial-byte RMW already performed by the caller.
    /// On any failure stop; do not overwrite the pending log. Reopen/recover
    /// on a subsequent mount. The caller latches all writes off.
    #[cfg(test)]
    pub(crate) fn transact(
        &mut self,
        io: &mut impl Io,
        number: u64,
        seq: u16,
        offset: u64,
        length: u64,
        plan: &[u64],
        new_data: &[u8],
        old_data: &mut [u8],
        scratch: &mut [u8],
    ) -> Res<()> {
        self.transact_with_target_groups(io, number, seq, offset, length, plan,
                                         new_data, old_data, scratch, false)
    }

    /// The optional grouping changes only submission within the one
    /// already-durable PREPARED data phase. The old payload, target plan,
    /// checksums, target flush, CLEAN publication and undo are identical.
    #[cfg(test)]
    pub(crate) fn transact_with_target_groups(
        &mut self,
        io: &mut impl Io,
        number: u64,
        seq: u16,
        offset: u64,
        length: u64,
        plan: &[u64],
        new_data: &[u8],
        old_data: &mut [u8],
        scratch: &mut [u8],
        group_fragmented: bool,
    ) -> Res<()> {
        self.transact_with_groups(io, number, seq, offset, length, plan, new_data,
                                  old_data, scratch, group_fragmented, false)
    }

    /// The read policy is independent of the target write policy.
    /// Exact old data must be captured successfully before any log write,
    /// with the same checked physical plan and checksum as serial capture.
    pub(crate) fn transact_with_groups(
        &mut self,
        io: &mut impl Io,
        number: u64,
        seq: u16,
        offset: u64,
        length: u64,
        plan: &[u64],
        new_data: &[u8],
        old_data: &mut [u8],
        scratch: &mut [u8],
        group_fragmented: bool,
        group_old_data: bool,
    ) -> Res<()> {
        if self.header.pending() {
            return Err(EUCLEAN);
        }
        if scratch.len() != BLOCK
            || plan.is_empty()
            || plan.len() > MAX_BLOCKS
            || new_data.len() != plan.len().checked_mul(BLOCK).ok_or(OVERFLOW)?
            || old_data.len() != new_data.len()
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
        if group_old_data && plan.len() > 1 {
            io.read_blocks(plan, old_data)?;
        } else {
            let mut start = 0;
            while start < plan.len() {
                let end = Self::consecutive_end(plan, start)?;
                let bytes = old_data
                    .get_mut(
                        start.checked_mul(BLOCK).ok_or(OVERFLOW)?
                            ..end.checked_mul(BLOCK).ok_or(OVERFLOW)?,
                    )
                    .ok_or(EIO)?;
                io.read(*plan.get(start).ok_or(EIO)?, bytes)?;
                start = end;
            }
        }
        for (item, old) in h
            .items
            .get_mut(..h.count)
            .ok_or(EIO)?
            .iter_mut()
            .zip(old_data.chunks_exact(BLOCK))
        {
            item.checksum = crc32c(old);
        }
        // All old blocks are captured before publishing PREPARED. The log
        // area is a previously validated physically contiguous allocation.
        self.desc.block(h.count.checked_add(1).ok_or(OVERFLOW)?)?;
        io.write_run(self.desc.block(2)?, old_data)?;
        io.flush()?;
        self.publish(io, h, scratch)?;
        // Every target is distinct, full aligned and already covered by
        // the durable undo image. No dependency exists among target blocks.
        // Keep the original run path, including the contiguous control.
        // Batch completion can be non-prefix or torn; the same PREPARED
        // header must remain recoverable on any error.
        if group_fragmented && Self::consecutive_end(plan, 0)? < plan.len() {
            io.write_blocks(plan, new_data)?;
        } else {
            let mut start = 0;
            while start < plan.len() {
                let end = Self::consecutive_end(plan, start)?;
                io.write_run(
                    *plan.get(start).ok_or(EIO)?,
                    new_data
                        .get(
                            start.checked_mul(BLOCK).ok_or(OVERFLOW)?
                                ..end.checked_mul(BLOCK).ok_or(OVERFLOW)?,
                        )
                        .ok_or(EIO)?,
                )?;
                start = end;
            }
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
        if plan.len() != 2 || new_data.len() != 2 * BLOCK {
            return Err(EINVAL);
        }
        let generation = self.header.generation.checked_add(1).ok_or(OVERFLOW)?;
        generation.checked_add(2).ok_or(OVERFLOW)?;
        let h = Header {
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
        self.transact_metadata(io, h, plan, new_data, scratch, false)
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

    pub(crate) fn transact_free_many(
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
            KIND_FREE_MANY,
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
    pub(crate) fn transact_tail(
        &mut self,
        io: &mut impl Io,
        number: u64,
        seq: u16,
        parent: u64,
        parent_seq: u16,
        new_size: u64,
        plan: &[u64],
        new_data: &[u8],
        scratch: &mut [u8],
    ) -> Res<()> {
        self.transact_namespace(
            io,
            KIND_TAIL_FREE,
            number,
            seq,
            parent,
            parent_seq,
            new_size,
            0,
            0,
            plan,
            new_data,
            scratch,
        )
    }

    pub(crate) fn transact_unlink_many(&mut self,io:&mut impl Io,number:u64,seq:u16,parent:u64,parent_seq:u16,plan:&[u64],new_data:&[u8],scratch:&mut [u8])->Res<()>{
        let kind=match plan.len(){6..=8=>KIND_NR_UNLINK,9..=16=>KIND_NR_UNLINK_LARGE,_=>return Err(EINVAL)};
        self.transact_namespace(io,kind,number,seq,parent,parent_seq,0,0,0,plan,new_data,scratch)
    }

    pub(crate) fn transact_namespace(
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
            KIND_TIMES => 2,
            KIND_CREATE | KIND_UNLINK | KIND_MKDIR | KIND_RMDIR | KIND_MOVE | KIND_INDEX_CREATE | KIND_INDEX_UNLINK | KIND_INDEX_MKDIR | KIND_INDEX_RMDIR | KIND_INDEX_PROMOTE | KIND_INDEX_CROSSLEAF_RENAME | KIND_INDEX_ROOT_PROMOTE => 4,
            KIND_INDEX_SPLIT => 5,
            KIND_INDEX_DEEP_SPLIT => 6,
            KIND_RESIZE | KIND_RENAME | KIND_INDEX_RESIZE | KIND_INDEX_RENAME | KIND_INDEX_DIR_RENAME | KIND_LINK_ADD | KIND_LINK_REMOVE | KIND_CROSS_LINK_ADD | KIND_CROSS_LINK_REMOVE | KIND_INDEX_SEPARATOR_RESIZE | KIND_INDEX_SEPARATOR_RENAME => 3,
            KIND_ALLOCATE => 5,
            KIND_GROW_ONE => 4,
            KIND_FREE_ONE => 5,
            KIND_GROW_TWO => 6,
            KIND_MAPPED_RESIZE if (5..=7).contains(&plan.len()) => plan.len(),
            KIND_GROW_MANY if (7..=8).contains(&plan.len()) => plan.len(),
            KIND_GROW_BULK if (9..=16).contains(&plan.len()) => plan.len(),
            KIND_PROMOTE_BULK if (6..=16).contains(&plan.len()) => plan.len(),
            KIND_EXTEND_BULK if (10..=16).contains(&plan.len()) => plan.len(),
            KIND_BULK_RESIZE | KIND_BULK_FREE if (9..=16).contains(&plan.len()) => plan.len(),
            KIND_FREE_MANY | KIND_TAIL_FREE | KIND_NR_UNLINK if (6..=8).contains(&plan.len()) => plan.len(),
            KIND_INDEX_NR_UNLINK if (6..=7).contains(&plan.len()) => plan.len(),
            KIND_INDEX_NR_UNLINK_LARGE if (8..=16).contains(&plan.len()) => plan.len(),
            KIND_NR_UNLINK_LARGE if (9..=16).contains(&plan.len()) => plan.len(),
            _ => return Err(EINVAL),
        };
        if self.header.pending() {
            return Err(EUCLEAN);
        }
        if plan.len() != count || new_data.len() != count * BLOCK {
            return Err(EINVAL);
        }
        let generation = self.header.generation.checked_add(1).ok_or(OVERFLOW)?;
        generation.checked_add(2).ok_or(OVERFLOW)?;
        let h = Header {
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
        self.transact_metadata(io, h, plan, new_data, scratch, true)
    }

    /// The common metadata protocol. A caller can supply either a legacy
    /// one-block workspace (serial writes, for new operation kinds until
    /// opted in), or exactly (count+1) blocks. The latter preserves old
    /// images in caller-owned heap memory and batches payloads/targets.
    /// Format, generation, durable dirty/COMMITTED/CLEAN ordering unchanged.
    fn transact_metadata(
        &mut self,
        io: &mut impl Io,
        mut h: Header,
        plan: &[u64],
        new_data: &[u8],
        workspace: &mut [u8],
        save_new: bool,
    ) -> Res<()> {
        let count = h.count;
        let bytes = count.checked_mul(BLOCK).ok_or(OVERFLOW)?;
        let batch_bytes = metadata_workspace_bytes(count)?;
        if count < 2
            || count > MAX_BLOCKS
            || plan.len() != count
            || new_data.len() != bytes
            || !matches!(workspace.len(), n if n == BLOCK || n == batch_bytes)
        {
            return Err(EINVAL);
        }
        let batched = workspace.len() == batch_bytes;
        let (scratch, old_data) = workspace.split_at_mut_checked(BLOCK).ok_or(EINVAL)?;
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
        let old_last = count.checked_add(1).ok_or(OVERFLOW)?;
        self.desc.block(old_last)?;
        let new_slot = count.checked_add(2).ok_or(OVERFLOW)?;
        if save_new {
            self.desc
                .block(old_last.checked_add(count).ok_or(OVERFLOW)?)?;
        }
        if batched {
            // All old data captured and checksummed before any log mutation.
            for (item, old) in h
                .items
                .get_mut(..count)
                .ok_or(EIO)?
                .iter_mut()
                .zip(old_data.chunks_exact_mut(BLOCK))
            {
                io.read(item.target, old)?;
                item.checksum = crc32c(old);
            }
            for i in 0..count {
                if immutable_item(h.kind, h.count, h.argument, i)? {
                    let at = i.checked_mul(BLOCK).ok_or(OVERFLOW)?;
                    let end = at.checked_add(BLOCK).ok_or(OVERFLOW)?;
                    if old_data.get(at..end).ok_or(EIO)? != new_data.get(at..end).ok_or(EIO)? {
                        return Err(EUCLEAN);
                    }
                }
            }
            io.write_run(self.desc.block(2)?, old_data)?;
            if save_new {
                io.write_run(self.desc.block(new_slot)?, new_data)?;
            }
        } else {
            // Legacy callers retain serial old/new payload ordering.
            for (i, (item, new)) in h
                .items
                .get_mut(..count)
                .ok_or(EIO)?
                .iter_mut()
                .zip(new_data.chunks_exact(BLOCK))
                .enumerate()
            {
                io.read(item.target, scratch)?;
                if immutable_item(h.kind, h.count, h.argument, i)? && scratch != new {
                    return Err(EUCLEAN);
                }
                item.checksum = crc32c(scratch);
                io.write(self.desc.block(i.checked_add(2).ok_or(OVERFLOW)?)?, scratch)?;
                if save_new {
                    io.write(
                        self.desc.block(new_slot.checked_add(i).ok_or(OVERFLOW)?)?,
                        new,
                    )?;
                }
            }
        }
        io.flush()?;
        self.publish(io, h, scratch)?;
        let dirty = *plan.first().ok_or(EIO)?;
        // Do not batch the dirty marker with metadata. The marker must be
        // durable before issuing ANY target write, and remains durable until
        // COMMITTED is itself durably published.
        io.write(dirty, new_data.get(..BLOCK).ok_or(EIO)?)?;
        io.flush()?;
        let targets = plan.get(1..).ok_or(EIO)?;
        let data = new_data.get(BLOCK..).ok_or(EIO)?;
        if batched && matches!(h.kind,KIND_ALLOCATE|KIND_GROW_TWO|KIND_GROW_MANY) {
            // Exactly the legacy durable phases: initialized DATA, native
            // reservation bitmap, then FILE + parent. Group only within.
            let bitmap=count.checked_sub(3).ok_or(EUCLEAN)?;
            write_phase(io,plan,new_data,1,bitmap)?;io.flush()?;
            write_phase(io,plan,new_data,bitmap,bitmap+1)?;io.flush()?;
            write_phase(io,plan,new_data,bitmap+1,count)?;
        } else if batched && matches!(h.kind,KIND_GROW_ONE|KIND_MAPPED_RESIZE) {
            let metadata=count.checked_sub(2).ok_or(EUCLEAN)?;
            write_phase(io,plan,new_data,1,metadata)?;io.flush()?;
            write_phase(io,plan,new_data,metadata,count)?;
        } else if batched && matches!(h.kind,KIND_FREE_ONE|KIND_FREE_MANY) {
            // Remove FILE/parent mapping durably before releasing native
            // allocation. Indices >=4 are immutable DATA witnesses.
            write_phase(io,plan,new_data,1,3)?;io.flush()?;
            write_phase(io,plan,new_data,3,4)?;
        } else if batched && matches!(h.kind,KIND_GROW_BULK|KIND_PROMOTE_BULK|KIND_EXTEND_BULK|KIND_BULK_RESIZE|KIND_BULK_FREE|KIND_TAIL_FREE) {
            // Within one independently durable phase there is no ordering
            // requirement. All complete targets are submitted together;
            // the prior PREPARED picture covers arbitrary completion masks
            // and torn sectors. Never batch across bitmap/data/MFT barriers.
            let n=count.checked_sub(4).ok_or(EUCLEAN)?;
            if matches!(h.kind,KIND_BULK_RESIZE|KIND_BULK_FREE|KIND_TAIL_FREE) {
                let keep=if h.kind==KIND_BULK_FREE{0}else{usize::try_from((h.argument-1)/BLOCK as u64+1).map_err(|_|OVERFLOW)?};
                // Immutable freed data and unchanged bitmap are never written.
                write_phase(io,plan,new_data,1,keep+1)?;io.flush()?;
                write_phase(io,plan,new_data,n+2,count)?;io.flush()?;
                if keep<n{write_phase(io,plan,new_data,n+1,n+2)?;}
            }else{
                write_phase(io,plan,new_data,1,n+1)?;io.flush()?;
                write_phase(io,plan,new_data,n+1,n+2)?;io.flush()?;
                write_phase(io,plan,new_data,n+2,count)?;
            }
        } else if matches!(h.kind,KIND_TAIL_FREE|KIND_BULK_RESIZE|KIND_BULK_FREE) {
            // Live order differs from log order: retained data first,
            // remove trailing mapping before clearing any allocation bits.
            let n = count.checked_sub(4).ok_or(EUCLEAN)?;
            let keep=if h.kind==KIND_BULK_FREE{0}else{usize::try_from((h.argument-1)/BLOCK as u64+1).map_err(|_|OVERFLOW)?};
            for i in 1..=keep {
                let at = i.checked_mul(BLOCK).ok_or(OVERFLOW)?;
                io.write(
                    *plan.get(i).ok_or(EIO)?,
                    new_data
                        .get(at..at.checked_add(BLOCK).ok_or(OVERFLOW)?)
                        .ok_or(EIO)?,
                )?;
            }
            io.flush()?;
            for i in n + 2..count {
                let at = i.checked_mul(BLOCK).ok_or(OVERFLOW)?;
                io.write(
                    *plan.get(i).ok_or(EIO)?,
                    new_data
                        .get(at..at.checked_add(BLOCK).ok_or(OVERFLOW)?)
                        .ok_or(EIO)?,
                )?;
            }
            io.flush()?;
            if keep<n {
                let i=n+1;let at=i.checked_mul(BLOCK).ok_or(OVERFLOW)?;
                io.write(*plan.get(i).ok_or(EIO)?,new_data.get(at..at.checked_add(BLOCK).ok_or(OVERFLOW)?).ok_or(EIO)?)?;
            }
        } else if matches!(
            h.kind,
            KIND_ALLOCATE
                | KIND_GROW_ONE
                | KIND_FREE_ONE
                | KIND_GROW_TWO
                | KIND_MAPPED_RESIZE
                | KIND_GROW_MANY
                | KIND_GROW_BULK
                | KIND_PROMOTE_BULK
                | KIND_EXTEND_BULK
                | KIND_BULK_RESIZE
                | KIND_BULK_FREE
                | KIND_FREE_MANY | KIND_INDEX_PROMOTE | KIND_INDEX_SPLIT | KIND_INDEX_ROOT_PROMOTE | KIND_INDEX_DEEP_SPLIT | KIND_INDEX_MKDIR | KIND_INDEX_RMDIR | KIND_INDEX_DIR_RENAME | KIND_INDEX_CROSSLEAF_RENAME | KIND_INDEX_SEPARATOR_RESIZE | KIND_INDEX_SEPARATOR_RENAME | KIND_NR_UNLINK | KIND_NR_UNLINK_LARGE | KIND_INDEX_NR_UNLINK | KIND_INDEX_NR_UNLINK_LARGE
        ) {
            // Allocation data and bitmap reservation must each be durable
            // before publishing any MFT/index mapping. Never batch across
            // these barriers, even if a future caller uses large workspace.
            for i in 1..count {
                if immutable_item(h.kind, h.count, h.argument, i)? {
                    continue;
                } // immutable witness
                let at = i.checked_mul(BLOCK).ok_or(OVERFLOW)?;
                io.write(
                    *plan.get(i).ok_or(EIO)?,
                    new_data
                        .get(at..at.checked_add(BLOCK).ok_or(OVERFLOW)?)
                        .ok_or(EIO)?,
                )?;
                if matches!(h.kind,KIND_INDEX_PROMOTE | KIND_INDEX_SPLIT | KIND_INDEX_ROOT_PROMOTE | KIND_INDEX_DEEP_SPLIT | KIND_INDEX_MKDIR | KIND_INDEX_RMDIR | KIND_INDEX_DIR_RENAME | KIND_INDEX_CROSSLEAF_RENAME | KIND_INDEX_SEPARATOR_RESIZE | KIND_INDEX_SEPARATOR_RENAME) || (h.kind == KIND_ALLOCATE && (i == 1 || i == 2))
                    || (h.kind == KIND_GROW_ONE && i == 1)
                    || (matches!(h.kind, KIND_FREE_ONE | KIND_FREE_MANY) && i == 2)
                    || (matches!(h.kind,KIND_NR_UNLINK|KIND_NR_UNLINK_LARGE|KIND_INDEX_NR_UNLINK|KIND_INDEX_NR_UNLINK_LARGE) && (1..=3).contains(&i))
                    || (h.kind == KIND_GROW_TWO && (i == 2 || i == 3))
                    || (h.kind == KIND_MAPPED_RESIZE && i == count - 3)
                    || (matches!(h.kind,KIND_GROW_MANY|KIND_GROW_BULK|KIND_PROMOTE_BULK|KIND_EXTEND_BULK) && (i == count - 4 || i == count - 3))
                {
                    io.flush()?;
                }
            }
        } else if batched {
            io.write_blocks(targets, data)?;
        } else {
            for (off, block) in targets.iter().zip(data.chunks_exact(BLOCK)) {
                io.write(*off, block)?;
            }
        }
        if !matches!(h.kind,KIND_INDEX_PROMOTE | KIND_INDEX_SPLIT | KIND_INDEX_ROOT_PROMOTE | KIND_INDEX_DEEP_SPLIT | KIND_INDEX_MKDIR | KIND_INDEX_RMDIR | KIND_INDEX_DIR_RENAME | KIND_INDEX_CROSSLEAF_RENAME | KIND_INDEX_SEPARATOR_RESIZE | KIND_INDEX_SEPARATOR_RENAME) { io.flush()?; }
        let mut committed = h;
        committed.generation = committed.generation.checked_add(1).ok_or(OVERFLOW)?;
        committed.state = COMMITTED;
        self.publish(io, committed, scratch)?;
        // Read old dirty block through the checksummed log as before.
        self.read_old(io, 0, scratch)?;
        io.write(dirty, scratch)?;
        io.flush()?;
        self.clear(io, scratch)
    }
}

/// Complete validated targets within a single preselected durable phase.
fn write_phase(io:&mut impl Io,plan:&[u64],new_data:&[u8],lo:usize,hi:usize)->Res<()> {
    if lo==hi{return Ok(());}
    let a=lo.checked_mul(BLOCK).ok_or(OVERFLOW)?;
    let b=hi.checked_mul(BLOCK).ok_or(OVERFLOW)?;
    io.write_blocks(plan.get(lo..hi).ok_or(EIO)?,new_data.get(a..b).ok_or(EIO)?)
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
        forbidden_many: Vec<u64>,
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
                forbidden_many: Vec::new(),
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
            assert!(!self.forbidden_many.contains(&off),"released data witness was written");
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
    // A plugged submission can complete a later block despite an earlier
    // error; and a failing device can persist a torn sector subset. Simulate
    // each completion mask, not just the serial-prefix failure model.
    #[test]
    fn batch_completion_masks_and_torn_targets_undo_exactly() {
        struct BatchSim {
            io: Sim,
            mask: usize,
            torn: bool,
            base: u64,
        }
        impl Io for BatchSim {
            fn read(&mut self, off: u64, buf: &mut [u8]) -> Res<()> {
                self.io.read(off, buf)
            }
            fn write(&mut self, off: u64, buf: &[u8]) -> Res<()> {
                self.io.write(off, buf)
            }
            fn flush(&mut self) -> Res<()> {
                self.io.flush()
            }
            fn write_run(&mut self, off: u64, buf: &[u8]) -> Res<()> {
                if off != self.base {
                    for (i, b) in buf.chunks_exact(BLOCK).enumerate() {
                        self.io.write(off + (i * BLOCK) as u64, b)?;
                    }
                    return Ok(());
                }
                for (i, b) in buf.chunks_exact(BLOCK).enumerate() {
                    if self.mask & (1 << i) != 0 {
                        let at = off as usize + i * BLOCK;
                        let n = if self.torn { BLOCK / 2 } else { BLOCK };
                        self.io.live[at..at + n].copy_from_slice(&b[..n]);
                        self.io.durable[at..at + n].copy_from_slice(&b[..n]);
                    }
                }
                Err(EIO)
            }
        }
        let base = TARGET[0];
        let plan = [base, base + BLOCK as u64, base + 2 * BLOCK as u64];
        for mask in 0..8 {
            for torn in [false, true] {
                let mut io = BatchSim {
                    io: seed(),
                    mask,
                    torn,
                    base,
                };
                let original = io.io.durable.clone();
                let mut scratch = [0; BLOCK];
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                assert_eq!(
                    j.transact(
                        &mut io,
                        17,
                        1,
                        0,
                        (3 * BLOCK) as u64,
                        &plan,
                        &vec![0xe7; BLOCK * 3],
                        &mut vec![0; BLOCK * 3],
                        &mut scratch
                    ),
                    Err(EIO)
                );
                io.io.crash();
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                assert!(j.header.pending());
                j.recover(&mut io, &plan, &mut scratch).unwrap();
                assert!(!j.header.pending());
                let d = desc();
                let lo = d.base as usize;
                let hi = lo + d.bytes as usize;
                assert_eq!(&io.io.durable[..lo], &original[..lo]);
                assert_eq!(&io.io.durable[hi..], &original[hi..]);
            }
        }
    }

    // Ordinary same-size DATA has one target phase. Model the kernel's
    // unordered target completion independently of the serial old-log path;
    // a failing batch may persist any subset and individual torn sectors.
    struct FragmentData {
        io: Sim,
        plan: Vec<u64>,
        old: Vec<u8>,
        new: Vec<u8>,
        fail: Option<(u32, bool)>,
        fail_old: Option<usize>,
        old_groups: usize,
        target_runs: usize,
        groups: usize,
        flushes: usize,
        active: bool,
    }

    impl FragmentData {
        fn setup(count: usize, fragmented: bool) -> Self {
            let plan: Vec<u64> = (0..count)
                .map(|i| {
                    let physical = if fragmented {
                        if i % 2 == 0 { i / 2 } else { count - 1 - i / 2 }
                    } else { i };
                    32 * 1024 + physical as u64 * if fragmented { 2 * BLOCK as u64 } else { BLOCK as u64 }
                })
                .collect();
            let mut io = seed();
            let mut old = vec![0; count * BLOCK];
            let mut new = old.clone();
            for (i, off) in plan.iter().enumerate() {
                old[i * BLOCK..(i + 1) * BLOCK].fill(0x20 + i as u8);
                new[i * BLOCK..(i + 1) * BLOCK].fill(0xa0 + i as u8);
                io.live[*off as usize..*off as usize + BLOCK]
                    .copy_from_slice(&old[i * BLOCK..(i + 1) * BLOCK]);
            }
            io.durable.clone_from(&io.live);
            Self { io, plan, old, new, fail: None, fail_old: None, old_groups: 0,
                   target_runs: 0, groups: 0, flushes: 0, active: false }
        }
        fn durable_header(&self) -> Header {
            let d = desc();
            (0..2).filter_map(|s| {
                let at = d.block(s).unwrap() as usize;
                Header::parse(&d, &self.io.durable[at..at + BLOCK]).ok()
            }).max_by_key(|h| h.generation).unwrap()
        }
        fn check_prepared(&self) {
            let h = self.durable_header();
            assert!(h.pending() && !h.committed());
            assert_eq!(h.kind, KIND_DATA);
            assert_eq!(h.count, self.plan.len());
            for (i, off) in self.plan.iter().enumerate() {
                let at = desc().block(i + 2).unwrap() as usize;
                let old = &self.old[i * BLOCK..(i + 1) * BLOCK];
                assert_eq!(&self.io.durable[at..at + BLOCK], old);
                assert_eq!(h.items[i].target, *off);
                assert_eq!(h.items[i].checksum, crc32c(old));
                assert_eq!(h.items[i].new_checksum, crc32c(&self.new[i * BLOCK..(i + 1) * BLOCK]));
            }
        }
    }

    impl Io for FragmentData {
        fn read(&mut self, off: u64, buf: &mut [u8]) -> Res<()> {
            self.io.read(off, buf)
        }
        fn read_blocks(&mut self, plan: &[u64], buf: &mut [u8]) -> Res<()> {
            self.old_groups += 1;
            assert_eq!(plan, &self.plan);
            assert_eq!(buf.len(), self.old.len());
            assert!(!self.durable_header().pending());
            assert_eq!(self.io.step, 0, "capture must precede every journal write/flush");
            // Independent completion order, including all other targets
            // completing despite a selected read failure. Partial scratch
            // must never become an old undo picture.
            for (i, (off, block)) in plan.iter().zip(buf.chunks_exact_mut(BLOCK)).enumerate().rev() {
                if self.fail_old == Some(i) { block.fill(0xde); continue; }
                self.io.read(*off, block)?;
            }
            if self.fail_old.is_some() { return Err(EIO); }
            assert_eq!(buf, &self.old);
            Ok(())
        }
        fn write(&mut self, off: u64, buf: &[u8]) -> Res<()> {
            if self.active && off >= desc().base && off < desc().base + 2 * BLOCK as u64 {
                if let Ok(h) = Header::parse(&desc(), buf) {
                    if !h.pending() {
                        // CLEAN can only follow the full durable new picture.
                        for (i, p) in self.plan.iter().enumerate() {
                            assert_eq!(&self.io.durable[*p as usize..*p as usize + BLOCK],
                                       &self.new[i * BLOCK..(i + 1) * BLOCK]);
                        }
                    }
                }
            }
            self.io.write(off, buf)
        }
        fn write_run(&mut self, off: u64, buf: &[u8]) -> Res<()> {
            if self.active && off < desc().base {
                self.target_runs += 1;
                self.check_prepared();
            }
            for (i, block) in buf.chunks_exact(BLOCK).enumerate() {
                self.io.write(off + (i * BLOCK) as u64, block)?;
            }
            Ok(())
        }
        fn write_blocks(&mut self, plan: &[u64], buf: &[u8]) -> Res<()> {
            self.groups += 1;
            assert_eq!(plan, &self.plan);
            assert_eq!(buf, &self.new);
            self.check_prepared();
            if let Some((mask, torn)) = self.fail {
                // Reverse completion and non-prefix torn sectors. Different
                // logical blocks have distinct bytes to check placement.
                for (i, (off, b)) in plan.iter().zip(buf.chunks_exact(BLOCK)).enumerate().rev() {
                    if mask & (1u32 << i) == 0 { continue; }
                    let at = *off as usize;
                    for sector in 0..BLOCK / 512 {
                        if torn && (sector + i) % 2 != 0 { continue; }
                        let lo = sector * 512;
                        let hi = lo + 512;
                        self.io.live[at + lo..at + hi].copy_from_slice(&b[lo..hi]);
                        self.io.durable[at + lo..at + hi].copy_from_slice(&b[lo..hi]);
                    }
                }
                return Err(EIO);
            }
            for (off, b) in plan.iter().zip(buf.chunks_exact(BLOCK)).rev() {
                self.io.write(*off, b)?;
            }
            Ok(())
        }
        fn flush(&mut self) -> Res<()> {
            if self.active { self.flushes += 1; }
            self.io.flush()
        }
    }

    fn fragment_data_run(io: &mut FragmentData, grouped: bool) -> Res<()> {
        fragment_data_run_policies(io, grouped, false)
    }

    fn fragment_data_run_policies(io: &mut FragmentData, grouped: bool, group_old: bool) -> Res<()> {
        let mut scratch = [0; BLOCK];
        let mut j = Journal::open(io, desc(), false, &mut scratch).unwrap();
        let (plan, new) = (io.plan.clone(), io.new.clone());
        io.active = true;
        let result = j.transact_with_groups(io, 17, 1, 0, new.len() as u64,
            &plan, &new, &mut vec![0; new.len()], &mut scratch, grouped, group_old);
        io.active = false;
        result
    }

    #[test]
    fn fragmented_data_success_exact_serial_header_and_barriers() {
        for count in [1, 4, 8, 32] {
            for fragmented in [false, true] {
                let mut serial = FragmentData::setup(count, fragmented);
                let mut grouped = FragmentData::setup(count, fragmented);
                fragment_data_run(&mut serial, false).unwrap();
                fragment_data_run(&mut grouped, true).unwrap();
                assert_eq!(serial.io.durable, grouped.io.durable);
                assert_eq!(serial.flushes, 4);
                assert_eq!(serial.flushes, grouped.flushes);
                assert_eq!(serial.groups, 0);
                assert_eq!(grouped.groups, usize::from(fragmented && count > 1));
                assert_eq!(grouped.target_runs, if fragmented && count > 1 {0} else {1});
            }
        }
    }

    #[test]
    fn fragmented_data_nonprefix_completion_and_torn_sector_undo() {
        for count in [4usize, 8, 32] {
            let masks: Vec<u32> = if count < 32 {
                (0..1u32 << count).collect()
            } else {
                vec![0, 1, 1 << 31, 0x5555_5555, 0xaaaa_aaaa, 0xffff_0000, 0xffff_ffff]
            };
            for mask in masks {
                for torn in [false, true] {
                    let mut io = FragmentData::setup(count, true);
                    io.fail = Some((mask, torn));
                    let original = io.io.durable.clone();
                    assert_eq!(fragment_data_run(&mut io, true), Err(EIO));
                    assert_eq!(io.groups, 1);
                    assert_eq!(io.flushes, 2);
                    io.io.crash();
                    let mut scratch = [0; BLOCK];
                    let mut j = Journal::open(&mut io.io, desc(), false, &mut scratch).unwrap();
                    assert!(j.header.pending());
                    j.recover(&mut io.io, &io.plan, &mut scratch).unwrap();
                    assert!(!j.header.pending());
                    let d = desc();
                    let lo = d.base as usize;
                    let hi = lo + d.bytes as usize;
                    assert_eq!(&io.io.durable[..lo], &original[..lo]);
                    assert_eq!(&io.io.durable[hi..], &original[hi..]);
                }
            }
        }
    }

    #[test]
    fn fragmented_data_all_ordered_protocol_cut_points() {
        let mut successful = FragmentData::setup(32, true);
        fragment_data_run(&mut successful, true).unwrap();
        let steps = successful.io.step;
        for step in 1..=steps {
            for cut in [Cut::Before, Cut::After, Cut::Torn] {
                let mut io = FragmentData::setup(32, true);
                let original = io.io.durable.clone();
                io.io.fail = Some((step, cut));
                assert_eq!(fragment_data_run(&mut io, true), Err(EIO));
                io.io.crash();
                let mut scratch = [0; BLOCK];
                let mut j = Journal::open(&mut io.io, desc(), false, &mut scratch).unwrap();
                let pending = j.header.pending();
                if pending { j.recover(&mut io.io, &io.plan, &mut scratch).unwrap(); }
                let d = desc();
                let lo = d.base as usize;
                let hi = lo + d.bytes as usize;
                let data = &io.io.durable[..lo];
                let old = &original[..lo];
                let new = &successful.io.durable[..lo];
                assert!(data == old || data == new, "step={step} {cut:?}");
                if pending { assert_eq!(data, old); }
                assert_eq!(&io.io.durable[hi..], &original[hi..]);
                assert!(!j.header.pending());
            }
        }
    }

    #[test]
    fn exact_old_data_capture_changes_neither_picture_nor_barriers() {
        for count in [1, 4, 8, 32] {
            for fragmented in [false, true] {
                for group_write in [false, true] {
                    let mut serial = FragmentData::setup(count, fragmented);
                    let mut grouped = FragmentData::setup(count, fragmented);
                    fragment_data_run_policies(&mut serial, group_write, false).unwrap();
                    fragment_data_run_policies(&mut grouped, group_write, true).unwrap();
                    assert_eq!(grouped.old_groups, usize::from(count > 1));
                    assert_eq!(serial.old_groups, 0);
                    assert_eq!(grouped.groups, serial.groups);
                    assert_eq!(grouped.target_runs, serial.target_runs);
                    assert_eq!(grouped.flushes, serial.flushes);
                    assert_eq!(grouped.io.durable, serial.io.durable);
                }
            }
        }
    }

    #[test]
    fn every_old_data_read_failure_precedes_any_log_or_target_write() {
        for count in [4usize, 8, 32] {
            for fragmented in [false, true] {
                for index in 0..count {
                    let mut io = FragmentData::setup(count, fragmented);
                    io.fail_old = Some(index);
                    let original = io.io.durable.clone();
                    assert_eq!(fragment_data_run_policies(&mut io, true, true), Err(EIO));
                    assert_eq!(io.old_groups, 1);
                    assert_eq!(io.groups, 0);
                    assert_eq!(io.target_runs, 0);
                    assert_eq!(io.flushes, 0);
                    assert_eq!(io.io.step, 0);
                    assert_eq!(io.io.live, original);
                    assert_eq!(io.io.durable, original);
                    assert!(!io.durable_header().pending());
                }
            }
        }
    }

    #[test]
    fn table_crc_matches_reference_for_varied_inputs() {
        let mut data = vec![0u8; 128 * 1024];
        let mut seed = 0x9835_eb21u32;
        for b in &mut data {
            seed ^= seed << 13;
            seed ^= seed >> 17;
            seed ^= seed << 5;
            *b = seed as u8;
        }
        for n in [0, 1, 7, 8, 31, 255, 256, 4095, 4096, 4097, 65536, 131072] {
            let mut reference = !0u32;
            for b in &data[..n] {
                reference ^= *b as u32;
                for _ in 0..8 {
                    reference = (reference >> 1) ^ (0x82f63b78 & 0u32.wrapping_sub(reference & 1));
                }
            }
            assert_eq!(crc32c(&data[..n]), !reference);
        }
    }

    #[test]
    fn metadata_workspace_sizes_fail_closed() {
        assert_eq!(metadata_workspace_bytes(0), Err(EINVAL));
        assert_eq!(metadata_workspace_bytes(1), Err(EINVAL));
        assert_eq!(metadata_workspace_bytes(2), Ok(3 * BLOCK));
        assert_eq!(
            metadata_workspace_bytes(MAX_BLOCKS),
            Ok((MAX_BLOCKS + 1) * BLOCK)
        );
        assert_eq!(metadata_workspace_bytes(MAX_BLOCKS + 1), Err(EINVAL));
        assert_eq!(metadata_workspace_bytes(usize::MAX), Err(EINVAL));
    }

    #[test]
    fn metadata_batches_preserve_barriers_and_every_completion_mask() {
        struct MetaBatch {
            io: Sim,
            plan: Vec<u64>,
            old: Vec<u8>,
            new: Vec<u8>,
            failure: Option<(usize, bool)>,
            payload_runs: usize,
            target_batches: usize,
            active: bool,
        }
        impl MetaBatch {
            fn durable_header(&self) -> Header {
                let d = desc();
                let mut heads = Vec::new();
                for slot in 0..2 {
                    let at = d.block(slot).unwrap() as usize;
                    if let Ok(h) = Header::parse(&d, &self.io.durable[at..at + BLOCK]) {
                        heads.push(h);
                    }
                }
                *heads.iter().max_by_key(|h| h.generation).unwrap()
            }
        }
        impl Io for MetaBatch {
            fn read(&mut self, off: u64, buf: &mut [u8]) -> Res<()> {
                self.io.read(off, buf)
            }
            fn write(&mut self, off: u64, buf: &[u8]) -> Res<()> {
                if self.active && off == self.plan[0] && buf == &self.old[..BLOCK] {
                    assert!(self.durable_header().committed());
                    for (i, p) in self.plan.iter().enumerate().skip(1) {
                        let at = *p as usize;
                        assert_eq!(
                            &self.io.durable[at..at + BLOCK],
                            &self.new[i * BLOCK..(i + 1) * BLOCK]
                        );
                    }
                }
                self.io.write(off, buf)
            }
            fn flush(&mut self) -> Res<()> {
                self.io.flush()
            }
            fn write_run(&mut self, off: u64, buf: &[u8]) -> Res<()> {
                assert_ne!(self.plan[0], off);
                assert!(off >= desc().base + 2 * BLOCK as u64);
                self.payload_runs += 1;
                for (i, b) in buf.chunks_exact(BLOCK).enumerate() {
                    self.io.write(off + (i * BLOCK) as u64, b)?;
                }
                Ok(())
            }
            fn write_blocks(&mut self, plan: &[u64], buf: &[u8]) -> Res<()> {
                self.target_batches += 1;
                assert_eq!(plan, &self.plan[1..]);
                assert_eq!(buf, &self.new[BLOCK..]);
                let h = self.durable_header();
                assert!(h.pending() && !h.committed());
                let dirty = self.plan[0] as usize;
                assert_eq!(&self.io.durable[dirty..dirty + BLOCK], &self.new[..BLOCK]);
                for i in 0..h.count {
                    let at = desc().block(i + 2).unwrap() as usize;
                    assert_eq!(
                        &self.io.durable[at..at + BLOCK],
                        &self.old[i * BLOCK..(i + 1) * BLOCK]
                    );
                    if h.kind != KIND_RESIDENT {
                        let at = desc().block(i + h.count + 2).unwrap() as usize;
                        assert_eq!(
                            &self.io.durable[at..at + BLOCK],
                            &self.new[i * BLOCK..(i + 1) * BLOCK]
                        );
                    }
                }
                if let Some((mask, torn)) = self.failure {
                    for (i, (off, b)) in plan.iter().zip(buf.chunks_exact(BLOCK)).enumerate() {
                        if mask & (1 << i) != 0 {
                            let at = *off as usize;
                            let n = if torn { BLOCK / 2 } else { BLOCK };
                            self.io.live[at..at + n].copy_from_slice(&b[..n]);
                            self.io.durable[at..at + n].copy_from_slice(&b[..n]);
                        }
                    }
                    return Err(EIO);
                }
                for (off, b) in plan.iter().zip(buf.chunks_exact(BLOCK)) {
                    self.io.write(*off, b)?;
                }
                Ok(())
            }
        }
        for kind in [
            KIND_RESIDENT,
            KIND_CREATE,
            KIND_RESIZE,
            KIND_RENAME,
            KIND_UNLINK,
        ] {
            let count = match kind {
                KIND_RESIDENT => 2,
                KIND_CREATE | KIND_UNLINK => 4,
                _ => 3,
            };
            let plan = [64 * 1024u64, 128 * 1024, 96 * 1024, 192 * 1024][..count].to_vec();
            let mut cases = vec![None];
            for mask in 0..(1 << (count - 1)) {
                for torn in [false, true] {
                    cases.push(Some((mask, torn)));
                }
            }
            for failure in cases {
                let mut io = MetaBatch {
                    io: Sim::new(),
                    plan: plan.clone(),
                    old: vec![0; count * BLOCK],
                    new: vec![0; count * BLOCK],
                    failure,
                    payload_runs: 0,
                    target_batches: 0,
                    active: false,
                };
                for (i, p) in plan.iter().enumerate() {
                    io.old[i * BLOCK..(i + 1) * BLOCK].fill(0x20 + i as u8);
                    io.new[i * BLOCK..(i + 1) * BLOCK].fill(0xa0 + i as u8);
                    io.io.live[*p as usize..*p as usize + BLOCK]
                        .copy_from_slice(&io.old[i * BLOCK..(i + 1) * BLOCK]);
                }
                io.io.durable.clone_from(&io.io.live);
                let mut scratch = [0; BLOCK];
                let mut j = Journal::open(&mut io, desc(), true, &mut scratch).unwrap();
                let original = io.io.durable.clone();
                let new = io.new.clone();
                let mut workspace = vec![0; (count + 1) * BLOCK];
                io.active = true;
                let result = if kind == KIND_RESIDENT {
                    j.transact_resident(&mut io, 17, 1, 13, 37, &plan, &new, &mut workspace)
                } else {
                    j.transact_namespace(
                        &mut io,
                        kind,
                        64,
                        7,
                        70,
                        2,
                        if kind == KIND_RESIZE { 42 } else { 0 },
                        0,
                        0,
                        &plan,
                        &new,
                        &mut workspace,
                    )
                };
                io.active = false;
                assert_eq!(io.payload_runs, if kind == KIND_RESIDENT { 1 } else { 2 });
                assert_eq!(io.target_batches, 1);
                if failure.is_some() {
                    assert_eq!(result, Err(EIO));
                    io.io.crash();
                    let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                    assert!(j.header.pending() && !j.header.committed());
                    j.recover(&mut io, &plan, &mut scratch).unwrap();
                    let d = desc();
                    let lo = d.base as usize;
                    let hi = lo + d.bytes as usize;
                    assert_eq!(&io.io.durable[..lo], &original[..lo]);
                    assert_eq!(&io.io.durable[hi..], &original[hi..]);
                } else {
                    assert_eq!(result, Ok(()));
                    assert!(!j.header.pending());
                    assert_eq!(
                        &io.io.durable[plan[0] as usize..plan[0] as usize + BLOCK],
                        &io.old[..BLOCK]
                    );
                    for (i, p) in plan.iter().enumerate().skip(1) {
                        assert_eq!(
                            &io.io.durable[*p as usize..*p as usize + BLOCK],
                            &new[i * BLOCK..(i + 1) * BLOCK]
                        );
                    }
                }
            }
        }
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
                let result = j.transact(
                    &mut io,
                    17,
                    1,
                    0,
                    8192,
                    &TARGET,
                    &new,
                    &mut vec![0; new.len()],
                    &mut scratch,
                );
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
                        &mut vec![0; BLOCK * 2],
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
                &mut vec![0; BLOCK * 2],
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
                &mut vec![0; BLOCK * 2],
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
                &mut vec![0; BLOCK * 2],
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
    fn rename_unlink_journal_all_cut_points() {
        for (kind, count) in [
            (KIND_RENAME, 3usize),
            (KIND_LINK_ADD, 3usize),
            (KIND_LINK_REMOVE, 3usize),
            (KIND_CROSS_LINK_ADD, 3usize),
            (KIND_CROSS_LINK_REMOVE, 3usize),
            (KIND_UNLINK, 4usize),
            (KIND_MKDIR, 4usize),
            (KIND_RMDIR, 4usize),
            (KIND_MOVE, 4usize),
            (KIND_INDEX_CREATE, 4usize),
            (KIND_INDEX_RENAME, 3usize),
            (KIND_INDEX_UNLINK, 4usize),
            (KIND_INDEX_MKDIR,4usize),
            (KIND_INDEX_RMDIR,4usize),
            (KIND_INDEX_DIR_RENAME,3usize),
            (KIND_INDEX_CROSSLEAF_RENAME,4usize),
            (KIND_INDEX_SEPARATOR_RENAME,3usize),
        ] {
            let addresses = [64 * 1024u64, 128 * 1024, 192 * 1024, 256 * 1024];
            let plan = &addresses[..count];
            for cut in [Cut::Before, Cut::After, Cut::Torn] {
                for step in 1..=28 {
                    let mut io = seed();
                    let mut old = vec![0; count * BLOCK];
                    let mut new = old.clone();
                    for (i, p) in plan.iter().enumerate() {
                        let v = *p as usize;
                        old[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
                        new[i * BLOCK..(i + 1) * BLOCK].fill(0xc0 + i as u8);
                    }
                    let mut scratch = [0; BLOCK];
                    let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                    io.step = 0;
                    io.fail = Some((step, cut));
                    let result = j.transact_namespace(
                        &mut io,
                        kind,
                        63,
                        7,
                        70,
                        2,
                        if kind == KIND_MOVE { 71 } else { 0 },
                        if kind == KIND_MOVE { 3 } else { 0 },
                        0,
                        plan,
                        &new,
                        &mut scratch,
                    );
                    io.crash();
                    let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                    let committed = j.header.committed();
                    if j.header.pending() {
                        j.recover(&mut io, plan, &mut scratch).unwrap();
                    }
                    let mut got = vec![0; count * BLOCK];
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
    #[test]
    fn index_resize_cut_points() {
        let plan = [64 * 1024u64, 128 * 1024, 192 * 1024];
        for cut in [Cut::Before, Cut::After, Cut::Torn] {
            for step in 1..=24 {
                let mut io = seed();
                let mut old = vec![0; 3 * BLOCK];
                let mut new = old.clone();
                for (i, p) in plan.iter().enumerate() {
                    let v = *p as usize;
                    old[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
                    new[i * BLOCK..(i + 1) * BLOCK].fill(0xc0 + i as u8);
                }
                let mut scratch = [0; BLOCK];
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                io.step = 0;
                io.fail = Some((step, cut));
                let result = j.transact_namespace(
                    &mut io,
                    KIND_INDEX_RESIZE,
                    63,
                    7,
                    70,
                    2,
                    20,
                    12,
                    8,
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
    fn index_separator_resize_cut_points() {
        let plan = [64 * 1024u64, 128 * 1024, 192 * 1024];
        for cut in [Cut::Before, Cut::After, Cut::Torn] {
            for step in 1..=24 {
                let mut io = seed();
                let mut old = vec![0; 3 * BLOCK];
                let mut new = old.clone();
                for (i, p) in plan.iter().enumerate() {
                    let v = *p as usize;
                    old[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
                    new[i * BLOCK..(i + 1) * BLOCK].fill(0xc0 + i as u8);
                }
                let mut scratch = [0; BLOCK];
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                io.step = 0;
                io.fail = Some((step, cut));
                let result = j.transact_namespace(
                    &mut io,
                    KIND_INDEX_SEPARATOR_RESIZE,
                    63,
                    7,
                    70,
                    2,
                    20,
                    12,
                    8,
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
    fn index_promotion_cut_points() {
        let plan = [64 * 1024u64, 128 * 1024, 192 * 1024, 256 * 1024];
        for cut in [Cut::Before, Cut::After, Cut::Torn] {
            for step in 1..=32 {
                let mut io = seed();
                let mut old = vec![0; 4 * BLOCK];
                let mut new = old.clone();
                for (i, p) in plan.iter().enumerate() {
                    let v = *p as usize;
                    old[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
                    new[i * BLOCK..(i + 1) * BLOCK].fill(0xc0 + i as u8);
                }
                let mut scratch = [0; BLOCK];
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                io.step = 0;
                io.fail = Some((step, cut));
                let result = j.transact_namespace(
                    &mut io,
                    KIND_INDEX_PROMOTE,
                    63,
                    7,
                    63,
                    7,
                    0,
                    0,
                    0,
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
                let mut got = vec![0; 4 * BLOCK];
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
    fn index_split_cut_points() {
        let plan = [64 * 1024u64, 128 * 1024, 192 * 1024, 256 * 1024, 320 * 1024];
        for cut in [Cut::Before, Cut::After, Cut::Torn] {
            for step in 1..=36 {
                let mut io = seed();
                let mut old = vec![0; 5 * BLOCK];
                let mut new = old.clone();
                for (i, p) in plan.iter().enumerate() {
                    let v = *p as usize;
                    old[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
                    new[i * BLOCK..(i + 1) * BLOCK].fill(0xc0 + i as u8);
                }
                let mut scratch = [0; BLOCK];
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                io.step = 0;
                io.fail = Some((step, cut));
                let result = j.transact_namespace(
                    &mut io,
                    KIND_INDEX_SPLIT,
                    63,
                    7,
                    63,
                    7,
                    0,
                    0,
                    0,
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
                let mut got = vec![0; 5 * BLOCK];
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
    fn explicit_si_times_all_cut_points() {
        let plan=[64*1024u64,128*1024];
        for cut in [Cut::Before,Cut::After,Cut::Torn] {
            for step in 1..=24 {
                let mut io=seed();let mut old=vec![0u8;2*BLOCK];
                let mut new=old.clone();
                for (i,p) in plan.iter().enumerate(){
                    let at=*p as usize;
                    old[i*BLOCK..(i+1)*BLOCK].copy_from_slice(&io.durable[at..at+BLOCK]);
                    new[i*BLOCK..(i+1)*BLOCK].fill(0xc0+i as u8);
                }
                let mut scratch=[0;BLOCK];let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
                io.step=0;io.fail=Some((step,cut));
                let result=j.transact_namespace(&mut io,KIND_TIMES,63,7,3,1,0,0,0,&plan,&new,&mut scratch);
                io.crash();let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
                let committed=j.header.committed();
                if j.header.pending(){j.recover(&mut io,&plan,&mut scratch).unwrap();}
                assert_eq!(&io.durable[plan[0] as usize..plan[0] as usize+BLOCK],&old[..BLOCK]);
                let got=&io.durable[plan[1] as usize..plan[1] as usize+BLOCK];
                assert!(got==&old[BLOCK..]||got==&new[BLOCK..],"{cut:?} {step}");
                if committed||result.is_ok(){assert_eq!(got,&new[BLOCK..]);}
                assert!(!j.header.pending());
            }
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

    // Independent literal plans for all eight small-map operation kinds and
    // both variable-size boundary counts. These are the prior serial phase
    // boundaries, not derived from the new branch in transact_metadata.
    fn small_ordered_specs()->Vec<(u32,usize,u64,Vec<(usize,usize)>)> {
        vec![
            (KIND_ALLOCATE,5,708,vec![(1,2),(2,3),(3,5)]),
            (KIND_GROW_ONE,4,904,vec![(1,2),(2,4)]),
            (KIND_GROW_TWO,6,5000,vec![(1,3),(3,4),(4,6)]),
            (KIND_MAPPED_RESIZE,5,5000,vec![(1,3),(3,5)]),
            (KIND_MAPPED_RESIZE,7,13000,vec![(1,5),(5,7)]),
            (KIND_GROW_MANY,7,9000,vec![(1,4),(4,5),(5,7)]),
            (KIND_GROW_MANY,8,13000,vec![(1,5),(5,6),(6,8)]),
            (KIND_FREE_ONE,5,0,vec![(1,3),(3,4)]),
            (KIND_FREE_MANY,6,0,vec![(1,3),(3,4)]),
            (KIND_FREE_MANY,8,0,vec![(1,3),(3,4)]),
            (KIND_TAIL_FREE,6,300,vec![(1,2),(4,6),(3,4)]),
            (KIND_TAIL_FREE,8,4417,vec![(1,3),(6,8),(5,6)]),
        ]
    }
    fn small_ordered_model(kind:u32,count:usize,arg:u64)->(Sim,Vec<u64>,Vec<u8>,Vec<u8>) {
        let plan:Vec<u64>=(0..count).map(|i|64*1024+i as u64*8*1024).collect();
        let mut io=seed();let mut old=vec![0;count*BLOCK];let mut new=vec![0;count*BLOCK];
        for (i,p) in plan.iter().enumerate(){
            let at=*p as usize;old[i*BLOCK..(i+1)*BLOCK].fill(0x20+i as u8);
            let immutable=immutable_item(kind,count,arg,i).unwrap();
            new[i*BLOCK..(i+1)*BLOCK].fill(if immutable {0x20+i as u8}else{0xa0+i as u8});
            if immutable{io.forbidden_many.push(*p);}
            io.live[at..at+BLOCK].copy_from_slice(&old[i*BLOCK..(i+1)*BLOCK]);
        }
        io.durable.clone_from(&io.live);(io,plan,old,new)
    }
    #[test]
    fn small_ordered_batch_all_phase_completion_masks() {
        struct Grouped {
            io:Sim,plan:Vec<u64>,old:Vec<u8>,new:Vec<u8>,phases:Vec<(usize,usize)>,
            phase:usize,payloads:usize,flushes:usize,active:bool,fail:Option<(usize,usize,bool)>,
        }
        impl Grouped {
            fn durable_header(&self)->Header {
                let d=desc();(0..2).filter_map(|slot|{
                    let at=d.block(slot).unwrap() as usize;
                    Header::parse(&d,&self.io.durable[at..at+BLOCK]).ok()
                }).max_by_key(|h|h.generation).unwrap()
            }
            fn exact_data(&self,i:usize,after:bool){
                let at=self.plan[i] as usize;let picture=if after{&self.new}else{&self.old};
                assert_eq!(&self.io.durable[at..at+BLOCK],&picture[i*BLOCK..(i+1)*BLOCK]);
            }
        }
        impl Io for Grouped {
            fn read(&mut self,off:u64,buf:&mut[u8])->Res<()>{self.io.read(off,buf)}
            fn write(&mut self,off:u64,buf:&[u8])->Res<()> {
                if self.active {
                    if self.plan.iter().skip(1).any(|p|*p==off){panic!("target write outside its ordered group");}
                    if off==self.plan[0]&&buf==&self.old[..BLOCK]{assert!(self.durable_header().committed());for i in 1..self.plan.len(){self.exact_data(i,true);}}
                }
                self.io.write(off,buf)
            }
            fn flush(&mut self)->Res<()>{if self.active{self.flushes+=1;}self.io.flush()}
            fn write_run(&mut self,off:u64,buf:&[u8])->Res<()> {
                if self.active{assert!(off>=desc().base+2*BLOCK as u64);self.payloads+=1;}
                for (i,b) in buf.chunks_exact(BLOCK).enumerate(){self.io.write(off+(i*BLOCK) as u64,b)?;}Ok(())
            }
            fn write_blocks(&mut self,plan:&[u64],buf:&[u8])->Res<()> {
                if !self.active {for(p,b) in plan.iter().zip(buf.chunks_exact(BLOCK)){self.io.write(*p,b)?;}return Ok(());}
                let ix=self.phase;let (lo,hi)=self.phases[ix];self.phase+=1;
                assert_eq!(plan,&self.plan[lo..hi]);assert_eq!(buf,&self.new[lo*BLOCK..hi*BLOCK]);
                let h=self.durable_header();assert!(h.pending()&&!h.committed());self.exact_data(0,true);
                for i in 1..h.count {
                    let previous=self.phases[..ix].iter().any(|(l,r)|(*l..*r).contains(&i));self.exact_data(i,previous);
                    let at=desc().block(2+i).unwrap() as usize;let nt=desc().block(2+h.count+i).unwrap() as usize;
                    assert_eq!(&self.io.durable[at..at+BLOCK],&self.old[i*BLOCK..(i+1)*BLOCK]);
                    assert_eq!(&self.io.durable[nt..nt+BLOCK],&self.new[i*BLOCK..(i+1)*BLOCK]);
                }
                if let Some((fail_phase,mask,torn))=self.fail {if fail_phase==ix {
                    for (i,(off,b)) in plan.iter().zip(buf.chunks_exact(BLOCK)).enumerate(){
                        assert!(!self.io.forbidden_many.contains(off));if mask&(1<<i)==0{continue;}
                        let at=*off as usize;for sector in 0..BLOCK/512{if torn&&sector%2==0{continue;}
                            let s=sector*512;self.io.live[at+s..at+s+512].copy_from_slice(&b[s..s+512]);self.io.durable[at+s..at+s+512].copy_from_slice(&b[s..s+512]);}
                    }return Err(EIO);
                }}
                // Reverse completion order exercises a genuine target group.
                for i in (0..plan.len()).rev(){self.io.write(plan[i],&buf[i*BLOCK..(i+1)*BLOCK])?;}Ok(())
            }
        }
        for (kind,count,arg,phases) in small_ordered_specs(){
            let mut cases=vec![None];for (p,(lo,hi)) in phases.iter().copied().enumerate(){for mask in 0..(1<<(hi-lo)){for torn in [false,true]{cases.push(Some((p,mask,torn)));}}}
            for fail in cases {
                let (sim,plan,old,new)=small_ordered_model(kind,count,arg);
                let mut io=Grouped{io:sim,plan:plan.clone(),old:old.clone(),new:new.clone(),phases:phases.clone(),phase:0,payloads:0,flushes:0,active:false,fail};
                let before=io.io.durable.clone();let mut scratch=[0;BLOCK];let mut work=vec![0;metadata_workspace_bytes(count).unwrap()];
                let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();io.active=true;
                let result=j.transact_namespace(&mut io,kind,63,7,70,2,arg,0,0,&plan,&new,&mut work);io.active=false;
                assert_eq!(io.payloads,2);
                if let Some((phase,_,_))=fail{assert_eq!(result,Err(EIO));assert_eq!(io.phase,phase+1);io.io.crash();let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();assert!(j.header.pending()&&!j.header.committed());j.recover(&mut io,&plan,&mut scratch).unwrap();assert!(!j.header.pending());let d=desc();let lo=d.base as usize;let hi=lo+d.bytes as usize;assert_eq!(&io.io.durable[..lo],&before[..lo]);assert_eq!(&io.io.durable[hi..],&before[hi..]);}
                else {assert_eq!(result,Ok(()));assert_eq!(io.phase,phases.len());assert_eq!(io.flushes,phases.len()+6);assert!(!j.header.pending());io.exact_data(0,false);for i in 1..count{io.exact_data(i,true);}}
            }
        }
    }
    #[test]
    fn small_ordered_batch_all_serial_cut_points() {
        for (kind,count,arg,_) in small_ordered_specs(){
            for cut in [Cut::Before,Cut::After,Cut::Torn]{for step in 1..=52 {
                let (mut io,plan,old,new)=small_ordered_model(kind,count,arg);let mut scratch=[0;BLOCK];let mut work=vec![0;metadata_workspace_bytes(count).unwrap()];
                let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();io.step=0;io.fail=Some((step,cut));
                let result=j.transact_namespace(&mut io,kind,63,7,70,2,arg,0,0,&plan,&new,&mut work);io.crash();
                let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();let committed=j.header.committed();if j.header.pending(){j.recover(&mut io,&plan,&mut scratch).unwrap();}assert!(!j.header.pending());
                let mut actual=vec![0;count*BLOCK];for(i,p) in plan.iter().enumerate(){let v=*p as usize;actual[i*BLOCK..(i+1)*BLOCK].copy_from_slice(&io.durable[v..v+BLOCK]);}
                assert_eq!(actual[..BLOCK],old[..BLOCK]);assert!(actual[BLOCK..]==old[BLOCK..]||actual[BLOCK..]==new[BLOCK..]);
                if committed||result.is_ok(){assert_eq!(actual[BLOCK..],new[BLOCK..]);}
            }}
        }
    }

    #[test]
    fn new_ordered_kinds_with_batched_payloads_keep_live_target_barriers() {
        for (kind, n) in [
            (KIND_GROW_TWO, 1usize),
            (KIND_MAPPED_RESIZE, 2),
            (KIND_MAPPED_RESIZE, 4),
            (KIND_GROW_MANY, 2),
            (KIND_GROW_MANY, 3),
        ] {
            for cut in [Cut::Before, Cut::After, Cut::Torn] {
                for step in 1..=42 {
                    let (mut io, plan, old, new) = match kind {
                        KIND_GROW_TWO => {
                            let (io, p, o, n) = two_model();
                            (io, p.to_vec(), o, n)
                        }
                        KIND_MAPPED_RESIZE => mapped_model(n),
                        KIND_GROW_MANY => many_model(n),
                        _ => panic!("invalid fixture"),
                    };
                    let count = plan.len();
                    let mut workspace = vec![0u8; metadata_workspace_bytes(count).unwrap()];
                    let mut scratch = [0u8; BLOCK];
                    let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                    io.step = 0;
                    io.fail = Some((step, cut));
                    let off = n as u64 * BLOCK as u64;
                    let result = match kind {
                        KIND_GROW_TWO => j.transact_two(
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
                            &mut workspace,
                        ),
                        KIND_MAPPED_RESIZE => j.transact_mapped(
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
                            &mut workspace,
                        ),
                        KIND_GROW_MANY => j.transact_many(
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
                            &mut workspace,
                        ),
                        _ => panic!("invalid fixture"),
                    };
                    io.crash();
                    let read = |p: u64| &io.durable[p as usize..p as usize + BLOCK];
                    let data_end = if kind == KIND_MAPPED_RESIZE {
                        count - 3
                    } else {
                        count - 4
                    };
                    let metadata_changed = read(plan[count - 2])
                        != &old[(count - 2) * BLOCK..(count - 1) * BLOCK]
                        || read(plan[count - 1]) != &old[(count - 1) * BLOCK..count * BLOCK];
                    let bitmap_changed = kind != KIND_MAPPED_RESIZE
                        && read(plan[count - 3]) != &old[(count - 3) * BLOCK..(count - 2) * BLOCK];
                    if metadata_changed || bitmap_changed {
                        for i in 1..=data_end {
                            assert_eq!(read(plan[i]), &new[i * BLOCK..(i + 1) * BLOCK]);
                        }
                    }
                    if metadata_changed && kind != KIND_MAPPED_RESIZE {
                        assert_eq!(
                            read(plan[count - 3]),
                            &new[(count - 3) * BLOCK..(count - 2) * BLOCK]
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
                    assert!(got[BLOCK..] == old[BLOCK..] || got[BLOCK..] == new[BLOCK..]);
                    if committed || result.is_ok() {
                        assert_eq!(got[BLOCK..], new[BLOCK..]);
                    }
                    assert!(!j.header.pending());
                }
            }
        }
    }

    fn release_model(n:usize,keep:usize)->(Sim,Vec<u64>,Vec<u8>,Vec<u8>){
        let candidates=[64*1024u64,128*1024,176*1024,192*1024,224*1024,240*1024,272*1024,288*1024];
        let count=n+4;let plan=candidates[..count].to_vec();
        let mut io=seed();let mut old=vec![0u8;count*BLOCK];let mut new=vec![0u8;count*BLOCK];
        for (i,p) in plan.iter().enumerate(){
            let v=*p as usize;
            let witness=if keep==0{i>=4}else{i>keep&&i<=n};
            if witness {
                io.forbidden_many.push(*p);
                io.live[v..v+BLOCK].fill(0xc0+i as u8);
            }
            old[i*BLOCK..(i+1)*BLOCK].copy_from_slice(&io.live[v..v+BLOCK]);
            if witness {new[i*BLOCK..(i+1)*BLOCK].copy_from_slice(&old[i*BLOCK..(i+1)*BLOCK]);}
            else {new[i*BLOCK..(i+1)*BLOCK].fill(0xa0+i as u8);}
        }
        io.durable.clone_from(&io.live);
        (io,plan,old,new)
    }

    fn release_tx(j:&mut Journal,io:&mut Sim,keep:usize,plan:&[u64],new:&[u8],workspace:&mut [u8])->Res<()>{
        if keep==0 {j.transact_free_many(io,63,7,70,2,plan,new,workspace)}
        else {j.transact_tail(io,63,7,70,2,(keep-1) as u64*BLOCK as u64+300,plan,new,workspace)}
    }

    #[test]
    fn zero_and_tail_release_all_counts_and_cut_points_serial_and_batched() {
        for n in 2..=4 {
            for keep in 0..n {
                for batched in [false,true]{
                    for cut in [Cut::Before,Cut::After,Cut::Torn]{
                        for step in 1..=38{
                            let (mut io,plan,old,new)=release_model(n,keep);
                            let count=plan.len();
                            let mut workspace=vec![0; if batched{metadata_workspace_bytes(count).unwrap()}else{BLOCK}];
                            let mut scratch=[0;BLOCK];let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
                            io.step=0;io.fail=Some((step,cut));let result=release_tx(&mut j,&mut io,keep,&plan,&new,&mut workspace);
                            io.crash();let read=|p:u64| &io.durable[p as usize..p as usize+BLOCK];
                            let (ti,pi,bi)=if keep==0{(1,2,3)}else{(n+2,n+3,n+1)};
                            if read(plan[bi])!=&old[bi*BLOCK..(bi+1)*BLOCK]{
                                assert_eq!(read(plan[ti]),&new[ti*BLOCK..(ti+1)*BLOCK],"n={n} keep={keep} clear before mapping removed");
                                assert_eq!(read(plan[pi]),&new[pi*BLOCK..(pi+1)*BLOCK]);
                            }
                            if keep>0&&(read(plan[ti])!=&old[ti*BLOCK..(ti+1)*BLOCK]||read(plan[pi])!=&old[pi*BLOCK..(pi+1)*BLOCK]){
                                for i in 1..=keep{assert_eq!(read(plan[i]),&new[i*BLOCK..(i+1)*BLOCK]);}
                            }
                            for (i,p) in plan.iter().enumerate(){if io.forbidden_many.contains(p){assert_eq!(read(*p),&old[i*BLOCK..(i+1)*BLOCK]);}}
                            let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();let committed=j.header.committed();
                            if j.header.pending(){j.recover(&mut io,&plan,&mut scratch).unwrap();}
                            let mut got=vec![0u8;count*BLOCK];
                            for (i,p) in plan.iter().enumerate(){let v=*p as usize;got[i*BLOCK..(i+1)*BLOCK].copy_from_slice(&io.durable[v..v+BLOCK]);}
                            assert_eq!(&got[..BLOCK],&old[..BLOCK]);assert!(got[BLOCK..]==old[BLOCK..]||got[BLOCK..]==new[BLOCK..]);
                            if committed||result.is_ok(){assert_eq!(got[BLOCK..],new[BLOCK..]);}
                            assert!(!j.header.pending());
                        }
                    }
                }
            }
        }
    }

    #[test]
    fn repeated_release_undo_reserves_all_bits_and_restores_data_before_mapping() {
        for n in 2..=4{
            for keep in 0..n{
                let (mut io,plan,old,new)=release_model(n,keep);let mut scratch=[0;BLOCK];
                let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
                // Commit publication after all forward target barriers.
                let commit=2*plan.len()+if keep==0{11}else{keep+12};
                io.step=0;io.fail=Some((commit,Cut::Before));
                assert!(release_tx(&mut j,&mut io,keep,&plan,&new,&mut scratch).is_err());
                io.crash();let pending=io.durable.clone();let forbid=io.forbidden_many.clone();
                for cut in [Cut::Before,Cut::After,Cut::Torn]{
                    for step in 1..=18{
                        let mut io=Sim::new();io.live.clone_from(&pending);io.durable.clone_from(&pending);io.forbidden_many.clone_from(&forbid);
                        let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
                        assert!(j.header.pending()&&!j.header.committed());
                        io.step=0;io.fail=Some((step,cut));let _=j.recover(&mut io,&plan,&mut scratch);io.crash();
                        let read=|p:u64| &io.durable[p as usize..p as usize+BLOCK];
                        let (ti,pi,bi)=if keep==0{(1,2,3)}else{(n+2,n+3,n+1)};
                        if read(plan[ti])!=&new[ti*BLOCK..(ti+1)*BLOCK]||read(plan[pi])!=&new[pi*BLOCK..(pi+1)*BLOCK]{
                            assert_eq!(read(plan[bi]),&old[bi*BLOCK..(bi+1)*BLOCK],"reserve all bits before old map");
                            if keep>0 {for i in 1..=keep{assert_eq!(read(plan[i]),&old[i*BLOCK..(i+1)*BLOCK]);}}
                        }
                        let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
                        if j.header.pending(){j.recover(&mut io,&plan,&mut scratch).unwrap();}
                        assert!(!j.header.pending());
                        for (i,p) in plan.iter().enumerate(){let v=*p as usize;assert_eq!(&io.durable[v..v+BLOCK],&old[i*BLOCK..(i+1)*BLOCK]);}
                    }
                }
            }
        }
    }

    #[test]
    fn released_witness_change_replay_refusal_all_modes(){
        for n in 2..=4 {
            for keep in 0..n {
                let (mut io,plan,_old,new)=release_model(n,keep);let mut scratch=[0;BLOCK];
                let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
                let commit=2*plan.len()+if keep==0{11}else{keep+12};
                io.step=0;io.fail=Some((commit,Cut::Before));
                assert!(release_tx(&mut j,&mut io,keep,&plan,&new,&mut scratch).is_err());io.crash();
                let d=*io.forbidden_many.last().unwrap() as usize;io.live[d]^=0x40;io.durable.clone_from(&io.live);
                let before=io.durable.clone();let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
                assert_eq!(j.recover(&mut io,&plan,&mut scratch),Err(EUCLEAN));assert_eq!(before,io.durable);assert!(j.header.pending());
            }
        }
    }
    #[test]
    fn index_root_promote_cut_points() {
        let plan = [64 * 1024u64, 128 * 1024, 192 * 1024, 256 * 1024];
        for cut in [Cut::Before, Cut::After, Cut::Torn] {
            for step in 1..=32 {
                let mut io = seed();
                let mut old = vec![0; 4 * BLOCK];
                let mut new = old.clone();
                for (i, p) in plan.iter().enumerate() {
                    let v = *p as usize;
                    old[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
                    new[i * BLOCK..(i + 1) * BLOCK].fill(0xc0 + i as u8);
                }
                let mut scratch = [0; BLOCK];
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                io.step = 0;
                io.fail = Some((step, cut));
                let result = j.transact_namespace(
                    &mut io,
                    KIND_INDEX_ROOT_PROMOTE,
                    63,
                    7,
                    63,
                    7,
                    0,
                    0,
                    0,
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
                let mut got = vec![0; 4 * BLOCK];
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
    fn index_deep_split_cut_points() {
        let plan = [64 * 1024u64, 128 * 1024, 192 * 1024, 256 * 1024, 320 * 1024, 384 * 1024];
        for cut in [Cut::Before, Cut::After, Cut::Torn] {
            for step in 1..=40 {
                let mut io = seed();
                let mut old = vec![0; 6 * BLOCK];
                let mut new = old.clone();
                for (i, p) in plan.iter().enumerate() {
                    let v = *p as usize;
                    old[i * BLOCK..(i + 1) * BLOCK].copy_from_slice(&io.durable[v..v + BLOCK]);
                    new[i * BLOCK..(i + 1) * BLOCK].fill(0xc0 + i as u8);
                }
                let mut scratch = [0; BLOCK];
                let mut j = Journal::open(&mut io, desc(), false, &mut scratch).unwrap();
                io.step = 0;
                io.fail = Some((step, cut));
                let result = j.transact_namespace(
                    &mut io,
                    KIND_INDEX_DEEP_SPLIT,
                    63,
                    7,
                    63,
                    7,
                    0,
                    0,
                    0,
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
                let mut got = vec![0; 6 * BLOCK];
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
    fn unlink_many_model(n:usize)->(Sim,Vec<u64>,Vec<u8>,Vec<u8>){
        let candidates=[64*1024u64,128*1024,176*1024,192*1024,224*1024,240*1024,272*1024,288*1024,304*1024,320*1024,336*1024,352*1024,368*1024,384*1024,400*1024,416*1024];
        let count=n+5;let plan=candidates[..count].to_vec();
        let mut io=seed();let mut old=vec![0u8;count*BLOCK];let mut new=vec![0u8;count*BLOCK];
        for (i,p) in plan.iter().enumerate(){
            let v=*p as usize;
            if i>=5 {io.forbidden_many.push(*p);io.live[v..v+BLOCK].fill(0xc0+i as u8);}
            old[i*BLOCK..(i+1)*BLOCK].copy_from_slice(&io.live[v..v+BLOCK]);
            if i>=5 {new[i*BLOCK..(i+1)*BLOCK].copy_from_slice(&old[i*BLOCK..(i+1)*BLOCK]);}
            else {new[i*BLOCK..(i+1)*BLOCK].fill(0xa0+i as u8);}
        }
        io.durable.clone_from(&io.live);(io,plan,old,new)
    }

    #[test]
    fn nonresident_unlink_order_all_counts_serial_and_batched_cuts(){
        for n in 1..=11 {
            for batch in [false,true] {
                for cut in [Cut::Before,Cut::After,Cut::Torn] {
                    for step in 1..=60 {
                        let (mut io,plan,old,new)=unlink_many_model(n);
                        let count=plan.len();let mut work=vec![0;if batch{metadata_workspace_bytes(count).unwrap()}else{BLOCK}];
                        let mut scratch=[0;BLOCK];let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
                        io.step=0;io.fail=Some((step,cut));let result=j.transact_unlink_many(&mut io,63,7,70,2,&plan,&new,&mut work);
                        io.crash();let read=|p:u64| &io.durable[p as usize..p as usize+BLOCK];
                        // Even a torn later block is permitted only after
                        // the complete earlier metadata barrier is durable.
                        for i in 2..=4 {
                            if read(plan[i])!=&old[i*BLOCK..(i+1)*BLOCK] {
                                for prior in 1..i {assert_eq!(read(plan[prior]),&new[prior*BLOCK..(prior+1)*BLOCK],"prior metadata durable first {cut:?} {step}");}
                            }
                        }
                        let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();let committed=j.header.committed();
                        if j.header.pending(){j.recover(&mut io,&plan,&mut scratch).unwrap();}
                        let mut got=vec![0;count*BLOCK];for (i,p) in plan.iter().enumerate(){let v=*p as usize;got[i*BLOCK..(i+1)*BLOCK].copy_from_slice(&io.durable[v..v+BLOCK]);}
                        assert_eq!(got[..BLOCK],old[..BLOCK]);assert!(got[BLOCK..]==old[BLOCK..]||got[BLOCK..]==new[BLOCK..]);
                        if committed||result.is_ok(){assert_eq!(got[BLOCK..],new[BLOCK..]);}
                        assert!(!j.header.pending());
                    }
                }
            }
        }
    }

    #[test]
    fn nonresident_unlink_repeated_undo_reserves_mft_and_volume_before_mapping(){
        for n in 1..=11 {
            let (mut io,plan,old,new)=unlink_many_model(n);let mut scratch=[0;BLOCK];
            let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
            // Old/new payloads, flush, PREPARED and flush, dirty and
            // flush, four target writes each followed by their barrier.
            let commit=2*plan.len()+14;io.step=0;io.fail=Some((commit,Cut::Before));
            assert!(j.transact_unlink_many(&mut io,63,7,70,2,&plan,&new,&mut scratch).is_err());io.crash();
            let pending=io.durable.clone();let forbid=io.forbidden_many.clone();
            for cut in [Cut::Before,Cut::After,Cut::Torn] {
                for step in 1..=20 {
                    let mut io=Sim::new();io.live.clone_from(&pending);io.durable.clone_from(&pending);io.forbidden_many.clone_from(&forbid);
                    let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();assert!(j.header.pending()&&!j.header.committed());
                    io.step=0;io.fail=Some((step,cut));let _=j.recover(&mut io,&plan,&mut scratch);io.crash();
                    let read=|p:u64| &io.durable[p as usize..p as usize+BLOCK];
                    for i in 1..=3 {
                        if read(plan[i])!=&new[i*BLOCK..(i+1)*BLOCK] {
                            for prior in i+1..=4 {assert_eq!(read(plan[prior]),&old[prior*BLOCK..(prior+1)*BLOCK],"reserve old bits before old map {cut:?} {step}");}
                        }
                    }
                    let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
                    if j.header.pending(){j.recover(&mut io,&plan,&mut scratch).unwrap();}
                    assert!(!j.header.pending());for (i,p) in plan.iter().enumerate(){let v=*p as usize;assert_eq!(&io.durable[v..v+BLOCK],&old[i*BLOCK..(i+1)*BLOCK]);}
                }
            }
        }
    }

    #[test]
    fn nonresident_unlink_changed_witness_is_never_replayed(){
        for n in 1..=11 {
            let (mut io,plan,_old,new)=unlink_many_model(n);let mut scratch=[0;BLOCK];
            let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
            let commit=2*plan.len()+14;io.step=0;io.fail=Some((commit,Cut::Before));
            assert!(j.transact_unlink_many(&mut io,63,7,70,2,&plan,&new,&mut scratch).is_err());io.crash();
            let d=plan[n+4] as usize;io.live[d]^=0x40;io.durable.clone_from(&io.live);
            let before=io.durable.clone();let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
            assert_eq!(j.recover(&mut io,&plan,&mut scratch),Err(EUCLEAN));assert_eq!(before,io.durable);assert!(j.header.pending());
        }
    }

    #[test]
    fn indexed_nonresident_unlink_order_all_counts_serial_and_batched_cuts(){
        for n in 1..=11 {
            let kind=if n<=2{KIND_INDEX_NR_UNLINK}else{KIND_INDEX_NR_UNLINK_LARGE};
            for batch in [false,true] {
                for cut in [Cut::Before,Cut::After,Cut::Torn] {
                    for step in 1..=64 {
                        let (mut io,plan,old,new)=unlink_many_model(n);
                        let count=plan.len();let mut work=vec![0;if batch{metadata_workspace_bytes(count).unwrap()}else{BLOCK}];
                        let mut scratch=[0;BLOCK];let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
                        io.step=0;io.fail=Some((step,cut));let result=j.transact_namespace(&mut io,kind,63,7,70,2,0,0,0,&plan,&new,&mut work);
                        io.crash();let read=|p:u64| &io.durable[p as usize..p as usize+BLOCK];
                        // Even a torn later block is permitted only after
                        // the complete earlier metadata barrier is durable.
                        for i in 2..=4 {
                            if read(plan[i])!=&old[i*BLOCK..(i+1)*BLOCK] {
                                for prior in 1..i {assert_eq!(read(plan[prior]),&new[prior*BLOCK..(prior+1)*BLOCK],"prior metadata durable first {cut:?} {step}");}
                            }
                        }
                        let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();let committed=j.header.committed();
                        if j.header.pending(){j.recover(&mut io,&plan,&mut scratch).unwrap();}
                        let mut got=vec![0;count*BLOCK];for (i,p) in plan.iter().enumerate(){let v=*p as usize;got[i*BLOCK..(i+1)*BLOCK].copy_from_slice(&io.durable[v..v+BLOCK]);}
                        assert_eq!(got[..BLOCK],old[..BLOCK]);assert!(got[BLOCK..]==old[BLOCK..]||got[BLOCK..]==new[BLOCK..]);
                        if committed||result.is_ok(){assert_eq!(got[BLOCK..],new[BLOCK..]);}
                        assert!(!j.header.pending());
                    }
                }
            }
        }
    }

    #[test]
    fn indexed_nonresident_unlink_repeated_undo_reserves_mft_and_volume_before_mapping(){
        for n in 1..=11 {
            let kind=if n<=2{KIND_INDEX_NR_UNLINK}else{KIND_INDEX_NR_UNLINK_LARGE};
            let (mut io,plan,old,new)=unlink_many_model(n);let mut scratch=[0;BLOCK];
            let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
            // Old/new payloads, flush, PREPARED and flush, dirty and
            // flush, four target writes each followed by their barrier.
            let commit=2*plan.len()+14;io.step=0;io.fail=Some((commit,Cut::Before));
            assert!(j.transact_namespace(&mut io,kind,63,7,70,2,0,0,0,&plan,&new,&mut scratch).is_err());io.crash();
            let pending=io.durable.clone();let forbid=io.forbidden_many.clone();
            for cut in [Cut::Before,Cut::After,Cut::Torn] {
                for step in 1..=20 {
                    let mut io=Sim::new();io.live.clone_from(&pending);io.durable.clone_from(&pending);io.forbidden_many.clone_from(&forbid);
                    let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();assert!(j.header.pending()&&!j.header.committed());
                    io.step=0;io.fail=Some((step,cut));let _=j.recover(&mut io,&plan,&mut scratch);io.crash();
                    let read=|p:u64| &io.durable[p as usize..p as usize+BLOCK];
                    for i in 1..=3 {
                        if read(plan[i])!=&new[i*BLOCK..(i+1)*BLOCK] {
                            for prior in i+1..=4 {assert_eq!(read(plan[prior]),&old[prior*BLOCK..(prior+1)*BLOCK],"reserve old bits before old map {cut:?} {step}");}
                        }
                    }
                    let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
                    if j.header.pending(){j.recover(&mut io,&plan,&mut scratch).unwrap();}
                    assert!(!j.header.pending());for (i,p) in plan.iter().enumerate(){let v=*p as usize;assert_eq!(&io.durable[v..v+BLOCK],&old[i*BLOCK..(i+1)*BLOCK]);}
                }
            }
        }
    }

    #[test]
    fn indexed_nonresident_unlink_changed_witness_is_never_replayed(){
        for n in 1..=11 {
            let kind=if n<=2{KIND_INDEX_NR_UNLINK}else{KIND_INDEX_NR_UNLINK_LARGE};
            let (mut io,plan,_old,new)=unlink_many_model(n);let mut scratch=[0;BLOCK];
            let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
            let commit=2*plan.len()+14;io.step=0;io.fail=Some((commit,Cut::Before));
            assert!(j.transact_namespace(&mut io,kind,63,7,70,2,0,0,0,&plan,&new,&mut scratch).is_err());io.crash();
            let d=plan[n+4] as usize;io.live[d]^=0x40;io.durable.clone_from(&io.live);
            let before=io.durable.clone();let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
            assert_eq!(j.recover(&mut io,&plan,&mut scratch),Err(EUCLEAN));assert_eq!(before,io.durable);assert!(j.header.pending());
        }
    }

    fn bulk_model(n:usize)->(Sim,Vec<u64>,Vec<u8>,Vec<u8>){
        let count=n+4;let plan:Vec<u64>=(0..count).map(|i|64*1024+i as u64*8*1024).collect();
        let mut io=seed();let mut old=vec![0u8;count*BLOCK];let mut new=vec![0u8;count*BLOCK];
        for (i,p) in plan.iter().enumerate(){let v=*p as usize;io.live[v..v+BLOCK].fill(0x20+i as u8);old[i*BLOCK..(i+1)*BLOCK].copy_from_slice(&io.live[v..v+BLOCK]);new[i*BLOCK..(i+1)*BLOCK].fill(0xa0+i as u8);}
        io.durable.clone_from(&io.live);(io,plan,old,new)
    }
    fn bulk_tx(j:&mut Journal,io:&mut impl Io,n:usize,plan:&[u64],new:&[u8],work:&mut [u8])->Res<()>{
        let off=(n-1) as u64*BLOCK as u64;
        j.transact_namespace(io,KIND_GROW_BULK,63,7,70,2,off+15,off,15,plan,new,work)
    }
    #[test]
    fn bulk_5_8_12_serial_batched_all_cut_points_and_multi_bit_order(){
        for n in [5,8,12] {
            for batch in [false,true] {
                for cut in [Cut::Before,Cut::After,Cut::Torn] {
                    for step in 1..=80 {
                        let (mut io,plan,old,new)=bulk_model(n);let count=plan.len();let mut work=vec![0;if batch{metadata_workspace_bytes(count).unwrap()}else{BLOCK}];
                        let mut scratch=[0;BLOCK];let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();io.step=0;io.fail=Some((step,cut));let result=bulk_tx(&mut j,&mut io,n,&plan,&new,&mut work);io.crash();
                        let read=|p:u64| &io.durable[p as usize..p as usize+BLOCK];let bi=n+1;
                        if (bi..count).any(|i|read(plan[i])!=&old[i*BLOCK..(i+1)*BLOCK]){
                            for i in 1..=n{assert_eq!(read(plan[i]),&new[i*BLOCK..(i+1)*BLOCK],"all data initialized first {n} {cut:?} {step}");}
                        }
                        if (n+2..count).any(|i|read(plan[i])!=&old[i*BLOCK..(i+1)*BLOCK]){assert_eq!(read(plan[bi]),&new[bi*BLOCK..(bi+1)*BLOCK],"all new allocation bits durable first");}
                        let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();let committed=j.header.committed();if j.header.pending(){j.recover(&mut io,&plan,&mut scratch).unwrap();}
                        let mut got=vec![0;count*BLOCK];for (i,p) in plan.iter().enumerate(){let v=*p as usize;got[i*BLOCK..(i+1)*BLOCK].copy_from_slice(&io.durable[v..v+BLOCK]);}
                        assert_eq!(got[..BLOCK],old[..BLOCK]);assert!(got[BLOCK..]==old[BLOCK..]||got[BLOCK..]==new[BLOCK..]);if committed||result.is_ok(){assert_eq!(got[BLOCK..],new[BLOCK..]);}assert!(!j.header.pending());
                    }
                }
            }
        }
    }
    #[test]
    fn bulk_repeated_undo_never_release_still_mapped_new_suffix(){
        for n in [5,8,12] {
            let (mut io,plan,old,new)=bulk_model(n);let mut scratch=[0;BLOCK];let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
            io.step=0;io.fail=Some((2*plan.len()+n+12,Cut::Before));assert!(bulk_tx(&mut j,&mut io,n,&plan,&new,&mut scratch).is_err());io.crash();let pending=io.durable.clone();
            for cut in [Cut::Before,Cut::After,Cut::Torn] {
                for step in 1..=36 {
                    let mut io=Sim::new();io.live.clone_from(&pending);io.durable.clone_from(&pending);let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();assert!(j.header.pending()&&!j.header.committed());
                    io.step=0;io.fail=Some((step,cut));let _=j.recover(&mut io,&plan,&mut scratch);io.crash();let read=|p:u64| &io.durable[p as usize..p as usize+BLOCK];let bi=n+1;
                    if read(plan[bi])!=&new[bi*BLOCK..(bi+1)*BLOCK]{for i in bi+1..plan.len(){assert_eq!(read(plan[i]),&old[i*BLOCK..(i+1)*BLOCK],"old mapping before all released bits");}}
                    if (1..=n).any(|i|read(plan[i])!=&new[i*BLOCK..(i+1)*BLOCK]){assert_eq!(read(plan[bi]),&old[bi*BLOCK..(bi+1)*BLOCK],"old bits before former free bytes restored");}
                    let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();if j.header.pending(){j.recover(&mut io,&plan,&mut scratch).unwrap();}assert!(!j.header.pending());
                    for (i,p) in plan.iter().enumerate(){let v=*p as usize;assert_eq!(&io.durable[v..v+BLOCK],&old[i*BLOCK..(i+1)*BLOCK]);}
                }
            }
        }
    }
    #[test]
    fn bulk_header_rejects_larger_or_inconsistent_workspace_ranges(){
        let (mut io,plan,_old,new)=bulk_model(12);let mut scratch=[0;BLOCK];let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
        let before=io.durable.clone();
        assert_eq!(j.transact_namespace(&mut io,KIND_GROW_BULK,63,7,70,2,13*BLOCK as u64,0,0,&plan,&new,&mut scratch),Err(EUCLEAN));
        assert_eq!(j.transact_namespace(&mut io,KIND_GROW_BULK,63,7,70,2,11*BLOCK as u64,0,0,&plan,&new,&mut scratch),Err(EUCLEAN));
        assert_eq!(j.transact_namespace(&mut io,KIND_GROW_BULK,63,7,70,2,12*BLOCK as u64,0,1,&plan,&new,&mut scratch),Err(EUCLEAN));
        assert_eq!(before,io.durable);assert!(!j.header.pending());
    }

    fn large_life_model(n:usize,keep:usize)->(Sim,Vec<u64>,Vec<u8>,Vec<u8>){
        let (mut io,plan,old,mut new)=bulk_model(n);
        for (i,p) in plan.iter().enumerate(){if (i>keep&&i<=n)||(keep==n&&i==n+1){io.forbidden_many.push(*p);new[i*BLOCK..(i+1)*BLOCK].copy_from_slice(&old[i*BLOCK..(i+1)*BLOCK]);}}
        (io,plan,old,new)
    }
    fn large_life_tx(j:&mut Journal,io:&mut impl Io,keep:usize,plan:&[u64],new:&[u8],work:&mut [u8])->Res<()>{
        let size=if keep==0{0}else{(keep-1) as u64*BLOCK as u64+300};
        j.transact_namespace(io,if keep==0{KIND_BULK_FREE}else{KIND_BULK_RESIZE},63,7,70,2,size,0,0,plan,new,work)
    }
    #[test]
    fn large_life_zero_tail_and_retained_serial_batched_all_cut_points(){
        for n in [5,8,12] {
            for keep in [0,1,n/2,n] {
                for batch in [false,true] {
                    for cut in [Cut::Before,Cut::After,Cut::Torn] {
                        for step in 1..=76 {
                            let (mut io,plan,old,new)=large_life_model(n,keep);let count=plan.len();let mut work=vec![0;if batch{metadata_workspace_bytes(count).unwrap()}else{BLOCK}];let mut scratch=[0;BLOCK];
                            let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();io.step=0;io.fail=Some((step,cut));let result=large_life_tx(&mut j,&mut io,keep,&plan,&new,&mut work);io.crash();
                            let read=|p:u64| &io.durable[p as usize..p as usize+BLOCK];let bi=n+1;
                            if (n+2..count).any(|i|read(plan[i])!=&old[i*BLOCK..(i+1)*BLOCK]) {for i in 1..=keep{assert_eq!(read(plan[i]),&new[i*BLOCK..(i+1)*BLOCK],"retained data durable first n {n} keep {keep} {cut:?} {step}");}}
                            if read(plan[bi])!=&old[bi*BLOCK..(bi+1)*BLOCK]{assert!(keep<n);for i in n+2..count {assert_eq!(read(plan[i]),&new[i*BLOCK..(i+1)*BLOCK],"remove released mapping before bitmap");}}
                            let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();let committed=j.header.committed();if j.header.pending(){j.recover(&mut io,&plan,&mut scratch).unwrap();}
                            let mut got=vec![0;count*BLOCK];for (i,p) in plan.iter().enumerate(){let v=*p as usize;got[i*BLOCK..(i+1)*BLOCK].copy_from_slice(&io.durable[v..v+BLOCK]);}
                            assert_eq!(got[..BLOCK],old[..BLOCK]);assert!(got[BLOCK..]==old[BLOCK..]||got[BLOCK..]==new[BLOCK..]);if committed||result.is_ok(){assert_eq!(got[BLOCK..],new[BLOCK..]);}assert!(!j.header.pending());
                        }
                    }
                }
            }
        }
    }
    #[test]
    fn large_life_repeated_undo_reserves_released_bits_and_restores_data_before_map(){
        for n in [5,8,12] {
            for keep in [0,1,n/2,n] {
                let (mut io,plan,old,new)=large_life_model(n,keep);let mut scratch=[0;BLOCK];let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
                let commit=2*plan.len()+keep+if keep<n{12}else{11};io.step=0;io.fail=Some((commit,Cut::Before));assert!(large_life_tx(&mut j,&mut io,keep,&plan,&new,&mut scratch).is_err());io.crash();let pending=io.durable.clone();let forbid=io.forbidden_many.clone();
                for cut in [Cut::Before,Cut::After,Cut::Torn] {
                    for step in 1..=34 {
                        let mut io=Sim::new();io.live.clone_from(&pending);io.durable.clone_from(&pending);io.forbidden_many.clone_from(&forbid);
                        let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();assert!(j.header.pending()&&!j.header.committed());
                        io.step=0;io.fail=Some((step,cut));let _=j.recover(&mut io,&plan,&mut scratch);io.crash();let read=|p:u64| &io.durable[p as usize..p as usize+BLOCK];let bi=n+1;
                        if (n+2..plan.len()).any(|i|read(plan[i])!=&new[i*BLOCK..(i+1)*BLOCK]) {assert_eq!(read(plan[bi]),&old[bi*BLOCK..(bi+1)*BLOCK],"reserve old bitmap before old map");for i in 1..=keep{assert_eq!(read(plan[i]),&old[i*BLOCK..(i+1)*BLOCK],"restore old retained bytes before old map");}}
                        if (1..=keep).any(|i|read(plan[i])!=&new[i*BLOCK..(i+1)*BLOCK]){assert_eq!(read(plan[bi]),&old[bi*BLOCK..(bi+1)*BLOCK]);}
                        let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();if j.header.pending(){j.recover(&mut io,&plan,&mut scratch).unwrap();}assert!(!j.header.pending());
                        for (i,p) in plan.iter().enumerate(){let v=*p as usize;assert_eq!(&io.durable[v..v+BLOCK],&old[i*BLOCK..(i+1)*BLOCK]);}
                    }
                }
            }
        }
    }
    #[test]
    fn large_life_refuses_changed_released_data_or_same_count_bitmap_witness(){
        for n in [5,8,12] {
            for keep in [0,1,n/2,n] {
                let (mut io,plan,_old,new)=large_life_model(n,keep);let mut scratch=[0;BLOCK];let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
                let commit=2*plan.len()+keep+if keep<n{12}else{11};io.step=0;io.fail=Some((commit,Cut::Before));assert!(large_life_tx(&mut j,&mut io,keep,&plan,&new,&mut scratch).is_err());io.crash();
                let witness=*io.forbidden_many.last().unwrap() as usize;io.live[witness]^=0x40;io.durable.clone_from(&io.live);let before=io.durable.clone();let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
                assert_eq!(j.recover(&mut io,&plan,&mut scratch),Err(EUCLEAN));assert_eq!(before,io.durable);assert!(j.header.pending());
            }
        }
    }

    fn promo_tx(j:&mut Journal,io:&mut impl Io,kind:u32,n:usize,plan:&[u64],new:&[u8],work:&mut [u8])->Res<()>{
        let off=(n-1) as u64*BLOCK as u64;
        j.transact_namespace(io,kind,63,7,70,2,off+15,off,15,plan,new,work)
    }
    #[test]
    fn promotion_and_large_extension_serial_batched_all_cut_points(){
        for (kind,n) in [(KIND_PROMOTE_BULK,2),(KIND_PROMOTE_BULK,5),(KIND_PROMOTE_BULK,12),(KIND_EXTEND_BULK,6),(KIND_EXTEND_BULK,8),(KIND_EXTEND_BULK,12)] {
            for batch in [false,true] {
                for cut in [Cut::Before,Cut::After,Cut::Torn] {
                    for step in 1..=76 {
                        let (mut io,plan,old,new)=bulk_model(n);let count=plan.len();let mut work=vec![0;if batch{metadata_workspace_bytes(count).unwrap()}else{BLOCK}];let mut scratch=[0;BLOCK];
                        let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();io.step=0;io.fail=Some((step,cut));let result=promo_tx(&mut j,&mut io,kind,n,&plan,&new,&mut work);io.crash();
                        let read=|p:u64| &io.durable[p as usize..p as usize+BLOCK];let bi=n+1;
                        if (bi..count).any(|i|read(plan[i])!=&old[i*BLOCK..(i+1)*BLOCK]) {for i in 1..=n{assert_eq!(read(plan[i]),&new[i*BLOCK..(i+1)*BLOCK],"all data initialized before bitmap/FILE");}}
                        if (n+2..count).any(|i|read(plan[i])!=&old[i*BLOCK..(i+1)*BLOCK]) {assert_eq!(read(plan[bi]),&new[bi*BLOCK..(bi+1)*BLOCK],"all reservation bits before FILE");}
                        let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();let committed=j.header.committed();if j.header.pending(){j.recover(&mut io,&plan,&mut scratch).unwrap();}
                        let mut got=vec![0;count*BLOCK];for (i,p) in plan.iter().enumerate(){let v=*p as usize;got[i*BLOCK..(i+1)*BLOCK].copy_from_slice(&io.durable[v..v+BLOCK]);}
                        assert_eq!(got[..BLOCK],old[..BLOCK]);assert!(got[BLOCK..]==old[BLOCK..]||got[BLOCK..]==new[BLOCK..]);if committed||result.is_ok(){assert_eq!(got[BLOCK..],new[BLOCK..]);}assert!(!j.header.pending());
                    }
                }
            }
        }
    }
    #[test]
    fn promotion_and_extension_repeated_undo_old_record_before_releasing_bits(){
        for (kind,n) in [(KIND_PROMOTE_BULK,2),(KIND_PROMOTE_BULK,12),(KIND_EXTEND_BULK,6),(KIND_EXTEND_BULK,12)] {
            let (mut io,plan,old,new)=bulk_model(n);let mut scratch=[0;BLOCK];let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
            io.step=0;io.fail=Some((2*plan.len()+n+12,Cut::Before));assert!(promo_tx(&mut j,&mut io,kind,n,&plan,&new,&mut scratch).is_err());io.crash();let pending=io.durable.clone();
            for cut in [Cut::Before,Cut::After,Cut::Torn] {
                for step in 1..=36 {
                    let mut io=Sim::new();io.live.clone_from(&pending);io.durable.clone_from(&pending);let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();assert!(j.header.pending()&&!j.header.committed());
                    io.step=0;io.fail=Some((step,cut));let _=j.recover(&mut io,&plan,&mut scratch);io.crash();let read=|p:u64| &io.durable[p as usize..p as usize+BLOCK];let bi=n+1;
                    if read(plan[bi])!=&new[bi*BLOCK..(bi+1)*BLOCK]{for i in bi+1..plan.len(){assert_eq!(read(plan[i]),&old[i*BLOCK..(i+1)*BLOCK],"restore old FILE/parent before freeing native allocation bits");}}
                    if (1..=n).any(|i|read(plan[i])!=&new[i*BLOCK..(i+1)*BLOCK]){assert_eq!(read(plan[bi]),&old[bi*BLOCK..(bi+1)*BLOCK],"old bitmap before restoring formerly free data");}
                    let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();if j.header.pending(){j.recover(&mut io,&plan,&mut scratch).unwrap();}assert!(!j.header.pending());
                    for (i,p) in plan.iter().enumerate(){let v=*p as usize;assert_eq!(&io.durable[v..v+BLOCK],&old[i*BLOCK..(i+1)*BLOCK]);}
                }
            }
        }
    }
    #[test]
    fn promotion_and_extension_header_minimum_kind_geometry(){
        let (mut io,plan,_old,new)=bulk_model(5);let mut scratch=[0;BLOCK];let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();let before=io.durable.clone();
        assert_eq!(promo_tx(&mut j,&mut io,KIND_EXTEND_BULK,5,&plan,&new,&mut scratch),Err(EINVAL));
        assert_eq!(before,io.durable);assert!(!j.header.pending());
        let (mut io,plan,_old,new)=bulk_model(1);let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();let before=io.durable.clone();
        assert_eq!(promo_tx(&mut j,&mut io,KIND_PROMOTE_BULK,1,&plan,&new,&mut scratch),Err(EINVAL));assert_eq!(before,io.durable);assert!(!j.header.pending());
    }

    #[test]
    fn ordered_alloc_phase_batches_arbitrary_completion_and_torn_sectors() {
        struct Batch<'a> {
            io: Sim,
            plan: &'a [u64],
            new: &'a [u8],
            groups: &'a [(usize,usize)],
            calls: usize,
            fail: Option<(usize,usize,bool)>,
        }
        impl Io for Batch<'_> {
            fn read(&mut self, off:u64,buf:&mut[u8])->Res<()>{self.io.read(off,buf)}
            fn write(&mut self,off:u64,buf:&[u8])->Res<()>{self.io.write(off,buf)}
            fn flush(&mut self)->Res<()>{self.io.flush()}
            fn write_blocks(&mut self,plan:&[u64],buf:&[u8])->Res<()> {
                let (lo,hi)=self.groups[self.calls];
                assert_eq!(plan,&self.plan[lo..hi]);
                assert_eq!(buf,&self.new[lo*BLOCK..hi*BLOCK]);
                let dirty=self.plan[0] as usize;
                assert_eq!(&self.io.durable[dirty..dirty+BLOCK],&self.new[..BLOCK],"dirty before any batch");
                for &(a,b) in &self.groups[..self.calls] {
                    for i in a..b {
                        let p=self.plan[i] as usize;
                        assert_eq!(&self.io.durable[p..p+BLOCK],&self.new[i*BLOCK..(i+1)*BLOCK],"previous phase durable");
                    }
                }
                let current=self.calls;self.calls+=1;
                if let Some((phase,mask,torn))=self.fail {
                    if current==phase {
                        // Later blocks can complete while earlier ones fail.
                        // Persist selected full blocks or alternating sectors.
                        for i in (0..plan.len()).rev() {
                            let off=plan[i];
                            assert!(!self.io.forbidden_many.contains(&off));
                            if mask & (1<<i)==0 {continue;}
                            let p=off as usize;
                            for sec in 0..8 {
                                if torn && sec%2==1 {continue;}
                                let at=sec*512;
                                self.io.live[p+at..p+at+512].copy_from_slice(&buf[i*BLOCK+at..i*BLOCK+at+512]);
                                self.io.durable[p+at..p+at+512].copy_from_slice(&buf[i*BLOCK+at..i*BLOCK+at+512]);
                            }
                        }
                        return Err(EIO);
                    }
                }
                // Reverse completion order exercises independence inside phase.
                for (i,p) in plan.iter().enumerate().rev(){self.io.write(*p,&buf[i*BLOCK..(i+1)*BLOCK])?;}
                Ok(())
            }
        }
        for (kind,n,keep) in [(KIND_GROW_BULK,5,0),(KIND_GROW_BULK,12,0),(KIND_PROMOTE_BULK,2,0),
            (KIND_PROMOTE_BULK,12,0),(KIND_EXTEND_BULK,6,0),(KIND_EXTEND_BULK,12,0),
            (KIND_BULK_RESIZE,5,5),(KIND_BULK_RESIZE,12,12),(KIND_BULK_RESIZE,12,6),(KIND_BULK_FREE,12,0)] {
            let lifecycle=matches!(kind,KIND_BULK_RESIZE|KIND_BULK_FREE);
            let groups:Vec<(usize,usize)>=if lifecycle {
                let mut g=vec![];if keep>0{g.push((1,keep+1));}g.push((n+2,n+4));if keep<n{g.push((n+1,n+2));}g
            }else{vec![(1,n+1),(n+1,n+2),(n+2,n+4)]};
            let mut cases=vec![None];
            for (i,&(lo,hi)) in groups.iter().enumerate(){
                let bits=hi-lo;let all=(1usize<<bits)-1;
                let masks:Vec<usize>=if bits<=6{(0..=all).collect()}else{vec![0,1,2,all-1,all/3,all^(all/3),all>>1,all]};
                for m in masks{for torn in [false,true]{cases.push(Some((i,m,torn)));}}
            }
            for fault in cases {
                let (io,plan,old,new)=if lifecycle{large_life_model(n,keep)}else{bulk_model(n)};
                let mut io=Batch{io,plan:&plan,new:&new,groups:&groups,calls:0,fail:fault};
                let mut scratch=[0;BLOCK];let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
                let mut work=vec![0;metadata_workspace_bytes(plan.len()).unwrap()];
                let result=if lifecycle{large_life_tx(&mut j,&mut io,keep,&plan,&new,&mut work)}else{promo_tx(&mut j,&mut io,kind,n,&plan,&new,&mut work)};
                assert_eq!(result,if fault.is_some(){Err(EIO)}else{Ok(())});
                assert_eq!(io.calls,fault.map(|(i,_,_)|i+1).unwrap_or(groups.len()));
                io.io.crash();let mut j=Journal::open(&mut io.io,desc(),false,&mut scratch).unwrap();
                assert_eq!(j.header.pending(),fault.is_some());
                if j.header.pending(){assert!(!j.header.committed());j.recover(&mut io.io,&plan,&mut scratch).unwrap();}
                assert!(!j.header.pending());
                for (i,&p) in plan.iter().enumerate(){let off=p as usize;let expected=if i==0||fault.is_some(){&old}else{&new};assert_eq!(&io.io.durable[off..off+BLOCK],&expected[i*BLOCK..(i+1)*BLOCK]);}
            }
        }
    }


    #[test]
    fn indexed_large_kind_respects_distinct_count_boundaries() {
        let mut scratch=[0;BLOCK];
        for (n,kind) in [(2,KIND_INDEX_NR_UNLINK_LARGE),(3,KIND_INDEX_NR_UNLINK),(11,KIND_INDEX_NR_UNLINK)] {
            let (mut io,plan,_old,new)=unlink_many_model(n);let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
            let image=io.durable.clone();assert_eq!(j.transact_namespace(&mut io,kind,63,7,70,2,0,0,0,&plan,&new,&mut scratch),Err(EINVAL));assert_eq!(io.durable,image);
        }
        let (mut io,plan,_old,new)=unlink_many_model(11);let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
        io.step=0;io.fail=Some((2*plan.len()+14,Cut::Before));assert!(j.transact_namespace(&mut io,KIND_INDEX_NR_UNLINK_LARGE,63,7,70,2,0,0,0,&plan,&new,&mut scratch).is_err());io.crash();
        let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();assert_eq!(j.header.kind,KIND_INDEX_NR_UNLINK_LARGE);assert!(j.header.pending());
        let mut h=j.header;h.kind=KIND_INDEX_NR_UNLINK;assert_eq!(h.validate(&j.desc),Err(EUCLEAN));
        h=j.header;h.write_length=1;assert_eq!(h.validate(&j.desc),Err(EUCLEAN));
        j.recover(&mut io,&plan,&mut scratch).unwrap();let before=io.durable.clone();
        assert_eq!(j.transact_namespace(&mut io,KIND_INDEX_NR_UNLINK_LARGE,63,7,70,2,0,0,0,&[0;17],&vec![0;17*BLOCK],&mut scratch),Err(EINVAL));assert_eq!(before,io.durable);
    }

    #[test]
    fn large_nonresident_unlink_kind_preserves_legacy_boundaries(){
        for (n,kind) in [(3,KIND_NR_UNLINK_LARGE),(4,KIND_NR_UNLINK),(11,KIND_NR_UNLINK)] {
            let (mut io,plan,_old,new)=unlink_many_model(n);let before=io.durable.clone();let mut scratch=[0;BLOCK];
            let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
            assert_eq!(j.transact_namespace(&mut io,kind,63,7,70,2,0,0,0,&plan,&new,&mut scratch),Err(EINVAL));
            assert_eq!(io.durable,before);assert!(!j.header.pending());
        }
        let (mut io,plan,_old,new)=unlink_many_model(11);let mut scratch=[0;BLOCK];let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();
        io.step=0;io.fail=Some((2*plan.len()+14,Cut::Before));assert!(j.transact_unlink_many(&mut io,63,7,70,2,&plan,&new,&mut scratch).is_err());io.crash();
        let mut j=Journal::open(&mut io,desc(),false,&mut scratch).unwrap();assert_eq!(j.header.kind,KIND_NR_UNLINK_LARGE);assert!(j.header.pending()&&!j.header.committed());
        let mut forged=j.header;forged.kind=KIND_NR_UNLINK;assert_eq!(forged.validate(&desc()),Err(EUCLEAN));
        j.recover(&mut io,&plan,&mut scratch).unwrap();assert!(!j.header.pending());
        let before=io.durable.clone();assert_eq!(j.transact_namespace(&mut io,KIND_NR_UNLINK_LARGE,63,7,70,2,0,0,0,&[0;17],&vec![0;17*BLOCK],&mut scratch),Err(EINVAL));assert_eq!(before,io.durable);
    }
}

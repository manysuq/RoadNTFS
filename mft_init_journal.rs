// SPDX-License-Identifier: GPL-2.0-only
//! Special mount-only MFT spare initialization journal protocol. Unlike
//! other metadata transactions, primary MFT0 and dirty record3 occupy the
//! same physical block, so the clean primary itself changes on success.
use super::*;

const COUNT: usize = 3;
const OLD_DIRTY_SLOT: usize = 8;
const NEW_DIRTY_SLOT: usize = 9;

#[derive(Clone, Copy)]
pub(crate) struct MftInitImages<'a> {
    pub old: &'a [u8],       // primary clean, spare, mirror clean
    pub new: &'a [u8],       // primary clean, spare, mirror clean
    pub old_dirty: &'a [u8], // old primary count + dirty record3
    pub new_dirty: &'a [u8], // new primary count + dirty record3
}
impl<'a> MftInitImages<'a> {
    fn block(raw: &'a [u8], index: usize) -> Res<&'a [u8]> {
        bytes(raw, index.checked_mul(BLOCK).ok_or(OVERFLOW)?, BLOCK)
    }
    fn check(&self) -> Res<()> {
        if self.old.len() != COUNT * BLOCK
            || self.new.len() != COUNT * BLOCK
            || self.old_dirty.len() != BLOCK
            || self.new_dirty.len() != BLOCK
        {
            return Err(EINVAL);
        }
        let old = Self::block(self.old, 0)?;
        let new = Self::block(self.new, 0)?;
        if old != Self::block(self.old, 2)?
            || new != Self::block(self.new, 2)?
            || old == new
            || old == self.old_dirty
            || old == self.new_dirty
            || new == self.old_dirty
            || new == self.new_dirty
            || self.old_dirty == self.new_dirty
        {
            return Err(EUCLEAN);
        }
        Ok(())
    }
}
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Primary {
    OldClean,
    OldDirty,
    NewDirty,
    NewClean,
    Torn,
}
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
enum Mirror {
    Old,
    New,
    Torn,
}
#[derive(Clone, Copy, Debug)]
pub(crate) struct MftInitHistory {
    primary: Primary,
    mirror: Mirror,
}
impl MftInitHistory {
    pub(crate) fn mirror_exact(&self) -> bool {
        self.mirror != Mirror::Torn
    }
    pub(crate) fn mirror_records(&self, old: u64, new: u64) -> Option<u64> {
        match self.mirror {
            Mirror::Old => Some(old),
            Mirror::New => Some(new),
            Mirror::Torn => None,
        }
    }
}

impl Journal {
    pub(crate) fn read_mft_dirty(
        &self,
        io: &mut impl Io,
        new: bool,
        scratch: &mut [u8],
    ) -> Res<()> {
        if !self.header.pending() || self.header.kind != KIND_MFT_INIT || scratch.len() != BLOCK {
            return Err(EINVAL);
        }
        let (slot, crc) = if new {
            (NEW_DIRTY_SLOT, self.header.write_offset)
        } else {
            (OLD_DIRTY_SLOT, self.header.argument)
        };
        io.read(self.desc.block(slot)?, scratch)?;
        if u64::from(crc32c(scratch)) != crc {
            return Err(EUCLEAN);
        }
        Ok(())
    }
    /// A valid recovery history always retains an exact primary or mirror
    /// bootstrap image. COMMITTED proves both the spare and mirror new;
    /// never guess or undo a malformed committed target. PREPARED undo may
    /// have restored the old mirror before the spare, so old dirty primary
    /// permits either mirror and either/torn spare until clean is published.
    pub(crate) fn validate_mft_history(
        &self,
        io: &mut impl Io,
        plan: &[u64; COUNT],
        images: MftInitImages<'_>,
        scratch: &mut [u8],
    ) -> Res<MftInitHistory> {
        if self.header.kind != KIND_MFT_INIT || scratch.len() != BLOCK {
            return Err(EINVAL);
        }
        self.compare_plan(plan)?;
        images.check()?;
        io.read(plan[0], scratch)?;
        let primary = if scratch == MftInitImages::block(images.old, 0)? {
            Primary::OldClean
        } else if scratch == images.old_dirty {
            Primary::OldDirty
        } else if scratch == images.new_dirty {
            Primary::NewDirty
        } else if scratch == MftInitImages::block(images.new, 0)? {
            Primary::NewClean
        } else {
            Primary::Torn
        };
        io.read(plan[1], scratch)?;
        let spare_old = scratch == MftInitImages::block(images.old, 1)?;
        let spare_new = scratch == MftInitImages::block(images.new, 1)?;
        io.read(plan[2], scratch)?;
        let mirror = if scratch == MftInitImages::block(images.old, 2)? {
            Mirror::Old
        } else if scratch == MftInitImages::block(images.new, 2)? {
            Mirror::New
        } else {
            Mirror::Torn
        };
        if primary == Primary::Torn && mirror == Mirror::Torn {
            return Err(EUCLEAN);
        }
        if self.header.committed() {
            // No writer after COMMITTED changes spare/mirror. Recovery only
            // finishes the clean primary; old count cannot become visible.
            if !spare_new
                || mirror != Mirror::New
                || !matches!(
                    primary,
                    Primary::NewDirty | Primary::NewClean | Primary::Torn
                )
            {
                return Err(EUCLEAN);
            }
        } else {
            if primary == Primary::NewClean
                || (primary == Primary::OldClean && (!spare_old || mirror != Mirror::Old))
                || (primary == Primary::NewDirty && (!spare_new || mirror != Mirror::New))
                || (mirror == Mirror::New && !spare_new)
            {
                return Err(EUCLEAN);
            }
        }
        Ok(MftInitHistory { primary, mirror })
    }

    pub(crate) fn transact_mft_init(
        &mut self,
        io: &mut impl Io,
        seq: u16,
        old_count: u64,
        delta: u64,
        plan: &[u64; COUNT],
        images: MftInitImages<'_>,
        scratch: &mut [u8],
    ) -> Res<()> {
        if self.header.pending() || scratch.len() != BLOCK {
            return Err(EUCLEAN);
        }
        images.check()?;
        let generation = self.header.generation.checked_add(1).ok_or(OVERFLOW)?;
        generation.checked_add(2).ok_or(OVERFLOW)?;
        let mut h = Header {
            generation,
            state: PREPARED,
            kind: KIND_MFT_INIT,
            target_number: 0,
            target_sequence: seq,
            offset: old_count,
            length: delta,
            argument: u64::from(crc32c(images.old_dirty)),
            write_offset: u64::from(crc32c(images.new_dirty)),
            write_length: 0,
            count: COUNT,
            items: [EMPTY_ITEM; MAX_BLOCKS],
        };
        for (i, p) in plan.iter().enumerate() {
            *h.items.get_mut(i).ok_or(EIO)? = Item {
                target: *p,
                checksum: crc32c(MftInitImages::block(images.old, i)?),
                new_checksum: crc32c(MftInitImages::block(images.new, i)?),
            };
        }
        h.validate(&self.desc)?;
        self.desc.block(NEW_DIRTY_SLOT)?;
        // Re-read every target before the first log write. Mutation occurs
        // only at mount, but this also rejects a changed backing image.
        for (i, p) in plan.iter().enumerate() {
            io.read(*p, scratch)?;
            if scratch != MftInitImages::block(images.old, i)? {
                return Err(EUCLEAN);
            }
        }
        // [2..5]=old, [5..8]=new, [8,9]=exact intermediate dirty pages.
        io.write_run(self.desc.block(2)?, images.old)?;
        io.write_run(self.desc.block(5)?, images.new)?;
        io.write(self.desc.block(OLD_DIRTY_SLOT)?, images.old_dirty)?;
        io.write(self.desc.block(NEW_DIRTY_SLOT)?, images.new_dirty)?;
        io.flush()?;
        self.publish(io, h, scratch)?;
        // Preserve old count until dirty marker, new FILE slots and mirror
        // have individually reached stable storage. The valid mirror is
        // then the bootstrap fallback if the primary publication tears.
        io.write(plan[0], images.old_dirty)?;
        io.flush()?;
        io.write(plan[1], MftInitImages::block(images.new, 1)?)?;
        io.flush()?;
        io.write(plan[2], MftInitImages::block(images.new, 2)?)?;
        io.flush()?;
        io.write(plan[0], images.new_dirty)?;
        io.flush()?;
        let mut committed = h;
        committed.generation = committed.generation.checked_add(1).ok_or(OVERFLOW)?;
        committed.state = COMMITTED;
        self.publish(io, committed, scratch)?;
        io.write(plan[0], MftInitImages::block(images.new, 0)?)?;
        io.flush()?;
        self.clear(io, scratch)
    }
    pub(crate) fn recover_mft_init(
        &mut self,
        io: &mut impl Io,
        plan: &[u64; COUNT],
        images: MftInitImages<'_>,
        scratch: &mut [u8],
    ) -> Res<()> {
        images.check()?;
        if self.header.kind != KIND_MFT_INIT || scratch.len() != BLOCK {
            return Err(EINVAL);
        }
        self.compare_plan(plan)?;
        // Compare all logged immutable images again before a replay write;
        // parser caller separately reconstructs/validates exact NTFS layout
        // and original global ownership before invoking this routine.
        for i in 0..COUNT {
            self.read_old(io, i, scratch)?;
            if scratch != MftInitImages::block(images.old, i)? {
                return Err(EUCLEAN);
            }
            self.read_new(io, i, scratch)?;
            if scratch != MftInitImages::block(images.new, i)? {
                return Err(EUCLEAN);
            }
        }
        self.read_mft_dirty(io, false, scratch)?;
        if scratch != images.old_dirty {
            return Err(EUCLEAN);
        }
        self.read_mft_dirty(io, true, scratch)?;
        if scratch != images.new_dirty {
            return Err(EUCLEAN);
        }
        let history = self.validate_mft_history(io, plan, images, scratch)?;
        if self.header.committed() {
            // Spare and new clean mirror are already exact, and primary
            // was new-dirty before COMMITTED. No intermediate old count.
            io.write(plan[0], MftInitImages::block(images.new, 0)?)?;
            io.flush()?;
        } else {
            // If forward or earlier undo tore the mirror, the exact primary
            // is the only bootstrap witness. Repair mirror first so a tear
            // during the next primary write never destroys both witnesses.
            if !history.mirror_exact() {
                if history.primary == Primary::Torn {
                    return Err(EUCLEAN);
                }
                io.write(plan[2], MftInitImages::block(images.old, 2)?)?;
                io.flush()?;
            }
            // The old count and dirty marker must be durable before undoing
            // mirror and restoring bytes outside the initialized MFT range.
            io.write(plan[0], images.old_dirty)?;
            io.flush()?;
            io.write(plan[2], MftInitImages::block(images.old, 2)?)?;
            io.flush()?;
            io.write(plan[1], MftInitImages::block(images.old, 1)?)?;
            io.flush()?;
            io.write(plan[0], MftInitImages::block(images.old, 0)?)?;
            io.flush()?;
        }
        self.clear(io, scratch)
    }
}

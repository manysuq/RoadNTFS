// SPDX-License-Identifier: GPL-2.0-only
//! Special mount-only MFT spare initialization journal protocol. Unlike
//! other metadata transactions, primary MFT0 and dirty record3 occupy the
//! same physical block, so the clean primary itself changes on success.
use super::*;

fn kind(count: usize) -> Res<u32> {
    match count { 3=>Ok(KIND_MFT_INIT),4=>Ok(KIND_MFT_ALLOCATE),_=>Err(EINVAL) }
}
fn dirty_slot(count: usize, new: bool) -> Res<usize> {
    let _=kind(count)?;
    count.checked_mul(2).and_then(|n|n.checked_add(2+usize::from(new))).ok_or(OVERFLOW)
}

#[derive(Clone, Copy)]
pub(crate) struct MftInitImages<'a> {
    pub old: &'a [u8],       // primary clean, spare, mirror clean, optional volume bitmap
    pub new: &'a [u8],       // primary clean, spare, mirror clean, optional volume bitmap
    pub old_dirty: &'a [u8], // old primary count + dirty record3
    pub new_dirty: &'a [u8], // new primary count + dirty record3
}
impl<'a> MftInitImages<'a> {
    fn block(raw: &'a [u8], index: usize) -> Res<&'a [u8]> {
        bytes(raw, index.checked_mul(BLOCK).ok_or(OVERFLOW)?, BLOCK)
    }
    fn check(&self, count: usize) -> Res<()> {
        let _=kind(count)?;
        if self.old.len() != count * BLOCK
            || self.new.len() != count * BLOCK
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
        if count==4 {
            let old=Self::block(self.old,3)?;
            let new=Self::block(self.new,3)?;
            let mut changed=false;
            for (&before,&after) in old.iter().zip(new.iter()) {
                if before!=after {
                    if changed || before&after!=before || (before^after).count_ones()!=1 {return Err(EUCLEAN);}
                    changed=true;
                }
            }
            if !changed{return Err(EUCLEAN);}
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
        if !self.header.pending() || self.header.kind != kind(self.header.count)? || scratch.len() != BLOCK {
            return Err(EINVAL);
        }
        let (slot, crc) = if new {
            (dirty_slot(self.header.count,true)?, self.header.write_offset)
        } else {
            (dirty_slot(self.header.count,false)?, self.header.argument)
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
    pub(crate) fn validate_mft_history<const N:usize>(
        &self,
        io: &mut impl Io,
        plan: &[u64; N],
        images: MftInitImages<'_>,
        scratch: &mut [u8],
    ) -> Res<MftInitHistory> {
        if self.header.kind != kind(N)? || scratch.len() != BLOCK {
            return Err(EINVAL);
        }
        self.compare_plan(plan)?;
        images.check(N)?;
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
        let (bitmap_old, bitmap_new)=if N==4 {
            io.read(*plan.get(3).ok_or(EINVAL)?,scratch)?;
            (scratch==MftInitImages::block(images.old,3)?,scratch==MftInitImages::block(images.new,3)?)
        } else {(true,true)};
        // Kind53 bitmap old/new differ by exactly one bit. Every sector-
        // subset tear therefore yields one complete legal image. Unrelated
        // bitmap damage is NOT a recoverable tear; never overwrite existing
        // allocation bits from a forged/stale log in that circumstance.
        if !bitmap_old && !bitmap_new {return Err(EUCLEAN);}
        if primary == Primary::Torn && mirror == Mirror::Torn {
            return Err(EUCLEAN);
        }
        if self.header.committed() {
            // No writer after COMMITTED changes spare/mirror. Recovery only
            // finishes the clean primary; old count cannot become visible.
            if !spare_new || !bitmap_new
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
                || (primary == Primary::OldClean && (!spare_old || !bitmap_old || mirror != Mirror::Old))
                || (primary == Primary::NewDirty && (!spare_new || !bitmap_new || mirror != Mirror::New))
                || (mirror == Mirror::New && (!spare_new || !bitmap_new))
            {
                return Err(EUCLEAN);
            }
        }
        Ok(MftInitHistory { primary, mirror })
    }

    pub(crate) fn transact_mft_init<const N:usize>(
        &mut self,
        io: &mut impl Io,
        seq: u16,
        old_count: u64,
        delta: u64,
        plan: &[u64; N],
        images: MftInitImages<'_>,
        scratch: &mut [u8],
    ) -> Res<()> {
        if self.header.pending() || scratch.len() != BLOCK {
            return Err(EUCLEAN);
        }
        images.check(N)?;
        let generation = self.header.generation.checked_add(1).ok_or(OVERFLOW)?;
        generation.checked_add(2).ok_or(OVERFLOW)?;
        let mut h = Header {
            generation,
            state: PREPARED,
            kind: kind(N)?,
            target_number: 0,
            target_sequence: seq,
            offset: old_count,
            length: delta,
            argument: u64::from(crc32c(images.old_dirty)),
            write_offset: u64::from(crc32c(images.new_dirty)),
            write_length: 0,
            count: N,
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
        self.desc.block(dirty_slot(N,true)?)?;
        // Re-read every target before the first log write. Mutation occurs
        // only at mount, but this also rejects a changed backing image.
        for (i, p) in plan.iter().enumerate() {
            io.read(*p, scratch)?;
            if scratch != MftInitImages::block(images.old, i)? {
                return Err(EUCLEAN);
            }
        }
        // Count-specific slots: N old, N new, then two exact intermediate dirty pages.
        io.write_run(self.desc.block(2)?, images.old)?;
        io.write_run(self.desc.block(2+N)?, images.new)?;
        io.write(self.desc.block(dirty_slot(N,false)?)?, images.old_dirty)?;
        io.write(self.desc.block(dirty_slot(N,true)?)?, images.new_dirty)?;
        io.flush()?;
        self.publish(io, h, scratch)?;
        // Preserve old count until dirty marker, new FILE slots and mirror
        // have individually reached stable storage. The valid mirror is
        // then the bootstrap fallback if the primary publication tears.
        io.write(plan[0], images.old_dirty)?;
        io.flush()?;
        if N==4 {
            // Reserve the one previously free LCN before publishing any new mapping.
            io.write(*plan.get(3).ok_or(EINVAL)?,MftInitImages::block(images.new,3)?)?;
            io.flush()?;
        }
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
    pub(crate) fn recover_mft_init<const N:usize>(
        &mut self,
        io: &mut impl Io,
        plan: &[u64; N],
        images: MftInitImages<'_>,
        scratch: &mut [u8],
    ) -> Res<()> {
        images.check(N)?;
        if self.header.kind != kind(N)? || scratch.len() != BLOCK {
            return Err(EINVAL);
        }
        self.compare_plan(plan)?;
        // Compare all logged immutable images again before a replay write;
        // parser caller separately reconstructs/validates exact NTFS layout
        // and original global ownership before invoking this routine.
        for i in 0..N {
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
            if N==4 {
                // Restore original cluster bytes before releasing allocation.
                io.write(*plan.get(3).ok_or(EINVAL)?,MftInitImages::block(images.old,3)?)?;
                io.flush()?;
            }
            io.write(plan[0], MftInitImages::block(images.old, 0)?)?;
            io.flush()?;
        }
        self.clear(io, scratch)
    }
}

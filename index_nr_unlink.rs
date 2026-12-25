// SPDX-License-Identifier: GPL-2.0-only
//! Experimental closed last-link deletion from one existing allocated
//! $I30 leaf, 1..2 plain nonresident clusters, no separator deletion,
//! balancing, tree growth or parent record modification. All mutation
//! and native allocation release is one private undo transaction.
#![cfg_attr(test, allow(dead_code))]
use super::*;
use crate::namespace::allocation::{
    self,
    mapped::{existing_mapped_closed_delete, Mapped},
};

#[cfg(not(test))]
use crate::namespace::allocation::mapped::expand_runs;

pub(crate) const MAX_INDEX_NR_BLOCKS: usize = 7;
#[derive(Clone, Copy)]
struct IndexNrPlacement {
    mft: Placement,
    leaf: u64,
    disks: [u64; 2],
    bits: [BitmapBlock; 2],
    count: usize,
}
impl IndexNrPlacement {
    fn plan(self) -> Res<([u64; MAX_INDEX_NR_BLOCKS], usize)> {
        if !(1..=2).contains(&self.count) {
            return Err(EOPNOTSUPP);
        }
        let mut out = [0u64; MAX_INDEX_NR_BLOCKS];
        let bitmap = self.bits.first().ok_or(EIO)?.disk;
        out.get_mut(..5).ok_or(EIO)?.copy_from_slice(&[
            self.mft.dirty.disk,
            self.leaf,
            self.mft.target.disk,
            self.mft.bitmap.disk,
            bitmap,
        ]);
        out.get_mut(5..5 + self.count)
            .ok_or(EIO)?
            .copy_from_slice(self.disks.get(..self.count).ok_or(EIO)?);
        let len = 5 + self.count;
        for (i, d) in out.get(..len).ok_or(EIO)?.iter().enumerate() {
            if out.get(..i).ok_or(EIO)?.contains(d) {
                return Err(EUCLEAN);
            }
        }
        Ok((out, len))
    }
}
fn index_nr_placement(
    v: &Volume,
    j: &journal::Desc,
    bm: &BitmapMap,
    volume: &BitmapMap,
    parent: u64,
    number: u64,
    leaf: u64,
    disks: &[u64],
) -> Res<IndexNrPlacement> {
    if !(1..=2).contains(&disks.len()) {
        return Err(EOPNOTSUPP);
    }
    let mft = placement(v, j, bm, parent, number)?;
    validate_leaf_disk(v, j, &mft.plan(), leaf)?;
    let b =
        allocation::index_release_bit(v, j, volume, parent, number, *disks.first().ok_or(EIO)?)?;
    let mut bits = [b; 2];
    let mut saved = [0u64; 2];
    for (i, d) in disks.iter().enumerate() {
        let bit = allocation::index_release_bit(v, j, volume, parent, number, *d)?;
        if bit.disk != b.disk {
            return Err(EOPNOTSUPP);
        }
        *bits.get_mut(i).ok_or(EIO)? = bit;
        *saved.get_mut(i).ok_or(EIO)? = *d;
    }
    let out = IndexNrPlacement {
        mft,
        leaf,
        disks: saved,
        bits,
        count: disks.len(),
    };
    out.plan()?;
    Ok(out)
}

fn index_nr_source(
    v: &Volume,
    ctx: *mut c_void,
    number: u64,
    seq: u16,
    scratch: &mut [u8],
    overlay: Option<Overlay<'_>>,
) -> Res<(Existing, Mapped)> {
    let rec = old_record(v, ctx, number, scratch, overlay)?;
    let mapped = existing_mapped_closed_delete(v, rec, seq)?;
    if !(1..=2).contains(&mapped.count) {
        return Err(EOPNOTSUPP);
    }
    let id = mapped.id;
    let k = bytes(rec, id.key_at, id.key_len)?;
    let mut key = [0; MAX_FN];
    let mut name = [0; MAX_NAME];
    put(&mut key, 0, k)?;
    let n = *k.get(64).ok_or(EIO)? as usize;
    for (dst, word) in name.iter_mut().zip(k.get(66..).ok_or(EIO)?.chunks_exact(2)) {
        *dst = u8::try_from(u16_at(word, 0)?).map_err(|_| EUCLEAN)?;
    }
    valid_name(bytes(&name, 0, n)?)?;
    let e = Existing {
        parent: id.parent,
        pseq: id.parent_seq,
        key,
        key_len: id.key_len,
        name,
        name_len: n,
    };
    Ok((e, mapped))
}
fn audit_index_nr(
    v: &Volume,
    ctx: *mut c_void,
    bm: &BitmapMap,
    volume: &BitmapMap,
    parent: u64,
    number: u64,
    plan: &[u64],
    scratch: &mut [u8],
    old: Option<Overlay<'_>>,
) -> Res<()> {
    if !(6..=MAX_INDEX_NR_BLOCKS).contains(&plan.len()) {
        return Err(EINVAL);
    }
    let roles = [
        Owner::MftData,
        Owner::Index(parent),
        Owner::MftData,
        Owner::MftBitmap,
        Owner::VolumeBitmap,
        Owner::FileData(number),
        Owner::FileData(number),
    ];
    audit_ownership(
        v,
        ctx,
        bm,
        Some(volume),
        plan,
        roles.get(..plan.len()).ok_or(EIO)?,
        scratch,
        old,
    )
}

fn mutate_index_nr(
    v: &Volume,
    p: IndexNrPlacement,
    r: Route,
    number: u64,
    seq: u16,
    parent: u64,
    pseq: u16,
    blocks: &mut [u8],
) -> Res<()> {
    if blocks.len() != (p.count + 5) * BLOCK || r.disk != p.leaf {
        return Err(EINVAL);
    }
    let (dirty, rest) = blocks.split_at_mut(BLOCK);
    let (leaf, rest) = rest.split_at_mut(BLOCK);
    let (target, rest) = rest.split_at_mut(BLOCK);
    let (mftbitmap, rest) = rest.split_at_mut(BLOCK);
    let (volbitmap, _witnesses) = rest.split_at_mut(BLOCK);
    let rec = block_record(v, p.mft.target, target)?;
    fixup(rec)?;
    let mapped = existing_mapped_closed_delete(v, rec, seq)?;
    let id = mapped.id;
    if mapped.disks()? != p.disks.get(..p.count).ok_or(EIO)?
        || id.parent != parent
        || id.parent_seq != pseq
    {
        return Err(EUCLEAN);
    }
    let spec = Spec {
        parent,
        parent_seq: pseq,
        number,
        seq,
        name: &[],
        time: 0,
    };
    fixup_indx(leaf)?;
    if u64_at(leaf, 16)? != r.vcn {
        return Err(EUCLEAN);
    }
    // Existing strict route proves the exact source reference is not an
    // internal separator. Refuse last leaf key: no tree rebalance here.
    remove_indx_decoded(v, spec, leaf, bytes(rec, id.key_at, id.key_len)?, true)?;
    seal_indx(leaf)?;
    if u16_at(rec, 22)? != 1 || u16_at(rec, 18)? != 1 {
        return Err(EUCLEAN);
    }
    p16(rec, 22, 0)?;
    p16(rec, 18, 0)?;
    let next = seq.wrapping_add(1);
    p16(rec, 16, if next == 0 || next == 0xffff { 1 } else { next })?;
    seal_usa(rec)?;
    let bit = mftbitmap.get_mut(p.mft.bitmap.inner).ok_or(EIO)?;
    if *bit & p.mft.bitmap.mask == 0 {
        return Err(EUCLEAN);
    }
    *bit &= !p.mft.bitmap.mask;
    for loc in p.bits.get(..p.count).ok_or(EIO)? {
        let bit = volbitmap.get_mut(loc.inner).ok_or(EIO)?;
        if *bit & loc.mask == 0 {
            return Err(EUCLEAN);
        }
        *bit &= !loc.mask;
    }
    set_dirty_record(v, p.mft.dirty, dirty)
}

#[cfg(not(test))]
#[inline(never)]
pub(crate) fn recover_index_nr_unlink(
    v: &Volume,
    ctx: *mut c_void,
    table: &[u8],
    j: &journal::Journal,
    io: &mut KernelJournalIo,
    work: &mut [u8],
    scratch: &mut [u8],
    current: &mut [u8],
) -> Res<([u64; MAX_INDEX_NR_BLOCKS], usize)> {
    use journal::Io;
    let h = j.header;
    let n = h.count.checked_sub(5).ok_or(EUCLEAN)?;
    if !(1..=2).contains(&n) {
        return Err(EUCLEAN);
    }
    let mut disks = [0u64; 2];
    for (dst, item) in disks
        .get_mut(..n)
        .ok_or(EIO)?
        .iter_mut()
        .zip(h.items.get(5..5 + n).ok_or(EIO)?)
    {
        *dst = item.target;
    }
    let bm = mft_bitmap(v, ctx, scratch)?;
    let volume = allocation::volume_bitmap(v, ctx, scratch)?;
    let leaf = h.items.get(1).ok_or(EIO)?.target;
    let p = index_nr_placement(
        v,
        &j.desc,
        &bm,
        &volume,
        h.offset,
        h.target_number,
        leaf,
        disks.get(..n).ok_or(EIO)?,
    )?;
    let (pl, count) = p.plan()?;
    let plan = pl.get(..count).ok_or(EIO)?;
    j.compare_plan(plan)?;
    let total = count.checked_mul(BLOCK).ok_or(OVERFLOW)?;
    let area = work.get_mut(..2 * total).ok_or(EINVAL)?;
    let (old, new) = area.split_at_mut(total);
    // Route and audit the complete old logical snapshot before loading
    // new payloads, using new's temporary storage as the 3-block traversal
    // workspace. This keeps 2*7 blocks (56 KiB) below the 64 KiB cap.
    for (i, b) in old.chunks_exact_mut(BLOCK).enumerate() {
        j.read_old(io, i, b)?;
    }
    let overlay = Some(Overlay { plan, old });
    let (e, mapped) =
        index_nr_source(v, ctx, h.target_number, h.target_sequence, scratch, overlay)?;
    if e.parent != h.offset
        || e.pseq as u64 != h.length
        || mapped.disks()? != disks.get(..n).ok_or(EIO)?
    {
        return Err(EUCLEAN);
    }
    let r = existing_route(
        v,
        ctx,
        table,
        &e,
        h.target_number,
        h.target_sequence,
        overlay,
        scratch,
        new.get_mut(..WORK).ok_or(EIO)?,
    )?;
    if r.disk != leaf {
        return Err(EUCLEAN);
    }
    audit_index_nr(
        v,
        ctx,
        &bm,
        &volume,
        e.parent,
        h.target_number,
        plan,
        scratch,
        overlay,
    )?;
    // Re-load new payloads and validate all live blocks, including exact
    // immutable witness bytes (not only the recorded CRC).
    for (i, disk) in plan.iter().enumerate() {
        let a = bytes(old, i.checked_mul(BLOCK).ok_or(OVERFLOW)?, BLOCK)?;
        let at = i.checked_mul(BLOCK).ok_or(OVERFLOW)?;
        let c = new.get_mut(at..at + BLOCK).ok_or(EIO)?;
        j.read_new(io, i, c)?;
        io.read(*disk, current)?;
        if (h.committed() && i != 0 && current != c) || (i >= 5 && (a != c || current != a)) {
            return Err(EUCLEAN);
        }
        for k in 0..BLOCK {
            let x = current.get(k).ok_or(EIO)?;
            if x != a.get(k).ok_or(EIO)? && x != c.get(k).ok_or(EIO)? {
                return Err(EUCLEAN);
            }
        }
    }
    mutate_index_nr(
        v,
        p,
        r,
        h.target_number,
        h.target_sequence,
        h.offset,
        h.length as u16,
        old,
    )?;
    if old != new {
        return Err(EUCLEAN);
    }
    Ok((pl, count))
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_index_nr_unlink(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *mut c_void,
    table: *const u8,
    file_state: *mut c_void,
    parent: u64,
    pseq: u16,
    number: u64,
    seq: u16,
    n: usize,
    blocks: *mut u8,
    scratch: *mut u8,
    work: *mut u8,
    attempted: *mut u8,
) -> i32 {
    if ctx.is_null()
        || table.is_null()
        || file_state.is_null()
        || blocks.is_null()
        || scratch.is_null()
        || work.is_null()
        || attempted.is_null()
        || !(1..=2).contains(&n)
    {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let Some(j) = (unsafe { storage.cast::<journal::Journal>().as_mut() }) else {
        return EINVAL;
    };
    if j.header.pending() {
        return EUCLEAN;
    }
    let t = unsafe { slice::from_raw_parts(table, UPCASE_BYTES) };
    let b = unsafe { slice::from_raw_parts_mut(blocks, (n + 5) * BLOCK) };
    let s = unsafe { slice::from_raw_parts_mut(scratch, BLOCK) };
    let w = unsafe { slice::from_raw_parts_mut(work, WORK) };
    let mut exec = || -> Res<()> {
        let (e, m) = index_nr_source(v, ctx, number, seq, s, None)?;
        if e.parent != parent || e.pseq != pseq || m.count != n {
            return Err(EUCLEAN);
        }
        {
            let cache = unsafe { cached_mapping(file_state) }?;
            if cache.resident_len.is_some()
                || cache.listed
                || cache.compression_unit != 0
                || cache.size != m.size
                || cache.initialized != m.size
            {
                return Err(EUCLEAN);
            }
            let (disks, count) = expand_runs(&cache.runs)?;
            if count != n || disks.get(..count).ok_or(EIO)? != m.disks()? {
                return Err(EUCLEAN);
            }
        }
        let capacity = unsafe { file_state.cast::<CachedFile>().as_ref() }
            .ok_or(EINVAL)?
            .capacity;
        if capacity != MAX_RUNS {
            return Err(EUCLEAN);
        }
        let r = existing_route(v, ctx, t, &e, number, seq, None, s, w)?;
        let bm = mft_bitmap(v, ctx, s)?;
        let volume = allocation::volume_bitmap(v, ctx, s)?;
        let p = index_nr_placement(v, &j.desc, &bm, &volume, parent, number, r.disk, m.disks()?)?;
        let (pl, count) = p.plan()?;
        let plan = pl.get(..count).ok_or(EIO)?;
        for (disk, b) in plan.iter().zip(b.chunks_exact_mut(BLOCK)) {
            disk_read(ctx, v.geometry.volume_bytes, *disk, b)?;
        }
        let overlay = Some(Overlay { plan, old: b });
        audit_index_nr(v, ctx, &bm, &volume, parent, number, plan, s, overlay)?;
        mutate_index_nr(v, p, r, number, seq, parent, pseq, b)?;
        for (i, disk) in plan.iter().enumerate().skip(5) {
            disk_read(ctx, v.geometry.volume_bytes, *disk, s)?;
            if s != bytes(b, i.checked_mul(BLOCK).ok_or(OVERFLOW)?, BLOCK)? {
                return Err(EUCLEAN);
            }
        }
        let mut io = KernelJournalIo {
            ctx,
            limit: v.geometry.volume_bytes,
        };
        unsafe {
            attempted.write(1);
        }
        j.transact_namespace(
            &mut io,
            journal::KIND_INDEX_NR_UNLINK,
            number,
            seq,
            parent,
            pseq,
            0,
            0,
            0,
            plan,
            b,
            s,
        )?;
        disk_read(ctx, v.geometry.volume_bytes, p.mft.target.disk, s)?;
        if s != bytes(b, 2 * BLOCK, BLOCK)? {
            return Err(EUCLEAN);
        }
        let values = unsafe {
            slice::from_raw_parts_mut(
                file_state
                    .cast::<u8>()
                    .add(size_of::<CachedFile>())
                    .cast::<Run>(),
                capacity,
            )
        };
        values.fill(EMPTY_RUN);
        let header = CachedFile {
            size: 0,
            initialized: 0,
            compression_unit: 0,
            covered: 0,
            count: 0,
            capacity,
            resident_len: None,
            listed: false,
        };
        unsafe {
            file_state.cast::<CachedFile>().write(header);
        }
        Ok(())
    };
    match exec() {
        Ok(()) => 0,
        Err(e) => e,
    }
}

// SPDX-License-Identifier: GPL-2.0-only
//! Experimental atomic last-link unlink of a closed ordinary file with
//! 1..3 (legacy kind35), or 4..11 (local kind57) nonresident clusters
//! and one volume bitmap block. Do not truncate
//! while the name is live: parent entry, FILE in-use/sequence, MFT bitmap
//! and data bitmap change in one journal transaction. Immutable data
//! witnesses are logged and checked, never written live.
#![cfg_attr(test, allow(dead_code))]
#[cfg(not(test))]
use super::mapped::expand_runs_bounded;
use super::mapped::{
    MAX_BULK_CLUSTERS, MappedN, existing_mapped_bulk, existing_mapped_bulk_closed_delete,
};
use super::*;

pub(crate) const MAX_UNLINK_LARGE_CLUSTERS: usize = 11;
pub(crate) const MAX_UNLINK_MANY_BLOCKS: usize = MAX_UNLINK_LARGE_CLUSTERS + 5;
fn unlink_mapping(v: &Volume, rec: &[u8], seq: u16, n: usize) -> Res<MappedN<MAX_BULK_CLUSTERS>> {
    if !(1..=MAX_UNLINK_LARGE_CLUSTERS).contains(&n) {
        return Err(EOPNOTSUPP);
    }
    let m = if n <= 3 {
        existing_mapped_bulk(v, rec, seq)?
    } else {
        existing_mapped_bulk_closed_delete(v, rec, seq)?
    };
    if m.count != n {
        return Err(EUCLEAN);
    }
    Ok(m)
}
#[inline(never)]
fn unlink_audit(
    v: &Volume,
    ctx: *mut c_void,
    place: &UnlinkManyPlacement,
    number: u64,
    old: Option<AuditOverlay<'_>>,
    scratch: &mut [u8],
) -> Res<()> {
    let b = volume_bitmap(v, ctx, scratch)?;
    let (claims, count) = place.claims(number)?;
    let list = claims.get(..count).ok_or(EIO)?;
    if count <= 3 {
        audit_claims_full(
            v,
            ctx,
            &b,
            place.p,
            list,
            Some(place.ns.bitmap),
            old,
            scratch,
        )
    } else {
        audit_claims_unlink_large(v, ctx, &b, place.p, list, place.ns.bitmap, old, scratch)
    }
}
#[derive(Clone, Copy)]
struct UnlinkManyPlacement {
    p: AllocationPlacement,
    ns: Placement,
    disks: [u64; MAX_UNLINK_LARGE_CLUSTERS],
    bits: [BitmapBlock; MAX_UNLINK_LARGE_CLUSTERS],
    count: usize,
}
impl UnlinkManyPlacement {
    fn plan(&self) -> Res<([u64; MAX_UNLINK_MANY_BLOCKS], usize)> {
        if !(1..=MAX_UNLINK_LARGE_CLUSTERS).contains(&self.count) {
            return Err(EOPNOTSUPP);
        }
        let mut out = [0u64; MAX_UNLINK_MANY_BLOCKS];
        out.get_mut(..5).ok_or(EIO)?.copy_from_slice(&[
            self.p.dirty.disk,
            self.p.parent.disk,
            self.p.target.disk,
            self.ns.bitmap.disk,
            self.p.bitmap.disk,
        ]);
        out.get_mut(5..5 + self.count)
            .ok_or(EIO)?
            .copy_from_slice(self.disks.get(..self.count).ok_or(EIO)?);
        let len = self.count.checked_add(5).ok_or(OVERFLOW)?;
        for (i, d) in out.get(..len).ok_or(EIO)?.iter().enumerate() {
            if out.get(..i).ok_or(EIO)?.contains(d) {
                return Err(EUCLEAN);
            }
        }
        Ok((out, len))
    }
    fn claims(&self, number: u64) -> Res<([DataClaim; MAX_UNLINK_LARGE_CLUSTERS], usize)> {
        let mut claims = [DataClaim {
            disk: 0,
            owner: None,
        }; MAX_UNLINK_LARGE_CLUSTERS];
        for (i, d) in self.disks.get(..self.count).ok_or(EIO)?.iter().enumerate() {
            *claims.get_mut(i).ok_or(EIO)? = DataClaim {
                disk: *d,
                owner: Some(number),
            };
        }
        Ok((claims, self.count))
    }
}
#[inline(never)]
fn unlink_placement(
    v: &Volume,
    j: &journal::Desc,
    ctx: *mut c_void,
    scratch: &mut [u8],
    parent: u64,
    number: u64,
    disks: &[u64],
) -> Res<UnlinkManyPlacement> {
    if !(1..=MAX_UNLINK_LARGE_CLUSTERS).contains(&disks.len()) {
        return Err(EOPNOTSUPP);
    }
    // Do not retain both large bitmap runlists across deep ownership
    // validation: this preparation frame ends before the audit starts.
    let b = volume_bitmap(v, ctx, scratch)?;
    let mb = mft_bitmap(v, ctx, scratch)?;
    let ns = super::super::placement(v, j, &mb, parent, number)?;
    let first = *disks.first().ok_or(EIO)?;
    if first % CLUSTER != 0 {
        return Err(EUCLEAN);
    }
    let p = allocation_placement(v, j, &b, parent, number, first / CLUSTER)?;
    if p.dirty.disk != ns.dirty.disk
        || p.target.disk != ns.target.disk
        || p.parent.disk != ns.parent.disk
    {
        return Err(EUCLEAN);
    }
    let mut bits = [p.bitmap; MAX_UNLINK_LARGE_CLUSTERS];
    let mut saved = [0u64; MAX_UNLINK_LARGE_CLUSTERS];
    for (i, d) in disks.iter().enumerate() {
        if d % CLUSTER != 0 || disks.get(..i).ok_or(EIO)?.contains(d) {
            return Err(EUCLEAN);
        }
        let place = allocation_placement(v, j, &b, parent, number, d / CLUSTER)?;
        if place.bitmap.disk != p.bitmap.disk {
            return Err(EOPNOTSUPP);
        }
        *bits.get_mut(i).ok_or(EIO)? = place.bitmap;
        *saved.get_mut(i).ok_or(EIO)? = *d;
    }
    let out = UnlinkManyPlacement {
        p,
        ns,
        disks: saved,
        bits,
        count: disks.len(),
    };
    out.plan()?;
    Ok(out)
}

fn mutate_unlink_many(
    v: &Volume,
    table: &[u8],
    place: &UnlinkManyPlacement,
    number: u64,
    seq: u16,
    parent_number: u64,
    parent_seq: u16,
    blocks: &mut [u8],
    scratch: &mut [u8],
) -> Res<()> {
    if blocks.len() != (place.count + 5) * 4096 || scratch.len() != MAX_RECORD {
        return Err(EINVAL);
    }
    let p = place.p;
    let (dirty, rest) = blocks.split_at_mut(4096);
    let (parent, rest) = rest.split_at_mut(4096);
    let (target, rest) = rest.split_at_mut(4096);
    let (mft_bitmap, rest) = rest.split_at_mut(4096);
    let (vol_bitmap, _immutable_data) = rest.split_at_mut(4096);
    let rec = block_record(v, p.target, target)?;
    fixup(rec)?;
    let old = unlink_mapping(v, rec, seq, place.count)?;
    let id = old.id;
    if old.disks()? != place.disks.get(..place.count).ok_or(EIO)?
        || id.parent != parent_number
        || id.parent_seq != parent_seq
    {
        return Err(EUCLEAN);
    }
    let pr = block_record(v, p.parent, parent)?;
    fixup(pr)?;
    let spec = Spec {
        parent: parent_number,
        parent_seq,
        number,
        seq,
        name: &[],
        time: 0,
    };
    remove_leaf_entry(
        v,
        pr,
        table,
        spec,
        bytes(rec, id.key_at, id.key_len)?,
        scratch,
    )?;
    seal_usa(pr)?;
    // Match existing resident unlink semantics: retire the FILE record
    // and bump sequence, preserve inactive attribute bytes for forensic
    // consistency. No active FILE mapping remains. Never perform a
    // separately committed truncate on the named live record.
    if u16_at(rec, 22)? != 1 || u16_at(rec, 18)? != 1 {
        return Err(EUCLEAN);
    }
    p16(rec, 22, 0)?;
    p16(rec, 18, 0)?;
    let next = seq.wrapping_add(1);
    p16(rec, 16, if next == 0 || next == 0xffff { 1 } else { next })?;
    seal_usa(rec)?;
    let bit = mft_bitmap.get_mut(place.ns.bitmap.inner).ok_or(EIO)?;
    if *bit & place.ns.bitmap.mask == 0 {
        return Err(EUCLEAN);
    }
    *bit &= !place.ns.bitmap.mask;
    for b in place.bits.get(..place.count).ok_or(EIO)? {
        let bit = vol_bitmap.get_mut(b.inner).ok_or(EIO)?;
        if *bit & b.mask == 0 {
            return Err(EUCLEAN);
        }
        *bit &= !b.mask;
    }
    set_dirty_record(v, p.dirty, dirty)
}

#[cfg(not(test))]
#[inline(never)]
pub(crate) fn recover_unlink_many(
    v: &Volume,
    ctx: *mut c_void,
    table: &[u8],
    j: &journal::Journal,
    io: &mut KernelJournalIo,
    work: &mut [u8],
    scratch: &mut [u8],
    current: &mut [u8],
) -> Res<([u64; MAX_UNLINK_MANY_BLOCKS], usize)> {
    use journal::Io;
    let h = &j.header;
    let n = h.count.checked_sub(5).ok_or(EUCLEAN)?;
    if !matches!(
        h.kind,
        journal::KIND_NR_UNLINK | journal::KIND_NR_UNLINK_LARGE
    ) || (h.kind == journal::KIND_NR_UNLINK && !(1..=3).contains(&n))
        || (h.kind == journal::KIND_NR_UNLINK_LARGE
            && !(4..=MAX_UNLINK_LARGE_CLUSTERS).contains(&n))
    {
        return Err(EUCLEAN);
    }
    let mut disks = [0u64; MAX_UNLINK_LARGE_CLUSTERS];
    for (out, item) in disks
        .get_mut(..n)
        .ok_or(EIO)?
        .iter_mut()
        .zip(h.items.get(5..5 + n).ok_or(EIO)?)
    {
        *out = item.target;
    }
    let p = unlink_placement(
        v,
        &j.desc,
        ctx,
        scratch,
        h.offset,
        h.target_number,
        disks.get(..n).ok_or(EIO)?,
    )?;
    let (pl, len) = p.plan()?;
    let plan = pl.get(..len).ok_or(EIO)?;
    j.compare_plan(plan)?;
    let total = len.checked_mul(4096).ok_or(OVERFLOW)?;
    let area = work.get_mut(..2 * total).ok_or(EINVAL)?;
    let (old, new) = area.split_at_mut(total);
    if scratch.len() != MAX_RECORD || current.len() != MAX_RECORD {
        return Err(EINVAL);
    }
    for (i, disk) in plan.iter().enumerate() {
        let at = i.checked_mul(4096).ok_or(OVERFLOW)?;
        let end = at.checked_add(4096).ok_or(OVERFLOW)?;
        let a = old.get_mut(at..end).ok_or(EIO)?;
        let c = new.get_mut(at..end).ok_or(EIO)?;
        j.read_old(io, i, a)?;
        j.read_new(io, i, c)?;
        io.read(*disk, current)?;
        if (h.committed() && i != 0 && current != c) || (i >= 5 && (a != c || current != a)) {
            return Err(EUCLEAN);
        }
        for k in 0..4096 {
            let x = current.get(k).ok_or(EIO)?;
            if x != a.get(k).ok_or(EIO)? && x != c.get(k).ok_or(EIO)? {
                return Err(EUCLEAN);
            }
        }
    }
    unlink_audit(
        v,
        ctx,
        &p,
        h.target_number,
        Some(AuditOverlay::unlink(p.p, p.ns.bitmap, old)),
        scratch,
    )?;
    mutate_unlink_many(
        v,
        table,
        &p,
        h.target_number,
        h.target_sequence,
        h.offset,
        h.length as u16,
        old,
        scratch,
    )?;
    if old != new {
        return Err(EUCLEAN);
    }
    Ok((pl, len))
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_unlink_many(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *mut c_void,
    table: *const u8,
    file_state: *mut c_void,
    parent: u64,
    parent_seq: u16,
    number: u64,
    seq: u16,
    n: usize,
    blocks: *mut u8,
    scratch: *mut u8,
    attempted: *mut u8,
) -> i32 {
    if ctx.is_null()
        || table.is_null()
        || file_state.is_null()
        || blocks.is_null()
        || scratch.is_null()
        || attempted.is_null()
        || !(1..=MAX_UNLINK_LARGE_CLUSTERS).contains(&n)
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
    let table = unsafe { slice::from_raw_parts(table, UPCASE_BYTES) };
    let b = unsafe { slice::from_raw_parts_mut(blocks, (n + 5) * 4096) };
    let s = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let mut commit = || -> Res<()> {
        let old = unlink_mapping(v, v.record(ctx, number, s)?, seq, n)?;
        if old.count != n || old.id.parent != parent || old.id.parent_seq != parent_seq {
            return Err(EUCLEAN);
        }
        // Exact old cache before any mutation; closed file and both VFS
        // locks held. Tombstone in place only after committed FILE reread.
        {
            let cache = unsafe { cached_mapping(file_state) }?;
            if cache.resident_len.is_some()
                || cache.listed
                || cache.compression_unit != 0
                || cache.size != old.size
                || cache.initialized != old.size
            {
                return Err(EUCLEAN);
            }
            let (disks, count) = expand_runs_bounded::<MAX_UNLINK_LARGE_CLUSTERS, _>(&cache.runs)?;
            if count != n || disks.get(..count).ok_or(EIO)? != old.disks()? {
                return Err(EUCLEAN);
            }
        }
        let capacity = unsafe { file_state.cast::<CachedFile>().as_ref() }
            .ok_or(EINVAL)?
            .capacity;
        if capacity != MAX_RUNS {
            return Err(EUCLEAN);
        }
        let p = unlink_placement(v, &j.desc, ctx, s, parent, number, old.disks()?)?;
        let (pl, count) = p.plan()?;
        let plan = pl.get(..count).ok_or(EIO)?;
        for (disk, b) in plan.iter().zip(b.chunks_exact_mut(4096)) {
            disk_read(ctx, v.geometry.volume_bytes, *disk, b)?;
        }
        unlink_audit(
            v,
            ctx,
            &p,
            number,
            Some(AuditOverlay::unlink(p.p, p.ns.bitmap, b)),
            s,
        )?;
        mutate_unlink_many(v, table, &p, number, seq, parent, parent_seq, b, s)?;
        for (i, disk) in plan.iter().enumerate().skip(5) {
            disk_read(ctx, v.geometry.volume_bytes, *disk, s)?;
            if s != bytes(b, i.checked_mul(4096).ok_or(OVERFLOW)?, 4096)? {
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
        j.transact_unlink_many(&mut io, number, seq, parent, parent_seq, plan, b, s)?;
        // Validate the actual committed inactive FILE block and then
        // invalidate the old physical cached map without allocation.
        disk_read(ctx, v.geometry.volume_bytes, p.p.target.disk, s)?;
        if s != bytes(b, 2 * 4096, 4096)? {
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
        unsafe { file_state.cast::<CachedFile>().write(header) };
        Ok(())
    };
    match commit() {
        Ok(()) => 0,
        Err(e) => e,
    }
}

// SPDX-License-Identifier: GPL-2.0-only
//! Experimental zero truncate of 2..4 existing ordinary clusters. All
//! freed allocation bits must occupy one physical volume bitmap block
//! (max 8 journal blocks, 64 KiB old/new workspace). Immutable data
//! witnesses are logged and compared, never written live.
#![cfg_attr(test, allow(dead_code))]
use super::free_one::replace_data_empty;
#[cfg(not(test))]
use super::mapped::expand_runs;
use super::mapped::{existing_mapped, MAX_CLUSTERS_MAPPED};
use super::*;

pub(crate) const MAX_FREE_MANY_BLOCKS: usize = 8;
#[derive(Clone, Copy)]
struct FreeManyPlacement {
    p: AllocationPlacement,
    disks: [u64; MAX_CLUSTERS_MAPPED],
    bits: [BitmapBlock; MAX_CLUSTERS_MAPPED],
    count: usize,
}
impl FreeManyPlacement {
    fn plan(self) -> Res<([u64; MAX_FREE_MANY_BLOCKS], usize)> {
        if !(2..=MAX_CLUSTERS_MAPPED).contains(&self.count) {
            return Err(EOPNOTSUPP);
        }
        let mut out = [0u64; MAX_FREE_MANY_BLOCKS];
        out.get_mut(..4).ok_or(EIO)?.copy_from_slice(&[
            self.p.dirty.disk,
            self.p.target.disk,
            self.p.parent.disk,
            self.p.bitmap.disk,
        ]);
        out.get_mut(4..4 + self.count)
            .ok_or(EIO)?
            .copy_from_slice(self.disks.get(..self.count).ok_or(EIO)?);
        let len = self.count.checked_add(4).ok_or(OVERFLOW)?;
        for (i, d) in out.get(..len).ok_or(EIO)?.iter().enumerate() {
            if out.get(..i).ok_or(EIO)?.contains(d) {
                return Err(EUCLEAN);
            }
        }
        Ok((out, len))
    }
    fn claims(self, number: u64) -> Res<([DataClaim; MAX_CLUSTERS_MAPPED], usize)> {
        let mut claims = [DataClaim {
            disk: 0,
            owner: None,
        }; MAX_CLUSTERS_MAPPED];
        for (i, d) in self.disks.get(..self.count).ok_or(EIO)?.iter().enumerate() {
            *claims.get_mut(i).ok_or(EIO)? = DataClaim {
                disk: *d,
                owner: Some(number),
            };
        }
        Ok((claims, self.count))
    }
}
fn placement(
    v: &Volume,
    j: &journal::Desc,
    b: &BitmapMap,
    parent: u64,
    number: u64,
    disks: &[u64],
) -> Res<FreeManyPlacement> {
    if !(2..=MAX_CLUSTERS_MAPPED).contains(&disks.len()) {
        return Err(EOPNOTSUPP);
    }
    let first = *disks.first().ok_or(EIO)?;
    if first % CLUSTER != 0 {
        return Err(EUCLEAN);
    }
    let p = allocation_placement(v, j, b, parent, number, first / CLUSTER)?;
    let mut bits = [p.bitmap; MAX_CLUSTERS_MAPPED];
    let mut saved = [0u64; MAX_CLUSTERS_MAPPED];
    for (i, d) in disks.iter().enumerate() {
        if d % CLUSTER != 0 || disks.get(..i).ok_or(EIO)?.contains(d) {
            return Err(EUCLEAN);
        }
        let place = allocation_placement(v, j, b, parent, number, d / CLUSTER)?;
        // One changed bitmap block; no hidden second transaction/partial
        // truncate when allocation spans multiple bitmap blocks.
        if place.bitmap.disk != p.bitmap.disk {
            return Err(EOPNOTSUPP);
        }
        *bits.get_mut(i).ok_or(EIO)? = place.bitmap;
        *saved.get_mut(i).ok_or(EIO)? = *d;
    }
    Ok(FreeManyPlacement {
        p,
        disks: saved,
        bits,
        count: disks.len(),
    })
}
fn mutate_free_many(
    v: &Volume,
    place: FreeManyPlacement,
    number: u64,
    seq: u16,
    parent_number: u64,
    parent_seq: u16,
    time: u64,
    blocks: &mut [u8],
) -> Res<()> {
    if blocks.len() != (place.count + 4) * 4096 {
        return Err(EINVAL);
    }
    let p = place.p;
    let (dirty, rest) = blocks.split_at_mut(4096);
    let (target, rest) = rest.split_at_mut(4096);
    let (parent, rest) = rest.split_at_mut(4096);
    let (bitmap, _immutable_data) = rest.split_at_mut(4096);
    let record = block_record(v, p.target, target)?;
    fixup(record)?;
    let old = existing_mapped(v, record, seq)?;
    let id = old.id;
    if old.disks()? != place.disks.get(..place.count).ok_or(EIO)?
        || id.parent != parent_number
        || id.parent_seq != parent_seq
    {
        return Err(EUCLEAN);
    }
    for b in place.bits.get(..place.count).ok_or(EIO)? {
        let bit = bitmap.get_mut(b.inner).ok_or(EIO)?;
        if *bit & b.mask == 0 {
            return Err(EUCLEAN);
        }
        *bit &= !b.mask;
    }
    let mut old_key = [0u8; MAX_FN];
    let mut new_key = [0u8; MAX_FN];
    let key = bytes(record, id.key_at, id.key_len)?;
    put(&mut old_key, 0, key)?;
    put(&mut new_key, 0, key)?;
    p64(&mut new_key, 16, time)?;
    p64(&mut new_key, 24, time)?;
    p64(&mut new_key, 40, 0)?;
    p64(&mut new_key, 48, 0)?;
    let key = new_key.get(..id.key_len).ok_or(EIO)?;
    put(record, id.key_at, key)?;
    p64(record, id.si_at.checked_add(8).ok_or(OVERFLOW)?, time)?;
    p64(record, id.si_at.checked_add(16).ok_or(OVERFLOW)?, time)?;
    replace_data_empty(record, old.attr_at)?;
    if resident_value(record, seq)?.1 != 0 {
        return Err(EUCLEAN);
    }
    seal_usa(record)?;
    let par = block_record(v, p.parent, parent)?;
    fixup(par)?;
    replace_leaf_key(
        v,
        par,
        parent_number,
        parent_seq,
        number,
        seq,
        old_key.get(..id.key_len).ok_or(EIO)?,
        key,
    )?;
    seal_usa(par)?;
    set_dirty_record(v, p.dirty, dirty)
}
pub(crate) fn prepare_free_many(
    v: &Volume,
    ctx: *mut c_void,
    j: &journal::Desc,
    number: u64,
    seq: u16,
    n: usize,
    time: u64,
    blocks: &mut [u8],
    scratch: &mut [u8],
) -> Res<(u64, u16, [u64; MAX_FREE_MANY_BLOCKS], usize)> {
    if !(2..=MAX_CLUSTERS_MAPPED).contains(&n)
        || blocks.len() != (n + 4) * 4096
        || scratch.len() != MAX_RECORD
    {
        return Err(EINVAL);
    }
    let old = existing_mapped(v, v.record(ctx, number, scratch)?, seq)?;
    if old.count != n {
        return Err(EUCLEAN);
    }
    let id = old.id;
    let b = volume_bitmap(v, ctx, scratch)?;
    let p = placement(v, j, &b, id.parent, number, old.disks()?)?;
    let (pl, len) = p.plan()?;
    for (disk, b) in pl
        .get(..len)
        .ok_or(EIO)?
        .iter()
        .zip(blocks.chunks_exact_mut(4096))
    {
        disk_read(ctx, v.geometry.volume_bytes, *disk, b)?;
    }
    let (claims, count) = p.claims(number)?;
    audit_claims(
        v,
        ctx,
        &b,
        p.p,
        claims.get(..count).ok_or(EIO)?,
        Some(AuditOverlay::free(p.p, blocks)),
        scratch,
    )?;
    mutate_free_many(v, p, number, seq, id.parent, id.parent_seq, time, blocks)?;
    Ok((id.parent, id.parent_seq, pl, len))
}

#[cfg(not(test))]
#[inline(never)]
pub(crate) fn recover_free_many(
    v: &Volume,
    ctx: *mut c_void,
    j: &journal::Journal,
    io: &mut KernelJournalIo,
    work: &mut [u8],
    scratch: &mut [u8],
    current: &mut [u8],
) -> Res<([u64; MAX_FREE_MANY_BLOCKS], usize)> {
    use journal::Io;
    let h = j.header;
    let n = h.count.checked_sub(4).ok_or(EUCLEAN)?;
    if !(2..=MAX_CLUSTERS_MAPPED).contains(&n) {
        return Err(EUCLEAN);
    }
    let mut disks = [0u64; MAX_CLUSTERS_MAPPED];
    for (out, item) in disks
        .get_mut(..n)
        .ok_or(EIO)?
        .iter_mut()
        .zip(h.items.get(4..4 + n).ok_or(EIO)?)
    {
        *out = item.target;
    }
    let b = volume_bitmap(v, ctx, scratch)?;
    let p = placement(
        v,
        &j.desc,
        &b,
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
        if (h.committed() && i != 0 && current != c) || (i >= 4 && (a != c || current != a)) {
            return Err(EUCLEAN);
        }
        for k in 0..4096 {
            let x = current.get(k).ok_or(EIO)?;
            if x != a.get(k).ok_or(EIO)? && x != c.get(k).ok_or(EIO)? {
                return Err(EUCLEAN);
            }
        }
    }
    let (claims, count) = p.claims(h.target_number)?;
    audit_claims(
        v,
        ctx,
        &b,
        p.p,
        claims.get(..count).ok_or(EIO)?,
        Some(AuditOverlay::free(p.p, old)),
        scratch,
    )?;
    scratch.copy_from_slice(bytes(new, 4096, 4096)?);
    let rec = block_record(v, p.p.target, scratch)?;
    fixup(rec)?;
    let id = strict_identity(rec, h.target_sequence)?;
    if resident_value(rec, h.target_sequence)?.1 != 0
        || id.parent != h.offset
        || id.parent_seq as u64 != h.length
    {
        return Err(EUCLEAN);
    }
    let time = u64_at(rec, id.si_at.checked_add(8).ok_or(OVERFLOW)?)?;
    mutate_free_many(
        v,
        p,
        h.target_number,
        h.target_sequence,
        h.offset,
        h.length as u16,
        time,
        old,
    )?;
    if old != new {
        return Err(EUCLEAN);
    }
    Ok((pl, len))
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_free_many_prepare(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *const c_void,
    number: u64,
    seq: u16,
    n: usize,
    time: u64,
    blocks: *mut u8,
    scratch: *mut u8,
    parent: *mut u64,
    parent_seq: *mut u16,
    caller_plan: *mut u64,
) -> i32 {
    if ctx.is_null()
        || blocks.is_null()
        || scratch.is_null()
        || parent.is_null()
        || parent_seq.is_null()
        || caller_plan.is_null()
        || !(2..=MAX_CLUSTERS_MAPPED).contains(&n)
    {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let Some(j) = (unsafe { storage.cast::<journal::Journal>().as_ref() }) else {
        return EINVAL;
    };
    if j.header.pending() {
        return EUCLEAN;
    }
    let b = unsafe { slice::from_raw_parts_mut(blocks, (n + 4) * 4096) };
    let s = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let out = unsafe { slice::from_raw_parts_mut(caller_plan, n + 4) };
    match prepare_free_many(v, ctx, &j.desc, number, seq, n, time, b, s) {
        Ok((num, ps, pl, count)) => {
            unsafe {
                parent.write(num);
                parent_seq.write(ps)
            };
            if let Some(p) = pl.get(..count) {
                if p.len() != out.len() {
                    return EIO;
                }
                out.copy_from_slice(p);
                0
            } else {
                EIO
            }
        }
        Err(e) => e,
    }
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_free_many_commit(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *mut c_void,
    number: u64,
    seq: u16,
    parent: u64,
    parent_seq: u16,
    n: usize,
    new_blocks: *const u8,
    caller_plan: *const u64,
    scratch: *mut u8,
    workspace_len: usize,
) -> i32 {
    if ctx.is_null()
        || new_blocks.is_null()
        || caller_plan.is_null()
        || scratch.is_null()
        || !(2..=MAX_CLUSTERS_MAPPED).contains(&n)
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
    let b = unsafe { slice::from_raw_parts(new_blocks, (n + 4) * 4096) };
    let caller = unsafe { slice::from_raw_parts(caller_plan, n + 4) };
    let work_len = match small_metadata_workspace_len(n + 4, workspace_len) {
        Ok(size) => size,
        Err(e) => return e,
    };
    // SAFETY: C owns the separate bounded heap allocation and supplies
    // exactly one block (serial) or count+1 blocks (opt-in batch).
    let work = unsafe { slice::from_raw_parts_mut(scratch, work_len) };
    let mut commit = || -> Res<()> {
        let s = work.get_mut(..MAX_RECORD).ok_or(EINVAL)?;
        let old = existing_mapped(v, v.record(ctx, number, s)?, seq)?;
        if old.count != n || old.id.parent != parent || old.id.parent_seq != parent_seq {
            return Err(EUCLEAN);
        }
        let map = volume_bitmap(v, ctx, s)?;
        let p = placement(v, &j.desc, &map, parent, number, old.disks()?)?;
        let (pl, count) = p.plan()?;
        let plan = pl.get(..count).ok_or(EIO)?;
        if plan != caller {
            return Err(EUCLEAN);
        }
        let (claims, count) = p.claims(number)?;
        audit_claims(v, ctx, &map, p.p, claims.get(..count).ok_or(EIO)?, None, s)?;
        for (i, d) in plan.iter().enumerate().skip(4) {
            disk_read(ctx, v.geometry.volume_bytes, *d, s)?;
            if s != bytes(b, i.checked_mul(4096).ok_or(OVERFLOW)?, 4096)? {
                return Err(EUCLEAN);
            }
        }
        let mut io = KernelJournalIo {
            ctx,
            limit: v.geometry.volume_bytes,
        };
        j.transact_free_many(&mut io, number, seq, parent, parent_seq, plan, b, work)
    };
    match commit() {
        Ok(()) => 0,
        Err(e) => e,
    }
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_free_many_refresh(
    ctx: *mut c_void,
    state: *const c_void,
    file_state: *mut c_void,
    number: u64,
    seq: u16,
    n: usize,
    old_disks: *const u64,
    scratch: *mut u8,
    resident: *mut u8,
) -> i32 {
    if ctx.is_null()
        || file_state.is_null()
        || scratch.is_null()
        || resident.is_null()
        || old_disks.is_null()
        || !(2..=MAX_CLUSTERS_MAPPED).contains(&n)
    {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let s = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let r = unsafe { slice::from_raw_parts_mut(resident, MAX_RECORD) };
    r.fill(0);
    let expected = unsafe { slice::from_raw_parts(old_disks, n) };
    let mut publish = || -> Res<()> {
        {
            let old = unsafe { cached_mapping(file_state) }?;
            if old.resident_len.is_some()
                || old.listed
                || old.compression_unit != 0
                || old.size == 0
                || old.initialized != old.size
            {
                return Err(EUCLEAN);
            }
            let (disks, count) = expand_runs(&old.runs)?;
            if count != n || disks.get(..count) != Some(expected) {
                return Err(EUCLEAN);
            }
        }
        let f = FileMapping::new(v, ctx, number, seq, s, r)?;
        if f.resident_len != Some(0)
            || f.listed
            || f.compression_unit != 0
            || f.size != 0
            || f.initialized != 0
            || f.runs.count != 0
            || f.runs.covered != 0
        {
            return Err(EUCLEAN);
        }
        let capacity = unsafe { file_state.cast::<CachedFile>().as_ref() }
            .ok_or(EINVAL)?
            .capacity;
        if capacity != MAX_RUNS {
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
            resident_len: Some(0),
            listed: false,
        };
        unsafe { file_state.cast::<CachedFile>().write(header) };
        Ok(())
    };
    match publish() {
        Ok(()) => 0,
        Err(e) => e,
    }
}

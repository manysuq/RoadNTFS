// SPDX-License-Identifier: GPL-2.0-only
//! Experimental truncate-to-zero of one already allocated ordinary cluster.
//! Convert to empty resident DATA before freeing its bit. Full immutable
//! data witness remains in both log pictures, never written live.
#![cfg_attr(test, allow(dead_code))]
use super::grow_one::existing_one;
use super::*;

pub(crate) const FREE_BLOCKS: usize = 5;
pub(crate) const FREE_BYTES: usize = FREE_BLOCKS * 4096;

fn plan(p: AllocationPlacement) -> [u64; FREE_BLOCKS] {
    [
        p.dirty.disk,
        p.target.disk,
        p.parent.disk,
        p.bitmap.disk,
        p.data,
    ]
}

pub(super) fn replace_data_empty(record: &mut [u8], attr_at: usize) -> Res<()> {
    let a = data_attr(record)?.ok_or(EUCLEAN)?;
    let checked_at = (a.raw.as_ptr() as usize)
        .checked_sub(record.as_ptr() as usize)
        .ok_or(EIO)?;
    if checked_at != attr_at || a.resident || a.named || a.flags != 0 {
        return Err(EUCLEAN);
    }
    let old_len = a.raw.len();
    let instance = u16_at(a.raw, 14)?;
    let used = u32_at(record, 24)? as usize;
    let allocated = u32_at(record, 28)? as usize;
    let old_end = attr_at.checked_add(old_len).ok_or(OVERFLOW)?;
    let new_end = attr_at.checked_add(24).ok_or(OVERFLOW)?;
    if old_len < 64 || used > allocated || allocated > record.len() || old_end > used {
        return Err(EUCLEAN);
    }
    let new_used = used
        .checked_sub(old_len)
        .and_then(|x| x.checked_add(24))
        .ok_or(OVERFLOW)?;
    let tail = used.checked_sub(old_end).ok_or(EUCLEAN)?;
    for i in 0..tail {
        let val = *record.get(old_end + i).ok_or(EIO)?;
        *record.get_mut(new_end + i).ok_or(EIO)? = val;
    }
    record.get_mut(new_used..used).ok_or(EIO)?.fill(0);
    if put_resident(record, attr_at, DATA, instance, 0, &[])? != new_end {
        return Err(EUCLEAN);
    }
    p32(record, 24, u32::try_from(new_used).map_err(|_| OVERFLOW)?)?;
    Ok(())
}

fn mutate_free(
    v: &Volume,
    p: AllocationPlacement,
    number: u64,
    seq: u16,
    parent_number: u64,
    parent_seq: u16,
    time: u64,
    blocks: &mut [u8],
) -> Res<()> {
    if blocks.len() != FREE_BYTES {
        return Err(EINVAL);
    }
    let (dirty, rest) = blocks.split_at_mut(4096);
    let (target, rest) = rest.split_at_mut(4096);
    let (parent, rest) = rest.split_at_mut(4096);
    let (bitmap, _immutable_data) = rest.split_at_mut(4096);
    let record = block_record(v, p.target, target)?;
    fixup(record)?;
    let old = existing_one(v, record, seq)?;
    let id = old.id;
    if old.disk != p.data || id.parent != parent_number || id.parent_seq != parent_seq {
        return Err(EUCLEAN);
    }
    let bit = bitmap.get_mut(p.bitmap.inner).ok_or(EIO)?;
    if *bit & p.bitmap.mask == 0 {
        return Err(EUCLEAN);
    }
    *bit &= !p.bitmap.mask;
    // Keep old data bytes untouched, not a secure erase. Old files' stale
    // unallocated bytes never become visible through later promotion.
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

pub(crate) fn prepare_free(
    v: &Volume,
    ctx: *mut c_void,
    j: &journal::Desc,
    number: u64,
    seq: u16,
    time: u64,
    blocks: &mut [u8],
    scratch: &mut [u8],
) -> Res<(u64, u16, [u64; FREE_BLOCKS])> {
    if blocks.len() != FREE_BYTES || scratch.len() != MAX_RECORD {
        return Err(EINVAL);
    }
    let old = existing_one(v, v.record(ctx, number, scratch)?, seq)?;
    let id = old.id;
    let bitmap = volume_bitmap(v, ctx, scratch)?;
    let p = allocation_placement(v, j, &bitmap, id.parent, number, old.disk / CLUSTER)?;
    let pl = plan(p);
    for (disk, b) in pl.iter().zip(blocks.chunks_exact_mut(4096)) {
        disk_read(ctx, v.geometry.volume_bytes, *disk, b)?;
    }
    audit_run(
        v,
        ctx,
        &bitmap,
        p,
        Some(number),
        Some(AuditOverlay::free(p, blocks)),
        scratch,
    )?;
    mutate_free(v, p, number, seq, id.parent, id.parent_seq, time, blocks)?;
    Ok((id.parent, id.parent_seq, pl))
}

#[cfg(not(test))]
pub(crate) fn recover_free(
    v: &Volume,
    ctx: *mut c_void,
    j: &journal::Journal,
    io: &mut KernelJournalIo,
    work: &mut [u8],
    scratch: &mut [u8],
    current: &mut [u8],
) -> Res<[u64; FREE_BLOCKS]> {
    use journal::Io;
    let h = j.header;
    let bitmap = volume_bitmap(v, ctx, scratch)?;
    let disk = h.items.get(4).ok_or(EIO)?.target;
    if disk % CLUSTER != 0 {
        return Err(EUCLEAN);
    }
    let p = allocation_placement(
        v,
        &j.desc,
        &bitmap,
        h.offset,
        h.target_number,
        disk / CLUSTER,
    )?;
    let pl = plan(p);
    j.compare_plan(&pl)?;
    let area = work.get_mut(..2 * FREE_BYTES).ok_or(EINVAL)?;
    let (old, new) = area.split_at_mut(FREE_BYTES);
    if scratch.len() != MAX_RECORD || current.len() != MAX_RECORD {
        return Err(EINVAL);
    }
    for i in 0..FREE_BLOCKS {
        let at = i.checked_mul(4096).ok_or(OVERFLOW)?;
        let end = at.checked_add(4096).ok_or(OVERFLOW)?;
        let a = old.get_mut(at..end).ok_or(EIO)?;
        let b = new.get_mut(at..end).ok_or(EIO)?;
        j.read_old(io, i, a)?;
        j.read_new(io, i, b)?;
        io.read(*pl.get(i).ok_or(EIO)?, current)?;
        if (h.committed() && i != 0 && current != b) || (i == 4 && (a != b || current != a)) {
            return Err(EUCLEAN);
        }
        for k in 0..4096 {
            let c = current.get(k).ok_or(EIO)?;
            if c != a.get(k).ok_or(EIO)? && c != b.get(k).ok_or(EIO)? {
                return Err(EUCLEAN);
            }
        }
    }
    audit_run(
        v,
        ctx,
        &bitmap,
        p,
        Some(h.target_number),
        Some(AuditOverlay::free(p, old)),
        scratch,
    )?;
    scratch.copy_from_slice(bytes(new, 4096, 4096)?);
    let rec = block_record(v, p.target, scratch)?;
    fixup(rec)?;
    let id = strict_identity(rec, h.target_sequence)?;
    if resident_value(rec, h.target_sequence)?.1 != 0
        || id.parent != h.offset
        || id.parent_seq as u64 != h.length
    {
        return Err(EUCLEAN);
    }
    let time = u64_at(rec, id.si_at.checked_add(8).ok_or(OVERFLOW)?)?;
    mutate_free(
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
    Ok(pl)
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_free_prepare(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *const c_void,
    number: u64,
    seq: u16,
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
    let b = unsafe { slice::from_raw_parts_mut(blocks, FREE_BYTES) };
    let s = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let out = unsafe { slice::from_raw_parts_mut(caller_plan, FREE_BLOCKS) };
    match prepare_free(v, ctx, &j.desc, number, seq, time, b, s) {
        Ok((n, ps, pl)) => {
            unsafe {
                parent.write(n);
                parent_seq.write(ps)
            };
            out.copy_from_slice(&pl);
            0
        }
        Err(e) => e,
    }
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_free_commit(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *mut c_void,
    number: u64,
    seq: u16,
    parent: u64,
    parent_seq: u16,
    new_blocks: *const u8,
    caller_plan: *const u64,
    scratch: *mut u8,
    workspace_len: usize,
) -> i32 {
    if ctx.is_null() || new_blocks.is_null() || caller_plan.is_null() || scratch.is_null() {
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
    let b = unsafe { slice::from_raw_parts(new_blocks, FREE_BYTES) };
    let caller = unsafe { slice::from_raw_parts(caller_plan, FREE_BLOCKS) };
    let work_len = match small_metadata_workspace_len(FREE_BLOCKS, workspace_len) {
        Ok(size) => size,
        Err(e) => return e,
    };
    // SAFETY: C owns the separate bounded heap allocation and supplies
    // exactly one block (serial) or count+1 blocks (opt-in batch).
    let work = unsafe { slice::from_raw_parts_mut(scratch, work_len) };
    let mut commit = || -> Res<()> {
        let s = work.get_mut(..MAX_RECORD).ok_or(EINVAL)?;
        let old = existing_one(v, v.record(ctx, number, s)?, seq)?;
        if old.id.parent != parent || old.id.parent_seq != parent_seq {
            return Err(EUCLEAN);
        }
        let bitmap = volume_bitmap(v, ctx, s)?;
        let p = allocation_placement(v, &j.desc, &bitmap, parent, number, old.disk / CLUSTER)?;
        let pl = plan(p);
        if pl != caller {
            return Err(EUCLEAN);
        }
        audit_run(v, ctx, &bitmap, p, Some(number), None, s)?;
        // Immutable data witness has no write in the transaction. Recheck
        // exact source bytes immediately before log publication as well.
        disk_read(ctx, v.geometry.volume_bytes, p.data, s)?;
        if s != bytes(b, 4 * 4096, 4096)? {
            return Err(EUCLEAN);
        }
        let mut io = KernelJournalIo {
            ctx,
            limit: v.geometry.volume_bytes,
        };
        j.transact_free_one(&mut io, number, seq, parent, parent_seq, &pl, b, work)
    };
    match commit() {
        Ok(()) => 0,
        Err(e) => e,
    }
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_free_refresh(
    ctx: *mut c_void,
    state: *const c_void,
    file_state: *mut c_void,
    number: u64,
    seq: u16,
    scratch: *mut u8,
    resident: *mut u8,
) -> i32 {
    if ctx.is_null() || file_state.is_null() || scratch.is_null() || resident.is_null() {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let s = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let r = unsafe { slice::from_raw_parts_mut(resident, MAX_RECORD) };
    r.fill(0);
    match FileMapping::new(v, ctx, number, seq, s, r) {
        Ok(f)
            if f.resident_len == Some(0)
                && !f.listed
                && f.compression_unit == 0
                && f.size == 0
                && f.initialized == 0
                && f.runs.count == 0
                && f.runs.covered == 0 =>
        {
            let old = match unsafe { cached_mapping(file_state) } {
                Ok(x) => x, Err(e) => return e,
            };
            if old.resident_len.is_some() || old.listed || old.compression_unit != 0 ||
                old.runs.count != 1 || old.runs.covered != CLUSTER {
                return EUCLEAN;
            }
            let capacity = unsafe { file_state.cast::<CachedFile>().as_ref() }.map_or(0, |h| h.capacity);
            if capacity != MAX_RUNS { return EUCLEAN; }
            let h = CachedFile {
                size: 0, initialized: 0, compression_unit: 0, covered: 0,
                count: 0, capacity, resident_len: Some(0), listed: false,
            };
            unsafe { file_state.cast::<CachedFile>().write(h) };
            0
        }
        Ok(_) => EUCLEAN,
        Err(e) => e,
    }
}

// SPDX-License-Identifier: GPL-2.0-only
//! Experimental lifecycle for the larger ordinary allocation writer.
//! Kind47 positive retained-size change or tail release; kind48 full
//! zero truncate. Old map 5..12 clusters. One changed native bitmap
//! block (or immutable bitmap witness for same-count size change).
//! All data/free/mapping/namespace metadata is one undo transaction.
#![cfg_attr(test, allow(dead_code))]
use super::free_one::replace_data_empty;
use super::grow_bulk::encode_bulk;
#[cfg(not(test))]
use super::mapped::expand_runs_bounded;
use super::mapped::{existing_mapped_bulk, MAX_BULK_CLUSTERS};
use super::*;

pub(crate) const MAX_LARGE_BLOCKS: usize = MAX_BULK_CLUSTERS + 4;
fn retained_count(size: u64) -> Res<usize> {
    if size == 0 {
        return Ok(0);
    }
    usize::try_from((size - 1) / CLUSTER + 1).map_err(|_| OVERFLOW)
}
#[derive(Clone, Copy)]
struct LargePlacement {
    p: AllocationPlacement,
    disks: [u64; MAX_BULK_CLUSTERS],
    bits: [BitmapBlock; MAX_BULK_CLUSTERS],
    old_count: usize,
    keep: usize,
}
impl LargePlacement {
    fn plan(self) -> Res<([u64; MAX_LARGE_BLOCKS], usize)> {
        let n = self.old_count;
        if !(5..=MAX_BULK_CLUSTERS).contains(&n) || self.keep > n {
            return Err(EUCLEAN);
        }
        let mut out = [0u64; MAX_LARGE_BLOCKS];
        *out.first_mut().ok_or(EIO)? = self.p.dirty.disk;
        out.get_mut(1..n + 1)
            .ok_or(EIO)?
            .copy_from_slice(self.disks.get(..n).ok_or(EIO)?);
        *out.get_mut(n + 1).ok_or(EIO)? = self.p.bitmap.disk;
        *out.get_mut(n + 2).ok_or(EIO)? = self.p.target.disk;
        *out.get_mut(n + 3).ok_or(EIO)? = self.p.parent.disk;
        let count = n.checked_add(4).ok_or(OVERFLOW)?;
        for (i, d) in out.get(..count).ok_or(EIO)?.iter().enumerate() {
            if out.get(..i).ok_or(EIO)?.contains(d) {
                return Err(EUCLEAN);
            }
        }
        Ok((out, count))
    }
    fn claims(self, number: u64) -> Res<([DataClaim; MAX_BULK_CLUSTERS], usize)> {
        let mut out = [DataClaim {
            disk: 0,
            owner: None,
        }; MAX_BULK_CLUSTERS];
        for (i, d) in self
            .disks
            .get(..self.old_count)
            .ok_or(EIO)?
            .iter()
            .enumerate()
        {
            *out.get_mut(i).ok_or(EIO)? = DataClaim {
                disk: *d,
                owner: Some(number),
            };
        }
        Ok((out, self.old_count))
    }
}
fn placement(
    v: &Volume,
    j: &journal::Desc,
    b: &BitmapMap,
    parent: u64,
    number: u64,
    disks: &[u64],
    keep: usize,
) -> Res<LargePlacement> {
    if !(5..=MAX_BULK_CLUSTERS).contains(&disks.len()) || keep > disks.len() {
        return Err(EOPNOTSUPP);
    }
    let anchor = if keep == disks.len() { 0 } else { keep };
    let released = *disks.get(anchor).ok_or(EIO)?;
    if released % CLUSTER != 0 {
        return Err(EUCLEAN);
    }
    let p = allocation_placement(v, j, b, parent, number, released / CLUSTER)?;
    let mut bits = [p.bitmap; MAX_BULK_CLUSTERS];
    let mut saved = [0u64; MAX_BULK_CLUSTERS];
    for (i, d) in disks.iter().enumerate() {
        if d % CLUSTER != 0 || disks.get(..i).ok_or(EIO)?.contains(d) {
            return Err(EUCLEAN);
        }
        let place = allocation_placement(v, j, b, parent, number, d / CLUSTER)?;
        if i >= keep && place.bitmap.disk != p.bitmap.disk {
            return Err(EOPNOTSUPP);
        }
        *bits.get_mut(i).ok_or(EIO)? = place.bitmap;
        *saved.get_mut(i).ok_or(EIO)? = *d;
    }
    Ok(LargePlacement {
        p,
        disks: saved,
        bits,
        old_count: disks.len(),
        keep,
    })
}

// Preserve attribute instance and checked record tail, canonical mapping
// pairs for retained physical prefix (possibly fragmented or one cluster).
fn replace_prefix(
    record: &mut [u8],
    attr_at: usize,
    old_n: usize,
    disks: &[u64],
    new_size: u64,
) -> Res<()> {
    if !(5..=MAX_BULK_CLUSTERS).contains(&old_n)
        || disks.is_empty()
        || disks.len() >= old_n
        || retained_count(new_size)? != disks.len()
    {
        return Err(EOPNOTSUPP);
    }
    let a = data_attr(record)?.ok_or(EUCLEAN)?;
    let at = (a.raw.as_ptr() as usize)
        .checked_sub(record.as_ptr() as usize)
        .ok_or(EIO)?;
    if at != attr_at
        || a.resident
        || a.named
        || a.flags != 0
        || u64_at(a.raw, 40)? != old_n as u64 * CLUSTER
    {
        return Err(EUCLEAN);
    }
    let old_len = a.raw.len();
    let instance = u16_at(a.raw, 14)?;
    let used = u32_at(record, 24)? as usize;
    let allocated = u32_at(record, 28)? as usize;
    let old_end = at.checked_add(old_len).ok_or(OVERFLOW)?;
    if used > allocated || allocated > record.len() || old_end > used {
        return Err(EUCLEAN);
    }
    let mut pairs = [0u8; 144];
    let len = encode_bulk(disks, &mut pairs)?;
    let new_len = align8(64usize.checked_add(len).ok_or(OVERFLOW)?)?;
    let new_end = at.checked_add(new_len).ok_or(OVERFLOW)?;
    let new_used = used
        .checked_sub(old_len)
        .and_then(|x| x.checked_add(new_len))
        .ok_or(OVERFLOW)?;
    if new_used > allocated {
        return Err(ENOSPC);
    }
    let tail = used.checked_sub(old_end).ok_or(EIO)?;
    if new_end >= old_end {
        for i in (0..tail).rev() {
            let val = *record
                .get(old_end.checked_add(i).ok_or(OVERFLOW)?)
                .ok_or(EIO)?;
            *record
                .get_mut(new_end.checked_add(i).ok_or(OVERFLOW)?)
                .ok_or(EIO)? = val;
        }
    } else {
        for i in 0..tail {
            let val = *record
                .get(old_end.checked_add(i).ok_or(OVERFLOW)?)
                .ok_or(EIO)?;
            *record
                .get_mut(new_end.checked_add(i).ok_or(OVERFLOW)?)
                .ok_or(EIO)? = val;
        }
        record.get_mut(new_used..used).ok_or(EIO)?.fill(0);
    }
    let a = record.get_mut(at..new_end).ok_or(EIO)?;
    a.fill(0);
    p32(a, 0, DATA)?;
    p32(a, 4, u32::try_from(new_len).map_err(|_| OVERFLOW)?)?;
    *a.get_mut(8).ok_or(EIO)? = 1;
    p16(a, 14, instance)?;
    p64(a, 24, disks.len().checked_sub(1).ok_or(EIO)? as u64)?;
    p16(a, 32, 64)?;
    p64(a, 40, disks.len() as u64 * CLUSTER)?;
    p64(a, 48, new_size)?;
    p64(a, 56, new_size)?;
    put(a, 64, pairs.get(..len).ok_or(EIO)?)?;
    p32(record, 24, u32::try_from(new_used).map_err(|_| OVERFLOW)?)?;
    Ok(())
}

fn mutate_large(
    v: &Volume,
    place: LargePlacement,
    number: u64,
    seq: u16,
    parent_number: u64,
    parent_seq: u16,
    new_size: u64,
    off: u64,
    input: &[u8],
    time: u64,
    blocks: &mut [u8],
) -> Res<()> {
    let n = place.old_count;
    let keep = place.keep;
    if blocks.len() != (n + 4) * 4096 || retained_count(new_size)? != keep || keep > n {
        return Err(EINVAL);
    }
    let p = place.p;
    let (dirty, rest) = blocks.split_at_mut(4096);
    let (data, rest) = rest.split_at_mut(n * 4096);
    let (bitmap, rest) = rest.split_at_mut(4096);
    let (target, parent) = rest.split_at_mut(4096);
    let rec = block_record(v, p.target, target)?;
    fixup(rec)?;
    let old = existing_mapped_bulk(v, rec, seq)?;
    let id = old.id;
    if old.disks()? != place.disks.get(..n).ok_or(EIO)?
        || id.parent != parent_number
        || id.parent_seq != parent_seq
        || (keep < n && new_size >= old.size)
    {
        return Err(EOPNOTSUPP);
    }
    let end = off.checked_add(input.len() as u64).ok_or(OVERFLOW)?;
    if input.is_empty() {
        if off != 0 {
            return Err(EOPNOTSUPP);
        }
    } else if keep != n || new_size <= old.size || end != new_size {
        return Err(EOPNOTSUPP);
    }
    for b in place.bits.get(keep..n).ok_or(EIO)? {
        let bit = bitmap.get_mut(b.inner).ok_or(EIO)?;
        if *bit & b.mask == 0 {
            return Err(EUCLEAN);
        }
        *bit &= !b.mask;
    }
    // Zero new EOF slack only in retained final cluster. Released suffix
    // remains immutable physical old data, checked and never written.
    if keep > 0 {
        data.get_mut(usize::try_from(new_size.min(old.size)).map_err(|_| OVERFLOW)?..keep * 4096)
            .ok_or(EIO)?
            .fill(0);
        put(data, usize::try_from(off).map_err(|_| OVERFLOW)?, input)?;
    }
    let mut old_key = [0u8; MAX_FN];
    let mut new_key = [0u8; MAX_FN];
    let key = bytes(rec, id.key_at, id.key_len)?;
    put(&mut old_key, 0, key)?;
    put(&mut new_key, 0, key)?;
    p64(&mut new_key, 16, time)?;
    p64(&mut new_key, 24, time)?;
    p64(&mut new_key, 40, keep as u64 * CLUSTER)?;
    p64(&mut new_key, 48, new_size)?;
    let key = new_key.get(..id.key_len).ok_or(EIO)?;
    put(rec, id.key_at, key)?;
    p64(rec, id.si_at.checked_add(8).ok_or(OVERFLOW)?, time)?;
    p64(rec, id.si_at.checked_add(16).ok_or(OVERFLOW)?, time)?;
    let disks = place.disks.get(..keep).ok_or(EIO)?;
    if keep == 0 {
        replace_data_empty(rec, old.attr_at)?;
        let empty = strict_identity(rec, seq)?;
        if resident_value(rec, seq)?.1 != 0
            || empty.parent != parent_number
            || empty.parent_seq != parent_seq
        {
            return Err(EUCLEAN);
        }
    } else {
        if keep < n {
            replace_prefix(rec, old.attr_at, n, disks, new_size)?;
        } else {
            // Same physical mapping; leave mapping pairs and instance
            // byte-identical, alter only initialized and logical size.
            p64(rec, old.attr_at.checked_add(48).ok_or(OVERFLOW)?, new_size)?;
            p64(rec, old.attr_at.checked_add(56).ok_or(OVERFLOW)?, new_size)?;
        }
        let mapped = existing_mapped_bulk(v, rec, seq)?;
        if mapped.size != new_size || mapped.disks()? != disks {
            return Err(EUCLEAN);
        }
    }
    seal_usa(rec)?;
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

fn validate_size(n: usize, new_size: u64, off: u64, len: usize) -> Res<usize> {
    let keep = retained_count(new_size)?;
    if !(5..=MAX_BULK_CLUSTERS).contains(&n) || keep > n || len > n * 4096 || off > new_size {
        return Err(EOPNOTSUPP);
    }
    let end = off.checked_add(len as u64).ok_or(OVERFLOW)?;
    if len == 0 {
        if off != 0 {
            return Err(EOPNOTSUPP);
        }
    } else if keep != n || end != new_size {
        return Err(EOPNOTSUPP);
    }
    Ok(keep)
}
pub(crate) fn prepare_large(
    v: &Volume,
    ctx: *mut c_void,
    j: &journal::Desc,
    number: u64,
    seq: u16,
    n: usize,
    new_size: u64,
    off: u64,
    input: &[u8],
    time: u64,
    blocks: &mut [u8],
    scratch: &mut [u8],
) -> Res<(u64, u16, [u64; MAX_LARGE_BLOCKS], usize)> {
    let keep = validate_size(n, new_size, off, input.len())?;
    if blocks.len() != (n + 4) * 4096 || scratch.len() != MAX_RECORD {
        return Err(EINVAL);
    }
    let old = existing_mapped_bulk(v, v.record(ctx, number, scratch)?, seq)?;
    if old.count != n {
        return Err(EUCLEAN);
    }
    let id = old.id;
    let b = volume_bitmap(v, ctx, scratch)?;
    let p = placement(v, j, &b, id.parent, number, old.disks()?, keep)?;
    let (pl, count) = p.plan()?;
    let plan = pl.get(..count).ok_or(EIO)?;
    for (d, b) in plan.iter().zip(blocks.chunks_exact_mut(4096)) {
        disk_read(ctx, v.geometry.volume_bytes, *d, b)?;
    }
    let (claims, count) = p.claims(number)?;
    audit_claims_large(
        v,
        ctx,
        &b,
        p.p,
        claims.get(..count).ok_or(EIO)?,
        Some(AuditOverlay::tail(p.p, blocks, n)),
        scratch,
    )?;
    mutate_large(
        v,
        p,
        number,
        seq,
        id.parent,
        id.parent_seq,
        new_size,
        off,
        input,
        time,
        blocks,
    )?;
    Ok((id.parent, id.parent_seq, pl, plan.len()))
}

#[cfg(not(test))]
#[inline(never)]
pub(crate) fn recover_large(
    v: &Volume,
    ctx: *mut c_void,
    j: &journal::Journal,
    io: &mut KernelJournalIo,
    work: &mut [u8],
    scratch: &mut [u8],
    current: &mut [u8],
) -> Res<([u64; MAX_LARGE_BLOCKS], usize)> {
    use journal::Io;
    let h = j.header;
    let n = h.count.checked_sub(4).ok_or(EUCLEAN)?;
    let keep = validate_size(n, h.argument, h.write_offset, h.write_length as usize)?;
    if (h.kind == journal::KIND_BULK_FREE) != (keep == 0) {
        return Err(EUCLEAN);
    }
    let mut disks = [0u64; MAX_BULK_CLUSTERS];
    for (dst, item) in disks
        .get_mut(..n)
        .ok_or(EIO)?
        .iter_mut()
        .zip(h.items.get(1..n + 1).ok_or(EIO)?)
    {
        *dst = item.target;
    }
    let b = volume_bitmap(v, ctx, scratch)?;
    let p = placement(
        v,
        &j.desc,
        &b,
        h.offset,
        h.target_number,
        disks.get(..n).ok_or(EIO)?,
        keep,
    )?;
    let (pl, count) = p.plan()?;
    let plan = pl.get(..count).ok_or(EIO)?;
    j.compare_plan(plan)?;
    let total = count.checked_mul(4096).ok_or(OVERFLOW)?;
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
        let witness = (i > keep && i <= n) || (keep == n && i == n + 1);
        if (h.committed() && i != 0 && current != c) || (witness && (a != c || current != a)) {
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
    audit_claims_large(
        v,
        ctx,
        &b,
        p.p,
        claims.get(..count).ok_or(EIO)?,
        Some(AuditOverlay::tail(p.p, old, n)),
        scratch,
    )?;
    scratch.copy_from_slice(bytes(new, (n + 2) * 4096, 4096)?);
    let rec = block_record(v, p.p.target, scratch)?;
    fixup(rec)?;
    let id = if keep == 0 {
        let id = strict_identity(rec, h.target_sequence)?;
        if resident_value(rec, h.target_sequence)?.1 != 0 {
            return Err(EUCLEAN);
        }
        id
    } else {
        let m = existing_mapped_bulk(v, rec, h.target_sequence)?;
        if m.size != h.argument || m.disks()? != disks.get(..keep).ok_or(EIO)? {
            return Err(EUCLEAN);
        }
        m.id
    };
    if id.parent != h.offset || id.parent_seq as u64 != h.length {
        return Err(EUCLEAN);
    }
    let time = u64_at(rec, id.si_at.checked_add(8).ok_or(OVERFLOW)?)?;
    let off = usize::try_from(h.write_offset).map_err(|_| OVERFLOW)?;
    let input = bytes(bytes(new, 4096, n * 4096)?, off, h.write_length as usize)?;
    mutate_large(
        v,
        p,
        h.target_number,
        h.target_sequence,
        h.offset,
        h.length as u16,
        h.argument,
        h.write_offset,
        input,
        time,
        old,
    )?;
    if old != new {
        return Err(EUCLEAN);
    }
    Ok((pl, plan.len()))
}

#[cfg(not(test))]
fn old_cache_exact(file_state: *const c_void, old: &mapped::MappedN<MAX_BULK_CLUSTERS>) -> Res<()> {
    let cache = unsafe { cached_mapping(file_state) }?;
    let capacity = unsafe { file_state.cast::<CachedFile>().as_ref() }
        .ok_or(EINVAL)?
        .capacity;
    if capacity != MAX_RUNS
        || cache.resident_len.is_some()
        || cache.listed
        || cache.compression_unit != 0
        || cache.size != old.size
        || cache.initialized != old.size
    {
        return Err(EUCLEAN);
    }
    let (disks, n) = expand_runs_bounded::<MAX_BULK_CLUSTERS, _>(&cache.runs)?;
    if disks.get(..n).ok_or(EIO)? != old.disks()? {
        return Err(EUCLEAN);
    }
    Ok(())
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_large_prepare(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *const c_void,
    file_state: *const c_void,
    number: u64,
    seq: u16,
    n: usize,
    new_size: u64,
    off: u64,
    len: usize,
    input: *const u8,
    time: u64,
    blocks: *mut u8,
    scratch: *mut u8,
    parent: *mut u64,
    parent_seq: *mut u16,
    caller_plan: *mut u64,
) -> i32 {
    if ctx.is_null()
        || file_state.is_null()
        || blocks.is_null()
        || scratch.is_null()
        || parent.is_null()
        || parent_seq.is_null()
        || caller_plan.is_null()
        || (len != 0 && input.is_null())
    {
        return EINVAL;
    }
    if let Err(e) = validate_size(n, new_size, off, len) {
        return e;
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
    let input = if len == 0 {
        &[]
    } else {
        unsafe { slice::from_raw_parts(input, len) }
    };
    let b = unsafe { slice::from_raw_parts_mut(blocks, (n + 4) * 4096) };
    let s = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let out = unsafe { slice::from_raw_parts_mut(caller_plan, n + 4) };
    let mut preflight = || -> Res<()> {
        let old = existing_mapped_bulk(v, v.record(ctx, number, s)?, seq)?;
        if old.count != n {
            return Err(EUCLEAN);
        }
        old_cache_exact(file_state, &old)
    };
    if let Err(e) = preflight() {
        return e;
    }
    match prepare_large(
        v, ctx, &j.desc, number, seq, n, new_size, off, input, time, b, s,
    ) {
        Ok((num, ps, pl, count)) => {
            unsafe {
                parent.write(num);
                parent_seq.write(ps);
            }
            if let Some(plan) = pl.get(..count) {
                if plan.len() != out.len() {
                    return EIO;
                }
                out.copy_from_slice(plan);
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
pub(crate) unsafe extern "C" fn rntfs_large_commit(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *mut c_void,
    number: u64,
    seq: u16,
    parent: u64,
    parent_seq: u16,
    n: usize,
    new_size: u64,
    off: u64,
    len: usize,
    new_blocks: *const u8,
    caller_plan: *const u64,
    scratch: *mut u8,
    workspace_len: usize,
    attempted: *mut u8,
) -> i32 {
    if ctx.is_null()
        || new_blocks.is_null()
        || caller_plan.is_null()
        || scratch.is_null()
        || attempted.is_null()
    {
        return EINVAL;
    }
    let keep = match validate_size(n, new_size, off, len) {
        Ok(k) => k,
        Err(e) => return e,
    };
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let Some(j) = (unsafe { storage.cast::<journal::Journal>().as_mut() }) else {
        return EINVAL;
    };
    if j.header.pending() {
        return EUCLEAN;
    }
    let blocks = unsafe { slice::from_raw_parts(new_blocks, (n + 4) * 4096) };
    let caller = unsafe { slice::from_raw_parts(caller_plan, n + 4) };
    let batch_len = match journal::metadata_workspace_bytes(n + 4) {
        Ok(v) => v,
        Err(e) => return e,
    };
    if workspace_len != MAX_RECORD && workspace_len != batch_len {
        return EINVAL;
    }
    // SAFETY: C allocates either exactly the one-block scratch or bounded
    // (n+5) block heap workspace and supplies its size before any commit.
    let work = unsafe { slice::from_raw_parts_mut(scratch, workspace_len) };
    let mut commit = || -> Res<()> {
        let s = work.get_mut(..MAX_RECORD).ok_or(EINVAL)?;
        let old = existing_mapped_bulk(v, v.record(ctx, number, s)?, seq)?;
        if old.count != n || old.id.parent != parent || old.id.parent_seq != parent_seq {
            return Err(EUCLEAN);
        }
        let b = volume_bitmap(v, ctx, s)?;
        let p = placement(v, &j.desc, &b, parent, number, old.disks()?, keep)?;
        let (pl, count) = p.plan()?;
        let plan = pl.get(..count).ok_or(EIO)?;
        if plan != caller {
            return Err(EUCLEAN);
        }
        let (claims, count) = p.claims(number)?;
        audit_claims_large(v, ctx, &b, p.p, claims.get(..count).ok_or(EIO)?, None, s)?;
        let mut io = KernelJournalIo {
            ctx,
            limit: v.geometry.volume_bytes,
        };
        unsafe {
            attempted.write(1);
        }
        j.transact_namespace(
            &mut io,
            if keep == 0 {
                journal::KIND_BULK_FREE
            } else {
                journal::KIND_BULK_RESIZE
            },
            number,
            seq,
            parent,
            parent_seq,
            new_size,
            off,
            u32::try_from(len).map_err(|_| OVERFLOW)?,
            plan,
            blocks,
            work,
        )
    };
    match commit() {
        Ok(()) => 0,
        Err(e) => e,
    }
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_large_refresh(
    ctx: *mut c_void,
    state: *const c_void,
    file_state: *mut c_void,
    number: u64,
    seq: u16,
    n: usize,
    new_size: u64,
    disks: *const u64,
    scratch: *mut u8,
    resident: *mut u8,
) -> i32 {
    if ctx.is_null()
        || file_state.is_null()
        || scratch.is_null()
        || resident.is_null()
        || disks.is_null()
    {
        return EINVAL;
    }
    let keep = match validate_size(n, new_size, 0, 0) {
        Ok(k) => k,
        Err(e) => return e,
    };
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let s = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let r = unsafe { slice::from_raw_parts_mut(resident, MAX_RECORD) };
    r.fill(0);
    let expected = unsafe { slice::from_raw_parts(disks, n) };
    let mut publish = || -> Res<()> {
        let f = FileMapping::new(v, ctx, number, seq, s, r)?;
        if f.size != new_size {
            return Err(EUCLEAN);
        }
        if keep > 0 {
            return unsafe {
                mapped::publish_bulk_mapping(
                    file_state,
                    &f,
                    expected,
                    expected.get(..keep).ok_or(EIO)?,
                )
            };
        }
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
            let (disks, count) = expand_runs_bounded::<MAX_BULK_CLUSTERS, _>(&old.runs)?;
            if count != n || disks.get(..count).ok_or(EIO)? != expected {
                return Err(EUCLEAN);
            }
        }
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
        unsafe {
            file_state.cast::<CachedFile>().write(header);
        }
        Ok(())
    };
    match publish() {
        Ok(()) => 0,
        Err(e) => e,
    }
}

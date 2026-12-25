// SPDX-License-Identifier: GPL-2.0-only
//! Experimental direct ordinary resident -> 2..12 contiguous clusters
//! (kind55), one bitmap block and one undo transaction, no separately
//! committed intermediate promotion. Old resident DATA bytes copied and
//! preserved; every newly exposed physical byte initialized.
#![cfg_attr(test, allow(dead_code))]
use super::grow_bulk::{
    candidate_disks, encode_bulk, placement_bulk, BulkPlacement, MAX_BULK_BLOCKS, MAX_BULK_SIZE,
};
#[cfg(not(test))]
use super::mapped::expand_runs_bounded;
use super::mapped::{existing_mapped_bulk, MAX_BULK_CLUSTERS};
use super::*;

fn promoted_count(size: u64) -> Res<usize> {
    if !(CLUSTER + 1..=MAX_BULK_SIZE).contains(&size) {
        return Err(EOPNOTSUPP);
    }
    let n = usize::try_from((size - 1) / CLUSTER + 1).map_err(|_| OVERFLOW)?;
    if !(2..=MAX_BULK_CLUSTERS).contains(&n) {
        return Err(EOPNOTSUPP);
    }
    Ok(n)
}
fn replace_resident_bulk(
    record: &mut [u8],
    attr_at: usize,
    old_len: usize,
    disks: &[u64],
    new_size: u64,
) -> Res<()> {
    if promoted_count(new_size)? != disks.len() {
        return Err(EOPNOTSUPP);
    }
    let used = u32_at(record, 24)? as usize;
    let allocated = u32_at(record, 28)? as usize;
    let old_end = attr_at.checked_add(old_len).ok_or(OVERFLOW)?;
    let old = bytes(record, attr_at, old_len)?;
    if u32_at(old, 0)? != DATA
        || old.get(8) != Some(&0)
        || old.get(9) != Some(&0)
        || u16_at(old, 12)? != 0
        || used > allocated
        || allocated > record.len()
        || old_end > used
    {
        return Err(EUCLEAN);
    }
    let instance = u16_at(old, 14)?;
    let mut pairs = [0u8; 144];
    let plen = encode_bulk(disks, &mut pairs)?;
    let new_len = align8(64usize.checked_add(plen).ok_or(OVERFLOW)?)?;
    let new_end = attr_at.checked_add(new_len).ok_or(OVERFLOW)?;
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
    let a = record.get_mut(attr_at..new_end).ok_or(EIO)?;
    a.fill(0);
    p32(a, 0, DATA)?;
    p32(a, 4, new_len as u32)?;
    *a.get_mut(8).ok_or(EIO)? = 1;
    p16(a, 14, instance)?;
    // Canonical contiguous physical suffix, actual VCN 0..n-1.
    p64(a, 24, disks.len() as u64 - 1)?;
    p16(a, 32, 64)?;
    p64(a, 40, disks.len() as u64 * CLUSTER)?;
    p64(a, 48, new_size)?;
    p64(a, 56, new_size)?;
    put(a, 64, pairs.get(..plen).ok_or(EIO)?)?;
    p32(record, 24, new_used as u32)?;
    Ok(())
}

fn mutate_promote(
    v: &Volume,
    place: BulkPlacement,
    spec: ResizeSpec<'_>,
    blocks: &mut [u8],
) -> Res<()> {
    let n = promoted_count(spec.new_size)?;
    if blocks.len() != (n + 4) * 4096 || place.old_count != 0 || place.new_count != n {
        return Err(EOPNOTSUPP);
    }
    let p = place.p;

    let (dirty, rest) = blocks.split_at_mut(4096);
    let (data, rest) = rest.split_at_mut(n * 4096);
    let (bitmap, rest) = rest.split_at_mut(4096);
    let (target, parent) = rest.split_at_mut(4096);
    let record = block_record(v, p.target, target)?;
    fixup(record)?;
    let id = strict_identity(record, spec.seq)?;
    if id.parent != spec.parent || id.parent_seq != spec.parent_seq {
        return Err(EUCLEAN);
    }
    let (old_at, old_size) = resident_value(record, spec.seq)?;
    if old_size as u64 > MAX_RESIDENT_SIZE {
        return Err(EOPNOTSUPP);
    }
    let end = spec
        .off
        .checked_add(spec.input.len() as u64)
        .ok_or(OVERFLOW)?;
    if (spec.input.is_empty() && spec.off != 0)
        || (!spec.input.is_empty()
            && (end > spec.new_size || spec.new_size != (old_size as u64).max(end)))
    {
        return Err(EOPNOTSUPP);
    }
    for loc in place.bits.get(..n).ok_or(EIO)? {
        if loc.disk != p.bitmap.disk {
            return Err(EUCLEAN);
        }
        let bit = bitmap.get_mut(loc.inner).ok_or(EIO)?;
        if *bit & loc.mask != 0 {
            return Err(EUCLEAN);
        }
        *bit |= loc.mask;
    }
    // Do not leak old free-cluster bytes, including final cluster slack.
    data.fill(0);
    put(data, 0, bytes(record, old_at, old_size)?)?;
    put(
        data,
        usize::try_from(spec.off).map_err(|_| OVERFLOW)?,
        spec.input,
    )?;
    let mut old_key = [0u8; MAX_FN];
    let mut new_key = [0u8; MAX_FN];
    let key = bytes(record, id.key_at, id.key_len)?;
    put(&mut old_key, 0, key)?;
    put(&mut new_key, 0, key)?;
    p64(&mut new_key, 16, spec.time)?;
    p64(&mut new_key, 24, spec.time)?;
    p64(&mut new_key, 40, n as u64 * CLUSTER)?;
    p64(&mut new_key, 48, spec.new_size)?;
    let key = new_key.get(..id.key_len).ok_or(EIO)?;
    put(record, id.key_at, key)?;
    p64(record, id.si_at.checked_add(8).ok_or(OVERFLOW)?, spec.time)?;
    p64(record, id.si_at.checked_add(16).ok_or(OVERFLOW)?, spec.time)?;
    let a = data_attr(record)?.ok_or(EUCLEAN)?;
    let attr = (a.raw.as_ptr() as usize)
        .checked_sub(record.as_ptr() as usize)
        .ok_or(EIO)?;
    let len = a.raw.len();
    let disks = place.disks.get(..n).ok_or(EIO)?;
    replace_resident_bulk(record, attr, len, disks, spec.new_size)?;
    let mapped = existing_mapped_bulk(v, record, spec.seq)?;
    if mapped.size != spec.new_size || mapped.disks()? != disks {
        return Err(EUCLEAN);
    }
    seal_usa(record)?;
    let par = block_record(v, p.parent, parent)?;
    fixup(par)?;
    replace_leaf_key(
        v,
        par,
        spec.parent,
        spec.parent_seq,
        spec.number,
        spec.seq,
        old_key.get(..id.key_len).ok_or(EIO)?,
        key,
    )?;
    seal_usa(par)?;
    set_dirty_record(v, p.dirty, dirty)
}

pub(crate) fn prepare_promote(
    v: &Volume,
    ctx: *mut c_void,
    j: &journal::Desc,
    number: u64,
    seq: u16,
    new_size: u64,
    off: u64,
    input: &[u8],
    time: u64,
    blocks: &mut [u8],
    scratch: &mut [u8],
) -> Res<(u64, u16, [u64; MAX_BULK_BLOCKS], usize)> {
    let n = promoted_count(new_size)?;
    if blocks.len() != (n + 4) * 4096
        || scratch.len() != MAX_RECORD
        || input.len() > n * 4096
        || off > new_size
    {
        return Err(EINVAL);
    }
    let rec = v.record(ctx, number, scratch)?;
    let id = strict_identity(rec, seq)?;
    if resident_value(rec, seq)?.1 as u64 > MAX_RESIDENT_SIZE {
        return Err(EOPNOTSUPP);
    }
    let b = volume_bitmap(v, ctx, scratch)?;
    let (ds, k) = candidate_disks(v, ctx, &b, &[], n, scratch)?;
    let p = placement_bulk(v, j, &b, id.parent, number, &[], ds.get(..k).ok_or(EIO)?)?;
    let (pl, count) = p.plan()?;
    let plan = pl.get(..count).ok_or(EIO)?;
    for (d, b) in plan.iter().zip(blocks.chunks_exact_mut(4096)) {
        disk_read(ctx, v.geometry.volume_bytes, *d, b)?;
    }
    let (claims, count) = p.claims(number)?;
    audit_claims_promote(
        v,
        ctx,
        &b,
        p.p,
        claims.get(..count).ok_or(EIO)?,
        Some(AuditOverlay::tail(p.p, blocks, n)),
        scratch,
    )?;
    mutate_promote(
        v,
        p,
        ResizeSpec {
            number,
            seq,
            parent: id.parent,
            parent_seq: id.parent_seq,
            new_size,
            off,
            input,
            time,
        },
        blocks,
    )?;
    Ok((id.parent, id.parent_seq, pl, plan.len()))
}

#[cfg(not(test))]
#[inline(never)]
pub(crate) fn recover_promote(
    v: &Volume,
    ctx: *mut c_void,
    j: &journal::Journal,
    io: &mut KernelJournalIo,
    work: &mut [u8],
    scratch: &mut [u8],
    current: &mut [u8],
) -> Res<([u64; MAX_BULK_BLOCKS], usize)> {
    use journal::Io;
    let h = j.header;
    let n = promoted_count(h.argument)?;
    if h.count != n + 4 {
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
    let p = placement_bulk(
        v,
        &j.desc,
        &b,
        h.offset,
        h.target_number,
        &[],
        disks.get(..n).ok_or(EIO)?,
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
        if h.committed() && i != 0 && current != c {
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
    audit_claims_promote(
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
    let map = existing_mapped_bulk(v, rec, h.target_sequence)?;
    if map.size != h.argument
        || map.disks()? != disks.get(..n).ok_or(EIO)?
        || map.id.parent != h.offset
        || map.id.parent_seq as u64 != h.length
    {
        return Err(EUCLEAN);
    }
    let time = u64_at(rec, map.id.si_at.checked_add(8).ok_or(OVERFLOW)?)?;
    let off = usize::try_from(h.write_offset).map_err(|_| OVERFLOW)?;
    let input = bytes(bytes(new, 4096, n * 4096)?, off, h.write_length as usize)?;
    mutate_promote(
        v,
        p,
        ResizeSpec {
            number: h.target_number,
            seq: h.target_sequence,
            parent: h.offset,
            parent_seq: h.length as u16,
            new_size: h.argument,
            off: h.write_offset,
            input,
            time,
        },
        old,
    )?;
    if old != new {
        return Err(EUCLEAN);
    }
    Ok((pl, plan.len()))
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_promote_bulk_prepare(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *const c_void,
    file_state: *const c_void,
    old_resident: *const u8,
    number: u64,
    seq: u16,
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
    let n = match promoted_count(new_size) {
        Ok(n) => n,
        Err(e) => return e,
    };
    if ctx.is_null()
        || file_state.is_null()
        || old_resident.is_null()
        || blocks.is_null()
        || scratch.is_null()
        || parent.is_null()
        || parent_seq.is_null()
        || caller_plan.is_null()
        || len > n * 4096
        || (len != 0 && input.is_null())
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
    let input = if len == 0 {
        &[]
    } else {
        unsafe { slice::from_raw_parts(input, len) }
    };
    let b = unsafe { slice::from_raw_parts_mut(blocks, (n + 4) * 4096) };
    let s = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let out = unsafe { slice::from_raw_parts_mut(caller_plan, n + 4) };
    let mut preflight = || -> Res<()> {
        let rec = v.record(ctx, number, s)?;
        strict_identity(rec, seq)?;
        let (at, len) = resident_value(rec, seq)?;
        let cache = unsafe { cached_mapping(file_state) }?;
        let capacity = unsafe { file_state.cast::<CachedFile>().as_ref() }
            .ok_or(EINVAL)?
            .capacity;
        if len as u64 > MAX_RESIDENT_SIZE
            || capacity != MAX_RUNS
            || cache.resident_len != Some(len)
            || cache.listed
            || cache.compression_unit != 0
            || cache.size != len as u64
            || cache.initialized != cache.size
            || cache.runs.count != 0
            || cache.runs.covered != 0
        {
            return Err(EUCLEAN);
        }
        let cached_bytes = unsafe { slice::from_raw_parts(old_resident, len) };
        if cached_bytes != bytes(rec, at, len)? {
            return Err(EUCLEAN);
        }
        Ok(())
    };
    if let Err(e) = preflight() {
        return e;
    }
    match prepare_promote(
        v, ctx, &j.desc, number, seq, new_size, off, input, time, b, s,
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
pub(crate) unsafe extern "C" fn rntfs_promote_bulk_commit(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *mut c_void,
    number: u64,
    seq: u16,
    parent: u64,
    parent_seq: u16,
    new_size: u64,
    off: u64,
    len: usize,
    new_blocks: *const u8,
    caller_plan: *const u64,
    scratch: *mut u8,
    workspace_len: usize,
    attempted: *mut u8,
) -> i32 {
    let n = match promoted_count(new_size) {
        Ok(n) => n,
        Err(e) => return e,
    };
    if ctx.is_null()
        || new_blocks.is_null()
        || caller_plan.is_null()
        || scratch.is_null()
        || attempted.is_null()
        || len > n * 4096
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
        let rec = v.record(ctx, number, s)?;
        let id = strict_identity(rec, seq)?;
        if id.parent != parent
            || id.parent_seq != parent_seq
            || resident_value(rec, seq)?.1 as u64 > MAX_RESIDENT_SIZE
        {
            return Err(EUCLEAN);
        }
        let b = volume_bitmap(v, ctx, s)?;
        let (ds, k) = candidate_disks(v, ctx, &b, &[], n, s)?;
        let p = placement_bulk(v, &j.desc, &b, parent, number, &[], ds.get(..k).ok_or(EIO)?)?;
        let (pl, count) = p.plan()?;
        let plan = pl.get(..count).ok_or(EIO)?;
        if plan != caller {
            return Err(EUCLEAN);
        }
        let (claims, count) = p.claims(number)?;
        audit_claims_promote(v, ctx, &b, p.p, claims.get(..count).ok_or(EIO)?, None, s)?;
        let mut io = KernelJournalIo {
            ctx,
            limit: v.geometry.volume_bytes,
        };
        unsafe {
            attempted.write(1);
        }
        j.transact_namespace(
            &mut io,
            journal::KIND_PROMOTE_BULK,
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
pub(crate) unsafe extern "C" fn rntfs_promote_bulk_refresh(
    ctx: *mut c_void,
    state: *const c_void,
    file_state: *mut c_void,
    number: u64,
    seq: u16,
    new_size: u64,
    disks: *const u64,
    scratch: *mut u8,
    resident: *mut u8,
) -> i32 {
    let n = match promoted_count(new_size) {
        Ok(n) => n,
        Err(e) => return e,
    };
    if ctx.is_null()
        || file_state.is_null()
        || scratch.is_null()
        || resident.is_null()
        || disks.is_null()
    {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let s = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let r = unsafe { slice::from_raw_parts_mut(resident, MAX_RECORD) };
    let expected = unsafe { slice::from_raw_parts(disks, n) };
    let mut publish = || -> Res<()> {
        {
            let old = unsafe { cached_mapping(file_state) }?;
            if old.resident_len != Some(old.size as usize)
                || old.size > MAX_RESIDENT_SIZE
                || old.listed
                || old.compression_unit != 0
                || old.initialized != old.size
                || old.runs.count != 0
                || old.runs.covered != 0
            {
                return Err(EUCLEAN);
            }
        }
        let f = FileMapping::new(v, ctx, number, seq, s, r)?;
        if f.resident_len.is_some()
            || f.listed
            || f.compression_unit != 0
            || f.size != new_size
            || f.initialized != new_size
        {
            return Err(EUCLEAN);
        }
        let (disks, count) = expand_runs_bounded::<MAX_BULK_CLUSTERS, _>(&f.runs)?;
        if count != n || disks.get(..n).ok_or(EIO)? != expected {
            return Err(EUCLEAN);
        }
        let capacity = unsafe { file_state.cast::<CachedFile>().as_ref() }
            .ok_or(EINVAL)?
            .capacity;
        if capacity != MAX_RUNS || f.runs.count > capacity {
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
        values
            .get_mut(..f.runs.count)
            .ok_or(EIO)?
            .copy_from_slice(f.runs.all()?);
        values.get_mut(f.runs.count..).ok_or(EIO)?.fill(EMPTY_RUN);
        let header = CachedFile {
            size: f.size,
            initialized: f.initialized,
            compression_unit: 0,
            covered: f.runs.covered,
            count: f.runs.count,
            capacity,
            resident_len: None,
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

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn direct_promotion_explicit_two_through_twelve_cluster_bounds() {
        assert_eq!(promoted_count(CLUSTER + 1), Ok(2));
        assert_eq!(promoted_count(MAX_BULK_SIZE), Ok(12));
        assert!(promoted_count(CLUSTER).is_err());
        assert!(promoted_count(MAX_BULK_SIZE + 1).is_err());
    }
}

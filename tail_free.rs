// SPDX-License-Identifier: GPL-2.0-only
//! Experimental positive truncate that releases 1..3 trailing allocated
//! clusters, retains the exact logical prefix and zeros new EOF slack.
//! All released bitmap bits must be in one physical bitmap block.
#![cfg_attr(test, allow(dead_code))]
use super::grow_many::encode_many;
#[cfg(not(test))]
use super::mapped::publish_bounded_mapping;
use super::mapped::{existing_mapped, MAX_CLUSTERS_MAPPED};
use super::*;

pub(crate) const MAX_TAIL_BLOCKS: usize = 8;
fn retained_count(size: u64) -> Res<usize> {
    if size == 0 {
        return Err(EOPNOTSUPP);
    }
    usize::try_from((size - 1) / CLUSTER + 1).map_err(|_| OVERFLOW)
}
#[derive(Clone, Copy)]
struct TailPlacement {
    p: AllocationPlacement,
    disks: [u64; MAX_CLUSTERS_MAPPED],
    bits: [BitmapBlock; MAX_CLUSTERS_MAPPED],
    old_count: usize,
    keep: usize,
}
impl TailPlacement {
    fn plan(self) -> Res<([u64; MAX_TAIL_BLOCKS], usize)> {
        let n = self.old_count;
        if !(2..=MAX_CLUSTERS_MAPPED).contains(&n) || self.keep == 0 || self.keep >= n {
            return Err(EUCLEAN);
        }
        let mut out = [0u64; MAX_TAIL_BLOCKS];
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
    fn claims(self, number: u64) -> Res<([DataClaim; MAX_CLUSTERS_MAPPED], usize)> {
        let mut out = [DataClaim {
            disk: 0,
            owner: None,
        }; MAX_CLUSTERS_MAPPED];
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
) -> Res<TailPlacement> {
    if !(2..=MAX_CLUSTERS_MAPPED).contains(&disks.len()) || keep == 0 || keep >= disks.len() {
        return Err(EOPNOTSUPP);
    }
    let released = *disks.get(keep).ok_or(EIO)?;
    if released % CLUSTER != 0 {
        return Err(EUCLEAN);
    }
    let p = allocation_placement(v, j, b, parent, number, released / CLUSTER)?;
    let mut bits = [p.bitmap; MAX_CLUSTERS_MAPPED];
    let mut saved = [0u64; MAX_CLUSTERS_MAPPED];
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
    Ok(TailPlacement {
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
    if !(2..=MAX_CLUSTERS_MAPPED).contains(&old_n)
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
    let mut pairs = [0u8; 48];
    let len = encode_many(disks, &mut pairs)?;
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

fn mutate_tail(
    v: &Volume,
    place: TailPlacement,
    number: u64,
    seq: u16,
    parent_number: u64,
    parent_seq: u16,
    new_size: u64,
    time: u64,
    blocks: &mut [u8],
) -> Res<()> {
    let n = place.old_count;
    let keep = place.keep;
    if blocks.len() != (n + 4) * 4096 || retained_count(new_size)? != keep || keep >= n {
        return Err(EINVAL);
    }
    let p = place.p;
    let (dirty, rest) = blocks.split_at_mut(4096);
    let (data, rest) = rest.split_at_mut(n * 4096);
    let (bitmap, rest) = rest.split_at_mut(4096);
    let (target, parent) = rest.split_at_mut(4096);
    let rec = block_record(v, p.target, target)?;
    fixup(rec)?;
    let old = existing_mapped(v, rec, seq)?;
    let id = old.id;
    if old.disks()? != place.disks.get(..n).ok_or(EIO)?
        || id.parent != parent_number
        || id.parent_seq != parent_seq
        || new_size >= old.size
    {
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
    data.get_mut(usize::try_from(new_size).map_err(|_| OVERFLOW)?..keep * 4096)
        .ok_or(EIO)?
        .fill(0);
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
    replace_prefix(rec, old.attr_at, n, disks, new_size)?;
    let mapped = existing_mapped(v, rec, seq)?;
    if mapped.size != new_size || mapped.disks()? != disks {
        return Err(EUCLEAN);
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

pub(crate) fn prepare_tail(
    v: &Volume,
    ctx: *mut c_void,
    j: &journal::Desc,
    number: u64,
    seq: u16,
    n: usize,
    new_size: u64,
    time: u64,
    blocks: &mut [u8],
    scratch: &mut [u8],
) -> Res<(u64, u16, [u64; MAX_TAIL_BLOCKS], usize)> {
    if !(2..=MAX_CLUSTERS_MAPPED).contains(&n)
        || blocks.len() != (n + 4) * 4096
        || scratch.len() != MAX_RECORD
    {
        return Err(EINVAL);
    }
    let keep = retained_count(new_size)?;
    let old = existing_mapped(v, v.record(ctx, number, scratch)?, seq)?;
    if old.count != n || keep >= n || new_size >= old.size {
        return Err(EOPNOTSUPP);
    }
    let id = old.id;
    let b = volume_bitmap(v, ctx, scratch)?;
    let p = placement(v, j, &b, id.parent, number, old.disks()?, keep)?;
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
        Some(AuditOverlay::tail(p.p, blocks, n)),
        scratch,
    )?;
    mutate_tail(
        v,
        p,
        number,
        seq,
        id.parent,
        id.parent_seq,
        new_size,
        time,
        blocks,
    )?;
    Ok((id.parent, id.parent_seq, pl, len))
}

#[cfg(not(test))]
#[inline(never)]
pub(crate) fn recover_tail(
    v: &Volume,
    ctx: *mut c_void,
    j: &journal::Journal,
    io: &mut KernelJournalIo,
    work: &mut [u8],
    scratch: &mut [u8],
    current: &mut [u8],
) -> Res<([u64; MAX_TAIL_BLOCKS], usize)> {
    use journal::Io;
    let h = j.header;
    let n = h.count.checked_sub(4).ok_or(EUCLEAN)?;
    let keep = retained_count(h.argument)?;
    if !(2..=MAX_CLUSTERS_MAPPED).contains(&n) || keep >= n {
        return Err(EUCLEAN);
    }
    let mut disks = [0u64; MAX_CLUSTERS_MAPPED];
    for (out, item) in disks
        .get_mut(..n)
        .ok_or(EIO)?
        .iter_mut()
        .zip(h.items.get(1..n + 1).ok_or(EIO)?)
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
        keep,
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
        if (h.committed() && i != 0 && current != c)
            || (i > keep && i <= n && (a != c || current != a))
        {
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
        Some(AuditOverlay::tail(p.p, old, n)),
        scratch,
    )?;
    scratch.copy_from_slice(bytes(new, (n + 2) * 4096, 4096)?);
    let rec = block_record(v, p.p.target, scratch)?;
    fixup(rec)?;
    let map = existing_mapped(v, rec, h.target_sequence)?;
    if map.size != h.argument
        || map.disks()? != disks.get(..keep).ok_or(EIO)?
        || map.id.parent != h.offset
        || map.id.parent_seq as u64 != h.length
    {
        return Err(EUCLEAN);
    }
    let time = u64_at(rec, map.id.si_at.checked_add(8).ok_or(OVERFLOW)?)?;
    mutate_tail(
        v,
        p,
        h.target_number,
        h.target_sequence,
        h.offset,
        h.length as u16,
        h.argument,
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
pub(crate) unsafe extern "C" fn rntfs_tail_prepare(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *const c_void,
    number: u64,
    seq: u16,
    n: usize,
    new_size: u64,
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
    match prepare_tail(v, ctx, &j.desc, number, seq, n, new_size, time, b, s) {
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
pub(crate) unsafe extern "C" fn rntfs_tail_commit(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *mut c_void,
    number: u64,
    seq: u16,
    parent: u64,
    parent_seq: u16,
    n: usize,
    new_size: u64,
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
        let keep = retained_count(new_size)?;
        if old.count != n
            || old.id.parent != parent
            || old.id.parent_seq != parent_seq
            || new_size >= old.size
        {
            return Err(EUCLEAN);
        }
        let map = volume_bitmap(v, ctx, s)?;
        let p = placement(v, &j.desc, &map, parent, number, old.disks()?, keep)?;
        let (pl, count) = p.plan()?;
        let plan = pl.get(..count).ok_or(EIO)?;
        if plan != caller {
            return Err(EUCLEAN);
        }
        let (claims, count) = p.claims(number)?;
        audit_claims(v, ctx, &map, p.p, claims.get(..count).ok_or(EIO)?, None, s)?;
        for i in keep + 1..=n {
            disk_read(ctx, v.geometry.volume_bytes, *plan.get(i).ok_or(EIO)?, s)?;
            if s != bytes(b, i.checked_mul(4096).ok_or(OVERFLOW)?, 4096)? {
                return Err(EUCLEAN);
            }
        }
        let mut io = KernelJournalIo {
            ctx,
            limit: v.geometry.volume_bytes,
        };
        j.transact_tail(
            &mut io, number, seq, parent, parent_seq, new_size, plan, b, work,
        )
    };
    match commit() {
        Ok(()) => 0,
        Err(e) => e,
    }
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_tail_refresh(
    ctx: *mut c_void,
    state: *const c_void,
    file_state: *mut c_void,
    number: u64,
    seq: u16,
    n: usize,
    new_size: u64,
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
    let keep = match retained_count(new_size) {
        Ok(k) if k < n => k,
        _ => return EINVAL,
    };
    let s = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let r = unsafe { slice::from_raw_parts_mut(resident, MAX_RECORD) };
    let old = unsafe { slice::from_raw_parts(old_disks, n) };
    let Some(expected) = old.get(..keep) else {
        return EINVAL;
    };
    match FileMapping::new(v, ctx, number, seq, s, r) {
        Ok(f) if f.size == new_size => {
            match unsafe { publish_bounded_mapping(file_state, &f, old, expected) } {
                Ok(()) => 0,
                Err(e) => e,
            }
        }
        Ok(_) => EUCLEAN,
        Err(e) => e,
    }
}

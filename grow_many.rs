// SPDX-License-Identifier: GPL-2.0-only
//! Experimental growth of N=2..3 mapped clusters to exactly N+1, 16 KiB
//! maximum. One new cluster reservation, old full-map ownership proof.
#![cfg_attr(test, allow(dead_code))]
use super::grow_two::{candidate, emit_pair};
#[cfg(test)]
use super::mapped::expand_runs;
use super::mapped::{existing_mapped, MAX_CLUSTERS_MAPPED, MAX_MAPPED_SIZE};
use super::*;

pub(crate) const MAX_MANY_BLOCKS: usize = 8;
pub(crate) const MAX_MANY_BYTES: usize = MAX_MANY_BLOCKS * 4096;

#[derive(Clone, Copy)]
struct ManyPlacement {
    p: AllocationPlacement,
    disks: [u64; MAX_CLUSTERS_MAPPED],
    old_count: usize,
}
impl ManyPlacement {
    fn new_count(self) -> Res<usize> {
        if !(2..=3).contains(&self.old_count) {
            return Err(EOPNOTSUPP);
        }
        self.old_count.checked_add(1).ok_or(OVERFLOW)
    }
    fn plan(self) -> Res<([u64; MAX_MANY_BLOCKS], usize)> {
        let n = self.new_count()?;
        let mut out = [0u64; MAX_MANY_BLOCKS];
        *out.first_mut().ok_or(EIO)? = self.p.dirty.disk;
        out.get_mut(1..1 + n)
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
        let n = self.new_count()?;
        let mut out = [DataClaim {
            disk: 0,
            owner: None,
        }; MAX_CLUSTERS_MAPPED];
        for (i, disk) in self.disks.get(..n).ok_or(EIO)?.iter().enumerate() {
            *out.get_mut(i).ok_or(EIO)? = DataClaim {
                disk: *disk,
                owner: if i < self.old_count {
                    Some(number)
                } else {
                    None
                },
            };
        }
        Ok((out, n))
    }
}
fn placement(
    v: &Volume,
    j: &journal::Desc,
    b: &BitmapMap,
    parent: u64,
    number: u64,
    old: &[u64],
    new_disk: u64,
) -> Res<ManyPlacement> {
    if !(2..=3).contains(&old.len()) || old.contains(&new_disk) || new_disk % CLUSTER != 0 {
        return Err(EUCLEAN);
    }
    for (i, d) in old.iter().enumerate() {
        if d % CLUSTER != 0 || old.get(..i).ok_or(EIO)?.contains(d) {
            return Err(EUCLEAN);
        }
        allocation_placement(v, j, b, parent, number, d / CLUSTER)?;
    }
    let p = allocation_placement(v, j, b, parent, number, new_disk / CLUSTER)?;
    let mut disks = [0u64; MAX_CLUSTERS_MAPPED];
    disks.get_mut(..old.len()).ok_or(EIO)?.copy_from_slice(old);
    *disks.get_mut(old.len()).ok_or(EIO)? = new_disk;
    Ok(ManyPlacement {
        p,
        disks,
        old_count: old.len(),
    })
}

// Canonical mapping pairs: combine physically increasing adjacent
// clusters, relative signed LCN delta from previous *run start*, not end.
pub(super) fn encode_many(disks: &[u64], out: &mut [u8]) -> Res<usize> {
    if disks.is_empty() || disks.len() > MAX_CLUSTERS_MAPPED {
        return Err(EOPNOTSUPP);
    }
    for (i, d) in disks.iter().enumerate() {
        if *d == 0 || d % CLUSTER != 0 || disks.get(..i).ok_or(EIO)?.contains(d) {
            return Err(EUCLEAN);
        }
    }
    let mut i = 0usize;
    let mut pos = 0usize;
    let mut previous = 0i64;
    while i < disks.len() {
        let start = *disks.get(i).ok_or(EIO)?;
        let lcn = i64::try_from(start / CLUSTER).map_err(|_| OVERFLOW)?;
        let mut n = 1usize;
        while let Some(next) = disks.get(i.checked_add(n).ok_or(OVERFLOW)?) {
            if start.checked_add((n as u64).checked_mul(CLUSTER).ok_or(OVERFLOW)?) != Some(*next) {
                break;
            }
            n = n.checked_add(1).ok_or(OVERFLOW)?;
        }
        pos = emit_pair(
            out,
            pos,
            u8::try_from(n).map_err(|_| OVERFLOW)?,
            lcn.checked_sub(previous).ok_or(OVERFLOW)?,
        )?;
        previous = lcn;
        i = i.checked_add(n).ok_or(OVERFLOW)?;
    }
    *out.get_mut(pos).ok_or(EIO)? = 0;
    pos.checked_add(1).ok_or(OVERFLOW)
}

fn replace_many(
    record: &mut [u8],
    attr_at: usize,
    old_n: usize,
    disks: &[u64],
    new_size: u64,
) -> Res<()> {
    if !(2..=3).contains(&old_n)
        || disks.len() != old_n + 1
        || new_size <= old_n as u64 * CLUSTER
        || new_size > disks.len() as u64 * CLUSTER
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
    p64(a, 24, old_n as u64)?;
    p16(a, 32, 64)?;
    p64(a, 40, disks.len() as u64 * CLUSTER)?;
    p64(a, 48, new_size)?;
    p64(a, 56, new_size)?;
    put(a, 64, pairs.get(..len).ok_or(EIO)?)?;
    p32(record, 24, u32::try_from(new_used).map_err(|_| OVERFLOW)?)?;
    Ok(())
}

fn mutate_many(
    v: &Volume,
    place: ManyPlacement,
    spec: ResizeSpec<'_>,
    blocks: &mut [u8],
) -> Res<()> {
    let n = place.new_count()?;
    let capacity = n * 4096;
    if blocks.len() != (n + 4) * 4096
        || spec.new_size <= place.old_count as u64 * CLUSTER
        || spec.new_size > capacity as u64
    {
        return Err(EOPNOTSUPP);
    }
    let p = place.p;
    let (dirty, rest) = blocks.split_at_mut(4096);
    let (data, rest) = rest.split_at_mut(capacity);
    let (bitmap, rest) = rest.split_at_mut(4096);
    let (target, parent) = rest.split_at_mut(4096);
    let rec = block_record(v, p.target, target)?;
    fixup(rec)?;
    let old = existing_mapped(v, rec, spec.seq)?;
    let id = old.id;
    if old.disks()? != place.disks.get(..place.old_count).ok_or(EIO)?
        || id.parent != spec.parent
        || id.parent_seq != spec.parent_seq
    {
        return Err(EUCLEAN);
    }
    let end = spec
        .off
        .checked_add(spec.input.len() as u64)
        .ok_or(OVERFLOW)?;
    if (spec.input.is_empty() && spec.off != 0) || (!spec.input.is_empty() && end != spec.new_size)
    {
        return Err(EOPNOTSUPP);
    }
    let bit = bitmap.get_mut(p.bitmap.inner).ok_or(EIO)?;
    if *bit & p.bitmap.mask != 0 {
        return Err(EUCLEAN);
    }
    *bit |= p.bitmap.mask;
    // Do not leak old uninitialized slack or previous free cluster bytes.
    data.get_mut(usize::try_from(old.size).map_err(|_| OVERFLOW)?..)
        .ok_or(EIO)?
        .fill(0);
    put(
        data,
        usize::try_from(spec.off).map_err(|_| OVERFLOW)?,
        spec.input,
    )?;
    let mut old_key = [0u8; MAX_FN];
    let mut new_key = [0u8; MAX_FN];
    let k = bytes(rec, id.key_at, id.key_len)?;
    put(&mut old_key, 0, k)?;
    put(&mut new_key, 0, k)?;
    p64(&mut new_key, 16, spec.time)?;
    p64(&mut new_key, 24, spec.time)?;
    p64(&mut new_key, 40, capacity as u64)?;
    p64(&mut new_key, 48, spec.new_size)?;
    let k = new_key.get(..id.key_len).ok_or(EIO)?;
    put(rec, id.key_at, k)?;
    p64(rec, id.si_at.checked_add(8).ok_or(OVERFLOW)?, spec.time)?;
    p64(rec, id.si_at.checked_add(16).ok_or(OVERFLOW)?, spec.time)?;
    let disks = place.disks.get(..n).ok_or(EIO)?;
    replace_many(rec, old.attr_at, place.old_count, disks, spec.new_size)?;
    let map = existing_mapped(v, rec, spec.seq)?;
    if map.size != spec.new_size || map.disks()? != disks {
        return Err(EUCLEAN);
    }
    seal_usa(rec)?;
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
        k,
    )?;
    seal_usa(par)?;
    set_dirty_record(v, p.dirty, dirty)
}

pub(crate) fn prepare_many(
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
) -> Res<(u64, u16, [u64; MAX_MANY_BLOCKS], usize)> {
    if !(2..=3).contains(&n) || blocks.len() != (n + 5) * 4096 || scratch.len() != MAX_RECORD {
        return Err(EINVAL);
    }
    if new_size <= n as u64 * CLUSTER
        || new_size > (n + 1) as u64 * CLUSTER
        || new_size > MAX_MAPPED_SIZE
        || input.len() > (n + 1) * 4096
        || off > new_size
    {
        return Err(EOPNOTSUPP);
    }
    let old = existing_mapped(v, v.record(ctx, number, scratch)?, seq)?;
    if old.count != n {
        return Err(EUCLEAN);
    }
    let id = old.id;
    let b = volume_bitmap(v, ctx, scratch)?;
    let disk = candidate(v, ctx, &b, *old.disks()?.last().ok_or(EIO)?, scratch)?;
    let p = placement(v, j, &b, id.parent, number, old.disks()?, disk)?;
    let (pl, len) = p.plan()?;
    for (d, b) in pl
        .get(..len)
        .ok_or(EIO)?
        .iter()
        .zip(blocks.chunks_exact_mut(4096))
    {
        disk_read(ctx, v.geometry.volume_bytes, *d, b)?;
    }
    let (claims, count) = p.claims(number)?;
    audit_claims(
        v,
        ctx,
        &b,
        p.p,
        claims.get(..count).ok_or(EIO)?,
        Some(AuditOverlay::many(p.p, blocks, n)),
        scratch,
    )?;
    mutate_many(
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
    Ok((id.parent, id.parent_seq, pl, len))
}

#[cfg(not(test))]
#[inline(never)]
pub(crate) fn recover_many(
    v: &Volume,
    ctx: *mut c_void,
    j: &journal::Journal,
    io: &mut KernelJournalIo,
    work: &mut [u8],
    scratch: &mut [u8],
    current: &mut [u8],
) -> Res<([u64; MAX_MANY_BLOCKS], usize)> {
    use journal::Io;
    let h = j.header;
    let n = h.count.checked_sub(5).ok_or(EUCLEAN)?;
    if !(2..=3).contains(&n) {
        return Err(EUCLEAN);
    }
    let mut disks = [0u64; MAX_CLUSTERS_MAPPED];
    for (out, item) in disks
        .get_mut(..n + 1)
        .ok_or(EIO)?
        .iter_mut()
        .zip(h.items.get(1..n + 2).ok_or(EIO)?)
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
        *disks.get(n).ok_or(EIO)?,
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
    audit_claims(
        v,
        ctx,
        &b,
        p.p,
        claims.get(..count).ok_or(EIO)?,
        Some(AuditOverlay::many(p.p, old, n)),
        scratch,
    )?;
    scratch.copy_from_slice(bytes(new, (n + 3) * 4096, 4096)?);
    let rec = block_record(v, p.p.target, scratch)?;
    fixup(rec)?;
    let map = existing_mapped(v, rec, h.target_sequence)?;
    if map.size != h.argument
        || map.disks()? != disks.get(..n + 1).ok_or(EIO)?
        || map.id.parent != h.offset
        || map.id.parent_seq as u64 != h.length
    {
        return Err(EUCLEAN);
    }
    let time = u64_at(rec, map.id.si_at.checked_add(8).ok_or(OVERFLOW)?)?;
    let off = usize::try_from(h.write_offset).map_err(|_| OVERFLOW)?;
    let input = bytes(
        bytes(new, 4096, (n + 1) * 4096)?,
        off,
        h.write_length as usize,
    )?;
    mutate_many(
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
    Ok((pl, len))
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_many_prepare(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *const c_void,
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
        || blocks.is_null()
        || scratch.is_null()
        || parent.is_null()
        || parent_seq.is_null()
        || caller_plan.is_null()
        || !(2..=3).contains(&n)
        || len > (n + 1) * 4096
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
    let b = unsafe { slice::from_raw_parts_mut(blocks, (n + 5) * 4096) };
    let s = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let out = unsafe { slice::from_raw_parts_mut(caller_plan, n + 5) };
    match prepare_many(
        v, ctx, &j.desc, number, seq, n, new_size, off, input, time, b, s,
    ) {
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
pub(crate) unsafe extern "C" fn rntfs_many_commit(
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
) -> i32 {
    if ctx.is_null()
        || new_blocks.is_null()
        || caller_plan.is_null()
        || scratch.is_null()
        || !(2..=3).contains(&n)
        || len > (n + 1) * 4096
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
    let b = unsafe { slice::from_raw_parts(new_blocks, (n + 5) * 4096) };
    let caller = unsafe { slice::from_raw_parts(caller_plan, n + 5) };
    let work_len = match small_metadata_workspace_len(n + 5, workspace_len) {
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
        let disk = candidate(v, ctx, &map, *old.disks()?.last().ok_or(EIO)?, s)?;
        let p = placement(v, &j.desc, &map, parent, number, old.disks()?, disk)?;
        let (pl, count) = p.plan()?;
        let plan = pl.get(..count).ok_or(EIO)?;
        if plan != caller {
            return Err(EUCLEAN);
        }
        let (claims, count) = p.claims(number)?;
        audit_claims(v, ctx, &map, p.p, claims.get(..count).ok_or(EIO)?, None, s)?;
        let mut io = KernelJournalIo {
            ctx,
            limit: v.geometry.volume_bytes,
        };
        j.transact_many(
            &mut io, number, seq, parent, parent_seq, new_size, off, len as u32, plan, b, work,
        )
    };
    match commit() {
        Ok(()) => 0,
        Err(e) => e,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn canonical_many_signed_relative_to_previous_run_start() {
        let g = Geometry {
            volume_bytes: CLUSTER * (1 << 20),
            sector: 512,
            cluster: CLUSTER,
            record_size: 1024,
            mft_offset: 4 * CLUSTER,
            serial: 1,
        };
        for lcns in [
            [292, 294, 295, 293],
            [300, 301, 302, 20],
            [127, 255, 254, 99999],
            [998999, 127, 128, 129],
        ] {
            let disks = lcns.map(|x| x * CLUSTER);
            let mut out = [0u8; 48];
            let used = encode_many(&disks, &mut out).unwrap();
            let runs = Runs::decode(&out[..used], g, false).unwrap();
            let (actual, n) = expand_runs(&runs).unwrap();
            assert_eq!(n, 4);
            assert_eq!(actual, disks);
        }
        let mut out = [0u8; 48];
        assert!(encode_many(&[16 * CLUSTER, 17 * CLUSTER, 16 * CLUSTER], &mut out).is_err());
    }
}

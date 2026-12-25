// SPDX-License-Identifier: GPL-2.0-only
//! Experimental bounded batched allocation growth (kind46). A strict
//! ordinary 1..4-cluster mapped file grows to 5..12 allocated clusters,
//! reserving a contiguous newly allocated suffix within one physical
//! volume bitmap block. Existing physical prefix may be fragmented.
//! All old/new data and metadata are one undo transaction, not repeated
//! committed growth steps. Maximum 16 blocks, two pictures <=128 KiB.
#![cfg_attr(test, allow(dead_code))]
use super::grow_two::emit_pair;
#[cfg(not(test))]
use super::mapped::MAX_CLUSTERS_MAPPED;
use super::mapped::{existing_mapped_bulk, expand_runs_bounded, MAX_BULK_CLUSTERS};
use super::*;

pub(crate) const MAX_BULK_BLOCKS: usize = MAX_BULK_CLUSTERS + 4;
pub(crate) const MAX_BULK_BYTES: usize = MAX_BULK_BLOCKS * 4096;
pub(crate) const MAX_BULK_SIZE: u64 = MAX_BULK_CLUSTERS as u64 * CLUSTER;

fn count_for_size(size: u64) -> Res<usize> {
    if !(4 * CLUSTER + 1..=MAX_BULK_SIZE).contains(&size) {
        return Err(EOPNOTSUPP);
    }
    let n = usize::try_from((size - 1) / CLUSTER + 1).map_err(|_| OVERFLOW)?;
    if !(5..=MAX_BULK_CLUSTERS).contains(&n) {
        return Err(EOPNOTSUPP);
    }
    Ok(n)
}
#[derive(Clone, Copy)]
pub(super) struct BulkPlacement {
    pub(super) p: AllocationPlacement,
    pub(super) disks: [u64; MAX_BULK_CLUSTERS],
    pub(super) bits: [BitmapBlock; MAX_BULK_CLUSTERS],
    pub(super) old_count: usize,
    pub(super) new_count: usize,
}
impl BulkPlacement {
    pub(super) fn plan(self) -> Res<([u64; MAX_BULK_BLOCKS], usize)> {
        let n = self.new_count;
        if self.old_count >= n
            || n > MAX_BULK_CLUSTERS
            || n < if self.old_count == 0 { 2 } else { 5 }
        {
            return Err(EOPNOTSUPP);
        }
        let mut out = [0u64; MAX_BULK_BLOCKS];
        *out.first_mut().ok_or(EIO)? = self.p.dirty.disk;
        out.get_mut(1..1 + n)
            .ok_or(EIO)?
            .copy_from_slice(self.disks.get(..n).ok_or(EIO)?);
        *out.get_mut(n + 1).ok_or(EIO)? = self.p.bitmap.disk;
        *out.get_mut(n + 2).ok_or(EIO)? = self.p.target.disk;
        *out.get_mut(n + 3).ok_or(EIO)? = self.p.parent.disk;
        let count = n + 4;
        for (i, d) in out.get(..count).ok_or(EIO)?.iter().enumerate() {
            if out.get(..i).ok_or(EIO)?.contains(d) {
                return Err(EUCLEAN);
            }
        }
        Ok((out, count))
    }
    pub(super) fn claims(self, number: u64) -> Res<([DataClaim; MAX_BULK_CLUSTERS], usize)> {
        let mut out = [DataClaim {
            disk: 0,
            owner: None,
        }; MAX_BULK_CLUSTERS];
        for (i, d) in self
            .disks
            .get(..self.new_count)
            .ok_or(EIO)?
            .iter()
            .enumerate()
        {
            *out.get_mut(i).ok_or(EIO)? = DataClaim {
                disk: *d,
                owner: if i < self.old_count {
                    Some(number)
                } else {
                    None
                },
            };
        }
        Ok((out, self.new_count))
    }
}
pub(super) fn placement_bulk(
    v: &Volume,
    j: &journal::Desc,
    b: &BitmapMap,
    parent: u64,
    number: u64,
    old: &[u64],
    new: &[u64],
) -> Res<BulkPlacement> {
    let n = old.len().checked_add(new.len()).ok_or(OVERFLOW)?;
    if old.len() >= n
        || n > MAX_BULK_CLUSTERS
        || n < if old.is_empty() { 2 } else { 5 }
        || new.is_empty()
    {
        return Err(EOPNOTSUPP);
    }
    for (i, d) in old.iter().enumerate() {
        if d % CLUSTER != 0 || old.get(..i).ok_or(EIO)?.contains(d) {
            return Err(EUCLEAN);
        }
        allocation_placement(v, j, b, parent, number, d / CLUSTER)?;
    }
    let first = *new.first().ok_or(EIO)?;
    if first % CLUSTER != 0 {
        return Err(EUCLEAN);
    }
    let p = allocation_placement(v, j, b, parent, number, first / CLUSTER)?;
    let mut disks = [0u64; MAX_BULK_CLUSTERS];
    let mut bits = [p.bitmap; MAX_BULK_CLUSTERS];
    disks.get_mut(..old.len()).ok_or(EIO)?.copy_from_slice(old);
    for (i, d) in new.iter().enumerate() {
        if *d
            != first
                .checked_add((i as u64).checked_mul(CLUSTER).ok_or(OVERFLOW)?)
                .ok_or(OVERFLOW)?
            || old.contains(d)
        {
            return Err(EUCLEAN);
        }
        let pi = allocation_placement(v, j, b, parent, number, d / CLUSTER)?;
        if pi.bitmap.disk != p.bitmap.disk {
            return Err(EOPNOTSUPP);
        }
        *disks.get_mut(old.len() + i).ok_or(EIO)? = *d;
        *bits.get_mut(old.len() + i).ok_or(EIO)? = pi.bitmap;
    }
    let out = BulkPlacement {
        p,
        disks,
        bits,
        old_count: old.len(),
        new_count: n,
    };
    out.plan()?;
    Ok(out)
}

// Prefer extending the previous physical run. Otherwise find the first
// contiguous run of k free bits in one logical bitmap block, streaming the
// bitmap in existing scratch. Full active runlist ownership proof follows.
fn select_bulk(
    v: &Volume,
    ctx: *mut c_void,
    b: &BitmapMap,
    last: Option<u64>,
    k: usize,
    scratch: &mut [u8],
) -> Res<u64> {
    if k == 0 || k > MAX_BULK_CLUSTERS || scratch.is_empty() {
        return Err(EINVAL);
    }
    let end = alloc_geometry(v)?.checked_sub(1).ok_or(EIO)?;
    if let Some(last) = last {
        let next = last
            .checked_div(CLUSTER)
            .ok_or(EIO)?
            .checked_add(1)
            .ok_or(OVERFLOW)?;
        let after = next.checked_add(k as u64).ok_or(OVERFLOW)?;
        if next >= FIRST_LCN && after <= end && next / (4096 * 8) == (after - 1) / (4096 * 8) {
            let mut good = true;
            for lcn in next..after {
                if volume_bit(v, ctx, b, lcn, None)? {
                    good = false;
                    break;
                }
            }
            if good {
                return next.checked_mul(CLUSTER).ok_or(OVERFLOW);
            }
        }
    }
    let bytes_end = end.checked_add(7).ok_or(OVERFLOW)? / 8;
    let mut at = FIRST_LCN / 8;
    let mut start = 0u64;
    let mut run = 0usize;
    while at < bytes_end {
        let count =
            usize::try_from((bytes_end - at).min(scratch.len() as u64)).map_err(|_| OVERFLOW)?;
        let buf = scratch.get_mut(..count).ok_or(EIO)?;
        b.runs.read(ctx, v.geometry, at, buf)?;
        for (i, byte) in buf.iter().enumerate() {
            let first = at
                .checked_add(i as u64)
                .and_then(|n| n.checked_mul(8))
                .ok_or(OVERFLOW)?;
            for bit in 0..8u8 {
                let lcn = first.checked_add(bit as u64).ok_or(OVERFLOW)?;
                if lcn < FIRST_LCN || lcn >= end || byte & (1u8 << bit) != 0 {
                    run = 0;
                    continue;
                }
                if run == 0 || lcn / (4096 * 8) != start / (4096 * 8) {
                    start = lcn;
                    run = 0;
                }
                run = run.checked_add(1).ok_or(OVERFLOW)?;
                if run == k {
                    return start.checked_mul(CLUSTER).ok_or(OVERFLOW);
                }
            }
        }
        at = at.checked_add(count as u64).ok_or(OVERFLOW)?;
    }
    Err(ENOSPC)
}
pub(super) fn candidate_disks(
    v: &Volume,
    ctx: *mut c_void,
    b: &BitmapMap,
    old: &[u64],
    n: usize,
    scratch: &mut [u8],
) -> Res<([u64; MAX_BULK_CLUSTERS], usize)> {
    let k = n.checked_sub(old.len()).ok_or(EUCLEAN)?;
    if n > MAX_BULK_CLUSTERS || n < if old.is_empty() { 2 } else { 5 } || k == 0 {
        return Err(EOPNOTSUPP);
    }
    let first = select_bulk(v, ctx, b, old.last().copied(), k, scratch)?;
    let mut out = [0u64; MAX_BULK_CLUSTERS];
    for (i, d) in out.get_mut(..k).ok_or(EIO)?.iter_mut().enumerate() {
        *d = first
            .checked_add((i as u64).checked_mul(CLUSTER).ok_or(OVERFLOW)?)
            .ok_or(OVERFLOW)?;
    }
    Ok((out, k))
}

// Canonical mapping pairs: combine physically increasing adjacent
// clusters, relative signed LCN delta from previous *run start*, not end.
pub(super) fn encode_bulk(disks: &[u64], out: &mut [u8]) -> Res<usize> {
    if disks.is_empty() || disks.len() > MAX_BULK_CLUSTERS {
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

fn replace_bulk(
    record: &mut [u8],
    attr_at: usize,
    old_n: usize,
    disks: &[u64],
    new_size: u64,
) -> Res<()> {
    if old_n == 0
        || old_n >= disks.len()
        || !(5..=MAX_BULK_CLUSTERS).contains(&disks.len())
        || new_size <= old_n as u64 * CLUSTER
        || count_for_size(new_size)? != disks.len()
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
    p64(a, 24, disks.len() as u64 - 1)?;
    p16(a, 32, 64)?;
    p64(a, 40, disks.len() as u64 * CLUSTER)?;
    p64(a, 48, new_size)?;
    p64(a, 56, new_size)?;
    put(a, 64, pairs.get(..len).ok_or(EIO)?)?;
    p32(record, 24, u32::try_from(new_used).map_err(|_| OVERFLOW)?)?;
    Ok(())
}

fn mutate_bulk(
    v: &Volume,
    place: BulkPlacement,
    spec: ResizeSpec<'_>,
    blocks: &mut [u8],
) -> Res<()> {
    let n = place.new_count;
    let capacity = n * 4096;
    if blocks.len() != (n + 4) * 4096
        || spec.new_size <= place.old_count as u64 * CLUSTER
        || count_for_size(spec.new_size)? != n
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
    let old = existing_mapped_bulk(v, rec, spec.seq)?;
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
    for loc in place.bits.get(place.old_count..n).ok_or(EIO)? {
        if loc.disk != p.bitmap.disk {
            return Err(EUCLEAN);
        }
        let bit = bitmap.get_mut(loc.inner).ok_or(EIO)?;
        if *bit & loc.mask != 0 {
            return Err(EUCLEAN);
        }
        *bit |= loc.mask;
    }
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
    replace_bulk(rec, old.attr_at, place.old_count, disks, spec.new_size)?;
    let map = existing_mapped_bulk(v, rec, spec.seq)?;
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

pub(crate) fn prepare_bulk(
    v: &Volume,
    ctx: *mut c_void,
    j: &journal::Desc,
    number: u64,
    seq: u16,
    old_n: usize,
    new_size: u64,
    off: u64,
    input: &[u8],
    time: u64,
    blocks: &mut [u8],
    scratch: &mut [u8],
) -> Res<(u64, u16, [u64; MAX_BULK_BLOCKS], usize)> {
    let n = count_for_size(new_size)?;
    if old_n == 0
        || old_n >= n
        || blocks.len() != (n + 4) * 4096
        || scratch.len() != MAX_RECORD
        || input.len() > n * 4096
        || off > new_size
    {
        return Err(EINVAL);
    }
    let old = existing_mapped_bulk(v, v.record(ctx, number, scratch)?, seq)?;
    if old.count != old_n {
        return Err(EUCLEAN);
    }
    let id = old.id;
    let b = volume_bitmap(v, ctx, scratch)?;
    let (candidate, k) = candidate_disks(v, ctx, &b, old.disks()?, n, scratch)?;
    let p = placement_bulk(
        v,
        j,
        &b,
        id.parent,
        number,
        old.disks()?,
        candidate.get(..k).ok_or(EIO)?,
    )?;
    let (pl, count) = p.plan()?;
    let plan = pl.get(..count).ok_or(EIO)?;
    for (d, b) in plan.iter().zip(blocks.chunks_exact_mut(4096)) {
        disk_read(ctx, v.geometry.volume_bytes, *d, b)?;
    }
    let (claims, count) = p.claims(number)?;
    audit_claims_bulk(
        v,
        ctx,
        &b,
        p.p,
        claims.get(..count).ok_or(EIO)?,
        Some(AuditOverlay::tail(p.p, blocks, n)),
        scratch,
    )?;
    mutate_bulk(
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
pub(crate) fn recover_bulk(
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
    let n = count_for_size(h.argument)?;
    if h.count != n + 4 {
        return Err(EUCLEAN);
    }
    let total = h.count.checked_mul(4096).ok_or(OVERFLOW)?;
    let area = work.get_mut(..2 * total).ok_or(EINVAL)?;
    let (old, new) = area.split_at_mut(total);
    if scratch.len() != MAX_RECORD || current.len() != MAX_RECORD {
        return Err(EINVAL);
    }
    // Derive the old cluster count from the stored original target FILE,
    // never from untrusted header assumptions. No physical target write.
    let target = mft_block(v, h.target_number)?;
    j.read_old(io, n + 2, scratch)?;
    let rec = block_record(v, target, scratch)?;
    fixup(rec)?;
    let prior = existing_mapped_bulk(v, rec, h.target_sequence)?;
    if prior.id.parent != h.offset
        || prior.id.parent_seq as u64 != h.length
        || prior.count == 0
        || prior.count >= n
        || (h.kind == journal::KIND_GROW_BULK && prior.count > MAX_CLUSTERS_MAPPED)
        || (h.kind == journal::KIND_EXTEND_BULK && prior.count <= MAX_CLUSTERS_MAPPED)
    {
        return Err(EUCLEAN);
    }
    let old_n = prior.count;
    let mut disks = [0u64; MAX_BULK_CLUSTERS];
    for (dst, item) in disks
        .get_mut(..n)
        .ok_or(EIO)?
        .iter_mut()
        .zip(h.items.get(1..n + 1).ok_or(EIO)?)
    {
        *dst = item.target;
    }
    if prior.disks()? != disks.get(..old_n).ok_or(EIO)? {
        return Err(EUCLEAN);
    }
    let b = volume_bitmap(v, ctx, scratch)?;
    let p = placement_bulk(
        v,
        &j.desc,
        &b,
        h.offset,
        h.target_number,
        disks.get(..old_n).ok_or(EIO)?,
        disks.get(old_n..n).ok_or(EIO)?,
    )?;
    let (pl, count) = p.plan()?;
    let plan = pl.get(..count).ok_or(EIO)?;
    j.compare_plan(plan)?;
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
    audit_claims_bulk(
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
    mutate_bulk(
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
pub(crate) unsafe extern "C" fn rntfs_bulk_prepare(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *const c_void,
    file_state: *const c_void,
    number: u64,
    seq: u16,
    old_n: usize,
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
    let n = match count_for_size(new_size) {
        Ok(n) => n,
        Err(e) => return e,
    };
    if ctx.is_null()
        || file_state.is_null()
        || blocks.is_null()
        || scratch.is_null()
        || parent.is_null()
        || parent_seq.is_null()
        || caller_plan.is_null()
        || old_n == 0
        || old_n >= n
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
        let old = existing_mapped_bulk(v, v.record(ctx, number, s)?, seq)?;
        let capacity = unsafe { file_state.cast::<CachedFile>().as_ref() }
            .ok_or(EINVAL)?
            .capacity;
        let cache = unsafe { cached_mapping(file_state) }?;
        if capacity != MAX_RUNS
            || old.count != old_n
            || cache.resident_len.is_some()
            || cache.listed
            || cache.compression_unit != 0
            || cache.size != old.size
            || cache.initialized != old.size
        {
            return Err(EUCLEAN);
        }
        let (disks, n) = expand_runs_bounded::<MAX_BULK_CLUSTERS, _>(&cache.runs)?;
        if n != old_n || disks.get(..n).ok_or(EIO)? != old.disks()? {
            return Err(EUCLEAN);
        }
        Ok(())
    };
    if let Err(e) = preflight() {
        return e;
    }
    match prepare_bulk(
        v, ctx, &j.desc, number, seq, old_n, new_size, off, input, time, b, s,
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
pub(crate) unsafe extern "C" fn rntfs_bulk_commit(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *mut c_void,
    number: u64,
    seq: u16,
    parent: u64,
    parent_seq: u16,
    old_n: usize,
    new_size: u64,
    off: u64,
    len: usize,
    new_blocks: *const u8,
    caller_plan: *const u64,
    scratch: *mut u8,
    workspace_len: usize,
    attempted: *mut u8,
) -> i32 {
    let n = match count_for_size(new_size) {
        Ok(n) => n,
        Err(e) => return e,
    };
    if ctx.is_null()
        || attempted.is_null()
        || new_blocks.is_null()
        || caller_plan.is_null()
        || scratch.is_null()
        || old_n == 0
        || old_n >= n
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
        let old = existing_mapped_bulk(v, v.record(ctx, number, s)?, seq)?;
        if old.count != old_n || old.id.parent != parent || old.id.parent_seq != parent_seq {
            return Err(EUCLEAN);
        }
        let b = volume_bitmap(v, ctx, s)?;
        let (candidate, k) = candidate_disks(v, ctx, &b, old.disks()?, n, s)?;
        let p = placement_bulk(
            v,
            &j.desc,
            &b,
            parent,
            number,
            old.disks()?,
            candidate.get(..k).ok_or(EIO)?,
        )?;
        let (pl, count) = p.plan()?;
        let plan = pl.get(..count).ok_or(EIO)?;
        if plan != caller {
            return Err(EUCLEAN);
        }
        let (claims, count) = p.claims(number)?;
        audit_claims_bulk(v, ctx, &b, p.p, claims.get(..count).ok_or(EIO)?, None, s)?;
        let mut io = KernelJournalIo {
            ctx,
            limit: v.geometry.volume_bytes,
        };
        unsafe {
            attempted.write(1);
        }
        let _profile=crate::perf_probe::guard(5);
        j.transact_namespace(
            &mut io,
            if old_n <= MAX_CLUSTERS_MAPPED {
                journal::KIND_GROW_BULK
            } else {
                journal::KIND_EXTEND_BULK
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
pub(crate) unsafe extern "C" fn rntfs_bulk_refresh(
    ctx: *mut c_void,
    state: *const c_void,
    file_state: *mut c_void,
    number: u64,
    seq: u16,
    old_n: usize,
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
        || !(5..=MAX_BULK_CLUSTERS).contains(&n)
        || old_n == 0
        || old_n >= n
        || count_for_size(new_size) != Ok(n)
    {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let s = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let r = unsafe { slice::from_raw_parts_mut(resident, MAX_RECORD) };
    let expected = unsafe { slice::from_raw_parts(disks, n) };
    let Some(old) = expected.get(..old_n) else {
        return EINVAL;
    };
    match FileMapping::new(v, ctx, number, seq, s, r) {
        Ok(f) if f.size == new_size => {
            match unsafe { mapped::publish_bulk_mapping(file_state, &f, old, expected) } {
                Ok(()) => 0,
                Err(e) => e,
            }
        }
        Ok(_) => EUCLEAN,
        Err(e) => e,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn bulk_mapping_pairs_preserve_fragmented_prefix_and_contiguous_suffix() {
        let g = Geometry {
            volume_bytes: CLUSTER * (1 << 20),
            sector: 512,
            cluster: CLUSTER,
            record_size: 1024,
            mft_offset: 4 * CLUSTER,
            serial: 1,
        };
        let d = [292, 294, 296, 293, 310, 311, 312, 313, 314, 315, 316, 317].map(|x| x * CLUSTER);
        let mut b = [0u8; 144];
        let n = encode_bulk(&d, &mut b).unwrap();
        let runs = Runs::decode(&b[..n], g, false).unwrap();
        let (got, k) = expand_runs_bounded::<MAX_BULK_CLUSTERS, _>(&runs).unwrap();
        assert_eq!(k, 12);
        assert_eq!(got, d);
        assert!(mapped::expand_runs(&runs).is_err());
        assert!(encode_bulk(&[d[0], d[0]], &mut b).is_err());
        assert_eq!(count_for_size(4 * CLUSTER + 1), Ok(5));
        assert_eq!(count_for_size(12 * CLUSTER), Ok(12));
        assert!(count_for_size(12 * CLUSTER + 1).is_err());
    }
}

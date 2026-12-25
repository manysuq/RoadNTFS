// SPDX-License-Identifier: GPL-2.0-only
//! Experimental growth of one existing cluster to exactly two, with signed
//! noncontiguous mapping pairs when adjacent allocation is unavailable.
#![cfg_attr(test, allow(dead_code))]
use super::grow_one::existing_one;
use super::*;

pub(crate) const TWO_BLOCKS: usize = 6;
pub(crate) const TWO_BYTES: usize = TWO_BLOCKS * 4096;
const MAX_TWO: u64 = 2 * CLUSTER;

#[derive(Clone, Copy)]
struct TwoPlacement {
    p: AllocationPlacement,
    old_disk: u64,
}
impl TwoPlacement {
    fn plan(self) -> [u64; TWO_BLOCKS] {
        [
            self.p.dirty.disk,
            self.old_disk,
            self.p.data,
            self.p.bitmap.disk,
            self.p.target.disk,
            self.p.parent.disk,
        ]
    }
    fn claims(self, number: u64) -> [DataClaim; 2] {
        [
            DataClaim {
                disk: self.p.data,
                owner: None,
            },
            DataClaim {
                disk: self.old_disk,
                owner: Some(number),
            },
        ]
    }
}
fn placement(
    v: &Volume,
    j: &journal::Desc,
    b: &BitmapMap,
    parent: u64,
    number: u64,
    old_disk: u64,
    new_disk: u64,
) -> Res<TwoPlacement> {
    if old_disk == new_disk || old_disk % CLUSTER != 0 || new_disk % CLUSTER != 0 {
        return Err(EUCLEAN);
    }
    // Assess both physical clusters against metadata, journal, geometry and
    // bitmap extents separately; only the second bit will change.
    allocation_placement(v, j, b, parent, number, old_disk / CLUSTER)?;
    let p = allocation_placement(v, j, b, parent, number, new_disk / CLUSTER)?;
    let out = TwoPlacement { p, old_disk };
    let pl = out.plan();
    for (i, d) in pl.iter().enumerate() {
        if pl.get(..i).ok_or(EIO)?.contains(d) {
            return Err(EUCLEAN);
        }
    }
    Ok(out)
}

pub(super) fn candidate(
    v: &Volume,
    ctx: *mut c_void,
    b: &BitmapMap,
    old_disk: u64,
    scratch: &mut [u8],
) -> Res<u64> {
    let next = old_disk
        .checked_div(CLUSTER)
        .ok_or(EIO)?
        .checked_add(1)
        .ok_or(OVERFLOW)?;
    let total = alloc_geometry(v)?;
    let lcn = if next >= FIRST_LCN && next < total - 1 && !volume_bit(v, ctx, b, next, None)? {
        next
    } else {
        select_lcn(v, ctx, b, scratch)?
    };
    lcn.checked_mul(CLUSTER).ok_or(OVERFLOW)
}

pub(super) fn emit_pair(out: &mut [u8], at: usize, clusters: u8, delta: i64) -> Res<usize> {
    if clusters == 0 || delta == 0 {
        return Err(EUCLEAN);
    }
    let raw = delta.to_le_bytes();
    let mut width = 1usize;
    while width < 8 && signed_var(raw.get(..width).ok_or(EIO)?)? != delta {
        width += 1;
    }
    *out.get_mut(at).ok_or(EIO)? = (width as u8) << 4 | 1;
    *out.get_mut(at.checked_add(1).ok_or(OVERFLOW)?).ok_or(EIO)? = clusters;
    let pos = at.checked_add(2).ok_or(OVERFLOW)?;
    put(out, pos, raw.get(..width).ok_or(EIO)?)?;
    pos.checked_add(width).ok_or(OVERFLOW)
}
fn mapping_pairs(first_lcn: u64, second_lcn: u64, out: &mut [u8]) -> Res<usize> {
    if first_lcn == 0 || second_lcn == 0 || first_lcn == second_lcn {
        return Err(EUCLEAN);
    }
    let a = i64::try_from(first_lcn).map_err(|_| OVERFLOW)?;
    let b = i64::try_from(second_lcn).map_err(|_| OVERFLOW)?;
    let mut at = emit_pair(out, 0, if a.checked_add(1) == Some(b) { 2 } else { 1 }, a)?;
    if a.checked_add(1) != Some(b) {
        at = emit_pair(out, at, 1, b.checked_sub(a).ok_or(OVERFLOW)?)?;
    }
    *out.get_mut(at).ok_or(EIO)? = 0;
    at.checked_add(1).ok_or(OVERFLOW)
}
fn matches_map(runs: &Runs, first: u64, second: u64) -> bool {
    if runs.covered != MAX_TWO || first == second {
        return false;
    }
    if first.checked_add(CLUSTER) == Some(second) {
        runs.count == 1
            && runs.values.first()
                == Some(&Run {
                    logical: 0,
                    bytes: MAX_TWO,
                    disk: first,
                })
    } else {
        runs.count == 2
            && runs.values.first()
                == Some(&Run {
                    logical: 0,
                    bytes: CLUSTER,
                    disk: first,
                })
            && runs.values.get(1)
                == Some(&Run {
                    logical: CLUSTER,
                    bytes: CLUSTER,
                    disk: second,
                })
    }
}

fn replace_two(
    record: &mut [u8],
    attr_at: usize,
    old_disk: u64,
    new_disk: u64,
    new_size: u64,
) -> Res<()> {
    let a = data_attr(record)?.ok_or(EUCLEAN)?;
    let at = (a.raw.as_ptr() as usize)
        .checked_sub(record.as_ptr() as usize)
        .ok_or(EIO)?;
    if at != attr_at
        || a.resident
        || a.named
        || a.flags != 0
        || u64_at(a.raw, 40)? != CLUSTER
        || !(CLUSTER + 1..=MAX_TWO).contains(&new_size)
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
    let mut pairs = [0u8; 32];
    let len = mapping_pairs(old_disk / CLUSTER, new_disk / CLUSTER, &mut pairs)?;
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
    p64(a, 24, 1)?;
    p16(a, 32, 64)?;
    p64(a, 40, MAX_TWO)?;
    p64(a, 48, new_size)?;
    p64(a, 56, new_size)?;
    put(a, 64, pairs.get(..len).ok_or(EIO)?)?;
    p32(record, 24, u32::try_from(new_used).map_err(|_| OVERFLOW)?)?;
    Ok(())
}

fn mutate_two(v: &Volume, place: TwoPlacement, spec: ResizeSpec<'_>, blocks: &mut [u8]) -> Res<()> {
    if blocks.len() != TWO_BYTES || !(CLUSTER + 1..=MAX_TWO).contains(&spec.new_size) {
        return Err(EOPNOTSUPP);
    }
    let p = place.p;
    let (dirty, rest) = blocks.split_at_mut(4096);
    let (data, rest) = rest.split_at_mut(8192); // logical old/new cluster pair
    let (bitmap, rest) = rest.split_at_mut(4096);
    let (target, parent) = rest.split_at_mut(4096);
    let rec = block_record(v, p.target, target)?;
    fixup(rec)?;
    let old = existing_one(v, rec, spec.seq)?;
    let id = old.id;
    if old.disk != place.old_disk || id.parent != spec.parent || id.parent_seq != spec.parent_seq {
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
    // Keep old logical bytes, discard old slack and all free-cluster
    // contents before applying user input. This also zeroes final slack.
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
    p64(&mut new_key, 40, MAX_TWO)?;
    p64(&mut new_key, 48, spec.new_size)?;
    let k = new_key.get(..id.key_len).ok_or(EIO)?;
    put(rec, id.key_at, k)?;
    p64(rec, id.si_at.checked_add(8).ok_or(OVERFLOW)?, spec.time)?;
    p64(rec, id.si_at.checked_add(16).ok_or(OVERFLOW)?, spec.time)?;
    replace_two(rec, old.attr_at, place.old_disk, p.data, spec.new_size)?;
    let a = data_attr(rec)?.ok_or(EUCLEAN)?;
    let (runs, size, init) = a.nonresident(v.geometry, false)?;
    if !matches_map(&runs, place.old_disk, p.data) || size != spec.new_size || init != size {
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

pub(crate) fn prepare_two(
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
) -> Res<(u64, u16, [u64; TWO_BLOCKS])> {
    if blocks.len() != TWO_BYTES || scratch.len() != MAX_RECORD {
        return Err(EINVAL);
    }
    if !(CLUSTER + 1..=MAX_TWO).contains(&new_size) || input.len() > 8192 || off > new_size {
        return Err(EOPNOTSUPP);
    }
    let old = existing_one(v, v.record(ctx, number, scratch)?, seq)?;
    let id = old.id;
    let b = volume_bitmap(v, ctx, scratch)?;
    let new_disk = candidate(v, ctx, &b, old.disk, scratch)?;
    let p = placement(v, j, &b, id.parent, number, old.disk, new_disk)?;
    let pl = p.plan();
    for (disk, b) in pl.iter().zip(blocks.chunks_exact_mut(4096)) {
        disk_read(ctx, v.geometry.volume_bytes, *disk, b)?;
    }
    audit_claims(
        v,
        ctx,
        &b,
        p.p,
        &p.claims(number),
        Some(AuditOverlay::two(p.p, blocks)),
        scratch,
    )?;
    mutate_two(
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
    Ok((id.parent, id.parent_seq, pl))
}

#[cfg(not(test))]
#[inline(never)]
pub(crate) fn recover_two(
    v: &Volume,
    ctx: *mut c_void,
    j: &journal::Journal,
    io: &mut KernelJournalIo,
    work: &mut [u8],
    scratch: &mut [u8],
    current: &mut [u8],
) -> Res<[u64; TWO_BLOCKS]> {
    use journal::Io;
    let h = j.header;
    let b = volume_bitmap(v, ctx, scratch)?;
    let first = h.items.get(1).ok_or(EIO)?.target;
    let second = h.items.get(2).ok_or(EIO)?.target;
    let p = placement(v, &j.desc, &b, h.offset, h.target_number, first, second)?;
    let pl = p.plan();
    j.compare_plan(&pl)?;
    let area = work.get_mut(..2 * TWO_BYTES).ok_or(EINVAL)?;
    let (old, new) = area.split_at_mut(TWO_BYTES);
    if scratch.len() != MAX_RECORD || current.len() != MAX_RECORD {
        return Err(EINVAL);
    }
    for i in 0..TWO_BLOCKS {
        let at = i.checked_mul(4096).ok_or(OVERFLOW)?;
        let end = at.checked_add(4096).ok_or(OVERFLOW)?;
        let a = old.get_mut(at..end).ok_or(EIO)?;
        let n = new.get_mut(at..end).ok_or(EIO)?;
        j.read_old(io, i, a)?;
        j.read_new(io, i, n)?;
        io.read(*pl.get(i).ok_or(EIO)?, current)?;
        if h.committed() && i != 0 && current != n {
            return Err(EUCLEAN);
        }
        for k in 0..4096 {
            let c = current.get(k).ok_or(EIO)?;
            if c != a.get(k).ok_or(EIO)? && c != n.get(k).ok_or(EIO)? {
                return Err(EUCLEAN);
            }
        }
    }
    audit_claims(
        v,
        ctx,
        &b,
        p.p,
        &p.claims(h.target_number),
        Some(AuditOverlay::two(p.p, old)),
        scratch,
    )?;
    scratch.copy_from_slice(bytes(new, 4 * 4096, 4096)?);
    let rec = block_record(v, p.p.target, scratch)?;
    fixup(rec)?;
    if u16_at(rec, 16)? != h.target_sequence || u16_at(rec, 22)? & 3 != 1 {
        return Err(EUCLEAN);
    }
    let a = data_attr(rec)?.ok_or(EUCLEAN)?;
    if a.resident || a.named || a.flags != 0 || u64_at(a.raw, 40)? != MAX_TWO {
        return Err(EUCLEAN);
    }
    let (runs, size, init) = a.nonresident(v.geometry, false)?;
    if size != h.argument || init != size || !matches_map(&runs, first, second) {
        return Err(EUCLEAN);
    }
    let mut time = None;
    visit(rec, |a| {
        if a.kind == 0x10 {
            if time.is_some() || !a.resident || a.value()?.len() != 72 {
                return Err(EUCLEAN);
            }
            time = Some(u64_at(a.value()?, 8)?);
        }
        Ok(())
    })?;
    let off = usize::try_from(h.write_offset).map_err(|_| OVERFLOW)?;
    let input = bytes(bytes(new, 4096, 8192)?, off, h.write_length as usize)?;
    mutate_two(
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
            time: time.ok_or(EUCLEAN)?,
        },
        old,
    )?;
    if old != new {
        return Err(EUCLEAN);
    }
    Ok(pl)
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_two_prepare(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *const c_void,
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
    if ctx.is_null()
        || blocks.is_null()
        || scratch.is_null()
        || parent.is_null()
        || parent_seq.is_null()
        || caller_plan.is_null()
        || len > 8192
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
    let b = unsafe { slice::from_raw_parts_mut(blocks, TWO_BYTES) };
    let s = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let out = unsafe { slice::from_raw_parts_mut(caller_plan, TWO_BLOCKS) };
    match prepare_two(
        v, ctx, &j.desc, number, seq, new_size, off, input, time, b, s,
    ) {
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
pub(crate) unsafe extern "C" fn rntfs_two_commit(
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
) -> i32 {
    if ctx.is_null()
        || new_blocks.is_null()
        || caller_plan.is_null()
        || scratch.is_null()
        || len > 8192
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
    let b = unsafe { slice::from_raw_parts(new_blocks, TWO_BYTES) };
    let caller = unsafe { slice::from_raw_parts(caller_plan, TWO_BLOCKS) };
    let work_len = match small_metadata_workspace_len(TWO_BLOCKS, workspace_len) {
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
        let map = volume_bitmap(v, ctx, s)?;
        let disk = candidate(v, ctx, &map, old.disk, s)?;
        let p = placement(v, &j.desc, &map, parent, number, old.disk, disk)?;
        let pl = p.plan();
        if pl != caller {
            return Err(EUCLEAN);
        }
        audit_claims(v, ctx, &map, p.p, &p.claims(number), None, s)?;
        let mut io = KernelJournalIo {
            ctx,
            limit: v.geometry.volume_bytes,
        };
        j.transact_two(
            &mut io, number, seq, parent, parent_seq, new_size, off, len as u32, &pl, b, work,
        )
    };
    match commit() {
        Ok(()) => 0,
        Err(e) => e,
    }
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_two_refresh(
    ctx: *mut c_void,
    state: *const c_void,
    file_state: *mut c_void,
    number: u64,
    seq: u16,
    new_size: u64,
    first: u64,
    second: u64,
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
    match FileMapping::new(v, ctx, number, seq, s, r) {
        Ok(f)
            if f.resident_len.is_none()
                && !f.listed
                && f.compression_unit == 0
                && f.size == new_size
                && f.initialized == new_size
                && matches_map(&f.runs, first, second) =>
        {
            match unsafe {
                super::mapped::publish_bounded_mapping(file_state, &f, &[first], &[first, second])
            } {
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
    fn geometry() -> Geometry {
        Geometry {
            volume_bytes: CLUSTER * (1 << 20),
            sector: 512,
            cluster: CLUSTER,
            record_size: 1024,
            mft_offset: 4 * CLUSTER,
            serial: 1,
        }
    }
    #[test]
    fn signed_mapping_pair_width_boundaries_and_contiguous_coalescing() {
        for (a, b) in [
            (16, 17),
            (127, 255),
            (128, 255),
            (256, 128),
            (256, 127),
            (32769, 1),
            (127, 999999),
            (999999, 127),
        ] {
            let mut out = [0u8; 32];
            let used = mapping_pairs(a, b, &mut out).unwrap();
            let runs = Runs::decode(&out[..used], geometry(), false).unwrap();
            assert!(matches_map(&runs, a * CLUSTER, b * CLUSTER));
            assert_eq!(out[used - 1], 0);
        }
        let mut out = [0u8; 32];
        assert_eq!(mapping_pairs(16, 17, &mut out).unwrap(), 4);
        assert_eq!(&out[..4], &[0x11, 2, 16, 0]);
        // First positive value needs 2 bytes; -128 fits 1 byte.
        let n = mapping_pairs(256, 128, &mut out).unwrap();
        assert_eq!(&out[..n], &[0x21, 1, 0, 1, 0x11, 1, 0x80, 0]);
        let n = mapping_pairs(256, 127, &mut out).unwrap();
        assert_eq!(&out[..n], &[0x21, 1, 0, 1, 0x21, 1, 0x7f, 0xff, 0]);
        assert!(mapping_pairs(11, 11, &mut out).is_err());
        assert!(mapping_pairs(0, 11, &mut out).is_err());
        assert!(mapping_pairs(11, 0, &mut out).is_err());
    }
    #[test]
    fn far_signed_second_run_preserves_instance_and_record_tail() {
        let mut rec = [0u8; 1024];
        let mut key = [0; MAX_FN];
        let n = make_filename(&mut key, 40, 2, b"alpha.txt", 12345678).unwrap();
        new_file_record(&mut rec, 60, 7, 9, 258, 12345678, &key[..n]).unwrap();
        fixup(&mut rec).unwrap();
        let a = data_attr(&rec).unwrap().unwrap();
        let at = a.raw.as_ptr() as usize - rec.as_ptr() as usize;
        let old_len = a.raw.len();
        let id = u16_at(a.raw, 14).unwrap();
        replace_data_nonresident(&mut rec, at, old_len, 999999, 708).unwrap();
        let a = data_attr(&rec).unwrap().unwrap();
        let old_len = a.raw.len();
        let old_used = u32_at(&rec, 24).unwrap() as usize;
        let tail = rec[at + old_len..old_used].to_vec();
        replace_two(&mut rec, at, 999999 * CLUSTER, 127 * CLUSTER, 8192).unwrap();
        let a = data_attr(&rec).unwrap().unwrap();
        assert_eq!(u16_at(a.raw, 14).unwrap(), id);
        assert!(a.raw.len() > old_len);
        let used = u32_at(&rec, 24).unwrap() as usize;
        assert_eq!(&rec[at + a.raw.len()..used], tail.as_slice());
        seal_usa(&mut rec).unwrap();
        fixup(&mut rec).unwrap();
        let a = data_attr(&rec).unwrap().unwrap();
        let (runs, size, init) = a.nonresident(geometry(), false).unwrap();
        assert_eq!((size, init), (8192, 8192));
        assert!(matches_map(&runs, 999999 * CLUSTER, 127 * CLUSTER));
    }
}

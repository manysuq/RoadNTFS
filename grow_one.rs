// SPDX-License-Identifier: GPL-2.0-only
//! Experimental positive-size resize within one *already allocated* 4 KiB
//! ordinary nonresident cluster. No allocate/free bitmap changes. Old full
//! data, MFT target/parent and dirty blocks journaled, same exact owner proof.
#![cfg_attr(test, allow(dead_code))]
use super::*;

pub(crate) const GROW_BLOCKS: usize = 4;
pub(crate) const GROW_BYTES: usize = GROW_BLOCKS * 4096;

#[derive(Clone, Copy)]
pub(super) struct Existing {
    pub(super) id: Identity,
    pub(super) disk: u64,
    pub(super) size: u64,
    pub(super) attr_at: usize,
}

// Only the same strict ordinary SI/FN/unnamed DATA file identity accepted
// for promotion, with the one difference that DATA is one allocated run.
pub(super) fn existing_one(v: &Volume, record: &[u8], seq: u16) -> Res<Existing> {
    if u16_at(record, 22)? & 3 != 1
        || u16_at(record, 16)? != seq
        || seq == 0
        || u64_at(record, 32)? != 0
        || u16_at(record, 18)? != 1
    {
        return Err(EOPNOTSUPP);
    }
    let mut key = None;
    let mut si = None;
    let mut data = None;
    visit(record, |a| {
        if a.named || a.flags != 0 {
            return Err(EOPNOTSUPP);
        }
        match a.kind {
            0x10 => {
                if si.is_some() || !a.resident {
                    return Err(EOPNOTSUPP);
                }
                let value = a.value()?;
                if value.len() != 72
                    || u32_at(value, 32)? & (0x1 | 0x4 | 0x200 | 0x400 | 0x800 | 0x4000) != 0
                {
                    return Err(EOPNOTSUPP);
                }
                si = Some(value_offset(record, a)?.0);
            }
            FILE_NAME => {
                if key.is_some() || !a.resident {
                    return Err(EOPNOTSUPP);
                }
                let value = a.value()?;
                let n = *value.get(64).ok_or(EIO)? as usize;
                if n == 0
                    || n > MAX_NAME
                    || value.len() != 66usize.checked_add(n * 2).ok_or(OVERFLOW)?
                    || !matches!(*value.get(65).ok_or(EIO)?, 0 | 1)
                {
                    return Err(EOPNOTSUPP);
                }
                let mut name = [0u8; MAX_NAME];
                for (dst, word) in name
                    .iter_mut()
                    .zip(bytes(value, 66, n * 2)?.chunks_exact(2))
                {
                    let u = u16_at(word, 0)?;
                    if u > 127 {
                        return Err(EOPNOTSUPP);
                    }
                    *dst = u as u8;
                }
                valid_name(name.get(..n).ok_or(EIO)?)?;
                let r = u64_at(value, 0)?;
                let (at, len) = value_offset(record, a)?;
                key = Some((r & REF_MASK, (r >> 48) as u16, at, len));
            }
            DATA => {
                if data.is_some() || a.resident || u64_at(a.raw, 40)? != CLUSTER {
                    return Err(EOPNOTSUPP);
                }
                let (runs, size, init) = a.nonresident(v.geometry, false)?;
                if !(1..=CLUSTER).contains(&size)
                    || init != size
                    || runs.count != 1
                    || runs.covered != CLUSTER
                {
                    return Err(EOPNOTSUPP);
                }
                let run = runs.values.first().ok_or(EIO)?;
                if run.logical != 0
                    || run.disk == SPARSE
                    || run.disk % CLUSTER != 0
                    || run.bytes != CLUSTER
                {
                    return Err(EUCLEAN);
                }
                let attr_at = (a.raw.as_ptr() as usize)
                    .checked_sub(record.as_ptr() as usize)
                    .ok_or(EIO)?;
                data = Some((run.disk, size, attr_at));
            }
            _ => return Err(EOPNOTSUPP),
        }
        Ok(())
    })?;
    let (parent, parent_seq, key_at, key_len) = key.ok_or(EOPNOTSUPP)?;
    if parent < 16 || parent_seq == 0 {
        return Err(EOPNOTSUPP);
    }
    let (disk, size, attr_at) = data.ok_or(EOPNOTSUPP)?;
    Ok(Existing {
        id: Identity {
            parent,
            parent_seq,
            key_at,
            key_len,
            si_at: si.ok_or(EOPNOTSUPP)?,
        },
        disk,
        size,
        attr_at,
    })
}

fn plan(p: AllocationPlacement) -> [u64; GROW_BLOCKS] {
    [p.dirty.disk, p.data, p.target.disk, p.parent.disk]
}

fn mutate_grow(
    v: &Volume,
    p: AllocationPlacement,
    spec: ResizeSpec<'_>,
    blocks: &mut [u8],
) -> Res<()> {
    if blocks.len() != GROW_BYTES || !(1..=CLUSTER).contains(&spec.new_size) {
        return Err(EOPNOTSUPP);
    }
    let (dirty, rest) = blocks.split_at_mut(4096);
    let (data, rest) = rest.split_at_mut(4096);
    let (target, parent) = rest.split_at_mut(4096);
    let record = block_record(v, p.target, target)?;
    fixup(record)?;
    let old = existing_one(v, record, spec.seq)?;
    let id = old.id;
    if old.disk != p.data || id.parent != spec.parent || id.parent_seq != spec.parent_seq {
        return Err(EUCLEAN);
    }
    let end = spec
        .off
        .checked_add(spec.input.len() as u64)
        .ok_or(OVERFLOW)?;
    if old.size == spec.new_size
        || (spec.input.is_empty() && spec.off != 0)
        || (!spec.input.is_empty() && (end <= old.size || end != spec.new_size))
    {
        return Err(EOPNOTSUPP);
    }
    // Existing initialized bytes remain, except overwrite/truncate.
    // Previous uninitialized/slack bytes never become visible on growth.
    data.get_mut(usize::try_from(old.size).map_err(|_| OVERFLOW)?..)
        .ok_or(EIO)?
        .fill(0);
    put(
        data,
        usize::try_from(spec.off).map_err(|_| OVERFLOW)?,
        spec.input,
    )?;
    data.get_mut(usize::try_from(spec.new_size).map_err(|_| OVERFLOW)?..)
        .ok_or(EIO)?
        .fill(0);
    let mut old_key = [0u8; MAX_FN];
    let mut new_key = [0u8; MAX_FN];
    let k = bytes(record, id.key_at, id.key_len)?;
    put(&mut old_key, 0, k)?;
    put(&mut new_key, 0, k)?;
    p64(&mut new_key, 16, spec.time)?;
    p64(&mut new_key, 24, spec.time)?;
    p64(&mut new_key, 40, CLUSTER)?;
    p64(&mut new_key, 48, spec.new_size)?;
    let k = new_key.get(..id.key_len).ok_or(EIO)?;
    put(record, id.key_at, k)?;
    p64(record, id.si_at.checked_add(8).ok_or(OVERFLOW)?, spec.time)?;
    p64(record, id.si_at.checked_add(16).ok_or(OVERFLOW)?, spec.time)?;
    // Attribute header stays nonresident with same instance and runlist,
    // allocated size and valid bit. Only data/initialized sizes change.
    p64(
        record,
        old.attr_at.checked_add(48).ok_or(OVERFLOW)?,
        spec.new_size,
    )?;
    p64(
        record,
        old.attr_at.checked_add(56).ok_or(OVERFLOW)?,
        spec.new_size,
    )?;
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
        k,
    )?;
    seal_usa(par)?;
    set_dirty_record(v, p.dirty, dirty)
}

pub(crate) fn prepare_grow(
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
) -> Res<(u64, u16, [u64; GROW_BLOCKS])> {
    if blocks.len() != GROW_BYTES || scratch.len() != MAX_RECORD {
        return Err(EINVAL);
    }
    if !(1..=CLUSTER).contains(&new_size) || input.len() > 4096 || off > new_size {
        return Err(EOPNOTSUPP);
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
        Some(AuditOverlay::grow(p, blocks)),
        scratch,
    )?;
    mutate_grow(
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
pub(crate) fn recover_grow(
    v: &Volume,
    ctx: *mut c_void,
    j: &journal::Journal,
    io: &mut KernelJournalIo,
    work: &mut [u8],
    scratch: &mut [u8],
    current: &mut [u8],
) -> Res<[u64; GROW_BLOCKS]> {
    use journal::Io;
    let h = j.header;
    let bitmap = volume_bitmap(v, ctx, scratch)?;
    let disk = h.items.get(1).ok_or(EIO)?.target;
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
    let area = work.get_mut(..2 * GROW_BYTES).ok_or(EINVAL)?;
    let (old, new) = area.split_at_mut(GROW_BYTES);
    if scratch.len() != MAX_RECORD || current.len() != MAX_RECORD {
        return Err(EINVAL);
    }
    for i in 0..GROW_BLOCKS {
        let at = i.checked_mul(4096).ok_or(OVERFLOW)?;
        let end = at.checked_add(4096).ok_or(OVERFLOW)?;
        let a = old.get_mut(at..end).ok_or(EIO)?;
        let b = new.get_mut(at..end).ok_or(EIO)?;
        j.read_old(io, i, a)?;
        j.read_new(io, i, b)?;
        io.read(*pl.get(i).ok_or(EIO)?, current)?;
        if h.committed() && i != 0 && current != b {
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
        Some(AuditOverlay::grow(p, old)),
        scratch,
    )?;
    scratch.copy_from_slice(bytes(new, 2 * 4096, 4096)?);
    let rec = block_record(v, p.target, scratch)?;
    fixup(rec)?;
    let new_mapping = existing_one(v, rec, h.target_sequence)?;
    if new_mapping.disk != disk
        || new_mapping.size != h.argument
        || new_mapping.id.parent != h.offset
        || new_mapping.id.parent_seq as u64 != h.length
    {
        return Err(EUCLEAN);
    }
    let time = u64_at(rec, new_mapping.id.si_at.checked_add(8).ok_or(OVERFLOW)?)?;
    let off = usize::try_from(h.write_offset).map_err(|_| OVERFLOW)?;
    let input = bytes(bytes(new, 4096, 4096)?, off, h.write_length as usize)?;
    mutate_grow(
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
    Ok(pl)
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_grow_prepare(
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
        || len > 4096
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
    let b = unsafe { slice::from_raw_parts_mut(blocks, GROW_BYTES) };
    let s = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let out = unsafe { slice::from_raw_parts_mut(caller_plan, GROW_BLOCKS) };
    match prepare_grow(
        v, ctx, &j.desc, number, seq, new_size, off, input, time, b, s,
    ) {
        Ok((n, ps, pl)) => {
            unsafe {
                parent.write(n);
                parent_seq.write(ps);
            }
            out.copy_from_slice(&pl);
            0
        }
        Err(e) => e,
    }
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_grow_commit(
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
        || len > 4096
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
    let b = unsafe { slice::from_raw_parts(new_blocks, GROW_BYTES) };
    let caller = unsafe { slice::from_raw_parts(caller_plan, GROW_BLOCKS) };
    let work_len = match small_metadata_workspace_len(GROW_BLOCKS, workspace_len) {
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
        let mut io = KernelJournalIo {
            ctx,
            limit: v.geometry.volume_bytes,
        };
        j.transact_grow_one(
            &mut io, number, seq, parent, parent_seq, new_size, off, len as u32, &pl, b, work,
        )
    };
    match commit() {
        Ok(()) => 0,
        Err(e) => e,
    }
}

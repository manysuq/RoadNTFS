// SPDX-License-Identifier: GPL-2.0-only
//! Bounded resident-file mutations of exact keys in allocated internal
//! I30 nodes, using the same full-tree strict subtree bounds proof as
//! resident-root separator operations. No separator deletion/rebalance.
use super::*;

fn route_allocated_separator(
    v: &Volume,
    ctx: *mut c_void,
    table: &[u8],
    e: &Existing,
    number: u64,
    seq: u16,
    destination: Option<&[u8]>,
    old: Option<Overlay<'_>>,
    scratch: &mut [u8],
    work: &mut [u8],
) -> Res<Route> {
    let (slot, rest) = work.split_at_mut_checked(BLOCK).ok_or(EIO)?;
    let (audit, mask) = rest.split_at_mut_checked(BLOCK).ok_or(EIO)?;
    let mut key = [0u8; MAX_FN];
    let new_name = if let Some(name) = destination {
        let n = make_filename(&mut key, e.parent, e.pseq, name, 0)?;
        Some(bytes(&key, 66, n.checked_sub(66).ok_or(EIO)?)?)
    } else {
        None
    };
    route(
        v,
        ctx,
        table,
        e.parent,
        e.pseq,
        e.name()?,
        Search::Separator {
            reference: number | ((seq as u64) << 48),
            key: e.key()?,
            new_name,
            allocated: true,
        },
        old,
        scratch,
        slot,
        audit,
        mask,
    )
}

fn replace_internal_separator(
    v: &Volume,
    node: &mut [u8],
    r: Route,
    parent: u64,
    pseq: u16,
    number: u64,
    seq: u16,
    old: &[u8],
    new: &[u8],
) -> Res<()> {
    fixup_indx(node)?;
    if r.depth == 0 || r.vcn == ROOT || u64_at(node, 16)? != r.vcn {
        return Err(EUCLEAN);
    }
    let (mut at, used, allocated, internal) = node_header(node, false)?;
    if !internal {
        return Err(EOPNOTSUPP);
    }
    let h = node.get_mut(24..).ok_or(EIO)?;
    let mut found = None;
    loop {
        let e = entry(h, at, used, true, parent, pseq, v.records)?;
        if e.terminal {
            break;
        }
        if e.reference == number | ((seq as u64) << 48) {
            if found.is_some() || e.key != old {
                return Err(EUCLEAN);
            }
            found = Some((at, e.len, e.child.ok_or(EUCLEAN)?));
        }
        at = at.checked_add(e.len).ok_or(OVERFLOW)?;
    }
    let (at, old_entry, child) = found.ok_or(EUCLEAN)?;
    if old.len() == new.len() {
        put(h, at.checked_add(16).ok_or(OVERFLOW)?, new)?;
        return seal_indx(node);
    }
    let new_entry = align8(16usize.checked_add(new.len()).ok_or(OVERFLOW)?)?
        .checked_add(8)
        .ok_or(OVERFLOW)?;
    let next = used
        .checked_sub(old_entry)
        .and_then(|x| x.checked_add(new_entry))
        .ok_or(OVERFLOW)?;
    if next > allocated {
        return Err(ENOSPC);
    }
    let old_end = at.checked_add(old_entry).ok_or(OVERFLOW)?;
    let new_end = at.checked_add(new_entry).ok_or(OVERFLOW)?;
    let mut header = [0u8; 16];
    header.copy_from_slice(bytes(h, at, 16)?);
    let tail = used.checked_sub(old_end).ok_or(EIO)?;
    if new_end > old_end {
        for i in (0..tail).rev() {
            let b = *h.get(old_end.checked_add(i).ok_or(OVERFLOW)?).ok_or(EIO)?;
            *h.get_mut(new_end.checked_add(i).ok_or(OVERFLOW)?)
                .ok_or(EIO)? = b;
        }
    } else {
        for i in 0..tail {
            let b = *h.get(old_end.checked_add(i).ok_or(OVERFLOW)?).ok_or(EIO)?;
            *h.get_mut(new_end.checked_add(i).ok_or(OVERFLOW)?)
                .ok_or(EIO)? = b;
        }
        h.get_mut(next..used).ok_or(EIO)?.fill(0);
    }
    let entry = h.get_mut(at..new_end).ok_or(EIO)?;
    entry.fill(0);
    put(entry, 0, &header)?;
    p16(entry, 8, u16::try_from(new_entry).map_err(|_| OVERFLOW)?)?;
    p16(entry, 10, u16::try_from(new.len()).map_err(|_| OVERFLOW)?)?;
    p16(entry, 12, 1)?;
    put(entry, 16, new)?;
    p64(entry, new_entry.checked_sub(8).ok_or(EIO)?, child)?;
    p32(h, 4, u32::try_from(next).map_err(|_| OVERFLOW)?)?;
    seal_indx(node)
}
fn mutate_resize_allocated(
    v: &Volume,
    p: ResizePlacement,
    spec: ResizeSpec<'_>,
    r: Route,
    blocks: &mut [u8],
    scratch: &mut [u8],
) -> Res<()> {
    if blocks.len() != RESIZE_BYTES || scratch.len() != BLOCK || spec.new_size > MAX_RESIDENT_SIZE {
        return Err(EOPNOTSUPP);
    }
    let (dirty, rest) = blocks.split_at_mut(BLOCK);
    let (target, node) = rest.split_at_mut(BLOCK);
    let record = block_record(v, p.target, target)?;
    fixup(record)?;
    let id = identity(record, spec.seq)?;
    if id.parent != spec.parent || id.parent_seq != spec.parent_seq {
        return Err(EUCLEAN);
    }
    let (old_at, old_size) = resident_value(record, spec.seq)?;
    let end = spec
        .off
        .checked_add(spec.input.len() as u64)
        .ok_or(OVERFLOW)?;
    if spec.input.is_empty() {
        if spec.off != 0 {
            return Err(EINVAL);
        }
    } else if end > spec.new_size || spec.new_size != (old_size as u64).max(end) {
        return Err(EOPNOTSUPP);
    }
    let size = usize::try_from(spec.new_size).map_err(|_| OVERFLOW)?;
    let payload = scratch.get_mut(..size).ok_or(EIO)?;
    payload.fill(0);
    put(payload, 0, bytes(record, old_at, old_size.min(size))?)?;
    put(
        payload,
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
    p64(&mut new_key, 40, spec.new_size)?;
    p64(&mut new_key, 48, spec.new_size)?;
    let new_key = bytes(&new_key, 0, id.key_len)?;
    put(record, id.key_at, new_key)?;
    p64(record, id.si_at.checked_add(8).ok_or(OVERFLOW)?, spec.time)?;
    p64(record, id.si_at.checked_add(16).ok_or(OVERFLOW)?, spec.time)?;
    let a = data_attr(record)?.ok_or(EIO)?;
    let at = (a.raw.as_ptr() as usize)
        .checked_sub(record.as_ptr() as usize)
        .ok_or(EIO)?;
    replace_resident(record, at, a.raw.len(), payload)?;
    seal_usa(record)?;
    replace_internal_separator(
        v,
        node,
        r,
        spec.parent,
        spec.parent_seq,
        spec.number,
        spec.seq,
        bytes(&old_key, 0, id.key_len)?,
        new_key,
    )?;
    set_dirty_record(v, p.dirty, dirty)
}
fn mutate_rename_allocated(
    v: &Volume,
    p: ResizePlacement,
    spec: Spec<'_>,
    r: Route,
    blocks: &mut [u8],
) -> Res<()> {
    if blocks.len() != RESIZE_BYTES || spec.number < 24 {
        return Err(EINVAL);
    }
    valid_name(spec.name)?;
    let (dirty, rest) = blocks.split_at_mut(BLOCK);
    let (target, node) = rest.split_at_mut(BLOCK);
    let rec = block_record(v, p.target, target)?;
    fixup(rec)?;
    let id = identity(rec, spec.seq)?;
    if id.parent != spec.parent || id.parent_seq != spec.parent_seq {
        return Err(EUCLEAN);
    }
    let mut old_key = [0u8; MAX_FN];
    let mut new_key = [0u8; MAX_FN];
    put(&mut old_key, 0, bytes(rec, id.key_at, id.key_len)?)?;
    put(&mut new_key, 0, bytes(rec, id.key_at, 66)?)?;
    p64(&mut new_key, 24, spec.time)?;
    *new_key.get_mut(64).ok_or(EIO)? = spec.name.len() as u8;
    for (i, c) in spec.name.iter().enumerate() {
        p16(
            &mut new_key,
            66usize
                .checked_add(i.checked_mul(2).ok_or(OVERFLOW)?)
                .ok_or(OVERFLOW)?,
            *c as u16,
        )?;
    }
    let key = bytes(
        &new_key,
        0,
        66usize
            .checked_add(spec.name.len().checked_mul(2).ok_or(OVERFLOW)?)
            .ok_or(OVERFLOW)?,
    )?;
    let mut attr = None;
    visit(rec, |a| {
        if a.kind == FILE_NAME {
            if attr.is_some() {
                return Err(EUCLEAN);
            }
            attr = Some((
                (a.raw.as_ptr() as usize)
                    .checked_sub(rec.as_ptr() as usize)
                    .ok_or(EIO)?,
                a.raw.len(),
            ));
        }
        Ok(())
    })?;
    let (at, len) = attr.ok_or(EIO)?;
    p64(rec, id.si_at.checked_add(16).ok_or(OVERFLOW)?, spec.time)?;
    replace_resident(rec, at, len, key)?;
    seal_usa(rec)?;
    replace_internal_separator(
        v,
        node,
        r,
        spec.parent,
        spec.parent_seq,
        spec.number,
        spec.seq,
        bytes(&old_key, 0, id.key_len)?,
        key,
    )?;
    set_dirty_record(v, p.dirty, dirty)
}
#[cfg(not(test))]
pub(crate) fn recover(
    v: &Volume,
    ctx: *mut c_void,
    table: &[u8],
    j: &journal::Journal,
    io: &mut KernelJournalIo,
    work: &mut [u8],
    scratch: &mut [u8],
    current: &mut [u8],
) -> Res<[u64; 3]> {
    let h = &j.header;
    let p = resize_placement(v, &j.desc, h.offset, h.target_number)?;
    let disk = h.items.get(2).ok_or(EIO)?.target;
    let plan = index_resize_plan(v, &j.desc, p, disk)?;
    let area = work.get_mut(..2 * RESIZE_BYTES + WORK).ok_or(EINVAL)?;
    let (payloads, extra) = area.split_at_mut(2 * RESIZE_BYTES);
    load_namespace_recovery(j, io, &plan, payloads, current)?;
    let (old, new) = payloads.split_at_mut(RESIZE_BYTES);
    let overlay = Some(Overlay { plan: &plan, old });
    let new_overlay = Some(Overlay {
        plan: &plan,
        old: new,
    });
    let e = existing(v, ctx, h.target_number, h.target_sequence, scratch, overlay)?;
    let d = existing(
        v,
        ctx,
        h.target_number,
        h.target_sequence,
        scratch,
        new_overlay,
    )?;
    if e.parent != h.offset || e.pseq as u64 != h.length || d.parent != e.parent || d.pseq != e.pseq
    {
        return Err(EUCLEAN);
    }
    let rename = h.kind == journal::KIND_INDEX_ALLOCATED_SEPARATOR_RENAME;
    if !rename && d.name()? != e.name()? {
        return Err(EUCLEAN);
    }
    let r = route_allocated_separator(
        v,
        ctx,
        table,
        &e,
        h.target_number,
        h.target_sequence,
        if rename { Some(d.name()?) } else { None },
        overlay,
        scratch,
        extra,
    )?;
    if r.depth == 0 || r.vcn == ROOT || r.disk != disk {
        return Err(EUCLEAN);
    }
    let bm = mft_bitmap(v, ctx, scratch)?;
    prove_ownership(v, ctx, &bm, e.parent, &plan, 2, None, scratch, overlay)?;
    let rec = old_record(v, ctx, h.target_number, scratch, new_overlay)?;
    let id = identity(rec, h.target_sequence)?;
    if rename {
        let time = u64_at(rec, id.si_at.checked_add(16).ok_or(OVERFLOW)?)?;
        mutate_rename_allocated(
            v,
            p,
            Spec {
                parent: e.parent,
                parent_seq: e.pseq,
                number: h.target_number,
                seq: h.target_sequence,
                name: d.name()?,
                time,
            },
            r,
            old,
        )?;
    } else {
        let time = u64_at(rec, id.si_at.checked_add(8).ok_or(OVERFLOW)?)?;
        let (at, size) = resident_value(rec, h.target_sequence)?;
        if size as u64 != h.argument {
            return Err(EUCLEAN);
        }
        let off = usize::try_from(h.write_offset).map_err(|_| OVERFLOW)?;
        let n = h.write_length as usize;
        if off.checked_add(n).ok_or(OVERFLOW)? > size {
            return Err(EUCLEAN);
        }
        let input = current.get_mut(..n).ok_or(EIO)?;
        input.copy_from_slice(bytes(rec, at.checked_add(off).ok_or(OVERFLOW)?, n)?);
        mutate_resize_allocated(
            v,
            p,
            ResizeSpec {
                number: h.target_number,
                seq: h.target_sequence,
                parent: e.parent,
                parent_seq: e.pseq,
                new_size: h.argument,
                off: h.write_offset,
                input,
                time,
            },
            r,
            old,
            scratch,
        )?;
    }
    if old != new {
        return Err(EUCLEAN);
    }
    Ok(plan)
}
#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_index_allocated_separator_resize(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *mut c_void,
    table: *const u8,
    number: u64,
    seq: u16,
    new_size: u64,
    off: u64,
    len: usize,
    input: *const u8,
    time: u64,
    blocks: *mut u8,
    scratch: *mut u8,
    work: *mut u8,
    attempted: *mut u8,
) -> i32 {
    if ctx.is_null()
        || table.is_null()
        || blocks.is_null()
        || scratch.is_null()
        || work.is_null()
        || attempted.is_null()
        || len > MAX_RESIDENT_SIZE as usize
        || (len != 0 && input.is_null())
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
    let t = unsafe { slice::from_raw_parts(table, UPCASE_BYTES) };
    let b = unsafe { slice::from_raw_parts_mut(blocks, RESIZE_BYTES) };
    let s = unsafe { slice::from_raw_parts_mut(scratch, BLOCK) };
    let w = unsafe { slice::from_raw_parts_mut(work, WORK) };
    let data = if len == 0 {
        &[]
    } else {
        unsafe { slice::from_raw_parts(input, len) }
    };
    let mut exec = || -> Res<()> {
        let e = existing(v, ctx, number, seq, s, None)?;
        let p = resize_placement(v, &j.desc, e.parent, number)?;
        let r = route_allocated_separator(v, ctx, t, &e, number, seq, None, None, s, w)?;
        if r.depth == 0 || r.vcn == ROOT {
            return Err(EUCLEAN);
        }
        let plan = index_resize_plan(v, &j.desc, p, r.disk)?;
        for (off, block) in plan.iter().zip(b.chunks_exact_mut(BLOCK)) {
            disk_read(ctx, v.geometry.volume_bytes, *off, block)?;
        }
        let overlay = Some(Overlay {
            plan: &plan,
            old: b,
        });
        let bm = mft_bitmap(v, ctx, s)?;
        prove_ownership(v, ctx, &bm, e.parent, &plan, 2, None, s, overlay)?;
        mutate_resize_allocated(
            v,
            p,
            ResizeSpec {
                number,
                seq,
                parent: e.parent,
                parent_seq: e.pseq,
                new_size,
                off,
                input: data,
                time,
            },
            r,
            b,
            s,
        )?;
        let mut io = KernelJournalIo {
            ctx,
            limit: v.geometry.volume_bytes,
        };
        unsafe {
            attempted.write(1);
        }
        j.transact_namespace(
            &mut io,
            journal::KIND_INDEX_ALLOCATED_SEPARATOR_RESIZE,
            number,
            seq,
            e.parent,
            e.pseq,
            new_size,
            off,
            u32::try_from(len).map_err(|_| OVERFLOW)?,
            &plan,
            b,
            s,
        )
    };
    match exec() {
        Ok(()) => 0,
        Err(e) => e,
    }
}
#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_index_allocated_separator_rename(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *mut c_void,
    table: *const u8,
    parent: u64,
    pseq: u16,
    number: u64,
    seq: u16,
    name: *const u8,
    len: usize,
    time: u64,
    blocks: *mut u8,
    scratch: *mut u8,
    work: *mut u8,
    attempted: *mut u8,
) -> i32 {
    if ctx.is_null()
        || table.is_null()
        || name.is_null()
        || blocks.is_null()
        || scratch.is_null()
        || work.is_null()
        || attempted.is_null()
        || len == 0
        || len > MAX_NAME
        || number < 24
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
    let t = unsafe { slice::from_raw_parts(table, UPCASE_BYTES) };
    let n = unsafe { slice::from_raw_parts(name, len) };
    let b = unsafe { slice::from_raw_parts_mut(blocks, RESIZE_BYTES) };
    let s = unsafe { slice::from_raw_parts_mut(scratch, BLOCK) };
    let w = unsafe { slice::from_raw_parts_mut(work, WORK) };
    let mut exec = || -> Res<()> {
        let e = existing(v, ctx, number, seq, s, None)?;
        if e.parent != parent || e.pseq != pseq {
            return Err(EUCLEAN);
        }
        let p = resize_placement(v, &j.desc, parent, number)?;
        let r = route_allocated_separator(v, ctx, t, &e, number, seq, Some(n), None, s, w)?;
        if r.depth == 0 || r.vcn == ROOT {
            return Err(EUCLEAN);
        }
        let plan = index_resize_plan(v, &j.desc, p, r.disk)?;
        for (off, block) in plan.iter().zip(b.chunks_exact_mut(BLOCK)) {
            disk_read(ctx, v.geometry.volume_bytes, *off, block)?;
        }
        let overlay = Some(Overlay {
            plan: &plan,
            old: b,
        });
        let bm = mft_bitmap(v, ctx, s)?;
        prove_ownership(v, ctx, &bm, parent, &plan, 2, None, s, overlay)?;
        mutate_rename_allocated(
            v,
            p,
            Spec {
                parent,
                parent_seq: pseq,
                number,
                seq,
                name: n,
                time,
            },
            r,
            b,
        )?;
        let mut io = KernelJournalIo {
            ctx,
            limit: v.geometry.volume_bytes,
        };
        unsafe {
            attempted.write(1);
        }
        j.transact_namespace(
            &mut io,
            journal::KIND_INDEX_ALLOCATED_SEPARATOR_RENAME,
            number,
            seq,
            parent,
            pseq,
            0,
            0,
            0,
            &plan,
            b,
            s,
        )
    };
    match exec() {
        Ok(()) => 0,
        Err(e) => e,
    }
}

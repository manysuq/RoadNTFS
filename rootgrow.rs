// SPDX-License-Identifier: GPL-2.0-only
//! Promote a full resident internal I30 root to one allocated internal
//! INDX node, preserving all old separator keys and child VCNs.
use super::*;

fn direct_root(
    v: &Volume,
    ctx: *mut c_void,
    parent: u64,
    pseq: u16,
    old: Option<Overlay<'_>>,
    scratch: &mut [u8],
    slot: &mut [u8],
    bitmap: &mut [u8],
) -> Res<()> {
    let rec = old_record(v, ctx, parent, scratch, old)?;
    parent_security(rec, pseq)?;
    let tree = strict_tree(v, ctx, rec, bitmap)?;
    let (mut at, used, _, internal) = node_header(tree.root, true)?;
    if !internal {
        return Err(EOPNOTSUPP);
    }
    let h = tree.root.get(16..).ok_or(EIO)?;
    let mut keys = 0usize;
    loop {
        let e = entry(h, at, used, true, parent, pseq, v.records)?;
        let child = e.child.ok_or(EUCLEAN)?;
        let disk = leaf_physical(v, &tree, child)?;
        if let Some(raw) = old.map_or(Ok(None), |o| o.block(disk))? {
            slot.copy_from_slice(raw);
        } else {
            disk_read(ctx, v.geometry.volume_bytes, disk, slot)?;
        }
        fixup_indx(slot)?;
        if u64_at(slot, 16)? != child || node_header(slot, false)?.3 {
            return Err(EOPNOTSUPP);
        }
        if e.terminal {
            break;
        }
        keys = keys.checked_add(1).ok_or(OVERFLOW)?;
        at = at.checked_add(e.len).ok_or(OVERFLOW)?;
    }
    if keys == 0 {
        return Err(EOPNOTSUPP);
    }
    Ok(())
}
fn fill_internal(node: &mut [u8], vcn: u64, entries: &[u8]) -> Res<()> {
    let used = 40usize.checked_add(entries.len()).ok_or(OVERFLOW)?;
    if node.len() != BLOCK || used > BLOCK - 24 {
        return Err(ENOSPC);
    }
    node.fill(0);
    put(node, 0, b"INDX")?;
    p16(node, 4, 40)?;
    p16(node, 6, 9)?;
    p16(node, 40, 1)?;
    p64(node, 16, vcn)?;
    p32(node, 24, 40)?;
    p32(node, 28, u32::try_from(used).map_err(|_| OVERFLOW)?)?;
    p32(node, 32, (BLOCK - 24) as u32)?;
    *node.get_mut(36).ok_or(EIO)? = 1;
    put(node, 64, entries)?;
    seal_indx(node)
}
fn mutate_root(
    v: &Volume,
    p: Place,
    parent: u64,
    pseq: u16,
    blocks: &mut [u8],
    scratch: &mut [u8],
) -> Res<()> {
    if blocks.len() != CREATE_BYTES || scratch.len() != BLOCK {
        return Err(EINVAL);
    }
    let (dirty, rest) = blocks.split_at_mut(BLOCK);
    let (node, rest) = rest.split_at_mut(BLOCK);
    let (bitmap, parent_block) = rest.split_at_mut(BLOCK);
    let record = block_record(v, p.parent, parent_block)?;
    fixup(record)?;
    let attrs = index_attrs(v, record, pseq)?;
    let root = bytes(record, attrs.value_at, attrs.value_len)?;
    let (first, used, _, internal) = node_header(root, true)?;
    if !internal {
        return Err(EUCLEAN);
    }
    let first_entry = entry(
        root.get(16..).ok_or(EIO)?,
        first,
        used,
        true,
        parent,
        pseq,
        v.records,
    )?;
    if first_entry.terminal {
        return Err(EOPNOTSUPP);
    }
    // Recovery deliberately selects this exact first resident-root key
    // to re-walk the old tree. Prove its bounded encoding BEFORE writing,
    // so a valid runtime transaction never becomes unrecoverable later.
    let mut first_name = [0u8; MAX_NAME];
    let _ = ascii_key(first_entry.name, &mut first_name)?;
    if first_entry.key.len() > MAX_FN {
        return Err(EOPNOTSUPP);
    }
    let entries = bytes(
        root,
        16usize.checked_add(first).ok_or(OVERFLOW)?,
        used.checked_sub(first).ok_or(EIO)?,
    )?;
    fill_internal(node, attrs.blocks, entries)?;
    let mut newroot = internal_root()?;
    p64(&mut newroot, 48, attrs.blocks)?;
    replace_resident(record, attrs.root_at, attrs.root_len, &newroot)?;
    extend_allocation(v, record, pseq, p.data / BLOCK as u64, scratch)?;
    seal_usa(record)?;
    let b = bitmap.get_mut(p.bitmap.inner).ok_or(EIO)?;
    if *b & p.bitmap.mask != 0 {
        return Err(EUCLEAN);
    }
    *b |= p.bitmap.mask;
    set_dirty_record(v, p.dirty, dirty)
}
fn ascii_key(raw: &[u8], name: &mut [u8; MAX_NAME]) -> Res<usize> {
    let n = raw.len() / 2;
    if n == 0 || n > MAX_NAME || raw.len() % 2 != 0 {
        return Err(EOPNOTSUPP);
    }
    for (out, unit) in name.iter_mut().zip(raw.chunks_exact(2)) {
        *out = u8::try_from(u16_at(unit, 0)?).map_err(|_| EOPNOTSUPP)?;
    }
    valid_name(bytes(name, 0, n)?)?;
    Ok(n)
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
) -> Res<[u64; 4]> {
    let h = &j.header;
    let vol = volume_bitmap(v, ctx, scratch)?;
    let disk = h.items.get(1).ok_or(EIO)?.target;
    if disk % BLOCK as u64 != 0 {
        return Err(EUCLEAN);
    }
    let p = place(v, &j.desc, &vol, h.target_number, disk / BLOCK as u64)?;
    let plan = p.plan();
    let area = work.get_mut(..2 * CREATE_BYTES + WORK).ok_or(EINVAL)?;
    let (payloads, extra) = area.split_at_mut(2 * CREATE_BYTES);
    load_namespace_recovery(j, io, &plan, payloads, current)?;
    let (old, new) = payloads.split_at_mut(CREATE_BYTES);
    let overlay = Some(Overlay { plan: &plan, old });
    let (slot, rest) = extra.split_at_mut(BLOCK);
    let (audit, mask) = rest.split_at_mut(BLOCK);
    direct_root(
        v,
        ctx,
        h.target_number,
        h.target_sequence,
        overlay,
        scratch,
        slot,
        audit,
    )?;
    // Select any exact existing resident-root key to drive the complete
    // old-tree in-order validator; no untrusted raw child route is accepted.
    let rec = old_record(v, ctx, h.target_number, scratch, overlay)?;
    let a = index_attrs(v, rec, h.target_sequence)?;
    let root = bytes(rec, a.value_at, a.value_len)?;
    let (first, used, _, _) = node_header(root, true)?;
    let e = entry(
        root.get(16..).ok_or(EIO)?,
        first,
        used,
        true,
        h.target_number,
        h.target_sequence,
        v.records,
    )?;
    if e.terminal {
        return Err(EOPNOTSUPP);
    }
    let mut name = [0u8; MAX_NAME];
    let n = ascii_key(e.name, &mut name)?;
    let mut key = [0u8; MAX_FN];
    let k = e.key.len();
    put(&mut key, 0, e.key)?;
    let reference = e.reference;
    let r = route(
        v,
        ctx,
        table,
        h.target_number,
        h.target_sequence,
        bytes(&name, 0, n)?,
        Search::Separator {
            reference,
            key: bytes(&key, 0, k)?,
            new_name: None,
            allocated:false,
        },
        overlay,
        scratch,
        slot,
        audit,
        mask,
    )?;
    if r.depth != 0 || r.vcn != ROOT || r.disk != p.parent.disk {
        return Err(EUCLEAN);
    }
    let bm = mft_bitmap(v, ctx, scratch)?;
    audit_ownership(v, ctx, &bm, Some(&vol), &plan, &ROLES, scratch, overlay)?;
    mutate_root(v, p, h.target_number, h.target_sequence, old, slot)?;
    if old != new {
        return Err(EUCLEAN);
    }
    Ok(plan)
}
#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_index_root_promote(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *mut c_void,
    table: *const u8,
    parent: u64,
    pseq: u16,
    name: *const u8,
    len: usize,
    retired: *const u8,
    blocks: *mut u8,
    scratch: *mut u8,
    work: *mut u8,
    attempted: *mut u8,
) -> i32 {
    if ctx.is_null()
        || table.is_null()
        || name.is_null()
        || retired.is_null()
        || blocks.is_null()
        || scratch.is_null()
        || work.is_null()
        || attempted.is_null()
        || len == 0
        || len > MAX_NAME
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
    let retired = unsafe { slice::from_raw_parts(retired, RETIRED_BYTES) };
    let b = unsafe { slice::from_raw_parts_mut(blocks, CREATE_BYTES) };
    let s = unsafe { slice::from_raw_parts_mut(scratch, BLOCK) };
    let w = unsafe { slice::from_raw_parts_mut(work, WORK) };
    let (slot, rest) = w.split_at_mut(BLOCK);
    let (audit, mask) = rest.split_at_mut(BLOCK);
    let mut exec = || -> Res<()> {
        geometry(v)?;
        let r = route(
            v,
            ctx,
            t,
            parent,
            pseq,
            n,
            Search::Insert { fit: false },
            None,
            s,
            slot,
            audit,
            mask,
        )?;
        if r.depth != 1 {
            return Err(EOPNOTSUPP);
        }
        // An actual direct-leaf split must be necessary, and both its
        // new child storage and the later create's MFT slot available.
        disk_read(ctx, v.geometry.volume_bytes, r.disk, slot)?;
        fixup_indx(slot)?;
        let (_, used, allocated, internal) = node_header(slot, false)?;
        if internal || u64_at(slot, 16)? != r.vcn {
            return Err(EUCLEAN);
        }
        let need = align8(16usize.checked_add(66 + 2 * len).ok_or(OVERFLOW)?)?;
        if used.checked_add(need).ok_or(OVERFLOW)? <= allocated {
            return Err(EOPNOTSUPP);
        }
        let m = median(v, slot, parent, pseq)?;
        let e = median_entry(v, slot, m, parent, pseq)?;
        let mut mid = [0u8; MAX_NAME];
        let _ = ascii_key(e.name, &mut mid)?;
        let bm = mft_bitmap(v, ctx, s)?;
        let _ = select_free(v, ctx, &j.desc, &bm, parent, retired, s)?;
        let vol = volume_bitmap(v, ctx, s)?;
        let lcn = select_lcn(v, ctx, &vol, s)?;
        // Prove the existing split would fail on parent record capacity;
        // mutate only this discarded scratch, never an on-disk block.
        let _ = v.record(ctx, parent, s)?;
        let rec = s.get_mut(..v.geometry.record_size).ok_or(EIO)?;
        let a = index_attrs(v, rec, pseq)?;
        let median_raw = bytes(slot, 24usize.checked_add(m.at).ok_or(OVERFLOW)?, m.len)?;
        match extend_root(v, rec, pseq, parent, r.vcn, a, median_raw, audit) {
            Err(ENOSPC) => {}
            Err(e) => return Err(e),
            Ok(()) => match extend_allocation(v, rec, pseq, lcn, audit) {
                Err(ENOSPC) => {}
                Err(e) => return Err(e),
                Ok(()) => return Err(EOPNOTSUPP),
            },
        }
        let p = place(v, &j.desc, &vol, parent, lcn)?;
        let plan = p.plan();
        for (off, block) in plan.iter().zip(b.chunks_exact_mut(BLOCK)) {
            disk_read(ctx, v.geometry.volume_bytes, *off, block)?;
        }
        let overlay = Some(Overlay {
            plan: &plan,
            old: b,
        });
        audit_ownership(v, ctx, &bm, Some(&vol), &plan, &ROLES, s, overlay)?;
        mutate_root(v, p, parent, pseq, b, slot)?;
        let mut io = KernelJournalIo {
            ctx,
            limit: v.geometry.volume_bytes,
        };
        unsafe {
            attempted.write(1);
        }
        j.transact_namespace(
            &mut io,
            journal::KIND_INDEX_ROOT_PROMOTE,
            parent,
            pseq,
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

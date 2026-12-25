// SPDX-License-Identifier: GPL-2.0-only
//! Split a full leaf below a depth-two allocated internal INDX parent.
//! Resident root and existing sibling nodes are unchanged. No deeper
//! splitting or internal-parent capacity expansion.
use super::*;
const DEEP_COUNT: usize = 6;
const DEEP_BYTES: usize = DEEP_COUNT * BLOCK;

#[derive(Clone, Copy)]
struct DeepPlace {
    base: Place,
    old_leaf: u64,
    internal: u64,
}
impl DeepPlace {
    fn plan(&self) -> [u64; DEEP_COUNT] {
        [
            self.base.dirty.disk,
            self.base.data,
            self.base.bitmap.disk,
            self.base.parent.disk,
            self.old_leaf,
            self.internal,
        ]
    }
}
fn deep_place(
    v: &Volume,
    j: &journal::Desc,
    b: &BitmapMap,
    number: u64,
    lcn: u64,
    leaf: u64,
    internal: u64,
) -> Res<DeepPlace> {
    let base = place(v, j, b, number, lcn)?;
    validate_leaf_disk(v, j, &base.plan(), leaf)?;
    validate_leaf_disk(
        v,
        j,
        &[
            base.dirty.disk,
            base.data,
            base.bitmap.disk,
            base.parent.disk,
            leaf,
        ],
        internal,
    )?;
    Ok(DeepPlace {
        base,
        old_leaf: leaf,
        internal,
    })
}
fn roles_deep(number: u64) -> [Owner; DEEP_COUNT] {
    [
        Owner::MftData,
        Owner::Free,
        Owner::VolumeBitmap,
        Owner::MftData,
        Owner::Index(number),
        Owner::Index(number),
    ]
}
fn extend_internal(
    v: &Volume,
    node: &mut [u8],
    parent: u64,
    pseq: u16,
    old_vcn: u64,
    new_vcn: u64,
    median_raw: &[u8],
) -> Res<()> {
    let (first, used, allocated, internal) = node_header(node, false)?;
    if !internal {
        return Err(EUCLEAN);
    }
    let h = node.get_mut(24..).ok_or(EIO)?;
    let mut at = first;
    let mut found = None;
    loop {
        let e = entry(h, at, used, true, parent, pseq, v.records)?;
        if e.child == Some(old_vcn) {
            if found.is_some() {
                return Err(EUCLEAN);
            }
            found = Some((at, e.len));
        }
        if e.terminal {
            break;
        }
        at = at.checked_add(e.len).ok_or(OVERFLOW)?;
    }
    let (at, oldlen) = found.ok_or(EUCLEAN)?;
    let n = median_raw.len().checked_add(8).ok_or(OVERFLOW)?;
    let next = used.checked_add(n).ok_or(OVERFLOW)?;
    if next > allocated {
        return Err(ENOSPC);
    }
    // Preserve all existing upper-bound keys, their padding and children;
    // only the shifted former upper-bound child's VCN is changed.
    for i in (at..used).rev() {
        let b = *h.get(i).ok_or(EIO)?;
        *h.get_mut(i.checked_add(n).ok_or(OVERFLOW)?).ok_or(EIO)? = b;
    }
    put(h, at, median_raw)?;
    p16(
        h,
        at.checked_add(8).ok_or(OVERFLOW)?,
        u16::try_from(n).map_err(|_| OVERFLOW)?,
    )?;
    p16(h, at.checked_add(12).ok_or(OVERFLOW)?, 1)?;
    let after = at.checked_add(n).ok_or(OVERFLOW)?;
    p64(h, after.checked_sub(8).ok_or(EIO)?, old_vcn)?;
    p64(
        h,
        after
            .checked_add(oldlen)
            .and_then(|x| x.checked_sub(8))
            .ok_or(OVERFLOW)?,
        new_vcn,
    )?;
    p32(h, 4, u32::try_from(next).map_err(|_| OVERFLOW)?)?;
    seal_indx(node)
}
fn mutate_deep(
    v: &Volume,
    p: DeepPlace,
    parent: u64,
    pseq: u16,
    blocks: &mut [u8],
    work: &mut [u8],
) -> Res<()> {
    if blocks.len() != DEEP_BYTES || work.len() != BLOCK {
        return Err(EINVAL);
    }
    let (dirty, rest) = blocks.split_at_mut(BLOCK);
    let (new_leaf, rest) = rest.split_at_mut(BLOCK);
    let (bitmap, rest) = rest.split_at_mut(BLOCK);
    let (parent_block, rest) = rest.split_at_mut(BLOCK);
    let (old_leaf, internal) = rest.split_at_mut(BLOCK);
    let rec = block_record(v, p.base.parent, parent_block)?;
    fixup(rec)?;
    let attrs = index_attrs(v, rec, pseq)?;
    fixup_indx(old_leaf)?;
    fixup_indx(internal)?;
    let old_vcn = u64_at(old_leaf, 16)?;
    let parent_vcn = u64_at(internal, 16)?;
    if old_vcn >= attrs.blocks || parent_vcn >= attrs.blocks || old_vcn == parent_vcn {
        return Err(EUCLEAN);
    }
    let m = median(v, old_leaf, parent, pseq)?;
    let e = median_entry(v, old_leaf, m, parent, pseq)?;
    let mut ascii = [0u8; MAX_NAME];
    let n = e.name.len() / 2;
    if n == 0 || n > MAX_NAME {
        return Err(EOPNOTSUPP);
    }
    for (out, unit) in ascii.iter_mut().zip(e.name.chunks_exact(2)) {
        *out = u8::try_from(u16_at(unit, 0)?).map_err(|_| EOPNOTSUPP)?;
    }
    valid_name(bytes(&ascii, 0, n)?)?;
    let absolute = 24usize.checked_add(m.at).ok_or(OVERFLOW)?;
    let suffix = absolute.checked_add(m.len).ok_or(OVERFLOW)?;
    extend_internal(
        v,
        internal,
        parent,
        pseq,
        old_vcn,
        attrs.blocks,
        bytes(old_leaf, absolute, m.len)?,
    )?;
    extend_allocation(v, rec, pseq, p.base.data / BLOCK as u64, work)?;
    let end = 24usize.checked_add(m.used).ok_or(OVERFLOW)?;
    fill_leaf(
        new_leaf,
        attrs.blocks,
        bytes(old_leaf, suffix, end.checked_sub(suffix).ok_or(EIO)?)?,
    )?;
    let term = 24usize.checked_add(m.terminal).ok_or(OVERFLOW)?;
    let mut terminal = [0u8; 16];
    terminal.copy_from_slice(bytes(old_leaf, term, 16)?);
    let next = m.at.checked_add(16).ok_or(OVERFLOW)?;
    put(old_leaf, absolute, &terminal)?;
    old_leaf
        .get_mut(24usize.checked_add(next).ok_or(OVERFLOW)?..end)
        .ok_or(EIO)?
        .fill(0);
    p32(old_leaf, 28, u32::try_from(next).map_err(|_| OVERFLOW)?)?;
    seal_indx(old_leaf)?;
    seal_usa(rec)?;
    let b = bitmap.get_mut(p.base.bitmap.inner).ok_or(EIO)?;
    if *b & p.base.bitmap.mask != 0 {
        return Err(EUCLEAN);
    }
    *b |= p.base.bitmap.mask;
    set_dirty_record(v, p.base.dirty, dirty)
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
) -> Res<[u64; DEEP_COUNT]> {
    let h = &j.header;
    let vol = volume_bitmap(v, ctx, scratch)?;
    let disk = h.items.get(1).ok_or(EIO)?.target;
    let leaf = h.items.get(4).ok_or(EIO)?.target;
    let internal = h.items.get(5).ok_or(EIO)?.target;
    if disk % BLOCK as u64 != 0 {
        return Err(EUCLEAN);
    }
    let p = deep_place(
        v,
        &j.desc,
        &vol,
        h.target_number,
        disk / BLOCK as u64,
        leaf,
        internal,
    )?;
    let plan = p.plan();
    // Two old/new six-block payload sets plus two scratch blocks. The
    // separate current-block scratch is reused for the routing masks.
    let area = work.get_mut(..2 * DEEP_BYTES + 2 * BLOCK).ok_or(EINVAL)?;
    let (payloads, extra) = area.split_at_mut(2 * DEEP_BYTES);
    load_namespace_recovery(j, io, &plan, payloads, current)?;
    let (old, new) = payloads.split_at_mut(DEEP_BYTES);
    let overlay = Some(Overlay { plan: &plan, old });
    let (slot, audit) = extra.split_at_mut(BLOCK);
    slot.copy_from_slice(bytes(old, 4 * BLOCK, BLOCK)?);
    fixup_indx(slot)?;
    let old_vcn = u64_at(slot, 16)?;
    let m = median(v, slot, h.target_number, h.target_sequence)?;
    let e = median_entry(v, slot, m, h.target_number, h.target_sequence)?;
    let reference = e.reference;
    let mut key = [0u8; MAX_FN];
    let klen = e.key.len();
    put(&mut key, 0, e.key)?;
    let mut name = [0u8; MAX_NAME];
    let n = e.name.len() / 2;
    if n == 0 || n > MAX_NAME {
        return Err(EOPNOTSUPP);
    }
    for (out, unit) in name.iter_mut().zip(e.name.chunks_exact(2)) {
        *out = u8::try_from(u16_at(unit, 0)?).map_err(|_| EOPNOTSUPP)?;
    }
    let r = route(
        v,
        ctx,
        table,
        h.target_number,
        h.target_sequence,
        bytes(&name, 0, n)?,
        Search::Existing {
            reference,
            key: bytes(&key, 0, klen)?,
        },
        overlay,
        scratch,
        slot,
        audit,
        current,
    )?;
    if r.depth != 2
        || r.vcn != old_vcn
        || r.disk != leaf
        || r.ancestor_disk != internal
        || r.ancestor_vcn == ROOT
    {
        return Err(EUCLEAN);
    }
    let bm = mft_bitmap(v, ctx, scratch)?;
    audit_ownership(
        v,
        ctx,
        &bm,
        Some(&vol),
        &plan,
        &roles_deep(h.target_number),
        scratch,
        overlay,
    )?;
    mutate_deep(v, p, h.target_number, h.target_sequence, old, slot)?;
    if old != new {
        return Err(EUCLEAN);
    }
    Ok(plan)
}
#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_index_deep_split(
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
    let b = unsafe { slice::from_raw_parts_mut(blocks, DEEP_BYTES) };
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
        if r.depth != 2 || r.ancestor_vcn == ROOT {
            return Err(EOPNOTSUPP);
        }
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
        let _ = median(v, slot, parent, pseq)?;
        let bm = mft_bitmap(v, ctx, s)?;
        let _ = select_free(v, ctx, &j.desc, &bm, parent, retired, s)?;
        let vol = volume_bitmap(v, ctx, s)?;
        let lcn = select_lcn(v, ctx, &vol, s)?;
        let p = deep_place(v, &j.desc, &vol, parent, lcn, r.disk, r.ancestor_disk)?;
        let plan = p.plan();
        for (off, block) in plan.iter().zip(b.chunks_exact_mut(BLOCK)) {
            disk_read(ctx, v.geometry.volume_bytes, *off, block)?;
        }
        let overlay = Some(Overlay {
            plan: &plan,
            old: b,
        });
        audit_ownership(
            v,
            ctx,
            &bm,
            Some(&vol),
            &plan,
            &roles_deep(parent),
            s,
            overlay,
        )?;
        mutate_deep(v, p, parent, pseq, b, slot)?;
        let mut io = KernelJournalIo {
            ctx,
            limit: v.geometry.volume_bytes,
        };
        unsafe {
            attempted.write(1);
        }
        j.transact_namespace(
            &mut io,
            journal::KIND_INDEX_DEEP_SPLIT,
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

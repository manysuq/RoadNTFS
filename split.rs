// SPDX-License-Identifier: GPL-2.0-only
//! Bounded split of a full allocated I30 leaf directly below a resident
//! root. No deeper root expansion/splitting, bitmap growth, or hole reuse.
use super::*;
#[path = "rootgrow.rs"]
pub(crate) mod rootgrow;
#[path = "deepgrow.rs"]
pub(crate) mod deepgrow;
const COUNT: usize = 5;
const BYTES: usize = COUNT * BLOCK;
const MAX_NODES: u64 = 32;
const INSERT_MAX: usize = (16 + MAX_FN + 7) & !7;

#[derive(Clone, Copy)]
struct SplitPlace {
    base: Place,
    old_leaf: u64,
}
impl SplitPlace {
    fn plan(&self) -> [u64; COUNT] {
        [
            self.base.dirty.disk,
            self.base.data,
            self.base.bitmap.disk,
            self.old_leaf,
            self.base.parent.disk,
        ]
    }
}
fn split_place(
    v: &Volume,
    j: &journal::Desc,
    b: &BitmapMap,
    number: u64,
    lcn: u64,
    old_leaf: u64,
) -> Res<SplitPlace> {
    let base = place(v, j, b, number, lcn)?;
    validate_leaf_disk(v, j, &base.plan(), old_leaf)?;
    Ok(SplitPlace { base, old_leaf })
}
fn roles(number: u64) -> [Owner; COUNT] {
    [
        Owner::MftData,
        Owner::Free,
        Owner::VolumeBitmap,
        Owner::Index(number),
        Owner::MftData,
    ]
}

#[derive(Clone, Copy)]
struct Median {
    at: usize,
    len: usize,
    terminal: usize,
    used: usize,
}
fn median(v: &Volume, leaf: &[u8], parent: u64, pseq: u16) -> Res<Median> {
    let (first, used, allocated, internal) = node_header(leaf, false)?;
    if internal || allocated != BLOCK - 24 {
        return Err(EOPNOTSUPP);
    }
    let h = leaf.get(24..).ok_or(EIO)?;
    let mut at = first;
    let terminal = loop {
        let e = entry(h, at, used, false, parent, pseq, v.records)?;
        if e.terminal {
            break at;
        }
        at = at.checked_add(e.len).ok_or(OVERFLOW)?;
    };
    let terminal_len = used.checked_sub(terminal).ok_or(EIO)?;
    if terminal_len != 16 {
        return Err(EUCLEAN);
    }
    let mut chosen = None;
    let mut best = usize::MAX;
    at = first;
    while at < terminal {
        let e = entry(h, at, used, false, parent, pseq, v.records)?;
        let end = at.checked_add(e.len).ok_or(OVERFLOW)?;
        let left = at.checked_sub(first).ok_or(EIO)?;
        let right = terminal.checked_sub(end).ok_or(EIO)?;
        // Both children must be nonempty and have enough space for ANY
        // subsequent name accepted by the current bounded creator.
        if left != 0
            && right != 0
            && at.checked_add(terminal_len + INSERT_MAX).ok_or(OVERFLOW)? <= allocated
            && 40usize
                .checked_add(right)
                .and_then(|n| n.checked_add(terminal_len + INSERT_MAX))
                .ok_or(OVERFLOW)?
                <= allocated
        {
            let imbalance = left.abs_diff(right);
            if imbalance < best {
                best = imbalance;
                chosen = Some(Median {
                    at,
                    len: e.len,
                    terminal,
                    used,
                });
            }
        }
        at = end;
    }
    chosen.ok_or(ENOSPC)
}
fn median_entry<'a>(
    v: &Volume,
    leaf: &'a [u8],
    m: Median,
    parent: u64,
    pseq: u16,
) -> Res<Entry<'a>> {
    entry(
        leaf.get(24..).ok_or(EIO)?,
        m.at,
        m.used,
        false,
        parent,
        pseq,
        v.records,
    )
}

#[derive(Clone, Copy)]
struct IndexAttrs {
    root_at: usize,
    root_len: usize,
    value_at: usize,
    value_len: usize,
    alloc_at: usize,
    alloc_len: usize,
    blocks: u64,
}
fn index_attrs(v: &Volume, rec: &[u8], pseq: u16) -> Res<IndexAttrs> {
    parent_security(rec, pseq)?;
    if u16_at(rec, 22)? != 3 || u16_at(rec, 18)? != 1 {
        return Err(EOPNOTSUPP);
    }
    let mut root = None;
    let mut alloc = None;
    let mut bitmap = None;
    let mut previous = 0;
    visit(rec, |a| {
        if a.kind < previous {
            return Err(EUCLEAN);
        }
        previous = a.kind;
        if matches!(a.kind, ATTR_LIST | REPARSE_POINT) {
            return Err(EOPNOTSUPP);
        }
        if !matches!(a.kind, INDEX_ROOT | INDEX_ALLOCATION | BITMAP) {
            return Ok(());
        }
        if a.flags != 0 || !a.is_i30()? {
            return Err(EOPNOTSUPP);
        }
        let at = (a.raw.as_ptr() as usize)
            .checked_sub(rec.as_ptr() as usize)
            .ok_or(EIO)?;
        match a.kind {
            INDEX_ROOT if root.is_none() && a.resident => {
                let (vo, vl) = value_offset(rec, a)?;
                let value = a.value()?;
                if u32_at(value, 0)? != FILE_NAME
                    || u32_at(value, 4)? != 1
                    || u32_at(value, 8)? != BLOCK as u32
                    || value.get(12) != Some(&1)
                    || !node_header(value, true)?.3
                {
                    return Err(EOPNOTSUPP);
                }
                root = Some((at, a.raw.len(), vo, vl));
            }
            INDEX_ALLOCATION if alloc.is_none() && !a.resident => {
                let list = RunList::new(a, v.geometry, false)?;
                let allocated = list.fully_allocated(a)?;
                if allocated != u64_at(a.raw, 48)?
                    || allocated != u64_at(a.raw, 56)?
                    || allocated % BLOCK as u64 != 0
                {
                    return Err(EUCLEAN);
                }
                let n = allocated / BLOCK as u64;
                if n == 0 || n >= MAX_NODES {
                    return Err(ENOSPC);
                }
                alloc = Some((at, a.raw.len(), n));
            }
            BITMAP if bitmap.is_none() && a.resident => {
                bitmap = Some(value_offset(rec, a)?);
            }
            _ => return Err(EOPNOTSUPP),
        }
        Ok(())
    })?;
    let (root_at, root_len, value_at, value_len) = root.ok_or(EOPNOTSUPP)?;
    let (alloc_at, alloc_len, blocks) = alloc.ok_or(EOPNOTSUPP)?;
    let (bitmap_at, blen) = bitmap.ok_or(EOPNOTSUPP)?;
    let bitmap = bytes(rec, bitmap_at, blen)?;
    if (blen as u64).checked_mul(8).ok_or(OVERFLOW)? < blocks {
        return Err(EUCLEAN);
    }
    for (i,&byte) in bitmap.iter().enumerate() {
        let start=(i as u64).checked_mul(8).ok_or(OVERFLOW)?;
        let remaining=blocks.saturating_sub(start).min(8);
        let expected=1u16.checked_shl(remaining as u32).and_then(|n|n.checked_sub(1)).ok_or(OVERFLOW)? as u8;
        if byte!=expected {return Err(EOPNOTSUPP);}
    }
    Ok(IndexAttrs {
        root_at,
        root_len,
        value_at,
        value_len,
        alloc_at,
        alloc_len,
        blocks,
    })
}

fn extend_root(
    v: &Volume,
    rec: &mut [u8],
    pseq: u16,
    parent: u64,
    old_vcn: u64,
    attrs: IndexAttrs,
    median_raw: &[u8],
    work: &mut [u8],
) -> Res<()> {
    let root = bytes(rec, attrs.value_at, attrs.value_len)?;
    let (first, used, _, internal) = node_header(root, true)?;
    if !internal {
        return Err(EUCLEAN);
    }
    let h = root.get(16..).ok_or(EIO)?;
    let mut at = first;
    let mut found = None;
    let mut count = 0u64;
    loop {
        let e = entry(h, at, used, true, parent, pseq, v.records)?;
        count = count.checked_add(1).ok_or(OVERFLOW)?;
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
    if count != attrs.blocks {
        return Err(EOPNOTSUPP);
    }
    let (at, oldlen) = found.ok_or(EUCLEAN)?;
    let insert = 16usize.checked_add(at).ok_or(OVERFLOW)?;
    let n = median_raw.len().checked_add(8).ok_or(OVERFLOW)?;
    let next_used = used.checked_add(n).ok_or(OVERFLOW)?;
    let next_len = attrs.value_len.checked_add(n).ok_or(OVERFLOW)?;
    let out = work.get_mut(..next_len).ok_or(ENOSPC)?;
    let after = insert.checked_add(n).ok_or(OVERFLOW)?;
    put(out, 0, bytes(root, 0, insert)?)?;
    put(out, insert, median_raw)?;
    put(out, after, root.get(insert..).ok_or(EIO)?)?;
    p16(
        out,
        insert.checked_add(8).ok_or(OVERFLOW)?,
        u16::try_from(n).map_err(|_| OVERFLOW)?,
    )?;
    p16(out, insert.checked_add(12).ok_or(OVERFLOW)?, 1)?;
    p64(out, after.checked_sub(8).ok_or(EIO)?, old_vcn)?;
    p64(
        out,
        after
            .checked_add(oldlen)
            .and_then(|x| x.checked_sub(8))
            .ok_or(OVERFLOW)?,
        attrs.blocks,
    )?;
    p32(out, 20, u32::try_from(next_used).map_err(|_| OVERFLOW)?)?;
    p32(out, 24, u32::try_from(next_used).map_err(|_| OVERFLOW)?)?;
    replace_resident(rec, attrs.root_at, attrs.root_len, out)
}

// Append one mapping pair with a checked signed delta from the previous
// RUN START (not its end). Preserve all previous mapping-pair bytes.
fn extend_allocation(v: &Volume, rec: &mut [u8], pseq: u16, lcn: u64, work: &mut [u8]) -> Res<()> {
    let attrs = index_attrs(v, rec, pseq)?;
    let old = bytes(rec, attrs.alloc_at, attrs.alloc_len)?;
    let ro = u16_at(old, 32)? as usize;
    if ro < 72 || ro % 8 != 0 {
        return Err(EOPNOTSUPP);
    }
    let mut at = ro;
    let mut previous = 0i64;
    let mut count = 0usize;
    loop {
        let h = *old.get(at).ok_or(EIO)?;
        if h == 0 {
            break;
        }
        let n = (h & 15) as usize;
        let o = (h >> 4) as usize;
        if n == 0 || o == 0 || o > 8 {
            return Err(EUCLEAN);
        }
        previous = previous
            .checked_add(signed_var(bytes(
                old,
                at.checked_add(1 + n).ok_or(OVERFLOW)?,
                o,
            )?)?)
            .ok_or(OVERFLOW)?;
        if previous < 0 {
            return Err(EUCLEAN);
        }
        at = at.checked_add(1 + n + o).ok_or(OVERFLOW)?;
        count = count.checked_add(1).ok_or(OVERFLOW)?;
    }
    if count >= MAX_RUNS {
        return Err(ENOSPC);
    }
    let delta = i64::try_from(lcn)
        .map_err(|_| OVERFLOW)?
        .checked_sub(previous)
        .ok_or(OVERFLOW)?;
    if delta == 0 {
        return Err(EUCLEAN);
    }
    let raw = delta.to_le_bytes();
    let mut ob = raw.len();
    while ob > 1 {
        let last = *raw.get(ob - 1).ok_or(EIO)?;
        let before = *raw.get(ob - 2).ok_or(EIO)?;
        if !((last == 0 && before & 0x80 == 0) || (last == 0xff && before & 0x80 != 0)) {
            break;
        }
        ob -= 1;
    }
    let nextal = align8(at.checked_add(3 + ob).ok_or(OVERFLOW)?)?;
    let out = work.get_mut(..nextal).ok_or(ENOSPC)?;
    out.fill(0);
    put(out, 0, bytes(old, 0, at)?)?;
    *out.get_mut(at).ok_or(EIO)? = u8::try_from(ob * 16 + 1).map_err(|_| OVERFLOW)?;
    *out.get_mut(at.checked_add(1).ok_or(OVERFLOW)?).ok_or(EIO)? = 1;
    put(out, at.checked_add(2).ok_or(OVERFLOW)?, bytes(&raw, 0, ob)?)?;
    p32(out, 4, u32::try_from(nextal).map_err(|_| OVERFLOW)?)?;
    p64(out, 24, attrs.blocks)?;
    let nextbytes = attrs
        .blocks
        .checked_add(1)
        .and_then(|n| n.checked_mul(BLOCK as u64))
        .ok_or(OVERFLOW)?;
    for o in [40, 48, 56] {
        p64(out, o, nextbytes)?;
    }
    let used = u32_at(rec, 24)? as usize;
    let oldend = attrs
        .alloc_at
        .checked_add(attrs.alloc_len)
        .ok_or(OVERFLOW)?;
    let newend = attrs.alloc_at.checked_add(nextal).ok_or(OVERFLOW)?;
    let nextused = used
        .checked_sub(attrs.alloc_len)
        .and_then(|n| n.checked_add(nextal))
        .ok_or(OVERFLOW)?;
    if nextused > u32_at(rec, 28)? as usize || oldend > used {
        return Err(ENOSPC);
    }
    let tail = used.checked_sub(oldend).ok_or(EIO)?;
    if newend >= oldend {
        for i in (0..tail).rev() {
            let b = *rec.get(oldend.checked_add(i).ok_or(OVERFLOW)?).ok_or(EIO)?;
            *rec.get_mut(newend.checked_add(i).ok_or(OVERFLOW)?)
                .ok_or(EIO)? = b;
        }
    } else {
        for i in 0..tail {
            let b = *rec.get(oldend.checked_add(i).ok_or(OVERFLOW)?).ok_or(EIO)?;
            *rec.get_mut(newend.checked_add(i).ok_or(OVERFLOW)?)
                .ok_or(EIO)? = b;
        }
        rec.get_mut(nextused..used).ok_or(EIO)?.fill(0);
    }
    put(rec, attrs.alloc_at, out)?;
    p32(rec, 24, u32::try_from(nextused).map_err(|_| OVERFLOW)?)?;
    // Bitmap attribute may have moved. Its old length and contents were
    // validated before resizing the nonresident mapping attribute.
    let mut bitmap = None;
    visit(rec, |a| {
        if a.kind == BITMAP && a.is_i30()? {
            if bitmap.is_some() || !a.resident || a.flags != 0 {
                return Err(EUCLEAN);
            }
            bitmap = Some(value_offset(rec, a)?);
        }
        Ok(())
    })?;
    let (ba, bl) = bitmap.ok_or(EUCLEAN)?;
    if attrs.blocks / 8 >= bl as u64 {
        return Err(ENOSPC);
    }
    let at = ba
        .checked_add((attrs.blocks / 8) as usize)
        .ok_or(OVERFLOW)?;
    let b = rec.get_mut(at).ok_or(EIO)?;
    let mask = 1u8 << (attrs.blocks % 8);
    if *b & mask != 0 {
        return Err(EUCLEAN);
    }
    *b |= mask;
    Ok(())
}

fn fill_leaf(leaf: &mut [u8], vcn: u64, entries: &[u8]) -> Res<()> {
    let used = 40usize.checked_add(entries.len()).ok_or(OVERFLOW)?;
    if used > BLOCK - 24 || leaf.len() != BLOCK {
        return Err(ENOSPC);
    }
    leaf.fill(0);
    put(leaf, 0, b"INDX")?;
    p16(leaf, 4, 40)?;
    p16(leaf, 6, 9)?;
    p16(leaf, 40, 1)?;
    p64(leaf, 16, vcn)?;
    p32(leaf, 24, 40)?;
    p32(leaf, 28, u32::try_from(used).map_err(|_| OVERFLOW)?)?;
    p32(leaf, 32, (BLOCK - 24) as u32)?;
    put(leaf, 64, entries)?;
    seal_indx(leaf)
}
fn mutate_split(
    v: &Volume,
    p: SplitPlace,
    parent: u64,
    pseq: u16,
    blocks: &mut [u8],
    work: &mut [u8],
) -> Res<()> {
    if blocks.len() != BYTES || work.len() != BLOCK {
        return Err(EINVAL);
    }
    let (dirty, rest) = blocks.split_at_mut(BLOCK);
    let (new_leaf, rest) = rest.split_at_mut(BLOCK);
    let (bitmap, rest) = rest.split_at_mut(BLOCK);
    let (old_leaf, parent_block) = rest.split_at_mut(BLOCK);
    let rec = block_record(v, p.base.parent, parent_block)?;
    fixup(rec)?;
    let attrs = index_attrs(v, rec, pseq)?;
    fixup_indx(old_leaf)?;
    let old_vcn = u64_at(old_leaf, 16)?;
    if old_vcn >= attrs.blocks {
        return Err(EUCLEAN);
    }
    let m = median(v, old_leaf, parent, pseq)?;
    let absolute = 24usize.checked_add(m.at).ok_or(OVERFLOW)?;
    let suffix = absolute.checked_add(m.len).ok_or(OVERFLOW)?;
    // Verify that the median is within the bounded name namespace, so
    // recovery can re-route its exact key using the existing full-tree
    // checker. No claim for splitting arbitrary Unicode median names.
    let e = median_entry(v, old_leaf, m, parent, pseq)?;
    let mut ascii = [0u8; MAX_NAME];
    let len = e.name.len() / 2;
    // utf16_name may return a multibyte string; decode exact ASCII units.
    if len == 0 || len > MAX_NAME {
        return Err(EOPNOTSUPP);
    }
    for (out, unit) in ascii.iter_mut().zip(e.name.chunks_exact(2)) {
        *out = u8::try_from(u16_at(unit, 0)?).map_err(|_| EOPNOTSUPP)?;
    }
    valid_name(bytes(&ascii, 0, len)?)?;
    extend_root(
        v,
        rec,
        pseq,
        parent,
        old_vcn,
        attrs,
        bytes(old_leaf, absolute, m.len)?,
        work,
    )?;
    extend_allocation(v, rec, pseq, p.base.data / BLOCK as u64, work)?;
    fill_leaf(
        new_leaf,
        attrs.blocks,
        bytes(
            old_leaf,
            suffix,
            24usize
                .checked_add(m.used)
                .and_then(|n| n.checked_sub(suffix))
                .ok_or(EIO)?,
        )?,
    )?;
    let term = 24usize.checked_add(m.terminal).ok_or(OVERFLOW)?;
    let mut terminal = [0u8; 16];
    terminal.copy_from_slice(bytes(old_leaf, term, 16)?);
    let new_used = m.at.checked_add(16).ok_or(OVERFLOW)?;
    put(old_leaf, absolute, &terminal)?;
    old_leaf
        .get_mut(
            24usize.checked_add(new_used).ok_or(OVERFLOW)?
                ..24usize.checked_add(m.used).ok_or(OVERFLOW)?,
        )
        .ok_or(EIO)?
        .fill(0);
    p32(old_leaf, 28, u32::try_from(new_used).map_err(|_| OVERFLOW)?)?;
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
) -> Res<[u64; COUNT]> {
    let h = &j.header;
    let volume = volume_bitmap(v, ctx, scratch)?;
    let disk = h.items.get(1).ok_or(EIO)?.target;
    let olddisk = h.items.get(3).ok_or(EIO)?.target;
    if disk % BLOCK as u64 != 0 {
        return Err(EUCLEAN);
    }
    let p = split_place(
        v,
        &j.desc,
        &volume,
        h.target_number,
        disk / BLOCK as u64,
        olddisk,
    )?;
    let plan = p.plan();
    // Two payload sets + two additional blocks. The separate current
    // buffer becomes route masks after the old/new byte audit completes.
    let area = work.get_mut(..2 * BYTES + 2 * BLOCK).ok_or(EINVAL)?;
    let (payloads, extra) = area.split_at_mut(2 * BYTES);
    load_namespace_recovery(j, io, &plan, payloads, current)?;
    let (old, new) = payloads.split_at_mut(BYTES);
    let overlay = Some(Overlay { plan: &plan, old });
    let (slot, audit) = extra.split_at_mut(BLOCK);
    slot.copy_from_slice(bytes(old, 3 * BLOCK, BLOCK)?);
    fixup_indx(slot)?;
    let old_vcn = u64_at(slot, 16)?;
    let m = median(v, slot, h.target_number, h.target_sequence)?;
    let e = median_entry(v, slot, m, h.target_number, h.target_sequence)?;
    let reference = e.reference;
    let mut key = [0u8; MAX_FN];
    let klen = e.key.len();
    put(&mut key, 0, e.key)?;
    let mut ascii = [0u8; MAX_NAME];
    let len = e.name.len() / 2;
    if len == 0 || len > MAX_NAME {
        return Err(EOPNOTSUPP);
    }
    for (out, unit) in ascii.iter_mut().zip(e.name.chunks_exact(2)) {
        *out = u8::try_from(u16_at(unit, 0)?).map_err(|_| EOPNOTSUPP)?;
    }
    let r = route(
        v,
        ctx,
        table,
        h.target_number,
        h.target_sequence,
        bytes(&ascii, 0, len)?,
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
    if r.depth != 1 || r.vcn != old_vcn || r.disk != olddisk {
        return Err(EUCLEAN);
    }
    let bm = mft_bitmap(v, ctx, scratch)?;
    audit_ownership(
        v,
        ctx,
        &bm,
        Some(&volume),
        &plan,
        &roles(h.target_number),
        scratch,
        overlay,
    )?;
    mutate_split(v, p, h.target_number, h.target_sequence, old, slot)?;
    if old != new {
        return Err(EUCLEAN);
    }
    Ok(plan)
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_index_split(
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
    let b = unsafe { slice::from_raw_parts_mut(blocks, BYTES) };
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
        let volume = volume_bitmap(v, ctx, s)?;
        let lcn = select_lcn(v, ctx, &volume, s)?;
        let p = split_place(v, &j.desc, &volume, parent, lcn, r.disk)?;
        let plan = p.plan();
        for (disk, dst) in plan.iter().zip(b.chunks_exact_mut(BLOCK)) {
            disk_read(ctx, v.geometry.volume_bytes, *disk, dst)?;
        }
        let overlay = Some(Overlay {
            plan: &plan,
            old: b,
        });
        audit_ownership(
            v,
            ctx,
            &bm,
            Some(&volume),
            &plan,
            &roles(parent),
            s,
            overlay,
        )?;
        mutate_split(v, p, parent, pseq, b, slot)?;
        let mut io = KernelJournalIo {
            ctx,
            limit: v.geometry.volume_bytes,
        };
        unsafe {
            attempted.write(1);
        }
        j.transact_namespace(
            &mut io,
            journal::KIND_INDEX_SPLIT,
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

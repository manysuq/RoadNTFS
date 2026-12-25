// SPDX-License-Identifier: GPL-2.0-only
//! Bounded deletion of a closed ordinary resident regular file keyed in
//! an internal I30 node. Replace the deleted separator by its exact
//! immediate in-order predecessor from a left-subtree rightmost leaf
//! that remains nonempty; no rebalancing, free index block, or root trim.
use super::*;
const DEL_COUNT: usize = 5;
const DEL_BYTES: usize = DEL_COUNT * BLOCK;

#[derive(Clone, Copy)]
struct Pred {
    reference: u64,
    key: [u8; MAX_FN],
    key_len: usize,
    name: [u8; MAX_NAME],
    name_len: usize,
    disk: u64,
    vcn: u64,
}
impl Pred {
    fn key(&self) -> Res<&[u8]> {
        bytes(&self.key, 0, self.key_len)
    }
    fn name(&self) -> Res<&[u8]> {
        bytes(&self.name, 0, self.name_len)
    }
}
fn target_route(
    v: &Volume,
    ctx: *mut c_void,
    table: &[u8],
    target: &Existing,
    number: u64,
    seq: u16,
    allocated: bool,
    old: Option<Overlay<'_>>,
    scratch: &mut [u8],
    work: &mut [u8],
) -> Res<Route> {
    let (slot, rest) = work.split_at_mut_checked(BLOCK).ok_or(EIO)?;
    let (audit, mask) = rest.split_at_mut_checked(BLOCK).ok_or(EIO)?;
    route(
        v,
        ctx,
        table,
        target.parent,
        target.pseq,
        target.name()?,
        Search::Separator {
            reference: number | ((seq as u64) << 48),
            key: target.key()?,
            new_name: None,
            allocated,
        },
        old,
        scratch,
        slot,
        audit,
        mask,
    )
}
fn load_node(
    v: &Volume,
    ctx: *mut c_void,
    tree: &Tree<'_>,
    vcn: u64,
    old: Option<Overlay<'_>>,
    slot: &mut [u8],
) -> Res<u64> {
    let disk = leaf_physical(v, tree, vcn)?;
    if let Some(raw) = old.map_or(Ok(None), |o| o.block(disk))? {
        slot.copy_from_slice(raw);
    } else {
        disk_read(ctx, v.geometry.volume_bytes, disk, slot)?;
    }
    fixup_indx(slot)?;
    if u64_at(slot, 16)? != vcn {
        return Err(EUCLEAN);
    }
    Ok(disk)
}
fn predecessor(
    v: &Volume,
    ctx: *mut c_void,
    table: &[u8],
    target: &Existing,
    number: u64,
    seq: u16,
    r: Route,
    old: Option<Overlay<'_>>,
    scratch: &mut [u8],
    work: &mut [u8],
) -> Res<Pred> {
    let (slot, rest) = work.split_at_mut_checked(BLOCK).ok_or(EIO)?;
    let (audit, mask) = rest.split_at_mut_checked(BLOCK).ok_or(EIO)?;
    let pred = {
        let rec = old_record(v, ctx, target.parent, scratch, old)?;
        let tree = strict_tree(v, ctx, rec, audit)?;
        let root = r.vcn == ROOT;
        let node = if root {
            if r.depth != 0 || mft_block(v, target.parent)?.disk != r.disk {
                return Err(EUCLEAN);
            }
            tree.root
        } else {
            if r.depth == 0 || load_node(v, ctx, &tree, r.vcn, old, slot)? != r.disk {
                return Err(EUCLEAN);
            }
            &*slot
        };
        let (mut at, used, _, internal) = node_header(node, root)?;
        if !internal {
            return Err(EOPNOTSUPP);
        }
        let h = node.get(if root { 16 } else { 24 }..).ok_or(EIO)?;
        let mut left = None;
        loop {
            let e = entry(h, at, used, true, target.parent, target.pseq, v.records)?;
            if e.terminal {
                break;
            }
            if e.reference == number | ((seq as u64) << 48) {
                if left.is_some() || e.key != target.key()? {
                    return Err(EUCLEAN);
                }
                left = e.child;
            }
            at = at.checked_add(e.len).ok_or(OVERFLOW)?;
        }
        let mut child = left.ok_or(EUCLEAN)?;
        let mut visited = [ROOT; INDEX_DEPTH + 1];
        let mut steps = 0usize;
        loop {
            if steps >= INDEX_DEPTH || visited.get(..steps).ok_or(EIO)?.contains(&child) {
                return Err(EUCLEAN);
            }
            *visited.get_mut(steps).ok_or(EIO)? = child;
            steps = steps.checked_add(1).ok_or(OVERFLOW)?;
            let disk = load_node(v, ctx, &tree, child, old, slot)?;
            let (mut at, used, _, internal) = node_header(slot, false)?;
            let h = slot.get(24..).ok_or(EIO)?;
            if internal {
                loop {
                    let e = entry(h, at, used, true, target.parent, target.pseq, v.records)?;
                    if e.terminal {
                        child = e.child.ok_or(EUCLEAN)?;
                        break;
                    }
                    at = at.checked_add(e.len).ok_or(OVERFLOW)?;
                }
                continue;
            }
            let mut last = None;
            let mut count = 0usize;
            loop {
                let e = entry(h, at, used, false, target.parent, target.pseq, v.records)?;
                if e.terminal {
                    break;
                }
                last = Some(e);
                count = count.checked_add(1).ok_or(OVERFLOW)?;
                at = at.checked_add(e.len).ok_or(OVERFLOW)?;
            }
            if count < 2 {
                return Err(EOPNOTSUPP);
            }
            let e = last.ok_or(EUCLEAN)?;
            if e.reference == number | ((seq as u64) << 48) {
                return Err(EUCLEAN);
            }
            let n = e.name.len() / 2;
            if n == 0 || n > MAX_NAME || e.key.len() > MAX_FN {
                return Err(EOPNOTSUPP);
            }
            let mut name = [0u8; MAX_NAME];
            let mut key = [0u8; MAX_FN];
            for (out, unit) in name.iter_mut().zip(e.name.chunks_exact(2)) {
                *out = u8::try_from(u16_at(unit, 0)?).map_err(|_| EOPNOTSUPP)?;
            }
            valid_name(bytes(&name, 0, n)?)?;
            put(&mut key, 0, e.key)?;
            break Pred {
                reference: e.reference,
                key,
                key_len: e.key.len(),
                name,
                name_len: n,
                disk,
                vcn: child,
            };
        }
    };
    // Full old-tree checker independently routes the derived exact
    // predecessor key/ref to the same rightmost leaf. No direct physical
    // address from the separator's child field becomes an unchecked write.
    let found = route(
        v,
        ctx,
        table,
        target.parent,
        target.pseq,
        pred.name()?,
        Search::Existing {
            reference: pred.reference,
            key: pred.key()?,
        },
        old,
        scratch,
        slot,
        audit,
        mask,
    )?;
    if found.disk != pred.disk || found.vcn != pred.vcn || found.depth <= r.depth {
        return Err(EUCLEAN);
    }
    // A native duplicate FILE_NAME can be stale. This bounded mutation
    // refuses such a predecessor rather than promoting stale metadata:
    // exact key bytes must appear exactly once in its live FILE record.
    let rec = old_record(v, ctx, pred.reference & REF_MASK, scratch, old)?;
    if u16_at(rec, 16)? != (pred.reference >> 48) as u16 {
        return Err(EUCLEAN);
    }
    let mut exact = false;
    visit(rec, |a| {
        if a.kind == FILE_NAME && a.value()? == pred.key()? {
            if exact || a.named || !a.resident || a.flags != 0 {
                return Err(EUCLEAN);
            }
            exact = true;
        }
        Ok(())
    })?;
    if !exact {
        return Err(EUCLEAN);
    }
    Ok(pred)
}
fn del_plan(
    v: &Volume,
    j: &journal::Desc,
    p: Placement,
    pred: u64,
    node: u64,
    allocated: bool,
) -> Res<[u64; DEL_COUNT]> {
    validate_leaf_disk(v, j, &p.plan(), pred)?;
    if allocated {
        validate_leaf_disk(
            v,
            j,
            &[
                p.dirty.disk,
                p.target.disk,
                p.bitmap.disk,
                p.parent.disk,
                pred,
            ],
            node,
        )?;
    } else if node != p.parent.disk {
        return Err(EUCLEAN);
    }
    Ok([p.dirty.disk, pred, node, p.target.disk, p.bitmap.disk])
}
fn roles(parent: u64, allocated: bool) -> [Owner; DEL_COUNT] {
    [
        Owner::MftData,
        Owner::Index(parent),
        if allocated {
            Owner::Index(parent)
        } else {
            Owner::MftData
        },
        Owner::MftData,
        Owner::MftBitmap,
    ]
}
#[derive(Clone, Copy)]
struct Hit {
    at: usize,
    len: usize,
    child: u64,
}
fn find_hit(v: &Volume, node: &[u8], root: bool, spec: Spec<'_>, oldkey: &[u8]) -> Res<Hit> {
    let (mut at, used, _, internal) = node_header(node, root)?;
    if !internal {
        return Err(EOPNOTSUPP);
    }
    let h = node.get(if root { 16 } else { 24 }..).ok_or(EIO)?;
    let mut found = None;
    loop {
        let e = entry(h, at, used, true, spec.parent, spec.parent_seq, v.records)?;
        if e.terminal {
            break;
        }
        if e.reference == spec.number | ((spec.seq as u64) << 48) {
            if found.is_some() || e.key != oldkey {
                return Err(EUCLEAN);
            }
            found = Some(Hit {
                at,
                len: e.len,
                child: e.child.ok_or(EUCLEAN)?,
            });
        }
        at = at.checked_add(e.len).ok_or(OVERFLOW)?;
    }
    found.ok_or(EUCLEAN)
}
fn encode_pred(out: &mut [u8], header: &[u8], pred: Pred, child: u64) -> Res<()> {
    out.fill(0);
    put(out, 0, header)?;
    p64(out, 0, pred.reference)?;
    p16(out, 8, u16::try_from(out.len()).map_err(|_| OVERFLOW)?)?;
    p16(out, 10, u16::try_from(pred.key_len).map_err(|_| OVERFLOW)?)?;
    p16(out, 12, 1)?;
    put(out, 16, pred.key()?)?;
    p64(out, out.len().checked_sub(8).ok_or(EIO)?, child)
}
fn replace_root(
    v: &Volume,
    rec: &mut [u8],
    spec: Spec<'_>,
    oldkey: &[u8],
    pred: Pred,
    work: &mut [u8],
) -> Res<()> {
    parent_security(rec, spec.parent_seq)?;
    let mut attr = None;
    visit(rec, |a| {
        if a.kind == INDEX_ROOT && a.is_i30()? {
            if attr.is_some() || !a.resident || a.flags != 0 {
                return Err(EUCLEAN);
            }
            attr = Some((
                (a.raw.as_ptr() as usize)
                    .checked_sub(rec.as_ptr() as usize)
                    .ok_or(EIO)?,
                a.raw.len(),
                value_offset(rec, a)?,
            ));
        }
        Ok(())
    })?;
    let (at, len, (vo, vl)) = attr.ok_or(EOPNOTSUPP)?;
    let root = bytes(rec, vo, vl)?;
    let hit = find_hit(v, root, true, spec, oldkey)?;
    let absolute = 16usize.checked_add(hit.at).ok_or(OVERFLOW)?;
    let new_len = align8(16usize.checked_add(pred.key_len).ok_or(OVERFLOW)?)?
        .checked_add(8)
        .ok_or(OVERFLOW)?;
    let used = u32_at(root, 20)? as usize;
    let next = used
        .checked_sub(hit.len)
        .and_then(|n| n.checked_add(new_len))
        .ok_or(OVERFLOW)?;
    let value_len = vl
        .checked_sub(hit.len)
        .and_then(|n| n.checked_add(new_len))
        .ok_or(OVERFLOW)?;
    let out = work.get_mut(..value_len).ok_or(ENOSPC)?;
    let old_end = absolute.checked_add(hit.len).ok_or(OVERFLOW)?;
    let new_end = absolute.checked_add(new_len).ok_or(OVERFLOW)?;
    put(out, 0, bytes(root, 0, absolute)?)?;
    put(out, new_end, root.get(old_end..).ok_or(EIO)?)?;
    encode_pred(
        out.get_mut(absolute..new_end).ok_or(EIO)?,
        bytes(root, absolute, 16)?,
        pred,
        hit.child,
    )?;
    p32(out, 20, u32::try_from(next).map_err(|_| OVERFLOW)?)?;
    p32(out, 24, u32::try_from(next).map_err(|_| OVERFLOW)?)?;
    replace_resident(rec, at, len, out)
}
fn replace_internal(
    v: &Volume,
    node: &mut [u8],
    r: Route,
    spec: Spec<'_>,
    oldkey: &[u8],
    pred: Pred,
) -> Res<()> {
    fixup_indx(node)?;
    if r.vcn == ROOT || r.depth == 0 || u64_at(node, 16)? != r.vcn {
        return Err(EUCLEAN);
    }
    let hit = find_hit(v, node, false, spec, oldkey)?;
    let (_, used, allocated, internal) = node_header(node, false)?;
    if !internal {
        return Err(EUCLEAN);
    }
    let new_len = align8(16usize.checked_add(pred.key_len).ok_or(OVERFLOW)?)?
        .checked_add(8)
        .ok_or(OVERFLOW)?;
    let next = used
        .checked_sub(hit.len)
        .and_then(|n| n.checked_add(new_len))
        .ok_or(OVERFLOW)?;
    if next > allocated {
        return Err(ENOSPC);
    }
    let h = node.get_mut(24..).ok_or(EIO)?;
    let at = hit.at;
    let old_end = at.checked_add(hit.len).ok_or(OVERFLOW)?;
    let new_end = at.checked_add(new_len).ok_or(OVERFLOW)?;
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
    encode_pred(h.get_mut(at..new_end).ok_or(EIO)?, &header, pred, hit.child)?;
    p32(h, 4, u32::try_from(next).map_err(|_| OVERFLOW)?)?;
    seal_indx(node)
}
fn mutate_delete(
    v: &Volume,
    p: Placement,
    spec: Spec<'_>,
    r: Route,
    pred: Pred,
    allocated: bool,
    blocks: &mut [u8],
    scratch: &mut [u8],
) -> Res<()> {
    if blocks.len() != DEL_BYTES || scratch.len() != BLOCK || spec.number < 24 {
        return Err(EINVAL);
    }
    let (dirty, rest) = blocks.split_at_mut(BLOCK);
    let (leaf, rest) = rest.split_at_mut(BLOCK);
    let (node, rest) = rest.split_at_mut(BLOCK);
    let (target, bitmap) = rest.split_at_mut(BLOCK);
    let rec = block_record(v, p.target, target)?;
    fixup(rec)?;
    let id = identity(rec, spec.seq)?;
    if id.parent != spec.parent || id.parent_seq != spec.parent_seq {
        return Err(EUCLEAN);
    }
    let key = bytes(rec, id.key_at, id.key_len)?;
    fixup_indx(leaf)?;
    if u64_at(leaf, 16)? != pred.vcn {
        return Err(EUCLEAN);
    }
    remove_indx_decoded(
        v,
        Spec {
            parent: spec.parent,
            parent_seq: spec.parent_seq,
            number: pred.reference & REF_MASK,
            seq: (pred.reference >> 48) as u16,
            name: &[],
            time: 0,
        },
        leaf,
        pred.key()?,
        true,
    )?;
    seal_indx(leaf)?;
    if allocated {
        replace_internal(v, node, r, spec, key, pred)?;
    } else {
        let parent = block_record(v, p.parent, node)?;
        fixup(parent)?;
        replace_root(v, parent, spec, key, pred, scratch)?;
        seal_usa(parent)?;
    }
    if u16_at(rec, 22)? != 1 {
        return Err(EOPNOTSUPP);
    }
    p16(rec, 22, 0)?;
    p16(rec, 18, 0)?;
    let next = spec.seq.wrapping_add(1);
    p16(rec, 16, if next == 0 || next == 0xffff { 1 } else { next })?;
    seal_usa(rec)?;
    let b = bitmap.get_mut(p.bitmap.inner).ok_or(EIO)?;
    if *b & p.bitmap.mask == 0 {
        return Err(EUCLEAN);
    }
    *b &= !p.bitmap.mask;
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
) -> Res<[u64; DEL_COUNT]> {
    let h = &j.header;
    let allocated = h.kind == journal::KIND_INDEX_ALLOCATED_SEPARATOR_DELETE;
    let bm = mft_bitmap(v, ctx, scratch)?;
    let p = placement(v, &j.desc, &bm, h.offset, h.target_number)?;
    let leaf = h.items.get(1).ok_or(EIO)?.target;
    let node = h.items.get(2).ok_or(EIO)?.target;
    let plan = del_plan(v, &j.desc, p, leaf, node, allocated)?;
    let area = work.get_mut(..2 * DEL_BYTES + WORK).ok_or(EINVAL)?;
    let (payloads, extra) = area.split_at_mut(2 * DEL_BYTES);
    load_namespace_recovery(j, io, &plan, payloads, current)?;
    let (old, new) = payloads.split_at_mut(DEL_BYTES);
    let overlay = Some(Overlay { plan: &plan, old });
    let target = existing(v, ctx, h.target_number, h.target_sequence, scratch, overlay)?;
    if target.parent != h.offset || target.pseq as u64 != h.length {
        return Err(EUCLEAN);
    }
    let r = target_route(
        v,
        ctx,
        table,
        &target,
        h.target_number,
        h.target_sequence,
        allocated,
        overlay,
        scratch,
        extra,
    )?;
    let pred = predecessor(
        v,
        ctx,
        table,
        &target,
        h.target_number,
        h.target_sequence,
        r,
        overlay,
        scratch,
        extra,
    )?;
    if r.disk != node || pred.disk != leaf {
        return Err(EUCLEAN);
    }
    audit_ownership(
        v,
        ctx,
        &bm,
        None,
        &plan,
        &roles(target.parent, allocated),
        scratch,
        overlay,
    )?;
    mutate_delete(
        v,
        p,
        Spec {
            parent: target.parent,
            parent_seq: target.pseq,
            number: h.target_number,
            seq: h.target_sequence,
            name: &[],
            time: 0,
        },
        r,
        pred,
        allocated,
        old,
        scratch,
    )?;
    if old != new {
        return Err(EUCLEAN);
    }
    Ok(plan)
}
#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_index_separator_unlink(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *mut c_void,
    table: *const u8,
    parent: u64,
    pseq: u16,
    number: u64,
    seq: u16,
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
    let b = unsafe { slice::from_raw_parts_mut(blocks, DEL_BYTES) };
    let s = unsafe { slice::from_raw_parts_mut(scratch, BLOCK) };
    let w = unsafe { slice::from_raw_parts_mut(work, WORK) };
    let mut exec = || -> Res<()> {
        let target = existing(v, ctx, number, seq, s, None)?;
        if target.parent != parent || target.pseq != pseq {
            return Err(EUCLEAN);
        }
        let (r, allocated) = match target_route(v, ctx, t, &target, number, seq, false, None, s, w)
        {
            Ok(r) => (r, false),
            Err(EOPNOTSUPP) => (
                target_route(v, ctx, t, &target, number, seq, true, None, s, w)?,
                true,
            ),
            Err(e) => return Err(e),
        };
        let pred = predecessor(v, ctx, t, &target, number, seq, r, None, s, w)?;
        let bm = mft_bitmap(v, ctx, s)?;
        let p = placement(v, &j.desc, &bm, parent, number)?;
        let plan = del_plan(v, &j.desc, p, pred.disk, r.disk, allocated)?;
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
            None,
            &plan,
            &roles(parent, allocated),
            s,
            overlay,
        )?;
        mutate_delete(
            v,
            p,
            Spec {
                parent,
                parent_seq: pseq,
                number,
                seq,
                name: &[],
                time: 0,
            },
            r,
            pred,
            allocated,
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
            if allocated {
                journal::KIND_INDEX_ALLOCATED_SEPARATOR_DELETE
            } else {
                journal::KIND_INDEX_ROOT_SEPARATOR_DELETE
            },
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

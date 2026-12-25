// SPDX-License-Identifier: GPL-2.0-only
//! Same-parent regular-file rename between two distinct allocated I30
//! leaves. No internal separator mutation, replacement, split/rebalance,
//! hard links, nonresident data or directory moves.
use super::*;

fn rename_plan(
    v: &Volume,
    j: &journal::Desc,
    p: ResizePlacement,
    source: u64,
    dest: u64,
) -> Res<[u64; 4]> {
    let exclude = [p.dirty.disk, p.target.disk, p.parent.disk];
    validate_leaf_disk(v, j, &exclude, source)?;
    validate_leaf_disk(
        v,
        j,
        &[p.dirty.disk, p.target.disk, p.parent.disk, source],
        dest,
    )?;
    Ok([p.dirty.disk, source, p.target.disk, dest])
}
fn roles(parent: u64) -> [Owner; 4] {
    [
        Owner::MftData,
        Owner::Index(parent),
        Owner::MftData,
        Owner::Index(parent),
    ]
}
fn route_both(
    v: &Volume,
    ctx: *mut c_void,
    table: &[u8],
    e: &Existing,
    number: u64,
    seq: u16,
    dest: &[u8],
    old: Option<Overlay<'_>>,
    scratch: &mut [u8],
    work: &mut [u8],
) -> Res<(Route, Route)> {
    let source = existing_route(v, ctx, table, e, number, seq, old, scratch, work)?;
    let (slot, rest) = work.split_at_mut_checked(BLOCK).ok_or(EIO)?;
    let (audit, mask) = rest.split_at_mut_checked(BLOCK).ok_or(EIO)?;
    let target = route(
        v,
        ctx,
        table,
        e.parent,
        e.pseq,
        dest,
        Search::Insert { fit: true },
        old,
        scratch,
        slot,
        audit,
        mask,
    )?;
    if source.disk == target.disk || source.vcn == target.vcn {
        return Err(EOPNOTSUPP);
    }
    if source.depth != target.depth || source.security != target.security {
        return Err(EUCLEAN);
    }
    Ok((source, target))
}
fn mutate_cross(
    v: &Volume,
    table: &[u8],
    p: ResizePlacement,
    spec: Spec<'_>,
    src: Route,
    dst: Route,
    blocks: &mut [u8],
) -> Res<()> {
    if blocks.len() != CREATE_BYTES
        || spec.number < 24
        || src.disk == dst.disk
        || src.vcn == dst.vcn
    {
        return Err(EINVAL);
    }
    valid_name(spec.name)?;
    let (dirty, rest) = blocks.split_at_mut(BLOCK);
    let (source, rest) = rest.split_at_mut(BLOCK);
    let (target, dest) = rest.split_at_mut(BLOCK);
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
    fixup_indx(source)?;
    if u64_at(source, 16)? != src.vcn {
        return Err(EUCLEAN);
    }
    remove_indx_decoded(v, spec, source, bytes(&old_key, 0, id.key_len)?, true)?;
    seal_indx(source)?;
    insert_indx(v, table, spec, dst, dest, key)?;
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
) -> Res<[u64; 4]> {
    let h = &j.header;
    let p = resize_placement(v, &j.desc, h.offset, h.target_number)?;
    let source = h.items.get(1).ok_or(EIO)?.target;
    let target = h.items.get(3).ok_or(EIO)?.target;
    let plan = rename_plan(v, &j.desc, p, source, target)?;
    let area = work.get_mut(..2 * CREATE_BYTES + WORK).ok_or(EINVAL)?;
    let (payloads, extra) = area.split_at_mut(2 * CREATE_BYTES);
    load_namespace_recovery(j, io, &plan, payloads, current)?;
    let (old, new) = payloads.split_at_mut(CREATE_BYTES);
    let old_overlay = Some(Overlay { plan: &plan, old });
    let new_overlay = Some(Overlay {
        plan: &plan,
        old: new,
    });
    let e = existing(
        v,
        ctx,
        h.target_number,
        h.target_sequence,
        scratch,
        old_overlay,
    )?;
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
    let rec = old_record(v, ctx, h.target_number, scratch, new_overlay)?;
    let id = identity(rec, h.target_sequence)?;
    let time = u64_at(rec, id.si_at.checked_add(16).ok_or(OVERFLOW)?)?;
    let (src, dst) = route_both(
        v,
        ctx,
        table,
        &e,
        h.target_number,
        h.target_sequence,
        d.name()?,
        old_overlay,
        scratch,
        extra,
    )?;
    if src.disk != source || dst.disk != target {
        return Err(EUCLEAN);
    }
    let bm = mft_bitmap(v, ctx, scratch)?;
    audit_ownership(
        v,
        ctx,
        &bm,
        None,
        &plan,
        &roles(e.parent),
        scratch,
        old_overlay,
    )?;
    mutate_cross(
        v,
        table,
        p,
        Spec {
            parent: e.parent,
            parent_seq: e.pseq,
            number: h.target_number,
            seq: h.target_sequence,
            name: d.name()?,
            time,
        },
        src,
        dst,
        old,
    )?;
    if old != new {
        return Err(EUCLEAN);
    }
    Ok(plan)
}
#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_index_crossleaf_rename(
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
    let b = unsafe { slice::from_raw_parts_mut(blocks, CREATE_BYTES) };
    let s = unsafe { slice::from_raw_parts_mut(scratch, BLOCK) };
    let w = unsafe { slice::from_raw_parts_mut(work, WORK) };
    let mut exec = || -> Res<()> {
        let e = existing(v, ctx, number, seq, s, None)?;
        if e.parent != parent || e.pseq != pseq {
            return Err(EUCLEAN);
        }
        let (src, dst) = route_both(v, ctx, t, &e, number, seq, n, None, s, w)?;
        let p = resize_placement(v, &j.desc, parent, number)?;
        let plan = rename_plan(v, &j.desc, p, src.disk, dst.disk)?;
        for (off, block) in plan.iter().zip(b.chunks_exact_mut(BLOCK)) {
            disk_read(ctx, v.geometry.volume_bytes, *off, block)?;
        }
        let overlay = Some(Overlay {
            plan: &plan,
            old: b,
        });
        let bm = mft_bitmap(v, ctx, s)?;
        audit_ownership(v, ctx, &bm, None, &plan, &roles(parent), s, overlay)?;
        mutate_cross(
            v,
            t,
            p,
            Spec {
                parent,
                parent_seq: pseq,
                number,
                seq,
                name: n,
                time,
            },
            src,
            dst,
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
            journal::KIND_INDEX_CROSSLEAF_RENAME,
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

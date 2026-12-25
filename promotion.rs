// SPDX-License-Identifier: GPL-2.0-only
//! Experimental promotion of a full non-root resident I30 leaf into one
//! allocated, pre-initialized 4KiB INDX leaf. No splits, root-directory
//! mutation, index trimming, or further index allocation by this operation.
use super::*;
#[path = "split.rs"]
pub(crate) mod split;

// Same conservative bounded one-cluster allocation geometry/free-LCN
// selection used by the independent resident->nonresident DATA prototype
// (allocation branch 7b82f20). Physical ownership is audited by the shared
// streaming index writer audit, with old volume-bitmap and MFT overlays.
const FIRST_LCN: u64 = 16;
const MAX_CLUSTERS: u64 = 1 << 20;
fn geometry(v: &Volume) -> Res<u64> {
    let total = v
        .geometry
        .volume_bytes
        .checked_div(BLOCK as u64)
        .ok_or(EIO)?;
    if v.geometry.cluster != BLOCK as u64
        || v.geometry.sector != 512
        || v.geometry.record_size != 1024
        || v.mft_listed
        || v.root_listed
        || total <= FIRST_LCN + 1
        || total > MAX_CLUSTERS
    {
        return Err(EOPNOTSUPP);
    }
    Ok(total)
}
fn volume_bitmap(v: &Volume, ctx: *mut c_void, scratch: &mut [u8]) -> Res<BitmapMap> {
    let total = geometry(v)?;
    let rec = v.record(ctx, 6, scratch)?;
    let a = data_attr(rec)?.ok_or(EUCLEAN)?;
    if a.resident || a.flags != 0 || a.named {
        return Err(EOPNOTSUPP);
    }
    let list = RunList::new(a, v.geometry, false)?;
    let allocated = list.fully_allocated(a)?;
    let size = u64_at(a.raw, 48)?;
    let initialized = u64_at(a.raw, 56)?;
    if initialized != size || size < total.checked_add(7).ok_or(OVERFLOW)? / 8 || size > allocated {
        return Err(EUCLEAN);
    }
    let mut runs = Runs {
        values: [EMPTY_RUN; MAX_RUNS],
        count: 0,
        covered: 0,
    };
    let (count, covered) = list.each(|i, r| {
        *runs.values.get_mut(i).ok_or(EOPNOTSUPP)? = r;
        Ok(())
    })?;
    runs.count = count;
    runs.covered = covered;
    Ok(BitmapMap {
        runs,
        size,
        initialized,
    })
}
fn select_lcn(v: &Volume, ctx: *mut c_void, b: &BitmapMap, scratch: &mut [u8]) -> Res<u64> {
    let limit = geometry(v)?.checked_sub(1).ok_or(EIO)?;
    let end = limit.checked_add(7).ok_or(OVERFLOW)? / 8;
    let mut at = FIRST_LCN / 8;
    while at < end {
        let n = end.checked_sub(at).ok_or(EIO)?.min(scratch.len() as u64) as usize;
        if n == 0 {
            return Err(EIO);
        }
        let buf = scratch.get_mut(..n).ok_or(EIO)?;
        b.runs.read(ctx, v.geometry, at, buf)?;
        for i in 0..n {
            let val = *buf.get(i).ok_or(EIO)?;
            if val == 0xff {
                continue;
            }
            let base = at
                .checked_add(i as u64)
                .and_then(|b| b.checked_mul(8))
                .ok_or(OVERFLOW)?;
            for bit in 0u8..8 {
                let c = base.checked_add(bit as u64).ok_or(OVERFLOW)?;
                if c >= FIRST_LCN && c < limit && val & (1u8 << bit) == 0 {
                    return Ok(c);
                }
            }
        }
        at = at.checked_add(n as u64).ok_or(OVERFLOW)?;
    }
    Err(ENOSPC)
}
#[derive(Clone, Copy)]
struct Place {
    dirty: MftBlock,
    parent: MftBlock,
    data: u64,
    bitmap: BitmapBlock,
}
impl Place {
    fn plan(&self) -> [u64; 4] {
        [
            self.dirty.disk,
            self.data,
            self.bitmap.disk,
            self.parent.disk,
        ]
    }
}
fn place(v: &Volume, j: &journal::Desc, b: &BitmapMap, number: u64, lcn: u64) -> Res<Place> {
    let total = geometry(v)?;
    if lcn < FIRST_LCN || lcn >= total.checked_sub(1).ok_or(EIO)? {
        return Err(EUCLEAN);
    }
    let [dirty, parent] = resident_blocks(v, j, number)?;
    let data = lcn.checked_mul(BLOCK as u64).ok_or(OVERFLOW)?;
    let bitmap = bitmap_block(v, b, lcn)?;
    let p = Place {
        dirty,
        parent,
        data,
        bitmap,
    };
    let plan = p.plan();
    let jend = j.base.checked_add(j.bytes).ok_or(OVERFLOW)?;
    for (i, disk) in plan.iter().enumerate() {
        let end = disk.checked_add(BLOCK as u64).ok_or(OVERFLOW)?;
        if *disk < 16 * 1024
            || disk % BLOCK as u64 != 0
            || end > v.geometry.volume_bytes
            || *disk == mft_block(v, j.number)?.disk
            || *disk == mft_block(v, 5)?.disk
            || (*disk < jend && j.base < end)
            || plan.get(..i).ok_or(EIO)?.contains(disk)
        {
            return Err(EUCLEAN);
        }
    }
    // Free data and $Bitmap must not alias any MFT block, even if not
    // touched by this transaction. General audit additionally checks every
    // live metadata/data run, including $MFTMirr, journal, $BadClus.
    for disk in [data, bitmap.disk] {
        let target = Run {
            logical: 0,
            bytes: BLOCK as u64,
            disk,
        };
        for r in v.mft.values.get(..v.mft.count).ok_or(EIO)? {
            if overlap(target, *r)? {
                return Err(EUCLEAN);
            }
        }
    }
    Ok(p)
}
const ROLES: [Owner; 4] = [
    Owner::MftData,
    Owner::Free,
    Owner::VolumeBitmap,
    Owner::MftData,
];

#[derive(Clone, Copy)]
struct RootPlace {
    attr_at: usize,
    attr_len: usize,
    value_at: usize,
    value_len: usize,
    first: usize,
    used: usize,
}
fn resident_root(record: &[u8], seq: u16) -> Res<RootPlace> {
    parent_security(record, seq)?;
    if u16_at(record, 22)? != 3 || u16_at(record, 18)? != 1 {
        return Err(EOPNOTSUPP);
    }
    let mut root = None;
    let mut previous = 0u32;
    visit(record, |a| {
        if a.kind < previous {
            return Err(EUCLEAN);
        }
        previous = a.kind;
        if matches!(a.kind, INDEX_ROOT | INDEX_ALLOCATION | BITMAP) {
            // No other index streams or allocated I30 in this path.
            if !a.is_i30()? || a.kind != INDEX_ROOT || root.is_some() || !a.resident || a.flags != 0
            {
                return Err(EOPNOTSUPP);
            }
            let at = (a.raw.as_ptr() as usize)
                .checked_sub(record.as_ptr() as usize)
                .ok_or(EIO)?;
            root = Some((at, a.raw.len(), value_offset(record, a)?));
        }
        Ok(())
    })?;
    let (attr_at, attr_len, (value_at, value_len)) = root.ok_or(EOPNOTSUPP)?;
    let root = bytes(record, value_at, value_len)?;
    if u32_at(root, 0)? != FILE_NAME
        || u32_at(root, 4)? != 1
        || u32_at(root, 8)? != BLOCK as u32
        || root.get(12) != Some(&1)
    {
        return Err(EOPNOTSUPP);
    }
    let (first, used, _, internal) = node_header(root, true)?;
    if internal {
        return Err(EOPNOTSUPP);
    }
    Ok(RootPlace {
        attr_at,
        attr_len,
        value_at,
        value_len,
        first,
        used,
    })
}

// Validate every resident root key and active record in strict collation
// order. Normal triggering create additionally proves the requested name
// is absent, that root insertion would really exceed current MFT capacity,
// and that the resulting initialized leaf can hold that entry. Recovery
// does not need the later create's name: promotion is an independent
// structural transaction, and re-derives exact old/new leaf+parent images.
fn verify_root(
    v: &Volume,
    ctx: *mut c_void,
    table: &[u8],
    number: u64,
    seq: u16,
    requested: Option<&[u8]>,
    old: Option<Overlay<'_>>,
    scratch: &mut [u8],
    audit: &mut [u8],
) -> Res<()> {
    let rec = old_record(v, ctx, number, scratch, old)?;
    let r = resident_root(rec, seq)?;
    let root = bytes(rec, r.value_at, r.value_len)?;
    let h = root.get(16..).ok_or(EIO)?;
    let mut at = r.first;
    let mut previous: Option<&[u8]> = None;
    let mut count = 0usize;
    let mut wanted = [0u8; MAX_FN];
    let mut len = 0usize;
    if let Some(name) = requested {
        len = make_filename(&mut wanted, number, seq, name, 0)?;
    }
    loop {
        let e = entry(h, at, r.used, false, number, seq, v.records)?;
        if e.terminal {
            break;
        }
        if let Some(prev) = previous {
            if cmp_raw(table, prev, e.name)? != core::cmp::Ordering::Less {
                return Err(EOPNOTSUPP);
            }
        }
        previous = Some(e.name);
        count = count.checked_add(1).ok_or(OVERFLOW)?;
        let mut utf8 = [0u8; 255];
        let _ = utf16_name(e.name, &mut utf8)?;
        if requested.is_some()
            && cmp_raw(
                table,
                bytes(&wanted, 66, len.checked_sub(66).ok_or(EIO)?)?,
                e.name,
            )? == core::cmp::Ordering::Equal
        {
            return Err(EEXIST);
        }
        prove_index_reference(v, ctx, e, audit, old)?;
        at = at.checked_add(e.len).ok_or(OVERFLOW)?;
    }
    if count == 0 {
        return Err(EOPNOTSUPP);
    }
    let moved = r.used.checked_sub(r.first).ok_or(EIO)?;
    let leaf_used = 40usize.checked_add(moved).ok_or(OVERFLOW)?;
    if leaf_used > BLOCK - 24 {
        return Err(ENOSPC);
    }
    if requested.is_some() {
        let need = align8(16usize.checked_add(len).ok_or(OVERFLOW)?)?;
        if leaf_used.checked_add(need).ok_or(OVERFLOW)? > BLOCK - 24 {
            return Err(ENOSPC);
        }
        let a = bytes(rec, r.attr_at, r.attr_len)?;
        let vo = u16_at(a, 20)? as usize;
        let new_len = align8(
            vo.checked_add(r.value_len)
                .and_then(|x| x.checked_add(need))
                .ok_or(OVERFLOW)?,
        )?;
        let new_used = (u32_at(rec, 24)? as usize)
            .checked_sub(r.attr_len)
            .and_then(|x| x.checked_add(new_len))
            .ok_or(OVERFLOW)?;
        if new_used <= u32_at(rec, 28)? as usize {
            return Err(EOPNOTSUPP);
        }
    }
    Ok(())
}

fn init_indx(record: &[u8], r: RootPlace, leaf: &mut [u8]) -> Res<()> {
    if leaf.len() != BLOCK {
        return Err(EINVAL);
    }
    let h = bytes(record, r.value_at, r.value_len)?
        .get(16..)
        .ok_or(EIO)?;
    let entries = h.get(r.first..r.used).ok_or(EIO)?;
    let used = 40usize.checked_add(entries.len()).ok_or(OVERFLOW)?;
    if used > BLOCK - 24 {
        return Err(ENOSPC);
    }
    leaf.fill(0);
    put(leaf, 0, b"INDX")?;
    p16(leaf, 4, 40)?;
    p16(leaf, 6, 9)?;
    p16(leaf, 40, 1)?;
    p32(leaf, 24, 40)?;
    p32(leaf, 28, u32::try_from(used).map_err(|_| OVERFLOW)?)?;
    p32(leaf, 32, (BLOCK - 24) as u32)?;
    put(leaf, 64, entries)?;
    seal_indx(leaf)
}
fn internal_root() -> Res<[u8; 56]> {
    let mut root = [0u8; 56];
    p32(&mut root, 0, FILE_NAME)?;
    p32(&mut root, 4, 1)?;
    p32(&mut root, 8, BLOCK as u32)?;
    *root.get_mut(12).ok_or(EIO)? = 1;
    p32(&mut root, 16, 16)?;
    p32(&mut root, 20, 40)?;
    p32(&mut root, 24, 40)?;
    *root.get_mut(28).ok_or(EIO)? = 1;
    p16(&mut root, 40, 24)?;
    p16(&mut root, 44, 3)?;
    // Terminal child VCN=0 and no FILE_NAME key. Single-child root is legal.
    Ok(root)
}
fn append_index_attrs(rec: &mut [u8], insert: usize, lcn: u64) -> Res<()> {
    let next = u16_at(rec, 40)?;
    let next2 = next.checked_add(2).ok_or(EOPNOTSUPP)?;
    if next2 == 0xffff {
        return Err(EOPNOTSUPP);
    }
    visit(rec, |a| {
        let id = u16_at(a.raw, 14)?;
        if id == next || id == next.checked_add(1).ok_or(OVERFLOW)? {
            return Err(EUCLEAN);
        }
        Ok(())
    })?;
    let raw = lcn.to_le_bytes();
    let mut ob = raw.len();
    while ob > 1 {
        if *raw.get(ob.checked_sub(1).ok_or(EIO)?).ok_or(EIO)? != 0
            || *raw.get(ob.checked_sub(2).ok_or(EIO)?).ok_or(EIO)? & 0x80 != 0
        {
            break;
        }
        ob = ob.checked_sub(1).ok_or(EIO)?;
    }
    let alloc_len = align8(
        72usize
            .checked_add(3)
            .and_then(|x| x.checked_add(ob))
            .ok_or(OVERFLOW)?,
    )?;
    let bitmap_len = 40usize;
    let total = alloc_len.checked_add(bitmap_len).ok_or(OVERFLOW)?;
    let used = u32_at(rec, 24)? as usize;
    let allocated = u32_at(rec, 28)? as usize;
    let new_used = used.checked_add(total).ok_or(OVERFLOW)?;
    if insert > used || new_used > allocated || allocated > rec.len() {
        return Err(ENOSPC);
    }
    for i in (insert..used).rev() {
        let b = *rec.get(i).ok_or(EIO)?;
        *rec.get_mut(i.checked_add(total).ok_or(OVERFLOW)?)
            .ok_or(EIO)? = b;
    }
    let new_end = insert.checked_add(total).ok_or(OVERFLOW)?;
    let out = rec.get_mut(insert..new_end).ok_or(EIO)?;
    out.fill(0);
    let (alloc, bitmap) = out.split_at_mut_checked(alloc_len).ok_or(EIO)?;
    p32(alloc, 0, INDEX_ALLOCATION)?;
    p32(alloc, 4, u32::try_from(alloc_len).map_err(|_| OVERFLOW)?)?;
    *alloc.get_mut(8).ok_or(EIO)? = 1;
    *alloc.get_mut(9).ok_or(EIO)? = 4;
    p16(alloc, 10, 64)?;
    p16(alloc, 14, next)?;
    p16(alloc, 32, 72)?;
    p64(alloc, 40, BLOCK as u64)?;
    p64(alloc, 48, BLOCK as u64)?;
    p64(alloc, 56, BLOCK as u64)?;
    put(alloc, 64, b"$\x00I\x003\x000\x00")?;
    *alloc.get_mut(72).ok_or(EIO)? = u8::try_from(
        ob.checked_mul(16)
            .and_then(|x| x.checked_add(1))
            .ok_or(OVERFLOW)?,
    )
    .map_err(|_| OVERFLOW)?;
    *alloc.get_mut(73).ok_or(EIO)? = 1;
    put(alloc, 74, bytes(&raw, 0, ob)?)?;
    p32(bitmap, 0, BITMAP)?;
    p32(bitmap, 4, bitmap_len as u32)?;
    *bitmap.get_mut(9).ok_or(EIO)? = 4;
    p16(bitmap, 10, 24)?;
    p16(bitmap, 14, next.checked_add(1).ok_or(OVERFLOW)?)?;
    p32(bitmap, 16, 8)?;
    p16(bitmap, 20, 32)?;
    put(bitmap, 24, b"$\x00I\x003\x000\x00")?;
    *bitmap.get_mut(32).ok_or(EIO)? = 1;
    p16(rec, 40, next2)?;
    p32(rec, 24, u32::try_from(new_used).map_err(|_| OVERFLOW)?)
}
fn mutate(v: &Volume, p: Place, seq: u16, blocks: &mut [u8]) -> Res<()> {
    if blocks.len() != CREATE_BYTES {
        return Err(EINVAL);
    }
    let (dirty, rest) = blocks.split_at_mut(BLOCK);
    let (leaf, rest) = rest.split_at_mut(BLOCK);
    let (bitmap, parent) = rest.split_at_mut(BLOCK);
    let rec = block_record(v, p.parent, parent)?;
    fixup(rec)?;
    let r = resident_root(rec, seq)?;
    init_indx(rec, r, leaf)?;
    replace_resident(rec, r.attr_at, r.attr_len, &internal_root()?)?;
    // Find moved, shortened root attribute's end after replacement.
    let mut insertion = None;
    visit(rec, |a| {
        if a.kind == INDEX_ROOT && a.is_i30()? {
            if insertion.is_some() {
                return Err(EUCLEAN);
            }
            let at = (a.raw.as_ptr() as usize)
                .checked_sub(rec.as_ptr() as usize)
                .ok_or(EIO)?;
            insertion = Some(at.checked_add(a.raw.len()).ok_or(OVERFLOW)?);
        }
        Ok(())
    })?;
    append_index_attrs(
        rec,
        insertion.ok_or(EIO)?,
        p.data.checked_div(BLOCK as u64).ok_or(EIO)?,
    )?;
    seal_usa(rec)?;
    let b = bitmap.get_mut(p.bitmap.inner).ok_or(EIO)?;
    if *b & p.bitmap.mask != 0 {
        return Err(EUCLEAN);
    }
    *b |= p.bitmap.mask;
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
    let volume = volume_bitmap(v, ctx, scratch)?;
    let disk = h.items.get(1).ok_or(EIO)?.target;
    if disk % BLOCK as u64 != 0 {
        return Err(EUCLEAN);
    }
    let p = place(v, &j.desc, &volume, h.target_number, disk / BLOCK as u64)?;
    let plan = p.plan();
    let area = work.get_mut(..2 * CREATE_BYTES + BLOCK).ok_or(EINVAL)?;
    let (payloads, audit) = area.split_at_mut(2 * CREATE_BYTES);
    load_namespace_recovery(j, io, &plan, payloads, current)?;
    let (old, new) = payloads.split_at_mut(CREATE_BYTES);
    let overlay = Some(Overlay { plan: &plan, old });
    verify_root(
        v,
        ctx,
        table,
        h.target_number,
        h.target_sequence,
        None,
        overlay,
        scratch,
        audit,
    )?;
    let bm = mft_bitmap(v, ctx, scratch)?;
    audit_ownership(v, ctx, &bm, Some(&volume), &plan, &ROLES, scratch, overlay)?;
    mutate(v, p, h.target_sequence, old)?;
    if old != new {
        return Err(EUCLEAN);
    }
    Ok(plan)
}

// Separate promotion transaction, selected only when a normal resident
// root create genuinely runs out of record slack and no allocated-tree
// insertion applies. Verify an initialized MFT slot for the subsequent
// create before allocating a cluster, so a global MFT-full error does not
// needlessly promote anything.
#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_index_promote(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *mut c_void,
    table: *const u8,
    parent: u64,
    seq: u16,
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
    let mut exec = || -> Res<()> {
        geometry(v)?;
        verify_root(
            v,
            ctx,
            t,
            parent,
            seq,
            Some(n),
            None,
            s,
            w.get_mut(..BLOCK).ok_or(EIO)?,
        )?;
        let bm = mft_bitmap(v, ctx, s)?;
        let _ = select_free(v, ctx, &j.desc, &bm, parent, retired, s)?;
        let volume = volume_bitmap(v, ctx, s)?;
        let lcn = select_lcn(v, ctx, &volume, s)?;
        let p = place(v, &j.desc, &volume, parent, lcn)?;
        let plan = p.plan();
        for (disk, dst) in plan.iter().zip(b.chunks_exact_mut(BLOCK)) {
            disk_read(ctx, v.geometry.volume_bytes, *disk, dst)?;
        }
        let overlay = Some(Overlay {
            plan: &plan,
            old: b,
        });
        audit_ownership(v, ctx, &bm, Some(&volume), &plan, &ROLES, s, overlay)?;
        mutate(v, p, seq, b)?;
        let mut io = KernelJournalIo {
            ctx,
            limit: v.geometry.volume_bytes,
        };
        unsafe {
            attempted.write(1);
        }
        j.transact_namespace(
            &mut io,
            journal::KIND_INDEX_PROMOTE,
            parent,
            seq,
            parent,
            seq,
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

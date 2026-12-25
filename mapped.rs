// SPDX-License-Identifier: GPL-2.0-only
//! Experimental positive-size resize retaining 2..4 ordinary allocated
//! clusters, including fragmented mappings. No bitmap changes here.
#![cfg_attr(test, allow(dead_code))]
use super::*;

pub(crate) const MAX_CLUSTERS_MAPPED: usize = 4;
pub(crate) const MAX_BULK_CLUSTERS: usize = 12;
pub(crate) const MAX_MAPPED_SIZE: u64 = MAX_CLUSTERS_MAPPED as u64 * CLUSTER;
pub(crate) const MAX_MAPPED_BLOCKS: usize = MAX_CLUSTERS_MAPPED + 3;

#[derive(Clone, Copy)]
pub(in super::super) struct MappedN<const N:usize> {
    pub(in super::super) id: Identity,
    pub(in super::super) size: u64,
    pub(in super::super) attr_at: usize,
    pub(in super::super) disks: [u64; N],
    pub(in super::super) count: usize,
}
pub(in super::super) type Mapped=MappedN<MAX_CLUSTERS_MAPPED>;
impl<const N:usize> MappedN<N> {
    pub(in super::super) fn disks(&self) -> Res<&[u64]> {
        self.disks.get(..self.count).ok_or(EIO)
    }
}

pub(in super::super) fn expand_runs<T: AsRef<[Run]>>(
    runs: &RunStorage<T>,
) -> Res<([u64; MAX_CLUSTERS_MAPPED], usize)> {
    expand_runs_bounded::<MAX_CLUSTERS_MAPPED,T>(runs)
}
pub(in super::super) fn expand_runs_bounded<const N:usize,T:AsRef<[Run]>>(runs:&RunStorage<T>)->Res<([u64;N],usize)> {
    let mut disks=[0u64;N];
    let mut count = 0usize;
    for r in runs.all()? {
        if r.disk == SPARSE
            || r.disk % CLUSTER != 0
            || r.bytes == 0
            || r.bytes % CLUSTER != 0
            || r.logical != (count as u64).checked_mul(CLUSTER).ok_or(OVERFLOW)?
        {
            return Err(EOPNOTSUPP);
        }
        let clusters = usize::try_from(r.bytes / CLUSTER).map_err(|_| OVERFLOW)?;
        if count.checked_add(clusters).ok_or(OVERFLOW)? > N {
            return Err(EOPNOTSUPP);
        }
        for i in 0..clusters {
            let disk = r
                .disk
                .checked_add((i as u64).checked_mul(CLUSTER).ok_or(OVERFLOW)?)
                .ok_or(OVERFLOW)?;
            if disks.get(..count).ok_or(EIO)?.contains(&disk) {
                return Err(EUCLEAN);
            }
            *disks.get_mut(count).ok_or(EIO)? = disk;
            count = count.checked_add(1).ok_or(OVERFLOW)?;
        }
    }
    if count == 0 || runs.covered != (count as u64).checked_mul(CLUSTER).ok_or(OVERFLOW)? {
        return Err(EUCLEAN);
    }
    Ok((disks, count))
}

pub(in super::super) fn existing_mapped(v: &Volume, record: &[u8], seq: u16) -> Res<Mapped> {
    existing_mapped_mode::<MAX_CLUSTERS_MAPPED>(v,record,seq,false)
}

pub(super) fn existing_mapped_bulk(v:&Volume,record:&[u8],seq:u16)->Res<MappedN<MAX_BULK_CLUSTERS>> {
    existing_mapped_mode::<MAX_BULK_CLUSTERS>(v,record,seq,false)
}
// Only whole-FILE deletion of a closed ordinary file may preserve the
// exact stock resident POSIX EA tuple in its inactive FILE record.
pub(in super::super) fn existing_mapped_bulk_closed_delete(v:&Volume,record:&[u8],seq:u16)->Res<MappedN<MAX_BULK_CLUSTERS>> {
    existing_mapped_mode::<MAX_BULK_CLUSTERS>(v,record,seq,true)
}
fn existing_mapped_mode<const N:usize>(v:&Volume,record:&[u8],seq:u16,closed_delete:bool)->Res<MappedN<N>> {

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
    let mut ea_info=None;
    let mut ea=None;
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
                let val = a.value()?;
                let n = *val.get(64).ok_or(EIO)? as usize;
                if n == 0
                    || n > MAX_NAME
                    || val.len() != 66usize.checked_add(n * 2).ok_or(OVERFLOW)?
                    || !matches!(*val.get(65).ok_or(EIO)?, 0 | 1)
                {
                    return Err(EOPNOTSUPP);
                }
                let mut name = [0u8; MAX_NAME];
                for (dst, word) in name.iter_mut().zip(bytes(val, 66, n * 2)?.chunks_exact(2)) {
                    let u = u16_at(word, 0)?;
                    if u > 127 {
                        return Err(EOPNOTSUPP);
                    }
                    *dst = u as u8;
                }
                valid_name(name.get(..n).ok_or(EIO)?)?;
                let r = u64_at(val, 0)?;
                let (at, len) = value_offset(record, a)?;
                key = Some((r & REF_MASK, (r >> 48) as u16, at, len));
            }
            DATA => {
                if data.is_some() || a.resident {
                    return Err(EOPNOTSUPP);
                }
                let (runs, size, init) = a.nonresident(v.geometry, false)?;
                if size == 0
                    || init != size
                    || size > runs.covered
                    || u64_at(a.raw, 40)? != runs.covered
                {
                    return Err(EOPNOTSUPP);
                }
                let (disks, count) = expand_runs_bounded::<N,_>(&runs)?;
                let at = (a.raw.as_ptr() as usize)
                    .checked_sub(record.as_ptr() as usize)
                    .ok_or(EIO)?;
                data = Some((size, at, disks, count));
            }
            0xd0 if closed_delete && a.resident => {
                if ea_info.is_some(){return Err(EUCLEAN);}ea_info=Some(value_offset(record,a)?);
            },
            0xe0 if closed_delete && a.resident => {
                if ea.is_some(){return Err(EUCLEAN);}ea=Some(value_offset(record,a)?);
            },
            _ => return Err(EOPNOTSUPP),
        }
        Ok(())
    })?;
    match (ea_info,ea){
        (None,None)=>{},
        (Some((i,ni)),Some((a,na)))=>super::super::posix_ea::validate_native_posix_ea(bytes(record,i,ni)?,bytes(record,a,na)?,false)?,
        _=>return Err(EOPNOTSUPP),
    }
    let (parent, parent_seq, key_at, key_len) = key.ok_or(EOPNOTSUPP)?;
    if parent < 16 || parent_seq == 0 {
        return Err(EOPNOTSUPP);
    }
    let (size, attr_at, disks, count) = data.ok_or(EOPNOTSUPP)?;
    Ok(MappedN {
        id: Identity {
            parent,
            parent_seq,
            key_at,
            key_len,
            si_at: si.ok_or(EOPNOTSUPP)?,
        },
        size,
        attr_at,
        disks,
        count,
    })
}

#[derive(Clone, Copy)]
struct MapPlacement {
    p: AllocationPlacement,
    disks: [u64; MAX_CLUSTERS_MAPPED],
    count: usize,
}
impl MapPlacement {
    fn plan(self) -> Res<([u64; MAX_MAPPED_BLOCKS], usize)> {
        if !(2..=MAX_CLUSTERS_MAPPED).contains(&self.count) {
            return Err(EOPNOTSUPP);
        }
        let mut out = [0u64; MAX_MAPPED_BLOCKS];
        *out.first_mut().ok_or(EIO)? = self.p.dirty.disk;
        out.get_mut(1..1 + self.count)
            .ok_or(EIO)?
            .copy_from_slice(self.disks.get(..self.count).ok_or(EIO)?);
        *out.get_mut(1 + self.count).ok_or(EIO)? = self.p.target.disk;
        *out.get_mut(2 + self.count).ok_or(EIO)? = self.p.parent.disk;
        let len = self.count.checked_add(3).ok_or(OVERFLOW)?;
        for (i, d) in out.get(..len).ok_or(EIO)?.iter().enumerate() {
            if out.get(..i).ok_or(EIO)?.contains(d) {
                return Err(EUCLEAN);
            }
        }
        Ok((out, len))
    }
    fn claims(&self, number: u64) -> Res<([DataClaim; MAX_CLUSTERS_MAPPED], usize)> {
        let mut out = [DataClaim {
            disk: 0,
            owner: None,
        }; MAX_CLUSTERS_MAPPED];
        for (i, disk) in self.disks.get(..self.count).ok_or(EIO)?.iter().enumerate() {
            *out.get_mut(i).ok_or(EIO)? = DataClaim {
                disk: *disk,
                owner: Some(number),
            };
        }
        Ok((out, self.count))
    }
}

fn placement(
    v: &Volume,
    j: &journal::Desc,
    b: &BitmapMap,
    parent: u64,
    number: u64,
    disks: &[u64],
) -> Res<MapPlacement> {
    if !(2..=MAX_CLUSTERS_MAPPED).contains(&disks.len()) {
        return Err(EOPNOTSUPP);
    }
    for (i, d) in disks.iter().enumerate() {
        if d % CLUSTER != 0 || disks.get(..i).ok_or(EIO)?.contains(d) {
            return Err(EUCLEAN);
        }
        allocation_placement(v, j, b, parent, number, d / CLUSTER)?;
    }
    let first = *disks.first().ok_or(EIO)?;
    let p = allocation_placement(v, j, b, parent, number, first / CLUSTER)?;
    let mut stored = [0u64; MAX_CLUSTERS_MAPPED];
    stored
        .get_mut(..disks.len())
        .ok_or(EIO)?
        .copy_from_slice(disks);
    Ok(MapPlacement {
        p,
        disks: stored,
        count: disks.len(),
    })
}

fn mutate_mapped(
    v: &Volume,
    place: MapPlacement,
    spec: ResizeSpec<'_>,
    blocks: &mut [u8],
) -> Res<()> {
    let n = place.count;
    let capacity = n.checked_mul(4096).ok_or(OVERFLOW)?;
    if blocks.len() != (n + 3) * 4096 || spec.new_size == 0 || spec.new_size > capacity as u64 {
        return Err(EOPNOTSUPP);
    }
    let p = place.p;
    let (dirty, rest) = blocks.split_at_mut(4096);
    let (data, rest) = rest.split_at_mut(capacity);
    let (target, parent) = rest.split_at_mut(4096);
    let rec = block_record(v, p.target, target)?;
    fixup(rec)?;
    let old = existing_mapped(v, rec, spec.seq)?;
    let id = old.id;
    if old.disks()? != place.disks.get(..n).ok_or(EIO)?
        || id.parent != spec.parent
        || id.parent_seq != spec.parent_seq
    {
        return Err(EUCLEAN);
    }
    let end = spec
        .off
        .checked_add(spec.input.len() as u64)
        .ok_or(OVERFLOW)?;
    if old.size == spec.new_size
        || (spec.input.is_empty() && spec.off != 0)
        || (!spec.input.is_empty() && (end != spec.new_size || end <= old.size))
    {
        return Err(EOPNOTSUPP);
    }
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
    p64(
        rec,
        old.attr_at.checked_add(48).ok_or(OVERFLOW)?,
        spec.new_size,
    )?;
    p64(
        rec,
        old.attr_at.checked_add(56).ok_or(OVERFLOW)?,
        spec.new_size,
    )?;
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

pub(crate) fn prepare_mapped(
    v: &Volume,
    ctx: *mut c_void,
    j: &journal::Desc,
    number: u64,
    seq: u16,
    n: usize,
    new_size: u64,
    off: u64,
    input: &[u8],
    time: u64,
    blocks: &mut [u8],
    scratch: &mut [u8],
) -> Res<(u64, u16, [u64; MAX_MAPPED_BLOCKS], usize)> {
    if !(2..=MAX_CLUSTERS_MAPPED).contains(&n)
        || blocks.len() != (n + 3) * 4096
        || scratch.len() != MAX_RECORD
    {
        return Err(EINVAL);
    }
    if new_size == 0
        || new_size > MAX_MAPPED_SIZE
        || new_size > n as u64 * CLUSTER
        || input.len() > n * 4096
        || off > new_size
    {
        return Err(EOPNOTSUPP);
    }
    let old = existing_mapped(v, v.record(ctx, number, scratch)?, seq)?;
    if old.count != n {
        return Err(EUCLEAN);
    }
    let id = old.id;
    let b = volume_bitmap(v, ctx, scratch)?;
    let p = placement(v, j, &b, id.parent, number, old.disks()?)?;
    let (pl, len) = p.plan()?;
    for (disk, b) in pl
        .get(..len)
        .ok_or(EIO)?
        .iter()
        .zip(blocks.chunks_exact_mut(4096))
    {
        disk_read(ctx, v.geometry.volume_bytes, *disk, b)?;
    }
    let (claims, count) = p.claims(number)?;
    audit_claims(
        v,
        ctx,
        &b,
        p.p,
        claims.get(..count).ok_or(EIO)?,
        Some(AuditOverlay::mapped(p.p, blocks, n)),
        scratch,
    )?;
    mutate_mapped(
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
    Ok((id.parent, id.parent_seq, pl, len))
}

#[cfg(not(test))]
#[inline(never)]
pub(crate) fn recover_mapped(
    v: &Volume,
    ctx: *mut c_void,
    j: &journal::Journal,
    io: &mut KernelJournalIo,
    work: &mut [u8],
    scratch: &mut [u8],
    current: &mut [u8],
) -> Res<([u64; MAX_MAPPED_BLOCKS], usize)> {
    use journal::Io;
    let h = j.header;
    let n = h.count.checked_sub(3).ok_or(EUCLEAN)?;
    if !(2..=MAX_CLUSTERS_MAPPED).contains(&n) {
        return Err(EUCLEAN);
    }
    let mut disks = [0u64; MAX_CLUSTERS_MAPPED];
    for (out, item) in disks
        .get_mut(..n)
        .ok_or(EIO)?
        .iter_mut()
        .zip(h.items.get(1..1 + n).ok_or(EIO)?)
    {
        *out = item.target;
    }
    let b = volume_bitmap(v, ctx, scratch)?;
    let p = placement(
        v,
        &j.desc,
        &b,
        h.offset,
        h.target_number,
        disks.get(..n).ok_or(EIO)?,
    )?;
    let (pl, len) = p.plan()?;
    let plan = pl.get(..len).ok_or(EIO)?;
    j.compare_plan(plan)?;
    let total = len.checked_mul(4096).ok_or(OVERFLOW)?;
    let area = work.get_mut(..2 * total).ok_or(EINVAL)?;
    let (old, new) = area.split_at_mut(total);
    if scratch.len() != MAX_RECORD || current.len() != MAX_RECORD {
        return Err(EINVAL);
    }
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
    audit_claims(
        v,
        ctx,
        &b,
        p.p,
        claims.get(..count).ok_or(EIO)?,
        Some(AuditOverlay::mapped(p.p, old, n)),
        scratch,
    )?;
    scratch.copy_from_slice(bytes(new, (n + 1) * 4096, 4096)?);
    let rec = block_record(v, p.p.target, scratch)?;
    fixup(rec)?;
    let map = existing_mapped(v, rec, h.target_sequence)?;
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
    mutate_mapped(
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
    Ok((pl, len))
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_mapped_prepare(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *const c_void,
    number: u64,
    seq: u16,
    n: usize,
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
        || !(2..=MAX_CLUSTERS_MAPPED).contains(&n)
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
    let b = unsafe { slice::from_raw_parts_mut(blocks, (n + 3) * 4096) };
    let s = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let out = unsafe { slice::from_raw_parts_mut(caller_plan, n + 3) };
    match prepare_mapped(
        v, ctx, &j.desc, number, seq, n, new_size, off, input, time, b, s,
    ) {
        Ok((n, ps, pl, count)) => {
            unsafe {
                parent.write(n);
                parent_seq.write(ps)
            };
            if let Some(p) = pl.get(..count) {
                if p.len() != out.len() {
                    return EIO;
                }
                out.copy_from_slice(p);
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
pub(crate) unsafe extern "C" fn rntfs_mapped_commit(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *mut c_void,
    number: u64,
    seq: u16,
    parent: u64,
    parent_seq: u16,
    n: usize,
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
        || !(2..=MAX_CLUSTERS_MAPPED).contains(&n)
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
    let b = unsafe { slice::from_raw_parts(new_blocks, (n + 3) * 4096) };
    let caller = unsafe { slice::from_raw_parts(caller_plan, n + 3) };
    let work_len = match small_metadata_workspace_len(n + 3, workspace_len) {
        Ok(size) => size,
        Err(e) => return e,
    };
    // SAFETY: C owns the separate bounded heap allocation and supplies
    // exactly one block (serial) or count+1 blocks (opt-in batch).
    let work = unsafe { slice::from_raw_parts_mut(scratch, work_len) };
    let mut commit = || -> Res<()> {
        let s = work.get_mut(..MAX_RECORD).ok_or(EINVAL)?;
        let old = existing_mapped(v, v.record(ctx, number, s)?, seq)?;
        if old.count != n || old.id.parent != parent || old.id.parent_seq != parent_seq {
            return Err(EUCLEAN);
        }
        let map = volume_bitmap(v, ctx, s)?;
        let p = placement(v, &j.desc, &map, parent, number, old.disks()?)?;
        let (pl, count) = p.plan()?;
        let plan = pl.get(..count).ok_or(EIO)?;
        if plan != caller {
            return Err(EUCLEAN);
        }
        let (claims, count) = p.claims(number)?;
        audit_claims(v, ctx, &map, p.p, claims.get(..count).ok_or(EIO)?, None, s)?;
        let mut io = KernelJournalIo {
            ctx,
            limit: v.geometry.volume_bytes,
        };
        j.transact_mapped(
            &mut io, number, seq, parent, parent_seq, new_size, off, len as u32, plan, b, work,
        )
    };
    match commit() {
        Ok(()) => 0,
        Err(e) => e,
    }
}

#[cfg(not(test))]
#[inline(never)]
pub(super) unsafe fn publish_bounded_mapping(
    file_state: *mut c_void,
    f: &FileMapping,
    expected_old: &[u64],
    expected_new: &[u64],
) -> Res<()> {
    unsafe{publish_mapping_bounded::<MAX_CLUSTERS_MAPPED>(file_state,f,expected_old,expected_new)}
}
pub(super) unsafe fn publish_bulk_mapping(file_state:*mut c_void,f:&FileMapping,expected_old:&[u64],expected_new:&[u64])->Res<()> {
    unsafe{publish_mapping_bounded::<MAX_BULK_CLUSTERS>(file_state,f,expected_old,expected_new)}
}
unsafe fn publish_mapping_bounded<const N:usize>(file_state:*mut c_void,f:&FileMapping,expected_old:&[u64],expected_new:&[u64])->Res<()> {

    // All callers hold both the inode and mount writer locks, invalidate
    // file pages before commit, and preallocate the original small cache.
    // Validate the OLD cache exact physical prefix and fresh NEW map before
    // writing either cached header or run tail (no allocation after commit).
    {
        let old = unsafe { cached_mapping(file_state) }?;
        if old.resident_len.is_some()
            || old.listed
            || old.compression_unit != 0
            || old.size == 0
            || old.initialized != old.size
        {
            return Err(EUCLEAN);
        }
        let (disks, n) = expand_runs_bounded::<N,_>(&old.runs)?;
        if disks.get(..n).ok_or(EIO)? != expected_old {
            return Err(EUCLEAN);
        }
    }
    if f.resident_len.is_some()
        || f.listed
        || f.compression_unit != 0
        || f.size == 0
        || f.initialized != f.size
    {
        return Err(EUCLEAN);
    }
    let (disks, n) = expand_runs_bounded::<N,_>(&f.runs)?;
    if disks.get(..n).ok_or(EIO)? != expected_new {
        return Err(EUCLEAN);
    }
    let capacity = unsafe { file_state.cast::<CachedFile>().as_ref() }
        .ok_or(EINVAL)?
        .capacity;
    if capacity != MAX_RUNS || f.runs.count > capacity {
        return Err(EUCLEAN);
    }
    let source = f.runs.all()?;
    let values = unsafe {
        slice::from_raw_parts_mut(
            file_state
                .cast::<u8>()
                .add(size_of::<CachedFile>())
                .cast::<Run>(),
            capacity,
        )
    };
    values
        .get_mut(..f.runs.count)
        .ok_or(EIO)?
        .copy_from_slice(source);
    values.get_mut(f.runs.count..).ok_or(EIO)?.fill(EMPTY_RUN);
    let h = CachedFile {
        size: f.size,
        initialized: f.initialized,
        compression_unit: 0,
        covered: f.runs.covered,
        count: f.runs.count,
        capacity,
        resident_len: None,
        listed: false,
    };
    unsafe { file_state.cast::<CachedFile>().write(h) };
    Ok(())
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_mapped_refresh(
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
        || !(2..=MAX_CLUSTERS_MAPPED).contains(&n)
        || !(2..=n).contains(&old_n)
        || n - old_n > 1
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
            match unsafe { publish_bounded_mapping(file_state, &f, old, expected) } {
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
    fn expand_exact_logical_physical_map_and_reject_duplicates_sparse_or_excessive() {
        let g = Geometry {
            volume_bytes: CLUSTER * 1000,
            sector: 512,
            cluster: CLUSTER,
            record_size: 1024,
            mft_offset: 4 * CLUSTER,
            serial: 1,
        };
        // Two contiguous payload clusters, backward third and separate fourth.
        let r = Runs::decode(&[0x11, 2, 30, 0x11, 1, 0xf6, 0x11, 1, 25, 0], g, false).unwrap();
        let (disks, n) = expand_runs(&r).unwrap();
        assert_eq!(n, 4);
        assert_eq!(
            disks,
            [30 * CLUSTER, 31 * CLUSTER, 20 * CLUSTER, 45 * CLUSTER]
        );
        let duplicate = Runs::decode(&[0x11, 2, 30, 0x11, 1, 1, 0], g, false).unwrap();
        assert!(expand_runs(&duplicate).is_err());
        let sparse = Runs::decode(&[0x11, 1, 30, 0x01, 1, 0], g, true).unwrap();
        assert!(expand_runs(&sparse).is_err());
        let too_many = Runs::decode(&[0x11, 5, 30, 0], g, false).unwrap();
        assert!(expand_runs(&too_many).is_err());
    }
}

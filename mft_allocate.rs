// SPDX-License-Identifier: GPL-2.0-only
//! Experimental mount-only MFT allocation: one adjacent free cluster after
//! the final old MFT extent, full initialized MFT, existing bitmap capacity.
use super::*;
const N: usize = 4;
const BYTES: usize = N * B;
const WORK: usize = (3 * N + 2) * B;
const _: () = assert!(JOURNAL_WORK >= WORK);
#[derive(Clone, Copy)]
struct Allocation {
    l: Layout,
    plan: [u64; N],
    bit: usize,
    mask: u8,
}

/// The candidate loaded from primary or mirror must describe one of the
/// exact old/new geometries, identical complete logical-to-physical prefix. Never
/// derive a physical write range from arbitrary logged target addresses.
fn old_geometry(v: &Volume, count: u64) -> Res<Volume> {
    let next = next_count(count)?;
    if v.requires_ro()
        || v.geometry.cluster != B as u64
        || v.geometry.record_size != RS
        || count % 4 != 0
        || next != count + 4
        || !matches!(v.records,x if x==count||x==next)
        || v.mft.count == 0
    {
        return Err(EOPNOTSUPP);
    }
    let old_len = count.checked_mul(RS as u64).ok_or(OVERFLOW)?;
    let live_len = v.records.checked_mul(RS as u64).ok_or(OVERFLOW)?;
    let runs = v.mft.all()?;
    if v.mft.covered != live_len || runs.first().ok_or(EIO)?.disk != v.geometry.mft_offset {
        return Err(EUCLEAN);
    }
    let mut logical = 0u64;
    for (i, r) in runs.iter().enumerate() {
        if r.logical != logical
            || r.bytes == 0
            || r.disk == SPARSE
            || r.bytes % B as u64 != 0
            || r.disk % B as u64 != 0
            || r.disk.checked_add(r.bytes).ok_or(OVERFLOW)? > v.geometry.volume_bytes
        {
            return Err(EUCLEAN);
        }
        for prev in runs.get(..i).ok_or(EIO)? {
            if overlap(*r, *prev)? {
                return Err(EUCLEAN);
            }
        }
        logical = logical.checked_add(r.bytes).ok_or(OVERFLOW)?;
    }
    if logical != live_len {
        return Err(EUCLEAN);
    }
    let last = runs.last().ok_or(EUCLEAN)?;
    // New mapping may only lengthen the already existing last run. A new
    // separate run, or altered earlier run lengths/deltas, is NOT a valid
    // kind53 history. Logged old FILE0 is reparsed against this exact prefix.
    let last_old = old_len.checked_sub(last.logical).ok_or(EUCLEAN)?;
    if last_old == 0 || last_old % B as u64 != 0 || last_old > last.bytes {
        return Err(EUCLEAN);
    }
    let mut old = clone_old(v, count);
    old.mft.covered = old_len;
    let idx = old.mft.count.checked_sub(1).ok_or(EUCLEAN)?;
    old.mft.values.get_mut(idx).ok_or(EIO)?.bytes = last_old;
    Ok(old)
}
fn placement(
    old: &Volume,
    ctx: *mut c_void,
    desc: &journal::Desc,
    scratch: &mut [u8],
) -> Res<Allocation> {
    let primary = mft_block(old, 0)?;
    let dirty = mft_block(old, 3)?;
    let anchor = mft_block(old, desc.number)?;
    if desc.number >= old.records
        || primary.disk != old.geometry.mft_offset
        || primary.inner != 0
        || dirty.disk != primary.disk
        || dirty.inner != 3 * RS
    {
        return Err(EUCLEAN);
    }
    let last = old.mft.all()?.last().ok_or(EUCLEAN)?;
    let spare = last.disk.checked_add(last.bytes).ok_or(OVERFLOW)?;
    let mirror = mirror_location(old, ctx, scratch)?;
    let (bitmap, bit, mask) =
        metadata_audit::mft_allocate_bitmap(old, ctx, spare / B as u64, scratch)?;
    let plan = [primary.disk, spare, mirror, bitmap];
    let journal_end = desc.base.checked_add(desc.bytes).ok_or(OVERFLOW)?;
    for (i, p) in plan.iter().enumerate() {
        let end = p.checked_add(B as u64).ok_or(OVERFLOW)?;
        if *p < 16 * 1024
            || p % B as u64 != 0
            || end > old.geometry.volume_bytes
            || *p == anchor.disk
            || (*p < journal_end && desc.base < end)
            || plan.get(..i).ok_or(EIO)?.contains(p)
        {
            return Err(EOPNOTSUPP);
        }
    }
    if spare.checked_add(B as u64).ok_or(OVERFLOW)? >= old.geometry.volume_bytes {
        return Err(EOPNOTSUPP);
    }
    let l = Layout {
        old_count: old.records,
        new_count: next_count(old.records)?,
        plan: [primary.disk, spare, mirror],
        dirty,
    };
    Ok(Allocation { l, plan, bit, mask })
}
fn reconstruct(
    a: Allocation,
    old_v: &Volume,
    old: &[u8],
    new: &mut [u8],
    scratch: &mut [u8],
) -> Res<u16> {
    // Kind36 validates all four FILEs, exact clean old mirror, and old
    // mapping. Suppress only its spare-allocated-size check: new extent
    // is not in the old allocation and is independently proven free.
    let seq = validate_old(
        old_v,
        Layout {
            new_count: a.l.old_count,
            ..a.l
        },
        old.get(..IMAGE_BYTES).ok_or(EIO)?,
        scratch,
    )?;
    reconstruct_new_mode(
        a.l,
        old.get(..IMAGE_BYTES).ok_or(EIO)?,
        new.get_mut(..IMAGE_BYTES).ok_or(EIO)?,
        true,
    )?;
    let bm = image_mut(new, 3)?;
    bm.copy_from_slice(image(old, 3)?);
    let bit = bm.get_mut(a.bit).ok_or(EIO)?;
    if *bit & a.mask != 0 {
        return Err(EUCLEAN);
    }
    *bit |= a.mask;
    // Reparse exact new FILE0, including updated mapping pairs. Existing
    // mapping prefix and physical adjacent extension are verified, not assumed.
    let rec = scratch.get_mut(..RS).ok_or(EIO)?;
    rec.copy_from_slice(bytes(new, 0, RS)?);
    fixup(rec)?;
    let m = data_attr(rec)?.ok_or(EUCLEAN)?;
    let (runs, size, init) = m.nonresident(old_v.geometry, false)?;
    let len = a.l.new_count.checked_mul(RS as u64).ok_or(OVERFLOW)?;
    if size != len || init != len || runs.count != old_v.mft.count || runs.covered != len {
        return Err(EUCLEAN);
    }
    let mut index = 0usize;
    for (before, after) in old_v.mft.all()?.iter().zip(runs.all()?.iter()) {
        index = index.checked_add(1).ok_or(OVERFLOW)?;
        let expected = if index == runs.count {
            before.bytes.checked_add(B as u64).ok_or(OVERFLOW)?
        } else {
            before.bytes
        };
        if after.logical != before.logical || after.disk != before.disk || after.bytes != expected {
            return Err(EUCLEAN);
        }
    }
    Ok(seq)
}
fn refresh(v: &mut Volume, count: u64) -> Res<()> {
    let len = count.checked_mul(RS as u64).ok_or(OVERFLOW)?;
    let idx = v.mft.count.checked_sub(1).ok_or(EUCLEAN)?;
    let last = v.mft.values.get_mut(idx).ok_or(EIO)?;
    let bytes = len.checked_sub(last.logical).ok_or(EUCLEAN)?;
    if bytes == 0 || bytes % B as u64 != 0 {
        return Err(EUCLEAN);
    }
    last.bytes = bytes;
    v.mft.covered = len;
    v.records = count;
    v.bootstrap_mirror = false;
    Ok(())
}
#[inline(never)]
pub(crate) fn initialize(
    v: &mut Volume,
    ctx: *mut c_void,
    j: &mut journal::Journal,
    io: &mut impl Io,
    work: &mut [u8],
    d: &mut [u8],
    f: &mut [u8],
    a: &mut [u8],
    b: &mut [u8],
) -> Res<()> {
    if j.header.pending() || v.bootstrap_mirror {
        return Err(EUCLEAN);
    }
    // No spare tail. This path does not opportunistically allocate when
    // existing preallocation can serve kind36.
    let old = old_geometry(v, v.records)?;
    let p = placement(&old, ctx, &j.desc, d)?;
    let (old_images, rest) = work
        .get_mut(..(2 * N + 2) * B)
        .ok_or(EINVAL)?
        .split_at_mut(BYTES);
    let (new, dirty) = rest.split_at_mut(BYTES);
    let (od, nd) = dirty.split_at_mut(B);
    for (i, pos) in p.plan.iter().enumerate() {
        io.read(*pos, image_mut(old_images, i)?)?;
    }
    let seq = reconstruct(p, &old, old_images, new, d)?;
    metadata_audit::prove_mft_allocate(
        &old,
        ctx,
        None,
        p.plan[2],
        p.l.new_count,
        &j.desc,
        p.plan[1],
        d,
        f,
        a,
    )?;
    dirty_image(&old, p.l, image(old_images, 0)?, od)?;
    dirty_image(&old, p.l, image(new, 0)?, nd)?;
    let images = MftInitImages {
        old: old_images,
        new,
        old_dirty: od,
        new_dirty: nd,
    };
    j.transact_mft_init(io, seq, p.l.old_count, 4, &p.plan, images, b)?;
    refresh(v, p.l.new_count)
}
#[inline(never)]
pub(crate) fn recover(
    v: &mut Volume,
    ctx: *mut c_void,
    j: &mut journal::Journal,
    io: &mut impl Io,
    work: &mut [u8],
    d: &mut [u8],
    f: &mut [u8],
    a: &mut [u8],
    b: &mut [u8],
) -> Res<()> {
    let h = j.header;
    if h.kind != journal::KIND_MFT_ALLOCATE || !h.pending() || h.length != 4 {
        return Err(EINVAL);
    }
    let old = old_geometry(v, h.offset)?;
    let p = placement(&old, ctx, &j.desc, d)?;
    j.compare_plan(&p.plan)?;
    let (old_images, rest) = work.get_mut(..WORK).ok_or(EINVAL)?.split_at_mut(BYTES);
    let (new, rest) = rest.split_at_mut(BYTES);
    let (od, rest) = rest.split_at_mut(B);
    let (nd, expected) = rest.split_at_mut(B);
    for i in 0..N {
        j.read_old(io, i, image_mut(old_images, i)?)?;
        j.read_new(io, i, image_mut(new, i)?)?;
    }
    j.read_mft_dirty(io, false, od)?;
    j.read_mft_dirty(io, true, nd)?;
    if reconstruct(p, &old, old_images, expected, d)? != h.target_sequence || expected != new {
        return Err(EUCLEAN);
    }
    dirty_image(&old, p.l, image(old_images, 0)?, b)?;
    if b != od {
        return Err(EUCLEAN);
    }
    dirty_image(&old, p.l, image(new, 0)?, b)?;
    if b != nd {
        return Err(EUCLEAN);
    }
    let images = MftInitImages {
        old: old_images,
        new,
        old_dirty: od,
        new_dirty: nd,
    };
    let history = j.validate_mft_history(io, &p.plan, images, b)?;
    if v.bootstrap_mirror && history.mirror_records(p.l.old_count, p.l.new_count) != Some(v.records)
    {
        return Err(EUCLEAN);
    }
    metadata_audit::prove_mft_allocate(
        &old,
        ctx,
        Some(Overlay {
            plan: &p.plan,
            old: old_images,
        }),
        p.plan[2],
        p.l.new_count,
        &j.desc,
        p.plan[1],
        d,
        f,
        a,
    )?;
    let count = if h.committed() {
        p.l.new_count
    } else {
        p.l.old_count
    };
    j.recover_mft_init(io, &p.plan, images, b)?;
    refresh(v, count)
}

#[cfg(test)]
mod tests {
    use super::*;
    fn candidate(grown: bool) -> Volume {
        let count = if grown { 80 } else { 76 };
        let mut runs = Runs::empty([EMPTY_RUN; MAX_RUNS]);
        let map = [
            Run {
                logical: 0,
                disk: 4 * 4096,
                bytes: 17 * 4096,
            },
            Run {
                logical: 17 * 4096,
                disk: 2500 * 4096,
                bytes: 4096,
            },
            Run {
                logical: 18 * 4096,
                disk: 100 * 4096,
                bytes: if grown { 8192 } else { 4096 },
            },
        ];
        runs.values[..3].copy_from_slice(&map);
        runs.count = 3;
        runs.covered = count * 1024;
        Volume {
            geometry: Geometry {
                volume_bytes: 8191 * 4096,
                cluster: 4096,
                sector: 512,
                record_size: 1024,
                mft_offset: 4 * 4096,
                serial: 1,
            },
            mft: runs,
            records: count,
            mft_listed: false,
            root_listed: false,
            large_boot_index: false,
            bootstrap_mirror: false,
        }
    }
    #[test]
    fn allocated_final_run_old_and_new_candidate_geometry() {
        let old = candidate(false);
        let mut grown = candidate(true);
        let derived = old_geometry(&grown, 76).unwrap();
        assert_eq!(derived.records, 76);
        assert!(derived.mft.all().unwrap() == old.mft.all().unwrap());
        refresh(&mut grown, 76).unwrap();
        assert!(grown.mft.all().unwrap() == old.mft.all().unwrap());
        refresh(&mut grown, 80).unwrap();
        assert!(grown.mft.all().unwrap() == candidate(true).mft.all().unwrap());
        // A new separate mapping pair cannot be interpreted as the old
        // final-pair extension: old prefix would leave a zero-length run.
        let mut separate = candidate(false);
        separate.records = 80;
        separate.mft.covered = 80 * 1024;
        separate.mft.count = 4;
        separate.mft.values[3] = Run {
            logical: 19 * 4096,
            disk: 101 * 4096,
            bytes: 4096,
        };
        assert!(old_geometry(&separate, 76).is_err());
        let mut aliased = candidate(true);
        aliased.mft.values[2].disk = 2500 * 4096;
        assert!(old_geometry(&aliased, 76).is_err());
        let mut logical_gap = candidate(true);
        logical_gap.mft.values[1].logical += 4096;
        assert!(old_geometry(&logical_gap, 76).is_err());
    }
}

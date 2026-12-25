// SPDX-License-Identifier: GPL-2.0-only
//! Experimental mount-only initialization of at most four MFT FILE slots
//! in one already allocated physical 4KiB block. No MFT run/bitmap growth,
//! no volume allocation, and no mutation of a published Volume. Dedicated
//! kind36 primary/mirror protocol is in mft_init_journal.rs.
use super::*;
use crate::journal::{Io, MftInitImages};
use namespace::metadata_audit::{self, Overlay};

#[path="mft_allocate.rs"]
pub(crate) mod allocate;

const B: usize = journal::BLOCK;
const RS: usize = 1024;
const PER_BLOCK: u64 = (B / RS) as u64;
const COUNT: usize = 3;
const IMAGE_BYTES: usize = COUNT * B;
const RECOVERY_WORK: usize = 11 * B;
const _: () = assert!(JOURNAL_WORK >= RECOVERY_WORK);

pub(crate) fn mirror_from_boot(g: Geometry, boot: &[u8]) -> Res<u64> {
    if g.cluster != B as u64 || g.sector != 512 || g.record_size != RS {
        return Err(EOPNOTSUPP);
    }
    let mirror = u64_at(boot, 56)?.checked_mul(g.cluster).ok_or(OVERFLOW)?;
    if mirror < 16 * 1024
        || mirror == g.mft_offset
        || mirror.checked_add(B as u64).ok_or(OVERFLOW)? > g.volume_bytes
    {
        return Err(EUCLEAN);
    }
    Ok(mirror)
}
fn mirror_location(v: &Volume, ctx: *mut c_void, scratch: &mut [u8]) -> Res<u64> {
    let boot = scratch.get_mut(..512).ok_or(EINVAL)?;
    disk_read(ctx, v.geometry.volume_bytes, 0, boot)?;
    let g = Geometry::parse(boot, v.geometry.volume_bytes)?;
    if g.serial != v.geometry.serial
        || g.volume_bytes != v.geometry.volume_bytes
        || g.cluster != v.geometry.cluster
        || g.sector != v.geometry.sector
        || g.record_size != v.geometry.record_size
        || g.mft_offset != v.geometry.mft_offset
    {
        return Err(EUCLEAN);
    }
    // The fallback path uses this same strict 4K default geometry; don't
    // start a transaction that its own recovery bootstrap cannot reopen.
    let index_code = *boot.get(68).ok_or(EIO)? as i8;
    if !matches!(index_code, 1 | -12) {
        return Err(EOPNOTSUPP);
    }
    mirror_from_boot(g, boot)
}
fn put(out: &mut [u8], at: usize, src: &[u8]) -> Res<()> {
    out.get_mut(at..at.checked_add(src.len()).ok_or(OVERFLOW)?)
        .ok_or(EIO)?
        .copy_from_slice(src);
    Ok(())
}
fn p16(out: &mut [u8], at: usize, n: u16) -> Res<()> {
    put(out, at, &n.to_le_bytes())
}
fn p32(out: &mut [u8], at: usize, n: u32) -> Res<()> {
    put(out, at, &n.to_le_bytes())
}
fn p64(out: &mut [u8], at: usize, n: u64) -> Res<()> {
    put(out, at, &n.to_le_bytes())
}

#[derive(Clone, Copy)]
struct Layout {
    old_count: u64,
    new_count: u64,
    plan: [u64; COUNT],
    dirty: MftBlock,
}
fn next_count(old: u64) -> Res<u64> {
    if !(24..MAX_RECORDS).contains(&old) {
        return Err(EOPNOTSUPP);
    }
    let n = old
        .checked_add(PER_BLOCK - old % PER_BLOCK)
        .ok_or(OVERFLOW)?;
    if n > MAX_RECORDS {
        return Err(EOPNOTSUPP);
    }
    Ok(n)
}
fn layout(
    v: &Volume,
    ctx: *mut c_void,
    desc: &journal::Desc,
    old_count: u64,
    scratch: &mut [u8],
) -> Res<Layout> {
    if v.requires_ro()
        || v.geometry.cluster != B as u64
        || v.geometry.sector != 512
        || v.geometry.record_size != RS
    {
        return Err(EOPNOTSUPP);
    }
    let new_count = next_count(old_count)?;
    if (v.records != old_count && v.records != new_count) || desc.number >= old_count {
        return Err(EUCLEAN);
    }
    let start = old_count.checked_mul(RS as u64).ok_or(OVERFLOW)? & !(B as u64 - 1);
    let end = start.checked_add(B as u64).ok_or(OVERFLOW)?;
    if end > v.mft.covered {
        return Err(EOPNOTSUPP);
    }
    let mut spare = None;
    for r in v.mft.all()? {
        if start >= r.logical && end <= r.logical.checked_add(r.bytes).ok_or(OVERFLOW)? {
            if r.disk == SPARSE {
                return Err(EUCLEAN);
            }
            let disk = r
                .disk
                .checked_add(start.checked_sub(r.logical).ok_or(EIO)?)
                .ok_or(OVERFLOW)?;
            if spare.replace(disk).is_some() {
                return Err(EUCLEAN);
            }
        }
    }
    let spare = spare.ok_or(EOPNOTSUPP)?;
    let primary = mft_block(v, 0)?;
    let dirty = mft_block(v, 3)?;
    let anchor = mft_block(v, desc.number)?;
    if primary.disk != v.geometry.mft_offset
        || primary.inner != 0
        || dirty.disk != primary.disk
        || dirty.inner != 3 * RS
    {
        return Err(EUCLEAN);
    }
    let mirror = mirror_location(v, ctx, scratch)?;
    let plan = [primary.disk, spare, mirror];
    let journal_end = desc.base.checked_add(desc.bytes).ok_or(OVERFLOW)?;
    for (i, p) in plan.iter().enumerate() {
        let stop = p.checked_add(B as u64).ok_or(OVERFLOW)?;
        if *p < 16 * 1024
            || p % B as u64 != 0
            || stop > v.geometry.volume_bytes
            || *p == anchor.disk
            || (*p < journal_end && desc.base < stop)
            || plan.get(..i).ok_or(EIO)?.contains(p)
        {
            return Err(EOPNOTSUPP);
        }
    }
    Ok(Layout {
        old_count,
        new_count,
        plan,
        dirty,
    })
}
fn image(raw: &[u8], i: usize) -> Res<&[u8]> {
    bytes(raw, i.checked_mul(B).ok_or(OVERFLOW)?, B)
}
fn image_mut(raw: &mut [u8], i: usize) -> Res<&mut [u8]> {
    let at = i.checked_mul(B).ok_or(OVERFLOW)?;
    raw.get_mut(at..at.checked_add(B).ok_or(OVERFLOW)?)
        .ok_or(EIO)
}

/// The clean primary and mirror must be byte-identical in this deliberately
/// narrow layout, not merely two plausible mappings. Verify all four FILEs,
/// exact base MFT DATA runlist, sequence, and old initialized/data size.
#[inline(never)]
fn validate_old(v: &Volume, l: Layout, old: &[u8], scratch: &mut [u8]) -> Res<u16> {
    if old.len() != IMAGE_BYTES || image(old, 0)? != image(old, 2)? {
        return Err(EUCLEAN);
    }
    let clean = image(old, 0)?;
    let mut seq = 0u16;
    for n in 0..4usize {
        let rec = scratch.get_mut(..RS).ok_or(EINVAL)?;
        rec.copy_from_slice(bytes(clean, n.checked_mul(RS).ok_or(OVERFLOW)?, RS)?);
        fixup(rec)?;
        if u16_at(rec, 22)? & 1 == 0
            || u64_at(rec, 32)? != 0
            || u16_at(rec, 16)? == 0
            || u32_at(rec, 44)? != n as u32
        {
            return Err(EUCLEAN);
        }
        if n == 0 {
            seq = u16_at(rec, 16)?;
            let a = data_attr(rec)?.ok_or(EUCLEAN)?;
            let (runs, size, init) = a.nonresident(v.geometry, false)?;
            let expected = l.old_count.checked_mul(RS as u64).ok_or(OVERFLOW)?;
            let new_end = l.new_count.checked_mul(RS as u64).ok_or(OVERFLOW)?;
            if a.flags != 0
                || u16_at(a.raw, 34)? != 0
                || size != expected
                || init != expected
                || u64_at(a.raw, 40)? != v.mft.covered
                || runs.covered != v.mft.covered
                || runs.all()? != v.mft.all()?
                || new_end > runs.covered
            {
                return Err(EUCLEAN);
            }
        } else if n == 3 {
            check_volume_info(rec)?;
        }
    }
    Ok(seq)
}
fn free_record(rec: &mut [u8], number: u64) -> Res<()> {
    if rec.len() != RS || number >= MAX_RECORDS {
        return Err(EOPNOTSUPP);
    }
    // Canonical native mkntfs unused FILE shape (no live attributes, link
    // count/base/flags zero, sequence1 and sealed USA marker2).
    rec.fill(0);
    put(rec, 0, b"FILE")?;
    p16(rec, 4, 48)?;
    p16(rec, 6, 3)?;
    p16(rec, 16, 1)?;
    p16(rec, 20, 56)?;
    p32(rec, 24, 64)?;
    p32(rec, 28, RS as u32)?;
    p32(rec, 44, u32::try_from(number).map_err(|_| OVERFLOW)?)?;
    p16(rec, 48, 1)?;
    p32(rec, 56, END_ATTR)?;
    seal_usa(rec)
}
/// Return final mapping-pair unsigned length location/width/new value and
/// total old clusters. The caller has independently decoded and validated
/// the complete old runlist against the candidate logical/physical map.
/// No mapping-pair width changes, relocations or new pairs are permitted.
fn final_pair_growth(raw:&[u8],old_end:u64)->Res<(usize,usize,u64,u64)> {
    if u64_at(raw,40)?!=old_end || old_end%B as u64!=0 {return Err(EUCLEAN);}
    let mut at=u16_at(raw,32)? as usize;
    if at<64{return Err(EUCLEAN);}
    let mut last=None;let mut total=0u64;let mut nr=0usize;
    loop {
        let head=*raw.get(at).ok_or(EIO)?;
        if head==0{break;}
        let width=(head&15) as usize;let ow=(head>>4) as usize;
        if !(1..=8).contains(&width)||!(1..=8).contains(&ow){return Err(EUCLEAN);}
        let pos=at.checked_add(1).ok_or(OVERFLOW)?;
        let count=little_var(bytes(raw,pos,width)?)?;
        if count==0{return Err(EUCLEAN);}
        let delta=pos.checked_add(width).ok_or(OVERFLOW)?;
        let _=signed_var(bytes(raw,delta,ow)?)?;
        at=delta.checked_add(ow).ok_or(OVERFLOW)?;
        nr=nr.checked_add(1).ok_or(OVERFLOW)?;if nr>MAX_RUNS{return Err(EOPNOTSUPP);}
        total=total.checked_add(count).ok_or(OVERFLOW)?;
        last=Some((pos,width,count));
    }
    if total!=old_end/B as u64{return Err(EUCLEAN);}
    let(pos,width,count)=last.ok_or(EUCLEAN)?;
    let increased=count.checked_add(1).ok_or(OVERFLOW)?;
    if width<8 && increased>=1u64.checked_shl((8*width) as u32).ok_or(OVERFLOW)?{return Err(EOPNOTSUPP);}
    Ok((pos,width,increased,total))
}
fn reconstruct_new(l: Layout, old: &[u8], new: &mut [u8]) -> Res<()> { reconstruct_new_mode(l,old,new,false) }
fn reconstruct_new_mode(l: Layout, old: &[u8], new: &mut [u8], allocate:bool) -> Res<()> {
    if old.len() != IMAGE_BYTES || new.len() != IMAGE_BYTES {
        return Err(EINVAL);
    }
    new.copy_from_slice(old);
    let primary = image_mut(new, 0)?;
    let rec = primary.get_mut(..RS).ok_or(EIO)?;
    fixup(rec)?;
    let a = data_attr(rec)?.ok_or(EUCLEAN)?;
    if a.resident {
        return Err(EUCLEAN);
    }
    let at = (a.raw.as_ptr() as usize)
        .checked_sub(rec.as_ptr() as usize)
        .ok_or(EIO)?;
    let end = l.new_count.checked_mul(RS as u64).ok_or(OVERFLOW)?;
    if allocate {
        // Preserve every earlier pair and the final LCN delta exactly.
        // Only the unsigned length field of the final mapping pair grows.
        let old_end=l.old_count.checked_mul(RS as u64).ok_or(OVERFLOW)?;
        let (pos,width,increased,old_clusters)=final_pair_growth(a.raw,old_end)?;
        let len_at=at.checked_add(pos).ok_or(OVERFLOW)?;
        p64(rec,at.checked_add(24).ok_or(OVERFLOW)?,old_clusters)?;
        p64(rec,at.checked_add(40).ok_or(OVERFLOW)?,end)?;
        put(rec,len_at,increased.to_le_bytes().get(..width).ok_or(EIO)?)?;
    }
    p64(rec, at.checked_add(48).ok_or(OVERFLOW)?, end)?;
    p64(rec, at.checked_add(56).ok_or(OVERFLOW)?, end)?;
    seal_usa(rec)?;
    let spare = image_mut(new, 1)?;
    for number in l.old_count..l.new_count {
        let at = (number % PER_BLOCK)
            .checked_mul(RS as u64)
            .ok_or(OVERFLOW)? as usize;
        free_record(
            spare
                .get_mut(at..at.checked_add(RS).ok_or(OVERFLOW)?)
                .ok_or(EIO)?,
            number,
        )?;
    }
    // Primary clean and mirror remain exact mirrors; copy inside the same
    // allocated buffer without another block-sized stack object.
    new.copy_within(..B, 2 * B);
    Ok(())
}
fn dirty_image(v: &Volume, l: Layout, clean: &[u8], out: &mut [u8]) -> Res<()> {
    if clean.len() != B || out.len() != B {
        return Err(EINVAL);
    }
    out.copy_from_slice(clean);
    set_dirty_record(v, l.dirty, out)
}
fn clone_old(v: &Volume, records: u64) -> Volume {
    Volume {
        geometry: v.geometry,
        mft: v.mft,
        records,
        mft_listed: v.mft_listed,
        root_listed: v.root_listed,
        large_boot_index: v.large_boot_index,
        bootstrap_mirror: false,
    }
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
    let l = layout(v, ctx, &j.desc, v.records, d)?;
    let work = work.get_mut(..8 * B).ok_or(EINVAL)?;
    let (old, rest) = work.split_at_mut(IMAGE_BYTES);
    let (new, dirty) = rest.split_at_mut(IMAGE_BYTES);
    let (old_dirty, new_dirty) = dirty.split_at_mut(B);
    for (i, p) in l.plan.iter().enumerate() {
        io.read(*p, image_mut(old, i)?)?;
    }
    let seq = validate_old(v, l, old, d)?;
    // No target write/log mutation before existing global MFT + mirror
    // ownership and reserved zero spare bitmap bits are independently proven.
    metadata_audit::prove_mft_init(v, ctx, None, l.plan[2], l.new_count, &j.desc, d, f, a)?;
    reconstruct_new(l, old, new)?;
    dirty_image(v, l, image(old, 0)?, old_dirty)?;
    dirty_image(v, l, image(new, 0)?, new_dirty)?;
    let images = MftInitImages {
        old,
        new,
        old_dirty,
        new_dirty,
    };
    j.transact_mft_init(
        io,
        seq,
        l.old_count,
        l.new_count.checked_sub(l.old_count).ok_or(EIO)?,
        &l.plan,
        images,
        b,
    )?;
    // This exclusive mutable access exists only in pre-root attach. Once
    // exposed, all inode readers retain a fixed, immutable Volume again.
    v.records = l.new_count;
    Ok(())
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
    if h.kind != journal::KIND_MFT_INIT || !h.pending() {
        return Err(EINVAL);
    }
    let l = layout(v, ctx, &j.desc, h.offset, d)?;
    if h.offset.checked_add(h.length).ok_or(OVERFLOW)? != l.new_count {
        return Err(EUCLEAN);
    }
    j.compare_plan(&l.plan)?;
    let work = work.get_mut(..RECOVERY_WORK).ok_or(EINVAL)?;
    let (old, rest) = work.split_at_mut(IMAGE_BYTES);
    let (new, rest) = rest.split_at_mut(IMAGE_BYTES);
    let (old_dirty, rest) = rest.split_at_mut(B);
    let (new_dirty, expected) = rest.split_at_mut(B);
    for i in 0..COUNT {
        j.read_old(io, i, image_mut(old, i)?)?;
        j.read_new(io, i, image_mut(new, i)?)?;
    }
    j.read_mft_dirty(io, false, old_dirty)?;
    j.read_mft_dirty(io, true, new_dirty)?;
    let seq = validate_old(v, l, old, d)?;
    if seq != h.target_sequence {
        return Err(EUCLEAN);
    }
    // Reconstruct every byte of the new payload and both logged dirty
    // intermediate pages, not merely their checksums or requested count.
    reconstruct_new(l, old, expected)?;
    if expected != new {
        return Err(EUCLEAN);
    }
    dirty_image(v, l, image(old, 0)?, b)?;
    if b != old_dirty {
        return Err(EUCLEAN);
    }
    dirty_image(v, l, image(new, 0)?, b)?;
    if b != new_dirty {
        return Err(EUCLEAN);
    }
    let images = MftInitImages {
        old,
        new,
        old_dirty,
        new_dirty,
    };
    let history = j.validate_mft_history(io, &l.plan, images, b)?;
    if v.bootstrap_mirror && history.mirror_records(l.old_count, l.new_count) != Some(v.records) {
        return Err(EUCLEAN);
    }
    // The original record count may be smaller than the bootstrapped
    // candidate. Audit the entire old view, with old primary/spare/mirror
    // overlay and old bitmap capacity/ownership, before any replay write.
    let old_v = clone_old(v, l.old_count);
    metadata_audit::prove_mft_init(
        &old_v,
        ctx,
        Some(Overlay { plan: &l.plan, old }),
        l.plan[2],
        l.new_count,
        &j.desc,
        d,
        f,
        a,
    )?;
    let count = if h.committed() {
        l.new_count
    } else {
        l.old_count
    };
    j.recover_mft_init(io, &l.plan, images, b)?;
    v.records = count;
    v.bootstrap_mirror = false;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{fs, vec};

    #[test]
    fn last_pair_growth_single_and_fragmented_preserves_encoding() {
        fn attr(pairs:&[u8],clusters:u64)->Vec<u8>{
            let mut r=vec![0;64+pairs.len()];p16(&mut r,32,64).unwrap();p64(&mut r,40,clusters*4096).unwrap();r[64..].copy_from_slice(pairs);r
        }
        // Exact old single-run reconstruction stays byte-compatible with
        // previously published kind53 journal records.
        let single=attr(&[0x11,19,4,0],19);
        assert_eq!(final_pair_growth(&single,19*4096),Ok((65,1,20,19)));
        // First run remains unchanged; final delta positive then negative.
        let two=attr(&[0x11,17,4,0x21,2,0xac,0x04,0],19);
        assert_eq!(final_pair_growth(&two,19*4096),Ok((68,1,3,19)));
        let three=attr(&[0x11,17,4,0x21,1,0xc0,0x09,0x21,1,0xa0,0xf6,0],19);
        assert_eq!(final_pair_growth(&three,19*4096),Ok((72,1,2,19)));
        for pairs in [&[0x11,0,4,0][..],&[0x01,19,0][..],&[0x21,19,4][..],&[0x91,19,4,0][..],&[0x11,18,4,0][..]] {
            assert!(final_pair_growth(&attr(pairs,19),19*4096).is_err());
        }
        assert_eq!(final_pair_growth(&attr(&[0x11,255,4,0],255),255*4096),Err(EOPNOTSUPP));
        assert_eq!(final_pair_growth(&attr(&[0x12,255,0,4,0],255),255*4096),Ok((65,2,256,255)));
    }

    #[test]
    fn spare_count_and_canonical_free_file_record() {
        assert_eq!(next_count(68), Ok(72));
        assert_eq!(next_count(69), Ok(72));
        assert_eq!(next_count(70), Ok(72));
        assert_eq!(next_count(71), Ok(72));
        assert_eq!(next_count(MAX_RECORDS - 1), Ok(MAX_RECORDS));
        for n in [0, 23, MAX_RECORDS, MAX_RECORDS + 1, u64::MAX] {
            assert_eq!(next_count(n), Err(EOPNOTSUPP));
        }
        let mut rec = [0xa5; RS];
        free_record(&mut rec, 68).unwrap();
        fixup(&mut rec).unwrap();
        assert_eq!(u16_at(&rec, 16), Ok(1));
        assert_eq!(u16_at(&rec, 18), Ok(0));
        assert_eq!(u16_at(&rec, 20), Ok(56));
        assert_eq!(u16_at(&rec, 22), Ok(0));
        assert_eq!(u32_at(&rec, 24), Ok(64));
        assert_eq!(u32_at(&rec, 28), Ok(RS as u32));
        assert_eq!(u64_at(&rec, 32), Ok(0));
        assert_eq!(u32_at(&rec, 44), Ok(68));
        let mut attrs = 0;
        visit(&rec, |_| {
            attrs += 1;
            Ok(())
        })
        .unwrap();
        assert_eq!(attrs, 0);
        assert!(rec[64..].iter().all(|&b| b == 0));
        assert_eq!(free_record(&mut rec, MAX_RECORDS), Err(EOPNOTSUPP));
    }
    #[test]
    fn native_first_block_reconstruction_and_mirror_bootstrap_candidate() {
        let mut raw = fs::read("images/good.img").unwrap();
        let ctx = (&mut raw as *mut Vec<u8>).cast();
        let mut scratch = [0; MAX_RECORD];
        let v = Volume::open(ctx, raw.len() as u64, &mut scratch).unwrap();
        assert!(!v.bootstrap_mirror);
        let desc = journal::Desc {
            base: v.geometry.volume_bytes - 1024 * 1024,
            bytes: journal::JOURNAL_BYTES,
            volume_bytes: v.geometry.volume_bytes,
            serial: v.geometry.serial,
            number: 24,
            sequence: 1,
            reserved: [0; 6],
        };
        let l = layout(&v, ctx, &desc, v.records, &mut scratch).unwrap();
        let mut old = vec![0; IMAGE_BYTES];
        let mut new = old.clone();
        for (i, p) in l.plan.iter().enumerate() {
            image_mut(&mut old, i)
                .unwrap()
                .copy_from_slice(&raw[*p as usize..*p as usize + B]);
        }
        assert_eq!(validate_old(&v, l, &old, &mut scratch), Ok(1));
        reconstruct_new(l, &old, &mut new).unwrap();
        let prefix = (l.old_count % PER_BLOCK) as usize * RS;
        assert_eq!(&old[B..B + prefix], &new[B..B + prefix]);
        for n in l.old_count..l.new_count {
            let at = (n % PER_BLOCK) as usize * RS;
            let mut r = new[B + at..B + at + RS].to_vec();
            fixup(&mut r).unwrap();
            assert_eq!(u32_at(&r, 44).unwrap(), n as u32);
            assert_eq!(u16_at(&r, 22), Ok(0));
        }
        let mut dirty = [0; B];
        dirty_image(&v, l, image(&new, 0).unwrap(), &mut dirty).unwrap();
        let mut r = dirty[3 * RS..4 * RS].to_vec();
        fixup(&mut r).unwrap();
        assert_eq!(check_volume_info(&r), Err(EUCLEAN));
        // Torture the primary USA while leaving its independent native
        // mirror intact. Plain open refuses; explicit recovery may construct
        // only a flagged candidate, never an exposed filesystem here.
        let primary = l.plan[0] as usize + RS - 2;
        raw[primary] ^= 0xff;
        assert!(Volume::open(ctx, raw.len() as u64, &mut scratch).is_err());
        let candidate = Volume::open_recovery(ctx, raw.len() as u64, &mut scratch).unwrap();
        assert!(candidate.bootstrap_mirror);
        assert_eq!(candidate.records, v.records);
        assert!(candidate.mft.all().unwrap() == v.mft.all().unwrap());
        let mirror = l.plan[2] as usize + RS - 2;
        raw[mirror] ^= 0xff;
        assert!(Volume::open_recovery(ctx, raw.len() as u64, &mut scratch).is_err());
    }
}

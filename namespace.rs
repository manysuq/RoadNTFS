// SPDX-License-Identifier: GPL-2.0-only
//! Bounded resident namespace experiments. Only plain existing resident
//! leaf I30 directories, pre-initialized free MFT records and bitmap bits.
//! No growth of MFT, directory index allocation, cluster allocation, hard
//! links, ACL inheritance implementation, or full NTFS namespace semantics.
#![cfg_attr(test, allow(dead_code))]
use super::*;
#[path = "allocation.rs"]
pub(crate) mod allocation;
#[path = "posix_ea.rs"]
pub(crate) mod posix_ea;
#[path = "metadata_audit.rs"]
pub(crate) mod metadata_audit;
#[path = "times_write.rs"]
pub(crate) mod times_write;
#[path = "hardlink_write.rs"]
pub(crate) mod hardlink_write;
#[path = "indexwrite.rs"] pub(crate) mod indexwrite;
#[path = "replace.rs"] pub(crate) mod replace;

pub(crate) const CREATE_BLOCKS: usize = 4;
const RETIRED_BYTES: usize = (MAX_RECORDS / 8) as usize;
pub(crate) const CREATE_BYTES: usize = CREATE_BLOCKS * 4096;
const MAX_NAME: usize = 32;
const MAX_FN: usize = 66 + MAX_NAME * 2;
const EEXIST: i32 = -17;
const ENOSPC: i32 = -28;

fn put(dst: &mut [u8], off: usize, data: &[u8]) -> Res<()> {
    let end = off.checked_add(data.len()).ok_or(OVERFLOW)?;
    dst.get_mut(off..end).ok_or(EIO)?.copy_from_slice(data);
    Ok(())
}
fn p16(dst: &mut [u8], off: usize, x: u16) -> Res<()> {
    put(dst, off, &x.to_le_bytes())
}
fn p32(dst: &mut [u8], off: usize, x: u32) -> Res<()> {
    put(dst, off, &x.to_le_bytes())
}
fn p64(dst: &mut [u8], off: usize, x: u64) -> Res<()> {
    put(dst, off, &x.to_le_bytes())
}
fn align8(n: usize) -> Res<usize> {
    Ok(n.checked_add(7).ok_or(OVERFLOW)? & !7)
}

pub(crate) fn valid_name(name: &[u8]) -> Res<()> {
    if name.is_empty()
        || name.len() > MAX_NAME
        || name.first() == Some(&b'.')
        || name.last() == Some(&b'.')
        || !name
            .iter()
            .all(|c| c.is_ascii_alphanumeric() || matches!(c, b'.' | b'_' | b'-'))
    {
        return Err(EINVAL);
    }
    let basename = name.split(|c| *c == b'.').next().ok_or(EINVAL)?;
    for reserved in [
        b"CON".as_slice(),
        b"PRN",
        b"AUX",
        b"NUL",
        b"COM1",
        b"COM2",
        b"COM3",
        b"COM4",
        b"COM5",
        b"COM6",
        b"COM7",
        b"COM8",
        b"COM9",
        b"LPT1",
        b"LPT2",
        b"LPT3",
        b"LPT4",
        b"LPT5",
        b"LPT6",
        b"LPT7",
        b"LPT8",
        b"LPT9",
    ] {
        if basename.eq_ignore_ascii_case(reserved) {
            return Err(EINVAL);
        }
    }
    Ok(())
}

#[derive(Clone, Copy)]
struct BitmapMap {
    runs: Runs,
    size: u64,
    initialized: u64,
}
fn mft_bitmap(v: &Volume, ctx: *mut c_void, scratch: &mut [u8]) -> Res<BitmapMap> {
    let rec = v.record(ctx, 0, scratch)?;
    let mut map = None;
    visit(rec, |a| {
        if a.kind == BITMAP && !a.named {
            if map.is_some() || a.resident || a.flags != 0 {
                return Err(EOPNOTSUPP);
            }
            let (runs, size, initialized) = a.nonresident(v.geometry, false)?;
            map = Some(BitmapMap {
                runs,
                size,
                initialized,
            });
        }
        Ok(())
    })?;
    map.ok_or(EOPNOTSUPP)
}
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct BitmapBlock {
    disk: u64,
    inner: usize,
    mask: u8,
}
fn bitmap_block(v: &Volume, b: &BitmapMap, number: u64) -> Res<BitmapBlock> {
    let byte = number / 8;
    if byte >= b.size || byte >= b.initialized {
        return Err(EOPNOTSUPP);
    }
    let start = byte & !4095;
    let end = start.checked_add(4096).ok_or(OVERFLOW)?;
    for r in b.runs.values.get(..b.runs.count).ok_or(EIO)? {
        if start >= r.logical && end <= r.logical.checked_add(r.bytes).ok_or(OVERFLOW)? {
            if r.disk == SPARSE {
                return Err(EUCLEAN);
            }
            let disk = r
                .disk
                .checked_add(start.checked_sub(r.logical).ok_or(EIO)?)
                .ok_or(OVERFLOW)?;
            if disk < 8192
                || disk % 4096 != 0
                || disk.checked_add(4096).ok_or(OVERFLOW)? > v.geometry.volume_bytes
            {
                return Err(EUCLEAN);
            }
            return Ok(BitmapBlock {
                disk,
                inner: byte.checked_sub(start).ok_or(EIO)? as usize,
                mask: 1u8 << (number % 8),
            });
        }
    }
    Err(EOPNOTSUPP)
}
#[derive(Clone, Copy)]
struct Placement {
    dirty: MftBlock,
    target: MftBlock,
    bitmap: BitmapBlock,
    parent: MftBlock,
}
impl Placement {
    fn plan(&self) -> [u64; CREATE_BLOCKS] {
        [
            self.dirty.disk,
            self.target.disk,
            self.bitmap.disk,
            self.parent.disk,
        ]
    }
}
fn placement(
    v: &Volume,
    j: &journal::Desc,
    b: &BitmapMap,
    parent: u64,
    number: u64,
) -> Res<Placement> {
    if parent < 16 || number < 24 || parent == number || number == j.number || parent == j.number {
        return Err(EOPNOTSUPP);
    }
    let dirty = mft_block(v, 3)?;
    let target = mft_block(v, number)?;
    let bitmap = bitmap_block(v, b, number)?;
    let p = mft_block(v, parent)?;
    let anchor = mft_block(v, j.number)?;
    let root = mft_block(v, 5)?;
    let values = [dirty.disk, target.disk, bitmap.disk, p.disk];
    let jend = j.base.checked_add(j.bytes).ok_or(OVERFLOW)?;
    for (i, disk) in values.iter().enumerate() {
        if *disk == anchor.disk
            || *disk == root.disk
            || (*disk < jend && disk.checked_add(4096).ok_or(OVERFLOW)? > j.base)
            || values.get(..i).ok_or(EIO)?.contains(disk)
        {
            return Err(EOPNOTSUPP);
        }
    }
    // Bitmap must not overlay any MFT data block.
    let bend = bitmap.disk.checked_add(4096).ok_or(OVERFLOW)?;
    for r in v.mft.values.get(..v.mft.count).ok_or(EIO)? {
        if bitmap.disk < r.disk.checked_add(r.bytes).ok_or(OVERFLOW)? && r.disk < bend {
            return Err(EUCLEAN);
        }
    }
    Ok(Placement {
        dirty,
        target,
        bitmap,
        parent: p,
    })
}

fn free_sequence(rec: &mut [u8]) -> Res<(u16, u16)> {
    if rec.iter().all(|x| *x == 0) {
        return Ok((1, 1));
    }
    fixup(rec)?;
    if u16_at(rec, 22)? & 1 != 0 {
        return Err(EUCLEAN);
    }
    let old = u16_at(rec, 16)?;
    let mut seq = old.wrapping_add(1);
    if seq == 0 || seq == 0xffff {
        seq = 1;
    }
    let marker = u16_at(rec, u16_at(rec, 4)? as usize)?;
    Ok((seq, marker))
}
fn select_free(
    v: &Volume,
    ctx: *mut c_void,
    j: &journal::Desc,
    b: &BitmapMap,
    parent: u64,
    retired: &[u8],
    scratch: &mut [u8],
) -> Res<(u64, u16, Placement)> {
    let mut cached_byte = u64::MAX;
    let mut bits = [0u8; 1];
    // Never consume the reserved initial extension records. No MFT growth.
    for number in 24..v.records {
        if *retired.get((number / 8) as usize).ok_or(EINVAL)? & (1u8 << (number % 8)) != 0 {
            continue;
        }
        if number / 8 != cached_byte {
            cached_byte = number / 8;
            if cached_byte >= b.initialized || cached_byte >= b.size {
                break;
            }
            b.runs.read(ctx, v.geometry, cached_byte, &mut bits)?;
        }
        if bits[0] & (1u8 << (number % 8)) != 0 {
            continue;
        }
        let p = match placement(v, j, b, parent, number) {
            Ok(p) => p,
            Err(EOPNOTSUPP) => continue,
            Err(e) => return Err(e),
        };
        disk_read(ctx, v.geometry.volume_bytes, p.target.disk, scratch)?;
        let rec = block_record(v, p.target, scratch)?;
        let (seq, _) = free_sequence(rec)?;
        return Ok((number, seq, p));
    }
    Err(ENOSPC)
}

fn parent_security(record: &[u8], seq: u16) -> Res<u32> {
    if u16_at(record, 22)? & 3 != 3
        || u16_at(record, 16)? != seq
        || seq == 0
        || u64_at(record, 32)? != 0
    {
        return Err(EUCLEAN);
    }
    let mut security = None;
    visit(record, |a| {
        if a.kind == ATTR_LIST || a.kind == REPARSE_POINT {
            return Err(EOPNOTSUPP);
        }
        if a.kind == 0x10 {
            if security.is_some() {
                return Err(EIO);
            }
            let b = a.value()?;
            if b.len() != 72 || u32_at(b, 32)? & (0x1 | 0x4 | 0x200 | 0x400 | 0x800 | 0x4000) != 0 {
                return Err(EOPNOTSUPP);
            }
            let sec = u32_at(b, 52)?;
            if sec == 0 {
                return Err(EOPNOTSUPP);
            }
            security = Some(sec);
        }
        if a.kind == 0x50 {
            return Err(EOPNOTSUPP);
        }
        Ok(())
    })?;
    security.ok_or(EOPNOTSUPP)
}
fn make_filename(
    out: &mut [u8],
    parent: u64,
    parent_seq: u16,
    name: &[u8],
    time: u64,
) -> Res<usize> {
    valid_name(name)?;
    if parent > REF_MASK || parent_seq == 0 {
        return Err(EINVAL);
    }
    let n = 66usize
        .checked_add(name.len().checked_mul(2).ok_or(OVERFLOW)?)
        .ok_or(OVERFLOW)?;
    let buf = out.get_mut(..n).ok_or(EIO)?;
    buf.fill(0);
    p64(buf, 0, parent | ((parent_seq as u64) << 48))?;
    for off in [8, 16, 24, 32] {
        p64(buf, off, time)?;
    }
    p32(buf, 56, 0x20)?;
    *buf.get_mut(64).ok_or(EIO)? = name.len() as u8;
    *buf.get_mut(65).ok_or(EIO)? = 1; // Win32 long name, no synthetic DOS alias.
    for (i, c) in name.iter().enumerate() {
        let at = 66usize
            .checked_add(i.checked_mul(2).ok_or(OVERFLOW)?)
            .ok_or(OVERFLOW)?;
        p16(buf, at, *c as u16)?;
    }
    Ok(n)
}
fn put_resident(
    record: &mut [u8],
    at: usize,
    kind: u32,
    instance: u16,
    indexed: u8,
    data: &[u8],
) -> Res<usize> {
    let len = align8(24usize.checked_add(data.len()).ok_or(OVERFLOW)?)?;
    let end = at.checked_add(len).ok_or(OVERFLOW)?;
    let attr = record.get_mut(at..end).ok_or(ENOSPC)?;
    attr.fill(0);
    p32(attr, 0, kind)?;
    p32(attr, 4, u32::try_from(len).map_err(|_| OVERFLOW)?)?;
    p16(attr, 14, instance)?;
    p32(attr, 16, u32::try_from(data.len()).map_err(|_| OVERFLOW)?)?;
    p16(attr, 20, 24)?;
    *attr.get_mut(22).ok_or(EIO)? = indexed;
    put(attr, 24, data)?;
    Ok(end)
}
fn new_file_record(
    record: &mut [u8],
    number: u64,
    seq: u16,
    marker: u16,
    security: u32,
    time: u64,
    key: &[u8],
) -> Res<()> {
    if number > u32::MAX as u64 || seq == 0 || record.len() < 1024 || record.len() % 512 != 0 {
        return Err(EOPNOTSUPP);
    }
    let rs = record.len();
    let count = (rs / 512).checked_add(1).ok_or(OVERFLOW)?;
    let first = align8(
        48usize
            .checked_add(count.checked_mul(2).ok_or(OVERFLOW)?)
            .ok_or(OVERFLOW)?,
    )?;
    record.fill(0);
    put(record, 0, b"FILE")?;
    p16(record, 4, 48)?;
    p16(record, 6, count as u16)?;
    p16(record, 16, seq)?;
    p16(record, 18, 1)?;
    p16(record, 20, first as u16)?;
    p16(record, 22, 1)?;
    p32(record, 28, rs as u32)?;
    p16(record, 40, 3)?;
    p32(record, 44, number as u32)?;
    p16(record, 48, marker)?;
    let mut si = [0u8; 72];
    for off in [0, 8, 16, 24] {
        p64(&mut si, off, time)?;
    }
    p32(&mut si, 32, 0x20)?;
    p32(&mut si, 52, security)?;
    let next = put_resident(record, first, 0x10, 0, 0, &si)?;
    let next = put_resident(record, next, FILE_NAME, 1, 1, key)?;
    let next = put_resident(record, next, DATA, 2, 0, &[])?;
    p32(record, next, END_ATTR)?;
    let used = next.checked_add(8).ok_or(OVERFLOW)?;
    if used > rs {
        return Err(ENOSPC);
    }
    p32(record, 24, used as u32)?;
    seal_usa(record)
}

// Native NTFS 3.1 empty directory: standard info, single FILE_NAME and
// resident, named $I30 root with just the terminal leaf index entry.
fn new_dir_record(
    v: &Volume,
    record: &mut [u8],
    spec: Spec<'_>,
    marker: u16,
    security: u32,
    key: &[u8],
) -> Res<()> {
    if v.geometry.cluster != 4096 {
        return Err(EOPNOTSUPP);
    }
    new_file_record(
        record,
        spec.number,
        spec.seq,
        marker,
        security,
        spec.time,
        key,
    )?;
    fixup(record)?;
    p16(record, 22, 3)?;
    let mut si = None;
    visit(record, |a| {
        if a.kind == 0x10 {
            si = Some(value_offset(record, a)?.0);
        }
        Ok(())
    })?;
    p32(
        record,
        si.ok_or(EIO)?.checked_add(32).ok_or(OVERFLOW)?,
        0x10000020,
    )?;
    let data = data_attr(record)?.ok_or(EIO)?;
    let at = (data.raw.as_ptr() as usize)
        .checked_sub(record.as_ptr() as usize)
        .ok_or(EIO)?;
    if u32_at(record, 24)? as usize
        != at
            .checked_add(data.raw.len())
            .and_then(|x| x.checked_add(8))
            .ok_or(OVERFLOW)?
    {
        return Err(EIO);
    }
    record.get_mut(at..).ok_or(EIO)?.fill(0);
    let end = at.checked_add(80).ok_or(OVERFLOW)?;
    let a = record.get_mut(at..end).ok_or(ENOSPC)?;
    p32(a, 0, INDEX_ROOT)?;
    p32(a, 4, 80)?;
    *a.get_mut(9).ok_or(EIO)? = 4;
    p16(a, 10, 24)?;
    p16(a, 14, 2)?;
    p32(a, 16, 48)?;
    p16(a, 20, 32)?;
    put(a, 24, b"$\x00I\x003\x000\x00")?;
    let root = a.get_mut(32..).ok_or(EIO)?;
    p32(root, 0, FILE_NAME)?;
    p32(root, 4, 1)?;
    p32(root, 8, 4096)?;
    *root.get_mut(12).ok_or(EIO)? = 1;
    p32(root, 16, 16)?;
    p32(root, 20, 32)?;
    p32(root, 24, 32)?;
    p16(root, 40, 16)?;
    p16(root, 44, 2)?;
    p32(record, end, END_ATTR)?;
    p32(
        record,
        24,
        u32::try_from(end.checked_add(8).ok_or(OVERFLOW)?).map_err(|_| OVERFLOW)?,
    )?;
    seal_usa(record)
}

fn cmp_raw(table: &[u8], left: &[u8], right: &[u8]) -> Res<core::cmp::Ordering> {
    if left.len() % 2 != 0 || right.len() % 2 != 0 {
        return Err(EIO);
    }
    for (l, r) in left.chunks_exact(2).zip(right.chunks_exact(2)) {
        let a = upcase(table, u16_at(l, 0)?)?;
        let b = upcase(table, u16_at(r, 0)?)?;
        let c = a.cmp(&b);
        if c != core::cmp::Ordering::Equal {
            return Ok(c);
        }
    }
    Ok(left.len().cmp(&right.len()))
}

// Resident attribute resize with checked movements of the record tail.
// Value and attribute lengths change together; USA are sealed afterward.
fn replace_resident(record: &mut [u8], attr_at: usize, old_len: usize, value: &[u8]) -> Res<()> {
    let used = u32_at(record, 24)? as usize;
    let allocated = u32_at(record, 28)? as usize;
    let old_end = attr_at.checked_add(old_len).ok_or(OVERFLOW)?;
    let old = bytes(record, attr_at, old_len)?;
    if *old.get(8).ok_or(EIO)? != 0
        || used > allocated
        || allocated > record.len()
        || old_end > used
    {
        return Err(EUCLEAN);
    }
    let vo = u16_at(old, 20)? as usize;
    if vo < 24 || vo > old_len {
        return Err(EIO);
    }
    let new_len = align8(vo.checked_add(value.len()).ok_or(OVERFLOW)?)?;
    let new_end = attr_at.checked_add(new_len).ok_or(OVERFLOW)?;
    let new_used = used
        .checked_sub(old_len)
        .and_then(|x| x.checked_add(new_len))
        .ok_or(OVERFLOW)?;
    if new_used > allocated {
        return Err(ENOSPC);
    }
    let tail = used.checked_sub(old_end).ok_or(EIO)?;
    if new_end >= old_end {
        for i in (0..tail).rev() {
            let src = old_end.checked_add(i).ok_or(OVERFLOW)?;
            let dst = new_end.checked_add(i).ok_or(OVERFLOW)?;
            let b = *record.get(src).ok_or(EIO)?;
            *record.get_mut(dst).ok_or(EIO)? = b;
        }
    } else {
        for i in 0..tail {
            let src = old_end.checked_add(i).ok_or(OVERFLOW)?;
            let dst = new_end.checked_add(i).ok_or(OVERFLOW)?;
            let b = *record.get(src).ok_or(EIO)?;
            *record.get_mut(dst).ok_or(EIO)? = b;
        }
        record.get_mut(new_used..used).ok_or(EIO)?.fill(0);
    }
    let new = record.get_mut(attr_at..new_end).ok_or(EIO)?;
    p32(new, 4, u32::try_from(new_len).map_err(|_| OVERFLOW)?)?;
    p32(new, 16, u32::try_from(value.len()).map_err(|_| OVERFLOW)?)?;
    new.get_mut(vo..).ok_or(EIO)?.fill(0);
    put(new, vo, value)?;
    p32(record, 24, u32::try_from(new_used).map_err(|_| OVERFLOW)?)?;
    Ok(())
}

fn append_leaf_entry(
    v: &Volume,
    record: &mut [u8],
    parent: u64,
    parent_seq: u16,
    table: &[u8],
    number: u64,
    seq: u16,
    key: &[u8],
    scratch: &mut [u8],
) -> Res<()> {
    let mut attr_pos = None;
    visit(record, |a| {
        if matches!(a.kind, INDEX_ROOT | INDEX_ALLOCATION | BITMAP) && a.is_i30()? {
            if a.kind != INDEX_ROOT || attr_pos.is_some() || !a.resident || a.flags != 0 {
                return Err(EOPNOTSUPP);
            }
            let pos = (a.raw.as_ptr() as usize)
                .checked_sub(record.as_ptr() as usize)
                .ok_or(EIO)?;
            attr_pos = Some((pos, a.raw.len(), value_offset(record, a)?));
        }
        Ok(())
    })?;
    let (attr_at, old_len, (value_at, value_len)) = attr_pos.ok_or(EOPNOTSUPP)?;
    let root = bytes(record, value_at, value_len)?;
    if u32_at(root, 0)? != FILE_NAME
        || u32_at(root, 4)? != 1
        || u32_at(root, 8)? as u64 != v.geometry.cluster
        || root.get(28) != Some(&0)
    {
        return Err(EOPNOTSUPP);
    }
    let h = root.get(16..).ok_or(EIO)?;
    let first = u32_at(h, 0)? as usize;
    let used = u32_at(h, 4)? as usize;
    let allocated = u32_at(h, 8)? as usize;
    if first != 16 || used != allocated || used != h.len() {
        return Err(EOPNOTSUPP);
    }
    let new_name = key.get(66..).ok_or(EIO)?;
    let mut at = first;
    let mut insert = None;
    let mut previous: Option<&[u8]> = None;
    loop {
        let r = u64_at(h, at)?;
        let len = u16_at(h, at.checked_add(8).ok_or(OVERFLOW)?)? as usize;
        let kl = u16_at(h, at.checked_add(10).ok_or(OVERFLOW)?)? as usize;
        let flags = u16_at(h, at.checked_add(12).ok_or(OVERFLOW)?)?;
        if len < 16 || len % 8 != 0 {
            return Err(EIO);
        }
        let entry = bytes(h, at, len)?;
        if flags == 2 {
            if kl != 0 || at.checked_add(len).ok_or(OVERFLOW)? != used {
                return Err(EIO);
            }
            if insert.is_none() {
                insert = Some(at);
            }
            break;
        }
        if flags != 0 || r & REF_MASK < 16 || r >> 48 == 0 {
            return Err(EOPNOTSUPP);
        }
        let k = bytes(entry, 16, kl)?;
        let parent_ref = u64_at(k, 0)?;
        if parent_ref != parent | ((parent_seq as u64) << 48) {
            return Err(EUCLEAN);
        }
        let n = *k.get(64).ok_or(EIO)? as usize;
        let ns = *k.get(65).ok_or(EIO)?;
        if n == 0 || ns > 3 || 66usize.checked_add(n * 2).ok_or(OVERFLOW)? != kl {
            return Err(EIO);
        }
        let name = bytes(k, 66, n * 2)?;
        if let Some(old) = previous {
            if cmp_raw(table, old, name)? != core::cmp::Ordering::Less {
                return Err(EOPNOTSUPP);
            }
        }
        previous = Some(name);
        match cmp_raw(table, name, new_name)? {
            core::cmp::Ordering::Equal => return Err(EEXIST),
            core::cmp::Ordering::Greater if insert.is_none() => insert = Some(at),
            _ => {}
        }
        at = at.checked_add(len).ok_or(OVERFLOW)?;
    }
    let entry_len = align8(16usize.checked_add(key.len()).ok_or(OVERFLOW)?)?;
    let insertion = 16usize.checked_add(insert.ok_or(EIO)?).ok_or(OVERFLOW)?;
    let new_len = value_len.checked_add(entry_len).ok_or(OVERFLOW)?;
    let out = scratch.get_mut(..new_len).ok_or(ENOSPC)?;
    out.fill(0);
    put(out, 0, root.get(..insertion).ok_or(EIO)?)?;
    let entry = out
        .get_mut(insertion..insertion.checked_add(entry_len).ok_or(OVERFLOW)?)
        .ok_or(EIO)?;
    p64(entry, 0, number | ((seq as u64) << 48))?;
    p16(entry, 8, entry_len as u16)?;
    p16(entry, 10, key.len() as u16)?;
    put(entry, 16, key)?;
    put(
        out,
        insertion.checked_add(entry_len).ok_or(OVERFLOW)?,
        root.get(insertion..).ok_or(EIO)?,
    )?;
    p32(
        out,
        20,
        u32::try_from(used.checked_add(entry_len).ok_or(OVERFLOW)?).map_err(|_| OVERFLOW)?,
    )?;
    p32(
        out,
        24,
        u32::try_from(allocated.checked_add(entry_len).ok_or(OVERFLOW)?).map_err(|_| OVERFLOW)?,
    )?;
    replace_resident(record, attr_at, old_len, out)
}

#[derive(Clone, Copy)]
struct Spec<'a> {
    parent: u64,
    parent_seq: u16,
    number: u64,
    seq: u16,
    name: &'a [u8],
    time: u64,
}
fn mutate_create(
    v: &Volume,
    table: &[u8],
    p: Placement,
    spec: Spec<'_>,
    directory: bool,
    blocks: &mut [u8],
    scratch: &mut [u8],
) -> Res<()> {
    if blocks.len() != CREATE_BYTES
        || scratch.len() != MAX_RECORD
        || spec.seq == 0
        || spec.parent_seq == 0
    {
        return Err(EINVAL);
    }
    valid_name(spec.name)?;
    let (dirty, rest) = blocks.split_at_mut(4096);
    let (target, rest) = rest.split_at_mut(4096);
    let (bitmap, parent) = rest.split_at_mut(4096);
    let parent_record = block_record(v, p.parent, parent)?;
    fixup(parent_record)?;
    let security = parent_security(parent_record, spec.parent_seq)?;
    let mut key = [0u8; MAX_FN];
    let key_len = make_filename(&mut key, spec.parent, spec.parent_seq, spec.name, spec.time)?;
    if directory {
        p32(&mut key, 56, 0x10000020)?;
    }
    let key = key.get(..key_len).ok_or(EIO)?;
    let target_record = block_record(v, p.target, target)?;
    let (seq, marker) = free_sequence(target_record)?;
    if seq != spec.seq {
        return Err(EUCLEAN);
    }
    if directory {
        new_dir_record(v, target_record, spec, marker, security, key)?;
    } else {
        new_file_record(
            target_record,
            spec.number,
            spec.seq,
            marker,
            security,
            spec.time,
            key,
        )?;
    }
    let b = bitmap.get_mut(p.bitmap.inner).ok_or(EIO)?;
    if *b & p.bitmap.mask != 0 {
        return Err(EUCLEAN);
    }
    *b |= p.bitmap.mask;
    append_leaf_entry(
        v,
        parent_record,
        spec.parent,
        spec.parent_seq,
        table,
        spec.number,
        spec.seq,
        key,
        scratch,
    )?;
    seal_usa(parent_record)?;
    set_dirty_record(v, p.dirty, dirty)
}

pub(crate) fn prepare(
    v: &Volume,
    ctx: *mut c_void,
    j: &journal::Desc,
    table: &[u8],
    parent: u64,
    parent_seq: u16,
    name: &[u8],
    time: u64,
    retired: &[u8],
    directory: bool,
    blocks: &mut [u8],
    scratch: &mut [u8],
) -> Res<(u64, u16, [u64; CREATE_BLOCKS])> {
    if blocks.len() != CREATE_BYTES || scratch.len() != MAX_RECORD {
        return Err(EINVAL);
    }
    valid_name(name)?;
    let p = mft_block(v, parent)?;
    if p.disk == mft_block(v, j.number)?.disk
        || p.disk == mft_block(v, 3)?.disk
        || p.disk == mft_block(v, 5)?.disk
    {
        return Err(EOPNOTSUPP);
    }
    let bitmap = mft_bitmap(v, ctx, scratch)?;
    let (number, seq, p) = select_free(v, ctx, j, &bitmap, parent, retired, scratch)?;
    let plan = p.plan();
    for (disk, b) in plan.iter().zip(blocks.chunks_exact_mut(4096)) {
        disk_read(ctx, v.geometry.volume_bytes, *disk, b)?;
    }
    mutate_create(
        v,
        table,
        p,
        Spec {
            parent,
            parent_seq,
            number,
            seq,
            name,
            time,
        },
        directory,
        blocks,
        scratch,
    )?;
    Ok((number, seq, plan))
}

// Derive exact create operation from stored new FILE record. Journal CRC
// alone is not enough: reconstruct all four new blocks from validated old
// blocks, and compare them byte-for-byte before allowing recovery.
fn derive(
    v: &Volume,
    p: Placement,
    header: journal::Header,
    new: &[u8],
    scratch: &mut [u8],
    name: &mut [u8; MAX_NAME],
) -> Res<(usize, u64)> {
    let target = new.get(4096..8192).ok_or(EIO)?;
    if scratch.len() != 4096 {
        return Err(EINVAL);
    }
    scratch.copy_from_slice(target);
    let rec = block_record(v, p.target, scratch)?;
    fixup(rec)?;
    if info(rec)?.sequence != header.target_sequence
        || info(rec)?.directory != matches!(header.kind, journal::KIND_MKDIR | journal::KIND_INDEX_MKDIR) as u8
        || info(rec)?.size != 0
    {
        return Err(EUCLEAN);
    }
    let mut out = None;
    let mut time = None;
    visit(rec, |a| {
        if a.kind == 0x10 {
            if time.is_some() {
                return Err(EUCLEAN);
            }
            let si = a.value()?;
            if si.len() != 72 {
                return Err(EUCLEAN);
            }
            time = Some(u64_at(si, 0)?);
        } else if a.kind == FILE_NAME {
            if out.is_some() {
                return Err(EUCLEAN);
            }
            let b = a.value()?;
            if u64_at(b, 0)? != header.offset | (header.length << 48) || b.get(65) != Some(&1) {
                return Err(EUCLEAN);
            }
            let n = *b.get(64).ok_or(EIO)? as usize;
            if n == 0 || n > MAX_NAME {
                return Err(EUCLEAN);
            }
            let raw = bytes(b, 66, n * 2)?;
            for (dst, word) in name.iter_mut().zip(raw.chunks_exact(2)) {
                let u = u16_at(word, 0)?;
                if u > 127 {
                    return Err(EUCLEAN);
                }
                *dst = u as u8;
            }
            out = Some(n);
        }
        Ok(())
    })?;
    let n = out.ok_or(EUCLEAN)?;
    valid_name(name.get(..n).ok_or(EIO)?)?;
    Ok((n, time.ok_or(EUCLEAN)?))
}

#[cfg(not(test))]
pub(crate) fn recover_create(
    v: &Volume,
    ctx: *mut c_void,
    table: &[u8],
    j: &journal::Journal,
    io: &mut KernelJournalIo,
    work: &mut [u8],
    scratch: &mut [u8],
    current: &mut [u8],
) -> Res<[u64; CREATE_BLOCKS]> {
    use journal::Io;
    let h = j.header;
    let bitmap = mft_bitmap(v, ctx, scratch)?;
    let p = placement(v, &j.desc, &bitmap, h.offset, h.target_number)?;
    let plan = p.plan();
    j.compare_plan(&plan)?;
    let area = work.get_mut(..2 * CREATE_BYTES).ok_or(EINVAL)?;
    let (old, new) = area.split_at_mut(CREATE_BYTES);
    for i in 0..CREATE_BLOCKS {
        let start = i.checked_mul(4096).ok_or(OVERFLOW)?;
        let end = start.checked_add(4096).ok_or(OVERFLOW)?;
        let a = old.get_mut(start..end).ok_or(EIO)?;
        let b = new.get_mut(start..end).ok_or(EIO)?;
        j.read_old(io, i, a)?;
        j.read_new(io, i, b)?;
        io.read(*plan.get(i).ok_or(EIO)?, current)?;
        for k in 0..4096 {
            let c = current.get(k).ok_or(EIO)?;
            if c != a.get(k).ok_or(EIO)? && c != b.get(k).ok_or(EIO)? {
                return Err(EUCLEAN);
            }
        }
    }
    let mut name = [0u8; MAX_NAME];
    let (len, time) = derive(v, p, h, new, scratch, &mut name)?;
    mutate_create(
        v,
        table,
        p,
        Spec {
            parent: h.offset,
            parent_seq: h.length as u16,
            number: h.target_number,
            seq: h.target_sequence,
            name: name.get(..len).ok_or(EIO)?,
            time,
        },
        h.kind == journal::KIND_MKDIR,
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
pub(crate) unsafe extern "C" fn rntfs_create_prepare(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *const c_void,
    table: *const u8,
    parent: u64,
    parent_seq: u16,
    name: *const u8,
    len: usize,
    time: u64,
    retired: *const u8,
    directory: u8,
    blocks: *mut u8,
    scratch: *mut u8,
    number: *mut u64,
    seq: *mut u16,
    plan: *mut u64,
) -> i32 {
    if ctx.is_null()
        || table.is_null()
        || retired.is_null()
        || name.is_null()
        || blocks.is_null()
        || scratch.is_null()
        || number.is_null()
        || seq.is_null()
        || plan.is_null()
        || len == 0
        || len > MAX_NAME
        || directory > 1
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
    let t = unsafe { slice::from_raw_parts(table, UPCASE_BYTES) };
    let n = unsafe { slice::from_raw_parts(name, len) };
    let b = unsafe { slice::from_raw_parts_mut(blocks, CREATE_BYTES) };
    let s = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let p = unsafe { slice::from_raw_parts_mut(plan, CREATE_BLOCKS) };
    let retired = unsafe { slice::from_raw_parts(retired, RETIRED_BYTES) };
    match prepare(
        v,
        ctx,
        &j.desc,
        t,
        parent,
        parent_seq,
        n,
        time,
        retired,
        directory != 0,
        b,
        s,
    ) {
        Ok((record, sequence, result)) => {
            unsafe {
                number.write(record);
                seq.write(sequence);
            }
            p.copy_from_slice(&result);
            0
        }
        Err(e) => e,
    }
}
#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_create_commit(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *mut c_void,
    parent: u64,
    parent_seq: u16,
    number: u64,
    seq: u16,
    directory: u8,
    new_blocks: *const u8,
    caller_plan: *const u64,
    scratch: *mut u8,
) -> i32 {
    if ctx.is_null()
        || new_blocks.is_null()
        || caller_plan.is_null()
        || scratch.is_null()
        || directory > 1
    {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let Some(j) = (unsafe { storage.cast::<journal::Journal>().as_mut() }) else {
        return EINVAL;
    };
    let s =
        unsafe { slice::from_raw_parts_mut(scratch, rntfs_metadata_workspace_size(CREATE_BLOCKS)) };
    let bitmap = match mft_bitmap(
        v,
        ctx,
        match s.get_mut(..MAX_RECORD) {
            Some(x) => x,
            None => return EINVAL,
        },
    ) {
        Ok(x) => x,
        Err(e) => return e,
    };
    let p = match placement(v, &j.desc, &bitmap, parent, number) {
        Ok(x) => x.plan(),
        Err(e) => return e,
    };
    let caller = unsafe { slice::from_raw_parts(caller_plan, CREATE_BLOCKS) };
    if p != caller {
        return EUCLEAN;
    }
    let b = unsafe { slice::from_raw_parts(new_blocks, CREATE_BYTES) };
    let mut io = KernelJournalIo {
        ctx,
        limit: v.geometry.volume_bytes,
    };
    let result = if directory == 1 {
        j.transact_namespace(
            &mut io,
            journal::KIND_MKDIR,
            number,
            seq,
            parent,
            parent_seq,
            0,
            0,
            0,
            &p,
            b,
            s,
        )
    } else {
        j.transact_create(&mut io, number, seq, parent, parent_seq, &p, b, s)
    };
    match result {
        Ok(()) => 0,
        Err(e) => e,
    }
}

// Bounded resident resize/extend. Only existing singly-linked plain
// resident data in a resident leaf parent; duplicated FILE_NAME size/time
// fields in the record and exact I30 key are changed together.
pub(crate) const RESIZE_BLOCKS: usize = 3;
pub(crate) const RESIZE_BYTES: usize = 3 * 4096;
pub(crate) const MAX_RESIDENT_SIZE: u64 = 512;

#[derive(Clone, Copy)]
struct ResizePlacement {
    dirty: MftBlock,
    target: MftBlock,
    parent: MftBlock,
}
impl ResizePlacement {
    fn plan(&self) -> [u64; RESIZE_BLOCKS] {
        [self.dirty.disk, self.target.disk, self.parent.disk]
    }
}
fn resize_placement(
    v: &Volume,
    j: &journal::Desc,
    parent: u64,
    number: u64,
) -> Res<ResizePlacement> {
    let [dirty, target] = resident_blocks(v, j, number)?;
    let p = mft_block(v, parent)?;
    let anchor = mft_block(v, j.number)?;
    let root = mft_block(v, 5)?;
    if parent < 16
        || parent == number
        || parent == j.number
        || p.disk == dirty.disk
        || p.disk == target.disk
        || p.disk == anchor.disk
        || p.disk == root.disk
    {
        return Err(EOPNOTSUPP);
    }
    Ok(ResizePlacement {
        dirty,
        target,
        parent: p,
    })
}

#[derive(Clone, Copy)]
struct Identity {
    parent: u64,
    parent_seq: u16,
    key_at: usize,
    key_len: usize,
    si_at: usize,
}
fn identity(record: &[u8], seq: u16) -> Res<Identity> {
    identity_common(record, seq, false, false)
}
fn identity_common(
    record: &[u8],
    seq: u16,
    directory: bool,
    plain_nonresident: bool,
) -> Res<Identity> {
    if u16_at(record, 18)? != 1 {
        return Err(EOPNOTSUPP);
    }
    if directory {
        parent_security(record, seq)?;
        if u16_at(record, 22)? != 3 {
            return Err(EOPNOTSUPP);
        }
    } else if plain_nonresident {
        if u16_at(record, 22)? != 1
            || u16_at(record, 16)? != seq
            || seq == 0
            || u64_at(record, 32)? != 0
        {
            return Err(EUCLEAN);
        }
        let a = data_attr(record)?.ok_or(EOPNOTSUPP)?;
        if a.flags != 0 {
            return Err(EOPNOTSUPP);
        }
    } else {
        resident_value(record, seq)?;
    }
    let mut key = None;
    let mut si = None;
    let mut root = false;
    let mut security = false;
    let (mut ea_info,mut ea)=(None,None);
    visit(record, |a| {
        if a.kind == FILE_NAME {
            if key.is_some() || a.named || !a.resident || a.flags != 0 {
                return Err(EOPNOTSUPP);
            }
            let b = a.value()?;
            let n = *b.get(64).ok_or(EIO)? as usize;
            if n == 0
                || n > MAX_NAME
                || b.len() != 66usize.checked_add(n * 2).ok_or(OVERFLOW)?
                || !matches!(*b.get(65).ok_or(EIO)?, 0 | 1)
            {
                return Err(EOPNOTSUPP);
            }
            let mut name = [0u8; MAX_NAME];
            for (dst, word) in name.iter_mut().zip(bytes(b, 66, n * 2)?.chunks_exact(2)) {
                let u = u16_at(word, 0)?;
                if u > 127 {
                    return Err(EOPNOTSUPP);
                }
                *dst = u as u8;
            }
            valid_name(name.get(..n).ok_or(EIO)?)?;
            if (u32_at(b, 56)? & 0x10000000 != 0) != directory {
                return Err(EUCLEAN);
            }
            let ref_ = u64_at(b, 0)?;
            let (at, len) = value_offset(record, a)?;
            key = Some((ref_ & REF_MASK, (ref_ >> 48) as u16, at, len));
        } else if a.kind == 0x10 {
            if si.is_some()
                || (a.value()?.len() != 72
                    && !(plain_nonresident && !directory && a.value()?.len() == 48))
            {
                return Err(EOPNOTSUPP);
            }
            if a.named
                || !a.resident
                || a.flags != 0
                || u32_at(a.value()?, 32)? & (0x1 | 0x4 | 0x200 | 0x400 | 0x800 | 0x4000) != 0
            {
                return Err(EOPNOTSUPP);
            }
            si = Some(value_offset(record, a)?.0);
        } else if directory && plain_nonresident && matches!(a.kind,0xd0|0xe0) {
            // Native ntfs3 directories carry a strict resident POSIX
            // EA pair. Rename preserves it exactly, never modifies it.
            if a.named||!a.resident||a.flags!=0{return Err(EOPNOTSUPP);}
            let slot=if a.kind==0xd0{&mut ea_info}else{&mut ea};
            if slot.is_some(){return Err(EUCLEAN);}
            *slot=Some(value_offset(record,a)?);
        } else if directory {
            if a.kind != INDEX_ROOT || !a.is_i30()? || !a.resident || a.flags != 0 || root {
                return Err(EOPNOTSUPP);
            }
            root = true;
        } else if a.kind == 0x50 && plain_nonresident {
            // Legacy native ntfs-3g file's in-record security descriptor.
            // Rename preserves its exact bytes and never interprets it.
            if security || a.named || !a.resident || a.flags != 0 {
                return Err(EOPNOTSUPP);
            }
            security = true;
        } else if a.kind != DATA || a.named || (!plain_nonresident && !a.resident) || a.flags != 0 {
            return Err(EOPNOTSUPP);
        }
        Ok(())
    })?;
    match (ea_info,ea){
        (None,None)=>{},
        (Some((i,ni)),Some((a,na)))=>posix_ea::validate_native_posix_ea(bytes(record,i,ni)?,bytes(record,a,na)?,true)?,
        _=>return Err(EOPNOTSUPP),
    }
    let (parent, parent_seq, key_at, key_len) = key.ok_or(EOPNOTSUPP)?;
    if parent < 16 || parent_seq == 0 || (directory && !root) {
        return Err(EOPNOTSUPP);
    }
    Ok(Identity {
        parent,
        parent_seq,
        key_at,
        key_len,
        si_at: si.ok_or(EOPNOTSUPP)?,
    })
}

fn empty_directory_identity(v: &Volume, record: &[u8], seq: u16) -> Res<Identity> {
    let id = identity_common(record, seq, true, false)?;
    if v.geometry.cluster != 4096 {
        return Err(EOPNOTSUPP);
    }
    let mut empty = false;
    visit(record, |a| {
        if a.kind != INDEX_ROOT {
            return Ok(());
        }
        let root = a.value()?;
        if u32_at(root, 0)? != FILE_NAME
            || u32_at(root, 4)? != 1
            || u32_at(root, 8)? != 4096
            || root.get(12) != Some(&1)
            || root.get(28) != Some(&0)
        {
            return Err(EOPNOTSUPP);
        }
        if u32_at(root, 16)? != 16
            || u32_at(root, 20)? as usize != root.len().checked_sub(16).ok_or(EIO)?
            || u32_at(root, 20)? != u32_at(root, 24)?
        {
            return Err(EUCLEAN);
        }
        // Only a terminal leaf entry. Do not treat a malformed terminal or
        // allocated multi-level index as empty. A larger valid leaf refuses.
        if root.len() != 48 {
            return Err(-39);
        }
        if u16_at(root, 40)? != 16 || u16_at(root, 42)? != 0 || u16_at(root, 44)? != 2 {
            return Err(EUCLEAN);
        }
        empty = true;
        Ok(())
    })?;
    if !empty {
        return Err(EOPNOTSUPP);
    }
    Ok(id)
}

fn rename_identity(
    v: &Volume,
    record: &[u8],
    number: u64,
    seq: u16,
    table: &[u8],
) -> Res<Identity> {
    let directory = u16_at(record, 22)? & 2 != 0;
    let id = identity_common(record, seq, directory, true)?;
    if !directory {
        let a = data_attr(record)?.ok_or(EOPNOTSUPP)?;
        if !a.resident {
            let _ = a.nonresident(v.geometry, false)?;
        }
        return Ok(id);
    }
    // Plain resident leaf only. The child index stays byte-identical;
    // verify its entire local ordering, flags and child parent references.
    let mut found = false;
    visit(record, |a| {
        if a.kind != INDEX_ROOT {
            return Ok(());
        }
        let root = a.value()?;
        if u32_at(root, 0)? != FILE_NAME
            || u32_at(root, 4)? != 1
            || u32_at(root, 8)? as u64 != v.geometry.cluster
            || root.get(28) != Some(&0)
        {
            return Err(EOPNOTSUPP);
        }
        let h = root.get(16..).ok_or(EIO)?;
        let mut pos = u32_at(h, 0)? as usize;
        let used = u32_at(h, 4)? as usize;
        if pos != 16 || used != u32_at(h, 8)? as usize || used != h.len() {
            return Err(EUCLEAN);
        }
        let mut previous: Option<&[u8]> = None;
        loop {
            let r = u64_at(h, pos)?;
            let len = u16_at(h, pos.checked_add(8).ok_or(OVERFLOW)?)? as usize;
            let kl = u16_at(h, pos.checked_add(10).ok_or(OVERFLOW)?)? as usize;
            let flags = u16_at(h, pos.checked_add(12).ok_or(OVERFLOW)?)?;
            if len < 16 || len % 8 != 0 {
                return Err(EIO);
            }
            let e = bytes(h, pos, len)?;
            if flags == 2 {
                if kl != 0 || pos.checked_add(len).ok_or(OVERFLOW)? != used {
                    return Err(EIO);
                }
                break;
            }
            if flags != 0 || r & REF_MASK < 16 || r >> 48 == 0 || r & REF_MASK >= v.records {
                return Err(EUCLEAN);
            }
            let k = bytes(e, 16, kl)?;
            if u64_at(k, 0)? != number | ((seq as u64) << 48) {
                return Err(EUCLEAN);
            }
            let n = *k.get(64).ok_or(EIO)? as usize;
            if n == 0
                || *k.get(65).ok_or(EIO)? > 3
                || 66usize.checked_add(n * 2).ok_or(OVERFLOW)? != kl
            {
                return Err(EIO);
            }
            let name = bytes(k, 66, n * 2)?;
            if let Some(old) = previous {
                if cmp_raw(table, old, name)? != core::cmp::Ordering::Less {
                    return Err(EOPNOTSUPP);
                }
            }
            previous = Some(name);
            pos = pos.checked_add(len).ok_or(OVERFLOW)?;
        }
        found = true;
        Ok(())
    })?;
    if !found {
        return Err(EOPNOTSUPP);
    }
    Ok(id)
}
fn replace_leaf_key(
    v: &Volume,
    record: &mut [u8],
    parent: u64,
    pseq: u16,
    number: u64,
    seq: u16,
    old: &[u8],
    new: &[u8],
) -> Res<()> {
    if old.len() != new.len() {
        return Err(EINVAL);
    }
    parent_security(record, pseq)?;
    let mut root_at = None;
    visit(record, |a| {
        if matches!(a.kind, INDEX_ROOT | INDEX_ALLOCATION | BITMAP) && a.is_i30()? {
            if a.kind != INDEX_ROOT || root_at.is_some() || !a.resident || a.flags != 0 {
                return Err(EOPNOTSUPP);
            }
            root_at = Some(value_offset(record, a)?);
        }
        Ok(())
    })?;
    let (at, len) = root_at.ok_or(EOPNOTSUPP)?;
    let root = bytes(record, at, len)?;
    if u32_at(root, 0)? != FILE_NAME
        || u32_at(root, 4)? != 1
        || u32_at(root, 8)? as u64 != v.geometry.cluster
        || root.get(28) != Some(&0)
    {
        return Err(EOPNOTSUPP);
    }
    let h = root.get(16..).ok_or(EIO)?;
    let mut pos = u32_at(h, 0)? as usize;
    let used = u32_at(h, 4)? as usize;
    if pos != 16 || used != u32_at(h, 8)? as usize || used != h.len() {
        return Err(EUCLEAN);
    }
    let mut found = None;
    loop {
        let r = u64_at(h, pos)?;
        let len = u16_at(h, pos.checked_add(8).ok_or(OVERFLOW)?)? as usize;
        let kl = u16_at(h, pos.checked_add(10).ok_or(OVERFLOW)?)? as usize;
        let flags = u16_at(h, pos.checked_add(12).ok_or(OVERFLOW)?)?;
        if len < 16 || len % 8 != 0 {
            return Err(EIO);
        }
        let e = bytes(h, pos, len)?;
        if flags == 2 {
            if kl != 0 || pos.checked_add(len).ok_or(OVERFLOW)? != used {
                return Err(EIO);
            }
            break;
        }
        if flags != 0 {
            return Err(EOPNOTSUPP);
        }
        let k = bytes(e, 16, kl)?;
        if u64_at(k, 0)? != parent | ((pseq as u64) << 48) {
            return Err(EUCLEAN);
        }
        if r == number | ((seq as u64) << 48) {
            if found.is_some() || k != old {
                return Err(EOPNOTSUPP);
            }
            found = Some(
                at.checked_add(16)
                    .and_then(|x| x.checked_add(pos))
                    .and_then(|x| x.checked_add(16))
                    .ok_or(OVERFLOW)?,
            );
        }
        pos = pos.checked_add(len).ok_or(OVERFLOW)?;
    }
    put(record, found.ok_or(EUCLEAN)?, new)
}
#[derive(Clone, Copy)]
struct ResizeSpec<'a> {
    number: u64,
    seq: u16,
    parent: u64,
    parent_seq: u16,
    new_size: u64,
    off: u64,
    input: &'a [u8],
    time: u64,
}
fn mutate_resize(
    v: &Volume,
    p: ResizePlacement,
    spec: ResizeSpec<'_>,
    blocks: &mut [u8],
    scratch: &mut [u8],
) -> Res<()> {
    if blocks.len() != RESIZE_BYTES
        || scratch.len() != MAX_RECORD
        || spec.new_size > MAX_RESIDENT_SIZE
    {
        return Err(EOPNOTSUPP);
    }
    let (dirty, rest) = blocks.split_at_mut(4096);
    let (target, parent) = rest.split_at_mut(4096);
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
    let new_size = usize::try_from(spec.new_size).map_err(|_| OVERFLOW)?;
    let payload = scratch.get_mut(..new_size).ok_or(EIO)?;
    payload.fill(0);
    let preserve = old_size.min(new_size);
    put(payload, 0, bytes(record, old_at, preserve)?)?;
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
    let new_key = new_key.get(..id.key_len).ok_or(EIO)?;
    put(record, id.key_at, new_key)?;
    p64(record, id.si_at.checked_add(8).ok_or(OVERFLOW)?, spec.time)?;
    p64(record, id.si_at.checked_add(16).ok_or(OVERFLOW)?, spec.time)?;
    let a = data_attr(record)?.ok_or(EIO)?;
    let attr = (a.raw.as_ptr() as usize)
        .checked_sub(record.as_ptr() as usize)
        .ok_or(EIO)?;
    let attr_len = a.raw.len();
    replace_resident(record, attr, attr_len, payload)?;
    seal_usa(record)?;
    let parent_record = block_record(v, p.parent, parent)?;
    fixup(parent_record)?;
    replace_leaf_key(
        v,
        parent_record,
        spec.parent,
        spec.parent_seq,
        spec.number,
        spec.seq,
        old_key.get(..id.key_len).ok_or(EIO)?,
        new_key,
    )?;
    seal_usa(parent_record)?;
    set_dirty_record(v, p.dirty, dirty)
}
pub(crate) fn prepare_resize(
    v: &Volume,
    ctx: *mut c_void,
    j: &journal::Desc,
    number: u64,
    seq: u16,
    new_size: u64,
    off: u64,
    input: &[u8],
    time: u64,
    blocks: &mut [u8],
    scratch: &mut [u8],
) -> Res<(u64, u16, [u64; RESIZE_BLOCKS])> {
    if blocks.len() != RESIZE_BYTES || scratch.len() != MAX_RECORD {
        return Err(EINVAL);
    }
    let rec = v.record(ctx, number, scratch)?;
    let id = identity(rec, seq)?;
    let p = resize_placement(v, j, id.parent, number)?;
    let plan = p.plan();
    for (disk, b) in plan.iter().zip(blocks.chunks_exact_mut(4096)) {
        disk_read(ctx, v.geometry.volume_bytes, *disk, b)?;
    }
    mutate_resize(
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
        scratch,
    )?;
    Ok((id.parent, id.parent_seq, plan))
}

#[cfg(not(test))]
pub(crate) fn recover_resize(
    v: &Volume,
    j: &journal::Journal,
    io: &mut KernelJournalIo,
    work: &mut [u8],
    scratch: &mut [u8],
    current: &mut [u8],
) -> Res<[u64; RESIZE_BLOCKS]> {
    use journal::Io;
    let h = j.header;
    let p = resize_placement(v, &j.desc, h.offset, h.target_number)?;
    let plan = p.plan();
    j.compare_plan(&plan)?;
    let area = work.get_mut(..2 * RESIZE_BYTES).ok_or(EINVAL)?;
    let (old, new) = area.split_at_mut(RESIZE_BYTES);
    for i in 0..RESIZE_BLOCKS {
        let at = i.checked_mul(4096).ok_or(OVERFLOW)?;
        let end = at.checked_add(4096).ok_or(OVERFLOW)?;
        let a = old.get_mut(at..end).ok_or(EIO)?;
        let b = new.get_mut(at..end).ok_or(EIO)?;
        j.read_old(io, i, a)?;
        j.read_new(io, i, b)?;
        io.read(*plan.get(i).ok_or(EIO)?, current)?;
        for k in 0..4096 {
            let c = current.get(k).ok_or(EIO)?;
            if c != a.get(k).ok_or(EIO)? && c != b.get(k).ok_or(EIO)? {
                return Err(EUCLEAN);
            }
        }
    }
    if scratch.len() != 4096 || current.len() != 4096 {
        return Err(EINVAL);
    }
    scratch.copy_from_slice(bytes(new, 4096, 4096)?);
    let rec = block_record(v, p.target, scratch)?;
    fixup(rec)?;
    let id = identity(rec, h.target_sequence)?;
    if id.parent != h.offset || id.parent_seq as u64 != h.length {
        return Err(EUCLEAN);
    }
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
    mutate_resize(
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
        scratch,
    )?;
    if old != new {
        return Err(EUCLEAN);
    }
    Ok(plan)
}

#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_resize_prepare(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *const c_void,
    number: u64,
    seq: u16,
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
        || len > MAX_RESIDENT_SIZE as usize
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
    let data = if len == 0 {
        &[]
    } else {
        unsafe { slice::from_raw_parts(input, len) }
    };
    let b = unsafe { slice::from_raw_parts_mut(blocks, RESIZE_BYTES) };
    let s = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let p = unsafe { slice::from_raw_parts_mut(caller_plan, RESIZE_BLOCKS) };
    match prepare_resize(
        v, ctx, &j.desc, number, seq, new_size, off, data, time, b, s,
    ) {
        Ok((n, ps, plan)) => {
            unsafe {
                parent.write(n);
                parent_seq.write(ps);
            }
            p.copy_from_slice(&plan);
            0
        }
        Err(e) => e,
    }
}
#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_resize_commit(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *mut c_void,
    number: u64,
    seq: u16,
    parent: u64,
    parent_seq: u16,
    new_size: u64,
    off: u64,
    len: usize,
    new_blocks: *const u8,
    caller_plan: *const u64,
    scratch: *mut u8,
) -> i32 {
    if ctx.is_null()
        || new_blocks.is_null()
        || caller_plan.is_null()
        || scratch.is_null()
        || len > MAX_RESIDENT_SIZE as usize
    {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let Some(j) = (unsafe { storage.cast::<journal::Journal>().as_mut() }) else {
        return EINVAL;
    };
    let p = match resize_placement(v, &j.desc, parent, number) {
        Ok(x) => x.plan(),
        Err(e) => return e,
    };
    let caller = unsafe { slice::from_raw_parts(caller_plan, RESIZE_BLOCKS) };
    if p != caller {
        return EUCLEAN;
    }
    let b = unsafe { slice::from_raw_parts(new_blocks, RESIZE_BYTES) };
    let s =
        unsafe { slice::from_raw_parts_mut(scratch, rntfs_metadata_workspace_size(RESIZE_BLOCKS)) };
    let mut io = KernelJournalIo {
        ctx,
        limit: v.geometry.volume_bytes,
    };
    match j.transact_resize(
        &mut io, number, seq, parent, parent_seq, new_size, off, len as u32, &p, b, s,
    ) {
        Ok(()) => 0,
        Err(e) => e,
    }
}

// Remove an exact leaf key, validating the entire sorted leaf first. The
// operation never compacts a multi-level tree or touches index allocation.
fn remove_leaf_entry_mode(
    v: &Volume,
    record: &mut [u8],
    table: &[u8],
    spec: Spec<'_>,
    key: &[u8],
    allow_stale_duplicates: bool,
    scratch: &mut [u8],
) -> Res<()> {
    parent_security(record, spec.parent_seq)?;
    let mut loc = None;
    visit(record, |a| {
        if matches!(a.kind, INDEX_ROOT | INDEX_ALLOCATION | BITMAP) && a.is_i30()? {
            if a.kind != INDEX_ROOT || loc.is_some() || !a.resident || a.flags != 0 {
                return Err(EOPNOTSUPP);
            }
            loc = Some((
                (a.raw.as_ptr() as usize)
                    .checked_sub(record.as_ptr() as usize)
                    .ok_or(EIO)?,
                a.raw.len(),
                value_offset(record, a)?,
            ));
        }
        Ok(())
    })?;
    let (attr_at, attr_len, (value_at, value_len)) = loc.ok_or(EOPNOTSUPP)?;
    let root = bytes(record, value_at, value_len)?;
    if u32_at(root, 0)? != FILE_NAME
        || u32_at(root, 4)? != 1
        || u32_at(root, 8)? as u64 != v.geometry.cluster
        || root.get(28) != Some(&0)
    {
        return Err(EOPNOTSUPP);
    }
    let h = root.get(16..).ok_or(EIO)?;
    let mut pos = u32_at(h, 0)? as usize;
    let used = u32_at(h, 4)? as usize;
    if pos != 16 || used != u32_at(h, 8)? as usize || used != h.len() {
        return Err(EUCLEAN);
    }
    let mut found = None;
    let mut previous: Option<&[u8]> = None;
    loop {
        let r = u64_at(h, pos)?;
        let len = u16_at(h, pos.checked_add(8).ok_or(OVERFLOW)?)? as usize;
        let kl = u16_at(h, pos.checked_add(10).ok_or(OVERFLOW)?)? as usize;
        let flags = u16_at(h, pos.checked_add(12).ok_or(OVERFLOW)?)?;
        if len < 16 || len % 8 != 0 {
            return Err(EIO);
        }
        let entry = bytes(h, pos, len)?;
        if flags == 2 {
            if kl != 0 || pos.checked_add(len).ok_or(OVERFLOW)? != used {
                return Err(EIO);
            }
            break;
        }
        if flags != 0 || r & REF_MASK < 16 || r >> 48 == 0 {
            return Err(EOPNOTSUPP);
        }
        let k = bytes(entry, 16, kl)?;
        if u64_at(k, 0)? != spec.parent | ((spec.parent_seq as u64) << 48) {
            return Err(EUCLEAN);
        }
        let n = *k.get(64).ok_or(EIO)? as usize;
        let ns = *k.get(65).ok_or(EIO)?;
        if n == 0 || ns > 3 || 66usize.checked_add(n * 2).ok_or(OVERFLOW)? != kl {
            return Err(EIO);
        }
        let name = bytes(k, 66, n * 2)?;
        if let Some(old) = previous {
            if cmp_raw(table, old, name)? != core::cmp::Ordering::Less {
                return Err(EOPNOTSUPP);
            }
        }
        previous = Some(name);
        if r&REF_MASK==spec.number && r!=spec.number|((spec.seq as u64)<<48){return Err(EUCLEAN);}
        if r == spec.number | ((spec.seq as u64) << 48) {
            if found.is_some()
                || (k != key
                    && !(allow_stale_duplicates
                        && k.len() == key.len()
                        && bytes(k, 0, 8)? == bytes(key, 0, 8)?
                        && k.get(56..).ok_or(EIO)? == key.get(56..).ok_or(EIO)?))
            {
                return Err(EOPNOTSUPP);
            }
            found = Some((pos, len));
        }
        pos = pos.checked_add(len).ok_or(OVERFLOW)?;
    }
    let (pos, len) = found.ok_or(EUCLEAN)?;
    let start = 16usize.checked_add(pos).ok_or(OVERFLOW)?;
    let end = start.checked_add(len).ok_or(OVERFLOW)?;
    let new_len = value_len.checked_sub(len).ok_or(EIO)?;
    let out = scratch.get_mut(..new_len).ok_or(EIO)?;
    put(out, 0, root.get(..start).ok_or(EIO)?)?;
    put(out, start, root.get(end..).ok_or(EIO)?)?;
    let new_used = u32::try_from(used.checked_sub(len).ok_or(EIO)?).map_err(|_| OVERFLOW)?;
    p32(out, 20, new_used)?;
    p32(out, 24, new_used)?;
    replace_resident(record, attr_at, attr_len, out)
}

fn remove_leaf_entry(
    v: &Volume,
    record: &mut [u8],
    table: &[u8],
    spec: Spec<'_>,
    key: &[u8],
    scratch: &mut [u8],
) -> Res<()> {
    remove_leaf_entry_mode(v, record, table, spec, key, false, scratch)
}
fn unlink_plan(p: Placement) -> [u64; CREATE_BLOCKS] {
    [p.dirty.disk, p.parent.disk, p.target.disk, p.bitmap.disk]
}
struct RenamedKeys {
    old: [u8; MAX_FN],
    old_len: usize,
    new: [u8; MAX_FN],
    new_len: usize,
}
fn rename_target(
    v: &Volume,
    table: &[u8],
    rec: &mut [u8],
    spec: Spec<'_>,
    new_parent: u64,
    new_seq: u16,
) -> Res<RenamedKeys> {
    if spec.number < 24 || new_parent < 16 || new_seq == 0 {
        return Err(EOPNOTSUPP);
    }
    valid_name(spec.name)?;
    fixup(rec)?;
    let id = rename_identity(v, rec, spec.number, spec.seq, table)?;
    if id.parent != spec.parent || id.parent_seq != spec.parent_seq {
        return Err(EUCLEAN);
    }
    let mut keys = RenamedKeys {
        old: [0; MAX_FN],
        old_len: id.key_len,
        new: [0; MAX_FN],
        new_len: 66usize
            .checked_add(spec.name.len().checked_mul(2).ok_or(OVERFLOW)?)
            .ok_or(OVERFLOW)?,
    };
    put(&mut keys.old, 0, bytes(rec, id.key_at, id.key_len)?)?;
    put(&mut keys.new, 0, bytes(rec, id.key_at, 66)?)?;
    p64(&mut keys.new, 0, new_parent | ((new_seq as u64) << 48))?;
    p64(&mut keys.new, 24, spec.time)?;
    // Native FILE_NAME's duplicate sizes can legitimately lag DATA; parent
    // I30 may already have the current value. Rebuild both from live DATA.
    if u16_at(rec, 22)? & 2 == 0 {
        let a = data_attr(rec)?.ok_or(EIO)?;
        let (allocated, size) = if a.resident {
            let size = a.value()?.len() as u64;
            (size, size)
        } else {
            (u64_at(a.raw, 40)?, u64_at(a.raw, 48)?)
        };
        p64(&mut keys.new, 40, allocated)?;
        p64(&mut keys.new, 48, size)?;
    }
    *keys.new.get_mut(64).ok_or(EIO)? = spec.name.len() as u8;
    for (i, c) in spec.name.iter().enumerate() {
        p16(
            &mut keys.new,
            66usize
                .checked_add(i.checked_mul(2).ok_or(OVERFLOW)?)
                .ok_or(OVERFLOW)?,
            *c as u16,
        )?;
    }
    let mut attr = None;
    visit(rec, |a| {
        if a.kind == FILE_NAME {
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
    replace_resident(rec, at, len, keys.new.get(..keys.new_len).ok_or(EIO)?)?;
    seal_usa(rec)?;
    Ok(keys)
}
fn mutate_rename(
    v: &Volume,
    table: &[u8],
    p: ResizePlacement,
    spec: Spec<'_>,
    blocks: &mut [u8],
    scratch: &mut [u8],
) -> Res<()> {
    if blocks.len() != RESIZE_BYTES || scratch.len() != MAX_RECORD {
        return Err(EINVAL);
    }
    let (dirty, rest) = blocks.split_at_mut(4096);
    let (target, parent) = rest.split_at_mut(4096);
    let rec = block_record(v, p.target, target)?;
    let keys = rename_target(v, table, rec, spec, spec.parent, spec.parent_seq)?;
    let pr = block_record(v, p.parent, parent)?;
    fixup(pr)?;
    remove_leaf_entry_mode(
        v,
        pr,
        table,
        spec,
        keys.old.get(..keys.old_len).ok_or(EIO)?,
        true,
        scratch,
    )?;
    append_leaf_entry(
        v,
        pr,
        spec.parent,
        spec.parent_seq,
        table,
        spec.number,
        spec.seq,
        keys.new.get(..keys.new_len).ok_or(EIO)?,
        scratch,
    )?;
    seal_usa(pr)?;
    set_dirty_record(v, p.dirty, dirty)
}
#[derive(Clone, Copy)]
struct MovePlacement {
    old: ResizePlacement,
    dest: MftBlock,
}
impl MovePlacement {
    fn plan(&self) -> [u64; 4] {
        [
            self.old.dirty.disk,
            self.old.target.disk,
            self.old.parent.disk,
            self.dest.disk,
        ]
    }
}
fn move_placement(
    v: &Volume,
    j: &journal::Desc,
    old_parent: u64,
    new_parent: u64,
    number: u64,
) -> Res<MovePlacement> {
    let old = resize_placement(v, j, old_parent, number)?;
    let new = resize_placement(v, j, new_parent, number)?;
    if old_parent == new_parent || new.parent.disk == old.parent.disk {
        return Err(EOPNOTSUPP);
    }
    Ok(MovePlacement {
        old,
        dest: new.parent,
    })
}
// Strict, bounded inverse ancestry proof for a directory move. Read
// the original namespace view, including every touched/torn MFT block,
// and require one valid FILE_NAME per directory. The old/new parent leaf
// operations themselves never grow an index. Ancestors above them may be
// resident leaves; the immutable root may use its normal allocated tree.
#[derive(Clone,Copy)]
struct Ancestor {
    parent:u64, sequence:u16, key:[u8;MAX_FN], len:usize,
}
fn ancestor_identity(record:&[u8],seq:u16)->Res<Ancestor>{
    parent_security(record,seq)?;
    if u16_at(record,22)?!=3||u16_at(record,18)?!=1{return Err(EUCLEAN);}
    let mut found=None;let (mut ea_info,mut ea)=(None,None);
    visit(record,|a|{
        if matches!(a.kind,0xd0|0xe0){
            if a.named||!a.resident||a.flags!=0{return Err(EOPNOTSUPP);}
            let slot=if a.kind==0xd0{&mut ea_info}else{&mut ea};
            if slot.is_some(){return Err(EUCLEAN);}*slot=Some(value_offset(record,a)?);return Ok(());
        }
        if a.kind!=FILE_NAME{return Ok(());}
        if found.is_some()||a.named||!a.resident||a.flags!=0{return Err(EOPNOTSUPP);}
        let b=a.value()?;let n=*b.get(64).ok_or(EIO)? as usize;
        if n==0||n>MAX_NAME||b.len()!=66usize.checked_add(n*2).ok_or(OVERFLOW)?||
            !matches!(b.get(65),Some(0|1))||u32_at(b,56)?&0x10000000==0{return Err(EOPNOTSUPP);}
        let mut ascii=[0u8;MAX_NAME];
        for (c,w) in ascii.iter_mut().zip(bytes(b,66,n*2)?.chunks_exact(2)){
            *c=u8::try_from(u16_at(w,0)?).map_err(|_|EOPNOTSUPP)?;
        }
        valid_name(ascii.get(..n).ok_or(EIO)?)?;
        let reference=u64_at(b,0)?;
        let parent=reference&REF_MASK;let sequence=(reference>>48) as u16;
        if (parent!=5&&parent<16)||sequence==0{return Err(EUCLEAN);}
        let mut key=[0u8;MAX_FN];put(&mut key,0,b)?;
        found=Some(Ancestor{parent,sequence,key,len:b.len()});Ok(())
    })?;
    match (ea_info,ea){
        (None,None)=>{},
        (Some((i,ni)),Some((a,na)))=>posix_ea::validate_native_posix_ea(bytes(record,i,ni)?,bytes(record,a,na)?,true)?,
        _=>return Err(EOPNOTSUPP),
    }
    found.ok_or(EUCLEAN)
}
#[cfg(not(test))]
#[inline(never)]
fn prove_move_ancestry(v:&Volume,ctx:*mut c_void,table:&[u8],overlay:metadata_audit::Overlay<'_>,
    mut number:u64,mut seq:u16,forbidden:u64,scratch:&mut [u8],work:&mut [u8])->Res<()>{
    let mut seen=[0u64;32];
    for i in 0..seen.len(){
        if number==forbidden||number<16||number>=v.records||
            seen.get(..i).ok_or(EIO)?.contains(&number){return Err(EUCLEAN);}
        *seen.get_mut(i).ok_or(EIO)?=number;
        let rec=metadata_audit::old_record(v,ctx,number,scratch,Some(overlay))?;
        let a=ancestor_identity(rec,seq)?;
        let name=bytes(&a.key,66,a.len.checked_sub(66).ok_or(EIO)?)?;
        let ns=*a.key.get(65).ok_or(EIO)?;
        let reference=number|((seq as u64)<<48);
        if a.parent==5{
            // The root MFT block is not a transaction target, and
            // metadata_audit independently proves all target blocks
            // exclusively owned. Its ordinary index is untouched.
            let mut count=0usize;
            walk_index_filtered(v,ctx,5,a.sequence,scratch,
                work.get_mut(..INDEX_TREE_WORK).ok_or(EIO)?,None,true,
                |r,n,attrs,k|{
                    if r&REF_MASK==number||cmp_raw(table,n,name)?==core::cmp::Ordering::Equal{
                        if r!=reference||n!=name||k!=ns||attrs&0x10000000==0||count!=0{return Err(EUCLEAN);}
                        count+=1;
                    }
                    Ok(true)
                })?;
            if count!=1{return Err(EUCLEAN);}
            // Verify that the actual collation-routed lookup reaches
            // exactly the same key, not only a full-tree enumeration.
            let mut folded=[0u16;MAX_NAME];
            for (dst,w) in folded.iter_mut().zip(name.chunks_exact(2)){*dst=upcase(table,u16_at(w,0)?)?;}
            let mut routed=false;
            walk_index_filtered(v,ctx,5,a.sequence,scratch,work.get_mut(..INDEX_TREE_WORK).ok_or(EIO)?,
                Some((table,folded.get(..name.len()/2).ok_or(EIO)?)),true,
                |r,n,attrs,k|{
                    if routed||r!=reference||n!=name||k!=ns||attrs&0x10000000==0{return Err(EUCLEAN);}
                    routed=true;Ok(true)
                })?;
            return if routed{Ok(())}else{Err(EUCLEAN)};
        }
        // Validate the inverse exact membership using the same leaf
        // validator as the real namespace operation. It runs only on
        // an ephemeral scratch copy, never on a disk or logged block.
        let parent_record=metadata_audit::old_record(v,ctx,a.parent,scratch,Some(overlay))?;
        let n=parent_record.len();
        let parent_copy=work.get_mut(..MAX_RECORD).ok_or(EIO)?;
        let parent_copy=parent_copy.get_mut(..n).ok_or(EIO)?;
        parent_copy.copy_from_slice(parent_record);
        remove_leaf_entry_mode(v,parent_copy,table,Spec{parent:a.parent,parent_seq:a.sequence,
            number,seq,name:&[],time:0},bytes(&a.key,0,a.len)?,true,scratch)?;
        number=a.parent;seq=a.sequence;
    }
    Err(EOPNOTSUPP)
}
fn mutate_move(
    v: &Volume,
    table: &[u8],
    p: MovePlacement,
    spec: Spec<'_>,
    new_parent: u64,
    new_seq: u16,
    blocks: &mut [u8],
    scratch: &mut [u8],
    directory:bool,
) -> Res<()> {
    if blocks.len() != CREATE_BYTES || scratch.len() != MAX_RECORD {
        return Err(EINVAL);
    }
    let (dirty, rest) = blocks.split_at_mut(4096);
    let (target, rest) = rest.split_at_mut(4096);
    let (parent, dest) = rest.split_at_mut(4096);
    let rec = block_record(v, p.old.target, target)?;
    if (u16_at(rec, 22)? & 2 != 0)!=directory {return Err(EUCLEAN);}
    let keys = rename_target(v, table, rec, spec, new_parent, new_seq)?;
    let old = block_record(v, p.old.parent, parent)?;
    fixup(old)?;
    remove_leaf_entry_mode(
        v,
        old,
        table,
        spec,
        keys.old.get(..keys.old_len).ok_or(EIO)?,
        true,
        scratch,
    )?;
    seal_usa(old)?;
    let new = block_record(v, p.dest, dest)?;
    fixup(new)?;
    parent_security(new, new_seq)?;
    append_leaf_entry(
        v,
        new,
        new_parent,
        new_seq,
        table,
        spec.number,
        spec.seq,
        keys.new.get(..keys.new_len).ok_or(EIO)?,
        scratch,
    )?;
    seal_usa(new)?;
    set_dirty_record(v, p.old.dirty, dirty)
}
fn mutate_unlink(
    v: &Volume,
    table: &[u8],
    p: Placement,
    spec: Spec<'_>,
    directory: bool,
    blocks: &mut [u8],
    scratch: &mut [u8],
) -> Res<()> {
    if blocks.len() != CREATE_BYTES || scratch.len() != MAX_RECORD {
        return Err(EINVAL);
    }
    let (dirty, rest) = blocks.split_at_mut(4096);
    let (parent, rest) = rest.split_at_mut(4096);
    let (target, bitmap) = rest.split_at_mut(4096);
    let rec = block_record(v, p.target, target)?;
    fixup(rec)?;
    let id = if directory {
        empty_directory_identity(v, rec, spec.seq)?
    } else {
        identity(rec, spec.seq)?
    };
    if id.parent != spec.parent || id.parent_seq != spec.parent_seq {
        return Err(EUCLEAN);
    }
    let pr = block_record(v, p.parent, parent)?;
    fixup(pr)?;
    remove_leaf_entry(
        v,
        pr,
        table,
        spec,
        bytes(rec, id.key_at, id.key_len)?,
        scratch,
    )?;
    seal_usa(pr)?;
    // Free only a plain resident record (identity refuses every other
    // attribute, including named/nonresident streams and attr lists).
    let flags = u16_at(rec, 22)?;
    if flags != if directory { 3 } else { 1 } {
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
fn load_namespace_recovery(
    j: &journal::Journal,
    io: &mut KernelJournalIo,
    plan: &[u64],
    work: &mut [u8],
    current: &mut [u8],
) -> Res<()> {
    use journal::Io;
    j.compare_plan(plan)?;
    let len = plan.len().checked_mul(4096).ok_or(OVERFLOW)?;
    if work.len() != len.checked_mul(2).ok_or(OVERFLOW)? || current.len() != 4096 {
        return Err(EINVAL);
    }
    let (old, new) = work.split_at_mut(len);
    for i in 0..plan.len() {
        let at = i.checked_mul(4096).ok_or(OVERFLOW)?;
        let end = at.checked_add(4096).ok_or(OVERFLOW)?;
        let a = old.get_mut(at..end).ok_or(EIO)?;
        let b = new.get_mut(at..end).ok_or(EIO)?;
        let disk = plan.get(i).ok_or(EIO)?;
        j.read_old(io, i, a)?;
        j.read_new(io, i, b)?;
        io.read(*disk, current)?;
        if current
            .iter()
            .zip(a.iter().zip(b.iter()))
            .any(|(x, (a, b))| x != a && x != b)
        {
            return Err(EUCLEAN);
        }
    }
    Ok(())
}
#[cfg(not(test))]
pub(crate) fn recover_rename(
    v: &Volume,
    table: &[u8],
    j: &journal::Journal,
    io: &mut KernelJournalIo,
    work: &mut [u8],
    scratch: &mut [u8],
    current: &mut [u8],
) -> Res<[u64; 3]> {
    let h = j.header;
    let p = resize_placement(v, &j.desc, h.offset, h.target_number)?;
    let plan = p.plan();
    let area = work.get_mut(..2 * RESIZE_BYTES).ok_or(EINVAL)?;
    load_namespace_recovery(j, io, &plan, area, current)?;
    let (old, new) = area.split_at_mut(RESIZE_BYTES);
    if scratch.len() != 4096 {
        return Err(EINVAL);
    }
    scratch.copy_from_slice(bytes(new, 4096, 4096)?);
    let r = block_record(v, p.target, scratch)?;
    fixup(r)?;
    let id = rename_identity(v, r, h.target_number, h.target_sequence, table)?;
    if id.parent != h.offset || id.parent_seq as u64 != h.length {
        return Err(EUCLEAN);
    }
    let time = u64_at(r, id.si_at.checked_add(16).ok_or(OVERFLOW)?)?;
    let key = bytes(r, id.key_at, id.key_len)?;
    let n = *key.get(64).ok_or(EIO)? as usize;
    let mut name = [0; MAX_NAME];
    for (dst, word) in name.iter_mut().zip(bytes(key, 66, n * 2)?.chunks_exact(2)) {
        *dst = u8::try_from(u16_at(word, 0)?).map_err(|_| EUCLEAN)?;
    }
    mutate_rename(
        v,
        table,
        p,
        Spec {
            parent: h.offset,
            parent_seq: h.length as u16,
            number: h.target_number,
            seq: h.target_sequence,
            name: name.get(..n).ok_or(EIO)?,
            time,
        },
        old,
        scratch,
    )?;
    if old != new {
        return Err(EUCLEAN);
    }
    Ok(plan)
}
#[cfg(not(test))]
pub(crate) fn recover_unlink(
    v: &Volume,
    ctx: *mut c_void,
    table: &[u8],
    j: &journal::Journal,
    io: &mut KernelJournalIo,
    work: &mut [u8],
    scratch: &mut [u8],
    current: &mut [u8],
) -> Res<[u64; 4]> {
    let h = j.header;
    let bm = mft_bitmap(v, ctx, scratch)?;
    let p = placement(v, &j.desc, &bm, h.offset, h.target_number)?;
    let plan = unlink_plan(p);
    let area = work.get_mut(..2 * CREATE_BYTES).ok_or(EINVAL)?;
    load_namespace_recovery(j, io, &plan, area, current)?;
    let (old, new) = area.split_at_mut(CREATE_BYTES);
    mutate_unlink(
        v,
        table,
        p,
        Spec {
            parent: h.offset,
            parent_seq: h.length as u16,
            number: h.target_number,
            seq: h.target_sequence,
            name: &[],
            time: 0,
        },
        h.kind == journal::KIND_RMDIR,
        old,
        scratch,
    )?;
    if old != new {
        return Err(EUCLEAN);
    }
    Ok(plan)
}

#[cfg(not(test))]
pub(crate) fn recover_move(
    v: &Volume,
    ctx: *mut c_void,
    table: &[u8],
    j: &journal::Journal,
    io: &mut KernelJournalIo,
    work: &mut [u8],
    scratch: &mut [u8],
    current: &mut [u8],
) -> Res<[u64; 4]> {
    let h = j.header;
    let p = move_placement(v, &j.desc, h.offset, h.argument, h.target_number)?;
    let plan = p.plan();
    let directory=h.kind==journal::KIND_DIR_MOVE;
    {
        let area = work.get_mut(..2 * CREATE_BYTES).ok_or(EINVAL)?;
        load_namespace_recovery(j, io, &plan, area, current)?;
    }
    if directory{
        let (old,tree)=work.split_at_mut(CREATE_BYTES);
        let overlay=metadata_audit::Overlay{plan:&plan,old};
        prove_move_ancestry(v,ctx,table,overlay,h.offset,h.length as u16,h.target_number,scratch,tree)?;
        prove_move_ancestry(v,ctx,table,overlay,h.argument,h.write_offset as u16,h.target_number,scratch,tree)?;
        // Ancestry scratch may overwrite the NEW picture; reload its
        // authenticated blocks before precise reconstruction comparison.
        for (i,b) in tree.get_mut(..CREATE_BYTES).ok_or(EIO)?.chunks_exact_mut(4096).enumerate(){j.read_new(io,i,b)?;}
    }
    let area=work.get_mut(..2*CREATE_BYTES).ok_or(EIO)?;
    let (old,new)=area.split_at_mut(CREATE_BYTES);
    if scratch.len() != 4096 {
        return Err(EINVAL);
    }
    scratch.copy_from_slice(bytes(new, 4096, 4096)?);
    let r = block_record(v, p.old.target, scratch)?;
    fixup(r)?;
    let id = rename_identity(v, r, h.target_number, h.target_sequence, table)?;
    if id.parent != h.argument || id.parent_seq as u64 != h.write_offset {
        return Err(EUCLEAN);
    }
    let time = u64_at(r, id.si_at.checked_add(16).ok_or(OVERFLOW)?)?;
    let key = bytes(r, id.key_at, id.key_len)?;
    let n = *key.get(64).ok_or(EIO)? as usize;
    let mut name = [0; MAX_NAME];
    for (dst, word) in name.iter_mut().zip(bytes(key, 66, n * 2)?.chunks_exact(2)) {
        *dst = u8::try_from(u16_at(word, 0)?).map_err(|_| EUCLEAN)?;
    }
    mutate_move(
        v,
        table,
        p,
        Spec {
            parent: h.offset,
            parent_seq: h.length as u16,
            number: h.target_number,
            seq: h.target_sequence,
            name: name.get(..n).ok_or(EIO)?,
            time,
        },
        h.argument,
        h.write_offset as u16,
        old,
        scratch,
        directory,
    )?;
    if old != new {
        return Err(EUCLEAN);
    }
    Ok(plan)
}
#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_namespace_move(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *mut c_void,
    table: *const u8,
    parent: u64,
    pseq: u16,
    new_parent: u64,
    new_seq: u16,
    number: u64,
    seq: u16,
    name: *const u8,
    len: usize,
    time: u64,
    blocks: *mut u8,
    scratch: *mut u8,
    attempted: *mut u8,
    directory:u8,
) -> i32 {
    if ctx.is_null()
        || table.is_null()
        || name.is_null()
        || blocks.is_null()
        || scratch.is_null()
        || attempted.is_null()
        || directory>1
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
    let table = unsafe { slice::from_raw_parts(table, UPCASE_BYTES) };
    let blocks = unsafe { slice::from_raw_parts_mut(blocks, CREATE_BYTES) };
    let workspace =
        unsafe { slice::from_raw_parts_mut(scratch, if directory!=0 {rntfs_journal_workspace_size()}else{rntfs_metadata_workspace_size(CREATE_BLOCKS)}) };
    let name = unsafe { slice::from_raw_parts(name, len) };
    let spec = Spec {
        parent,
        parent_seq: pseq,
        number,
        seq,
        name,
        time,
    };
    let mut io = KernelJournalIo {
        ctx,
        limit: v.geometry.volume_bytes,
    };
    let mut transaction = || -> Res<()> {
        let p = move_placement(v, &j.desc, parent, new_parent, number)?;
        let plan = p.plan();
        for (disk, b) in plan.iter().zip(blocks.chunks_exact_mut(4096)) {
            disk_read(ctx, v.geometry.volume_bytes, *disk, b)?;
        }
        if directory!=0{
            let (scratch,tree)=workspace.split_at_mut(MAX_RECORD);
            let overlay=metadata_audit::Overlay{plan:&plan,old:blocks};
            prove_move_ancestry(v,ctx,table,overlay,parent,pseq,number,scratch,tree)?;
            prove_move_ancestry(v,ctx,table,overlay,new_parent,new_seq,number,scratch,tree)?;
        }
        let scratch=workspace.get_mut(..MAX_RECORD).ok_or(EIO)?;
        mutate_move(v, table, p, spec, new_parent, new_seq, blocks, scratch,directory!=0)?;
        unsafe {
            attempted.write(1);
        }
        j.transact_namespace(
            &mut io,
            if directory!=0 {journal::KIND_DIR_MOVE}else{journal::KIND_MOVE},
            number,
            seq,
            parent,
            pseq,
            new_parent,
            new_seq as u64,
            0,
            &plan,
            blocks,
            workspace.get_mut(..rntfs_metadata_workspace_size(CREATE_BLOCKS)).ok_or(EIO)?,
        )
    };
    match transaction() {
        Ok(()) => 0,
        Err(e) => e,
    }
}

// C holds the mount journal mutex. Caller receives attempted=1 only after
// pure validation/preparation, and latches all subsequent write failures.
#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_namespace_change(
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
    unlink: u8,
    blocks: *mut u8,
    scratch: *mut u8,
    attempted: *mut u8,
) -> i32 {
    if ctx.is_null()
        || table.is_null()
        || blocks.is_null()
        || scratch.is_null()
        || attempted.is_null()
        || unlink > 2
        || (unlink == 0 && (name.is_null() || len == 0 || len > MAX_NAME))
        || (unlink != 0 && len != 0)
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
    let table = unsafe { slice::from_raw_parts(table, UPCASE_BYTES) };
    let bytes = unsafe {
        slice::from_raw_parts_mut(
            blocks,
            if unlink != 0 {
                CREATE_BYTES
            } else {
                RESIZE_BYTES
            },
        )
    };
    let workspace = unsafe {
        slice::from_raw_parts_mut(
            scratch,
            rntfs_metadata_workspace_size(if unlink != 0 {
                CREATE_BLOCKS
            } else {
                RESIZE_BLOCKS
            }),
        )
    };
    let name = if unlink != 0 {
        &[]
    } else {
        unsafe { slice::from_raw_parts(name, len) }
    };
    let spec = Spec {
        parent,
        parent_seq: pseq,
        number,
        seq,
        name,
        time,
    };
    let mut io = KernelJournalIo {
        ctx,
        limit: v.geometry.volume_bytes,
    };
    let mut transaction = || -> Res<()> {
        let scratch = workspace.get_mut(..MAX_RECORD).ok_or(EINVAL)?;
        if unlink != 0 {
            let bm = mft_bitmap(v, ctx, scratch)?;
            let p = placement(v, &j.desc, &bm, parent, number)?;
            let plan = unlink_plan(p);
            for (disk, b) in plan.iter().zip(bytes.chunks_exact_mut(4096)) {
                disk_read(ctx, v.geometry.volume_bytes, *disk, b)?;
            }
            mutate_unlink(v, table, p, spec, unlink == 2, bytes, scratch)?;
            unsafe {
                attempted.write(1);
            }
            j.transact_namespace(
                &mut io,
                if unlink == 2 {
                    journal::KIND_RMDIR
                } else {
                    journal::KIND_UNLINK
                },
                number,
                seq,
                parent,
                pseq,
                0,
                0,
                0,
                &plan,
                bytes,
                workspace,
            )
        } else {
            let p = resize_placement(v, &j.desc, parent, number)?;
            let plan = p.plan();
            for (disk, b) in plan.iter().zip(bytes.chunks_exact_mut(4096)) {
                disk_read(ctx, v.geometry.volume_bytes, *disk, b)?;
            }
            mutate_rename(v, table, p, spec, bytes, scratch)?;
            unsafe {
                attempted.write(1);
            }
            j.transact_namespace(
                &mut io,
                journal::KIND_RENAME,
                number,
                seq,
                parent,
                pseq,
                0,
                0,
                0,
                &plan,
                bytes,
                workspace,
            )
        }
    };
    match transaction() {
        Ok(()) => 0,
        Err(e) => e,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{vec, vec::Vec};
    fn volume() -> Volume {
        Volume {
            geometry: Geometry {
                sector: 512,
                volume_bytes: 1024 * 1024,
                cluster: 4096,
                record_size: 1024,
                mft_offset: 16384,
                serial: 7,
            },
            mft: Runs {
                values: [EMPTY_RUN; MAX_RUNS],
                count: 0,
                covered: 0,
            },
            records: 128,
            mft_listed: false,
            root_listed: false,
            large_boot_index: false,
            bootstrap_mirror: false,
        }
    }
    fn table() -> Vec<u8> {
        let mut t = vec![0; UPCASE_BYTES];
        for i in 0..65536usize {
            let mut u = i as u16;
            if (b'a' as u16..=b'z' as u16).contains(&u) {
                u -= 32;
            }
            t[i * 2..i * 2 + 2].copy_from_slice(&u.to_le_bytes());
        }
        t
    }
    #[test]
    fn file_record_and_resident_attr_resize_roundtrip() {
        let mut rec = [0u8; 1024];
        let mut key = [0; MAX_FN];
        let n = make_filename(&mut key, 40, 2, b"alpha.txt", 12345678).unwrap();
        new_file_record(&mut rec, 60, 7, 9, 258, 12345678, &key[..n]).unwrap();
        fixup(&mut rec).unwrap();
        assert_eq!(info(&rec).unwrap().size, 0);
        let a = data_attr(&rec).unwrap().unwrap();
        let pos = (a.raw.as_ptr() as usize) - (rec.as_ptr() as usize);
        let len = a.raw.len();
        replace_resident(&mut rec, pos, len, &[0x41; 37]).unwrap();
        seal_usa(&mut rec).unwrap();
        fixup(&mut rec).unwrap();
        assert_eq!(
            data_attr(&rec).unwrap().unwrap().value().unwrap(),
            &[0x41; 37]
        );
        let a = data_attr(&rec).unwrap().unwrap();
        let pos = (a.raw.as_ptr() as usize) - (rec.as_ptr() as usize);
        let len = a.raw.len();
        replace_resident(&mut rec, pos, len, b"short").unwrap();
        seal_usa(&mut rec).unwrap();
        fixup(&mut rec).unwrap();
        assert_eq!(data_attr(&rec).unwrap().unwrap().value().unwrap(), b"short");
        assert_eq!(info(&rec).unwrap().sequence, 7);
    }

    fn leaf_parent() -> [u8; 1024] {
        let mut r = [0u8; 1024];
        put(&mut r, 0, b"FILE").unwrap();
        p16(&mut r, 4, 48).unwrap();
        p16(&mut r, 6, 3).unwrap();
        p16(&mut r, 16, 2).unwrap();
        p16(&mut r, 18, 1).unwrap();
        p16(&mut r, 20, 56).unwrap();
        p16(&mut r, 22, 3).unwrap();
        p32(&mut r, 28, 1024).unwrap();
        p16(&mut r, 40, 2).unwrap();
        p32(&mut r, 44, 40).unwrap();
        p16(&mut r, 48, 1).unwrap();
        let mut si = [0u8; 72];
        p32(&mut si, 52, 258).unwrap();
        p32(&mut si, 32, 0x10000020).unwrap();
        let at = put_resident(&mut r, 56, 0x10, 0, 0, &si).unwrap();
        let a = r.get_mut(at..at + 80).unwrap();
        p32(a, 0, INDEX_ROOT).unwrap();
        p32(a, 4, 80).unwrap();
        a[9] = 4;
        p16(a, 10, 24).unwrap();
        p16(a, 14, 1).unwrap();
        p32(a, 16, 48).unwrap();
        p16(a, 20, 32).unwrap();
        for (i, u) in "$I30".encode_utf16().enumerate() {
            p16(a, 24 + i * 2, u).unwrap();
        }
        let root = &mut a[32..80];
        p32(root, 0, FILE_NAME).unwrap();
        p32(root, 4, 1).unwrap();
        p32(root, 8, 4096).unwrap();
        root[12] = 1;
        p32(root, 16, 16).unwrap();
        p32(root, 20, 32).unwrap();
        p32(root, 24, 32).unwrap();
        p16(root, 40, 16).unwrap();
        p16(root, 44, 2).unwrap();
        p32(&mut r, at + 80, END_ATTR).unwrap();
        p32(&mut r, 24, (at + 88) as u32).unwrap();
        r
    }
    #[test]
    fn resident_leaf_sorted_insert_and_duplicate_refusal() {
        let mut r = leaf_parent();
        assert_eq!(parent_security(&r, 2), Ok(258));
        let v = volume();
        let table = table();
        let mut key = [0; MAX_FN];
        let mut scratch = [0; 4096];
        for (number, name) in [(61, b"zeta.txt".as_slice()), (62, b"alpha.txt".as_slice())] {
            let n = make_filename(&mut key, 40, 2, name, 123).unwrap();
            append_leaf_entry(
                &v,
                &mut r,
                40,
                2,
                &table,
                number,
                1,
                &key[..n],
                &mut scratch,
            )
            .unwrap();
            seal_usa(&mut r).unwrap();
            fixup(&mut r).unwrap();
        }
        let mut bitmap = [0u8; INDEX_VISITED];
        let tree = IndexTree::open(&r, v.geometry, core::ptr::null_mut(), &mut bitmap).unwrap();
        let root = tree.root;
        let h = &root[16..];
        let mut at = u32_at(h, 0).unwrap() as usize;
        let mut names = vec![];
        loop {
            let len = u16_at(h, at + 8).unwrap() as usize;
            let flags = u16_at(h, at + 12).unwrap();
            if flags == 2 {
                break;
            }
            let key = bytes(h, at + 16, u16_at(h, at + 10).unwrap() as usize).unwrap();
            let mut out = [0; 255];
            let n = utf16_name(&key[66..], &mut out).unwrap();
            names.push(out[..n].to_vec());
            at += len;
        }
        assert_eq!(names, vec![b"alpha.txt".to_vec(), b"zeta.txt".to_vec()]);
        let before = r;
        let n = make_filename(&mut key, 40, 2, b"ALPHA.TXT", 123).unwrap();
        assert_eq!(
            append_leaf_entry(&v, &mut r, 40, 2, &table, 63, 1, &key[..n], &mut scratch),
            Err(EEXIST)
        );
        assert_eq!(r, before);
    }
    #[test]
    fn leaf_remove_exact_and_roundtrip() {
        let v = volume();
        let t = table();
        let mut r = leaf_parent();
        let mut scratch = [0; 4096];
        let empty = r;
        let mut key = [0; MAX_FN];
        let n = make_filename(&mut key, 40, 2, b"alpha.txt", 123).unwrap();
        let spec = Spec {
            parent: 40,
            parent_seq: 2,
            number: 62,
            seq: 1,
            name: b"alpha.txt",
            time: 123,
        };
        append_leaf_entry(&v, &mut r, 40, 2, &t, 62, 1, &key[..n], &mut scratch).unwrap();
        let before = r;
        let mut wrong = key;
        wrong[48] ^= 1;
        assert_eq!(
            remove_leaf_entry(&v, &mut r, &t, spec, &wrong[..n], &mut scratch),
            Err(EOPNOTSUPP)
        );
        assert_eq!(r, before);
        assert_eq!(
            remove_leaf_entry(
                &v,
                &mut r,
                &t,
                Spec { seq: 2, ..spec },
                &key[..n],
                &mut scratch
            ),
            Err(EUCLEAN)
        );
        assert_eq!(r, before);
        remove_leaf_entry(&v, &mut r, &t, spec, &key[..n], &mut scratch).unwrap();
        assert_eq!(r, empty);
        assert_eq!(
            remove_leaf_entry(&v, &mut r, &t, spec, &key[..n], &mut scratch),
            Err(EUCLEAN)
        );
        assert_eq!(r, empty);
    }
    #[test]
    fn directory_record_empty_only_and_named_leaf() {
        let v = volume();
        let t = table();
        let mut rec = [0; 1024];
        let mut key = [0; MAX_FN];
        let mut scratch = [0; 4096];
        let spec = Spec {
            parent: 40,
            parent_seq: 2,
            number: 60,
            seq: 7,
            name: b"child",
            time: 123,
        };
        let n = make_filename(&mut key, 40, 2, spec.name, 123).unwrap();
        p32(&mut key, 56, 0x10000020).unwrap();
        new_dir_record(&v, &mut rec, spec, 9, 258, &key[..n]).unwrap();
        fixup(&mut rec).unwrap();
        assert_eq!(info(&rec).unwrap().directory, 1);
        assert!(empty_directory_identity(&v, &rec, 7).is_ok());
        assert!(identity(&rec, 7).is_err());
        let n = make_filename(&mut key, 60, 7, b"file.txt", 123).unwrap();
        append_leaf_entry(&v, &mut rec, 60, 7, &t, 66, 2, &key[..n], &mut scratch).unwrap();
        assert_eq!(empty_directory_identity(&v, &rec, 7).err(), Some(-39));
        remove_leaf_entry(
            &v,
            &mut rec,
            &t,
            Spec {
                parent: 60,
                parent_seq: 7,
                number: 66,
                seq: 2,
                name: b"file.txt",
                time: 123,
            },
            &key[..n],
            &mut scratch,
        )
        .unwrap();
        assert!(empty_directory_identity(&v, &rec, 7).is_ok());
        p16(&mut rec, 18, 2).unwrap();
        assert!(empty_directory_identity(&v, &rec, 7).is_err());
    }
    #[test]
    fn rename_only_allows_stale_fn_duplicate_values() {
        let v = volume();
        let t = table();
        let mut rec = leaf_parent();
        let mut key = [0; MAX_FN];
        let mut scratch = [0; 4096];
        let spec = Spec {
            parent: 40,
            parent_seq: 2,
            number: 60,
            seq: 7,
            name: b"data",
            time: 123,
        };
        let n = make_filename(&mut key, 40, 2, spec.name, 123).unwrap();
        append_leaf_entry(&v, &mut rec, 40, 2, &t, 60, 7, &key[..n], &mut scratch).unwrap();
        let mut stale = key;
        stale[48] ^= 1;
        let before = rec;
        assert_eq!(
            remove_leaf_entry(&v, &mut rec, &t, spec, &stale[..n], &mut scratch),
            Err(EOPNOTSUPP)
        );
        assert_eq!(rec, before);
        stale[66] ^= 1;
        assert_eq!(
            remove_leaf_entry_mode(&v, &mut rec, &t, spec, &stale[..n], true, &mut scratch),
            Err(EOPNOTSUPP)
        );
        assert_eq!(rec, before);
        stale[66] ^= 1;
        remove_leaf_entry_mode(&v, &mut rec, &t, spec, &stale[..n], true, &mut scratch).unwrap();
    }
    #[test]
    fn identity_rejects_nonplain_or_multi_link_file() {
        let mut r = [0; 1024];
        let mut key = [0; MAX_FN];
        let n = make_filename(&mut key, 40, 2, b"alpha.txt", 123).unwrap();
        new_file_record(&mut r, 60, 7, 9, 258, 123, &key[..n]).unwrap();
        fixup(&mut r).unwrap();
        assert!(identity(&r, 7).is_ok());
        p16(&mut r, 18, 2).unwrap();
        assert!(identity(&r, 7).is_err());
        p16(&mut r, 18, 1).unwrap();
        let end = u32_at(&r, 24).unwrap() as usize - 8;
        let after = put_resident(&mut r, end, 0xe0, 0, 9, &[1; 8]).unwrap();
        p32(&mut r, after, END_ATTR).unwrap();
        p32(&mut r, 24, (after + 8) as u32).unwrap();
        assert!(identity(&r, 7).is_err());
    }
    #[test]
    fn conservative_namespace_names() {
        assert_eq!(valid_name(b"alpha-01.txt"), Ok(()));
        for n in [
            b"".as_slice(),
            b".",
            b"..",
            b".hidden",
            b"a.",
            b"a/b",
            b"CON",
            b"nul.txt",
            b"LPT9.doc",
            b"a?b",
            b"abc def",
        ] {
            assert!(valid_name(n).is_err());
        }
        assert!(valid_name(&[b'a'; 33]).is_err());
    }
}

// SPDX-License-Identifier: GPL-2.0-only
//! Read-only projection of NTFS file attributes and validated self-relative
//! security descriptors. Never translates descriptors into Linux permissions.
use super::*;

const SD_ATTR: u32 = 0x50;
const SD_HEADER: usize = 20;
const MAX_SD: usize = 65536;
const WORK_BYTES: usize = MAX_SD + SD_HEADER;
const SDS_HALF: u64 = 0x40000;
const SDS_PAIR: u64 = 2 * SDS_HALF;
const I30_FLAG: u32 = 0x10000000;
const SECURE_VIEW: u32 = 0x20000000;

fn standard(record: &[u8]) -> Res<(u32, u32)> {
    let mut result = None;
    visit(record, |a| {
        if a.kind != 0x10 {
            return Ok(());
        }
        if result.is_some() || a.named || !a.resident || a.flags != 0 {
            return Err(EIO);
        }
        let value = a.value()?;
        let id = match value.len() {
            48 => 0,
            72 => u32_at(value, 52)?,
            _ => return Err(EOPNOTSUPP),
        };
        result = Some((u32_at(value, 32)?, id));
        Ok(())
    })?;
    result.ok_or(EIO)
}

fn sid_size(raw: &[u8]) -> Res<usize> {
    if *raw.first().ok_or(EIO)? != 1 {
        return Err(EOPNOTSUPP);
    }
    let n = *raw.get(1).ok_or(EIO)? as usize;
    if n > 15 {
        return Err(EIO);
    }
    let size = 8usize
        .checked_add(n.checked_mul(4).ok_or(OVERFLOW)?)
        .ok_or(OVERFLOW)?;
    bytes(raw, 0, size)?;
    Ok(size)
}

fn acl_size(raw: &[u8]) -> Res<usize> {
    let revision = *raw.first().ok_or(EIO)?;
    if !matches!(revision, 2 | 4) {
        return Err(EOPNOTSUPP);
    }
    let size = u16_at(raw, 2)? as usize;
    let count = u16_at(raw, 4)? as usize;
    if size < 8
        || size % 4 != 0
        || count > (size - 8) / 4
        || raw.get(1) != Some(&0)
        || u16_at(raw, 6)? != 0
    {
        return Err(EIO);
    }
    let acl = bytes(raw, 0, size)?;
    let mut at = 8usize;
    for _ in 0..count {
        let ace_size = u16_at(acl, at.checked_add(2).ok_or(OVERFLOW)?)? as usize;
        if ace_size < 8 || ace_size % 4 != 0 {
            return Err(EIO);
        }
        let ace = bytes(acl, at, ace_size)?;
        let sid_at = match *ace.first().ok_or(EIO)? {
            // Traditional allow/deny/audit/alarm and mandatory-label ACEs.
            0 | 1 | 2 | 3 | 0x11 => 8usize,
            // DS object ACEs: two independently optional 16-byte GUIDs.
            5 | 6 | 7 | 8 if revision == 4 => {
                let flags = u32_at(ace, 8)?;
                if flags & !3 != 0 {
                    return Err(EOPNOTSUPP);
                }
                12usize
                    .checked_add(
                        (flags.count_ones() as usize)
                            .checked_mul(16)
                            .ok_or(OVERFLOW)?,
                    )
                    .ok_or(OVERFLOW)?
            }
            // Callback/conditional/resource/other ACEs need their own
            // application data validation; never present a guessed ACL.
            _ => return Err(EOPNOTSUPP),
        };
        let sid = sid_size(ace.get(sid_at..).ok_or(EIO)?)?;
        if sid_at.checked_add(sid).ok_or(OVERFLOW)? != ace_size {
            return Err(EIO);
        }
        at = at.checked_add(ace_size).ok_or(OVERFLOW)?;
    }
    // Free ACL space is part of its declared size; preserve original bytes.
    Ok(size)
}

fn descriptor(raw: &[u8]) -> Res<()> {
    if raw.len() < SD_HEADER || raw.len() > MAX_SD || raw.len() % 4 != 0 {
        return Err(EIO);
    }
    if *raw.first().ok_or(EIO)? != 1 {
        return Err(EOPNOTSUPP);
    }
    let control = u16_at(raw, 2)?;
    if control & 0x8000 == 0 || (control & 0x4000 == 0 && raw.get(1) != Some(&0)) {
        return Err(EOPNOTSUPP);
    }
    let mut ranges: [Option<(usize, usize)>; 4] = [None; 4];
    let mut end = SD_HEADER;
    for (i, off) in [(0usize, 4usize), (1, 8), (2, 12), (3, 16)] {
        let start = u32_at(raw, off)? as usize;
        // SACL/DACL may explicitly be NULL if the respective present flag
        // is set. Do not equate this with a synthetic empty ACL.
        if (i == 2 && control & 0x10 == 0 || i == 3 && control & 4 == 0) && start != 0 {
            return Err(EIO);
        }
        if start == 0 {
            continue;
        }
        if start < SD_HEADER || start % 4 != 0 {
            return Err(EIO);
        }
        let tail = raw.get(start..).ok_or(EIO)?;
        let len = if i < 2 {
            sid_size(tail)?
        } else {
            acl_size(tail)?
        };
        let stop = start.checked_add(len).ok_or(OVERFLOW)?;
        for (j, prior) in [0usize, 1, 2, 3].into_iter().zip(ranges.iter()) {
            if let Some((a, b)) = *prior {
                // Owner and group may alias the same complete SID, never
                // partially overlap or point into an ACE/ACL structure.
                if start < b && a < stop && !(i < 2 && j < 2 && (a, b) == (start, stop)) {
                    return Err(EIO);
                }
            }
        }
        *ranges.get_mut(i).ok_or(EIO)? = Some((start, stop));
        end = end.max(stop);
    }
    // Accept only bounded self-relative data, including legal alignment
    // padding; don't expose unrelated trailing bytes as part of this xattr.
    if end != raw.len() {
        return Err(EIO);
    }
    Ok(())
}

fn copy_xattr(value: &[u8], out: Option<&mut [u8]>) -> Res<usize> {
    if let Some(out) = out {
        out.get_mut(..value.len())
            .ok_or(ERANGE)?
            .copy_from_slice(value);
    }
    Ok(value.len())
}

#[derive(Clone, Copy, PartialEq, Eq, Debug)]
struct Header {
    hash: u32,
    id: u32,
    offset: u64,
    size: usize,
}
impl Header {
    fn parse(raw: &[u8]) -> Res<Self> {
        let row = Self {
            hash: u32_at(raw, 0)?,
            id: u32_at(raw, 4)?,
            offset: u64_at(raw, 8)?,
            size: u32_at(raw, 16)? as usize,
        };
        let within = row.offset % SDS_PAIR;
        if row.id < 0x100
            || row.offset % 16 != 0
            || row.size < 2 * SD_HEADER
            || row.size > WORK_BYTES
            || row.size % 4 != 0
            || within >= SDS_HALF
            || within.checked_add(row.size as u64).ok_or(OVERFLOW)? > SDS_HALF
        {
            return Err(EIO);
        }
        Ok(row)
    }
}

// The common resident-leaf security indexes use view entries: key plus
// data_offset/data_length (not directory FILE_NAME / MFT reference keys).
// Validate the full leaf, strict numeric collation, each data header, and
// uniqueness of the chosen id; no searching malformed/truncated indexes.
fn secure_index(root: &[u8], id: u32, hash_index: bool) -> Res<Header> {
    if u32_at(root, 0)? != 0 || u32_at(root, 4)? != if hash_index { 0x12 } else { 0x10 } {
        return Err(EIO);
    }
    let block = u32_at(root, 8)? as usize;
    if block < 512
        || block > INDEX_BLOCK_MAX
        || !block.is_power_of_two()
        || bytes(root, 13, 3)? != [0; 3]
    {
        return Err(EIO);
    }
    let h = root.get(16..).ok_or(EIO)?;
    let first = u32_at(h, 0)? as usize;
    let used = u32_at(h, 4)? as usize;
    let allocated = u32_at(h, 8)? as usize;
    if h.get(12) == Some(&1) {
        return Err(EOPNOTSUPP);
    }
    if bytes(h, 12, 4)? != [0; 4]
        || first != 16
        || used < first + 16
        || used != allocated
        || allocated != h.len()
    {
        return Err(EIO);
    }
    let mut at = first;
    let mut previous = None;
    let mut found = None;
    loop {
        let len = u16_at(h, at.checked_add(8).ok_or(OVERFLOW)?)? as usize;
        if len < 16 || len % 8 != 0 {
            return Err(EIO);
        }
        let entry = bytes(h, at, len)?;
        let flags = u16_at(entry, 12)?;
        let key_len = u16_at(entry, 10)? as usize;
        let data_at = u16_at(entry, 0)? as usize;
        let data_len = u16_at(entry, 2)? as usize;
        if u32_at(entry, 4)? != 0 || u16_at(entry, 14)? != 0 {
            return Err(EIO);
        }
        at = at.checked_add(len).ok_or(OVERFLOW)?;
        if flags == 2 {
            if len != 16 || key_len != 0 || data_at != 0 || data_len != 0 || at != used {
                return Err(EIO);
            }
            return found.ok_or(EIO);
        }
        if flags != 0
            || key_len != if hash_index { 8 } else { 4 }
            || data_at != 16 + key_len
            || data_len != SD_HEADER
        {
            return Err(EIO);
        }
        let row = Header::parse(bytes(entry, data_at, data_len)?)?;
        let key = if hash_index {
            if u32_at(entry, 16)? != row.hash
                || u32_at(entry, 20)? != row.id
                || len != 48
                || !matches!(u32_at(entry, 44)?, 0 | 0x00490049)
            {
                return Err(EIO);
            }
            (row.hash, row.id)
        } else {
            if u32_at(entry, 16)? != row.id || len != 40 {
                return Err(EIO);
            }
            (row.id, 0)
        };
        if previous.is_some_and(|p| p >= key) {
            return Err(EIO);
        }
        previous = Some(key);
        if row.id == id {
            if found.replace(row).is_some() {
                return Err(EIO);
            }
        }
    }
}

fn named_as(a: Attr<'_>, expected: &[u8]) -> Res<bool> {
    if !a.named {
        return Ok(false);
    }
    let len = (*a.raw.get(9).ok_or(EIO)? as usize)
        .checked_mul(2)
        .ok_or(OVERFLOW)?;
    let off = u16_at(a.raw, 10)? as usize;
    let content = u16_at(a.raw, if a.resident { 20 } else { 32 })? as usize;
    if off % 2 != 0 || off.checked_add(len).ok_or(OVERFLOW)? > content || content > a.raw.len() {
        return Err(EIO);
    }
    Ok(bytes(a.raw, off, len)? == expected)
}
const SDS: &[u8] = b"$\0S\0D\0S\0";
const SII: &[u8] = b"$\0S\0I\0I\0";
const SDH: &[u8] = b"$\0S\0D\0H\0";
fn plain_runs(a: Attr<'_>, v: &Volume) -> Res<(Runs, u64)> {
    let (runs, size, init) = a.nonresident(v.geometry, false)?;
    if a.flags != 0 || init != size || runs.covered != u64_at(a.raw, 40)? {
        return Err(EIO);
    }
    for (i, run) in runs.all()?.iter().enumerate() {
        for prior in runs.all()?.get(..i).ok_or(EIO)? {
            if overlap(*prior, *run)? {
                return Err(EIO);
            }
        }
    }
    Ok((runs, init))
}
fn central(
    v: &Volume,
    ctx: *mut c_void,
    id: u32,
    record: &mut [u8],
    work: &mut [u8],
    out: Option<&mut [u8]>,
) -> Res<usize> {
    let root_seq = u16_at(v.record(ctx, 5, record)?, 16)?;
    let secure = v.record(ctx, 9, record)?;
    if !record_has_name(secure, 5, root_seq, b"$\0S\0e\0c\0u\0r\0e\0", 3)?
        || standard(secure)?.0 & SECURE_VIEW == 0
    {
        return Err(EIO);
    }
    let mut sds = None;
    let mut sii = None;
    let mut sdh = None;
    visit(secure, |a| {
        if a.kind == ATTR_LIST {
            return Err(EOPNOTSUPP);
        }
        if a.kind == DATA && named_as(a, SDS)? {
            if sds.replace(a).is_some() || a.resident || a.flags != 0 {
                return Err(EOPNOTSUPP);
            }
        } else if a.kind == INDEX_ROOT && named_as(a, SII)? {
            if sii.replace(a).is_some() || !a.resident || a.flags != 0 {
                return Err(EIO);
            }
        } else if a.kind == INDEX_ROOT && named_as(a, SDH)? {
            if sdh.replace(a).is_some() || !a.resident || a.flags != 0 {
                return Err(EIO);
            }
        } else if matches!(a.kind, INDEX_ALLOCATION | BITMAP)
            && (named_as(a, SII)? || named_as(a, SDH)?)
        {
            return Err(EOPNOTSUPP);
        }
        Ok(())
    })?;
    let selected = secure_index(sii.ok_or(EIO)?.value()?, id, false)?;
    if secure_index(sdh.ok_or(EIO)?.value()?, id, true)? != selected {
        return Err(EIO);
    }
    let sds = sds.ok_or(EIO)?;
    let (runs, init) = plain_runs(sds, v)?;
    let mirror = selected.offset.checked_add(SDS_HALF).ok_or(OVERFLOW)?;
    if mirror.checked_add(selected.size as u64).ok_or(OVERFLOW)? > init {
        return Err(EIO);
    }
    let value = work.get_mut(..selected.size).ok_or(EINVAL)?;
    runs.read(ctx, v.geometry, selected.offset, value)?;
    if Header::parse(value)? != selected {
        return Err(EIO);
    }
    let sd = value.get(SD_HEADER..).ok_or(EIO)?;
    descriptor(sd)?;
    let mut hash = 0u32;
    for word in sd.chunks_exact(4) {
        hash = hash.rotate_left(3).wrapping_add(u32_at(word, 0)?);
    }
    if hash != selected.hash {
        return Err(EIO);
    }
    // The verified primary is not enough: compare the independent backup
    // including the header (backup offset field is still the primary offset).
    let mut offset = mirror;
    for chunk in value.chunks(MAX_RECORD) {
        let check = record.get_mut(..chunk.len()).ok_or(EIO)?;
        runs.read(ctx, v.geometry, offset, check)?;
        if check != chunk {
            return Err(EIO);
        }
        offset = offset.checked_add(chunk.len() as u64).ok_or(OVERFLOW)?;
    }
    copy_xattr(sd, out)
}

fn query(
    v: &Volume,
    ctx: *mut c_void,
    num: u64,
    seq: u16,
    kind: u32,
    scratch: &mut [u8],
    work: &mut [u8],
    out: Option<&mut [u8]>,
) -> Res<usize> {
    let record = v.record(ctx, num, scratch)?;
    if u16_at(record, 16)? != seq {
        return Err(EIO);
    }
    let (flags, id) = standard(record)?;
    if kind < 2 {
        // Stock system.ntfs_attrib exposes the I30 directory indicator
        // even for legacy SI records without it set; retain all other bits.
        let attrs = flags
            | if u16_at(record, 22)? & 2 != 0 {
                I30_FLAG
            } else {
                0
            };
        return copy_xattr(
            &if kind == 0 {
                attrs.to_le_bytes()
            } else {
                attrs.to_be_bytes()
            },
            out,
        );
    }
    if kind != 2 {
        return Err(EINVAL);
    }
    let mut legacy = None;
    visit(record, |a| {
        if a.kind == ATTR_LIST {
            return Err(EOPNOTSUPP);
        }
        if a.kind == SD_ATTR {
            if a.named || a.flags != 0 || legacy.replace(a).is_some() {
                return Err(EOPNOTSUPP);
            }
        }
        Ok(())
    })?;
    if let Some(a) = legacy {
        if id != 0 {
            return Err(EIO);
        }
        let sd = if a.resident {
            a.value()?
        } else {
            let (runs, size) = plain_runs(a, v)?;
            if size > MAX_SD as u64 {
                return Err(E2BIG);
            }
            let out = work.get_mut(..size as usize).ok_or(EINVAL)?;
            runs.read(ctx, v.geometry, 0, out)?;
            out
        };
        descriptor(sd)?;
        return copy_xattr(sd, out);
    }
    if id == 0 {
        return Err(ENODATA);
    }
    if id < 0x100 {
        return Err(EIO);
    }
    central(v, ctx, id, scratch, work, out)
}

#[no_mangle]
pub(crate) extern "C" fn rntfs_security_workspace_size() -> usize {
    WORK_BYTES
}

#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_security_get(
    ctx: *mut c_void,
    state: *const c_void,
    num: u64,
    seq: u16,
    kind: u32,
    scratch: *mut u8,
    out: *mut u8,
    len: usize,
    work: *mut u8,
    work_len: usize,
) -> i32 {
    if ctx.is_null()
        || scratch.is_null()
        || len > MAX_SD
        || (len != 0 && out.is_null())
        || kind > 2
        || (kind == 2 && (work.is_null() || work_len != WORK_BYTES))
        || (kind < 2 && work_len != 0)
    {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    // C owns independently allocated buffers; all user output is staged in
    // a kernel xattr buffer and copied only after full metadata validation.
    let scratch = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let work = if kind == 2 {
        unsafe { slice::from_raw_parts_mut(work, work_len) }
    } else {
        &mut []
    };
    let output = if len == 0 {
        None
    } else {
        Some(unsafe { slice::from_raw_parts_mut(out, len) })
    };
    match query(v, ctx, num, seq, kind, scratch, work, output) {
        Ok(n) => n as i32,
        Err(e) => e,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn p16(out: &mut [u8], at: usize, n: u16) {
        out[at..at + 2].copy_from_slice(&n.to_le_bytes());
    }
    fn p32(out: &mut [u8], at: usize, n: u32) {
        out[at..at + 4].copy_from_slice(&n.to_le_bytes());
    }
    fn p64(out: &mut [u8], at: usize, n: u64) {
        out[at..at + 8].copy_from_slice(&n.to_le_bytes());
    }
    fn simple(ace_type: u8) -> Vec<u8> {
        let mut v = vec![0; 60];
        v[0] = 1;
        p16(&mut v, 2, 0x8004);
        p32(&mut v, 4, 48);
        p32(&mut v, 8, 48);
        p32(&mut v, 16, 20);
        v[20] = 2;
        p16(&mut v, 22, 28);
        p16(&mut v, 24, 1);
        v[28] = ace_type;
        p16(&mut v, 30, 20);
        p32(&mut v, 32, 0x1f01ff);
        v[36] = 1;
        v[37] = 1;
        v[43] = 5;
        p32(&mut v, 44, 18);
        v.copy_within(36..48, 48);
        v
    }
    #[test]
    fn security_descriptor_sid_ace_offsets_and_null_acl() {
        let v = simple(0);
        assert_eq!(descriptor(&v), Ok(()));
        for ty in [1, 2, 3, 0x11] {
            assert_eq!(descriptor(&simple(ty)), Ok(()));
        }
        assert_eq!(descriptor(&simple(9)), Err(EOPNOTSUPP));
        for (off, n) in [(4, 16), (4, 36), (8, 52), (16, 21), (16, u32::MAX)] {
            let mut raw = v.clone();
            p32(&mut raw, off, n);
            assert!(descriptor(&raw).is_err());
        }
        for off in [37usize, 49] {
            let mut raw = v.clone();
            raw[off] = 16;
            assert_eq!(descriptor(&raw), Err(EIO));
        }
        let mut bad = v.clone();
        p16(&mut bad, 2, 0x8000);
        assert_eq!(descriptor(&bad), Err(EIO));
        let mut bad = v.clone();
        p16(&mut bad, 22, 24);
        assert_eq!(descriptor(&bad), Err(EIO));
        let mut bad = v.clone();
        p16(&mut bad, 24, 2);
        assert_eq!(descriptor(&bad), Err(EIO));
        let mut bad = v.clone();
        p16(&mut bad, 30, 4);
        assert_eq!(descriptor(&bad), Err(EIO));
        let mut null = [0u8; 20];
        null[0] = 1;
        p16(&mut null, 2, 0x8004);
        assert_eq!(descriptor(&null), Ok(()));
        null[0] = 2;
        assert_eq!(descriptor(&null), Err(EOPNOTSUPP));
        let mut output = [0xab; 59];
        assert_eq!(copy_xattr(&v, Some(&mut output)), Err(ERANGE));
        assert!(output.iter().all(|&b| b == 0xab));
        assert_eq!(copy_xattr(&v, None), Ok(60));
    }
    #[test]
    fn security_object_ace_guids_and_bounds() {
        let mut acl = vec![0; 8 + 12 + 32 + 12];
        acl[0] = 4;
        let n = acl.len() as u16;
        p16(&mut acl, 2, n);
        p16(&mut acl, 4, 1);
        acl[8] = 5;
        p16(&mut acl, 10, n - 8);
        p32(&mut acl, 12, 0x20);
        p32(&mut acl, 16, 3);
        acl[52] = 1;
        acl[53] = 1;
        acl[59] = 5;
        p32(&mut acl, 60, 21);
        assert_eq!(acl_size(&acl), Ok(n as usize));
        p32(&mut acl, 16, 7);
        assert_eq!(acl_size(&acl), Err(EOPNOTSUPP));
        p32(&mut acl, 16, 1);
        assert!(acl_size(&acl).is_err());
    }
    fn leaf(id: u32, hash: u32, is_hash: bool) -> Vec<u8> {
        let e = if is_hash { 48 } else { 40 };
        let size = 16 + e + 16;
        let mut v = vec![0; 16 + size];
        p32(&mut v, 4, if is_hash { 0x12 } else { 0x10 });
        p32(&mut v, 8, 4096);
        v[12] = 1;
        p32(&mut v, 16, 16);
        p32(&mut v, 20, size as u32);
        p32(&mut v, 24, size as u32);
        let data = if is_hash { 24 } else { 20 };
        p16(&mut v, 32, data as u16);
        p16(&mut v, 34, 20);
        p16(&mut v, 40, e as u16);
        p16(&mut v, 42, if is_hash { 8 } else { 4 });
        if is_hash {
            p32(&mut v, 48, hash);
            p32(&mut v, 52, id);
            p32(&mut v, 76, 0x00490049);
        } else {
            p32(&mut v, 48, id);
        }
        let data = 32 + data;
        p32(&mut v, data, hash);
        p32(&mut v, data + 4, id);
        p64(&mut v, data + 8, 0x100);
        p32(&mut v, data + 16, 80);
        p16(&mut v, 32 + e + 8, 16);
        p16(&mut v, 32 + e + 12, 2);
        v
    }
    #[test]
    fn security_index_leaf_and_bounds() {
        for hash in [false, true] {
            let raw = leaf(0x102, 0xf80312f0, hash);
            let row = secure_index(&raw, 0x102, hash).unwrap();
            assert_eq!(
                row,
                Header {
                    hash: 0xf80312f0,
                    id: 0x102,
                    offset: 0x100,
                    size: 80
                }
            );
            assert_eq!(secure_index(&raw, 0x103, hash), Err(EIO));
            let mut bad = raw.clone();
            bad[28] = 1;
            assert_eq!(secure_index(&bad, 0x102, hash), Err(EOPNOTSUPP));
            let mut bad = raw.clone();
            p16(&mut bad, 32, 0xffff);
            assert_eq!(secure_index(&bad, 0x102, hash), Err(EIO));
            let mut bad = raw.clone();
            let at = 32 + if hash { 24 } else { 20 };
            p64(&mut bad, at + 8, 0x3fff0);
            assert_eq!(secure_index(&bad, 0x102, hash), Err(EIO));
            for n in 0..raw.len() {
                assert!(secure_index(&raw[..n], 0x102, hash).is_err());
            }
        }
        // Deterministic truncation + mutation exercises every descriptor and
        // leaf field with checked arithmetic; a malformed parser must not panic.
        let sd = simple(0);
        let sii = leaf(0x102, 0xf80312f0, false);
        let mut seed = 0x5ca1ab1eu32;
        for i in 0..4096 {
            let mut a = sd.clone();
            let mut b = sii.clone();
            seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
            let at = seed as usize % a.len();
            a[at] ^= (seed >> 16) as u8;
            seed = seed.wrapping_mul(1664525).wrapping_add(1013904223);
            let at = seed as usize % b.len();
            b[at] ^= (seed >> 16) as u8;
            let _ = descriptor(&a[..if i % 3 == 0 { i % a.len() } else { a.len() }]);
            let _ = secure_index(
                &b[..if i % 3 == 0 { i % b.len() } else { b.len() }],
                0x102,
                false,
            );
        }
    }
}

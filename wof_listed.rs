// SPDX-License-Identifier: GPL-2.0-only
//! Listed WOF subset: all identity metadata and the unnamed VCN0 header
//! remain in their base FILE. DATA extents and the single resident WOF
//! reparse tag may be in extension FILEs.
use super::*;

pub(super) struct Base<'a> {
    pub(super) logical: u64,
    pub(super) unit: Option<u64>,
    allocated: u64,
    pub(super) list: Attr<'a>,
}
fn sparse_header(a: Attr<'_>) -> Res<(u64, u64)> {
    if a.resident
        || a.flags != 0x8000
        || u64_at(a.raw, 16)? != 0
        || u16_at(a.raw, 32)? < 72
        || !matches!(u16_at(a.raw, 34)?, 0 | 4)
        || u64_at(a.raw, 64)? != 0
    {
        return Err(EIO);
    }
    let logical = u64_at(a.raw, 48)?;
    let allocated = u64_at(a.raw, 40)?;
    if logical == 0
        || logical > i64::MAX as u64
        || u64_at(a.raw, 56)? > logical
        || allocated < logical
    {
        return Err(EIO);
    }
    Ok((logical, allocated))
}
pub(super) fn base(record: &[u8]) -> Res<Option<Base<'_>>> {
    let unit = codec(record)?;
    let mut list = None;
    let mut has_point = false;
    visit(record, |a| {
        if a.kind == REPARSE_POINT {
            has_point = true;
        }
        if a.kind == ATTR_LIST {
            if a.named || a.flags != 0 || list.replace(a).is_some() {
                return Err(EIO);
            }
        }
        Ok(())
    })?;
    let Some(list) = list else { return Ok(None) };
    // A non-WOF point in the base is never a candidate for the listed
    // extension-only WOF path. Likewise only an ordinary base file can
    // enter this reader, not a directory or extension record itself.
    if (unit.is_none() && has_point) || u16_at(record, 22)? & 2 != 0 || u64_at(record, 32)? != 0 {
        return Ok(None);
    }
    let mut standard = None;
    visit(record, |a| {
        if a.kind == 0x10 {
            if a.named
                || !a.resident
                || a.flags != 0
                || standard.replace(u32_at(a.value()?, 32)?).is_some()
            {
                return Err(EIO);
            }
        }
        Ok(())
    })?;
    let flags = match standard {
        Some(x) => x,
        None if unit.is_none() => return Ok(None),
        None => return Err(EIO),
    };
    if flags & 0x400 == 0 {
        if unit.is_some() {
            return Err(EIO);
        }
        return Ok(None);
    }
    if flags & 0x4000 != 0 {
        return Err(EIO);
    }
    let mut sparse = None;
    visit(record, |a| {
        if a.kind == FILE_NAME {
            let value = filename_value(a)?;
            if u32_at(value, 56)? & 0x400 != 0 && u32_at(value, 60)? != TAG {
                return Err(EOPNOTSUPP);
            }
        }
        if a.kind == DATA && !a.named && (a.resident || u64_at(a.raw, 16)? == 0) {
            if sparse.replace(sparse_header(a)?).is_some() {
                return Err(EIO);
            }
        }
        Ok(())
    })?;
    let (logical, allocated) = sparse.ok_or(EOPNOTSUPP)?;
    record_nlink(record)?;
    Ok(Some(Base {
        logical,
        unit,
        allocated,
        list,
    }))
}
// Verify every actual non-list attribute in each traversed record has one
// and only one corresponding entry. Named attrs are limited to DATA here;
// extensions are limited to DATA and the single verified REPARSE_POINT,
// and cannot own file identity metadata.
#[inline(never)]
fn verify_record(record: &[u8], list: &[u8], reference: u64, base_ref: u64) -> Res<()> {
    visit(record, |a| {
        if a.kind == ATTR_LIST {
            if reference != base_ref {
                return Err(EIO);
            }
            return Ok(());
        }
        if reference != base_ref && !matches!(a.kind, DATA | REPARSE_POINT) {
            return Err(EOPNOTSUPP);
        }
        let name = if a.named {
            if a.kind != DATA {
                return Err(EOPNOTSUPP);
            }
            let name = named_data_name(a)?;
            let _ = backing_name(name)?;
            name
        } else {
            &[]
        };
        let id = u16_at(a.raw, 14)?;
        let vcn = if a.resident { 0 } else { u64_at(a.raw, 16)? };
        let mut at = 0usize;
        let mut found = false;
        while let Some((e, raw)) = next_named_list_entry(list, &mut at)? {
            if e.reference == reference
                && e.kind == a.kind
                && e.id == id
                && e.vcn == vcn
                && raw == name
            {
                if found {
                    return Err(EIO);
                }
                found = true
            }
        }
        if !found {
            return Err(EIO);
        }
        Ok(())
    })
}
#[inline(never)]
fn read_record(
    v: &Volume,
    ctx: *mut c_void,
    num: u64,
    seq: u16,
    e: ListEntry,
    scratch: &mut [u8],
) -> Res<()> {
    let target = e.reference & REF_MASK;
    let rec = v.raw_record(ctx, target, scratch)?;
    if u16_at(rec, 16)? as u64 != e.reference >> 48 || u16_at(rec, 22)? & 2 != 0 {
        return Err(EIO);
    }
    let parent = u64_at(rec, 32)?;
    if target == num {
        if parent != 0 {
            return Err(EIO);
        }
    } else {
        if parent != (num | ((seq as u64) << 48)) {
            return Err(EIO);
        }
        visit(rec, |a| {
            if a.kind == ATTR_LIST {
                Err(EOPNOTSUPP)
            } else {
                Ok(())
            }
        })?;
    }
    Ok(())
}
#[inline(never)]
fn sparse_extent(v: &Volume, a: Attr<'_>, vcn: u64) -> Res<u64> {
    let off = u16_at(a.raw, 32)? as usize;
    if a.resident
        || a.flags != 0x8000
        || off < if vcn == 0 { 72 } else { 64 }
        || !matches!(u16_at(a.raw, 34)?, 0 | 4)
    {
        return Err(EIO);
    }
    let runs = Runs::decode(a.raw.get(off..).ok_or(EIO)?, v.geometry, true)?;
    let clusters = runs.covered.checked_div(v.geometry.cluster).ok_or(EIO)?;
    if runs.count == 0
        || runs.all()?.iter().any(|r| r.disk != SPARSE)
        || vcn.checked_add(clusters).ok_or(OVERFLOW)?
            != u64_at(a.raw, 24)?.checked_add(1).ok_or(OVERFLOW)?
    {
        return Err(EIO);
    }
    Ok(runs.covered)
}
#[inline(never)]
pub(crate) fn mapping<T: AsRef<[Run]> + AsMut<[Run]>>(
    v: &Volume,
    ctx: *mut c_void,
    num: u64,
    seq: u16,
    scratch: &mut [u8],
    resident: &mut [u8],
    n: usize,
    storage: T,
    capacity_error: i32,
) -> Res<FileMapping<T>> {
    let list = resident.get(..n).ok_or(EIO)?;
    let base_ref = num | ((seq as u64) << 48);
    let r = v.record(ctx, num, scratch)?;
    if u16_at(r, 16)? != seq {
        return Err(EIO);
    }
    let header = base(r)?.ok_or(EIO)?;
    let (logical, base_codec, allocated) = (header.logical, header.unit, header.allocated);
    let mut actual_codec = None;
    verify_record(r, list, base_ref, base_ref)?;
    let mut all = RunStorage::empty(storage);
    let (mut pos, mut entries, mut last_kind) = (0usize, 0usize, 0u32);
    let (mut sparse_bytes, mut packed_meta, mut inline) = (0u64, None, None);
    let (mut unnamed_count, mut packed_count) = (0usize, 0usize);
    while pos < list.len() {
        let start = pos;
        let (e, name) = next_named_list_entry(list, &mut pos)?.ok_or(EIO)?;
        entries = entries.checked_add(1).ok_or(OVERFLOW)?;
        if entries > 128 || e.kind < last_kind || (!name.is_empty() && e.kind != DATA) {
            return Err(EIO);
        }
        let backing = if e.named { backing_name(name)? } else { false };
        last_kind = e.kind;
        if e.reference != base_ref && !matches!(e.kind, DATA | REPARSE_POINT) {
            return Err(EOPNOTSUPP);
        }
        // Every list row is unique, including otherwise unrelated base attrs.
        let mut prior = 0usize;
        let mut seen = e.reference == base_ref;
        while prior < start {
            let (p, raw) = next_named_list_entry(list, &mut prior)?.ok_or(EIO)?;
            if p.kind == DATA && e.kind == DATA && p.vcn == e.vcn && raw == name {
                return Err(EIO);
            }
            if p.reference == e.reference {
                seen = true;
                if p.id == e.id {
                    return Err(EIO);
                }
            }
        }
        read_record(v, ctx, num, seq, e, scratch)?;
        let rec = scratch.get(..v.geometry.record_size).ok_or(EIO)?;
        if !seen {
            verify_record(rec, list, e.reference, base_ref)?
        }
        let a = if e.named {
            listed_named_attr(rec, e, name)?
        } else {
            listed_stream_attr(rec, e)?
        };
        if e.kind == REPARSE_POINT {
            if a.named || !a.resident || a.flags != 0 || e.vcn != 0 {
                return Err(EIO);
            }
            let codec = point_codec(a.value()?)?.ok_or(EOPNOTSUPP)?;
            if actual_codec.replace(codec).is_some() {
                return Err(EIO);
            }
            continue;
        }
        if e.kind != DATA {
            continue;
        }
        if !e.named {
            unnamed_count = unnamed_count.checked_add(1).ok_or(OVERFLOW)?;
            if e.vcn != sparse_bytes.checked_div(v.geometry.cluster).ok_or(EIO)?
                || (e.vcn == 0 && e.reference != base_ref)
            {
                return Err(EIO);
            }
            if e.vcn == 0 && sparse_header(a)? != (logical, allocated) {
                return Err(EIO);
            }
            sparse_bytes = sparse_bytes
                .checked_add(sparse_extent(v, a, e.vcn)?)
                .ok_or(OVERFLOW)?;
            continue;
        }
        // A named stream unrelated to the WOF payload has exact list
        // identity but is not part of this mapping; don't read its runs.
        if !backing {
            continue;
        }
        packed_count = packed_count.checked_add(1).ok_or(OVERFLOW)?;
        if a.flags != 0
            || inline.is_some()
            || e.vcn != all.covered.checked_div(v.geometry.cluster).ok_or(EIO)?
        {
            return Err(EIO);
        }
        if a.resident {
            if packed_count != 1 || e.vcn != 0 {
                return Err(EIO);
            }
            inline = Some((e, a.value()?.len()));
            continue;
        }
        if u16_at(a.raw, 34)? != 0 {
            return Err(EIO);
        }
        let off = u16_at(a.raw, 32)? as usize;
        if off < 64 {
            return Err(EIO);
        }
        if e.vcn == 0 {
            if packed_meta.is_some() {
                return Err(EIO);
            }
            let size = u64_at(a.raw, 48)?;
            let alloc = u64_at(a.raw, 40)?;
            if size == 0 || size != u64_at(a.raw, 56)? || size > alloc {
                return Err(EIO);
            }
            packed_meta = Some((size, alloc));
        }
        let prev = all.covered;
        all.append_encoded(
            a.raw.get(off..).ok_or(EIO)?,
            v.geometry,
            false,
            true,
            capacity_error,
        )?;
        let clusters = all
            .covered
            .checked_sub(prev)
            .ok_or(EIO)?
            .checked_div(v.geometry.cluster)
            .ok_or(EIO)?;
        if clusters == 0
            || e.vcn.checked_add(clusters).ok_or(OVERFLOW)?
                != u64_at(a.raw, 24)?.checked_add(1).ok_or(OVERFLOW)?
        {
            return Err(EIO);
        }
    }
    if unnamed_count == 0 || sparse_bytes != allocated || packed_count == 0 {
        return Err(EIO);
    }
    let (packed, resident_len) = if let Some((e, expect)) = inline {
        if packed_meta.is_some() || all.count != 0 {
            return Err(EIO);
        }
        read_record(v, ctx, num, seq, e, scratch)?;
        let a = listed_named_attr(scratch.get(..v.geometry.record_size).ok_or(EIO)?, e, STREAM)?;
        let raw = a.value()?;
        if raw.len() != expect {
            return Err(EIO);
        }
        resident
            .get_mut(..raw.len())
            .ok_or(EIO)?
            .copy_from_slice(raw);
        (expect as u64, Some(expect))
    } else {
        let (size, alloc) = packed_meta.ok_or(EIO)?;
        if all.covered != alloc || all.count == 0 {
            return Err(EIO);
        }
        (size, None)
    };
    let unit = actual_codec.ok_or(EIO)?;
    if base_codec.is_some_and(|c| c != unit) {
        return Err(EIO);
    }
    Meta::new(logical, unit, packed)?;
    Ok(FileMapping {
        size: logical,
        initialized: logical,
        resident_len,
        runs: all,
        compression_unit: unit,
        listed: true,
        wof: Some(packed),
    })
}

#[cfg(test)]
mod tests {
    use super::*;
    fn candidate(flags: u16, base_ref: u64, point: bool) -> Vec<u8> {
        let mut r = vec![0u8; 256];
        r[..4].copy_from_slice(b"FILE");
        r[20..22].copy_from_slice(&48u16.to_le_bytes());
        r[22..24].copy_from_slice(&flags.to_le_bytes());
        r[32..40].copy_from_slice(&base_ref.to_le_bytes());
        fn attr(r: &mut [u8], p: usize, kind: u32, value: &[u8]) -> usize {
            let len = (24 + value.len() + 7) & !7;
            r[p..p + 4].copy_from_slice(&kind.to_le_bytes());
            r[p + 4..p + 8].copy_from_slice(&(len as u32).to_le_bytes());
            r[p + 16..p + 20].copy_from_slice(&(value.len() as u32).to_le_bytes());
            r[p + 20..p + 22].copy_from_slice(&24u16.to_le_bytes());
            r[p + 24..p + 24 + value.len()].copy_from_slice(value);
            p + len
        }
        let mut std = [0u8; 40];
        std[32..36].copy_from_slice(&0x400u32.to_le_bytes());
        let p = attr(&mut r, 48, 0x10, &std);
        let mut p = attr(&mut r, p, ATTR_LIST, &[]);
        if point {
            p = attr(&mut r, p, REPARSE_POINT, &[0x0c, 0, 0, 0xa0, 0, 0, 0, 0]);
        }
        r[p..p + 4].copy_from_slice(&END_ATTR.to_le_bytes());
        r[24..28].copy_from_slice(&((p + 4) as u32).to_le_bytes());
        r
    }
    #[test]
    fn unrelated_base_points_directories_and_extensions_are_not_wof_candidates() {
        assert!(base(&candidate(1, 0, true)).unwrap().is_none());
        assert!(base(&candidate(3, 0, false)).unwrap().is_none());
        assert!(base(&candidate(1, 24 | (1u64 << 48), false))
            .unwrap()
            .is_none());
        // An ordinary base file marked reparse but missing its sparse VCN0
        // header is an unsupported candidate, not an ordinary zero stream.
        assert!(base(&candidate(1, 0, false)).is_err());
    }
}

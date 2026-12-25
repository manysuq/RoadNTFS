// SPDX-License-Identifier: GPL-2.0-only
//! Read-only WOF file-provider system-compressed regular files. Only the
//! file's own validated WofCompressedData stream is read. WIM providers,
//! path/device reparse points and unsupported codecs are refused.
//! Format refs: MS FILE_PROVIDER_EXTERNAL_INFO_V0/V1; Eric Biggers' GPL
//! ntfs-3g-system-compression (chunk offset table layout).
use super::*;
#[path = "wof_listed.rs"]
mod listed;
use listed::base as listed_base;
pub(crate) fn list_attr(record: &[u8]) -> Res<Option<Attr<'_>>> {
    Ok(listed_base(record)?.map(|b| b.list))
}
pub(crate) use listed::mapping as mapping_listed;
const TAG: u32 = 0x80000017;
const STREAM: &[u8] = b"W\0o\0f\0C\0o\0m\0p\0r\0e\0s\0s\0e\0d\0D\0a\0t\0a\0";
// The authoritative packed stream has the canonical name. Clearly
// unrelated ADS can coexist, but never accept a possible case-alias as a
// second backing stream. ASCII folding is fixed; conservatively refuse a
// non-ASCII same-length potential alias if every other code unit agrees.
// No unrelated stream data are read or exposed.
fn backing_name(name: &[u8]) -> Res<bool> {
    if name == STREAM {
        return Ok(true);
    }
    if name.len() != STREAM.len() {
        return Ok(false);
    }
    for (a, b) in name.chunks_exact(2).zip(STREAM.chunks_exact(2)) {
        let a = u16_at(a, 0)?;
        let b = u16_at(b, 0)?;
        if a < 128 && (a as u8).to_ascii_lowercase() != (b as u8).to_ascii_lowercase() {
            return Ok(false);
        }
    }
    Err(EOPNOTSUPP)
}
const MAX_CHUNKS: u64 = 1 << 20; // bounded inode-open table validation
struct Parts<'a> {
    logical: u64,
    unit: u64,
    packed: u64,
    unnamed: Attr<'a>,
    stream: Attr<'a>,
}
fn codec(record: &[u8]) -> Res<Option<u64>> {
    let mut point = None;
    visit(record, |a| {
        if a.kind == REPARSE_POINT {
            if point.is_some() || a.named || !a.resident || a.flags != 0 {
                return Err(EOPNOTSUPP);
            }
            point = Some(a.value()?);
        }
        Ok(())
    })?;
    let Some(point) = point else {
        return Ok(None);
    };
    let unit = point_codec(point)?;
    if unit.is_some() && (u16_at(record, 22)? & 2 != 0 || u64_at(record, 32)? != 0) {
        return Err(EOPNOTSUPP);
    }
    Ok(unit)
}
fn point_codec(point: &[u8]) -> Res<Option<u64>> {
    if u32_at(point, 0)? != TAG {
        return Ok(None);
    }
    let payload = u16_at(point, 4)? as usize;
    if !matches!(payload, 16 | 20)
        || payload.checked_add(8).ok_or(OVERFLOW)? != point.len()
        || u16_at(point, 6)? != 0
    {
        return Err(EIO);
    }
    // Only the embedded file provider, not an external WIM location.
    if u32_at(point, 8)? != 1
        || u32_at(point, 12)? != 2
        || u32_at(point, 16)? != 1
        || (payload == 20 && u32_at(point, 24)? != 0)
    {
        return Err(EOPNOTSUPP);
    }
    let unit = match u32_at(point, 20)? {
        0 => 4096,
        1 => 32768,
        2 => 8192,
        3 => 16384,
        _ => return Err(EOPNOTSUPP),
    };
    Ok(Some(unit))
}
fn parts(record: &[u8]) -> Res<Option<Parts<'_>>> {
    let Some(unit) = codec(record)? else {
        return Ok(None);
    };
    let (mut unnamed, mut stream, mut standard) = (None, None, None);
    visit(record, |a| {
        if a.kind == ATTR_LIST {
            return Err(EOPNOTSUPP);
        }
        if a.kind == 0x10 {
            if a.named
                || !a.resident
                || a.flags != 0
                || standard.replace(u32_at(a.value()?, 32)?).is_some()
            {
                return Err(EIO);
            }
        }
        if a.kind == FILE_NAME {
            let val = filename_value(a)?;
            // Native tools may leave duplicate FILE_NAME/I30 attributes
            // stale. If the reparse flag/detail is present, it must agree.
            if u32_at(val, 56)? & 0x400 != 0 && u32_at(val, 60)? != TAG {
                return Err(EIO);
            }
        }
        if a.kind == DATA {
            if !a.named {
                if unnamed.replace(a).is_some() {
                    return Err(EIO);
                }
            } else if backing_name(named_data_name(a)?)? {
                if stream.replace(a).is_some() {
                    return Err(EIO);
                }
            }
        }
        Ok(())
    })?;
    let flags = standard.ok_or(EIO)?;
    if flags & 0x400 == 0 || flags & 0x4000 != 0 {
        return Err(EIO);
    }
    let unnamed = unnamed.ok_or(EIO)?;
    let stream = stream.ok_or(EIO)?;
    if unnamed.resident
        || unnamed.flags != 0x8000
        || u16_at(unnamed.raw, 32)? < 72
        || !matches!(u16_at(unnamed.raw, 34)?, 0 | 4)
        || u64_at(unnamed.raw, 64)? != 0
    {
        return Err(EIO);
    }
    let logical = u64_at(unnamed.raw, 48)?;
    if logical == 0 || logical > i64::MAX as u64 || u64_at(unnamed.raw, 56)? > logical {
        return Err(EIO);
    }
    if stream.flags != 0 {
        return Err(EOPNOTSUPP);
    }
    let packed = if stream.resident {
        stream.value()?.len() as u64
    } else {
        let n = u64_at(stream.raw, 48)?;
        if n != u64_at(stream.raw, 56)? || u16_at(stream.raw, 34)? != 0 {
            return Err(EIO);
        }
        n
    };
    Meta::new(logical, unit, packed)?;
    Ok(Some(Parts {
        logical,
        unit,
        packed,
        unnamed,
        stream,
    }))
}
#[inline(never)]
pub(crate) fn file_info(record: &[u8]) -> Res<Option<FileInfo>> {
    let logical = if let Some(base) = listed_base(record)? {
        base.logical
    } else if let Some(p) = parts(record)? {
        p.logical
    } else {
        return Ok(None);
    };
    let times = standard_times(record)?;
    Ok(Some(FileInfo {
        size: logical,
        sequence: u16_at(record, 16)?,
        directory: 0,
        reserved: [0, times.valid, 0],
        nlink: record_nlink(record)?,
        times: times.ticks,
    }))
}
#[inline(never)]
pub(crate) fn mapping<T: AsRef<[Run]> + AsMut<[Run]>>(
    v: &Volume,
    seq: u16,
    record: &[u8],
    resident: &mut [u8],
    storage: T,
    capacity_error: i32,
) -> Res<FileMapping<T>> {
    let p = parts(record)?.ok_or(EOPNOTSUPP)?;
    if u16_at(record, 16)? != seq {
        return Err(EIO);
    }
    // Authoritative unnamed stream must be entirely sparse. Never read
    // its zero data, or reinterpret any ordinary allocated data as WOF.
    let (sparse, size, init) = p.unnamed.nonresident(v.geometry, true)?;
    if size != p.logical
        || init > size
        || sparse.covered != u64_at(p.unnamed.raw, 40)?
        || sparse.count == 0
        || sparse.all()?.iter().any(|r| r.disk != SPARSE)
    {
        return Err(EIO);
    }
    let mut runs = RunStorage::empty(storage);
    let resident_len = if p.stream.resident {
        let raw = p.stream.value()?;
        resident
            .get_mut(..raw.len())
            .ok_or(EIO)?
            .copy_from_slice(raw);
        Some(raw.len())
    } else {
        if u64_at(p.stream.raw, 16)? != 0 {
            return Err(EOPNOTSUPP);
        }
        let off = u16_at(p.stream.raw, 32)? as usize;
        if off < 64 {
            return Err(EIO);
        }
        runs.append_encoded(
            p.stream.raw.get(off..).ok_or(EIO)?,
            v.geometry,
            false,
            true,
            capacity_error,
        )?;
        if runs.count == 0
            || runs.covered != u64_at(p.stream.raw, 40)?
            || p.packed > runs.covered
            || u64_at(p.stream.raw, 24)?.checked_add(1)
                != Some(runs.covered.checked_div(v.geometry.cluster).ok_or(EIO)?)
        {
            return Err(EIO);
        }
        None
    };
    Ok(FileMapping {
        size: p.logical,
        initialized: p.logical,
        resident_len,
        runs,
        compression_unit: p.unit,
        listed: false,
        wof: Some(p.packed),
    })
}
#[derive(Clone, Copy)]
struct Meta {
    logical: u64,
    unit: u64,
    packed: u64,
    chunks: u64,
    width: u64,
    table: u64,
    payload: u64,
}
impl Meta {
    fn new(logical: u64, unit: u64, packed: u64) -> Res<Self> {
        if !matches!(unit, 4096 | 8192 | 16384 | 32768) || logical == 0 {
            return Err(EOPNOTSUPP);
        }
        let chunks = logical
            .checked_add(unit.checked_sub(1).ok_or(EIO)?)
            .ok_or(OVERFLOW)?
            .checked_div(unit)
            .ok_or(EIO)?;
        if chunks == 0 || chunks > MAX_CHUNKS {
            return Err(EOPNOTSUPP);
        }
        let width = if logical >= 1u64 << 32 { 8 } else { 4 };
        let table = chunks
            .checked_sub(1)
            .and_then(|n| n.checked_mul(width))
            .ok_or(OVERFLOW)?;
        let payload = packed.checked_sub(table).ok_or(EIO)?;
        if payload == 0 || payload > logical {
            return Err(EIO);
        }
        Ok(Self {
            logical,
            unit,
            packed,
            chunks,
            width,
            table,
            payload,
        })
    }
    fn required(self, index: u64) -> Res<u64> {
        if index >= self.chunks {
            return Err(EIO);
        }
        let start = index.checked_mul(self.unit).ok_or(OVERFLOW)?;
        Ok(self.logical.checked_sub(start).ok_or(EIO)?.min(self.unit))
    }
    fn valid_len(self, index: u64, len: u64) -> Res<()> {
        let required = self.required(index)?;
        if len == 0
            || len > required
            || (len < required && len < if self.unit == 32768 { 2 } else { 258 })
        {
            return Err(EIO);
        }
        Ok(())
    }
    fn parse_offset(self, raw: &[u8]) -> Res<u64> {
        if self.width == 4 {
            Ok(u64::from(u32_at(raw, 0)?))
        } else {
            u64_at(raw, 0)
        }
    }
}
fn read_source<T: AsRef<[Run]>>(
    v: &Volume,
    ctx: *mut c_void,
    map: &FileMapping<T>,
    meta: Meta,
    off: u64,
    out: &mut [u8],
    resident: Option<&[u8]>,
) -> Res<()> {
    if off.checked_add(out.len() as u64).ok_or(OVERFLOW)? > meta.packed {
        return Err(EIO);
    }
    if let Some(len) = map.resident_len {
        if len as u64 != meta.packed {
            return Err(EIO);
        }
        out.copy_from_slice(bytes(
            resident.ok_or(EIO)?.get(..len).ok_or(EIO)?,
            usize::try_from(off).map_err(|_| OVERFLOW)?,
            out.len(),
        )?);
        Ok(())
    } else {
        let mut pos = off;
        let mut output = out;
        for r in map.runs.from_offset(pos)? {
            if output.is_empty() {
                break;
            }
            let end = r.logical.checked_add(r.bytes).ok_or(OVERFLOW)?;
            if pos >= end {
                continue;
            }
            if pos < r.logical || r.disk == SPARSE {
                return Err(EIO);
            }
            let n = (end - pos).min(output.len() as u64) as usize;
            let (part, rest) = output.split_at_mut(n);
            let disk = r.disk.checked_add(pos - r.logical).ok_or(OVERFLOW)?;
            if disk.checked_add(n as u64).ok_or(OVERFLOW)? > v.geometry.volume_bytes {
                return Err(EIO);
            }
            // SAFETY: C receives a live superblock, a validated physical
            // packed-stream subrange and an exclusive kernel destination.
            let rc = unsafe { rntfs_read_disk_packed(ctx, disk, part.as_mut_ptr(), n) };
            if rc != 0 {
                return Err(if rc < 0 { rc } else { EIO });
            }
            output = rest;
            pos = pos.checked_add(n as u64).ok_or(OVERFLOW)?;
        }
        if output.is_empty() {
            Ok(())
        } else {
            Err(EIO)
        }
    }
}
#[inline(never)]
pub(crate) fn validate_table<T: AsRef<[Run]>>(
    v: &Volume,
    ctx: *mut c_void,
    map: &FileMapping<T>,
    resident: Option<&[u8]>,
    scratch: &mut [u8],
) -> Res<()> {
    let meta = Meta::new(map.size, map.compression_unit, map.wof.ok_or(EIO)?)?;
    let step = (scratch.len() as u64)
        .checked_div(meta.width)
        .and_then(|n| n.checked_mul(meta.width))
        .ok_or(EIO)?;
    if step == 0 {
        return Err(EIO);
    }
    let (mut off, mut index, mut previous) = (0u64, 0u64, 0u64);
    while off < meta.table {
        let n = meta.table.checked_sub(off).ok_or(EIO)?.min(step);
        let dest = scratch
            .get_mut(..usize::try_from(n).map_err(|_| OVERFLOW)?)
            .ok_or(EIO)?;
        read_source(v, ctx, map, meta, off, dest, resident)?;
        for row in dest.chunks_exact(meta.width as usize) {
            let next = meta.parse_offset(row)?;
            if next > meta.payload {
                return Err(EIO);
            }
            meta.valid_len(index, next.checked_sub(previous).ok_or(EIO)?)?;
            previous = next;
            index = index.checked_add(1).ok_or(OVERFLOW)?;
        }
        off = off.checked_add(n).ok_or(OVERFLOW)?;
    }
    if index.checked_add(1).ok_or(OVERFLOW)? != meta.chunks {
        return Err(EIO);
    }
    meta.valid_len(index, meta.payload.checked_sub(previous).ok_or(EIO)?)
}
const _: () = {
    assert!(core::mem::size_of::<xpress::Workspace>() <= 4096);
    assert!(core::mem::size_of::<lzx::Workspace>() <= 4096);
};
pub(crate) enum CodecWorkspace<'a> {
    Xpress(&'a mut xpress::Workspace),
    Lzx(&'a mut lzx::Workspace),
}
impl CodecWorkspace<'_> {
    fn decode(&mut self, unit: u64, input: &[u8], output: &mut [u8]) -> Res<()> {
        match self {
            Self::Xpress(work) if matches!(unit, 4096 | 8192 | 16384) => {
                xpress::decode(input, output, work)
            }
            Self::Lzx(work) if unit == 32768 => lzx::decode(input, output, work),
            _ => Err(EINVAL),
        }
    }
}
/// Optional per-inode read-only offset-table cache. Zeroed storage is
/// valid; a page is published only after a complete verified source read.
pub(crate) struct TableCache {
    start: u64,
    valid: usize,
    bytes: [u8; 4096],
}
const _: () = assert!(core::mem::size_of::<TableCache>() <= 8192);
fn boundary<T: AsRef<[Run]>>(
    v: &Volume,
    ctx: *mut c_void,
    map: &FileMapping<T>,
    m: Meta,
    index: u64,
    resident: Option<&[u8]>,
    cache: Option<&mut TableCache>,
) -> Res<u64> {
    if index == 0 {
        return Ok(0);
    }
    if index == m.chunks {
        return Ok(m.payload);
    }
    if index > m.chunks {
        return Err(EIO);
    }
    let at = index
        .checked_sub(1)
        .and_then(|n| n.checked_mul(m.width))
        .ok_or(OVERFLOW)?;
    let n = if let Some(cache) = cache {
        let start = at
            .checked_div(4096)
            .and_then(|v| v.checked_mul(4096))
            .ok_or(EIO)?;
        let rel = usize::try_from(at.checked_sub(start).ok_or(EIO)?).map_err(|_| OVERFLOW)?;
        let width = m.width as usize;
        let need = rel.checked_add(width).ok_or(OVERFLOW)?;
        if cache.valid < need || cache.start != start {
            cache.valid = 0;
            let len = usize::try_from(m.table.checked_sub(start).ok_or(EIO)?.min(4096))
                .map_err(|_| OVERFLOW)?;
            let target = cache.bytes.get_mut(..len).ok_or(EIO)?;
            read_source(v, ctx, map, m, start, target, resident)?;
            cache.start = start;
            cache.valid = len;
        }
        m.parse_offset(bytes(
            cache.bytes.get(..cache.valid).ok_or(EIO)?,
            rel,
            width,
        )?)?
    } else {
        let mut raw = [0u8; 8];
        let dest = raw.get_mut(..m.width as usize).ok_or(EIO)?;
        read_source(v, ctx, map, m, at, dest, resident)?;
        m.parse_offset(dest)?
    };
    if n > m.payload {
        return Err(EIO);
    }
    Ok(n)
}
#[inline(never)]
fn load_chunk<T: AsRef<[Run]>>(
    v: &Volume,
    ctx: *mut c_void,
    map: &FileMapping<T>,
    m: Meta,
    index: u64,
    scratch: &mut [u8],
    unit_buf: &mut [u8],
    cached: &mut u64,
    resident: Option<&[u8]>,
    workspace: Option<&mut CodecWorkspace<'_>>,
    mut offsets: Option<&mut TableCache>,
) -> Res<usize> {
    let base = index.checked_mul(m.unit).ok_or(OVERFLOW)?;
    let req = m.required(index)?;
    if *cached != base {
        *cached = u64::MAX;
        let start = boundary(v, ctx, map, m, index, resident, offsets.as_deref_mut())?;
        let end = boundary(
            v,
            ctx,
            map,
            m,
            index.checked_add(1).ok_or(OVERFLOW)?,
            resident,
            offsets,
        )?;
        let len = end.checked_sub(start).ok_or(EIO)?;
        m.valid_len(index, len)?;
        let physical = m.table.checked_add(start).ok_or(OVERFLOW)?;
        unit_buf.fill(0);
        let output = unit_buf.get_mut(..req as usize).ok_or(EIO)?;
        if len == req {
            read_source(v, ctx, map, m, physical, output, resident)?;
        } else {
            let input = scratch.get_mut(..len as usize).ok_or(EIO)?;
            read_source(v, ctx, map, m, physical, input, resident)?;
            workspace.ok_or(EINVAL)?.decode(m.unit, input, output)?;
        }
        *cached = base;
    }
    Ok(req as usize)
}
/// Fill exactly one aligned compression unit into the inode-owned decode
/// buffer. This permits copying directly into the locked full-size folio,
/// without aliasing the decoder's scratch or copying via a 4KiB staging area.
#[inline(never)]
pub(crate) fn read_unit<T: AsRef<[Run]>>(
    v: &Volume,
    ctx: *mut c_void,
    map: &FileMapping<T>,
    base: u64,
    scratch: &mut [u8],
    unit_buf: &mut [u8],
    cached: &mut u64,
    resident: Option<&[u8]>,
    workspace: Option<&mut CodecWorkspace<'_>>,
    offsets: Option<&mut TableCache>,
) -> Res<usize> {
    let m = Meta::new(map.size, map.compression_unit, map.wof.ok_or(EIO)?)?;
    if scratch.len() != m.unit as usize
        || unit_buf.len() != m.unit as usize
        || base.checked_rem(m.unit).ok_or(EIO)? != 0
    {
        return Err(EINVAL);
    }
    if base >= map.size {
        *cached = u64::MAX;
        unit_buf.fill(0);
        return Ok(0);
    }
    load_chunk(
        v,
        ctx,
        map,
        m,
        base.checked_div(m.unit).ok_or(EIO)?,
        scratch,
        unit_buf,
        cached,
        resident,
        workspace,
        offsets,
    )
}
#[inline(never)]
pub(crate) fn read<T: AsRef<[Run]>>(
    v: &Volume,
    ctx: *mut c_void,
    map: &FileMapping<T>,
    off: u64,
    out: &mut [u8],
    scratch: &mut [u8],
    unit_buf: &mut [u8],
    cached: &mut u64,
    resident: Option<&[u8]>,
    mut workspace: Option<&mut CodecWorkspace<'_>>,
    mut offsets: Option<&mut TableCache>,
) -> Res<usize> {
    let m = Meta::new(map.size, map.compression_unit, map.wof.ok_or(EIO)?)?;
    if scratch.len() != m.unit as usize || unit_buf.len() != m.unit as usize {
        return Err(EINVAL);
    }
    let n = map.size.saturating_sub(off).min(out.len() as u64) as usize;
    let mut out = out.get_mut(..n).ok_or(EIO)?;
    let mut pos = off;
    while !out.is_empty() {
        let index = pos.checked_div(m.unit).ok_or(EIO)?;
        let base = index.checked_mul(m.unit).ok_or(OVERFLOW)?;
        let req = load_chunk(
            v,
            ctx,
            map,
            m,
            index,
            scratch,
            unit_buf,
            cached,
            resident,
            workspace.as_deref_mut(),
            offsets.as_deref_mut(),
        )?;
        let relative = pos.checked_sub(base).ok_or(EIO)? as usize;
        let take = req.checked_sub(relative).ok_or(EIO)?.min(out.len());
        if take == 0 {
            return Err(EIO);
        }
        let (part, rest) = out.split_at_mut(take);
        part.copy_from_slice(bytes(unit_buf, relative, take)?);
        out = rest;
        pos = pos.checked_add(take as u64).ok_or(OVERFLOW)?;
    }
    Ok(n)
}

#[inline(never)]
pub(crate) fn prefetch<T: AsRef<[Run]>>(
    v: &Volume,
    ctx: *mut c_void,
    map: &FileMapping<T>,
    off: u64,
    len: usize,
    mut offsets: Option<&mut TableCache>,
) -> Res<()> {
    if map.resident_len.is_some() || off >= map.size || len == 0 {
        return Ok(());
    }
    let m = Meta::new(map.size, map.compression_unit, map.wof.ok_or(EIO)?)?;
    let end = off
        .checked_add(len.min(256 * 1024) as u64)
        .ok_or(OVERFLOW)?
        .min(map.size);
    let first = off.checked_div(m.unit).ok_or(EIO)?;
    let last = end
        .checked_sub(1)
        .ok_or(EIO)?
        .checked_div(m.unit)
        .and_then(|i| i.checked_add(1))
        .ok_or(EIO)?;
    let a = boundary(v, ctx, map, m, first, None, offsets.as_deref_mut())?;
    let b = boundary(v, ctx, map, m, last, None, offsets)?;
    if b <= a || b - a > 320 * 1024 {
        return Err(EIO);
    }
    let start = m.table.checked_add(a).ok_or(OVERFLOW)?;
    let stop = m.table.checked_add(b).ok_or(OVERFLOW)?;
    if stop > m.packed {
        return Err(EIO);
    }
    for r in map.runs.from_offset(start)? {
        if r.logical >= stop {
            break;
        }
        if r.disk == SPARSE {
            return Err(EIO);
        }
        let end = r.logical.checked_add(r.bytes).ok_or(OVERFLOW)?;
        let lo = start.max(r.logical);
        let hi = stop.min(end);
        if lo < hi {
            let disk = r.disk.checked_add(lo - r.logical).ok_or(OVERFLOW)?;
            let n = hi - lo;
            if disk.checked_add(n).ok_or(OVERFLOW)? > v.geometry.volume_bytes {
                return Err(EIO);
            }
            // SAFETY: read-only queueing of bounded mapped source range.
            unsafe { rntfs_readahead_packed(ctx, disk, n as usize) };
        }
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn exact_backing_name_and_conservative_alias_refusal() {
        fn utf(s: &str) -> Vec<u8> {
            s.encode_utf16().flat_map(u16::to_le_bytes).collect()
        }
        assert_eq!(backing_name(STREAM), Ok(true));
        assert_eq!(backing_name(&utf("Zone.Identifier")), Ok(false));
        assert_eq!(backing_name(&utf("Notes")), Ok(false));
        assert!(backing_name(&utf("wofCompressedData")).is_err());
        assert!(backing_name(&utf("WofCompreſsedData")).is_err());
    }
    #[test]
    fn bounded_wof_table_geometry_and_lengths() {
        let small = Meta::new(1, 4096, 1).unwrap();
        assert_eq!(
            (small.chunks, small.table, small.width, small.payload),
            (1, 0, 4, 1)
        );
        assert_eq!(small.valid_len(0, 1), Ok(()));
        assert!(small.valid_len(0, 0).is_err());
        let m = Meta::new(4097, 4096, 4 + 263 + 1).unwrap();
        assert_eq!(m.table, 4);
        assert_eq!(m.required(0), Ok(4096));
        assert_eq!(m.required(1), Ok(1));
        assert_eq!(m.valid_len(0, 263), Ok(()));
        assert!(m.valid_len(0, 257).is_err());
        assert!(m.valid_len(0, 4097).is_err());
        assert!(m.valid_len(1, 2).is_err());
        let large = Meta::new((1u64 << 32) + 123, 16384, 262144 * 8 + 262144 * 263 + 123).unwrap();
        assert_eq!(
            (large.chunks, large.width, large.table),
            (262145, 8, 2097152)
        );
        assert_eq!(large.required(262144), Ok(123));
        assert!(large.required(262145).is_err());
        for (size, unit, packed) in [
            (0, 4096, 1),
            (u64::MAX, 4096, 1),
            (4096, 65536, 1),
            (4097, 4096, 3),
            (4096, 4096, 4097),
            ((MAX_CHUNKS + 1) * 4096, 4096, 1),
        ] {
            assert!(Meta::new(size, unit, packed).is_err());
        }
    }
}

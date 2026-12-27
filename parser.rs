// SPDX-License-Identifier: GPL-2.0-only
//! Bounded NTFS 3.1 reader and experimental overwrite-only mapping verifier for a kernel block-device reader.
//! No allocations, raw on-disk casts or user pointers in the parsing code.
#![allow(missing_docs)]

use core::{ffi::c_void, mem::size_of, slice};
mod journal;
#[path="arena_redo.rs"]
mod redo;
#[cfg(test)]
#[path="packed_redo.rs"]
mod redo_packed_reference;
#[cfg(test)]
#[path="redo.rs"]
mod redo_legacy;
mod lznt1;
mod namespace;
mod security;

const EIO: i32 = -5;
const E2BIG: i32 = -7;
const ENOENT: i32 = -2;
const EINVAL: i32 = -22;
const EOPNOTSUPP: i32 = -95;
const OVERFLOW: i32 = -75;
const EUCLEAN: i32 = -117;
const MAX_RECORD: usize = 4096;
const MAX_BULK_IO: usize = 128 * 1024;
const MAX_RUNS: usize = 32;
// The writer retains its original fixed retirement bitmap and bounded
// full-MFT ownership scan. RO lookup addresses checked records directly,
// with no per-record memory reservation; cap it separately at the maximum
// initialized bitmap size supported by statfs (128 MiB of bits).
const MAX_RECORDS: u64 = 65_536;
const MAX_RO_RECORDS: u64 = 1 << 30;
const ATTR_LIST: u32 = 0x20;
const FILE_NAME: u32 = 0x30;
const DATA: u32 = 0x80;
const VOLUME_INFORMATION: u32 = 0x70;
const REPARSE_POINT: u32 = 0xc0;
const INDEX_ROOT: u32 = 0x90;
const INDEX_ALLOCATION: u32 = 0xa0;
const BITMAP: u32 = 0xb0;
const END_ATTR: u32 = 0xffff_ffff;
const SPARSE: u64 = u64::MAX;
const REF_MASK: u64 = (1u64 << 48) - 1;
type Res<T> = Result<T, i32>;

extern "C" {
    // C owns the superblock/reader context; this callback copies kernel bytes only.
    fn rntfs_read_disk(ctx: *mut c_void, offset: u64, buf: *mut u8, len: usize) -> i32;
    fn rntfs_read_disk_bulk(ctx: *mut c_void, offset: u64, buf: *mut u8, len: usize) -> i32;
    #[cfg(not(test))]
    fn rntfs_read_disk_blocks(
        ctx: *mut c_void,
        plan: *const u64,
        count: usize,
        buf: *mut u8,
    ) -> i32;
    #[cfg(not(test))]
    fn rntfs_write_disk_blocks(
        ctx: *mut c_void,
        plan: *const u64,
        count: usize,
        buf: *const u8,
    ) -> i32;
    #[cfg(not(test))]
    fn rntfs_write_disk_run(ctx: *mut c_void, offset: u64, buf: *const u8, len: usize) -> i32;
    #[cfg(not(test))]
    fn rntfs_write_arena_extent(ctx:*mut c_void, off:u64, data:*const u8, len:usize, wal:u32)->i32;
    #[cfg(not(test))]
    fn rntfs_write_disk_raw(ctx: *mut c_void, offset: u64, buf: *const u8, len: usize) -> i32;
    #[cfg(not(test))]
    fn rntfs_flush_disk(ctx: *mut c_void) -> i32;
    fn rntfs_read_disk_window(
        ctx: *mut c_void,
        offset: u64,
        buf: *mut u8,
        len: usize,
        window: usize,
    ) -> i32;
    fn rntfs_readahead_disk(ctx: *mut c_void, offset: u64, len: usize);
    fn rntfs_emit_index(
        ctx: *mut c_void,
        record: u64,
        name: *const u8,
        len: usize,
        directory: u8,
    ) -> i32;
}

fn bytes(b: &[u8], at: usize, n: usize) -> Res<&[u8]> {
    b.get(at..at.checked_add(n).ok_or(OVERFLOW)?).ok_or(EIO)
}
fn u16_at(b: &[u8], at: usize) -> Res<u16> {
    Ok(u16::from_le_bytes(
        bytes(b, at, 2)?.try_into().map_err(|_| EIO)?,
    ))
}
fn u32_at(b: &[u8], at: usize) -> Res<u32> {
    Ok(u32::from_le_bytes(
        bytes(b, at, 4)?.try_into().map_err(|_| EIO)?,
    ))
}
fn u64_at(b: &[u8], at: usize) -> Res<u64> {
    Ok(u64::from_le_bytes(
        bytes(b, at, 8)?.try_into().map_err(|_| EIO)?,
    ))
}

#[derive(Clone, Copy)]
struct Geometry {
    volume_bytes: u64,
    sector: u64,
    cluster: u64,
    record_size: usize,
    mft_offset: u64,
    serial: u64,
}
impl Geometry {
    fn parse(boot: &[u8], disk_size: u64) -> Res<Self> {
        if bytes(boot, 3, 8)? != b"NTFS    " || bytes(boot, 510, 2)? != [0x55, 0xaa] {
            return Err(EINVAL);
        }
        let sector = u16_at(boot, 11)? as u64;
        // Native NTFS uses a fixed 512-byte update-sequence stride even
        // with 1K/2K/4K BPB logical sectors. Larger geometries are RO-only.
        if !(512..=4096).contains(&sector) || !sector.is_power_of_two() {
            return Err(EOPNOTSUPP);
        }
        let spc = *boot.get(13).ok_or(EIO)? as u64;
        if !spc.is_power_of_two() || spc > 128 {
            return Err(EINVAL);
        }
        let cluster = sector.checked_mul(spc).ok_or(OVERFLOW)?;
        if cluster > 65536 {
            return Err(EOPNOTSUPP);
        }
        let volume_bytes = u64_at(boot, 40)?.checked_mul(sector).ok_or(OVERFLOW)?;
        if volume_bytes > disk_size || volume_bytes < cluster {
            return Err(EINVAL);
        }
        let mft_offset = u64_at(boot, 48)?.checked_mul(cluster).ok_or(OVERFLOW)?;
        let descriptor = *boot.get(64).ok_or(EIO)? as i8;
        let size = if descriptor < 0 {
            1u64.checked_shl((-(descriptor as i16)) as u32)
                .ok_or(EINVAL)?
        } else {
            cluster.checked_mul(descriptor as u64).ok_or(OVERFLOW)?
        };
        if size < sector || size > MAX_RECORD as u64 || !size.is_power_of_two() {
            return Err(EOPNOTSUPP);
        }
        if mft_offset.checked_add(size).ok_or(OVERFLOW)? > volume_bytes {
            return Err(EINVAL);
        }
        Ok(Self {
            volume_bytes,
            sector,
            cluster,
            record_size: size as usize,
            mft_offset,
            serial: u64_at(boot, 72)?,
        })
    }
}

/// Read exactly; caller has already arranged a live kernel-owned destination.
fn disk_read(ctx: *mut c_void, limit: u64, off: u64, buf: &mut [u8]) -> Res<()> {
    disk_read_mode(ctx, limit, off, buf, false)
}
fn disk_read_mode(ctx: *mut c_void, limit: u64, off: u64, buf: &mut [u8], bulk: bool) -> Res<()> {
    if off.checked_add(buf.len() as u64).ok_or(OVERFLOW)? > limit {
        return Err(EIO);
    }
    // SAFETY: ctx is a live superblock; caller owns a valid kernel slice.
    // bulk is used only for the C-owned contiguous kmalloc batch buffer.
    let rc = unsafe {
        if bulk {
            rntfs_read_disk_bulk(ctx, off, buf.as_mut_ptr(), buf.len())
        } else {
            rntfs_read_disk(ctx, off, buf.as_mut_ptr(), buf.len())
        }
    };
    if rc == 0 {
        Ok(())
    } else {
        Err(if rc < 0 { rc } else { EIO })
    }
}

#[derive(Clone, Copy, PartialEq, Eq)]
struct Run {
    logical: u64,
    bytes: u64,
    disk: u64,
}
const EMPTY_RUN: Run = Run {
    logical: 0,
    bytes: 0,
    disk: SPARSE,
};
#[derive(Clone, Copy, PartialEq, Eq)]
struct RunStorage<T> {
    values: T,
    count: usize,
    covered: u64,
}

type Runs = RunStorage<[Run; MAX_RUNS]>;

fn little_var(buf: &[u8]) -> Res<u64> {
    if buf.is_empty() || buf.len() > 8 {
        return Err(EIO);
    }
    let mut value = [0u8; 8];
    value.get_mut(..buf.len()).ok_or(EIO)?.copy_from_slice(buf);
    Ok(u64::from_le_bytes(value))
}
fn signed_var(buf: &[u8]) -> Res<i64> {
    if buf.is_empty() || buf.len() > 8 {
        return Err(EIO);
    }
    let fill = if *buf.last().ok_or(EIO)? & 0x80 != 0 {
        0xff
    } else {
        0
    };
    let mut value = [fill; 8];
    value.get_mut(..buf.len()).ok_or(EIO)?.copy_from_slice(buf);
    Ok(i64::from_le_bytes(value))
}

impl Runs {
    fn decode(encoded: &[u8], g: Geometry, allow_sparse: bool) -> Res<Self> {
        let mut result = Self::empty([EMPTY_RUN; MAX_RUNS]);
        result.append_encoded(encoded, g, allow_sparse, false, EOPNOTSUPP)?;
        Ok(result)
    }
}
impl<T> RunStorage<T> {
    fn empty(values: T) -> Self {
        Self {
            values,
            count: 0,
            covered: 0,
        }
    }
}
impl<T: AsRef<[Run]> + AsMut<[Run]>> RunStorage<T> {
    // Mapping pairs restart the physical delta accumulator for each extent.
    // Directly append into supplied storage, never form a large stack array.
    fn append_encoded(
        &mut self,
        encoded: &[u8],
        g: Geometry,
        allow_sparse: bool,
        reject_overlap: bool,
        capacity_error: i32,
    ) -> Res<()> {
        let mut at = 0usize;
        let mut lcn = 0i64;
        loop {
            let header = *encoded.get(at).ok_or(EIO)?;
            if header == 0 {
                return Ok(());
            }
            at = at.checked_add(1).ok_or(OVERFLOW)?;
            let nb = (header & 0xf) as usize;
            let ob = (header >> 4) as usize;
            let clusters = little_var(bytes(encoded, at, nb)?)?;
            if clusters == 0 || ob > 8 {
                return Err(EIO);
            }
            at = at.checked_add(nb).ok_or(OVERFLOW)?;
            let nbytes = clusters.checked_mul(g.cluster).ok_or(OVERFLOW)?;
            let disk = if ob == 0 {
                if !allow_sparse {
                    return Err(EOPNOTSUPP);
                }
                SPARSE
            } else {
                lcn = lcn
                    .checked_add(signed_var(bytes(encoded, at, ob)?)?)
                    .ok_or(OVERFLOW)?;
                if lcn < 0 {
                    return Err(EIO);
                }
                let physical = (lcn as u64).checked_mul(g.cluster).ok_or(OVERFLOW)?;
                if physical.checked_add(nbytes).ok_or(OVERFLOW)? > g.volume_bytes {
                    return Err(EIO);
                }
                physical
            };
            at = at.checked_add(ob).ok_or(OVERFLOW)?;
            let run = Run {
                logical: self.covered,
                bytes: nbytes,
                disk,
            };
            if reject_overlap && disk != SPARSE {
                for previous in self.values.as_ref().get(..self.count).ok_or(EIO)? {
                    if overlap(*previous, run)? {
                        return Err(EIO);
                    }
                }
            }
            *self
                .values
                .as_mut()
                .get_mut(self.count)
                .ok_or(capacity_error)? = run;
            self.count = self.count.checked_add(1).ok_or(OVERFLOW)?;
            self.covered = self.covered.checked_add(nbytes).ok_or(OVERFLOW)?;
        }
    }
}
impl<T: AsRef<[Run]>> RunStorage<T> {
    fn all(&self) -> Res<&[Run]> {
        self.values.as_ref().get(..self.count).ok_or(EIO)
    }
    fn from_offset(&self, off: u64) -> Res<&[Run]> {
        let all = self.all()?;
        let i = all.partition_point(|r| r.logical.saturating_add(r.bytes) <= off);
        all.get(i..).ok_or(EIO)
    }
    fn read(&self, ctx: *mut c_void, g: Geometry, off: u64, out: &mut [u8]) -> Res<()> {
        self.read_mode(ctx, g, off, out, false)
    }
    fn read_mode(
        &self,
        ctx: *mut c_void,
        g: Geometry,
        mut off: u64,
        mut out: &mut [u8],
        bulk: bool,
    ) -> Res<()> {
        if off.checked_add(out.len() as u64).ok_or(OVERFLOW)? > self.covered {
            return Err(EIO);
        }
        for r in self.from_offset(off)? {
            if out.is_empty() {
                break;
            }
            let end = r.logical.checked_add(r.bytes).ok_or(OVERFLOW)?;
            if off >= end {
                continue;
            }
            if off < r.logical {
                return Err(EIO);
            }
            let n = (end - off).min(out.len() as u64) as usize;
            let (part, rest) = out.split_at_mut(n);
            if r.disk == SPARSE {
                part.fill(0);
            } else {
                disk_read_mode(
                    ctx,
                    g.volume_bytes,
                    r.disk.checked_add(off - r.logical).ok_or(OVERFLOW)?,
                    part,
                    bulk,
                )?;
            }
            out = rest;
            off = off.checked_add(n as u64).ok_or(OVERFLOW)?;
        }
        if out.is_empty() {
            Ok(())
        } else {
            Err(EIO)
        }
    }
}

/// Validate every update-sequence word before decoding metadata.
fn fixup(record: &mut [u8]) -> Res<()> {
    if record.get(..4) != Some(b"FILE") {
        return Err(EIO);
    }
    let before = u16_at(record, 20)? as usize;
    apply_usa(record, 42, before)
}

fn fixup_indx(record: &mut [u8]) -> Res<()> {
    if record.get(..4) != Some(b"INDX") {
        return Err(EIO);
    }
    let before = 24usize
        .checked_add(u32_at(record, 24)? as usize)
        .ok_or(OVERFLOW)?;
    apply_usa(record, 40, before)
}

fn apply_usa(record: &mut [u8], minimum: usize, before: usize) -> Res<()> {
    if record.len() < 512 || record.len() % 512 != 0 {
        return Err(EIO);
    }
    let offset = u16_at(record, 4)? as usize;
    let count = u16_at(record, 6)? as usize;
    if count != record.len() / 512 + 1 || offset < minimum {
        return Err(EIO);
    }
    let usa_end = offset
        .checked_add(count.checked_mul(2).ok_or(OVERFLOW)?)
        .ok_or(OVERFLOW)?;
    if usa_end > 510 || usa_end > before {
        return Err(EIO);
    }
    let marker = u16_at(record, offset)?;
    for index in 1..count {
        let end = index
            .checked_mul(512)
            .ok_or(OVERFLOW)?
            .checked_sub(2)
            .ok_or(EIO)?;
        if u16_at(record, end)? != marker {
            return Err(EIO);
        }
    }
    for index in 1..count {
        let end = index
            .checked_mul(512)
            .ok_or(OVERFLOW)?
            .checked_sub(2)
            .ok_or(EIO)?;
        let at = offset
            .checked_add(index.checked_mul(2).ok_or(OVERFLOW)?)
            .ok_or(OVERFLOW)?;
        let value = u16_at(record, at)?.to_le_bytes();
        record
            .get_mut(end..end.checked_add(2).ok_or(OVERFLOW)?)
            .ok_or(EIO)?
            .copy_from_slice(&value);
    }
    Ok(())
}

#[derive(Clone, Copy)]
struct Attr<'a> {
    kind: u32,
    raw: &'a [u8],
    resident: bool,
    named: bool,
    flags: u16,
}
impl<'a> Attr<'a> {
    fn is_i30(self) -> Res<bool> {
        if *self.raw.get(9).ok_or(EIO)? != 4 {
            return Ok(false);
        }
        let off = u16_at(self.raw, 10)? as usize;
        Ok(bytes(self.raw, off, 8)? == [b'$', 0, b'I', 0, b'3', 0, b'0', 0])
    }

    fn value(self) -> Res<&'a [u8]> {
        if !self.resident {
            return Err(EOPNOTSUPP);
        }
        let n = u32_at(self.raw, 16)? as usize;
        let off = u16_at(self.raw, 20)? as usize;
        if off < 24 {
            return Err(EIO);
        }
        bytes(self.raw, off, n)
    }
    fn nonresident(self, geometry: Geometry, allow_sparse: bool) -> Res<(Runs, u64, u64)> {
        if self.resident || self.flags & 0x4001 != 0 || u64_at(self.raw, 16)? != 0 {
            return Err(EOPNOTSUPP);
        }
        let run_offset = u16_at(self.raw, 32)? as usize;
        if run_offset < 64 {
            return Err(EIO);
        }
        let runs = Runs::decode(
            self.raw.get(run_offset..).ok_or(EIO)?,
            geometry,
            allow_sparse,
        )?;
        let size = u64_at(self.raw, 48)?;
        let initialized = u64_at(self.raw, 56)?;
        if initialized > size || size > i64::MAX as u64 || size > runs.covered {
            return Err(EIO);
        }
        let clusters = runs.covered.checked_div(geometry.cluster).ok_or(EIO)?;
        if clusters > 0 && u64_at(self.raw, 24)?.checked_add(1).ok_or(OVERFLOW)? != clusters {
            return Err(EIO);
        }
        Ok((runs, size, initialized))
    }
    fn compressed_into<T: AsRef<[Run]> + AsMut<[Run]>>(
        self,
        g: Geometry,
        runs: &mut RunStorage<T>,
        capacity_error: i32,
    ) -> Res<(u64, u64, u64)> {
        if self.kind != DATA
            || self.named
            || self.resident
            || self.flags != 1
            || u64_at(self.raw, 16)? != 0
            || u16_at(self.raw, 34)? != 4
            || g.cluster > 4096
        {
            return Err(EOPNOTSUPP);
        }
        let start = u16_at(self.raw, 32)? as usize;
        if start < 72 {
            return Err(EIO);
        }
        runs.append_encoded(
            self.raw.get(start..).ok_or(EIO)?,
            g,
            true,
            true,
            capacity_error,
        )?;
        let unit = g.cluster.checked_mul(16).ok_or(OVERFLOW)?;
        let size = u64_at(self.raw, 48)?;
        let initialized = u64_at(self.raw, 56)?;
        if initialized > size
            || size > i64::MAX as u64
            || size > runs.covered
            || runs.covered.checked_rem(unit).ok_or(EIO)? != 0
            || runs.covered != u64_at(self.raw, 40)?
            || u64_at(self.raw, 24)?.checked_add(1).ok_or(OVERFLOW)?
                != runs.covered.checked_div(g.cluster).ok_or(EIO)?
        {
            return Err(EIO);
        }
        let mut allocated = 0u64;
        let mut sparse = false;
        for r in runs.all()? {
            if r.disk == SPARSE {
                sparse = true;
            } else {
                if sparse && r.logical.checked_rem(unit).ok_or(EIO)? != 0 {
                    return Err(EIO);
                }
                sparse = false;
                allocated = allocated.checked_add(r.bytes).ok_or(OVERFLOW)?;
            }
        }
        if allocated != u64_at(self.raw, 64)? {
            return Err(EIO);
        }
        Ok((size, initialized, unit))
    }
}

/// Visit checked attribute records, continuing until the explicit terminator.
fn visit<'a>(record: &'a [u8], mut f: impl FnMut(Attr<'a>) -> Res<()>) -> Res<()> {
    let used = u32_at(record, 24)? as usize;
    let mut off = u16_at(record, 20)? as usize;
    if used > record.len() || off < 48 || off >= used {
        return Err(EIO);
    }
    let rec = record.get(..used).ok_or(EIO)?;
    loop {
        let kind = u32_at(rec, off)?;
        if kind == END_ATTR {
            return Ok(());
        }
        let len = u32_at(rec, off.checked_add(4).ok_or(OVERFLOW)?)? as usize;
        if len < 24 || len % 8 != 0 {
            return Err(EIO);
        }
        let raw = bytes(rec, off, len)?;
        let form = *raw.get(8).ok_or(EIO)?;
        let name_len = *raw.get(9).ok_or(EIO)? as usize;
        if form > 1 || (form == 1 && len < 64) {
            return Err(EIO);
        }
        if name_len > 0 {
            let name_offset = u16_at(raw, 10)? as usize;
            let min = if form == 0 { 24 } else { 64 };
            if name_offset < min {
                return Err(EIO);
            }
            bytes(raw, name_offset, name_len * 2)?;
        }
        let attr = Attr {
            kind,
            raw,
            resident: form == 0,
            named: name_len > 0,
            flags: u16_at(raw, 12)?,
        };
        if attr.resident {
            attr.value()?;
        }
        f(attr)?;
        off = off.checked_add(len).ok_or(OVERFLOW)?;
    }
}

fn data_attr(record: &[u8]) -> Res<Option<Attr<'_>>> {
    data_attr_observe(record, |_| Ok(()))
}
fn data_attr_observe<'a>(record: &'a [u8], mut observe: impl FnMut(Attr<'a>) -> Res<()>) -> Res<Option<Attr<'a>>> {
    let mut result = None;
    visit(record, |a| {
        if a.kind == ATTR_LIST || a.kind == REPARSE_POINT {
            return Err(EOPNOTSUPP);
        }
        if a.kind == DATA && !a.named {
            if result.is_some() {
                return Err(EOPNOTSUPP);
            }
            result = Some(a);
        }
        observe(a)
    })?;
    Ok(result)
}

// Reader-only list discovery. Keep data_attr() strict for all metadata and
// writer callers; an attribute-list file can never enter their overwrite proof.
fn attr_list(record: &[u8]) -> Res<Option<Attr<'_>>> {
    let mut list = None;
    visit(record, |a| {
        if a.kind == REPARSE_POINT {
            return Err(EOPNOTSUPP);
        }
        if a.kind == ATTR_LIST {
            if list.is_some() || a.named || a.flags != 0 {
                return Err(EIO);
            }
            list = Some(a);
        }
        Ok(())
    })?;
    Ok(list)
}
fn load_attr_list(v: &Volume, ctx: *mut c_void, list: Attr<'_>, out: &mut [u8]) -> Res<usize> {
    if list.resident {
        let data = list.value()?;
        out.get_mut(..data.len())
            .ok_or(EOPNOTSUPP)?
            .copy_from_slice(data);
        Ok(data.len())
    } else {
        let (runs, size, init) = list.nonresident(v.geometry, false)?;
        if size != init || size > out.len() as u64 {
            return Err(EOPNOTSUPP);
        }
        runs.read(ctx, v.geometry, 0, out.get_mut(..size as usize).ok_or(EIO)?)?;
        Ok(size as usize)
    }
}
#[derive(Clone, Copy)]
struct ListEntry {
    kind: u32,
    vcn: u64,
    reference: u64,
    id: u16,
    named: bool,
    i30: bool,
}
fn parse_list_header(header: &[u8], remaining: usize) -> Res<(ListEntry, usize)> {
    let len = u16_at(header, 4)? as usize;
    if len < 26 || len % 8 != 0 || len > remaining {
        return Err(EIO);
    }
    let name_len = *header.get(6).ok_or(EIO)? as usize;
    if name_len != 0 {
        let name_off = *header.get(7).ok_or(EIO)? as usize;
        if name_off < 26
            || name_off
                .checked_add(name_len.checked_mul(2).ok_or(OVERFLOW)?)
                .ok_or(OVERFLOW)?
                > len
        {
            return Err(EIO);
        }
    }
    let kind = u32_at(header, 0)?;
    if kind == 0 || kind == END_ATTR || kind == ATTR_LIST {
        return Err(EIO);
    }
    let reference = u64_at(header, 16)?;
    if reference >> 48 == 0 {
        return Err(EIO);
    }
    Ok((
        ListEntry {
            kind,
            vcn: u64_at(header, 8)?,
            reference,
            id: u16_at(header, 24)?,
            named: name_len != 0,
            i30: false,
        },
        len,
    ))
}
fn next_list_entry(list: &[u8], at: &mut usize) -> Res<Option<ListEntry>> {
    if *at == list.len() {
        return Ok(None);
    }
    let raw = list.get(*at..).ok_or(EIO)?;
    let (mut entry, len) = parse_list_header(raw, raw.len())?;
    if entry.named && *raw.get(6).ok_or(EIO)? == 4 {
        let n = *raw.get(7).ok_or(EIO)? as usize;
        entry.i30 = bytes(raw, n, 8)? == [b'$', 0, b'I', 0, b'3', 0, b'0', 0];
    }
    *at = at.checked_add(len).ok_or(OVERFLOW)?;
    Ok(Some(entry))
}
fn listed_attr(record: &[u8], entry: ListEntry) -> Res<Attr<'_>> {
    if entry.kind != DATA || entry.named {
        return Err(EIO);
    }
    listed_stream_attr(record, entry)
}
fn listed_stream_attr(record: &[u8], entry: ListEntry) -> Res<Attr<'_>> {
    let mut found = None;
    visit(record, |a| {
        if u16_at(a.raw, 14)? == entry.id {
            if found.is_some()
                || a.kind != entry.kind
                || a.named != entry.named
                || (entry.named && (!entry.i30 || !a.is_i30()?))
            {
                return Err(EIO);
            }
            if if a.resident {
                entry.vcn != 0
            } else {
                u64_at(a.raw, 16)? != entry.vcn
            } {
                return Err(EIO);
            }
            found = Some(a);
        }
        Ok(())
    })?;
    found.ok_or(EIO)
}
// Every unnamed DATA attribute in a visited record must have exactly
// one corresponding list entry. In particular, an omitted base DATA
// must not be silently ignored when VCN0 points at an extension.
fn verify_listed_record_data(record: &[u8], list: &[u8], reference: u64) -> Res<()> {
    visit(record, |a| {
        if a.kind != DATA || a.named {
            return Ok(());
        }
        let id = u16_at(a.raw, 14)?;
        let vcn = if a.resident { 0 } else { u64_at(a.raw, 16)? };
        let mut at = 0;
        let mut found = false;
        while let Some(e) = next_list_entry(list, &mut at)? {
            if e.reference == reference && e.kind == DATA && !e.named && e.id == id && e.vcn == vcn
            {
                if found {
                    return Err(EIO);
                }
                found = true;
            }
        }
        if !found {
            return Err(EIO);
        }
        Ok(())
    })
}
fn verify_listed_i30_record(record: &[u8], list: &[u8], reference: u64) -> Res<()> {
    visit(record, |a| {
        if !matches!(a.kind, INDEX_ROOT | INDEX_ALLOCATION | BITMAP) || !a.is_i30()? {
            return Ok(());
        }
        let id = u16_at(a.raw, 14)?;
        let vcn = if a.resident { 0 } else { u64_at(a.raw, 16)? };
        let mut at = 0;
        let mut found = false;
        while let Some(e) = next_list_entry(list, &mut at)? {
            if e.reference == reference && e.kind == a.kind && e.i30 && e.id == id && e.vcn == vcn {
                if found {
                    return Err(EIO);
                }
                found = true;
            }
        }
        if !found {
            return Err(EIO);
        }
        Ok(())
    })
}
fn listed_extent(
    v: &Volume,
    ctx: *mut c_void,
    number: u64,
    seq: u16,
    entry: ListEntry,
    scratch: &mut [u8],
) -> Res<()> {
    listed_record(v, ctx, number, seq, false, entry, scratch)
}
fn listed_record(
    v: &Volume,
    ctx: *mut c_void,
    number: u64,
    seq: u16,
    directory: bool,
    entry: ListEntry,
    scratch: &mut [u8],
) -> Res<()> {
    let target = entry.reference & REF_MASK;
    let rec = v.raw_record(ctx, target, scratch)?;
    let dir = u16_at(rec, 22)? & 2 != 0;
    if u16_at(rec, 16)? as u64 != entry.reference >> 48 || (!directory && dir) {
        return Err(EIO);
    }
    let base = u64_at(rec, 32)?;
    if target == number {
        if base != 0 || dir != directory {
            return Err(EIO);
        }
    } else if base != (number | ((seq as u64) << 48)) {
        return Err(EIO);
    }
    // No nested attribute lists in extent records. The base list is the
    // sole traversal authority, so references cannot recurse or cycle.
    if target != number && attr_list(rec)?.is_some() {
        return Err(EOPNOTSUPP);
    }
    Ok(())
}
fn append_listed_runs(all: &mut Runs, piece: Runs) -> Res<()> {
    if piece.count == 0 {
        return Err(EIO);
    }
    let base = all.covered;
    for r in piece.values.get(..piece.count).ok_or(EIO)? {
        let new = Run {
            logical: base.checked_add(r.logical).ok_or(OVERFLOW)?,
            bytes: r.bytes,
            disk: r.disk,
        };
        for old in all.values.get(..all.count).ok_or(EIO)? {
            if overlap(*old, new)? {
                return Err(EUCLEAN);
            }
        }
        *all.values.get_mut(all.count).ok_or(EOPNOTSUPP)? = new;
        all.count = all.count.checked_add(1).ok_or(OVERFLOW)?;
    }
    all.covered = base.checked_add(piece.covered).ok_or(OVERFLOW)?;
    Ok(())
}
const EMPTY_LIST_ENTRY: ListEntry = ListEntry {
    kind: 0,
    vcn: 0,
    reference: 0,
    id: 0,
    named: false,
    i30: false,
};

// Read only bounded ATTRIBUTE_LIST headers during MFT bootstrap. A complete
// extent record must already lie in the decoded MFT prefix; never search
// untrusted disk data for MFT records or load a recursive/cyclic MFT mapping.
fn mft_list_entries(
    ctx: *mut c_void,
    g: Geometry,
    list: Attr<'_>,
) -> Res<([ListEntry; MAX_RUNS], usize)> {
    let mut entries = [EMPTY_LIST_ENTRY; MAX_RUNS];
    let mut n = 0usize;
    let mut at = 0usize;
    let mut last_kind = 0u32;
    let mut total = 0usize;
    let mut header = [0u8; 26];
    let resident = if list.resident {
        Some(list.value()?)
    } else {
        None
    };
    let disk = if list.resident {
        None
    } else {
        let (runs, size, init) = list.nonresident(g, false)?;
        if init != size || size > MAX_RECORD as u64 {
            return Err(EOPNOTSUPP);
        }
        Some((runs, size as usize))
    };
    let len = match resident {
        Some(x) => x.len(),
        None => disk.as_ref().ok_or(EIO)?.1,
    };
    while at < len {
        let remaining = len.checked_sub(at).ok_or(EIO)?;
        let (e, len) = if let Some(value) = resident {
            parse_list_header(bytes(value, at, 26)?, remaining)?
        } else {
            if remaining < 26 {
                return Err(EIO);
            }
            disk.as_ref()
                .ok_or(EIO)?
                .0
                .read(ctx, g, at as u64, &mut header)?;
            parse_list_header(&header, remaining)?
        };
        total = total.checked_add(1).ok_or(OVERFLOW)?;
        if total > 128 || e.kind < last_kind {
            return Err(EIO);
        }
        last_kind = e.kind;
        if e.kind == DATA && !e.named {
            *entries.get_mut(n).ok_or(EOPNOTSUPP)? = e;
            n = n.checked_add(1).ok_or(OVERFLOW)?;
        }
        at = at.checked_add(len).ok_or(OVERFLOW)?;
    }
    if n == 0 {
        return Err(EIO);
    }
    Ok((entries, n))
}
fn decode_mft_extent(a: Attr<'_>, g: Geometry, vcn: u64) -> Res<Runs> {
    if a.kind != DATA || a.named {
        return Err(EIO);
    }
    decode_plain_extent(a, g, vcn)
}
fn decode_plain_extent(a: Attr<'_>, g: Geometry, vcn: u64) -> Res<Runs> {
    if a.resident || a.flags != 0 || u16_at(a.raw, 34)? != 0 || u64_at(a.raw, 16)? != vcn {
        return Err(EIO);
    }
    let off = u16_at(a.raw, 32)? as usize;
    if off < 64 {
        return Err(EIO);
    }
    let runs = Runs::decode(a.raw.get(off..).ok_or(EIO)?, g, false)?;
    let clusters = runs.covered.checked_div(g.cluster).ok_or(EIO)?;
    if clusters == 0
        || vcn.checked_add(clusters).ok_or(OVERFLOW)?
            != u64_at(a.raw, 24)?.checked_add(1).ok_or(OVERFLOW)?
    {
        return Err(EIO);
    }
    Ok(runs)
}
fn check_volume_info(record: &[u8]) -> Res<()> {
    let mut found = false;
    visit(record, |attr| {
        if attr.kind != VOLUME_INFORMATION {
            return Ok(());
        }
        if found {
            return Err(EIO);
        }
        let value = attr.value()?;
        if bytes(value, 8, 2)? != [3, 1] {
            return Err(EOPNOTSUPP);
        }
        if u16_at(value, 10)? & 1 != 0 {
            return Err(EUCLEAN);
        }
        found = true;
        Ok(())
    })?;
    if found {
        Ok(())
    } else {
        Err(EIO)
    }
}

struct Volume {
    geometry: Geometry,
    mft: Runs,
    records: u64,
    mft_listed: bool,
    root_listed: bool,
    large_boot_index: bool,
}
impl Volume {
    fn open(ctx: *mut c_void, disk_size: u64, scratch: &mut [u8]) -> Res<Self> {
        Self::open_mode(ctx, disk_size, scratch, false)
    }
    fn open_mode(
        ctx: *mut c_void,
        disk_size: u64,
        scratch: &mut [u8],
        journal_recovery: bool,
    ) -> Res<Self> {
        let boot = scratch.get_mut(..512).ok_or(EINVAL)?;
        disk_read(ctx, disk_size, 0, boot)?;
        let g = Geometry::parse(boot, disk_size)?;
        let code = *boot.get(68).ok_or(EIO)? as i8;
        let boot_index = if code < 0 {
            1u64.checked_shl((-(code as i16)) as u32).ok_or(EOPNOTSUPP)?
        } else {
            g.cluster.checked_mul(code as u64).ok_or(OVERFLOW)?
        };
        if !(512..=INDEX_LARGE_BLOCK_MAX as u64).contains(&boot_index) || !boot_index.is_power_of_two() {
            return Err(EOPNOTSUPP);
        }
        let large_boot_index = boot_index > INDEX_BLOCK_MAX as u64;
        let rec = scratch.get_mut(..g.record_size).ok_or(EINVAL)?;
        disk_read(ctx, g.volume_bytes, g.mft_offset, rec)?;
        fixup(rec)?;
        if u16_at(rec, 22)? & 1 == 0 || u64_at(rec, 32)? != 0 {
            return Err(EIO);
        }
        let mut v = if let Some(list) = attr_list(rec)? {
            let seq = u16_at(rec, 16)?;
            let (entries, n) = mft_list_entries(ctx, g, list)?;
            let entries = entries.get(..n).ok_or(EIO)?;
            let first = *entries.first().ok_or(EIO)?;
            if first.vcn != 0 || first.reference != ((seq as u64) << 48) || seq == 0 {
                return Err(EIO);
            }
            let attr = listed_attr(rec, first)?;
            let mft = decode_mft_extent(attr, g, 0)?;
            let alloc = u64_at(attr.raw, 40)?;
            let size = u64_at(attr.raw, 48)?;
            let initialized = u64_at(attr.raw, 56)?;
            if initialized > size
                || size > alloc
                || initialized.checked_rem(g.record_size as u64).ok_or(EIO)? != 0
                || mft.values.first().ok_or(EIO)?.disk != g.mft_offset
            {
                return Err(EIO);
            }
            let records = initialized.checked_div(g.record_size as u64).ok_or(EIO)?;
            if !(16..=MAX_RO_RECORDS).contains(&records) {
                return Err(EOPNOTSUPP);
            }
            let mut v = Self {
                geometry: g,
                mft,
                records,
                mft_listed: true,
                root_listed: false,
                large_boot_index,
            };
            for e in entries.get(1..).ok_or(EIO)? {
                if e.vcn != v.mft.covered.checked_div(g.cluster).ok_or(EIO)? {
                    return Err(EIO);
                }
                let target = e.reference & REF_MASK;
                let end = target
                    .checked_add(1)
                    .and_then(|x| x.checked_mul(g.record_size as u64))
                    .ok_or(OVERFLOW)?;
                if end > v.mft.covered {
                    return Err(EOPNOTSUPP);
                }
                listed_extent(&v, ctx, 0, seq, *e, scratch)?;
                let record = scratch.get(..g.record_size).ok_or(EIO)?;
                let a = listed_attr(record, *e)?;
                let piece = decode_mft_extent(a, g, e.vcn)?;
                append_listed_runs(&mut v.mft, piece)?;
            }
            if v.mft.covered != alloc {
                return Err(EIO);
            }
            v
        } else {
            let attr = data_attr(rec)?.ok_or(EIO)?;
            let (mft, size, initialized) = attr.nonresident(g, false)?;
            if attr.flags != 0 || u16_at(attr.raw,34)? != 0
                || mft.covered != u64_at(attr.raw,40)?
                || mft.values.first().ok_or(EIO)?.disk != g.mft_offset
                || size % g.record_size as u64 != 0
                || initialized % g.record_size as u64 != 0
            {
                return Err(EIO);
            }
            let records = initialized / g.record_size as u64;
            if !(16..=MAX_RO_RECORDS).contains(&records) {
                return Err(EOPNOTSUPP);
            }
            Self {
                geometry: g,
                mft,
                records,
                mft_listed: false,
                root_listed: false,
                large_boot_index,
            }
        };
        // A corrupt MFT mapping must not alias two initialized logical
        // records to the same physical bytes. Bounded by MAX_RUNS, not the
        // number of records; this remains constant-time in MFT size.
        for (i,run) in v.mft.all()?.iter().enumerate() {
            for previous in v.mft.all()?.get(..i).ok_or(EIO)? {
                if overlap(*previous,*run)? { return Err(EIO); }
            }
        }
        // The normal path never accepts a dirty volume. Only an explicit
        // experimental journal mount may defer record 3 validation until
        // its authenticated-by-identity/checksum custom recovery completes.
        if !journal_recovery {
            let volume_record = v.record(ctx, 3, scratch)?;
            check_volume_info(volume_record)?;
        }
        let root = v.record(ctx, 5, scratch)?;
        if u16_at(root, 22)? & 2 == 0 {
            return Err(EIO);
        }
        v.root_listed = attr_list(root)?.is_some();
        Ok(v)
    }

    fn requires_ro(&self) -> bool {
        self.mft_listed || self.root_listed || self.large_boot_index
            || self.geometry.sector != 512 || self.records > MAX_RECORDS
    }

    fn raw_record<'a>(
        &self,
        ctx: *mut c_void,
        number: u64,
        scratch: &'a mut [u8],
    ) -> Res<&'a [u8]> {
        self.raw_record_mode(ctx, number, scratch, false)
    }

    fn raw_record_mode<'a>(
        &self,
        ctx: *mut c_void,
        number: u64,
        scratch: &'a mut [u8],
        prefetch: bool,
    ) -> Res<&'a [u8]> {
        if number >= self.records {
            return Err(ENOENT);
        }
        let rec = scratch.get_mut(..self.geometry.record_size).ok_or(EINVAL)?;
        let at = number
            .checked_mul(self.geometry.record_size as u64)
            .ok_or(OVERFLOW)?;
        let end = at.checked_add(rec.len() as u64).ok_or(OVERFLOW)?;
        let mut read = false;
        if prefetch {
            let mft_end = self
                .records
                .checked_mul(self.geometry.record_size as u64)
                .ok_or(OVERFLOW)?;
            for run in self.mft.values.get(..self.mft.count).ok_or(EIO)? {
                let run_end = run.logical.checked_add(run.bytes).ok_or(OVERFLOW)?;
                if run.disk != SPARSE && at >= run.logical && end <= run_end {
                    let disk = run
                        .disk
                        .checked_add(at.checked_sub(run.logical).ok_or(EIO)?)
                        .ok_or(OVERFLOW)?;
                    // Bounded speculation of adjacent initialized MFT records,
                    // strictly inside the same validated physical run.
                    let window = (run_end.min(mft_end).checked_sub(at).ok_or(EIO)?).min(32 * 1024);
                    if window >= rec.len() as u64
                        && disk.checked_add(window).ok_or(OVERFLOW)? <= self.geometry.volume_bytes
                    {
                        let rc = unsafe {
                            rntfs_read_disk_window(
                                ctx,
                                disk,
                                rec.as_mut_ptr(),
                                rec.len(),
                                window as usize,
                            )
                        };
                        if rc != 0 {
                            return Err(EIO);
                        }
                        read = true;
                    }
                    break;
                }
            }
        }
        if !read {
            self.mft.read(ctx, self.geometry, at, rec)?;
        }
        // Uninitialized or unused records do not represent directory entries.
        if rec.get(..4) == Some(&[0, 0, 0, 0]) {
            return Err(ENOENT);
        }
        fixup(rec)?;
        if u16_at(rec, 22)? & 1 == 0 {
            return Err(ENOENT);
        }
        if u16_at(rec, 16)? == 0 {
            return Err(EIO);
        }
        Ok(rec)
    }

    fn record_prefetch<'a>(
        &self,
        ctx: *mut c_void,
        number: u64,
        scratch: &'a mut [u8],
    ) -> Res<&'a [u8]> {
        let rec = self.raw_record_mode(ctx, number, scratch, true)?;
        if u64_at(rec, 32)? != 0 {
            return Err(ENOENT);
        }
        Ok(rec)
    }

    fn record<'a>(&self, ctx: *mut c_void, number: u64, scratch: &'a mut [u8]) -> Res<&'a [u8]> {
        let rec = self.raw_record(ctx, number, scratch)?;
        if u64_at(rec, 32)? != 0 {
            return Err(ENOENT);
        }
        Ok(rec)
    }
}

#[repr(C)]
#[derive(Clone, Copy)]
pub struct FileInfo {
    size: u64,
    sequence: u16,
    directory: u8,
    reserved: [u8; 3], // [0]: reparse; [1]: valid SI timestamp bit mask
    nlink: u16, // real non-DOS hard links; directories retain synthetic 2
    times: [u64; 4], // creation, last data change, last MFT change, last access
}
#[cfg(test)]
#[repr(C)]
pub struct DirectoryEntry {
    info: FileInfo,
    name_len: u16,
    name: [u8; 255],
}
const _: () = assert!(size_of::<FileInfo>() == 48);
#[cfg(test)]
const _: () = assert!(size_of::<DirectoryEntry>() == 312);

/// Native Microsoft relative symlink tag, bounded lexical relative target.
/// Both names must describe the same relative path; no drives, namespaces,
/// controls, parent traversal, device objects or arbitrary reparse tags.
fn relative_link(value: &[u8], out: &mut [u8]) -> Res<usize> {
    if u32_at(value, 0)? != 0xa000000c {
        return Err(EOPNOTSUPP);
    }
    let payload = u16_at(value, 4)? as usize;
    if payload.checked_add(8).ok_or(OVERFLOW)? != value.len() || u16_at(value, 6)? != 0 {
        return Err(EIO);
    }
    if u32_at(value, 16)? != 1 {
        return Err(EOPNOTSUPP);
    }
    let path = value.get(20..).ok_or(EIO)?;
    let off = u16_at(value, 8)? as usize;
    let len = u16_at(value, 10)? as usize;
    let poff = u16_at(value, 12)? as usize;
    let plen = u16_at(value, 14)? as usize;
    if len == 0 || (off | len | poff | plen) & 1 != 0 {
        return Err(EIO);
    }
    let substitute = bytes(path, off, len)?;
    let print = bytes(path, poff, plen)?;
    if substitute != print {
        return Err(EOPNOTSUPP);
    }
    let mut at = 0usize;
    for ch in char::decode_utf16(
        substitute
            .chunks_exact(2)
            .map(|p| u16_at(p, 0).unwrap_or(0)),
    ) {
        let ch = ch.map_err(|_| EIO)?;
        if ch.is_control() || matches!(ch, ':' | '?' | '*' | '<' | '>' | '|' | '"') {
            return Err(EOPNOTSUPP);
        }
        let ch = if ch == '\\' { '/' } else { ch };
        let mut encoded = [0; 4];
        let text = ch.encode_utf8(&mut encoded).as_bytes();
        let end = at.checked_add(text.len()).ok_or(OVERFLOW)?;
        out.get_mut(at..end)
            .ok_or(EOPNOTSUPP)?
            .copy_from_slice(text);
        at = end;
    }
    let text = out.get(..at).ok_or(EIO)?;
    for part in text.split(|&x| x == b'/') {
        if part.is_empty() || part == b"." || part == b".." {
            return Err(EOPNOTSUPP);
        }
    }
    Ok(at)
}
fn reparse_target(record: &[u8], out: &mut [u8]) -> Res<Option<usize>> {
    let mut point = None;
    let mut listed = false;
    let mut standard = false;
    let mut standards = 0usize;
    let mut bad_data = false;
    visit(record, |a| {
        if a.kind == REPARSE_POINT {
            if point.is_some() || a.named || !a.resident || a.flags != 0 {
                return Err(EOPNOTSUPP);
            }
            point = Some(a.value()?);
        } else if a.kind == ATTR_LIST {
            listed = true;
        } else if a.kind == 0x10 && a.resident && !a.named && a.flags == 0 {
            standards = standards.checked_add(1).ok_or(OVERFLOW)?;
            standard = u32_at(a.value()?, 32)? & 0x400 != 0;
        } else if a.kind == DATA
            && !a.named
            && (!a.resident || a.flags != 0 || !a.value()?.is_empty())
        {
            bad_data = true;
        }
        Ok(())
    })?;
    let Some(value) = point else {
        return if standard { Err(EIO) } else { Ok(None) };
    };
    if listed || bad_data || !standard || standards != 1 || u16_at(record, 22)? & 2 != 0 {
        return Err(EOPNOTSUPP);
    }
    relative_link(value, out).map(Some)
}

// NTFS STANDARD_INFORMATION stores four signed, nonnegative 100ns ticks
// since 1601. Unknown or invalid timestamps are not synthesized from now.
// A malformed/ambiguous SI affects only time reporting, not otherwise valid
// ordinary file data. Preserve raw valid ticks for exact VFS conversion.
#[derive(Default)]
struct StandardTimes {
    ticks: [u64; 4],
    valid: u8,
    seen: bool,
}
impl StandardTimes {
    fn observe(&mut self, a: Attr<'_>) -> Res<()> {
        if a.kind != 0x10 { return Ok(()); }
        if self.seen {
            self.ticks = [0; 4];
            self.valid = 0;
            return Ok(());
        }
        self.seen = true;
        if a.named || !a.resident || a.flags != 0 { return Ok(()); }
        let value = a.value()?;
        // Both NTFS 1.2 (48 bytes) and NTFS 3.x (72 bytes) SI.
        if value.len() < 48 { return Ok(()); }
        self.ticks = [u64_at(value,0)?,u64_at(value,8)?,u64_at(value,16)?,u64_at(value,24)?];
        for (i,tick) in self.ticks.iter_mut().enumerate() {
            if *tick <= i64::MAX as u64 {
                self.valid |= 1u8.checked_shl(i as u32).ok_or(EIO)?;
            } else {
                *tick = 0;
            }
        }
        Ok(())
    }
}
fn standard_times(record: &[u8]) -> Res<StandardTimes> {
    let mut times = StandardTimes::default();
    visit(record, |a| times.observe(a))?;
    Ok(times)
}
// The MFT link_count counts FILE_NAME records including separate short
// DOS aliases. Linux hardlink count excludes namespace2, but includes
// POSIX, Win32 and the combined Win32+DOS namespace3 once each.
#[derive(Default)]
struct FileLinks {
    total: u16,
    dos: u16,
    win32: u16,
}
fn filename_value(a: Attr<'_>) -> Res<&[u8]> {
    if a.kind != FILE_NAME || a.named || !a.resident || a.flags != 0 { return Err(EIO); }
    let value = a.value()?;
    let n = *value.get(64).ok_or(EIO)? as usize;
    let ns = *value.get(65).ok_or(EIO)?;
    if n == 0 || ns > 3 || u64_at(value,0)? >> 48 == 0 { return Err(EIO); }
    bytes(value,66,n.checked_mul(2).ok_or(OVERFLOW)?)?;
    Ok(value)
}
impl FileLinks {
    fn observe(&mut self, a: Attr<'_>) -> Res<()> {
        if a.kind != FILE_NAME { return Ok(()); }
        let value=filename_value(a)?;
        let ns=*value.get(65).ok_or(EIO)?;
        self.total=self.total.checked_add(1).ok_or(OVERFLOW)?;
        if ns==2 {self.dos=self.dos.checked_add(1).ok_or(OVERFLOW)?;}
        else if ns==1 {self.win32=self.win32.checked_add(1).ok_or(OVERFLOW)?;}
        Ok(())
    }
    fn finish(&self, raw:u16) -> Res<u16> {
        if raw!=self.total || self.dos>self.win32 || raw==self.dos {return Err(EIO);}
        raw.checked_sub(self.dos).ok_or(EIO)
    }
}
// DOS-only names must be paired with Win32 names in the same parent. The
// check runs only on records with DOS aliases, never ordinary POSIX lookups.
fn verify_dos_parents(record:&[u8])->Res<()> {
    visit(record,|a|{
        if a.kind!=FILE_NAME {return Ok(());}
        let value=filename_value(a)?;
        if *value.get(65).ok_or(EIO)?!=2 {return Ok(());}
        let parent=u64_at(value,0)?;
        let mut dos=0u16;let mut win=0u16;
        visit(record,|b|{
            if b.kind!=FILE_NAME {return Ok(());}
            let val=filename_value(b)?;
            if u64_at(val,0)?==parent {
                match *val.get(65).ok_or(EIO)? {2=>dos=dos.checked_add(1).ok_or(OVERFLOW)?,1=>win=win.checked_add(1).ok_or(OVERFLOW)?,_=>{}}
            }
            Ok(())
        })?;
        if dos>win {return Err(EIO);}
        Ok(())
    })
}
fn record_nlink(record:&[u8])->Res<u16>{
    let mut links=FileLinks::default();visit(record,|a|links.observe(a))?;
    if links.dos!=0 {verify_dos_parents(record)?;}
    links.finish(u16_at(record,18)?)
}
fn info(record: &[u8]) -> Res<FileInfo> {
    let directory = ((u16_at(record, 22)? & 2) != 0) as u8;
    let mut times = StandardTimes::default();
    let mut links = FileLinks::default();
    // Observe SI and regular FILE_NAME counts during the already-required
    // strict DATA walk; no extra MFT read/pass for ordinary POSIX lookups.
    let attr = data_attr_observe(record, |a| {
        times.observe(a)?;
        if directory == 0 {links.observe(a)?;}
        Ok(())
    })?;
    let nlink=if directory!=0 {2} else {
        if links.dos!=0 {verify_dos_parents(record)?;}
        links.finish(u16_at(record,18)?)?
    };
    let size = if directory != 0 {
        0
    } else if let Some(a) = attr {
        if a.flags & !0x8001 != 0 {
            return Err(EOPNOTSUPP);
        }
        if a.resident {
            a.value()?.len() as u64
        } else {
            u64_at(a.raw, 48)?
        }
    } else {
        0
    };
    if size > i64::MAX as u64 {
        return Err(EIO);
    }
    Ok(FileInfo {
        size,
        sequence: u16_at(record, 16)?,
        directory,
        reserved: [0, times.valid, 0],
        nlink,
        times: times.ticks,
    })
}

fn utf16_name(raw: &[u8], out: &mut [u8; 255]) -> Res<usize> {
    if raw.is_empty() || raw.len() % 2 != 0 {
        return Err(EIO);
    }
    let words = raw.chunks_exact(2).map(|p| u16_at(p, 0).unwrap_or(0));
    let mut len = 0usize;
    for ch in char::decode_utf16(words) {
        let ch = ch.map_err(|_| EIO)?;
        if ch == '/' || ch == '\0' {
            return Err(EIO);
        }
        let mut utf8 = [0u8; 4];
        let encoded = ch.encode_utf8(&mut utf8).as_bytes();
        let end = len.checked_add(encoded.len()).ok_or(OVERFLOW)?;
        out.get_mut(len..end)
            .ok_or(EOPNOTSUPP)?
            .copy_from_slice(encoded);
        len = end;
    }
    if out.get(..len) == Some(b".") || out.get(..len) == Some(b"..") {
        return Err(EIO);
    }
    Ok(len)
}

#[cfg(test)]
fn dirent(record: &[u8], parent: u64, seq: u16, out: &mut DirectoryEntry) -> Res<bool> {
    let mut found = false;
    visit(record, |a| {
        if a.kind != FILE_NAME || found {
            return Ok(());
        }
        let value = a.value()?;
        let reference = u64_at(value, 0)?;
        if reference & REF_MASK != parent || (reference >> 48) as u16 != seq {
            return Ok(());
        }
        let n = *value.get(64).ok_or(EIO)? as usize;
        let namespace = *value.get(65).ok_or(EIO)?;
        if namespace > 3 {
            return Err(EIO);
        }
        if namespace == 2 {
            return Ok(());
        } // DOS alias
        out.name_len = utf16_name(bytes(value, 66, n * 2)?, &mut out.name)? as u16;
        found = true;
        Ok(())
    })?;
    if found {
        out.info = info(record)?;
    }
    Ok(found)
}

fn read_file(
    v: &Volume,
    ctx: *mut c_void,
    number: u64,
    seq: u16,
    off: u64,
    out: &mut [u8],
    scratch: &mut [u8],
) -> Res<usize> {
    let record = v.record(ctx, number, scratch)?;
    let metadata = info(record)?;
    if metadata.sequence != seq || metadata.directory != 0 {
        return Err(EIO);
    }
    let n = metadata.size.saturating_sub(off).min(out.len() as u64) as usize;
    if n == 0 {
        return Ok(0);
    }
    let output = out.get_mut(..n).ok_or(EIO)?;
    let a = data_attr(record)?.ok_or(EIO)?;
    if a.resident {
        let off = usize::try_from(off).map_err(|_| OVERFLOW)?;
        output.copy_from_slice(bytes(a.value()?, off, n)?);
    } else {
        let (runs, _, initialized) = a.nonresident(v.geometry, true)?;
        let readable = initialized.saturating_sub(off).min(n as u64) as usize;
        let (active, tail) = output.split_at_mut(readable);
        runs.read(ctx, v.geometry, off, active)?;
        tail.fill(0);
    }
    Ok(n)
}

// Real $I30 tree traversal. Bounded scratch, checked USA, entry geometry,
// child VCN, allocation bounds and bitmap membership; never scan stale
// unlinked MFT names as directory entries.
const INDEX_DEPTH: usize = 8;
const INDEX_BLOCK_MAX: usize = 4096; // existing writer/journal geometry
const INDEX_LARGE_BLOCK_MAX: usize = 65536; // read-only geometry extension
const INDEX_VISITED: usize = 1024; // up to 8192 allocated index blocks
const INDEX_FIXED_WORK: usize = 2 * INDEX_VISITED + 3 * MAX_RECORD;
const INDEX_TREE_WORK: usize = INDEX_DEPTH * INDEX_BLOCK_MAX + INDEX_FIXED_WORK;
const INDEX_WORK: usize = INDEX_TREE_WORK + MAX_RECORD;
const JOURNAL_WORK: usize = if INDEX_WORK > 2 * namespace::allocation::grow_bulk::MAX_BULK_BYTES { INDEX_WORK } else { 2 * namespace::allocation::grow_bulk::MAX_BULK_BYTES };
const _: () = assert!(JOURNAL_WORK >= INDEX_WORK && JOURNAL_WORK >= 2 * namespace::allocation::grow_many::MAX_MANY_BYTES && JOURNAL_WORK <= 131072);
const INDEX_WORK_BOUND: usize = INDEX_DEPTH * INDEX_LARGE_BLOCK_MAX + INDEX_FIXED_WORK + MAX_RECORD;
fn valid_index_work(size: usize) -> bool {
    if !(INDEX_WORK..=INDEX_WORK_BOUND).contains(&size) { return false; }
    let Some(nodes) = size.checked_sub(INDEX_FIXED_WORK + MAX_RECORD) else { return false; };
    nodes % INDEX_DEPTH == 0 && (nodes / INDEX_DEPTH).is_power_of_two()
}
#[no_mangle]
pub extern "C" fn rntfs_index_next_workspace_size(size: usize) -> usize {
    if !valid_index_work(size) || size == INDEX_WORK_BOUND { return 0; }
    let Some(nodes) = size.checked_sub(INDEX_FIXED_WORK + MAX_RECORD) else { return 0; };
    nodes.checked_mul(2).and_then(|n| n.checked_add(INDEX_FIXED_WORK + MAX_RECORD)).filter(|&n| n <= INDEX_WORK_BOUND).unwrap_or(0)
}

// Reader-only projection of named I30 streams described by attribute
// lists. The list and extent records are supplied as independent bounded
// C scratch. All selected entries are validated before tree traversal.
enum IndexStream {
    Resident(usize),
    Nonresident(Runs, u64, u64),
}
fn listed_index_stream(
    v: &Volume,
    ctx: *mut c_void,
    parent: u64,
    seq: u16,
    list: &[u8],
    kind: u32,
    scratch: &mut [u8],
    resident: &mut [u8],
) -> Res<Option<IndexStream>> {
    let mut at = 0usize;
    let mut all = Runs {
        values: [EMPTY_RUN; MAX_RUNS],
        count: 0,
        covered: 0,
    };
    let mut info = None;
    let mut found = false;
    let mut is_resident = false;
    let mut resident_len = 0usize;
    let mut count = 0usize;
    while let Some(e) = next_list_entry(list, &mut at)? {
        count = count.checked_add(1).ok_or(OVERFLOW)?;
        if count > 128 {
            return Err(EOPNOTSUPP);
        }
        if e.kind != kind || !e.i30 {
            continue;
        }
        if is_resident || e.vcn != all.covered.checked_div(v.geometry.cluster).ok_or(EIO)? {
            return Err(EIO);
        }
        listed_record(v, ctx, parent, seq, true, e, scratch)?;
        let rec = scratch.get(..v.geometry.record_size).ok_or(EIO)?;
        verify_listed_i30_record(rec, list, e.reference)?;
        let a = listed_stream_attr(rec, e)?;
        if a.flags != 0 {
            return Err(EOPNOTSUPP);
        }
        if a.resident {
            if found {
                return Err(EIO);
            }
            let data = a.value()?;
            resident
                .get_mut(..data.len())
                .ok_or(EOPNOTSUPP)?
                .copy_from_slice(data);
            resident_len = data.len();
            is_resident = true;
        } else {
            if kind == INDEX_ROOT {
                return Err(EOPNOTSUPP);
            }
            if e.vcn == 0 {
                let alloc = u64_at(a.raw, 40)?;
                let size = u64_at(a.raw, 48)?;
                let init = u64_at(a.raw, 56)?;
                if init > size || size > alloc {
                    return Err(EIO);
                }
                info = Some((alloc, size, init));
            }
            let piece = decode_plain_extent(a, v.geometry, e.vcn)?;
            append_listed_runs(&mut all, piece)?;
        }
        found = true;
    }
    if !found {
        return Ok(None);
    }
    if is_resident {
        return Ok(Some(IndexStream::Resident(resident_len)));
    }
    let (alloc, size, init) = info.ok_or(EIO)?;
    if all.covered != alloc {
        return Err(EIO);
    }
    Ok(Some(IndexStream::Nonresident(all, size, init)))
}
struct IndexTree<'a> {
    root: &'a [u8],
    allocation: Option<(Runs, u64)>,
    bitmap: Option<&'a [u8]>,
    block: usize,
    vcn_unit: u64,
}
impl<'a> IndexTree<'a> {
    fn open(
        record: &'a [u8],
        g: Geometry,
        ctx: *mut c_void,
        bitmap_buf: &'a mut [u8],
    ) -> Res<Self> {
        let mut root = None;
        let mut allocation = None;
        let mut bitmap = None;
        visit(record, |a| {
            if a.kind == ATTR_LIST || a.kind == REPARSE_POINT {
                return Err(EOPNOTSUPP);
            }
            if !matches!(a.kind, INDEX_ROOT | INDEX_ALLOCATION | BITMAP) || !a.is_i30()? {
                return Ok(());
            }
            match a.kind {
                INDEX_ROOT => {
                    if root.is_some() {
                        return Err(EIO);
                    }
                    root = Some(a.value()?);
                }
                INDEX_ALLOCATION => {
                    if allocation.is_some() {
                        return Err(EIO);
                    }
                    let (runs, _, init) = a.nonresident(g, false)?;
                    allocation = Some((runs, init));
                }
                BITMAP => {
                    if bitmap.is_some() {
                        return Err(EIO);
                    }
                    bitmap = Some(a);
                }
                _ => {}
            }
            Ok(())
        })?;
        let bitmap = match bitmap {
            None => None,
            Some(a) if a.flags != 0 => return Err(EOPNOTSUPP),
            Some(a) if a.resident => Some(a.value()?),
            Some(a) => {
                let (runs, size, initialized) = a.nonresident(g, false)?;
                if initialized != size || size > INDEX_VISITED as u64 {
                    return Err(EOPNOTSUPP);
                }
                let data = bitmap_buf.get_mut(..size as usize).ok_or(EIO)?;
                runs.read(ctx, g, 0, data)?;
                Some(&*data)
            }
        };
        Self::finish(root.ok_or(EIO)?, allocation, bitmap, g)
    }
    fn from_list(
        v: &Volume,
        ctx: *mut c_void,
        parent: u64,
        seq: u16,
        list: &[u8],
        scratch: &mut [u8],
        root_buf: &'a mut [u8],
        bitmap_buf: &'a mut [u8],
    ) -> Res<Self> {
        let root =
            match listed_index_stream(v, ctx, parent, seq, list, INDEX_ROOT, scratch, root_buf)? {
                Some(IndexStream::Resident(n)) => root_buf.get(..n).ok_or(EIO)?,
                _ => return Err(EIO),
            };
        let bitmap =
            match listed_index_stream(v, ctx, parent, seq, list, BITMAP, scratch, bitmap_buf)? {
                None => None,
                Some(IndexStream::Resident(n)) => Some(bitmap_buf.get(..n).ok_or(EIO)?),
                Some(IndexStream::Nonresident(runs, size, init)) => {
                    if size != init || size > INDEX_VISITED as u64 {
                        return Err(EOPNOTSUPP);
                    }
                    let data = bitmap_buf.get_mut(..size as usize).ok_or(EIO)?;
                    runs.read(ctx, v.geometry, 0, data)?;
                    Some(&*data)
                }
            };
        let allocation = match listed_index_stream(
            v,
            ctx,
            parent,
            seq,
            list,
            INDEX_ALLOCATION,
            scratch,
            &mut [],
        )? {
            None => None,
            Some(IndexStream::Nonresident(runs, _, init)) => Some((runs, init)),
            _ => return Err(EIO),
        };
        Self::finish(root, allocation, bitmap, v.geometry)
    }
    fn finish(
        root: &'a [u8],
        allocation: Option<(Runs, u64)>,
        bitmap: Option<&'a [u8]>,
        g: Geometry,
    ) -> Res<Self> {
        if u32_at(root, 0)? != FILE_NAME || u32_at(root, 4)? != 1 {
            return Err(EOPNOTSUPP);
        }
        let block = u32_at(root, 8)? as usize;
        if block < 512 || block > INDEX_LARGE_BLOCK_MAX || !block.is_power_of_two() {
            return Err(EOPNOTSUPP);
        }
        let unit = if block as u64 >= g.cluster {
            g.cluster
        } else {
            512
        };
        if u64::from(*root.get(12).ok_or(EIO)?) != (block as u64).checked_div(unit).ok_or(EIO)? || bytes(root,13,3)? != [0;3] {
            return Err(EIO);
        }
        if let Some((_, init)) = allocation {
            let blocks = init.checked_div(block as u64).ok_or(EIO)?;
            if init % block as u64 != 0
                || blocks > (INDEX_VISITED * 8) as u64
                || bitmap.map_or(true, |b| (b.len() as u64).saturating_mul(8) < blocks)
            {
                return Err(EOPNOTSUPP);
            }
        }
        Ok(Self {
            root,
            allocation,
            bitmap,
            block,
            vcn_unit: unit,
        })
    }
}

struct IndexWalk<'a> {
    tree: IndexTree<'a>,
    volume: &'a Volume,
    ctx: *mut c_void,
    parent: u64,
    seq: u16,
    visited: &'a mut [u8],
    search: Option<(&'a [u8], &'a [u16])>,
    include_dos: bool,
}
impl IndexWalk<'_> {
    fn child(
        &mut self,
        vcn: u64,
        work: &mut [u8],
        visitor: &mut impl FnMut(u64, &[u8], u32, u8) -> Res<bool>,
    ) -> Res<bool> {
        let (runs, initialized) = self.tree.allocation.as_ref().ok_or(EIO)?;
        let offset = vcn.checked_mul(self.tree.vcn_unit).ok_or(OVERFLOW)?;
        let block_size = self.tree.block as u64;
        if offset.checked_rem(block_size).ok_or(EIO)? != 0
            || offset.checked_add(block_size).ok_or(OVERFLOW)? > *initialized
        {
            return Err(EIO);
        }
        let index =
            usize::try_from(offset.checked_div(block_size).ok_or(EIO)?).map_err(|_| OVERFLOW)?;
        let mask = 1u8 << (index % 8);
        let bitmap = self.tree.bitmap.ok_or(EIO)?;
        if *bitmap.get(index / 8).ok_or(EIO)? & mask == 0 {
            return Err(EIO);
        }
        let seen = self.visited.get_mut(index / 8).ok_or(EOPNOTSUPP)?;
        if *seen & mask != 0 {
            return Err(EIO);
        } // cycle or repeated child
        *seen |= mask;
        if work.len() < self.tree.block {
            return Err(EOPNOTSUPP); // strict depth cap reached, not a retry
        }
        let (node, rest) = work.split_at_mut(self.tree.block);
        runs.read(self.ctx, self.volume.geometry, offset, node)?;
        fixup_indx(node)?;
        if u64_at(node, 16)? != vcn {
            return Err(EIO);
        }
        self.node(node, 24, rest, visitor)
    }

    fn node(
        &mut self,
        node: &[u8],
        header: usize,
        work: &mut [u8],
        visitor: &mut impl FnMut(u64, &[u8], u32, u8) -> Res<bool>,
    ) -> Res<bool> {
        let h = node.get(header..).ok_or(EIO)?;
        let first = u32_at(h, 0)? as usize;
        let used = u32_at(h, 4)? as usize;
        let allocated = u32_at(h, 8)? as usize;
        let flags = *h.get(12).ok_or(EIO)?;
        if first < 16
            || first % 8 != 0
            || used < first
            || used > allocated
            || allocated > h.len()
            || flags & !1 != 0
        {
            return Err(EIO);
        }
        let entries = h.get(..used).ok_or(EIO)?;
        let mut at = first;
        let mut past_wanted = false;
        loop {
            let reference = u64_at(entries, at)?;
            let len = u16_at(entries, at.checked_add(8).ok_or(OVERFLOW)?)? as usize;
            let key_len = u16_at(entries, at.checked_add(10).ok_or(OVERFLOW)?)? as usize;
            let eflags = u16_at(entries, at.checked_add(12).ok_or(OVERFLOW)?)?;
            let child = eflags & 1 != 0;
            let terminal = eflags & 2 != 0;
            if eflags & !3 != 0 || len < 16 || len % 8 != 0 || (child && flags & 1 == 0) {
                return Err(EIO);
            }
            let entry = bytes(entries, at, len)?;
            let key_end = 16usize.checked_add(key_len).ok_or(OVERFLOW)?;
            if key_end > len.checked_sub(if child { 8 } else { 0 }).ok_or(EIO)? {
                return Err(EIO);
            }
            if terminal {
                if key_len != 0 || at.checked_add(len).ok_or(OVERFLOW)? != used {
                    return Err(EIO);
                }
                if child && !past_wanted {
                    let vcn = u64_at(entry, len - 8)?;
                    return self.child(vcn, work, visitor);
                }
                return Ok(true);
            }
            let key = bytes(entry, 16, key_len)?;
            let name_len = *key.get(64).ok_or(EIO)? as usize;
            let namespace = *key.get(65).ok_or(EIO)?;
            if namespace > 3 || name_len == 0 {
                return Err(EIO);
            }
            let name = bytes(key, 66, name_len * 2)?;
            let ordering = if let Some((table, wanted)) = self.search {
                // Both DOS aliases and system entries delimit child ranges.
                // Compare NTFS UTF-16 code units through the volume's $UpCase.
                let current = compare_index_name(table, name, wanted)?;
                if past_wanted && current != core::cmp::Ordering::Greater {
                    return Err(EIO);
                }
                current
            } else {
                core::cmp::Ordering::Equal
            };
            // The subtree preceding this separator may contain names <= key.
            // Equal separators are all visited so folded-name collisions
            // cannot be silently resolved to an arbitrary live entry.
            if child && !past_wanted && ordering != core::cmp::Ordering::Less {
                let vcn = u64_at(entry, len - 8)?;
                if !self.child(vcn, work, visitor)? {
                    return Ok(false);
                }
            }
            past_wanted |= ordering == core::cmp::Ordering::Greater;
            let num = reference & REF_MASK;
            let seq = (reference >> 48) as u16;
            if num >= 16 {
                if seq == 0 || num >= self.volume.records {
                    return Err(EIO);
                }
                let parent_ref = u64_at(key, 0)?;
                if parent_ref & REF_MASK != self.parent || (parent_ref >> 48) as u16 != self.seq {
                    return Err(EIO);
                }
                // The key carries the FILE_NAME and directory attribute; no
                // target MFT read during readdir. Lookup subsequently checks
                // sequence, type and the corresponding live FILE_NAME.
                if (namespace != 2 || self.include_dos || self.search.is_some()) && ordering == core::cmp::Ordering::Equal {
                    let attributes = u32_at(key, 56)?;
                    if !visitor(reference, name, attributes, namespace)? {
                        return Ok(false);
                    }
                }
            }
            at = at.checked_add(len).ok_or(OVERFLOW)?;
        }
    }
}

fn compare_index_name(table: &[u8], raw: &[u8], wanted: &[u16]) -> Res<core::cmp::Ordering> {
    for (a, b) in raw.chunks_exact(2).zip(wanted.iter()) {
        let c = upcase(table, u16_at(a, 0)?)?.cmp(b);
        if c != core::cmp::Ordering::Equal {
            return Ok(c);
        }
    }
    Ok((raw.len() / 2).cmp(&wanted.len()))
}

fn walk_index_filtered(
    v: &Volume,
    ctx: *mut c_void,
    parent: u64,
    seq: u16,
    record_scratch: &mut [u8],
    work: &mut [u8],
    search: Option<(&[u8], &[u16])>,
    include_dos: bool,
    mut visitor: impl FnMut(u64, &[u8], u32, u8) -> Res<bool>,
) -> Res<bool> {
    let record = v.record(ctx, parent, record_scratch)?;
    if u16_at(record, 22)? & 2 == 0 || u16_at(record, 16)? != seq {
        return Err(EIO);
    }
    // Callers supply either the full workspace or the tree-only prefix
    // (lookup reserves the last record for listed-file resolution). Check
    // capacity before touching any visitor/output and reserve exact slots.
    let tree_work = if valid_index_work(work.len()) {
        work.len().checked_sub(MAX_RECORD).ok_or(EINVAL)?
    } else if work.len().checked_add(MAX_RECORD).is_some_and(valid_index_work) {
        work.len()
    } else { return Err(EINVAL); };
    let work = work.get_mut(..tree_work).ok_or(EINVAL)?;
    let (bitmap_buf, work) = work.split_at_mut(INDEX_VISITED);
    let (ext_record, work) = work.split_at_mut(MAX_RECORD);
    let (list_buf, work) = work.split_at_mut(MAX_RECORD);
    let (root_buf, work) = work.split_at_mut(MAX_RECORD);
    let tree = if let Some(list) = attr_list(record)? {
        let n = load_attr_list(v, ctx, list, list_buf)?;
        verify_listed_i30_record(
            record,
            list_buf.get(..n).ok_or(EIO)?,
            parent | ((seq as u64) << 48),
        )?;
        IndexTree::from_list(
            v,
            ctx,
            parent,
            seq,
            list_buf.get(..n).ok_or(EIO)?,
            ext_record,
            root_buf,
            bitmap_buf,
        )?
    } else {
        IndexTree::open(record, v.geometry, ctx, bitmap_buf)?
    };
    let root = tree.root;
    let (visited, scratch) = work.split_at_mut(INDEX_VISITED);
    let required = tree.block.checked_mul(INDEX_DEPTH).ok_or(OVERFLOW)?;
    // ENOBUFS is exclusively a pre-emission signal; C can safely retry
    // a larger heap scratch without duplicate names or moved cookies.
    let scratch = scratch.get_mut(..required).ok_or(ENOBUFS)?;
    visited.fill(0);
    let mut walk = IndexWalk {
        tree,
        volume: v,
        ctx,
        parent,
        seq,
        visited,
        search,
        include_dos,
    };
    walk.node(root, 16, scratch, &mut visitor)
}

fn walk_index(
    v: &Volume,
    ctx: *mut c_void,
    parent: u64,
    seq: u16,
    record_scratch: &mut [u8],
    work: &mut [u8],
    mut visitor: impl FnMut(u64, &[u8], u32) -> Res<bool>,
) -> Res<bool> {
    walk_index_filtered(v, ctx, parent, seq, record_scratch, work, None, false,
                        |reference,name,attrs,_namespace| visitor(reference,name,attrs))
}

fn record_has_name(record: &[u8], parent: u64, parent_seq: u16, name: &[u8], namespace:u8) -> Res<bool> {
    let mut found = false;
    visit(record, |a| {
        if a.kind != FILE_NAME { return Ok(()); }
        let value = filename_value(a)?;
        let r = u64_at(value, 0)?;
        if r & REF_MASK == parent && (r >> 48) as u16 == parent_seq {
            let n = *value.get(64).ok_or(EIO)? as usize;
            if bytes(value, 66, n.checked_mul(2).ok_or(OVERFLOW)?)? == name {
                if found || *value.get(65).ok_or(EIO)? != namespace {return Err(EIO);}
                found = true;
            }
        }
        Ok(())
    })?;
    // A directory alias also needs a verified DOS/Win32 pair. Regular info
    // already checks counts; rechecking rare aliases keeps the same rule.
    if found && namespace==2 {record_nlink(record)?;}
    Ok(found)
}

fn record_has_link_name(record: &[u8], parent: u64, seq: u16, name: &[u8], namespace:u8) -> Res<bool> {
    let mut found = false;
    visit(record, |a| {
        if a.kind != FILE_NAME { return Ok(()); }
        let value = filename_value(a)?;
        let n = *value.get(64).ok_or(EIO)? as usize;
        if u64_at(value, 0)? == (parent | ((seq as u64) << 48)) && bytes(value, 66, n.checked_mul(2).ok_or(OVERFLOW)?)? == name {
            if found || *value.get(65).ok_or(EIO)? != namespace || u32_at(value, 56)? & 0x400 == 0 || u32_at(value, 60)? != 0xa000000c { return Err(EIO); }
            found = true;
        }
        Ok(())
    })?;
    Ok(found)
}
fn verify_listed_record_names(record:&[u8],list:&[u8],reference:u64)->Res<()> {
    visit(record,|a|{
        if a.kind!=FILE_NAME {return Ok(());}
        filename_value(a)?;
        let id=u16_at(a.raw,14)?;
        let mut at=0usize;let mut found=false;
        while let Some(e)=next_list_entry(list,&mut at)? {
            if e.reference==reference && e.kind==FILE_NAME && !e.named && e.id==id && e.vcn==0 {
                if found {return Err(EIO);}
                found=true;
            }
        }
        if !found {return Err(EIO);}
        Ok(())
    })
}
// DOS/Win32 pairs can live in different extension records. Validate the
// parent pairing over the bounded attribute list; no pointers to record
// scratch survive another read. Ordinary listed POSIX files skip this pass.
fn verify_listed_dos_parents(v:&Volume,ctx:*mut c_void,num:u64,seq:u16,directory:bool,list:&[u8],scratch:&mut[u8])->Res<()> {
    let mut at=0usize;
    while let Some(e)=next_list_entry(list,&mut at)? {
        if e.kind!=FILE_NAME || e.named {continue;}
        listed_record(v,ctx,num,seq,directory,e,scratch)?;
        let a=listed_stream_attr(scratch.get(..v.geometry.record_size).ok_or(EIO)?,e)?;
        let value=filename_value(a)?;
        if *value.get(65).ok_or(EIO)?!=2 {continue;}
        let parent=u64_at(value,0)?;
        let mut pos=0usize;let mut dos=0u16;let mut win=0u16;
        while let Some(other)=next_list_entry(list,&mut pos)? {
            if other.kind!=FILE_NAME || other.named {continue;}
            listed_record(v,ctx,num,seq,directory,other,scratch)?;
            let a=listed_stream_attr(scratch.get(..v.geometry.record_size).ok_or(EIO)?,other)?;
            let val=filename_value(a)?;
            if u64_at(val,0)?==parent {
                match *val.get(65).ok_or(EIO)? {2=>dos=dos.checked_add(1).ok_or(OVERFLOW)?,1=>win=win.checked_add(1).ok_or(OVERFLOW)?,_=>{}}
            }
        }
        if dos>win {return Err(EIO);}
    }
    Ok(())
}
fn listed_record_has_name(
    v: &Volume,
    ctx: *mut c_void,
    number: u64,
    file_seq: u16,
    directory: bool,
    parent: u64,
    parent_seq: u16,
    name: &[u8],
    namespace:u8,
    scratch: &mut [u8],
    list_buf: &mut [u8],
) -> Res<(bool,u16)> {
    let record = v.record(ctx, number, scratch)?;
    let raw_count=u16_at(record,18)?;
    let list = attr_list(record)?.ok_or(EIO)?;
    let n = load_attr_list(v, ctx, list, list_buf)?;
    let list = list_buf.get(..n).ok_or(EIO)?;
    let mut links=FileLinks::default();
    let check_links = !directory || namespace==2;
    if check_links {verify_listed_record_names(record,list,number|((file_seq as u64)<<48))?;}
    let mut at = 0usize;
    let mut count = 0usize;
    let mut found = false;
    while let Some(e) = next_list_entry(list, &mut at)? {
        count = count.checked_add(1).ok_or(OVERFLOW)?;
        if count > 128 {
            return Err(EOPNOTSUPP);
        }
        if e.kind != FILE_NAME || e.named {
            continue;
        }
        listed_record(v, ctx, number, file_seq, directory, e, scratch)?;
        let rec = scratch.get(..v.geometry.record_size).ok_or(EIO)?;
        let a = listed_stream_attr(rec, e)?;
        if check_links {
            verify_listed_record_names(rec,list,e.reference)?;
            links.observe(a)?;
        }
        if a.flags != 0 || !a.resident {
            return Err(EIO);
        }
        let value = a.value()?;
        let reference = u64_at(value, 0)?;
        let n = *value.get(64).ok_or(EIO)? as usize;
        if *value.get(65).ok_or(EIO)? > 3 {
            return Err(EIO);
        }
        if reference == (parent | ((parent_seq as u64) << 48))
            && bytes(value, 66, n.checked_mul(2).ok_or(OVERFLOW)?)? == name
        {
            if found || *value.get(65).ok_or(EIO)? != namespace {return Err(EIO);}
            found = true;
        }
    }
    let real=if check_links {
        if links.dos!=0 {verify_listed_dos_parents(v,ctx,number,file_seq,directory,list,scratch)?;}
        links.finish(raw_count)?
    } else {2};
    let nlink=if directory {2} else {real};
    Ok((found,nlink))
}
// Directory lookup only needs the listed stream's VCN-zero logical size.
// iget instantiates and validates the *entire* mapping before publishing a
// regular inode/dentry, including every later extent and run. This avoids
// reserving a maximum-size file map for each directory lookup.
fn listed_file_size(
    v: &Volume,
    ctx: *mut c_void,
    number: u64,
    seq: u16,
    scratch: &mut [u8],
    list_buf: &mut [u8],
) -> Res<u64> {
    let record = v.record(ctx, number, scratch)?;
    let list = attr_list(record)?.ok_or(EIO)?;
    let n = load_attr_list(v, ctx, list, list_buf)?;
    let list = list_buf.get(..n).ok_or(EIO)?;
    let mut at = 0usize;
    let mut count = 0usize;
    let mut size = None;
    while let Some(e) = next_list_entry(list, &mut at)? {
        count += 1;
        if count > 128 {
            return Err(EOPNOTSUPP);
        }
        if e.kind != DATA || e.named || e.vcn != 0 {
            continue;
        }
        if size.is_some() {
            return Err(EIO);
        }
        listed_extent(v, ctx, number, seq, e, scratch)?;
        let a = listed_attr(scratch.get(..v.geometry.record_size).ok_or(EIO)?, e)?;
        if a.flags & !0x8001 != 0 {
            return Err(EOPNOTSUPP);
        }
        let n = if a.resident {
            a.value()?.len() as u64
        } else {
            u64_at(a.raw, 48)?
        };
        if n > i64::MAX as u64 {
            return Err(EIO);
        }
        size = Some(n);
    }
    size.ok_or(EOPNOTSUPP)
}
fn index_lookup(
    v: &Volume,
    ctx: *mut c_void,
    parent: u64,
    seq: u16,
    table: &[u8],
    wanted: &[u8],
    dir_record: &mut [u8],
    file_record: &mut [u8],
    work: &mut [u8],
) -> Res<Option<(u64, FileInfo)>> {
    let mut selected = None;
    let mut folded = [0u16; 255];
    let len = folded_name(table, wanted, &mut folded)?;
    let wanted_folded = folded.get(..len).ok_or(EIO)?;
    if !valid_index_work(work.len()) {
        return Err(EINVAL);
    }
    let tree_work = work.len().checked_sub(MAX_RECORD).ok_or(EINVAL)?;
    let (work, list_scratch) = work.split_at_mut(tree_work);
    walk_index_filtered(
        v,
        ctx,
        parent,
        seq,
        dir_record,
        work,
        Some((table, wanted_folded)),
        false,
        |reference, name, attributes, namespace| {
            let is_dir = attributes & 0x10000000 != 0;
            let mut utf8 = [0u8; 255];
            let n = utf16_name(name, &mut utf8)?;
            if !names_equal(table, utf8.get(..n).ok_or(EIO)?, wanted)? {
                return Err(EIO);
            }
            let number = reference & REF_MASK;
            let record = v.record(ctx, number, file_record)?;
            let file_seq = u16_at(record, 16)?;
            let dir = u16_at(record, 22)? & 2 != 0;
            if file_seq != (reference >> 48) as u16 || dir != is_dir {
                return Err(EIO);
            }
            let metadata = if attributes & 0x400 != 0 {
                let size = reparse_target(record, list_scratch)?.ok_or(EIO)?;
                if !record_has_link_name(record, parent, seq, name, namespace)? {
                    return Err(EIO);
                }
                let times = standard_times(record)?;
                FileInfo {
                    size: size as u64,
                    sequence: file_seq,
                    directory: 0,
                    reserved: [1, times.valid, 0],
                    nlink: record_nlink(record)?,
                    times: times.ticks,
                }
            } else if attr_list(record)?.is_some() {
                let (found,nlink) = listed_record_has_name(
                    v,
                    ctx,
                    number,
                    file_seq,
                    dir,
                    parent,
                    seq,
                    name,
                    namespace,
                    file_record,
                    list_scratch,
                )?;
                if !found { return Err(EIO); }
                let size = if dir {
                    0
                } else {
                    listed_file_size(v, ctx, number, file_seq, file_record, list_scratch)?
                };
                // Restore the verified base record for inode cache initialization.
                let record = v.record(ctx, number, file_record)?;
                let times = standard_times(record)?;
                FileInfo {
                    size,
                    sequence: file_seq,
                    directory: dir as u8,
                    reserved: [0, times.valid, 0],
                    nlink,
                    times: times.ticks,
                }
            } else {
                if !record_has_name(record, parent, seq, name, namespace)? {
                    return Err(EIO);
                }
                info(record)?
            };
            if selected.is_some() { return Err(EOPNOTSUPP); } // any duplicate/fold collision
            selected = Some((number, metadata));
            Ok(true)
        },
    )?;
    Ok(selected)
}

#[no_mangle]
pub extern "C" fn rntfs_index_workspace_size() -> usize {
    INDEX_WORK
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_index_iterate(
    ctx: *mut c_void,
    state: *const c_void,
    parent: u64,
    seq: u16,
    mut skip: u64,
    dir_record: *mut u8,
    work: *mut u8,
    work_len: usize,
    cb: *mut c_void,
) -> i32 {
    if ctx.is_null() || dir_record.is_null() || work.is_null() || !valid_index_work(work_len) || cb.is_null() {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    // SAFETY: C allocates fresh independent fixed-size scratch and callback
    // context for one synchronous VFS directory iteration.
    let dir_record = unsafe { slice::from_raw_parts_mut(dir_record, MAX_RECORD) };
    let work = unsafe { slice::from_raw_parts_mut(work, work_len) };
    match walk_index(
        v,
        ctx,
        parent,
        seq,
        dir_record,
        work,
        |reference, name, attributes| {
            let mut utf8 = [0u8; 255];
            let n = utf16_name(name, &mut utf8)?;
            if skip != 0 {
                skip -= 1;
                return Ok(true);
            }
            let emitted = unsafe {
                rntfs_emit_index(
                    cb,
                    reference & REF_MASK,
                    utf8.as_ptr(),
                    n,
                    if attributes & 0x400 != 0 {
                        2
                    } else {
                        (attributes & 0x10000000 != 0) as u8
                    },
                )
            };
            if emitted < 0 {
                Err(emitted)
            } else {
                Ok(emitted == 1)
            }
        },
    ) {
        Ok(_) => 0,
        Err(e) => e,
    }
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_index_lookup(
    ctx: *mut c_void,
    state: *const c_void,
    parent: u64,
    seq: u16,
    table: *const u8,
    wanted: *const u8,
    wanted_len: usize,
    dir_record: *mut u8,
    file_record: *mut u8,
    work: *mut u8,
    work_len: usize,
    number: *mut u64,
    out: *mut FileInfo,
) -> i32 {
    if ctx.is_null()
        || table.is_null()
        || wanted.is_null()
        || wanted_len > 255
        || dir_record.is_null()
        || file_record.is_null()
        || work.is_null() || !valid_index_work(work_len)
        || number.is_null()
        || out.is_null()
    {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    // SAFETY: C provides distinct fresh scratch, immutable table/lookup
    // name, and initialized output storage, all live for this call only.
    let table = unsafe { slice::from_raw_parts(table, UPCASE_BYTES) };
    let wanted = unsafe { slice::from_raw_parts(wanted, wanted_len) };
    let d = unsafe { slice::from_raw_parts_mut(dir_record, MAX_RECORD) };
    let f = unsafe { slice::from_raw_parts_mut(file_record, MAX_RECORD) };
    let w = unsafe { slice::from_raw_parts_mut(work, work_len) };
    match index_lookup(v, ctx, parent, seq, table, wanted, d, f, w) {
        Ok(Some((n, metadata))) => {
            unsafe {
                number.write(n);
                out.write(metadata);
            }
            1
        }
        Ok(None) => 0,
        Err(e) => e,
    }
}

// A bounded, fully walked I30 snapshot for immutable directory inodes.
// Cached names remain in tree order. Lookup still reads and verifies the
// live MFT target's sequence, type and FILE_NAME; entries never authorize
// access by themselves. C publishes only complete successful snapshots.
const DIR_CACHE_LIMIT: usize = 4096;
const DIR_CACHE_NAMES: usize = 1024 * 1024;
#[repr(C)]
#[derive(Clone, Copy)]
struct CachedDirEntry {
    reference: u64,
    name_at: u32,
    raw_len: u16,
    utf8_len: u16,
    directory: u8,
    namespace: u8,
    visible_rank: u16, // number of preceding non-DOS entries
}
const _: () = assert!(size_of::<CachedDirEntry>() == 24);
#[cfg(test)]
const EMPTY_CACHED_ENTRY: CachedDirEntry = CachedDirEntry {
    reference: 0,
    name_at: 0,
    raw_len: 0,
    utf8_len: 0,
    directory: 0,
    namespace: 0,
    visible_rank: 0,
};

impl CachedDirEntry {
    fn raw<'a>(&self, arena: &'a [u8]) -> Res<&'a [u8]> {
        if self.raw_len == 0 || self.raw_len > 510 || self.raw_len % 2 != 0 {
            return Err(EIO);
        }
        bytes(arena, self.name_at as usize, self.raw_len as usize)
    }
    fn utf8<'a>(&self, arena: &'a [u8]) -> Res<&'a [u8]> {
        if self.utf8_len == 0 || self.utf8_len > 255 {
            return Err(EIO);
        }
        let at = (self.name_at as usize)
            .checked_add(self.raw_len as usize)
            .ok_or(OVERFLOW)?;
        bytes(arena, at, self.utf8_len as usize)
    }
}

fn dir_cache_capacity(
    v: &Volume,
    ctx: *mut c_void,
    parent: u64,
    seq: u16,
    scratch: &mut [u8],
    bitmap_buf: &mut [u8],
) -> Res<(usize, usize)> {
    let record = v.record(ctx, parent, scratch)?;
    let parent_info = info(record)?;
    if parent_info.directory == 0 || parent_info.sequence != seq {
        return Err(EIO);
    }
    let tree = IndexTree::open(record, v.geometry, ctx, bitmap_buf)?;
    let allocation = tree.allocation.as_ref().map_or(0, |(_, init)| *init);
    let bytes = (tree.root.len() as u64)
        .checked_add(allocation)
        .ok_or(OVERFLOW)?;
    // Every nonterminal FILE_NAME key is >= 66+2 bytes and its index
    // entry header is 16 bytes. 80 is a deliberately conservative divisor.
    // UTF-16 bytes occupy a subset of index bytes; UTF-8 needs at most
    // three bytes for one UTF-16 code unit. Thus both spellings together
    // occupy at most 2.5 * index bytes. Bound the reserve conservatively.
    let entries = (bytes / 80 + 1).min(DIR_CACHE_LIMIT as u64) as usize;
    let names = bytes
        .checked_mul(3)
        .ok_or(OVERFLOW)?
        .min(DIR_CACHE_NAMES as u64) as usize;
    if names == 0 {
        return Err(EIO);
    }
    Ok((entries, names))
}

fn collect_dir_cache(
    v: &Volume,
    ctx: *mut c_void,
    parent: u64,
    seq: u16,
    table: &[u8],
    dir_record: &mut [u8],
    work: &mut [u8],
    entries: &mut [CachedDirEntry],
    arena: &mut [u8],
) -> Res<usize> {
    let mut count = 0usize;
    let mut visible = 0u16;
    let mut used = 0usize;
    let mut previous = [0u16; 255];
    let mut previous_len = 0usize;
    walk_index_filtered(
        v,
        ctx,
        parent,
        seq,
        dir_record,
        work,
        None,
        true, // keep DOS aliases for lookup, not readdir
        |reference, name, directory, namespace| {
            if count != 0
                && compare_index_name(table, name, previous.get(..previous_len).ok_or(EIO)?)?
                    == core::cmp::Ordering::Less
            {
                return Err(EIO); // don't binary search an unsorted/corrupt snapshot
            }
            let entry = entries.get_mut(count).ok_or(EOPNOTSUPP)?;
            let mut utf8 = [0u8; 255];
            let utf8_len = utf16_name(name, &mut utf8)?;
            let utf8 = utf8.get(..utf8_len).ok_or(EIO)?;
            let folded = folded_name(table, utf8, &mut previous)?;
            let middle = used.checked_add(name.len()).ok_or(OVERFLOW)?;
            let end = middle.checked_add(utf8_len).ok_or(OVERFLOW)?;
            arena
                .get_mut(used..middle)
                .ok_or(EOPNOTSUPP)?
                .copy_from_slice(name);
            arena
                .get_mut(middle..end)
                .ok_or(EOPNOTSUPP)?
                .copy_from_slice(utf8);
            entry.name_at = u32::try_from(used).map_err(|_| OVERFLOW)?;
            used = end;
            entry.reference = reference;
            entry.raw_len = u16::try_from(name.len()).map_err(|_| OVERFLOW)?;
            entry.utf8_len = u16::try_from(utf8_len).map_err(|_| OVERFLOW)?;
            entry.directory = if directory & 0x400 != 0 { 2 } else { (directory & 0x10000000 != 0) as u8 };
            entry.namespace = namespace;
            entry.visible_rank = visible;
            if namespace != 2 { visible = visible.checked_add(1).ok_or(OVERFLOW)?; }
            previous_len = folded;
            count = count.checked_add(1).ok_or(OVERFLOW)?;
            Ok(true)
        },
    )?;
    Ok(count)
}

fn cached_dir_lookup(
    v: &Volume,
    ctx: *mut c_void,
    parent: u64,
    seq: u16,
    table: &[u8],
    wanted: &[u8],
    entries: &[CachedDirEntry],
    arena: &[u8],
    file_record: &mut [u8],
) -> Res<Option<(u64, FileInfo)>> {
    use core::cmp::Ordering;
    let mut folded = [0u16; 255];
    let len = folded_name(table, wanted, &mut folded)?;
    let wanted_folded = folded.get(..len).ok_or(EIO)?;
    let mut lo = 0usize;
    let mut hi = entries.len();
    // Find the lower bound. Equal folded names may represent a case
    // sensitive collision; validate every equal candidate, like the walker.
    while lo < hi {
        let middle = lo
            .checked_add(hi.checked_sub(lo).ok_or(EIO)? / 2)
            .ok_or(OVERFLOW)?;
        let e = entries.get(middle).ok_or(EIO)?;
        let raw = e.raw(arena)?;
        if compare_index_name(table, raw, wanted_folded)? == Ordering::Less {
            lo = middle.checked_add(1).ok_or(OVERFLOW)?;
        } else {
            hi = middle;
        }
    }
    let mut selected = None;
    for e in entries.get(lo..).ok_or(EIO)? {
        let raw = e.raw(arena)?;
        if compare_index_name(table, raw, wanted_folded)? != Ordering::Equal {
            break;
        }
        if !names_equal(table, e.utf8(arena)?, wanted)? {
            return Err(EIO);
        }
        let number = e.reference & REF_MASK;
        let record = v.record_prefetch(ctx, number, file_record)?;
        if e.namespace > 3 {return Err(EIO);}
        if e.directory == 2 { return Err(EOPNOTSUPP); }
        let metadata = info(record)?;
        if metadata.sequence != (e.reference >> 48) as u16
            || metadata.directory != e.directory
            || !record_has_name(record, parent, seq, raw, e.namespace)?
        {
            return Err(EIO);
        }
        if selected.is_some() { return Err(EOPNOTSUPP); }
        selected = Some((number, metadata));
    }
    Ok(selected)
}

#[no_mangle]
pub extern "C" fn rntfs_dir_cache_entry_size() -> usize {
    size_of::<CachedDirEntry>()
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_dir_cache_capacity(
    ctx: *mut c_void,
    state: *const c_void,
    parent: u64,
    seq: u16,
    scratch: *mut u8,
    bitmap: *mut u8,
    name_capacity: *mut usize,
) -> i32 {
    if ctx.is_null() || scratch.is_null() || bitmap.is_null() || name_capacity.is_null() {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let scratch = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let bitmap = unsafe { slice::from_raw_parts_mut(bitmap, INDEX_VISITED) };
    match dir_cache_capacity(v, ctx, parent, seq, scratch, bitmap) {
        Ok((n,names)) => { unsafe { name_capacity.write(names) }; n as i32 }
        Err(e) => e,
    }
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_collect_dir_cache(
    ctx: *mut c_void,
    state: *const c_void,
    parent: u64,
    seq: u16,
    table: *const u8,
    scratch: *mut u8,
    work: *mut u8,
    work_len: usize,
    output: *mut c_void,
    capacity: usize,
    names: *mut u8,
    name_capacity: usize,
) -> i32 {
    if ctx.is_null()
        || table.is_null()
        || scratch.is_null()
        || work.is_null() || !valid_index_work(work_len)
        || output.is_null()
        || capacity == 0
        || capacity > DIR_CACHE_LIMIT
        || names.is_null()
        || name_capacity == 0
        || name_capacity > DIR_CACHE_NAMES
    {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    // C owns zeroed aligned output and independent scratch, with no readers
    // until the successful returned count is published under the inode lock.
    let entries = unsafe { slice::from_raw_parts_mut(output.cast::<CachedDirEntry>(), capacity) };
    let table = unsafe { slice::from_raw_parts(table, UPCASE_BYTES) };
    let scratch = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let work = unsafe { slice::from_raw_parts_mut(work, work_len) };
    let names = unsafe { slice::from_raw_parts_mut(names, name_capacity) };
    match collect_dir_cache(v, ctx, parent, seq, table, scratch, work, entries, names) {
        Ok(n) => n as i32,
        Err(e) => e,
    }
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_cached_dir_lookup(
    ctx: *mut c_void,
    state: *const c_void,
    parent: u64,
    seq: u16,
    table: *const u8,
    wanted: *const u8,
    wanted_len: usize,
    cache: *const c_void,
    count: usize,
    names: *const u8,
    name_capacity: usize,
    file_record: *mut u8,
    number: *mut u64,
    out: *mut FileInfo,
) -> i32 {
    if ctx.is_null()
        || table.is_null()
        || wanted.is_null()
        || wanted_len > 255
        || cache.is_null()
        || count > DIR_CACHE_LIMIT
        || names.is_null()
        || name_capacity == 0
        || name_capacity > DIR_CACHE_NAMES
        || file_record.is_null()
        || number.is_null()
        || out.is_null()
    {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let entries = unsafe { slice::from_raw_parts(cache.cast::<CachedDirEntry>(), count) };
    let table = unsafe { slice::from_raw_parts(table, UPCASE_BYTES) };
    let wanted = unsafe { slice::from_raw_parts(wanted, wanted_len) };
    let file = unsafe { slice::from_raw_parts_mut(file_record, MAX_RECORD) };
    let names = unsafe { slice::from_raw_parts(names, name_capacity) };
    match cached_dir_lookup(v, ctx, parent, seq, table, wanted, entries, names, file) {
        Ok(Some((n, metadata))) => {
            unsafe {
                number.write(n);
                out.write(metadata);
            }
            1
        }
        Ok(None) => 0,
        Err(e) => e,
    }
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_cached_dir_iterate(
    cache: *const c_void,
    count: usize,
    names: *const u8,
    name_capacity: usize,
    skip: u64,
    cb: *mut c_void,
) -> i32 {
    if cache.is_null()
        || count > DIR_CACHE_LIMIT
        || cb.is_null()
        || names.is_null()
        || name_capacity == 0
        || name_capacity > DIR_CACHE_NAMES
    {
        return EINVAL;
    }
    if skip >= count as u64 {
        return 0;
    }
    let entries = unsafe { slice::from_raw_parts(cache.cast::<CachedDirEntry>(), count) };
    // ctx cookie counts visible entries only; hidden aliases do not consume
    // a cookie. Binary search the monotonic visible rank for exact resumption.
    let start = entries.partition_point(|e| (e.visible_rank as u64) < skip);
    let Some(entries) = entries.get(start..) else {return EIO;};
    let names = unsafe { slice::from_raw_parts(names, name_capacity) };
    for e in entries {
        if e.namespace > 3 || e.visible_rank as usize > count {return EIO;}
        if e.namespace == 2 {continue;}
        let Ok(name) = e.utf8(names) else {
            return EIO;
        };
        let rc = unsafe {
            rntfs_emit_index(
                cb,
                e.reference & REF_MASK,
                name.as_ptr(),
                name.len(),
                e.directory,
            )
        };
        if rc < 0 {
            return rc;
        }
        if rc != 1 {
            break;
        }
    }
    0
}

/// Immutable data mapping parsed once when the VFS instantiates an inode.
struct FileMapping<T = [Run; MAX_RUNS]> {
    size: u64,
    initialized: u64,
    resident_len: Option<usize>,
    runs: RunStorage<T>,
    compression_unit: u64,
    listed: bool,
}
impl FileMapping {
    fn new(
        v: &Volume,
        ctx: *mut c_void,
        number: u64,
        seq: u16,
        scratch: &mut [u8],
        resident: &mut [u8],
    ) -> Res<Self> {
        Self::new_with_storage(
            v,
            ctx,
            number,
            seq,
            scratch,
            resident,
            [EMPTY_RUN; MAX_RUNS],
            EOPNOTSUPP,
        )
    }
    #[cfg(test)]
    fn from_record(v: &Volume, seq: u16, record: &[u8], resident: &mut [u8]) -> Res<Self> {
        Self::from_record_with_storage(v,seq,record,resident,[EMPTY_RUN; MAX_RUNS],EOPNOTSUPP)
    }
}
impl<T: AsRef<[Run]> + AsMut<[Run]>> FileMapping<T> {
    fn new_with_storage(
        v: &Volume,
        ctx: *mut c_void,
        number: u64,
        seq: u16,
        scratch: &mut [u8],
        resident: &mut [u8],
        storage: T,
        capacity_error: i32,
    ) -> Res<Self> {
        let record = v.record(ctx, number, scratch)?;
        if u16_at(record, 16)? != seq || u16_at(record, 22)? & 2 != 0 {
            return Err(EIO);
        }
        if let Some(list) = attr_list(record)? {
            let n = load_attr_list(v, ctx, list, resident)?;
            return Self::from_list(
                v,
                ctx,
                number,
                seq,
                scratch,
                resident,
                n,
                storage,
                capacity_error,
            );
        }
        Self::from_record_with_storage(v, seq, record, resident, storage, capacity_error)
    }

    fn from_record_with_storage(v: &Volume, seq: u16, record: &[u8], resident: &mut [u8], storage: T, capacity_error: i32) -> Res<Self> {
        // Checked-record fast path has no extension I/O context. Fall
        // back to full inode mapping if this base record has a list.
        if attr_list(record)?.is_some() || u64_at(record, 32)? != 0 {
            return Err(EOPNOTSUPP);
        }
        let metadata = info(record)?;
        if metadata.sequence != seq || metadata.directory != 0 {
            return Err(EIO);
        }
        let mut runs = RunStorage::empty(storage);
        match data_attr(record)? {
            Some(a) if a.resident => {
                let bytes = a.value()?;
                resident
                    .get_mut(..bytes.len())
                    .ok_or(EIO)?
                    .copy_from_slice(bytes);
                Ok(Self {
                    size: bytes.len() as u64,
                    initialized: bytes.len() as u64,
                    resident_len: Some(bytes.len()),
                    runs,
                    compression_unit: 0,
                    listed: false,
                })
            }
            Some(a) => {
                let (size, initialized, compression_unit) = if a.flags & 1 != 0 {
                    a.compressed_into(v.geometry, &mut runs, capacity_error)?
                } else {
                    if a.flags & 0x4001 != 0 || u64_at(a.raw, 16)? != 0 {
                        return Err(EOPNOTSUPP);
                    }
                    let run_offset = u16_at(a.raw, 32)? as usize;
                    if run_offset < 64 {
                        return Err(EIO);
                    }
                    runs.append_encoded(
                        a.raw.get(run_offset..).ok_or(EIO)?,
                        v.geometry,
                        true,
                        true,
                        capacity_error,
                    )?;
                    let size = u64_at(a.raw, 48)?;
                    let initialized = u64_at(a.raw, 56)?;
                    if initialized > size || size > i64::MAX as u64 || size > runs.covered {
                        return Err(EIO);
                    }
                    let clusters = runs.covered.checked_div(v.geometry.cluster).ok_or(EIO)?;
                    if clusters > 0
                        && u64_at(a.raw, 24)?.checked_add(1).ok_or(OVERFLOW)? != clusters
                    {
                        return Err(EIO);
                    }
                    (size, initialized, 0)
                };
                Ok(Self {
                    size,
                    initialized,
                    resident_len: None,
                    runs,
                    compression_unit,
                    listed: false,
                })
            }
            None => Ok(Self {
                size: 0,
                initialized: 0,
                resident_len: Some(0),
                runs,
                compression_unit: 0,
                listed: false,
            }),
        }
    }

    fn from_list(
        v: &Volume,
        ctx: *mut c_void,
        number: u64,
        seq: u16,
        scratch: &mut [u8],
        list_buf: &mut [u8],
        n: usize,
        storage: T,
        capacity_error: i32,
    ) -> Res<Self> {
        let list = list_buf.get(..n).ok_or(EIO)?;
        let base = v.record(ctx, number, scratch)?;
        verify_listed_record_data(base, list, number | ((seq as u64) << 48))?;
        let mut at = 0usize;
        let mut all = RunStorage::empty(storage);
        let mut meta = None;
        let mut resident_entry = None;
        let mut entries = 0usize;
        let mut data_entries = 0usize;
        let mut last_kind = 0u32;
        while let Some(e) = next_list_entry(list, &mut at)? {
            entries = entries.checked_add(1).ok_or(OVERFLOW)?;
            if entries > 128 || e.kind < last_kind {
                return Err(EIO);
            }
            last_kind = e.kind;
            if e.kind != DATA || e.named {
                continue;
            }
            data_entries = data_entries.checked_add(1).ok_or(OVERFLOW)?;
            if data_entries > 128 || resident_entry.is_some() {
                return Err(EOPNOTSUPP);
            }
            if e.vcn != all.covered.checked_div(v.geometry.cluster).ok_or(EIO)? {
                return Err(EIO);
            }
            listed_extent(v, ctx, number, seq, e, scratch)?;
            let rec = scratch.get(..v.geometry.record_size).ok_or(EIO)?;
            verify_listed_record_data(rec, list, e.reference)?;
            let a = listed_attr(rec, e)?;
            if a.flags & !0x8001 != 0 {
                return Err(EOPNOTSUPP);
            }
            if a.resident {
                if meta.is_some() || data_entries != 1 {
                    return Err(EIO);
                }
                resident_entry = Some(e);
                continue;
            }
            // NTFS mapping pairs restart their LCN accumulator per extent.
            let start = u16_at(a.raw, 32)? as usize;
            if start < 64 {
                return Err(EIO);
            }
            let previous_covered = all.covered;
            all.append_encoded(
                a.raw.get(start..).ok_or(EIO)?,
                v.geometry,
                true,
                true,
                capacity_error,
            )?;
            let clusters = all
                .covered
                .checked_sub(previous_covered)
                .ok_or(EIO)?
                .checked_div(v.geometry.cluster)
                .ok_or(EIO)?;
            if clusters == 0
                || e.vcn.checked_add(clusters).ok_or(OVERFLOW)?
                    != u64_at(a.raw, 24)?.checked_add(1).ok_or(OVERFLOW)?
            {
                return Err(EIO);
            }
            let unit = if a.flags & 1 != 0 {
                let exponent = u16_at(a.raw, 34)?;
                // First segment owns compression metadata. Later segments
                // legitimately carry either zero (stock ntfs3) or four
                // (ntfs-3g/Windows); both inherit the first segment's unit.
                if a.flags != 1
                    || v.geometry.cluster > 4096
                    || (e.vcn == 0 && exponent != 4)
                    || (e.vcn != 0 && exponent != 0 && exponent != 4)
                {
                    return Err(EOPNOTSUPP);
                }
                v.geometry.cluster.checked_mul(16).ok_or(OVERFLOW)?
            } else {
                0
            };
            if e.vcn == 0 {
                if unit != 0 && start < 72 {
                    return Err(EIO);
                }
                let alloc = u64_at(a.raw, 40)?;
                let size = u64_at(a.raw, 48)?;
                let initialized = u64_at(a.raw, 56)?;
                let compressed = if unit != 0 { u64_at(a.raw, 64)? } else { 0 };
                if initialized > size || size > i64::MAX as u64 || size > alloc {
                    return Err(EIO);
                }
                meta = Some((a.flags, unit, alloc, size, initialized, compressed));
            } else {
                let (flags, first_unit, _, _, _, _) = meta.ok_or(EIO)?;
                if flags != a.flags || first_unit != unit {
                    return Err(EIO);
                }
            }
        }
        if data_entries == 0 {
            return Err(EOPNOTSUPP);
        }
        if let Some(e) = resident_entry {
            listed_extent(v, ctx, number, seq, e, scratch)?;
            let a = listed_attr(scratch.get(..v.geometry.record_size).ok_or(EIO)?, e)?;
            let value = a.value()?;
            list_buf
                .get_mut(..value.len())
                .ok_or(EIO)?
                .copy_from_slice(value);
            return Ok(Self {
                size: value.len() as u64,
                initialized: value.len() as u64,
                resident_len: Some(value.len()),
                runs: all,
                compression_unit: 0,
                listed: true,
            });
        }
        let (flags, unit, alloc, size, initialized, compressed) = meta.ok_or(EIO)?;
        if all.covered != alloc || size > all.covered {
            return Err(EIO);
        }
        if unit != 0 {
            if all.covered.checked_rem(unit).ok_or(EIO)? != 0 {
                return Err(EIO);
            }
            let mut used = 0u64;
            let mut sparse = false;
            for r in all.all()? {
                if r.disk == SPARSE {
                    sparse = true;
                } else {
                    if sparse && r.logical.checked_rem(unit).ok_or(EIO)? != 0 {
                        return Err(EIO);
                    }
                    sparse = false;
                    used = used.checked_add(r.bytes).ok_or(OVERFLOW)?;
                }
            }
            if used != compressed {
                return Err(EIO);
            }
        } else if flags == 0 && all.all()?.iter().any(|r| r.disk == SPARSE) {
            return Err(EIO);
        }
        Ok(Self {
            size,
            initialized,
            resident_len: None,
            runs: all,
            compression_unit: unit,
            listed: true,
        })
    }
}
impl<T: AsRef<[Run]>> FileMapping<T> {
    #[cfg(test)]
    fn read(
        &self,
        v: &Volume,
        ctx: *mut c_void,
        off: u64,
        out: &mut [u8],
        resident: Option<&[u8]>,
    ) -> Res<usize> {
        self.read_mode(v, ctx, off, out, resident, false)
    }
    fn read_mode(
        &self,
        v: &Volume,
        ctx: *mut c_void,
        off: u64,
        out: &mut [u8],
        resident: Option<&[u8]>,
        bulk: bool,
    ) -> Res<usize> {
        if self.compression_unit != 0 {
            return Err(EOPNOTSUPP);
        }
        let n = self.size.saturating_sub(off).min(out.len() as u64) as usize;
        if n == 0 {
            return Ok(0);
        }
        let output = out.get_mut(..n).ok_or(EIO)?;
        if let Some(len) = self.resident_len {
            let at = usize::try_from(off).map_err(|_| OVERFLOW)?;
            output.copy_from_slice(bytes(
                resident.ok_or(EINVAL)?.get(..len).ok_or(EIO)?,
                at,
                n,
            )?);
        } else {
            let active_len = self.initialized.saturating_sub(off).min(n as u64) as usize;
            let (active, tail) = output.split_at_mut(active_len);
            self.runs.read_mode(ctx, v.geometry, off, active, bulk)?;
            tail.fill(0);
        }
        Ok(n)
    }

    fn compressed_read(
        &self,
        v: &Volume,
        ctx: *mut c_void,
        off: u64,
        out: &mut [u8],
        scratch: &mut [u8],
        unit_buf: &mut [u8],
        cached: &mut u64,
    ) -> Res<usize> {
        let unit = self.compression_unit;
        if unit == 0
            || unit > 65536
            || scratch.len() != unit as usize
            || unit_buf.len() != unit as usize
        {
            return Err(EINVAL);
        }
        let n = self.size.saturating_sub(off).min(out.len() as u64) as usize;
        let active = self.initialized.saturating_sub(off).min(n as u64) as usize;
        let output = out.get_mut(..n).ok_or(EIO)?;
        let (mut output, tail) = output.split_at_mut(active);
        tail.fill(0);
        let mut at = off;
        while !output.is_empty() {
            let base = at & !(unit.checked_sub(1).ok_or(EIO)?);
            if *cached != base {
                *cached = u64::MAX;
                let end = base.checked_add(unit).ok_or(OVERFLOW)?;
                let mut allocated = 0u64;
                for r in self.runs.from_offset(base)? {
                    if r.logical >= end {
                        break;
                    }
                    let start = base.max(r.logical);
                    let stop = end.min(r.logical.checked_add(r.bytes).ok_or(OVERFLOW)?);
                    if start < stop && r.disk != SPARSE {
                        allocated = allocated
                            .checked_add(stop.checked_sub(start).ok_or(EIO)?)
                            .ok_or(OVERFLOW)?;
                    }
                }
                if allocated == 0 {
                    unit_buf.fill(0);
                } else if allocated == unit {
                    self.runs.read(ctx, v.geometry, base, unit_buf)?;
                } else {
                    let compressed = scratch.get_mut(..allocated as usize).ok_or(EIO)?;
                    self.runs.read(ctx, v.geometry, base, compressed)?;
                    let required = self.initialized.saturating_sub(base).min(unit) as usize;
                    lznt1::decode(compressed, unit_buf, required)?;
                }
                *cached = base;
            }
            let relative = at.checked_sub(base).ok_or(EIO)? as usize;
            let take = (unit as usize)
                .checked_sub(relative)
                .ok_or(EIO)?
                .min(output.len());
            let (part, rest) = output.split_at_mut(take);
            part.copy_from_slice(bytes(unit_buf, relative, take)?);
            output = rest;
            at = at.checked_add(take as u64).ok_or(OVERFLOW)?;
        }
        Ok(n)
    }
    fn prefetch(&self, ctx: *mut c_void, off: u64, len: usize) -> Res<()> {
        if self.compression_unit != 0 || self.resident_len.is_some() || off >= self.initialized {
            return Ok(());
        }
        let end = off
            .checked_add(len.min(2 * 1024 * 1024) as u64)
            .ok_or(OVERFLOW)?
            .min(self.initialized);
        for r in self.runs.from_offset(off)? {
            if r.logical >= end {
                break;
            }
            if r.disk == SPARSE {
                continue;
            }
            let run_end = r.logical.checked_add(r.bytes).ok_or(OVERFLOW)?;
            let start = off.max(r.logical);
            let stop = end.min(run_end);
            if start < stop {
                let disk = r.disk.checked_add(start - r.logical).ok_or(OVERFLOW)?;
                // SAFETY: mapped physical range was validated against the
                // source volume at inode instantiation. C queues reads only.
                unsafe { rntfs_readahead_disk(ctx, disk, (stop - start) as usize) };
            }
        }
        Ok(())
    }
}

// The opt-in write experiment changes existing user data blocks only.
// First prove that the *entire* mapping is plain, initialized, allocated and
// exclusively owned by this MFT data attribute; no metadata updates.
// Corrupt/unsupported layouts fail closed. This is not a full NTFS scrub.
const WRITE_BLOCK: u64 = 4096;
const MAX_WRITE_FILE: u64 = 1024 * 1024 * 1024;
const MAX_WRITE_BLOCKS: usize = MAX_BULK_IO / WRITE_BLOCK as usize;

fn overlap(a: Run, b: Run) -> Res<bool> {
    if a.disk == SPARSE || b.disk == SPARSE {
        return Ok(false);
    }
    let ae = a.disk.checked_add(a.bytes).ok_or(OVERFLOW)?;
    let be = b.disk.checked_add(b.bytes).ok_or(OVERFLOW)?;
    Ok(a.disk < be && b.disk < ae)
}

fn check_plain_map<T: AsRef<[Run]>>(v: &Volume, number: u64, f: &FileMapping<T>) -> Res<()> {
    if number < 16
        || f.runs.count > MAX_RUNS
        || v.requires_ro()
        || f.listed
        || f.compression_unit != 0
        || f.resident_len.is_some()
        || f.size == 0
        || f.size > MAX_WRITE_FILE
        || f.initialized == 0
        || v.geometry.cluster < WRITE_BLOCK
    {
        return Err(EOPNOTSUPP);
    }
    let runs = f.runs.all()?;
    if runs.is_empty() || f.runs.covered < f.size {
        return Err(EIO);
    }
    let mut logical = 0;
    for (i, r) in runs.iter().enumerate() {
        if r.bytes == 0 || r.bytes % WRITE_BLOCK != 0 || r.logical != logical {
            return Err(EOPNOTSUPP);
        }
        logical = logical.checked_add(r.bytes).ok_or(OVERFLOW)?;
        if r.disk == SPARSE {
            continue;
        }
        if r.disk % WRITE_BLOCK != 0
            || r.disk < 16 * 1024
            || r.disk.checked_add(r.bytes).ok_or(OVERFLOW)?
                > v.geometry.volume_bytes.saturating_sub(v.geometry.cluster)
        {
            return Err(EOPNOTSUPP);
        }
        for other in runs.get(..i).ok_or(EIO)? {
            if overlap(*r, *other)? {
                return Err(EUCLEAN);
            }
        }
        for other in v.mft.values.get(..v.mft.count).ok_or(EIO)? {
            if overlap(*r, *other)? {
                return Err(EUCLEAN);
            }
        }
    }
    if logical != f.runs.covered {
        return Err(EUCLEAN);
    }
    Ok(())
}

fn verify_write_mapping<T: AsRef<[Run]>>(
    v: &Volume,
    ctx: *mut c_void,
    number: u64,
    seq: u16,
    f: &FileMapping<T>,
    record: &mut [u8],
    bitmap_buf: &mut [u8],
) -> Res<()> {
    check_plain_map(v, number, f)?;
    let own = v.record(ctx, number, record)?;
    if info(own)?.sequence != seq || info(own)?.directory != 0 {
        return Err(EUCLEAN);
    }
    let mut have_si = false;
    visit(own, |a| {
        if a.kind == 0x10 {
            let attrs = u32_at(a.value()?, 32)?;
            // Readonly, system, reparse, compressed, encrypted.
            if attrs & (0x1 | 0x4 | 0x400 | 0x800 | 0x4000) != 0 {
                return Err(EOPNOTSUPP);
            }
            have_si = true;
        }
        Ok(())
    })?;
    if !have_si {
        return Err(EUCLEAN);
    }
    let a = data_attr(own)?.ok_or(EIO)?;
    if a.flags & !0x8000 != 0 {
        return Err(EOPNOTSUPP);
    }
    let (own_runs, size, initialized) = a.nonresident(v.geometry, true)?;
    if own_runs.all()? != f.runs.all()?
        || own_runs.covered != f.runs.covered
        || size != f.size
        || initialized != f.initialized
    {
        return Err(EUCLEAN);
    }
    // Scan every initialized, active record, including extension records.
    // Refuse attribute lists instead of guessing at unsupported ownership.
    // Physical runs of all other attributes (named or unnamed) must not
    // overlap any target run. ntfs metadata streams are included.
    let target = f.runs.all()?;
    let mut matched = false;
    for n in 0..v.records {
        let entry = match v.raw_record(ctx, n, record) {
            Ok(x) => x,
            Err(ENOENT) => continue,
            Err(e) => return Err(e),
        };
        visit(entry, |a| {
            if a.kind == ATTR_LIST {
                return Err(EOPNOTSUPP);
            }
            if a.resident {
                return Ok(());
            }
            if n == number && a.kind == DATA && !a.named {
                if matched || a.flags & !0x8000 != 0 {
                    return Err(EUCLEAN);
                }
                matched = true;
                return Ok(());
            }
            let start_vcn = u64_at(a.raw, 16)?;
            let end_vcn = u64_at(a.raw, 24)?;
            let off = u16_at(a.raw, 32)? as usize;
            if off < 64 {
                return Err(EIO);
            }
            let runs = Runs::decode(a.raw.get(off..).ok_or(EIO)?, v.geometry, true)?;
            let clusters = runs.covered.checked_div(v.geometry.cluster).ok_or(EIO)?;
            if clusters != 0
                && end_vcn
                    .checked_sub(start_vcn)
                    .and_then(|x| x.checked_add(1))
                    != Some(clusters)
            {
                return Err(EUCLEAN);
            }
            for b in runs.values.get(..runs.count).ok_or(EIO)? {
                for r in target {
                    if overlap(*r, *b)? {
                        return Err(EUCLEAN);
                    }
                }
            }
            Ok(())
        })?;
    }
    if !matched {
        return Err(EUCLEAN);
    }
    // NTFS $Bitmap (MFT record 6) must mark every target cluster allocated.
    let bitmap_seq = info(v.record(ctx, 6, record)?)?.sequence;
    for r in target {
        if r.disk == SPARSE {
            continue;
        }
        let first = r.disk.checked_div(v.geometry.cluster).ok_or(EIO)?;
        let clusters = r.bytes.checked_div(v.geometry.cluster).ok_or(EIO)?;
        let end = first.checked_add(clusters).ok_or(OVERFLOW)?;
        let mut current = first;
        while current < end {
            let start_byte = current / 8;
            let stop_byte = end.checked_add(7).ok_or(OVERFLOW)? / 8;
            let len = stop_byte
                .checked_sub(start_byte)
                .ok_or(EIO)?
                .min(bitmap_buf.len() as u64) as usize;
            if len == 0 {
                return Err(EIO);
            }
            let buf = bitmap_buf.get_mut(..len).ok_or(EIO)?;
            if read_file(v, ctx, 6, bitmap_seq, start_byte, buf, record)? != len {
                return Err(EUCLEAN);
            }
            let stop = end.min(
                start_byte
                    .checked_add(len as u64)
                    .ok_or(OVERFLOW)?
                    .checked_mul(8)
                    .ok_or(OVERFLOW)?,
            );
            while current < stop {
                let b = *buf
                    .get((current / 8).checked_sub(start_byte).ok_or(EIO)? as usize)
                    .ok_or(EIO)?;
                if b & (1u8 << (current % 8)) == 0 {
                    return Err(EUCLEAN);
                }
                current = current.checked_add(1).ok_or(OVERFLOW)?;
            }
        }
    }
    Ok(())
}

fn plan_overwrite<T: AsRef<[Run]>>(
    v: &Volume,
    number: u64,
    f: &FileMapping<T>,
    off: u64,
    len: usize,
    plan: &mut [u64],
) -> Res<()> {
    check_plain_map(v, number, f)?;
    if len == 0 || len > MAX_BULK_IO {
        return Err(EINVAL);
    }
    let end = off.checked_add(len as u64).ok_or(OVERFLOW)?;
    if end > f.initialized || end > f.size {
        return Err(EOPNOTSUPP);
    }
    let start = off & !(WRITE_BLOCK - 1);
    let aligned_end = end.checked_add(WRITE_BLOCK - 1).ok_or(OVERFLOW)? & !(WRITE_BLOCK - 1);
    let span = aligned_end.checked_sub(start).ok_or(EIO)?;
    if span > MAX_BULK_IO as u64 || span / WRITE_BLOCK != plan.len() as u64 {
        return Err(EINVAL);
    }
    // A final incomplete logical block is safe if all physical bytes are
    // allocated; C reads and preserves untouched bytes (including slack),
    // and the user-request end is still <= initialized size.
    if aligned_end > f.runs.covered {
        return Err(EOPNOTSUPP);
    }
    let runs = f.runs.all()?;
    for (i, slot) in plan.iter_mut().enumerate() {
        let at = start
            .checked_add((i as u64).checked_mul(WRITE_BLOCK).ok_or(OVERFLOW)?)
            .ok_or(OVERFLOW)?;
        let end = at.checked_add(WRITE_BLOCK).ok_or(OVERFLOW)?;
        let mut found = None;
        for r in runs {
            if at >= r.logical && end <= r.logical.checked_add(r.bytes).ok_or(OVERFLOW)? {
                if found.is_some() {
                    return Err(EUCLEAN);
                }
                if r.disk == SPARSE {
                    return Err(EOPNOTSUPP);
                }
                found = Some(
                    r.disk
                        .checked_add(at.checked_sub(r.logical).ok_or(EIO)?)
                        .ok_or(OVERFLOW)?,
                );
            }
        }
        *slot = found.ok_or(EUCLEAN)?;
    }
    Ok(())
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_verify_overwrite(
    ctx: *mut c_void,
    state: *const c_void,
    file_state: *const c_void,
    number: u64,
    seq: u16,
    scratch: *mut u8,
    bitmap: *mut u8,
) -> i32 {
    if ctx.is_null() || scratch.is_null() || bitmap.is_null() {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let f = match unsafe { cached_mapping(file_state) } {
        Ok(f) => f,
        Err(e) => return e,
    };
    // SAFETY: C owns two distinct temporary 4 KiB scratch allocations.
    let r = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let b = unsafe { slice::from_raw_parts_mut(bitmap, MAX_RECORD) };
    match verify_write_mapping(v, ctx, number, seq, &f, r, b) {
        Ok(()) => 0,
        Err(e) => e,
    }
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_plan_overwrite(
    state: *const c_void,
    file_state: *const c_void,
    number: u64,
    off: u64,
    len: usize,
    plan: *mut u64,
    slots: usize,
) -> i32 {
    if plan.is_null() || len > MAX_BULK_IO || slots > MAX_WRITE_BLOCKS {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let f = match unsafe { cached_mapping(file_state) } {
        Ok(f) => f,
        Err(e) => return e,
    };
    let plan = unsafe { slice::from_raw_parts_mut(plan, slots) };
    match plan_overwrite(v, number, &f, off, len, plan) {
        Ok(()) => 0,
        Err(e) => e,
    }
}

// Direct pagecache fill is possible only for a complete initialized range
// within one allocated run. Sparse/resident/EOF/cross-run cases retain the
// existing checked copy-and-zero implementation.
fn map_direct_span<T: AsRef<[Run]>>(
    v: &Volume,
    f: &FileMapping<T>,
    off: u64,
    len: usize,
) -> Res<Option<(u64,u64)>> {
    if f.compression_unit != 0
        || len == 0
        || len > MAX_BULK_IO
        || off % 512 != 0
        || len % 512 != 0
        || f.resident_len.is_some()
    {
        return Ok(None);
    }
    let end = off.checked_add(len as u64).ok_or(OVERFLOW)?;
    if end > f.initialized || end > f.size {
        return Ok(None);
    }
    if let Some(r) = f.runs.from_offset(off)?.first() {
        let run_end = r.logical.checked_add(r.bytes).ok_or(OVERFLOW)?;
        if off >= r.logical && end <= run_end {
            if r.disk == SPARSE {
                return Ok(None);
            }
            let phys = r
                .disk
                .checked_add(off.checked_sub(r.logical).ok_or(EIO)?)
                .ok_or(OVERFLOW)?;
            let span = run_end.min(f.initialized).min(f.size).checked_sub(off).ok_or(EIO)?;
            if span < len as u64 || phys.checked_add(span).ok_or(OVERFLOW)? > v.geometry.volume_bytes {
                return Err(EIO);
            }
            return Ok(Some((phys,span)));
        }
    }
    Ok(None)
}

fn map_direct_read<T: AsRef<[Run]>>(v:&Volume,f:&FileMapping<T>,off:u64,len:usize)->Res<Option<u64>> {
    Ok(map_direct_span(v,f,off,len)?.map(|(physical,_)|physical))
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_map_direct_read(
    state: *const c_void,
    file_state: *const c_void,
    off: u64,
    len: usize,
    physical: *mut u64,
) -> i32 {
    if physical.is_null() {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let f = match unsafe { cached_mapping(file_state) } {
        Ok(f) => f,
        Err(e) => return e,
    };
    match map_direct_read(v, &f, off, len) {
        Ok(Some(p)) => {
            unsafe { physical.write(p) };
            1
        }
        Ok(None) => 0,
        Err(e) => e,
    }
}

// Preferred immutable folio order: each interior logical run boundary
// must align to the folio size. Highly fragmented files then get order-0
// async direct reads instead of blocking per-subfolio copy fallback. EOF
// and initialized tail can still use the checked slow path for one folio.
fn preferred_folio_order<T:AsRef<[Run]>>(f:&FileMapping<T>,page:u64,maximum:u32)->Res<u32> {
    if f.resident_len.is_some()||f.compression_unit!=0||page<512||!page.is_power_of_two() {return Ok(0);}
    let max=maximum.min(4);
    let mut exact=max;
    let large=page.checked_shl(max).ok_or(OVERFLOW)?;
    let end=f.size.min(f.initialized);
    // Keep larger folios when only a small fraction intersect an interior
    // run boundary. The C path can issue their checked allocated subspans
    // asynchronously; dense fragmentation still uses exact aligned order.
    let mut crossed=0u64;let mut previous=None;
    for r in f.runs.all()? {
        if r.logical==0 {continue;}
        if r.logical>=end {break;}
        if r.logical.checked_rem(page)!=Some(0) {exact=0;}
        else {exact=exact.min(r.logical.checked_div(page).ok_or(EIO)?.trailing_zeros());}
        if r.logical.checked_rem(large)!=Some(0) {
            let group=r.logical.checked_div(large).ok_or(EIO)?;
            if previous!=Some(group){crossed=crossed.checked_add(1).ok_or(OVERFLOW)?;previous=Some(group);}
        }
    }
    let full=end.checked_div(large).ok_or(EIO)?;
    if exact<max && full>=8 && crossed<=full/8 {Ok(max)}else{Ok(exact)}
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_preferred_folio_order(file_state:*const c_void,page:usize,maximum:u32)->u32 {
    unsafe{cached_mapping(file_state)}.and_then(|f|preferred_folio_order(&f,page as u64,maximum)).unwrap_or(0)
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_map_direct_span(state:*const c_void,file_state:*const c_void,off:u64,len:usize,
    physical:*mut u64,remaining:*mut u64)->i32 {
    if physical.is_null()||remaining.is_null(){return EINVAL;}
    let Some(v)=(unsafe{state.cast::<Volume>().as_ref()})else{return EINVAL;};
    let f=match unsafe{cached_mapping(file_state)}{Ok(f)=>f,Err(e)=>return e};
    match map_direct_span(v,&f,off,len){Ok(Some((p,span)))=>{unsafe{physical.write(p);remaining.write(span);}1},Ok(None)=>0,Err(e)=>e}
}

// A resident overwrite updates exactly one MFT record inside one physical
// 4 KiB block, and a separate MFT record-3 dirty-flag block. Other bytes of
// both blocks are unchanged. Metadata update requires the custom journal.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
struct MftBlock {
    disk: u64,
    inner: usize,
}
fn mft_block(v: &Volume, number: u64) -> Res<MftBlock> {
    let rs = v.geometry.record_size as u64;
    if number >= v.records || rs < 1024 || v.geometry.cluster < 4096 {
        return Err(EOPNOTSUPP);
    }
    let logical = number.checked_mul(rs).ok_or(OVERFLOW)?;
    let start = logical & !4095;
    let inner = logical.checked_sub(start).ok_or(EIO)?;
    if inner.checked_add(rs).ok_or(OVERFLOW)? > 4096 {
        return Err(EOPNOTSUPP);
    }
    let end = start.checked_add(4096).ok_or(OVERFLOW)?;
    for r in v.mft.values.get(..v.mft.count).ok_or(EIO)? {
        if start >= r.logical && end <= r.logical.checked_add(r.bytes).ok_or(OVERFLOW)? {
            if r.disk == SPARSE {
                return Err(EUCLEAN);
            }
            let disk = r
                .disk
                .checked_add(start.checked_sub(r.logical).ok_or(EIO)?)
                .ok_or(OVERFLOW)?;
            if disk % 4096 != 0 || disk.checked_add(4096).ok_or(OVERFLOW)? > v.geometry.volume_bytes
            {
                return Err(EUCLEAN);
            }
            return Ok(MftBlock {
                disk,
                inner: inner as usize,
            });
        }
    }
    Err(EOPNOTSUPP)
}
fn resident_blocks(v: &Volume, j: &journal::Desc, number: u64) -> Res<[MftBlock; 2]> {
    if number < 16 || number == j.number {
        return Err(EOPNOTSUPP);
    }
    let dirty = mft_block(v, 3)?;
    let target = mft_block(v, number)?;
    let anchor = mft_block(v, j.number)?;
    let root = mft_block(v, 5)?;
    if target.disk == dirty.disk
        || target.disk == anchor.disk
        || dirty.disk == anchor.disk
        || target.disk == root.disk
        || dirty.disk == root.disk
    {
        return Err(EOPNOTSUPP);
    }
    Ok([dirty, target])
}

// Convert a fully fixed-up record back to its on-disk update-sequence form.
// The old trailer values may include resident user data changed by this
// transaction. Rebuild all USA entries and bump the marker; never edit an
// unchecked raw record.
fn seal_usa(record: &mut [u8]) -> Res<()> {
    if record.get(..4) != Some(b"FILE") || record.len() < 512 || record.len() % 512 != 0 {
        return Err(EIO);
    }
    let offset = u16_at(record, 4)? as usize;
    let count = u16_at(record, 6)? as usize;
    let before = u16_at(record, 20)? as usize;
    let usa_end = offset
        .checked_add(count.checked_mul(2).ok_or(OVERFLOW)?)
        .ok_or(OVERFLOW)?;
    if count != record.len() / 512 + 1 || offset < 42 || usa_end > 510 || usa_end > before {
        return Err(EIO);
    }
    let old = u16_at(record, offset)?;
    let mut marker = old.wrapping_add(1);
    if marker == 0 || marker == 0xffff {
        marker = 1;
    }
    for i in 1..count {
        let trailer = i
            .checked_mul(512)
            .and_then(|x| x.checked_sub(2))
            .ok_or(EIO)?;
        let value = u16_at(record, trailer)?.to_le_bytes();
        let usa = offset
            .checked_add(i.checked_mul(2).ok_or(OVERFLOW)?)
            .ok_or(OVERFLOW)?;
        record
            .get_mut(usa..usa.checked_add(2).ok_or(OVERFLOW)?)
            .ok_or(EIO)?
            .copy_from_slice(&value);
        record
            .get_mut(trailer..trailer.checked_add(2).ok_or(OVERFLOW)?)
            .ok_or(EIO)?
            .copy_from_slice(&marker.to_le_bytes());
    }
    record
        .get_mut(offset..offset.checked_add(2).ok_or(OVERFLOW)?)
        .ok_or(EIO)?
        .copy_from_slice(&marker.to_le_bytes());
    Ok(())
}
fn block_record<'a>(v: &Volume, where_: MftBlock, raw: &'a mut [u8]) -> Res<&'a mut [u8]> {
    if raw.len() != 4096 {
        return Err(EINVAL);
    }
    let end = where_
        .inner
        .checked_add(v.geometry.record_size)
        .ok_or(OVERFLOW)?;
    raw.get_mut(where_.inner..end).ok_or(EIO)
}
fn value_offset(record: &[u8], a: Attr<'_>) -> Res<(usize, usize)> {
    if !a.resident {
        return Err(EOPNOTSUPP);
    }
    let attr = (a.raw.as_ptr() as usize)
        .checked_sub(record.as_ptr() as usize)
        .ok_or(EIO)?;
    let at = attr
        .checked_add(u16_at(a.raw, 20)? as usize)
        .ok_or(OVERFLOW)?;
    let len = a.value()?.len();
    bytes(record, at, len)?;
    Ok((at, len))
}
fn set_dirty_record(v: &Volume, where_: MftBlock, raw: &mut [u8]) -> Res<()> {
    let rec = block_record(v, where_, raw)?;
    fixup(rec)?;
    if u16_at(rec, 22)? & 1 == 0 || u64_at(rec, 32)? != 0 {
        return Err(EUCLEAN);
    }
    let mut at = None;
    visit(rec, |a| {
        if a.kind == VOLUME_INFORMATION {
            if at.is_some() {
                return Err(EIO);
            }
            let b = a.value()?;
            if bytes(b, 8, 2)? != [3, 1] || u16_at(b, 10)? != 0 {
                return Err(EUCLEAN);
            }
            at = Some(value_offset(rec, a)?.0.checked_add(10).ok_or(OVERFLOW)?);
        }
        Ok(())
    })?;
    let at = at.ok_or(EIO)?;
    rec.get_mut(at..at.checked_add(2).ok_or(OVERFLOW)?)
        .ok_or(EIO)?
        .copy_from_slice(&1u16.to_le_bytes());
    seal_usa(rec)
}
fn resident_value(record: &[u8], seq: u16) -> Res<(usize, usize)> {
    if u16_at(record, 22)? & 3 != 1
        || u16_at(record, 16)? != seq
        || seq == 0
        || u64_at(record, 32)? != 0
    {
        return Err(EUCLEAN);
    }
    let mut si = false;
    visit(record, |a| {
        if a.kind == 0x10 {
            let attrs = u32_at(a.value()?, 32)?;
            if attrs & (0x1 | 0x4 | 0x200 | 0x400 | 0x800 | 0x4000) != 0 {
                return Err(EOPNOTSUPP);
            }
            si = true;
        }
        Ok(())
    })?;
    if !si {
        return Err(EUCLEAN);
    }
    let a = data_attr(record)?.ok_or(EOPNOTSUPP)?;
    if !a.resident || a.flags != 0 {
        return Err(EOPNOTSUPP);
    }
    value_offset(record, a)
}
fn patch_resident(
    v: &Volume,
    where_: MftBlock,
    raw: &mut [u8],
    seq: u16,
    off: u64,
    input: &[u8],
) -> Res<()> {
    let rec = block_record(v, where_, raw)?;
    fixup(rec)?;
    let (at, len) = resident_value(rec, seq)?;
    let o = usize::try_from(off).map_err(|_| OVERFLOW)?;
    if o.checked_add(input.len()).ok_or(OVERFLOW)? > len {
        return Err(EOPNOTSUPP);
    }
    let start = at.checked_add(o).ok_or(OVERFLOW)?;
    rec.get_mut(start..start.checked_add(input.len()).ok_or(OVERFLOW)?)
        .ok_or(EIO)?
        .copy_from_slice(input);
    seal_usa(rec)
}
fn resident_prepare(
    v: &Volume,
    ctx: *mut c_void,
    desc: &journal::Desc,
    number: u64,
    seq: u16,
    off: u64,
    input: &[u8],
    out: &mut [u8],
) -> Res<[u64; 2]> {
    if input.is_empty() || input.len() > MAX_RECORD || out.len() != 8192 {
        return Err(EINVAL);
    }
    let [dirty, target] = resident_blocks(v, desc, number)?;
    let (dirty_buf, target_buf) = out.split_at_mut(4096);
    disk_read(ctx, v.geometry.volume_bytes, dirty.disk, dirty_buf)?;
    disk_read(ctx, v.geometry.volume_bytes, target.disk, target_buf)?;
    set_dirty_record(v, dirty, dirty_buf)?;
    patch_resident(v, target, target_buf, seq, off, input)?;
    Ok([dirty.disk, target.disk])
}

// A pending resident log is allowed to restore only the original valid
// resident record. All non-target bytes of the *current* raw MFT block must
// match the saved block. Only the exact data range, USA array and sector
// trailers can differ during a torn write. For COMMITTED the journal
// additionally verifies the new full target block CRC.
fn validate_resident_current(
    v: &Volume,
    where_: MftBlock,
    old: &[u8],
    decoded: &mut [u8],
    current: &[u8],
    seq: u16,
    off: u64,
    len: u64,
) -> Res<()> {
    if old.len() != 4096 || decoded.len() != 4096 || current.len() != 4096 {
        return Err(EINVAL);
    }
    decoded.copy_from_slice(old);
    let rec = block_record(v, where_, decoded)?;
    fixup(rec)?;
    let (value, size) = resident_value(rec, seq)?;
    let offset = usize::try_from(off).map_err(|_| OVERFLOW)?;
    let len = usize::try_from(len).map_err(|_| OVERFLOW)?;
    if offset.checked_add(len).ok_or(OVERFLOW)? > size || len == 0 {
        return Err(EUCLEAN);
    }
    let start = value.checked_add(offset).ok_or(OVERFLOW)?;
    let end = start.checked_add(len).ok_or(OVERFLOW)?;
    let usa = u16_at(rec, 4)? as usize;
    let usa_end = usa
        .checked_add((u16_at(rec, 6)? as usize).checked_mul(2).ok_or(OVERFLOW)?)
        .ok_or(OVERFLOW)?;
    let record_end = where_
        .inner
        .checked_add(v.geometry.record_size)
        .ok_or(OVERFLOW)?;
    for i in 0..4096 {
        let a = old.get(i).ok_or(EIO)?;
        let b = current.get(i).ok_or(EIO)?;
        if a == b {
            continue;
        }
        if i < where_.inner || i >= record_end {
            return Err(EUCLEAN);
        }
        let rel = i.checked_sub(where_.inner).ok_or(EIO)?;
        if !(rel >= start && rel < end || rel >= usa && rel < usa_end || rel % 512 >= 510) {
            return Err(EUCLEAN);
        }
    }
    Ok(())
}

#[cfg(not(test))]
fn resident_recovery_validate(
    v: &Volume,
    io: &mut KernelJournalIo,
    j: &journal::Journal,
    old: &mut [u8],
    expected: &mut [u8],
    current: &mut [u8],
) -> Res<[u64; 2]> {
    use journal::Io;
    let h = j.header;
    let [dirty, target] = resident_blocks(v, &j.desc, h.target_number)?;
    let plan = [dirty.disk, target.disk];
    j.compare_plan(&plan)?;
    j.read_old(io, 0, old)?;
    if old.len() != 4096 || expected.len() != 4096 || current.len() != 4096 {
        return Err(EINVAL);
    }
    for (dst, src) in expected.iter_mut().zip(old.iter()) {
        *dst = *src;
    }
    set_dirty_record(v, dirty, expected)?;
    if journal::crc32c(expected) != h.items.first().ok_or(EIO)?.new_checksum {
        return Err(EUCLEAN);
    }
    io.read(dirty.disk, current)?;
    // Current dirty block may be original, dirty, or torn between the two;
    // no unrelated MFT bytes may differ.
    for i in 0..4096 {
        let a = old.get(i).ok_or(EIO)?;
        let b = expected.get(i).ok_or(EIO)?;
        let c = current.get(i).ok_or(EIO)?;
        if c != a && c != b {
            return Err(EUCLEAN);
        }
    }
    j.read_old(io, 1, old)?;
    io.read(target.disk, current)?;
    validate_resident_current(
        v,
        target,
        old,
        expected,
        current,
        h.target_sequence,
        h.offset,
        h.length,
    )?;
    Ok(plan)
}

// Optional, explicitly non-native undo journal. Discovery and recovery are
// possible without touching any NTFS metadata because this first phase
// journals ordinary data only. The reserved journal is an ordinary,
// preallocated, contiguous file on specially prepared disposable volumes.
const JOURNAL_NAME: &[u8] = b".rustntfs-journal";

#[cfg(not(test))]
struct KernelJournalIo {
    ctx: *mut c_void,
    limit: u64,
}
#[cfg(not(test))]
impl journal::Io for KernelJournalIo {
    fn read(&mut self, off: u64, buf: &mut [u8]) -> Res<()> {
        disk_read(self.ctx, self.limit, off, buf)
    }
    fn read_blocks(&mut self, plan: &[u64], buf: &mut [u8]) -> Res<()> {
        if plan.is_empty()
            || plan.len() > journal::MAX_BLOCKS
            || plan.len().checked_mul(journal::BLOCK).ok_or(OVERFLOW)? != buf.len()
        {
            return Err(EIO);
        }
        for off in plan {
            if off % journal::BLOCK as u64 != 0
                || off.checked_add(journal::BLOCK as u64).ok_or(OVERFLOW)? > self.limit
            {
                return Err(EIO);
            }
        }
        // SAFETY: checked complete block plan, exclusive kernel-owned
        // destination. C checks distinctness, refs and complete reads.
        let rc = unsafe {
            rntfs_read_disk_blocks(self.ctx, plan.as_ptr(), plan.len(), buf.as_mut_ptr())
        };
        if rc == 0 { Ok(()) } else { Err(if rc < 0 { rc } else { EIO }) }
    }
    fn write(&mut self, off: u64, buf: &[u8]) -> Res<()> {
        if buf.len() != journal::BLOCK
            || off.checked_add(buf.len() as u64).ok_or(OVERFLOW)? > self.limit
        {
            return Err(EIO);
        }
        // SAFETY: checked full kernel-owned block; C enforces readonly and
        // physical bounds again, waits for synchronous buffer-head I/O.
        let rc = unsafe { rntfs_write_disk_raw(self.ctx, off, buf.as_ptr(), buf.len()) };
        if rc == 0 {
            Ok(())
        } else {
            Err(if rc < 0 { rc } else { EIO })
        }
    }
    fn write_run(&mut self, off: u64, buf: &[u8]) -> Res<()> {
        if buf.is_empty()
            || buf.len() % journal::BLOCK != 0
            || buf.len() > journal::MAX_BLOCKS * journal::BLOCK
            || off.checked_add(buf.len() as u64).ok_or(OVERFLOW)? > self.limit
        {
            return Err(EIO);
        }
        // SAFETY: checked complete blocks; C owns references until all I/O completes.
        let rc = unsafe { rntfs_write_disk_run(self.ctx, off, buf.as_ptr(), buf.len()) };
        if rc == 0 {
            Ok(())
        } else {
            Err(if rc < 0 { rc } else { EIO })
        }
    }
    fn arena_data_extent(&mut self,off:u64,buf:&[u8],wal:bool)->Res<()> {
        if buf.is_empty() || buf.len()>redo::ARENA_PAGES*journal::BLOCK ||
           buf.len()%journal::BLOCK!=0 || off%journal::BLOCK as u64!=0 ||
           off.checked_add(buf.len() as u64).ok_or(OVERFLOW)?>self.limit {return Err(EIO);}
        let t=unsafe{redo::rntfs_arena_trace_begin()};let mut at=off;
        for part in buf.chunks(128*journal::BLOCK) {
            // SAFETY: immutable ACTIVE/staging memory remains live until C has
            // waited for its one BIO, even on error. EOPNOTSUPP is reserved for
            // pre-submission refusal only: never retry uncertain device writes.
            let rc=unsafe{rntfs_write_arena_extent(self.ctx,at,part.as_ptr(),part.len(),u32::from(wal))};
            if rc==EOPNOTSUPP {
                let mut sub=at;
                for small in part.chunks(journal::MAX_BLOCKS*journal::BLOCK) {
                    self.write_run(sub,small)?;sub+=small.len() as u64;
                }
            } else if rc!=0{return Err(if rc<0 {rc}else{EIO});}
            at+=part.len() as u64;
        }
        unsafe{redo::rntfs_arena_trace_end(if wal{1}else{2},t)};Ok(())
    }
    fn write_blocks(&mut self, plan: &[u64], buf: &[u8]) -> Res<()> {
        if plan.is_empty()
            || plan.len() > journal::MAX_BLOCKS
            || plan.len().checked_mul(journal::BLOCK).ok_or(OVERFLOW)? != buf.len()
        {
            return Err(EIO);
        }
        for off in plan {
            if off % journal::BLOCK as u64 != 0
                || off.checked_add(journal::BLOCK as u64).ok_or(OVERFLOW)? > self.limit
            {
                return Err(EIO);
            }
        }
        // SAFETY: immutable validated plan and full kernel buffers; C
        // validates bounds/distinctness again and waits all completions.
        let rc =
            unsafe { rntfs_write_disk_blocks(self.ctx, plan.as_ptr(), plan.len(), buf.as_ptr()) };
        if rc == 0 {
            Ok(())
        } else {
            Err(if rc < 0 { rc } else { EIO })
        }
    }
    fn flush(&mut self) -> Res<()> {
        let rc = unsafe { rntfs_flush_disk(self.ctx) };
        if rc == 0 {
            Ok(())
        } else {
            Err(if rc < 0 { rc } else { EIO })
        }
    }
}

fn journal_find(
    v: &Volume,
    ctx: *mut c_void,
    table: &[u8],
    dir: &mut [u8],
    file: &mut [u8],
    work: &mut [u8],
) -> Res<Option<(u64, FileInfo)>> {
    let seq = u16_at(v.record(ctx, 5, dir)?, 16)?;
    index_lookup(v, ctx, 5, seq, table, JOURNAL_NAME, dir, file, work)
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_journal_reserved(
    ctx: *mut c_void,
    state: *const c_void,
    table: *const u8,
    dir: *mut u8,
    file: *mut u8,
    work: *mut u8,
) -> i32 {
    if ctx.is_null() || table.is_null() || dir.is_null() || file.is_null() || work.is_null() {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let t = unsafe { slice::from_raw_parts(table, UPCASE_BYTES) };
    let d = unsafe { slice::from_raw_parts_mut(dir, MAX_RECORD) };
    let f = unsafe { slice::from_raw_parts_mut(file, MAX_RECORD) };
    let w = unsafe { slice::from_raw_parts_mut(work, INDEX_WORK) };
    match journal_find(v, ctx, t, d, f, w) {
        Ok(Some(_)) => 1,
        Ok(None) => 0,
        Err(e) => e,
    }
}

// C allocates this exact bounded heap workspace before metadata preparation.
#[no_mangle]
pub extern "C" fn rntfs_metadata_workspace_size(count: usize) -> usize {
    journal::metadata_workspace_bytes(count).unwrap_or(0)
}

#[no_mangle]
pub extern "C" fn rntfs_journal_workspace_size() -> usize { JOURNAL_WORK }

#[no_mangle]
pub extern "C" fn rntfs_journal_state_size() -> usize {
    size_of::<journal::Journal>()
}

// Specific recovery validators first prove the exact old/new mutation; then
// establish exclusive metadata ownership from the entire original logical
// volume view (including old bitmap and torn FILE blocks). No replay write
// is allowed before both proofs pass.
#[cfg(not(test))]
#[inline(never)]
fn recover_checked_metadata(v: &Volume,ctx:*mut c_void,j:&mut journal::Journal,
    io:&mut KernelJournalIo,plan:&[u64],work:&mut [u8],d:&mut [u8],f:&mut [u8],
    a:&mut [u8],b:&mut [u8])->Res<()> {
    let old=work.get_mut(..plan.len().checked_mul(journal::BLOCK).ok_or(OVERFLOW)?).ok_or(EIO)?;
    for (i,p) in old.chunks_exact_mut(journal::BLOCK).enumerate() {j.read_old(io,i,p)?;}
    namespace::metadata_audit::prove(v,ctx,Some(namespace::metadata_audit::Overlay{plan,old}),d,f,a)?;
    j.recover(io,plan,b)
}

#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_journal_attach(
    ctx: *mut c_void,
    state: *const c_void,
    table: *const u8,
    dir: *mut u8,
    file: *mut u8,
    work: *mut u8,
    aux: *mut u8,
    block: *mut u8,
    storage: *mut c_void,
    initialize: u8,
    number: *mut u64,
) -> i32 {
    if ctx.is_null()
        || table.is_null()
        || dir.is_null()
        || file.is_null()
        || work.is_null()
        || aux.is_null()
        || block.is_null()
        || storage.is_null()
        || number.is_null()
        || initialize > 1
    {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    // SAFETY: separate C-owned scratch allocations and immutable mount
    // table/volume, each valid for the duration of this synchronous call.
    let t = unsafe { slice::from_raw_parts(table, UPCASE_BYTES) };
    let d = unsafe { slice::from_raw_parts_mut(dir, MAX_RECORD) };
    let f = unsafe { slice::from_raw_parts_mut(file, MAX_RECORD) };
    let w = unsafe { slice::from_raw_parts_mut(work, JOURNAL_WORK) };
    let a = unsafe { slice::from_raw_parts_mut(aux, MAX_RECORD) };
    let b = unsafe { slice::from_raw_parts_mut(block, journal::BLOCK) };
    let mut attach = || -> Res<journal::Journal> {
        let (n, i) = journal_find(v, ctx, t, d, f, w.get_mut(..INDEX_WORK).ok_or(EINVAL)?)?.ok_or(ENOENT)?;
        if i.directory != 0 {
            return Err(EUCLEAN);
        }
        let map = FileMapping::new(v, ctx, n, i.sequence, f, a)?;
        if map.size != journal::JOURNAL_BYTES
            || map.initialized != map.size
            || map.resident_len.is_some()
            || map.runs.count != 1
        {
            return Err(EOPNOTSUPP);
        }
        let r = *map.runs.values.first().ok_or(EIO)?;
        if r.logical != 0 || r.disk == SPARSE || r.bytes != journal::JOURNAL_BYTES {
            return Err(EOPNOTSUPP);
        }
        check_plain_map(v, n, &map)?;
        if initialize != 0 {
            check_volume_info(v.record(ctx, 3, d)?)?;
            verify_write_mapping(v, ctx, n, i.sequence, &map, d, a)?;
            namespace::metadata_audit::prove(v,ctx,None,d,f,a)?;
        }
        let desc = journal::Desc {
            base: r.disk,
            bytes: map.size,
            volume_bytes: v.geometry.volume_bytes,
            serial: v.geometry.serial,
            number: n,
            sequence: i.sequence,
            reserved: [0; 6],
        };
        let mut io = KernelJournalIo {
            ctx,
            limit: desc.volume_bytes,
        };
        let mut j = journal::Journal::open(&mut io, desc, initialize != 0, b)?;
        if j.header.pending() {
            if j.header.kind == journal::KIND_RESIDENT {
                let plan = resident_recovery_validate(v, &mut io, &j, d, f, a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,&plan,w,d,f,a,b)?;
            } else if matches!(j.header.kind, journal::KIND_CREATE | journal::KIND_MKDIR) {
                let plan = namespace::recover_create(v, ctx, t, &j, &mut io, w, d, a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,&plan,w,d,f,a,b)?;
            } else if j.header.kind == journal::KIND_RESIZE {
                let plan = namespace::recover_resize(v, &j, &mut io, w, d, a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,&plan,w,d,f,a,b)?;
            } else if j.header.kind == journal::KIND_RENAME {
                let plan = namespace::recover_rename(v, t, &j, &mut io, w, d, a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,&plan,w,d,f,a,b)?;
            } else if matches!(j.header.kind,journal::KIND_LINK_ADD | journal::KIND_LINK_REMOVE | journal::KIND_CROSS_LINK_ADD | journal::KIND_CROSS_LINK_REMOVE) {
                let plan=namespace::hardlink_write::recover(v,ctx,t,&j,&mut io,w,d,a,
                    matches!(j.header.kind,journal::KIND_LINK_REMOVE | journal::KIND_CROSS_LINK_REMOVE),
                    matches!(j.header.kind,journal::KIND_CROSS_LINK_ADD | journal::KIND_CROSS_LINK_REMOVE))?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,&plan,w,d,f,a,b)?;
            } else if j.header.kind==journal::KIND_INDEX_ROOT_PROMOTE {
                let plan=namespace::indexwrite::promotion::split::rootgrow::recover(v,ctx,t,&j,&mut io,w,d,a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,&plan,w,d,f,a,b)?;
            } else if j.header.kind==journal::KIND_INDEX_DEEP_SPLIT {
                let plan=namespace::indexwrite::promotion::split::deepgrow::recover(v,ctx,t,&j,&mut io,w,d,a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,&plan,w,d,f,a,b)?;
            } else if j.header.kind == journal::KIND_INDEX_SPLIT {
                let plan=namespace::indexwrite::promotion::split::recover(v,ctx,t,&j,&mut io,w,d,a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,&plan,w,d,f,a,b)?;
            } else if j.header.kind == journal::KIND_INDEX_PROMOTE {
                let plan=namespace::indexwrite::promotion::recover(v,ctx,t,&j,&mut io,w,d,a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,&plan,w,d,f,a,b)?;
            } else if matches!(j.header.kind,journal::KIND_INDEX_SEPARATOR_RESIZE|journal::KIND_INDEX_SEPARATOR_RENAME) {
                let plan=namespace::indexwrite::separator::recover(v,ctx,t,&j,&mut io,w,d,a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,&plan,w,d,f,a,b)?;
            } else if j.header.kind==journal::KIND_INDEX_CROSSLEAF_RENAME {
                let plan=namespace::indexwrite::crossleaf::recover(v,ctx,t,&j,&mut io,w,d,a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,&plan,w,d,f,a,b)?;
            } else if matches!(j.header.kind, journal::KIND_INDEX_RENAME | journal::KIND_INDEX_DIR_RENAME) {
                let plan=namespace::indexwrite::recover_rename(v,ctx,t,&j,&mut io,w,d,a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,&plan,w,d,f,a,b)?;
            } else if matches!(j.header.kind, journal::KIND_INDEX_UNLINK | journal::KIND_INDEX_RMDIR) {
                let plan=namespace::indexwrite::recover_unlink(v,ctx,t,&j,&mut io,w,d,a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,&plan,w,d,f,a,b)?;
            } else if j.header.kind == journal::KIND_INDEX_RESIZE {
                let plan=namespace::indexwrite::recover_resize(v,ctx,t,&j,&mut io,w,d,a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,&plan,w,d,f,a,b)?;
            } else if matches!(j.header.kind, journal::KIND_INDEX_CREATE | journal::KIND_INDEX_MKDIR) {
                let plan=namespace::indexwrite::recover(v,ctx,t,&j,&mut io,w,d,a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,&plan,w,d,f,a,b)?;
            } else if matches!(j.header.kind, journal::KIND_UNLINK | journal::KIND_RMDIR) {
                let plan = namespace::recover_unlink(v, ctx, t, &j, &mut io, w, d, a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,&plan,w,d,f,a,b)?;
            } else if j.header.kind == journal::KIND_ALLOCATE {
                let plan = namespace::allocation::recover_allocate(v, ctx, &j, &mut io, w, d, a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,&plan,w,d,f,a,b)?;
            } else if j.header.kind == journal::KIND_MOVE {
                let plan = namespace::recover_move(v, t, &j, &mut io, w, d, a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,&plan,w,d,f,a,b)?;
            } else if j.header.kind == journal::KIND_GROW_ONE {
                let plan = namespace::allocation::grow_one::recover_grow(v, ctx, &j, &mut io, w, d, a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,&plan,w,d,f,a,b)?;
            } else if j.header.kind == journal::KIND_TIMES {
                let plan=namespace::times_write::recover(v,&j,&mut io,w,d,a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,&plan,w,d,f,a,b)?;
            } else if j.header.kind == journal::KIND_FREE_ONE {
                let plan = namespace::allocation::free_one::recover_free(v, ctx, &j, &mut io, w, d, a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,&plan,w,d,f,a,b)?;
            } else if j.header.kind == journal::KIND_GROW_TWO {
                let plan = namespace::allocation::grow_two::recover_two(v, ctx, &j, &mut io, w, d, a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,&plan,w,d,f,a,b)?;
            } else if j.header.kind == journal::KIND_MAPPED_RESIZE {
                let (plan,count) = namespace::allocation::mapped::recover_mapped(v, ctx, &j, &mut io, w, d, a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,plan.get(..count).ok_or(EIO)?,w,d,f,a,b)?;
            } else if matches!(j.header.kind,journal::KIND_BULK_RESIZE|journal::KIND_BULK_FREE) {
                let (plan,count)=namespace::allocation::large_resize::recover_large(v,ctx,&j,&mut io,w,d,a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,plan.get(..count).ok_or(EIO)?,w,d,f,a,b)?;
            } else if j.header.kind == journal::KIND_PROMOTE_BULK {
                let (plan,count)=namespace::allocation::promote_bulk::recover_promote(v,ctx,&j,&mut io,w,d,a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,plan.get(..count).ok_or(EIO)?,w,d,f,a,b)?;
            } else if matches!(j.header.kind,journal::KIND_GROW_BULK|journal::KIND_EXTEND_BULK) {
                let (plan,count)=namespace::allocation::grow_bulk::recover_bulk(v,ctx,&j,&mut io,w,d,a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,plan.get(..count).ok_or(EIO)?,w,d,f,a,b)?;
            } else if j.header.kind == journal::KIND_GROW_MANY {
                let (plan,count) = namespace::allocation::grow_many::recover_many(v, ctx, &j, &mut io, w, d, a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,plan.get(..count).ok_or(EIO)?,w,d,f,a,b)?;
            } else if j.header.kind == journal::KIND_FREE_MANY {
                let (plan,count) = namespace::allocation::free_many::recover_free_many(v,ctx,&j,&mut io,w,d,a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,plan.get(..count).ok_or(EIO)?,w,d,f,a,b)?;
            } else if j.header.kind == journal::KIND_TAIL_FREE {
                let (plan,count) = namespace::allocation::tail_free::recover_tail(v,ctx,&j,&mut io,w,d,a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,plan.get(..count).ok_or(EIO)?,w,d,f,a,b)?;
            } else if matches!(j.header.kind,journal::KIND_NR_UNLINK|journal::KIND_NR_UNLINK_LARGE) {
                let (plan,count)=namespace::allocation::unlink_many::recover_unlink_many(v,ctx,t,&j,&mut io,w,d,a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,plan.get(..count).ok_or(EIO)?,w,d,f,a,b)?;
            } else if matches!(j.header.kind,journal::KIND_INDEX_NR_UNLINK|journal::KIND_INDEX_NR_UNLINK_LARGE) {
                let (plan,count)=namespace::indexwrite::index_nr_unlink::recover_index_nr_unlink(v,ctx,t,&j,&mut io,w,d,a)?;
                recover_checked_metadata(v,ctx,&mut j,&mut io,plan.get(..count).ok_or(EIO)?,w,d,f,a,b)?;
            } else {
                check_volume_info(v.record(ctx, 3, d)?)?;
                verify_write_mapping(v, ctx, n, i.sequence, &map, d, a)?;
                // Independent revalidation of the original ordinary-data plan.
                let h = j.header;
                let target = FileMapping::new(v, ctx, h.target_number, h.target_sequence, f, a)?;
                verify_write_mapping(v, ctx, h.target_number, h.target_sequence, &target, d, a)?;
                let mut plan = [0u64; journal::MAX_BLOCKS];
                let p = plan.get_mut(..h.count).ok_or(EIO)?;
                plan_overwrite(
                    v,
                    h.target_number,
                    &target,
                    h.offset,
                    usize::try_from(h.length).map_err(|_| OVERFLOW)?,
                    p,
                )?;
                j.recover(&mut io, p, b)?;
            }
        }
        // Never expose a journal mount until the volume is verified clean,
        // and audit the reserved file's ownership after metadata recovery.
        check_volume_info(v.record(ctx, 3, d)?)?;
        verify_write_mapping(v, ctx, n, i.sequence, &map, d, a)?;
        namespace::metadata_audit::prove(v,ctx,None,d,f,a)?;
        Ok(j)
    };
    match attach() {
        Ok(j) => {
            unsafe {
                number.write(j.desc.number);
                storage.cast::<journal::Journal>().write(j);
            }
            0
        }
        Err(e) => e,
    }
}

// Separate experimental DATA-only redo ABI. C owns zeroed aligned state
// and all workspace. Recovery validates every ordinary physical plan against
// current allocation/identity before any home replay writes.
#[cfg(not(test))]
#[no_mangle]
pub extern "C" fn rntfs_redo_state_size()->usize { size_of::<redo::State>() }

#[cfg(not(test))]
#[no_mangle]
pub extern "C" fn rntfs_redo_workspace_size()->usize { core::cmp::max(JOURNAL_WORK,redo::RECOVER_BYTES) }

#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_redo_attach(ctx:*mut c_void,state:*const c_void,table:*const u8,
    dir:*mut u8,file:*mut u8,work:*mut u8,aux:*mut u8,block:*mut u8,storage:*mut c_void,
    initialize:u8,epoch:u8,number:*mut u64)->i32 {
    if ctx.is_null() || table.is_null() || dir.is_null() || file.is_null() ||
        work.is_null() || aux.is_null() || block.is_null() || storage.is_null() ||
        number.is_null() || initialize>1 || epoch>1 {return EINVAL;}
    let Some(v)=(unsafe{state.cast::<Volume>().as_ref()}) else{return EINVAL;};
    // SAFETY: C allocates separate workspaces, zero-filled valid integer-only
    // State aligned storage, held exclusively during mount setup.
    let t=unsafe{slice::from_raw_parts(table,UPCASE_BYTES)};
    let d=unsafe{slice::from_raw_parts_mut(dir,MAX_RECORD)};
    let f=unsafe{slice::from_raw_parts_mut(file,MAX_RECORD)};
    let w=unsafe{slice::from_raw_parts_mut(work,rntfs_redo_workspace_size())};
    let a=unsafe{slice::from_raw_parts_mut(aux,MAX_RECORD)};
    let b=unsafe{slice::from_raw_parts_mut(block,redo::BLOCK)};
    let Some(j)=(unsafe{storage.cast::<redo::State>().as_mut()})else{return EINVAL;};
    let mut attach=||->Res<u64>{
        let (n,i)=journal_find(v,ctx,t,d,f,w.get_mut(..INDEX_WORK).ok_or(EINVAL)?)?.ok_or(ENOENT)?;
        if i.directory!=0{return Err(EUCLEAN);}
        let map=FileMapping::new(v,ctx,n,i.sequence,f,a)?;
        unsafe extern "C" {fn rntfs_arena_mirror_enabled()->i32;}
        let mirrored=unsafe{rntfs_arena_mirror_enabled()}!=0;
        let bytes=if mirrored {redo::MIRRORED_BYTES}else{redo::BYTES};
        if map.size!=bytes || map.initialized!=map.size || map.resident_len.is_some() || map.runs.count!=1 {
            return Err(EOPNOTSUPP);
        }
        let r=*map.runs.values.first().ok_or(EIO)?;
        if r.logical!=0 || r.disk==SPARSE || r.bytes!=bytes{return Err(EOPNOTSUPP);}
        check_volume_info(v.record(ctx,3,d)?)?;
        verify_write_mapping(v,ctx,n,i.sequence,&map,d,a)?;
        namespace::metadata_audit::prove(v,ctx,None,d,f,a)?;
        let desc=redo::Desc{base:r.disk,volume_bytes:v.geometry.volume_bytes,
            serial:v.geometry.serial,number:n,sequence:i.sequence,mirrored};
        let mut io=KernelJournalIo{ctx,limit:v.geometry.volume_bytes};
        if epoch!=0 {j.open_mode(&mut io,desc,initialize!=0,true,b)?;}
        else {j.open(&mut io,desc,initialize!=0,b)?;}
        // Fixed DATA mappings do not change while replayable records exist.
        // Recompute each pending logical->physical plan, not trust disk list.
        // A streaming arena WB epoch belongs to exactly one fixed inode.
        // Rebuild and audit its immutable native map once, then independently
        // re-derive every original member's complete physical plan before
        // any stable guard or HOME replay. Never infer ownership from CRC.
        let pending=j.pending()?;
        if let Some(first)=pending.first(){
            let target=FileMapping::new(v,ctx,first.owner,first.owner_seq,f,a)?;
            verify_write_mapping(v,ctx,first.owner,first.owner_seq,&target,d,a)?;
            let mut plan=[0u64;redo::MAX];
            for record in pending{
                if record.owner!=first.owner||record.owner_seq!=first.owner_seq{return Err(EUCLEAN);}
                let p=plan.get_mut(..record.count).ok_or(EIO)?;
                plan_overwrite(v,record.owner,&target,record.off,
                    usize::try_from(record.len).map_err(|_|OVERFLOW)?,p)?;
                if p!=record.plan()?{return Err(EUCLEAN);}
            }
        }
        // Certificate AND selected retired tail can be only cache-visible
        // following a failed final flush on warm non-init attach. Stabilize
        // them before replay or reuse, even with no pending records. Explicit
        // zero initialization already flushed both tail copies separately.
        if initialize==0 {j.recover_all(&mut io,w,b)?;}
        else if j.count()!=0 {return Err(EUCLEAN);}
        check_volume_info(v.record(ctx,3,d)?)?;
        Ok(n)
    };
    match attach(){Ok(n)=>{unsafe{number.write(n);}0},Err(e)=>e}
}

#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_redo_transact(ctx:*mut c_void,state:*const c_void,
    file_state:*const c_void,storage:*mut c_void,number:u64,seq:u16,off:u64,len:usize,
    caller_plan:*const u64,slots:usize,new_data:*const u8,scratch:*mut u8)->i32{
    if ctx.is_null() || storage.is_null() || caller_plan.is_null() || new_data.is_null() ||
        scratch.is_null() || slots==0 || slots>redo::MAX{return EINVAL;}
    let Some(v)=(unsafe{state.cast::<Volume>().as_ref()})else{return EINVAL;};
    let f=match unsafe{cached_mapping(file_state)}{Ok(f)=>f,Err(e)=>return e};
    let Some(j)=(unsafe{storage.cast::<redo::State>().as_mut()})else{return EINVAL;};
    if j.count()!=0{return EUCLEAN;}
    let caller=unsafe{slice::from_raw_parts(caller_plan,slots)};
    let mut plan=[0u64;redo::MAX];
    let Some(p)=plan.get_mut(..slots)else{return EINVAL;};
    if let Err(e)=plan_overwrite(v,number,&f,off,len,p){return e;}
    if p!=caller{return EUCLEAN;}
    let Some(bytes)=slots.checked_mul(redo::BLOCK)else{return OVERFLOW;};
    let new=unsafe{slice::from_raw_parts(new_data,bytes)};
    let b=unsafe{slice::from_raw_parts_mut(scratch,redo::BLOCK)};
    let mut io=KernelJournalIo{ctx,limit:v.geometry.volume_bytes};
    // M2 deliberately synchronous checkpoint. Later off-thread ack path
    // requires coherent overlay, lifecycle and separate recovery proofs.
    match j.append(&mut io,number,seq,off,len as u64,p,new,b)
        .and_then(|_|j.checkpoint_one(&mut io,new,b)){Ok(())=>0,Err(e)=>e}
}

// Called only after successful attach, before mount exposure. C stores
// trusted anchor bounds/identity for its narrow direct marker BIO guard;
// no callback re-borrows the live &mut Rust transaction state.
#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_redo_anchor_info(storage:*const c_void,base:*mut u64,limit:*mut u64,seq:*mut u16)->i32{
    if storage.is_null() || base.is_null() || limit.is_null() || seq.is_null(){return EINVAL;}
    let Some(j)=(unsafe{storage.cast::<redo::State>().as_ref()})else{return EINVAL;};
    unsafe{base.write(j.desc.base);limit.write(j.desc.volume_bytes);seq.write(j.desc.sequence);}0
}

#[cfg(not(test))]
#[no_mangle]
pub extern "C" fn rntfs_redo_cache_size()->usize { redo::CACHE }

#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_redo_pending(storage:*const c_void)->usize {
    unsafe{storage.cast::<redo::State>().as_ref()}.map_or(0,redo::State::count)
}
#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_redo_can_admit(storage:*const c_void,members:usize,data:usize)->i32{
    let Some(j)=(unsafe{storage.cast::<redo::State>().as_ref()})else{return EINVAL;};
    match j.can_admit(members,data){Ok(true)=>1,Ok(false)=>0,Err(e)=>e}
}
#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_redo_should_checkpoint(storage:*const c_void,highwater:u8)->i32{
    if highwater>1{return EINVAL;}
    let Some(j)=(unsafe{storage.cast::<redo::State>().as_ref()})else{return EINVAL;};
    match j.should_checkpoint(highwater!=0){Ok(true)=>1,Ok(false)=>0,Err(e)=>e}
}
#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_redo_packed_stat(storage:*const c_void,i:usize)->u64{
    unsafe{storage.cast::<redo::State>().as_ref()}.map_or(0,|j|j.stat(i))
}


#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_redo_skipped(storage:*const c_void)->u64{
    unsafe{storage.cast::<redo::State>().as_ref()}.map_or(0,redo::State::skipped)
}

// Exclusive mount-owned snapshot/cache/merge buffers. NULL triple means
// ordinary append. The C serializer excludes a running checkpoint worker;
// each allocation is initialized, separate from the live draft and read input.
#[cfg(not(test))]
unsafe fn packed_fusion_arg<'a>(storage:*mut c_void,cache:*mut u8,scratch:*mut u8,
    snap:*mut c_void,owned:*mut u8,work:*mut u8)->Res<Option<redo::Fusion<'a>>>{
    if snap.is_null()&&owned.is_null()&&work.is_null(){return Ok(None);}
    let ptrs=[storage.cast::<u8>(),cache,scratch,snap.cast::<u8>(),owned,work];
    if ptrs.iter().any(|p|p.is_null())||!snap.cast::<redo::Snapshot>().is_aligned(){return Err(EINVAL);}
    for (i,p) in ptrs.iter().enumerate(){if ptrs.get(..i).ok_or(EINVAL)?.contains(p){return Err(EINVAL);}}
    let snapshot=unsafe{snap.cast::<redo::Snapshot>().as_mut()}.ok_or(EINVAL)?;
    Ok(Some(redo::Fusion{snapshot,owned:unsafe{slice::from_raw_parts_mut(owned,redo::CACHE)},
        work:unsafe{slice::from_raw_parts_mut(work,redo::WORK)}}))
}
#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_redo_append_cached(ctx:*mut c_void,state:*const c_void,
    file_state:*const c_void,storage:*mut c_void,number:u64,seq:u16,off:u64,len:usize,
    caller_plan:*const u64,slots:usize,new_data:*const u8,scratch:*mut u8,cache:*mut u8,batch:u8,marker_fua:u8,
    snap:*mut c_void,owned:*mut u8,merge_work:*mut u8)->i32{
    if ctx.is_null() || storage.is_null() || caller_plan.is_null() || new_data.is_null() ||
        scratch.is_null() || cache.is_null() || batch!=1 || marker_fua!=0 || slots==0 || slots>redo::MAX{return EINVAL;}
    let Some(v)=(unsafe{state.cast::<Volume>().as_ref()})else{return EINVAL;};
    let f=match unsafe{cached_mapping(file_state)}{Ok(f)=>f,Err(e)=>return e};
    let Some(j)=(unsafe{storage.cast::<redo::State>().as_mut()})else{return EINVAL;};
    let caller=unsafe{slice::from_raw_parts(caller_plan,slots)};
    let mut plan=[0u64;redo::MAX];
    let Some(p)=plan.get_mut(..slots)else{return EINVAL;};
    if let Err(e)=plan_overwrite(v,number,&f,off,len,p){return e;}
    if p!=caller{return EUCLEAN;}
    let Some(bytes)=slots.checked_mul(redo::BLOCK)else{return OVERFLOW;};
    let new=unsafe{slice::from_raw_parts(new_data,bytes)};
    let b=unsafe{slice::from_raw_parts_mut(scratch,redo::BLOCK)};
    let c=unsafe{slice::from_raw_parts_mut(cache,redo::CACHE)};
    let mut io=KernelJournalIo{ctx,limit:v.geometry.volume_bytes};
    let fusion=match unsafe{packed_fusion_arg(storage,cache,scratch,snap,owned,merge_work)}{Ok(f)=>f,Err(e)=>return e};
    match j.append_cached(&mut io,number,seq,off,len as u64,p,new,b,c,fusion){Ok(())=>0,Err(e)=>e}
}

// A1/A2: two original disjoint aligned complete requests. The C
// scheduler owns both copied inputs while callers wait. Recompute *both*
// exact mappings independently before any log write, never trust plan arrays.
// v3 marker FUA is deliberately not enabled until its C marker guard is
// extended explicitly; default ordered flush/write/flush publication.
#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_redo_append_epoch_pair(ctx:*mut c_void,state:*const c_void,
    storage:*mut c_void,
    file_a:*const c_void,number_a:u64,seq_a:u16,
    off_a:u64,len_a:usize,caller_a:*const u64,slots_a:usize,data_a:*const u8,
    file_b:*const c_void,number_b:u64,seq_b:u16,
    off_b:u64,len_b:usize,caller_b:*const u64,slots_b:usize,data_b:*const u8,
    scratch:*mut u8,cache:*mut u8,batch:u8,bundle:*mut u8,multi_bio:u8,
    snap:*mut c_void,owned:*mut u8,merge_work:*mut u8)->i32{
    if multi_bio!=0 || batch!=1 || !bundle.is_null() {return EINVAL;}
    if ctx.is_null() || storage.is_null() || caller_a.is_null() || caller_b.is_null() ||
        data_a.is_null() || data_b.is_null() || scratch.is_null() || cache.is_null() ||
        batch>1 || (!bundle.is_null() && (batch==0 || bundle==scratch || bundle==cache)) ||
        slots_a==0 || slots_a>redo::MAX || slots_b==0 || slots_b>redo::MAX ||
        off_a%redo::BLOCK as u64!=0 || off_b%redo::BLOCK as u64!=0 {return EINVAL;}
    let Some(v)=(unsafe{state.cast::<Volume>().as_ref()})else{return EINVAL;};
    let fa=match unsafe{cached_mapping(file_a)}{Ok(f)=>f,Err(e)=>return e};
    let fb=match unsafe{cached_mapping(file_b)}{Ok(f)=>f,Err(e)=>return e};
    let Some(j)=(unsafe{storage.cast::<redo::State>().as_mut()})else{return EINVAL;};
    let Some(bytes_a)=slots_a.checked_mul(redo::BLOCK)else{return OVERFLOW;};
    let Some(bytes_b)=slots_b.checked_mul(redo::BLOCK)else{return OVERFLOW;};
    if bytes_a!=len_a || bytes_b!=len_b{return EINVAL;}
    let Some(end_a)=off_a.checked_add(len_a as u64)else{return OVERFLOW;};
    let Some(end_b)=off_b.checked_add(len_b as u64)else{return OVERFLOW;};
    if number_a==number_b && (seq_a!=seq_b || (off_a<end_b && off_b<end_a)){return EINVAL;}
    let a=unsafe{slice::from_raw_parts(caller_a,slots_a)};
    let b=unsafe{slice::from_raw_parts(caller_b,slots_b)};
    let mut plan_a=[0u64;redo::MAX];let mut plan_b=[0u64;redo::MAX];
    let Some(pa)=plan_a.get_mut(..slots_a)else{return EINVAL;};
    let Some(pb)=plan_b.get_mut(..slots_b)else{return EINVAL;};
    if let Err(e)=plan_overwrite(v,number_a,&fa,off_a,len_a,pa){return e;}
    if let Err(e)=plan_overwrite(v,number_b,&fb,off_b,len_b,pb){return e;}
    if pa!=a || pb!=b || pa.iter().any(|p|pb.contains(p)){return EUCLEAN;}
    let na=unsafe{slice::from_raw_parts(data_a,bytes_a)};let nb=unsafe{slice::from_raw_parts(data_b,bytes_b)};
    let work=unsafe{slice::from_raw_parts_mut(scratch,redo::BLOCK)};
    let c=unsafe{slice::from_raw_parts_mut(cache,redo::CACHE)};
    let members=[redo::EpochMember{owner:number_a,owner_seq:seq_a,off:off_a,len:len_a as u64,plan:pa,new_data:na},
                 redo::EpochMember{owner:number_b,owner_seq:seq_b,off:off_b,len:len_b as u64,plan:pb,new_data:nb}];
    let mut io=KernelJournalIo{ctx,limit:v.geometry.volume_bytes};
    // Distinct mount-owned initialized WORK buffer, exclusively borrowed
    // under the writer serializer; not used by the checkpoint worker.
    let packed=None;
    let fusion=match unsafe{packed_fusion_arg(storage,cache,scratch,snap,owned,merge_work)}{Ok(f)=>f,Err(e)=>return e};
    match j.append_epoch_cached_fused(&mut io,&members,work,c,packed,fusion){Ok(())=>0,Err(e)=>e}
}

// A3: repr(C) original-caller vector, exact fixed-mapping proofs repeated
// before any log I/O. The C queue retains every file/parser/input/plan
// reference until completion; no member or borrowed pointer escapes here.
#[cfg(not(test))]
#[repr(C)]
pub struct EpochVectorAbi {
    file_state:*const c_void,
    owner:u64,
    off:u64,
    len:usize,
    caller_plan:*const u64,
    slots:usize,
    input:*const u8,
    owner_seq:u16,
    reserved16:u16,
    reserved32:u32,
}
#[cfg(all(not(test),target_pointer_width="64"))]
const _: () = {
    assert!(core::mem::size_of::<EpochVectorAbi>()==64);
    assert!(core::mem::offset_of!(EpochVectorAbi,owner)==8);
    assert!(core::mem::offset_of!(EpochVectorAbi,off)==16);
    assert!(core::mem::offset_of!(EpochVectorAbi,len)==24);
    assert!(core::mem::offset_of!(EpochVectorAbi,caller_plan)==32);
    assert!(core::mem::offset_of!(EpochVectorAbi,slots)==40);
    assert!(core::mem::offset_of!(EpochVectorAbi,input)==48);
    assert!(core::mem::offset_of!(EpochVectorAbi,owner_seq)==56);
    assert!(core::mem::offset_of!(EpochVectorAbi,reserved16)==58);
    assert!(core::mem::offset_of!(EpochVectorAbi,reserved32)==60);
};
#[cfg(not(test))]
#[no_mangle]
pub extern "C" fn rntfs_redo_epoch_vector_abi_size()->usize {core::mem::size_of::<EpochVectorAbi>()}
// Dedicated one-inode streaming writeback vector. The mount's initialized
// stage, plan, items, live active cache, state and scratch are disjoint.
// This does not enlarge the old strict queue or old ABI's n<=8.
#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_arena_append_vector(ctx:*mut c_void,state:*const c_void,
    storage:*mut c_void,raw:*const EpochVectorAbi,n:usize,item_size:usize,
    scratch:*mut u8,cache:*mut u8,owned_stage:*const u8,owned_capacity:usize)->i32{
    if ctx.is_null() || state.is_null() || storage.is_null() || raw.is_null() ||
        !raw.is_aligned() || !storage.cast::<redo::State>().is_aligned() ||
        n==0 || n>redo::ARENA_MEMBERS || item_size!=core::mem::size_of::<EpochVectorAbi>() ||
        scratch.is_null() || cache.is_null(){return EINVAL;}
    let run=||->Res<()>{
        let caller=unsafe{slice::from_raw_parts(raw,n)};
        let first=caller.first().ok_or(EINVAL)?;
        let mut pages=0usize;
        let stage_base=first.input as usize;let plan_base=first.caller_plan as usize;
        if first.file_state.is_null() || first.input.is_null() || first.caller_plan.is_null() ||
            !first.caller_plan.is_aligned() || first.owner_seq==0{return Err(EINVAL);}
        // C owns one bounded initialized contiguous staging allocation and
        // one plan array. Check their complete extents before forming any
        // mutable slice or copying. No N-member object on the kernel stack.
        for m in caller{
            if m.file_state!=first.file_state || m.owner!=first.owner || m.owner_seq!=first.owner_seq ||
                m.reserved16!=0 || m.reserved32!=0 || m.slots==0 || m.slots>redo::MAX ||
                m.len==0 || m.len>redo::WORK || m.off%redo::BLOCK as u64!=0 ||
                m.input as usize!=stage_base.checked_add(pages.checked_mul(redo::BLOCK).ok_or(OVERFLOW)?).ok_or(OVERFLOW)? ||
                m.caller_plan as usize!=plan_base.checked_add(pages.checked_mul(core::mem::size_of::<u64>()).ok_or(OVERFLOW)?).ok_or(OVERFLOW)? ||
                m.len.checked_add(redo::BLOCK-1).ok_or(OVERFLOW)?/redo::BLOCK!=m.slots{return Err(EINVAL);}
            pages=pages.checked_add(m.slots).ok_or(OVERFLOW)?;
            if pages>redo::ARENA_PAGES{return Err(EINVAL);}
            m.off.checked_add(m.len as u64).ok_or(OVERFLOW)?;
        }
        let owned=!owned_stage.is_null();
        if owned && (owned_stage!=first.input || owned_capacity!=redo::CACHE) || !owned && owned_capacity!=0 {return Err(EINVAL);}
        let file_ptr=first.file_state.cast::<CachedFile>();
        if !file_ptr.is_aligned(){return Err(EINVAL);}
        let capacity=unsafe{(*file_ptr).capacity};
        if !RUN_CAPACITIES.contains(&capacity){return Err(EINVAL);}
        let spans=[(first.file_state as usize,map_bytes(capacity)),(storage as usize,core::mem::size_of::<redo::State>()),
            (cache as usize,redo::CACHE),(scratch as usize,redo::BLOCK),
            (raw as usize,n.checked_mul(item_size).ok_or(OVERFLOW)?),
            (stage_base,if owned {owned_capacity}else{pages.checked_mul(redo::BLOCK).ok_or(OVERFLOW)?}),
            (plan_base,pages.checked_mul(core::mem::size_of::<u64>()).ok_or(OVERFLOW)?),
            (state as usize,core::mem::size_of::<Volume>())];
        for (i,&(p,n)) in spans.iter().enumerate(){
            let e=p.checked_add(n).ok_or(OVERFLOW)?;
            for &(q,m) in spans.get(..i).ok_or(EINVAL)?{let f=q.checked_add(m).ok_or(OVERFLOW)?;if p<f&&q<e{return Err(EINVAL);}}
        }
        let v=unsafe{state.cast::<Volume>().as_ref()}.ok_or(EINVAL)?;
        let j=unsafe{storage.cast::<redo::State>().as_mut()}.ok_or(EINVAL)?;
        let f=unsafe{cached_mapping(first.file_state)}?;
        let c=unsafe{slice::from_raw_parts_mut(cache,redo::CACHE)};
        let work=unsafe{slice::from_raw_parts_mut(scratch,redo::BLOCK)};
        let mut io=KernelJournalIo{ctx,limit:v.geometry.volume_bytes};
        if owned {
            // C holds both mutexes and owns this separate full-size initialized
            // stage until this call returns. Only then may it exchange pointers.
            let stage=unsafe{slice::from_raw_parts(owned_stage,owned_capacity)};
            let mut epoch=redo::ImmutableEpoch::new(j,stage,n,pages)?;
            let mut computed=[0u64;redo::MAX];
            for m in caller {
                let plan=unsafe{slice::from_raw_parts(m.caller_plan,m.slots)};
                let out=computed.get_mut(..m.slots).ok_or(EINVAL)?;
                plan_overwrite(v,m.owner,&f,m.off,m.len,out)?;
                if out!=plan{return Err(EUCLEAN);}
                epoch.member(m.owner,m.owner_seq,m.off,m.len as u64,plan)?;
            }
            return epoch.commit(&mut io,work);
        }
        j.begin_draft(n,pages)?;
        let mut computed=[0u64;redo::MAX];
        for m in caller{
            let plan=unsafe{slice::from_raw_parts(m.caller_plan,m.slots)};
            let out=computed.get_mut(..m.slots).ok_or(EINVAL)?;
            plan_overwrite(v,m.owner,&f,m.off,m.len,out)?;
            if out!=plan{return Err(EUCLEAN);}
            let data=unsafe{slice::from_raw_parts(m.input,m.slots.checked_mul(redo::BLOCK).ok_or(OVERFLOW)?)};
            j.add_member(m.owner,m.owner_seq,m.off,m.len as u64,plan,data,c)?;
        }
        j.commit_draft(&mut io,work,c)
    };
    match run(){Ok(())=>0,Err(e)=>e}
}

#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_redo_append_epoch_vector(ctx:*mut c_void,state:*const c_void,
    storage:*mut c_void,raw:*const EpochVectorAbi,n:usize,item_size:usize,
    scratch:*mut u8,cache:*mut u8,batch:u8,bundle:*mut u8,multi_bio:u8,partial:u8,
    snap:*mut c_void,owned:*mut u8,merge_work:*mut u8)->i32{
    if multi_bio!=0 || batch!=1 || !bundle.is_null() {return EINVAL;}
    if ctx.is_null() || storage.is_null() || raw.is_null() || !raw.is_aligned() ||
        n<2 || n>redo::EPOCH_MAX || item_size!=core::mem::size_of::<EpochVectorAbi>() ||
        scratch.is_null() || cache.is_null() || scratch==cache || batch>1 || partial>1 ||
        (!bundle.is_null() && (batch==0 || bundle==scratch || bundle==cache)){return EINVAL;}
    let Some(v)=(unsafe{state.cast::<Volume>().as_ref()})else{return EINVAL;};
    let Some(j)=(unsafe{storage.cast::<redo::State>().as_mut()})else{return EINVAL;};
    let caller=unsafe{slice::from_raw_parts(raw,n)};
    let mut members:[redo::EpochMember<'_>;redo::EPOCH_MAX]=[const {redo::EpochMember{
        owner:0,owner_seq:0,off:0,len:0,plan:&[],new_data:&[]}};redo::EPOCH_MAX];
    let mut computed=[0u64;redo::MAX];
    for (i,m) in caller.iter().enumerate(){
        if m.file_state.is_null() || m.caller_plan.is_null() || !m.caller_plan.is_aligned() || m.input.is_null() ||
            m.reserved16!=0 || m.reserved32!=0 || m.owner_seq==0 || m.slots==0 || m.slots>redo::MAX ||
            m.len==0 || m.len>redo::WORK{return EINVAL;}
        let Some(bytes)=m.slots.checked_mul(redo::BLOCK)else{return OVERFLOW;};
        if partial==0 && (m.off%redo::BLOCK as u64!=0 || bytes!=m.len){return EINVAL;}
        let start=m.off&!(redo::BLOCK as u64-1);
        let Some(end)=m.off.checked_add(m.len as u64).and_then(|v|v.checked_add(redo::BLOCK as u64-1))else{return OVERFLOW;};
        let rounded=end&!(redo::BLOCK as u64-1);
        if rounded.checked_sub(start)!=Some(bytes as u64){return EINVAL;}
        let f=match unsafe{cached_mapping(m.file_state)}{Ok(f)=>f,Err(e)=>return e};
        let plan=unsafe{slice::from_raw_parts(m.caller_plan,m.slots)};
        let Some(p)=computed.get_mut(..m.slots)else{return EINVAL;};
        if let Err(e)=plan_overwrite(v,m.owner,&f,m.off,m.len,p){return e;}
        if p!=plan{return EUCLEAN;}
        let Some(out)=members.get_mut(i)else{return EINVAL;};
        *out=redo::EpochMember{owner:m.owner,owner_seq:m.owner_seq,off:m.off,len:m.len as u64,
                              plan,new_data:unsafe{slice::from_raw_parts(m.input,bytes)}};
    }
    let Some(m)=members.get(..n)else{return EINVAL;};
    // Distinct mount-owned initialized buffers. Rust additionally checks
    // exact group shape, all cross-member physical aliases and capacity.
    let work=unsafe{slice::from_raw_parts_mut(scratch,redo::BLOCK)};
    let c=unsafe{slice::from_raw_parts_mut(cache,redo::CACHE)};
    let packed=None;
    let mut io=KernelJournalIo{ctx,limit:v.geometry.volume_bytes};
    let fusion=match unsafe{packed_fusion_arg(storage,cache,scratch,snap,owned,merge_work)}{Ok(f)=>f,Err(e)=>return e};
    match j.append_epoch_cached_fused(&mut io,m,work,c,packed,fusion){Ok(())=>0,Err(e)=>e}
}

#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_redo_checkpoint_cached(ctx:*mut c_void,storage:*mut c_void,
    cache:*const u8,scratch:*mut u8,coalesce:u8)->i32{
    if ctx.is_null() || storage.is_null() || cache.is_null() || scratch.is_null() || coalesce>1{return EINVAL;}
    let Some(j)=(unsafe{storage.cast::<redo::State>().as_mut()})else{return EINVAL;};
    let c=unsafe{slice::from_raw_parts(cache,redo::CACHE)};
    let b=unsafe{slice::from_raw_parts_mut(scratch,redo::BLOCK)};
    let mut io=KernelJournalIo{ctx,limit:j.desc.volume_bytes};
    match j.checkpoint_cached(&mut io,c,b,coalesce!=0){Ok(())=>0,Err(e)=>e}
}

// M7: separately allocated and exclusively owned checkpoint snapshot.
// Capture and retire require mount writer lock; home I/O uses *only*
// snapshot state/cache, never borrows the concurrent live Rust state.
#[cfg(not(test))]
#[no_mangle]
pub extern "C" fn rntfs_redo_snapshot_size()->usize {core::mem::size_of::<redo::Snapshot>()}
#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_redo_capture_snapshot(storage:*const c_void,cache:*const u8,
    snapshot:*mut c_void,owned:*mut u8)->i32{
    if storage.is_null() || cache.is_null() || snapshot.is_null() || owned.is_null() ||
        storage==snapshot.cast_const() || cache==owned.cast_const(){return EINVAL;}
    let Some(j)=(unsafe{storage.cast::<redo::State>().as_ref()})else{return EINVAL;};
    let Some(s)=(unsafe{snapshot.cast::<redo::Snapshot>().as_mut()})else{return EINVAL;};
    let c=unsafe{slice::from_raw_parts(cache,redo::CACHE)};
    let o=unsafe{slice::from_raw_parts_mut(owned,redo::CACHE)};
    match s.capture(j,c,o){Ok(())=>0,Err(e)=>e}
}
#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_redo_snapshot_home(ctx:*mut c_void,snapshot:*mut c_void,
    owned:*const u8,coalesce:u8)->i32{
    if ctx.is_null() || snapshot.is_null() || owned.is_null() || coalesce>1{return EINVAL;}
    let Some(s)=(unsafe{snapshot.cast::<redo::Snapshot>().as_mut()})else{return EINVAL;};
    let o=unsafe{slice::from_raw_parts(owned,redo::CACHE)};
    let mut io=KernelJournalIo{ctx,limit:s.limit()};
    match s.write_home(&mut io,o,coalesce!=0){Ok(())=>0,Err(e)=>e}
}
#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_redo_snapshot_home_merged(ctx:*mut c_void,snapshot:*mut c_void,
    owned:*const u8,work:*mut u8)->i32{
    if ctx.is_null() || snapshot.is_null() || owned.is_null() || work.is_null() || owned==work.cast_const(){return EINVAL;}
    let Some(s)=(unsafe{snapshot.cast::<redo::Snapshot>().as_mut()})else{return EINVAL;};
    let o=unsafe{slice::from_raw_parts(owned,redo::CACHE)};
    let w=unsafe{slice::from_raw_parts_mut(work,redo::WORK)};
    let mut io=KernelJournalIo{ctx,limit:s.limit()};
    match s.write_home_merged(&mut io,o,w){Ok(())=>0,Err(e)=>e}
}
#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_redo_snapshot_omitted(snapshot:*const c_void)->u64{
    unsafe{snapshot.cast::<redo::Snapshot>().as_ref()}.map_or(0,redo::Snapshot::merged_omitted)
}
#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_redo_snapshot_batches(snapshot:*const c_void)->u64{
    unsafe{snapshot.cast::<redo::Snapshot>().as_ref()}.map_or(0,redo::Snapshot::merged_batches)
}
#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_redo_snapshot_retire(ctx:*mut c_void,storage:*mut c_void,
    snapshot:*mut c_void,scratch:*mut u8)->i32{
    if ctx.is_null() || storage.is_null() || snapshot.is_null() || scratch.is_null() || storage==snapshot{return EINVAL;}
    let Some(j)=(unsafe{storage.cast::<redo::State>().as_mut()})else{return EINVAL;};
    let Some(s)=(unsafe{snapshot.cast::<redo::Snapshot>().as_mut()})else{return EINVAL;};
    let b=unsafe{slice::from_raw_parts_mut(scratch,redo::BLOCK)};
    let mut io=KernelJournalIo{ctx,limit:j.desc.volume_bytes};
    match s.retire(j,&mut io,b){Ok(())=>0,Err(e)=>e}
}

#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_redo_read_visible(ctx:*mut c_void,storage:*const c_void,
    cache:*const u8,off:u64,out:*mut u8,len:usize)->i32{
    if ctx.is_null() || cache.is_null() || out.is_null() || len>redo::WORK{return EINVAL;}
    let Some(j)=(unsafe{storage.cast::<redo::State>().as_ref()})else{return EINVAL;};
    let c=unsafe{slice::from_raw_parts(cache,redo::CACHE)};
    let b=unsafe{slice::from_raw_parts_mut(out,len)};
    let mut io=KernelJournalIo{ctx,limit:j.desc.volume_bytes};
    match j.read_visible(&mut io,c,off,b){Ok(())=>0,Err(e)=>e}
}

/// Dedicated ordinary file-data overlay reader. The raw metadata/Rust RMW
/// paths are not globally intercepted, and direct BIO/pagecache fast paths
/// are explicitly disabled by the new experimental async VFS mode.
#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_redo_cached_read(ctx:*mut c_void,state:*const c_void,
    file_state:*const c_void,resident:*const u8,storage:*const c_void,cache:*const u8,
    off:u64,out:*mut u8,len:usize)->i32{
    if ctx.is_null() || cache.is_null() || out.is_null() || len>redo::WORK{return EINVAL;}
    let Some(v)=(unsafe{state.cast::<Volume>().as_ref()})else{return EINVAL;};
    let data=match unsafe{cached_mapping(file_state)}{Ok(f)=>f,Err(e)=>return e};
    let Some(j)=(unsafe{storage.cast::<redo::State>().as_ref()})else{return EINVAL;};
    if data.compression_unit!=0{return EOPNOTSUPP;}
    let output=unsafe{slice::from_raw_parts_mut(out,len)};
    let c=unsafe{slice::from_raw_parts(cache,redo::CACHE)};
    let mut read=||->Res<usize>{
        if data.resident_len.is_some(){
            let r=if resident.is_null(){None}else{Some(unsafe{slice::from_raw_parts(resident,MAX_RECORD)})};
            return data.read_mode(v,ctx,off,output,r,false);
        }
        let n=data.size.saturating_sub(off).min(output.len() as u64) as usize;
        if n==0{return Ok(0);}
        let active_len=data.initialized.saturating_sub(off).min(n as u64) as usize;
        let (mut active,tail)=output.get_mut(..n).ok_or(EIO)?.split_at_mut(active_len);
        tail.fill(0);
        let mut pos=off;
        let mut io=KernelJournalIo{ctx,limit:v.geometry.volume_bytes};
        if active.is_empty(){return Ok(n);}
        for r in data.runs.from_offset(pos)? {
            if active.is_empty(){break;}
            let end=r.logical.checked_add(r.bytes).ok_or(OVERFLOW)?;
            if pos<r.logical || pos>=end{return Err(EIO);}
            let take=(end-pos).min(active.len() as u64) as usize;
            let (part,rest)=active.split_at_mut(take);
            if r.disk==SPARSE {part.fill(0);}
            else {j.read_visible(&mut io,c,r.disk.checked_add(pos-r.logical).ok_or(OVERFLOW)?,part)?;}
            active=rest;pos=pos.checked_add(take as u64).ok_or(OVERFLOW)?;
        }
        if !active.is_empty(){return Err(EIO);}
        Ok(n)
    };
    match read(){Ok(n)=>n as i32,Err(e)=>e}
}

#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_journal_transact(
    ctx: *mut c_void,
    state: *const c_void,
    file_state: *const c_void,
    storage: *mut c_void,
    number: u64,
    seq: u16,
    off: u64,
    len: usize,
    caller_plan: *const u64,
    slots: usize,
    new_data: *const u8,
    old_data: *mut u8,
    scratch: *mut u8,
    group_fragmented: u8,
    group_old_data: u8,
) -> i32 {
    if ctx.is_null()
        || caller_plan.is_null()
        || storage.is_null()
        || new_data.is_null()
        || old_data.is_null()
        || scratch.is_null()
        || slots == 0
        || slots > journal::MAX_BLOCKS
        || group_fragmented > 1
        || group_old_data > 1
    {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let f = match unsafe { cached_mapping(file_state) } {
        Ok(f) => f,
        Err(e) => return e,
    };
    let Some(j) = (unsafe { storage.cast::<journal::Journal>().as_mut() }) else {
        return EINVAL;
    };
    // SAFETY: caller holds inode and mount transaction locks; plan, new
    // full blocks and exclusive scratch are separately allocated.
    let caller = unsafe { slice::from_raw_parts(caller_plan, slots) };
    let mut plan = [0u64; journal::MAX_BLOCKS];
    let Some(p) = plan.get_mut(..slots) else {
        return EINVAL;
    };
    if let Err(e) = plan_overwrite(v, number, &f, off, len, p) {
        return e;
    }
    if p != caller {
        return EUCLEAN;
    }
    let Some(bytes) = slots.checked_mul(journal::BLOCK) else {
        return OVERFLOW;
    };
    let new = unsafe { slice::from_raw_parts(new_data, bytes) };
    let old = unsafe { slice::from_raw_parts_mut(old_data, bytes) };
    let b = unsafe { slice::from_raw_parts_mut(scratch, journal::BLOCK) };
    let mut io = KernelJournalIo {
        ctx,
        limit: v.geometry.volume_bytes,
    };
    match j.transact_with_groups(&mut io, number, seq, off, len as u64, p, new, old, b,
        group_fragmented == 1, group_old_data == 1) {
        Ok(()) => 0,
        Err(e) => e,
    }
}

#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_resident_prepare(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *const c_void,
    number: u64,
    seq: u16,
    off: u64,
    len: usize,
    input: *const u8,
    new_blocks: *mut u8,
    plan: *mut u64,
) -> i32 {
    if ctx.is_null()
        || input.is_null()
        || new_blocks.is_null()
        || plan.is_null()
        || len > MAX_RECORD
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
    let data = unsafe { slice::from_raw_parts(input, len) };
    let blocks = unsafe { slice::from_raw_parts_mut(new_blocks, 8192) };
    let p = unsafe { slice::from_raw_parts_mut(plan, 2) };
    match resident_prepare(v, ctx, &j.desc, number, seq, off, data, blocks) {
        Ok(result) => {
            p.copy_from_slice(&result);
            0
        }
        Err(e) => e,
    }
}

#[cfg(not(test))]
#[no_mangle]
pub unsafe extern "C" fn rntfs_resident_commit(
    ctx: *mut c_void,
    state: *const c_void,
    storage: *mut c_void,
    number: u64,
    seq: u16,
    off: u64,
    len: usize,
    new_blocks: *const u8,
    plan: *const u64,
    scratch: *mut u8,
) -> i32 {
    if ctx.is_null()
        || new_blocks.is_null()
        || plan.is_null()
        || scratch.is_null()
        || len > MAX_RECORD
    {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let Some(j) = (unsafe { storage.cast::<journal::Journal>().as_mut() }) else {
        return EINVAL;
    };
    let p = unsafe { slice::from_raw_parts(plan, 2) };
    let expected = match resident_blocks(v, &j.desc, number) {
        Ok([a, b]) => [a.disk, b.disk],
        Err(e) => return e,
    };
    if p != expected {
        return EUCLEAN;
    }
    let new = unsafe { slice::from_raw_parts(new_blocks, 8192) };
    let b = unsafe { slice::from_raw_parts_mut(scratch, rntfs_metadata_workspace_size(2)) };
    let mut io = KernelJournalIo {
        ctx,
        limit: v.geometry.volume_bytes,
    };
    match j.transact_resident(&mut io, number, seq, off, len as u64, p, new, b) {
        Ok(()) => 0,
        Err(e) => e,
    }
}

// Journal mode serializes readers/writers and invalidates affected pagecache
// before publication. Caller updates the separate 4 KiB resident bytes.
#[no_mangle]
pub unsafe extern "C" fn rntfs_resident_resize_cache(file_state: *mut c_void, size: u64) -> i32 {
    let Some(f) = (unsafe { file_state.cast::<CachedFile>().as_mut() }) else {
        return EINVAL;
    };
    if f.capacity != MAX_RUNS || f.count != 0 || f.covered != 0 || f.resident_len.is_none()
        || f.listed
        || f.compression_unit != 0
        || size > namespace::MAX_RESIDENT_SIZE
    {
        return EOPNOTSUPP;
    }
    f.size = size;
    f.initialized = size;
    f.resident_len = Some(size as usize);
    0
}

// C owns a variable-sized, aligned, zeroed allocation. Header and run tail
// are written once by cache_file; no retained borrowed/FFI pointer in state.
// The only allowed capacities are the small writer bound and three bounded
// retry sizes. C retries on E2BIG and charges large allocations to a mount.
const RUN_CAPACITIES: [usize; 4] = [MAX_RUNS, 256, 1024, 4096];
#[repr(C)]
struct CachedFile {
    size: u64,
    initialized: u64,
    compression_unit: u64,
    covered: u64,
    count: usize,
    capacity: usize,
    resident_len: Option<usize>,
    listed: bool,
}
const _: () = assert!(size_of::<CachedFile>() % core::mem::align_of::<Run>() == 0);
const _: () = assert!(core::mem::align_of::<CachedFile>() >= core::mem::align_of::<Run>());
fn map_bytes(capacity: usize) -> usize {
    size_of::<CachedFile>() + capacity * size_of::<Run>()
}
fn capacity_for_bytes(len: usize) -> Res<usize> {
    RUN_CAPACITIES
        .into_iter()
        .find(|&n| map_bytes(n) == len)
        .ok_or(EINVAL)
}
// SAFETY: C supplies a live initialized immutable cache of size map_bytes;
// the returned borrowed view never escapes the synchronous FFI call.
unsafe fn cached_mapping<'a>(ptr: *const c_void) -> Res<FileMapping<&'a [Run]>> {
    if ptr.is_null() || (ptr as usize) % core::mem::align_of::<CachedFile>() != 0 {
        return Err(EINVAL);
    }
    let h = unsafe { ptr.cast::<CachedFile>().as_ref() }.ok_or(EINVAL)?;
    if !RUN_CAPACITIES.contains(&h.capacity) || h.count > h.capacity {
        return Err(EIO);
    }
    let values = unsafe {
        slice::from_raw_parts(
            ptr.cast::<u8>().add(size_of::<CachedFile>()).cast::<Run>(),
            h.count,
        )
    };
    Ok(FileMapping {
        size: h.size,
        initialized: h.initialized,
        compression_unit: h.compression_unit,
        resident_len: h.resident_len,
        listed: h.listed,
        runs: RunStorage {
            values,
            count: h.count,
            covered: h.covered,
        },
    })
}
// Physical sectors for nonresident mappings, including sparse/compressed
// streams' actually mapped runs. Resident stat retains the original
// driver convention. This makes conversion and subsequent reopen agree.
#[no_mangle]
pub unsafe extern "C" fn rntfs_file_allocated_blocks(file_state: *const c_void, blocks: *mut u64) -> i32 {
    if blocks.is_null() {return EINVAL;}
    let f=match unsafe {cached_mapping(file_state)} {Ok(f)=>f,Err(e)=>return e};
    let calc = || -> Res<u64> {
        // Resident DATA occupies the MFT record, not separately allocated file clusters.
        if f.resident_len.is_some() {return Ok(0);}
        let mut total=0u64;
        for r in f.runs.all()? {
            if r.disk!=SPARSE {total=total.checked_add(r.bytes).ok_or(OVERFLOW)?;}
        }
        if total%512!=0 {return Err(EIO);}
        Ok(total/512)
    };
    match calc(){Ok(n)=>{unsafe{blocks.write(n)};0},Err(e)=>e}
}

#[no_mangle]
pub extern "C" fn rntfs_file_state_size() -> usize {
    map_bytes(MAX_RUNS)
}
#[no_mangle]
pub extern "C" fn rntfs_file_state_grow(old_size: usize) -> usize {
    let Ok(cap) = capacity_for_bytes(old_size) else {
        return 0;
    };
    RUN_CAPACITIES
        .into_iter()
        .find(|&n| n > cap)
        .map_or(0, map_bytes)
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_cache_file(
    ctx: *mut c_void,
    state: *const c_void,
    num: u64,
    seq: u16,
    scratch: *mut u8,
    file_state: *mut c_void,
    file_state_len: usize,
    resident: *mut u8,
) -> i32 {
    if ctx.is_null() || scratch.is_null() || file_state.is_null() || resident.is_null() {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let capacity = match capacity_for_bytes(file_state_len) {
        Ok(c) => c,
        Err(e) => return e,
    };
    if (file_state as usize) % core::mem::align_of::<CachedFile>() != 0 {
        return EINVAL;
    }
    // SAFETY: C provides distinct fresh zeroed allocation of exactly the
    // validated size, and two independent MAX_RECORD byte scratch buffers.
    // Run contains only integers, so zeroed trailing storage is valid.
    let scratch = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let resident = unsafe { slice::from_raw_parts_mut(resident, MAX_RECORD) };
    let values = unsafe {
        slice::from_raw_parts_mut(
            file_state
                .cast::<u8>()
                .add(size_of::<CachedFile>())
                .cast::<Run>(),
            capacity,
        )
    };
    match FileMapping::new_with_storage(v, ctx, num, seq, scratch, resident, values, E2BIG) {
        Ok(data) => {
            let h = CachedFile {
                size: data.size,
                initialized: data.initialized,
                compression_unit: data.compression_unit,
                covered: data.runs.covered,
                count: data.runs.count,
                capacity,
                resident_len: data.resident_len,
                listed: data.listed,
            };
            let inline = data.resident_len.is_some();
            // Consumed view is no longer used before writing disjoint header.
            unsafe { file_state.cast::<CachedFile>().write(h) };
            inline as i32
        }
        Err(e) => e,
    }
}

// A successful index lookup leaves its verified, USA-fixed MFT record in
// the caller's scratch. Reusing those immutable bytes avoids fetching the
// identical record again when constructing a new inode. This does NOT
// defer data-run validation or trust the I30 key as file metadata.
#[no_mangle]
pub unsafe extern "C" fn rntfs_cache_file_checked_record(
    state: *const c_void,
    seq: u16,
    record: *const u8,
    file_state: *mut c_void,
    file_state_len: usize,
    resident: *mut u8,
) -> i32 {
    if record.is_null() || file_state.is_null() || resident.is_null() {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let capacity = match capacity_for_bytes(file_state_len) { Ok(c) => c, Err(e)=>return e };
    if (file_state as usize) % core::mem::align_of::<CachedFile>() != 0 { return EINVAL; }
    let values = unsafe { slice::from_raw_parts_mut(file_state.cast::<u8>().add(size_of::<CachedFile>()).cast::<Run>(),capacity) };
    let record = unsafe { slice::from_raw_parts(record, v.geometry.record_size) };
    let resident = unsafe { slice::from_raw_parts_mut(resident, MAX_RECORD) };
    match FileMapping::from_record_with_storage(v, seq, record, resident, values, E2BIG) {
        Ok(data) => {
            let inline = data.resident_len.is_some();
            let h = CachedFile { size:data.size, initialized:data.initialized, compression_unit:data.compression_unit,
                covered:data.runs.covered, count:data.runs.count, capacity, resident_len:data.resident_len, listed:data.listed };
            unsafe { file_state.cast::<CachedFile>().write(h) };
            inline as i32
        }
        Err(e) => e,
    }
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_cached_read(
    ctx: *mut c_void,
    state: *const c_void,
    file_state: *const c_void,
    resident: *const u8,
    off: u64,
    out: *mut u8,
    len: usize,
) -> i32 {
    if ctx.is_null() || out.is_null() || len > MAX_BULK_IO {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let data = match unsafe { cached_mapping(file_state) } {
        Ok(f) => f,
        Err(e) => return e,
    };
    // SAFETY: file_state and optional resident buffer are immutable and
    // owned by a live inode; out is exclusive for this synchronous read.
    let resident = if resident.is_null() {
        None
    } else {
        Some(unsafe { slice::from_raw_parts(resident, MAX_RECORD) })
    };
    let output = unsafe { slice::from_raw_parts_mut(out, len) };
    match data.read_mode(v, ctx, off, output, resident, true) {
        Ok(n) => n as i32,
        Err(e) => e,
    }
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_compression_unit(file_state: *const c_void) -> usize {
    unsafe { cached_mapping(file_state) }.map_or(0, |f| f.compression_unit as usize)
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_read_compressed(
    ctx: *mut c_void,
    state: *const c_void,
    file_state: *const c_void,
    off: u64,
    out: *mut u8,
    len: usize,
    scratch: *mut u8,
    unit_buf: *mut u8,
    unit: usize,
    cached: *mut u64,
) -> i32 {
    if ctx.is_null()
        || out.is_null()
        || scratch.is_null()
        || unit_buf.is_null()
        || cached.is_null()
        || len > MAX_BULK_IO
        || unit > 65536
    {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let f = match unsafe { cached_mapping(file_state) } {
        Ok(f) => f,
        Err(e) => return e,
    };
    if unit as u64 != f.compression_unit || unit == 0 {
        return EINVAL;
    }
    let out = unsafe { slice::from_raw_parts_mut(out, len) };
    let scratch = unsafe { slice::from_raw_parts_mut(scratch, unit) };
    let unit_buf = unsafe { slice::from_raw_parts_mut(unit_buf, unit) };
    let cache = unsafe { &mut *cached };
    match f.compressed_read(v, ctx, off, out, scratch, unit_buf, cache) {
        Ok(n) => n as i32,
        Err(e) => e,
    }
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_cached_prefetch(
    ctx: *mut c_void,
    file_state: *const c_void,
    off: u64,
    len: usize,
) {
    if ctx.is_null() {
        return;
    }
    if let Ok(data) = unsafe { cached_mapping(file_state) } {
        let _ = data.prefetch(ctx, off, len);
    }
}

// Reader-only alternate DATA stream interface. A distinct explicit xattr
// namespace uses canonical lowercase hex of the *exact* UTF-8 stream name.
// This neither interprets the name as a path nor aliases user/security/EA
// xattrs. Directory, reparse and listed stream access are unsupported.
const STREAM_PREFIX: &[u8] = b"user.ntfs.stream.";
const STREAM_NAME_BYTES: usize = (255 - STREAM_PREFIX.len()) / 2;
const STREAM_VALUE_MAX: usize = 65536;
const STREAM_RUNS: usize = 256;
const STREAM_RUN_BYTES: usize = STREAM_RUNS * size_of::<Run>();
const STREAM_LARGE_WORK: usize = STREAM_RUN_BYTES + 2 * 65536;
const ENODATA: i32 = -61;
const ERANGE: i32 = -34;
const ENOBUFS: i32 = -105;
const HEX: &[u8] = b"0123456789abcdef";
fn named_data_name(a: Attr<'_>) -> Res<&[u8]> {
    if a.kind != DATA || !a.named {
        return Err(EINVAL);
    }
    let n = *a.raw.get(9).ok_or(EIO)? as usize;
    let off = u16_at(a.raw, 10)? as usize;
    let minimum = if a.resident {
        24
    } else if a.flags & 0x8001 != 0 && u64_at(a.raw, 16)? == 0 {
        72
    } else {
        64
    };
    let content = u16_at(a.raw, if a.resident { 20 } else { 32 })? as usize;
    let len = n.checked_mul(2).ok_or(OVERFLOW)?;
    if n == 0
        || off < minimum
        || off % 2 != 0
        || off.checked_add(len).ok_or(OVERFLOW)? > content
        || content > a.raw.len()
    {
        return Err(EIO);
    }
    bytes(a.raw, off, len)
}
// Returns None for an otherwise valid name beyond the Linux xattr name cap.
fn stream_utf8(raw: &[u8], out: &mut [u8]) -> Res<Option<usize>> {
    if raw.is_empty() || raw.len() % 2 != 0 {
        return Err(EIO);
    }
    let mut at = 0usize;
    for ch in char::decode_utf16(raw.chunks_exact(2).map(|p| u16_at(p, 0).unwrap_or(0))) {
        let ch = ch.map_err(|_| EIO)?;
        if ch == '\0' {
            return Err(EIO);
        }
        let mut encoded = [0; 4];
        let b = ch.encode_utf8(&mut encoded).as_bytes();
        let end = at.checked_add(b.len()).ok_or(OVERFLOW)?;
        if let Some(dst) = out.get_mut(at..end) {
            dst.copy_from_slice(b);
        }
        at = end;
    }
    Ok(if at <= out.len() { Some(at) } else { None })
}
fn unhex_name(name: &[u8], out: &mut [u8; STREAM_NAME_BYTES]) -> Res<usize> {
    if name.is_empty() || name.len() % 2 != 0 || name.len() > out.len() * 2 {
        return Err(EINVAL);
    }
    fn nibble(b: u8) -> Res<u8> {
        match b {
            b'0'..=b'9' => Ok(b - b'0'),
            b'a'..=b'f' => Ok(b - b'a' + 10),
            _ => Err(EINVAL),
        }
    }
    for (dst, pair) in out.iter_mut().zip(name.chunks_exact(2)) {
        *dst = (nibble(*pair.first().ok_or(EINVAL)?)? << 4) | nibble(*pair.get(1).ok_or(EINVAL)?)?;
    }
    let len = name.len() / 2;
    let data = out.get(..len).ok_or(EINVAL)?;
    if core::str::from_utf8(data).is_err() || data.contains(&0) {
        return Err(EINVAL);
    }
    Ok(len)
}
fn stream_record(
    v: &Volume,
    ctx: *mut c_void,
    num: u64,
    seq: u16,
    scratch: &mut [u8],
    list_buf: &mut [u8],
) -> Res<(usize, Option<usize>)> {
    if num < 16 {
        return Err(EOPNOTSUPP);
    }
    let r = v.record(ctx, num, scratch)?;
    if u16_at(r, 16)? != seq {
        return Err(EIO);
    }
    if u16_at(r, 22)? & 2 != 0 {
        return Err(EOPNOTSUPP);
    }
    let list = attr_list(r)?
        .map(|a| load_attr_list(v, ctx, a, list_buf))
        .transpose()?;
    Ok((r.len(), list))
}
// Preserve exact raw names from the checked list record, without extending
// the existing compact ListEntry used by metadata/writer parsing.
fn next_named_list_entry<'a>(list: &'a [u8], at: &mut usize) -> Res<Option<(ListEntry, &'a [u8])>> {
    let start = *at;
    let Some(e) = next_list_entry(list, at)? else {
        return Ok(None);
    };
    let raw = list.get(start..*at).ok_or(EIO)?;
    let name = if e.named {
        let n = *raw.get(6).ok_or(EIO)? as usize;
        let off = *raw.get(7).ok_or(EIO)? as usize;
        if off % 2 != 0 {
            return Err(EIO);
        }
        bytes(raw, off, n.checked_mul(2).ok_or(OVERFLOW)?)?
    } else {
        &[]
    };
    Ok(Some((e, name)))
}
fn listed_named_attr<'a>(record: &'a [u8], e: ListEntry, name: &[u8]) -> Res<Attr<'a>> {
    if e.kind != DATA || !e.named {
        return Err(EIO);
    }
    let mut found = None;
    visit(record, |a| {
        if u16_at(a.raw, 14)? == e.id {
            if found.is_some() || a.kind != DATA || !a.named || named_data_name(a)? != name {
                return Err(EIO);
            }
            let vcn = if a.resident { 0 } else { u64_at(a.raw, 16)? };
            if vcn != e.vcn {
                return Err(EIO);
            }
            found = Some(a);
        }
        Ok(())
    })?;
    found.ok_or(EIO)
}
fn verify_named_record(record: &[u8], list: &[u8], reference: u64) -> Res<()> {
    visit(record, |a| {
        if a.kind != DATA || !a.named {
            return Ok(());
        }
        let name = named_data_name(a)?;
        let id = u16_at(a.raw, 14)?;
        let vcn = if a.resident { 0 } else { u64_at(a.raw, 16)? };
        let mut at = 0usize;
        let mut found = false;
        while let Some((e, raw)) = next_named_list_entry(list, &mut at)? {
            if e.reference == reference
                && e.kind == DATA
                && e.named
                && e.id == id
                && e.vcn == vcn
                && raw == name
            {
                if found {
                    return Err(EIO);
                }
                found = true;
            }
        }
        if !found {
            return Err(EIO);
        }
        Ok(())
    })
}
// Validate the base and every named DATA extension's exact reference/name and
// all named DATA entries within each visited record. No recursive traversal,
// no retained pointer to a record scratch buffer. The list is <=4096 bytes.
// Header VCN continuity is checked for *every* named stream; full runlist
// allocation/physical validation is done on the selected stream in get.
fn validate_named_list(
    v: &Volume,
    ctx: *mut c_void,
    num: u64,
    seq: u16,
    list: &[u8],
    scratch: &mut [u8],
) -> Res<()> {
    let record = v.record(ctx, num, scratch)?;
    verify_named_record(record, list, num | ((seq as u64) << 48))?;
    let mut at = 0usize;
    let mut count = 0usize;
    let mut last_kind = 0u32;
    let mut utf = [0; STREAM_NAME_BYTES];
    loop {
        let start = at;
        let Some((e, name)) = next_named_list_entry(list, &mut at)? else {
            break;
        };
        count = count.checked_add(1).ok_or(OVERFLOW)?;
        if count > 128 || e.kind < last_kind {
            return Err(EIO);
        }
        last_kind = e.kind;
        if e.kind != DATA || !e.named {
            continue;
        }
        stream_utf8(name, &mut utf)?;
        listed_extent(v, ctx, num, seq, e, scratch)?;
        let record = scratch.get(..v.geometry.record_size).ok_or(EIO)?;
        verify_named_record(record, list, e.reference)?;
        let a = listed_named_attr(record, e, name)?;
        if !a.resident && u64_at(a.raw, 24)? < e.vcn {
            return Err(EIO);
        }
        // Scan only prior list entries: the latest same-name segment must
        // end exactly where this one begins; a second VCN0 is ambiguous.
        let mut prior = None;
        let mut pos = 0usize;
        while pos < start {
            let (other, raw) = next_named_list_entry(list, &mut pos)?.ok_or(EIO)?;
            if other.kind == DATA && other.named && raw == name {
                prior = Some(other);
            }
        }
        if e.vcn == 0 {
            if prior.is_some() {
                return Err(EIO);
            }
        } else {
            let prev = prior.ok_or(EIO)?;
            if prev.vcn >= e.vcn {
                return Err(EIO);
            }
            listed_extent(v, ctx, num, seq, prev, scratch)?;
            let a = listed_named_attr(
                scratch.get(..v.geometry.record_size).ok_or(EIO)?,
                prev,
                name,
            )?;
            if a.resident || u64_at(a.raw, 24)?.checked_add(1).ok_or(OVERFLOW)? != e.vcn {
                return Err(EIO);
            }
        }
    }
    Ok(())
}
fn emit_stream_name(
    raw: &[u8],
    len: &mut usize,
    out: &mut Option<&mut [u8]>,
    utf: &mut [u8; STREAM_NAME_BYTES],
) -> Res<()> {
    let Some(n) = stream_utf8(raw, utf)? else {
        return Ok(());
    };
    let hex_len = n.checked_mul(2).ok_or(OVERFLOW)?;
    let entry_len = STREAM_PREFIX
        .len()
        .checked_add(hex_len)
        .and_then(|x| x.checked_add(1))
        .ok_or(OVERFLOW)?;
    let end = len.checked_add(entry_len).ok_or(OVERFLOW)?;
    if end > STREAM_VALUE_MAX {
        return Err(E2BIG);
    }
    if let Some(buf) = out.as_deref_mut() {
        let dest = buf.get_mut(*len..end).ok_or(ERANGE)?;
        let (prefix, rest) = dest.split_at_mut(STREAM_PREFIX.len());
        prefix.copy_from_slice(STREAM_PREFIX);
        let (hex, zero) = rest.split_at_mut(hex_len);
        for (p, b) in hex.chunks_exact_mut(2).zip(utf.get(..n).ok_or(EIO)?) {
            *p.first_mut().ok_or(EIO)? = *HEX.get((b >> 4) as usize).ok_or(EIO)?;
            *p.get_mut(1).ok_or(EIO)? = *HEX.get((b & 15) as usize).ok_or(EIO)?;
        }
        zero.fill(0);
    }
    *len = end;
    Ok(())
}
fn listed_stream_list(
    v: &Volume,
    ctx: *mut c_void,
    num: u64,
    seq: u16,
    list: &[u8],
    scratch: &mut [u8],
    mut out: Option<&mut [u8]>,
) -> Res<usize> {
    validate_named_list(v, ctx, num, seq, list, scratch)?;
    let mut at = 0usize;
    let mut len = 0usize;
    let mut utf = [0; STREAM_NAME_BYTES];
    while let Some((e, name)) = next_named_list_entry(list, &mut at)? {
        if e.kind == DATA && e.named && e.vcn == 0 {
            emit_stream_name(name, &mut len, &mut out, &mut utf)?;
        }
    }
    Ok(len)
}
fn stream_list(record: &[u8], mut out: Option<&mut [u8]>) -> Res<usize> {
    let mut len = 0usize;
    let mut utf = [0u8; STREAM_NAME_BYTES];
    visit(record, |a| {
        if a.kind != DATA || !a.named {
            return Ok(());
        }
        let raw = named_data_name(a)?;
        // Duplicate exact names without an attribute list are ambiguous.
        let mut duplicates = 0usize;
        visit(record, |other| {
            if other.kind == DATA && other.named && named_data_name(other)? == raw {
                duplicates = duplicates.checked_add(1).ok_or(OVERFLOW)?;
            }
            Ok(())
        })?;
        if duplicates != 1 {
            return Err(EIO);
        }
        emit_stream_name(raw, &mut len, &mut out, &mut utf)?;
        Ok(())
    })?;
    Ok(len)
}
fn stream_get(
    v: &Volume,
    ctx: *mut c_void,
    record: &[u8],
    encoded: &[u8],
    output: Option<&mut [u8]>,
    storage: &mut [Run],
    extra: &mut [u8],
) -> Res<usize> {
    let mut name = [0u8; STREAM_NAME_BYTES];
    let n = unhex_name(encoded, &mut name)?;
    let wanted = name.get(..n).ok_or(EINVAL)?;
    // Validate every named attribute, including ambiguity unrelated to the
    // requested name, before exposing a value.
    stream_list(record, None)?;
    let mut selected = None;
    let mut utf = [0u8; STREAM_NAME_BYTES];
    visit(record, |a| {
        if a.kind != DATA || !a.named {
            return Ok(());
        }
        let raw = named_data_name(a)?;
        if let Some(len) = stream_utf8(raw, &mut utf)? {
            if utf.get(..len).ok_or(EIO)? == wanted {
                if selected.is_some() {
                    return Err(EIO);
                }
                selected = Some(a);
            }
        }
        Ok(())
    })?;
    let a = selected.ok_or(ENODATA)?;
    if a.flags & !0x8001 != 0 {
        return Err(EOPNOTSUPP);
    }
    if a.resident {
        let data = a.value()?;
        if let Some(out) = output {
            out.get_mut(..data.len())
                .ok_or(ERANGE)?
                .copy_from_slice(data);
        }
        return Ok(data.len());
    }
    // Named DATA uses the same mapping/compression format as unnamed DATA.
    // Its name and content are already validated separately above.
    let size = u64_at(a.raw, 48)?;
    if size > STREAM_VALUE_MAX as u64 {
        return Err(E2BIG);
    }
    let mut runs = RunStorage::empty(storage);
    let (size, initialized, unit) = if a.flags & 1 != 0 {
        let unnamed = Attr { named: false, ..a };
        unnamed.compressed_into(v.geometry, &mut runs, EOPNOTSUPP)?
    } else {
        if u64_at(a.raw, 16)? != 0 {
            return Err(EOPNOTSUPP);
        }
        let offset = u16_at(a.raw, 32)? as usize;
        runs.append_encoded(
            a.raw.get(offset..).ok_or(EIO)?,
            v.geometry,
            true,
            true,
            EOPNOTSUPP,
        )?;
        let init = u64_at(a.raw, 56)?;
        if runs.covered != u64_at(a.raw, 40)? {
            return Err(EIO);
        }
        if a.flags & 0x8000 != 0 {
            let mut used = 0u64;
            for run in runs.all()? {
                if run.disk != SPARSE {
                    used = used.checked_add(run.bytes).ok_or(OVERFLOW)?;
                }
            }
            if used != u64_at(a.raw, 64)? {
                return Err(EIO);
            }
        } else if runs.all()?.iter().any(|r| r.disk == SPARSE) {
            return Err(EIO);
        }
        if init > size
            || size > runs.covered
            || (runs.covered != 0
                && u64_at(a.raw, 24)?.checked_add(1).ok_or(OVERFLOW)?
                    != runs.covered.checked_div(v.geometry.cluster).ok_or(EIO)?)
        {
            return Err(EIO);
        }
        (size, init, 0)
    };
    let map = FileMapping {
        size,
        initialized,
        compression_unit: unit,
        runs,
        resident_len: None,
        listed: false,
    };
    read_stream_map(v, ctx, &map, output, extra)
}
fn read_stream_map<T: AsRef<[Run]>>(
    v: &Volume,
    ctx: *mut c_void,
    map: &FileMapping<T>,
    output: Option<&mut [u8]>,
    extra: &mut [u8],
) -> Res<usize> {
    let size = map.size;
    let unit = map.compression_unit;
    let n = usize::try_from(size).map_err(|_| OVERFLOW)?;
    let Some(out) = output else {
        return Ok(n);
    };
    let out = out.get_mut(..n).ok_or(ERANGE)?;
    if unit == 0 {
        return map.read_mode(v, ctx, 0, out, None, false);
    }
    let unit = usize::try_from(unit).map_err(|_| OVERFLOW)?;
    let work = extra
        .get_mut(..unit.checked_mul(2).ok_or(OVERFLOW)?)
        .ok_or(ENOBUFS)?;
    let (scratch, decoded) = work.split_at_mut(unit);
    let mut cached = u64::MAX;
    map.compressed_read(v, ctx, 0, out, scratch, decoded, &mut cached)
}
fn listed_stream_get(
    v: &Volume,
    ctx: *mut c_void,
    num: u64,
    seq: u16,
    list: &[u8],
    scratch: &mut [u8],
    encoded: &[u8],
    output: Option<&mut [u8]>,
    storage: &mut [Run],
    extra: &mut [u8],
) -> Res<usize> {
    let mut wanted = [0; STREAM_NAME_BYTES];
    let n = unhex_name(encoded, &mut wanted)?;
    let wanted = wanted.get(..n).ok_or(EINVAL)?;
    validate_named_list(v, ctx, num, seq, list, scratch)?;
    let mut all = RunStorage::empty(storage);
    let mut meta = None;
    let mut resident = None;
    let mut at = 0usize;
    let mut utf = [0; STREAM_NAME_BYTES];
    while let Some((e, name)) = next_named_list_entry(list, &mut at)? {
        if e.kind != DATA || !e.named {
            continue;
        }
        let Some(n) = stream_utf8(name, &mut utf)? else {
            continue;
        };
        if utf.get(..n).ok_or(EIO)? != wanted {
            continue;
        }
        if resident.is_some() || e.vcn != all.covered.checked_div(v.geometry.cluster).ok_or(EIO)? {
            return Err(EIO);
        }
        listed_extent(v, ctx, num, seq, e, scratch)?;
        let a = listed_named_attr(scratch.get(..v.geometry.record_size).ok_or(EIO)?, e, name)?;
        if a.flags & !0x8001 != 0 {
            return Err(EOPNOTSUPP);
        }
        if a.resident {
            if meta.is_some() || e.vcn != 0 {
                return Err(EIO);
            }
            resident = Some((e, name));
            continue;
        }
        let unit = if a.flags & 1 != 0 {
            let exp = u16_at(a.raw, 34)?;
            if a.flags != 1
                || v.geometry.cluster > 4096
                || (e.vcn == 0 && exp != 4)
                || (e.vcn != 0 && exp != 0 && exp != 4)
            {
                return Err(EOPNOTSUPP);
            }
            v.geometry.cluster.checked_mul(16).ok_or(OVERFLOW)?
        } else {
            0
        };
        if e.vcn == 0 {
            let alloc = u64_at(a.raw, 40)?;
            let size = u64_at(a.raw, 48)?;
            let init = u64_at(a.raw, 56)?;
            if size > STREAM_VALUE_MAX as u64 {
                return Err(E2BIG);
            }
            if init > size || size > alloc {
                return Err(EIO);
            }
            let used = if a.flags & 0x8001 != 0 {
                Some(u64_at(a.raw, 64)?)
            } else {
                None
            };
            meta = Some((a.flags, unit, alloc, size, init, used));
        } else {
            let (flags, first_unit, _, _, _, _) = meta.ok_or(EIO)?;
            if flags != a.flags || first_unit != unit {
                return Err(EIO);
            }
        }
        let off = u16_at(a.raw, 32)? as usize;
        let prev = all.covered;
        all.append_encoded(
            a.raw.get(off..).ok_or(EIO)?,
            v.geometry,
            true,
            true,
            EOPNOTSUPP,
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
    if let Some((e, name)) = resident {
        listed_extent(v, ctx, num, seq, e, scratch)?;
        let a = listed_named_attr(scratch.get(..v.geometry.record_size).ok_or(EIO)?, e, name)?;
        let data = a.value()?;
        if let Some(out) = output {
            out.get_mut(..data.len())
                .ok_or(ERANGE)?
                .copy_from_slice(data);
        }
        return Ok(data.len());
    }
    let (flags, unit, alloc, size, init, used) = meta.ok_or(ENODATA)?;
    if all.covered != alloc || size > alloc {
        return Err(EIO);
    }
    let mut actual = 0u64;
    let mut sparse = false;
    if unit != 0 && all.covered.checked_rem(unit).ok_or(EIO)? != 0 {
        return Err(EIO);
    }
    for r in all.all()? {
        if r.disk == SPARSE {
            if flags == 0 {
                return Err(EIO);
            }
            sparse = true;
        } else {
            if unit != 0 && sparse && r.logical.checked_rem(unit).ok_or(EIO)? != 0 {
                return Err(EIO);
            }
            sparse = false;
            actual = actual.checked_add(r.bytes).ok_or(OVERFLOW)?;
        }
    }
    if used.is_some_and(|n| n != actual) {
        return Err(EIO);
    }
    let map = FileMapping {
        size,
        initialized: init,
        compression_unit: unit,
        runs: all,
        resident_len: None,
        listed: true,
    };
    read_stream_map(v, ctx, &map, output, extra)
}
#[no_mangle]
pub extern "C" fn rntfs_stream_scratch_size() -> usize {
    2 * MAX_RECORD
}
#[no_mangle]
pub extern "C" fn rntfs_stream_workspace_size(compressed: i32) -> usize {
    if compressed != 0 {
        STREAM_LARGE_WORK
    } else {
        STREAM_RUN_BYTES
    }
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_stream_list(
    ctx: *mut c_void,
    state: *const c_void,
    num: u64,
    seq: u16,
    scratch: *mut u8,
    out: *mut u8,
    len: usize,
) -> i32 {
    if ctx.is_null() || scratch.is_null() || len > STREAM_VALUE_MAX || (len != 0 && out.is_null()) {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let scratch = unsafe { slice::from_raw_parts_mut(scratch, 2 * MAX_RECORD) };
    let (record, list_buf) = scratch.split_at_mut(MAX_RECORD);
    let output = if len == 0 {
        None
    } else {
        Some(unsafe { slice::from_raw_parts_mut(out, len) })
    };
    let result = stream_record(v, ctx, num, seq, record, list_buf).and_then(|(n, list)| {
        if let Some(len) = list {
            listed_stream_list(
                v,
                ctx,
                num,
                seq,
                list_buf.get(..len).ok_or(EIO)?,
                record,
                output,
            )
        } else {
            stream_list(record.get(..n).ok_or(EIO)?, output)
        }
    });
    match result {
        Ok(n) => n as i32,
        Err(e) => e,
    }
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_stream_get(
    ctx: *mut c_void,
    state: *const c_void,
    num: u64,
    seq: u16,
    name: *const u8,
    name_len: usize,
    scratch: *mut u8,
    out: *mut u8,
    len: usize,
    work: *mut u8,
    work_len: usize,
) -> i32 {
    if ctx.is_null()
        || name.is_null()
        || scratch.is_null()
        || work.is_null()
        || name_len == 0
        || name_len > 2 * STREAM_NAME_BYTES
        || len > STREAM_VALUE_MAX
        || (len != 0 && out.is_null())
        || !matches!(work_len, STREAM_RUN_BYTES | STREAM_LARGE_WORK)
        || (work as usize) % core::mem::align_of::<Run>() != 0
    {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let scratch = unsafe { slice::from_raw_parts_mut(scratch, 2 * MAX_RECORD) };
    let (record, list_buf) = scratch.split_at_mut(MAX_RECORD);
    let name = unsafe { slice::from_raw_parts(name, name_len) };
    let output = if len == 0 {
        None
    } else {
        Some(unsafe { slice::from_raw_parts_mut(out, len) })
    };
    // C owns zeroed aligned work and disjoint record/name/output buffers.
    let runs = unsafe { slice::from_raw_parts_mut(work.cast::<Run>(), STREAM_RUNS) };
    let extra = unsafe {
        slice::from_raw_parts_mut(work.add(STREAM_RUN_BYTES), work_len - STREAM_RUN_BYTES)
    };
    let result = stream_record(v, ctx, num, seq, record, list_buf).and_then(|(n, list)| {
        if let Some(len) = list {
            listed_stream_get(
                v,
                ctx,
                num,
                seq,
                list_buf.get(..len).ok_or(EIO)?,
                record,
                name,
                output,
                runs,
                extra,
            )
        } else {
            stream_get(
                v,
                ctx,
                record.get(..n).ok_or(EIO)?,
                name,
                output,
                runs,
                extra,
            )
        }
    });
    match result {
        Ok(n) => n as i32,
        Err(e) => e,
    }
}

const UPCASE_BYTES: usize = 65_536 * 2;

fn upcase(table: &[u8], word: u16) -> Res<u16> {
    u16_at(table, word as usize * 2)
}

fn folded_name(table: &[u8], name: &[u8], output: &mut [u16]) -> Res<usize> {
    // ASCII is valid UTF-8 and exactly one UTF-16 word per byte. Keep the
    // volume's actual UpCase table even for punctuation/case; no assumption
    // that a nonstandard validated table equals the host's Unicode rules.
    if name.is_ascii() {
        let target = output.get_mut(..name.len()).ok_or(EOPNOTSUPP)?;
        for (dst, src) in target.iter_mut().zip(name.iter()) {
            *dst = upcase(table, *src as u16)?;
        }
        return Ok(target.len());
    }
    let name = core::str::from_utf8(name).map_err(|_| EINVAL)?;
    let mut length = 0usize;
    for word in name.encode_utf16() {
        *output.get_mut(length).ok_or(EOPNOTSUPP)? = upcase(table, word)?;
        length = length.checked_add(1).ok_or(OVERFLOW)?;
    }
    Ok(length)
}

fn names_equal(table: &[u8], left: &[u8], right: &[u8]) -> Res<bool> {
    if table.len() != UPCASE_BYTES {
        return Err(EIO);
    }
    if left.is_ascii() && right.is_ascii() {
        if left.len() != right.len() {
            return Ok(false);
        }
        if left == right {
            return Ok(true);
        }
        for (a, b) in left.iter().zip(right.iter()) {
            if upcase(table, *a as u16)? != upcase(table, *b as u16)? {
                return Ok(false);
            }
        }
        return Ok(true);
    }
    let left = core::str::from_utf8(left).map_err(|_| EINVAL)?;
    let right = core::str::from_utf8(right).map_err(|_| EINVAL)?;
    let mut a = left.encode_utf16();
    let mut b = right.encode_utf16();
    loop {
        match (a.next(), b.next()) {
            (Some(x), Some(y)) if upcase(table, x)? == upcase(table, y)? => {}
            (None, None) => return Ok(true),
            _ => return Ok(false),
        }
    }
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_validate_upcase(table: *const u8, len: usize) -> i32 {
    if table.is_null() || len != UPCASE_BYTES {
        return EINVAL;
    }
    // SAFETY: immutable table allocated and filled by C during mount.
    let table = unsafe { slice::from_raw_parts(table, len) };
    for word in 0..=u16::MAX {
        let Ok(mapped) = upcase(table, word) else {
            return EIO;
        };
        if (mapped == 0 && word != 0)
            || (mapped == b'/' as u16 && word != b'/' as u16)
            || upcase(table, mapped) != Ok(mapped)
        {
            return EIO;
        }
    }
    for ch in b'a'..=b'z' {
        if upcase(table, ch as u16) != Ok((ch - 32) as u16) {
            return EIO;
        }
    }
    0
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_fold_name(
    table: *const u8,
    name: *const u8,
    len: usize,
    out: *mut u16,
) -> i32 {
    if table.is_null() || name.is_null() || out.is_null() || len > 255 {
        return EINVAL;
    }
    // SAFETY: C supplies an immutable mounted table/name and an exclusive
    // stack buffer of 255 UTF-16 code units; no pointer escapes.
    let table = unsafe { slice::from_raw_parts(table, UPCASE_BYTES) };
    let name = unsafe { slice::from_raw_parts(name, len) };
    let out = unsafe { slice::from_raw_parts_mut(out, 255) };
    match folded_name(table, name, out) {
        Ok(n) => n as i32,
        Err(e) => e,
    }
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_name_equal(
    table: *const u8,
    a: *const u8,
    alen: usize,
    b: *const u8,
    blen: usize,
) -> i32 {
    if table.is_null() || a.is_null() || b.is_null() || alen > 255 || blen > 255 {
        return EINVAL;
    }
    // SAFETY: immutable mounted table and valid dentry byte slices.
    let table = unsafe { slice::from_raw_parts(table, UPCASE_BYTES) };
    let a = unsafe { slice::from_raw_parts(a, alen) };
    let b = unsafe { slice::from_raw_parts(b, blen) };
    match names_equal(table, a, b) {
        Ok(equal) => equal as i32,
        Err(e) => e,
    }
}

// FFI boundary: C allocates an aligned state of the returned size and separate
// 4096-byte scratch/output buffers. Calls are synchronous. Once initialized,
// the state is immutable; every concurrent call receives fresh scratch.
// statfs counts exactly the valid bits of the two authoritative on-disk
// bitmaps. Files means initialized MFT slots (including system records), not
// an estimate of potential future records. Bounded scratch and scan size.
const STAT_BITMAP_WINDOW: usize = 64 * 1024;
const STAT_BITMAP_MAX: u64 = 128 * 1024 * 1024;
#[repr(C)]
#[derive(Clone, Copy)]
pub struct FsStats {
    cluster_size: u64,
    clusters: u64,
    free_clusters: u64,
    records: u64,
    free_records: u64,
    serial: u64,
}
const _: () = assert!(size_of::<FsStats>() == 48);
fn used_bitmap_bits(data: &[u8], bits: u64) -> Res<u64> {
    let whole = usize::try_from(bits / 8).map_err(|_| OVERFLOW)?;
    let mut used = 0u64;
    for &b in data.get(..whole).ok_or(EIO)? {
        used = used.checked_add(b.count_ones() as u64).ok_or(OVERFLOW)?;
    }
    let tail = (bits % 8) as u32;
    if tail != 0 {
        // Tail is strictly 1..7; do not count bitmap padding bits.
        let mask = 1u8
            .checked_shl(tail)
            .ok_or(EIO)?
            .checked_sub(1)
            .ok_or(EIO)?;
        let b = *data.get(whole).ok_or(EIO)? & mask;
        used = used.checked_add(b.count_ones() as u64).ok_or(OVERFLOW)?;
    }
    Ok(used)
}
fn free_bitmap_bits(
    v: &Volume,
    ctx: *mut c_void,
    a: Attr<'_>,
    bits: u64,
    scratch: &mut [u8],
    bulk: bool,
) -> Res<u64> {
    if a.named || a.flags != 0 || bits == 0 || scratch.len() != STAT_BITMAP_WINDOW {
        return Err(EOPNOTSUPP);
    }
    let required = bits.checked_add(7).ok_or(OVERFLOW)? / 8;
    if required > STAT_BITMAP_MAX {
        return Err(EOPNOTSUPP);
    }
    if a.resident {
        let value = a.value()?;
        return bits.checked_sub(used_bitmap_bits(value, bits)?).ok_or(EIO);
    }
    let (runs, size, initialized) = a.nonresident(v.geometry, false)?;
    if size > STAT_BITMAP_MAX {
        return Err(EOPNOTSUPP);
    }
    if initialized < required || size < required || runs.covered != u64_at(a.raw, 40)? {
        return Err(EIO);
    }
    let all = runs.all()?;
    for (i, r) in all.iter().enumerate() {
        for previous in all.get(..i).ok_or(EIO)? {
            if overlap(*r, *previous)? {
                return Err(EIO);
            }
        }
    }
    let mut at = 0u64;
    let mut used = 0u64;
    while at < required {
        let n = required
            .checked_sub(at)
            .ok_or(EIO)?
            .min(scratch.len() as u64) as usize;
        let data = scratch.get_mut(..n).ok_or(EIO)?;
        runs.read_mode(ctx, v.geometry, at, data, bulk)?;
        let bit_at = at.checked_mul(8).ok_or(OVERFLOW)?;
        let this_bits = bits
            .checked_sub(bit_at)
            .ok_or(EIO)?
            .min((n as u64).checked_mul(8).ok_or(OVERFLOW)?);
        used = used
            .checked_add(used_bitmap_bits(data, this_bits)?)
            .ok_or(OVERFLOW)?;
        at = at.checked_add(n as u64).ok_or(OVERFLOW)?;
    }
    bits.checked_sub(used).ok_or(EIO)
}
fn fs_stats(
    v: &Volume,
    ctx: *mut c_void,
    record: &mut [u8],
    bitmap: &mut [u8],
    bulk: bool,
) -> Res<FsStats> {
    // $MFT extension layouts are readable, but the bitmap may be listed too;
    // never report a partial or guessed free-record count in that case.
    if v.mft_listed {
        return Err(EOPNOTSUPP);
    }
    let clusters = v
        .geometry
        .volume_bytes
        .checked_div(v.geometry.cluster)
        .ok_or(EIO)?;
    let volume_bitmap = v.record(ctx, 6, record)?;
    let a = data_attr(volume_bitmap)?.ok_or(EIO)?;
    let free_clusters = free_bitmap_bits(v, ctx, a, clusters, bitmap, bulk)?;
    let mft = v.record(ctx, 0, record)?;
    if attr_list(mft)?.is_some() {
        return Err(EOPNOTSUPP);
    }
    let mut selected = None;
    visit(mft, |a| {
        if a.kind == BITMAP && !a.named {
            if selected.is_some() {
                return Err(EIO);
            }
            selected = Some(a);
        }
        Ok(())
    })?;
    let free_records = free_bitmap_bits(v, ctx, selected.ok_or(EIO)?, v.records, bitmap, bulk)?;
    Ok(FsStats {
        cluster_size: v.geometry.cluster,
        clusters,
        free_clusters,
        records: v.records,
        free_records,
        serial: v.geometry.serial,
    })
}
#[no_mangle]
pub extern "C" fn rntfs_statfs_workspace_size() -> usize {
    STAT_BITMAP_WINDOW
}
#[no_mangle]
pub unsafe extern "C" fn rntfs_statfs_values(
    ctx: *mut c_void,
    state: *const c_void,
    record: *mut u8,
    record_len: usize,
    bitmap: *mut u8,
    bitmap_len: usize,
    bulk: i32,
    out: *mut FsStats,
) -> i32 {
    if ctx.is_null()
        || record.is_null()
        || bitmap.is_null()
        || out.is_null()
        || record_len != MAX_RECORD
        || bitmap_len != STAT_BITMAP_WINDOW
        || !matches!(bulk, 0 | 1)
    {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    // C owns separately allocated scratch; bitmap reads are synchronous.
    let record = unsafe { slice::from_raw_parts_mut(record, record_len) };
    let bitmap = unsafe { slice::from_raw_parts_mut(bitmap, bitmap_len) };
    match fs_stats(v, ctx, record, bitmap, bulk != 0) {
        Ok(stats) => {
            unsafe { out.write(stats) };
            0
        }
        Err(e) => e,
    }
}

#[no_mangle]
pub extern "C" fn rntfs_state_size() -> usize {
    size_of::<Volume>()
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_open(
    ctx: *mut c_void,
    state: *mut c_void,
    disk_size: u64,
    buf: *mut u8,
    len: usize,
) -> i32 {
    if state.is_null() || buf.is_null() || ctx.is_null() || len != MAX_RECORD {
        return EINVAL;
    }
    // SAFETY: the C glue owns these allocations; scratch is distinct from state.
    let scratch = unsafe { slice::from_raw_parts_mut(buf, len) };
    match Volume::open(ctx, disk_size, scratch) {
        Ok(v) => {
            unsafe { state.cast::<Volume>().write(v) };
            0
        }
        Err(e) => e,
    }
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_open_recovery(
    ctx: *mut c_void,
    state: *mut c_void,
    disk_size: u64,
    buf: *mut u8,
    len: usize,
) -> i32 {
    if ctx.is_null() || state.is_null() || buf.is_null() || len != MAX_RECORD {
        return EINVAL;
    }
    let scratch = unsafe { slice::from_raw_parts_mut(buf, len) };
    match Volume::open_mode(ctx, disk_size, scratch, true) {
        Ok(v) => {
            unsafe { state.cast::<Volume>().write(v) };
            0
        }
        Err(e) => e,
    }
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_requires_ro(state: *const c_void) -> i32 {
    unsafe { state.cast::<Volume>().as_ref() }.map_or(1, |v| v.requires_ro() as i32)
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_record_count(state: *const c_void) -> u64 {
    // SAFETY: state is initialized, still live, and immutable after mount.
    unsafe { state.cast::<Volume>().as_ref() }.map_or(0, |v| v.records)
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_info(
    ctx: *mut c_void,
    state: *const c_void,
    num: u64,
    buf: *mut u8,
    len: usize,
    out: *mut FileInfo,
) -> i32 {
    if buf.is_null() || out.is_null() || ctx.is_null() || len != MAX_RECORD {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let scratch = unsafe { slice::from_raw_parts_mut(buf, len) };
    match v.record(ctx, num, scratch).and_then(|record| {
        if num == 5 && v.root_listed {
            if u16_at(record, 22)? & 2 == 0 || attr_list(record)?.is_none() {
                return Err(EIO);
            }
            let times = standard_times(record)?;
            return Ok(FileInfo {
                size: 0,
                sequence: u16_at(record, 16)?,
                directory: 1,
                reserved: [0, times.valid, 0],
                nlink: 2,
                times: times.ticks,
            });
        }
        info(record)
    }) {
        Ok(value) => {
            unsafe { out.write(value) };
            0
        }
        Err(e) => e,
    }
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_readlink(
    ctx: *mut c_void,
    state: *const c_void,
    num: u64,
    seq: u16,
    scratch: *mut u8,
    out: *mut u8,
) -> i32 {
    if ctx.is_null() || scratch.is_null() || out.is_null() {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let scratch = unsafe { slice::from_raw_parts_mut(scratch, MAX_RECORD) };
    let out = unsafe { slice::from_raw_parts_mut(out, MAX_RECORD) };
    match v.record(ctx, num, scratch).and_then(|record| {
        if u16_at(record, 16)? != seq {
            return Err(EIO);
        }
        reparse_target(record, out)?.ok_or(EIO)
    }) {
        Ok(n) => n as i32,
        Err(e) => e,
    }
}

#[no_mangle]
pub unsafe extern "C" fn rntfs_file_read(
    ctx: *mut c_void,
    state: *const c_void,
    num: u64,
    seq: u16,
    offset: u64,
    buf: *mut u8,
    count: usize,
    scratch: *mut u8,
    scratch_len: usize,
) -> i32 {
    if buf.is_null()
        || scratch.is_null()
        || ctx.is_null()
        || count > 4096
        || scratch_len != MAX_RECORD
    {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    // SAFETY: separate C-owned buffers sized by the validated lengths.
    let output = unsafe { slice::from_raw_parts_mut(buf, count) };
    let temp = unsafe { slice::from_raw_parts_mut(scratch, scratch_len) };
    match read_file(v, ctx, num, seq, offset, output, temp) {
        Ok(n) => n as i32,
        Err(e) => e,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{fs, vec, vec::Vec};

    // Test-only backing store is a private Vec of a disposable image.
    #[no_mangle]
    unsafe extern "C" fn rntfs_read_disk(
        ctx: *mut c_void,
        offset: u64,
        buf: *mut u8,
        len: usize,
    ) -> i32 {
        if ctx.is_null() || buf.is_null() {
            return EINVAL;
        }
        let image = unsafe { &*ctx.cast::<Vec<u8>>() };
        let Ok(start) = usize::try_from(offset) else {
            return EIO;
        };
        let Ok(source) = bytes(image, start, len) else {
            return EIO;
        };
        unsafe { slice::from_raw_parts_mut(buf, len) }.copy_from_slice(source);
        0
    }

    #[no_mangle]
    unsafe extern "C" fn rntfs_read_disk_window(
        ctx: *mut c_void,
        off: u64,
        out: *mut u8,
        len: usize,
        window: usize,
    ) -> i32 {
        assert!(window >= len && window <= 32 * 1024);
        unsafe { rntfs_read_disk(ctx, off, out, len) }
    }

    #[no_mangle]
    unsafe extern "C" fn rntfs_read_disk_bulk(
        ctx: *mut c_void,
        off: u64,
        buf: *mut u8,
        len: usize,
    ) -> i32 {
        unsafe { rntfs_read_disk(ctx, off, buf, len) }
    }

    #[no_mangle]
    extern "C" fn rntfs_readahead_disk(_ctx: *mut c_void, _off: u64, _len: usize) {}

    #[no_mangle]
    extern "C" fn rntfs_emit_index(
        _ctx: *mut c_void,
        _record: u64,
        _name: *const u8,
        _len: usize,
        _directory: u8,
    ) -> i32 {
        1
    }

    #[test]
    fn relative_reparse_checked_paths_and_fuzz() {
        fn point(path: &str) -> Vec<u8> {
            let utf: Vec<u8> = path.encode_utf16().flat_map(u16::to_le_bytes).collect();
            let n = utf.len() as u16;
            let mut value = vec![0u8; 20];
            value[0..4].copy_from_slice(&0xa000000cu32.to_le_bytes());
            value[4..6].copy_from_slice(&(12 + n * 2).to_le_bytes());
            value[10..12].copy_from_slice(&n.to_le_bytes());
            value[12..14].copy_from_slice(&n.to_le_bytes());
            value[14..16].copy_from_slice(&n.to_le_bytes());
            value[16] = 1;
            value.extend_from_slice(&utf);
            value.extend_from_slice(&utf);
            value
        }
        let mut out = [0; MAX_RECORD];
        let value = point("foo\\Привет.txt");
        let n = relative_link(&value, &mut out).unwrap();
        assert_eq!(&out[..n], "foo/Привет.txt".as_bytes());
        for path in [
            "",
            "/etc/passwd",
            "C:\\path",
            "foo/../x",
            "./x",
            "foo//x",
            "foo\\",
            "foo\0x",
            "foo?x",
        ] {
            assert!(relative_link(&point(path), &mut out).is_err());
        }
        for cut in 0..value.len() {
            assert!(relative_link(&value[..cut], &mut out).is_err());
        }
        assert!(relative_link(&value, &mut out[..2]).is_err());
        let mut state = 0x1337u32;
        for _ in 0..4096 {
            let mut bad = value.clone();
            state = state.wrapping_mul(1664525).wrapping_add(1013904223);
            let at = (state as usize) % bad.len();
            bad[at] ^= (state >> 16) as u8;
            if let Ok(n) = relative_link(&bad, &mut out) {
                let target = std::str::from_utf8(&out[..n]).unwrap();
                assert!(!target.contains(':') && !target.contains('\\'));
                assert!(target
                    .split('/')
                    .all(|c| !c.is_empty() && c != "." && c != ".."));
            }
        }
    }

    #[test]
    fn bounded_map_growth_and_binary_range_selection() {
        let mut size = rntfs_file_state_size();
        for capacity in RUN_CAPACITIES {
            assert_eq!(capacity_for_bytes(size), Ok(capacity));
            assert_eq!(capacity_for_bytes(size - 1), Err(EINVAL));
            size = rntfs_file_state_grow(size);
        }
        assert_eq!(size, 0);
        assert_eq!(rntfs_file_state_grow(usize::MAX), 0);
        let mut g = geometry();
        g.volume_bytes = 8192 * g.cluster;
        let mut encoded = vec![];
        for _ in 0..4096 {
            encoded.extend_from_slice(&[0x11, 1, 1]);
        }
        encoded.push(0);
        let mut small_buf = vec![EMPTY_RUN; 256];
        let mut small = RunStorage::empty(&mut small_buf[..]);
        assert_eq!(
            small.append_encoded(&encoded, g, true, true, E2BIG),
            Err(E2BIG)
        );
        assert_eq!(small.count, 256);
        let mut large_buf = vec![EMPTY_RUN; 4096];
        let mut large = RunStorage::empty(&mut large_buf[..]);
        assert_eq!(large.append_encoded(&encoded, g, true, true, E2BIG), Ok(()));
        assert_eq!(large.count, 4096);
        assert_eq!(large.covered, 4096 * g.cluster);
        for i in [0, 1, 255, 256, 1023, 2048, 4095] {
            for off in [i * g.cluster, i * g.cluster + g.cluster - 1] {
                assert_eq!(
                    large.from_offset(off).unwrap().first().unwrap().logical,
                    i * g.cluster
                );
            }
        }
        assert!(large.from_offset(large.covered).unwrap().is_empty());
        let mut same = vec![EMPTY_RUN; 4096];
        let mut bad = RunStorage::empty(&mut same[..]);
        assert_eq!(
            bad.append_encoded(&[0x11, 1, 1, 0x11, 1, 0, 0], g, true, true, E2BIG),
            Err(EIO)
        );
    }

    #[test]
    fn cache_in_place_abi_validates_length_and_alignment() {
        let mut image = fs::read("images/good.img").unwrap();
        let ctx = (&mut image as *mut Vec<u8>).cast();
        let mut scratch = [0u8; MAX_RECORD];
        let mut resident = [0u8; MAX_RECORD];
        let v = Volume::open(ctx, image.len() as u64, &mut scratch).unwrap();
        let table = table_for(&v, ctx, &mut scratch);
        let (num, info) = lookup_test(&v, ctx, 5, &table, "large.bin");
        let state = (&v as *const Volume).cast();
        let len = rntfs_file_state_size();
        let mut allocation = vec![0u64; len / 8];
        let p = allocation.as_mut_ptr().cast::<c_void>();
        assert_eq!(
            unsafe {
                rntfs_cache_file(
                    ctx,
                    state,
                    num,
                    info.sequence,
                    scratch.as_mut_ptr(),
                    p,
                    len - 1,
                    resident.as_mut_ptr(),
                )
            },
            EINVAL
        );
        assert_eq!(
            unsafe {
                rntfs_cache_file(
                    ctx,
                    state,
                    num,
                    info.sequence,
                    scratch.as_mut_ptr(),
                    p.cast::<u8>().add(1).cast(),
                    len,
                    resident.as_mut_ptr(),
                )
            },
            EINVAL
        );
        assert_eq!(
            unsafe {
                rntfs_cache_file(
                    ctx,
                    state,
                    num,
                    info.sequence,
                    scratch.as_mut_ptr(),
                    p,
                    len,
                    resident.as_mut_ptr(),
                )
            },
            0
        );
        let view = unsafe { cached_mapping(p) }.unwrap();
        assert_eq!(view.size, info.size);
        assert_eq!(view.runs.count, 1);
        let mut out = [0u8; 113];
        assert_eq!(view.read(&v, ctx, 12345, &mut out, None), Ok(out.len()));
        for (i, b) in out.iter().enumerate() {
            let j = i + 12345;
            assert_eq!(*b, ((j * 37 + (j >> 9) + 13) % 251) as u8);
        }
        assert!(unsafe { cached_mapping(p.cast::<u8>().add(1).cast()) }.is_err());
    }

    #[test]
    fn stream_names_exact_and_bounded() {
        let mut out = [0; STREAM_NAME_BYTES];
        let n = unhex_name(b"4d657461", &mut out).unwrap();
        assert_eq!(&out[..n], b"Meta");
        for bad in [b"".as_slice(), b"4", b"4D", b"gg", b"00", b"ff", b"c080"] {
            assert_eq!(unhex_name(bad, &mut out), Err(EINVAL));
        }
        let raw: Vec<u8> = "Привет.标签"
            .encode_utf16()
            .flat_map(u16::to_le_bytes)
            .collect();
        let n = stream_utf8(&raw, &mut out).unwrap().unwrap();
        assert_eq!(&out[..n], "Привет.标签".as_bytes());
        assert_eq!(stream_utf8(&[0x00, 0xd8], &mut out), Err(EIO));
        assert_eq!(stream_utf8(&[0, 0], &mut out), Err(EIO));
        assert_eq!(stream_utf8(&[1], &mut out), Err(EIO));
        let long: Vec<u8> = "x"
            .repeat(STREAM_NAME_BYTES + 1)
            .encode_utf16()
            .flat_map(u16::to_le_bytes)
            .collect();
        assert_eq!(stream_utf8(&long, &mut out), Ok(None));
        let mut state = 0x9e3779b9u32;
        let mut raw = [0u8; 256];
        for i in 0..4096 {
            for b in raw.iter_mut() {
                state ^= state << 13;
                state ^= state >> 17;
                state ^= state << 5;
                *b = state as u8;
            }
            if let Ok(Some(n)) = stream_utf8(&raw[..(i % 128) * 2], &mut out) {
                let txt = std::str::from_utf8(&out[..n]).unwrap();
                assert!(!txt.contains('\0'));
                let original: Vec<u8> = txt.encode_utf16().flat_map(u16::to_le_bytes).collect();
                assert_eq!(original, &raw[..(i % 128) * 2]);
            }
        }
    }

    #[test]
    fn statfs_counts_only_valid_bitmap_bits() {
        assert_eq!(used_bitmap_bits(&[], 0), Ok(0));
        assert_eq!(used_bitmap_bits(&[0xff], 1), Ok(1));
        assert_eq!(used_bitmap_bits(&[0x01, 0xff], 9), Ok(2));
        assert_eq!(used_bitmap_bits(&[0x01, 0x01], 9), Ok(2));
        assert_eq!(used_bitmap_bits(&[0x01, 0xfe], 9), Ok(1));
        assert_eq!(used_bitmap_bits(&[0xff], 9), Err(EIO));
        assert_eq!(used_bitmap_bits(&[0x55, 0xaa], 16), Ok(8));
        assert_eq!(used_bitmap_bits(&[0xff], u64::MAX), Err(EIO));
    }

    #[test]
    fn standard_information_time_mask_and_duplicate_refusal() {
        let mut raw = [0u8; 72];
        raw[16..20].copy_from_slice(&48u32.to_le_bytes());
        raw[20..22].copy_from_slice(&24u16.to_le_bytes());
        for (i,tick) in [0u64, 116444736000000000, i64::MAX as u64, 1u64<<63].into_iter().enumerate() {
            raw[24+8*i..32+8*i].copy_from_slice(&tick.to_le_bytes());
        }
        let a=Attr{kind:0x10,raw:&raw,resident:true,named:false,flags:0};
        let mut times=StandardTimes::default();
        times.observe(a).unwrap();
        assert_eq!(times.valid,0b0111);
        assert_eq!(times.ticks,[0,116444736000000000,i64::MAX as u64,0]);
        times.observe(a).unwrap();
        assert_eq!(times.valid,0);assert_eq!(times.ticks,[0;4]);
        let mut no=StandardTimes::default();no.observe(Attr{named:true,..a}).unwrap();assert_eq!(no.valid,0);
        let mut short=raw;short[16..20].copy_from_slice(&32u32.to_le_bytes());
        let mut no=StandardTimes::default();no.observe(Attr{raw:&short,..a}).unwrap();assert_eq!(no.valid,0);
    }

    #[test]
    fn dos_aliases_are_not_real_hardlinks() {
        fn filename(ns:u8)->[u8;96] {
            let mut raw=[0;96];
            raw[16..20].copy_from_slice(&68u32.to_le_bytes());
            raw[20..22].copy_from_slice(&24u16.to_le_bytes());
            raw[24..32].copy_from_slice(&(5u64|(1u64<<48)).to_le_bytes());
            raw[88]=1;raw[89]=ns;raw[90]=b'x';raw
        }
        let mut links=FileLinks::default();
        for ns in [0,1,2,3] {
            let raw=filename(ns);
            links.observe(Attr{kind:FILE_NAME,raw:&raw,resident:true,named:false,flags:0}).unwrap();
        }
        assert_eq!(links.finish(4),Ok(3));assert_eq!(links.finish(3),Err(EIO));
        let mut only_dos=FileLinks::default();let raw=filename(2);
        only_dos.observe(Attr{kind:FILE_NAME,raw:&raw,resident:true,named:false,flags:0}).unwrap();
        assert_eq!(only_dos.finish(1),Err(EIO));
        let raw=filename(4);assert!(links.observe(Attr{kind:FILE_NAME,raw:&raw,resident:true,named:false,flags:0}).is_err());
    }

    #[test]
    #[ignore = "requires native DOS alias fixture generated by scripts/dos-lookup-test.py"]
    fn native_dos_alias_cache_fixture() {
        let path=std::env::var("RNTFS_DOS_TEST_IMAGE").unwrap();
        let mut image=fs::read(path).unwrap();let ctx=(&mut image as *mut Vec<u8>).cast();
        let mut dir=[0u8;MAX_RECORD];let mut file=[0u8;MAX_RECORD];let mut work=vec![0;INDEX_WORK];
        let v=Volume::open(ctx,image.len() as u64,&mut dir).unwrap();let table=table_for(&v,ctx,&mut dir);
        let (wide,meta)=lookup_test(&v,ctx,5,&table,"WIDE~1");
        let mut bitmap=[0u8;INDEX_VISITED];let (cap,namecap)=dir_cache_capacity(&v,ctx,wide,meta.sequence,&mut dir,&mut bitmap).unwrap();
        let mut cache=vec![EMPTY_CACHED_ENTRY;cap];let mut names=vec![0;namecap];
        let n=collect_dir_cache(&v,ctx,wide,meta.sequence,&table,&mut dir,&mut work,&mut cache,&mut names).unwrap();cache.truncate(n);
        assert_eq!(n,183);assert_eq!(cache.iter().filter(|e|e.namespace==2).count(),3);
        let mut visible=0u16;
        for e in &cache {assert_eq!(e.visible_rank,visible);if e.namespace!=2 {visible+=1;}}
        assert_eq!(visible,180);
        for skip in 0..180u16 {
            let start=cache.partition_point(|e|e.visible_rank<skip);
            let next=cache[start..].iter().find(|e|e.namespace!=2).unwrap();
            assert_eq!(next.utf8(&names).unwrap(),format!("entry-{skip:03}-long-name.txt").as_bytes());
        }
        for i in [0,90,179] {
            let alias=format!("e{i:03}~1.txt");let (num,a)=cached_dir_lookup(&v,ctx,wide,meta.sequence,&table,alias.as_bytes(),&cache,&names,&mut file).unwrap().unwrap();
            let (n,b)=lookup_test(&v,ctx,wide,&table,&format!("entry-{i:03}-long-name.txt"));assert_eq!(num,n);assert_eq!(a.nlink,1);assert_eq!(b.nlink,1);
        }
        let alias=b"E090~1.TXT";
        let i=cache.iter().position(|e|e.utf8(&names).unwrap()==alias).unwrap();
        let mut corrupt=cache.clone();corrupt[i].namespace=1;
        assert!(cached_dir_lookup(&v,ctx,wide,meta.sequence,&table,alias,&corrupt,&names,&mut file).is_err());
        let mut duplicate=cache.clone();duplicate.insert(i,cache[i]);
        assert_eq!(cached_dir_lookup(&v,ctx,wide,meta.sequence,&table,alias,&duplicate,&names,&mut file).err(),Some(EOPNOTSUPP));
        assert!(cached_dir_lookup(&v,ctx,wide,meta.sequence,&table,b"absent~1.txt",&cache,&names,&mut file).unwrap().is_none());
        let path=std::env::var("RNTFS_DOS_LISTED_IMAGE").unwrap();
        let mut image=fs::read(path).unwrap();let ctx=(&mut image as *mut Vec<u8>).cast();
        let v=Volume::open(ctx,image.len() as u64,&mut dir).unwrap();let table=table_for(&v,ctx,&mut dir);let (wide,meta)=lookup_test(&v,ctx,5,&table,"wide");
        assert_eq!(dir_cache_capacity(&v,ctx,wide,meta.sequence,&mut dir,&mut bitmap).err(),Some(EOPNOTSUPP));
        let (alias,a)=lookup_test(&v,ctx,wide,&table,"E179~1.TXT");let (long,b)=lookup_test(&v,ctx,wide,&table,"entry-179-long-name.txt");assert_eq!(alias,long);assert_eq!(a.nlink,1);assert_eq!(b.nlink,1);
    }

    #[test]
    fn index_workspace_graduation_is_bounded() {
        let mut size=INDEX_WORK;
        for block in [4096usize,8192,16384,32768,65536] {
            assert_eq!(size,INDEX_DEPTH*block+INDEX_FIXED_WORK+MAX_RECORD);
            assert!(valid_index_work(size));
            size=rntfs_index_next_workspace_size(size);
        }
        assert_eq!(size,0);
        for bad in [0,INDEX_WORK-1,INDEX_WORK+1,INDEX_WORK_BOUND+1,usize::MAX] {
            assert!(!valid_index_work(bad));assert_eq!(rntfs_index_next_workspace_size(bad),0);
        }
    }
    #[test]
    #[ignore = "requires native wider-index fixture generated by scripts/index-geometry-test.py"]
    fn native_wide_index_retry_is_pre_emission() {
        let mut image=fs::read(std::env::var("RNTFS_WIDE_INDEX_TEST_IMAGE").unwrap()).unwrap();let ctx=(&mut image as *mut Vec<u8>).cast();
        let mut dir=[0u8;MAX_RECORD];let mut file=[0u8;MAX_RECORD];let v=Volume::open(ctx,image.len() as u64,&mut dir).unwrap();let table=table_for(&v,ctx,&mut dir);
        let (wide,meta)=lookup_test(&v,ctx,5,&table,"wide");
        let mut size=INDEX_WORK;
        while size<INDEX_WORK_BOUND {
            let mut work=vec![0;size];let mut calls=0usize;
            assert_eq!(walk_index(&v,ctx,wide,meta.sequence,&mut dir,&mut work,|_,_,_|{calls+=1;Ok(true)}),Err(ENOBUFS));assert_eq!(calls,0);
            assert_eq!(index_lookup(&v,ctx,wide,meta.sequence,&table,b"entry-090-long-name.txt",&mut dir,&mut file,&mut work).err(),Some(ENOBUFS));
            size=rntfs_index_next_workspace_size(size);
        }
        let mut work=vec![0;INDEX_WORK_BOUND];let mut calls=0usize;
        walk_index(&v,ctx,wide,meta.sequence,&mut dir,&mut work,|_,_,_|{calls+=1;Ok(true)}).unwrap();assert_eq!(calls,180);
        let mut bitmap=[0u8;INDEX_VISITED];let(cap,names)=dir_cache_capacity(&v,ctx,wide,meta.sequence,&mut dir,&mut bitmap).unwrap();let mut cache=vec![EMPTY_CACHED_ENTRY;cap];let mut arena=vec![0;names];
        let mut small=vec![0;INDEX_WORK];assert_eq!(collect_dir_cache(&v,ctx,wide,meta.sequence,&table,&mut dir,&mut small,&mut cache,&mut arena),Err(ENOBUFS));assert!(cache.iter().all(|e|e.reference==0));
        let n=collect_dir_cache(&v,ctx,wide,meta.sequence,&table,&mut dir,&mut work,&mut cache,&mut arena).unwrap();assert_eq!(n,180);
        assert!(cached_dir_lookup(&v,ctx,wide,meta.sequence,&table,b"ENTRY-090-LONG-NAME.TXT",&cache[..n],&arena,&mut file).unwrap().is_some());
        let mut image=fs::read(std::env::var("RNTFS_WIDE_INDEX_LISTED_IMAGE").unwrap()).unwrap();let ctx=(&mut image as *mut Vec<u8>).cast();let v=Volume::open(ctx,image.len() as u64,&mut dir).unwrap();let table=table_for(&v,ctx,&mut dir);let (wide,meta)=lookup_test(&v,ctx,5,&table,"wide");
        assert_eq!(dir_cache_capacity(&v,ctx,wide,meta.sequence,&mut dir,&mut bitmap).err(),Some(EOPNOTSUPP));
        let size=rntfs_index_next_workspace_size(rntfs_index_next_workspace_size(INDEX_WORK));let mut work=vec![0;size];let(_,info)=index_lookup(&v,ctx,wide,meta.sequence,&table,b"entry-179-long-name.txt",&mut dir,&mut file,&mut work).unwrap().unwrap();assert_eq!(info.size,29);
    }

    #[test]
    fn mft_read_and_write_record_bounds_are_independent() {
        let mut v=Volume { geometry:geometry(),mft:Runs::empty([EMPTY_RUN;MAX_RUNS]),records:MAX_RECORDS,mft_listed:false,root_listed:false,large_boot_index:false };
        assert!(!v.requires_ro());
        v.records=MAX_RECORDS+1;assert!(v.requires_ro());
        v.records=MAX_RO_RECORDS;assert!(v.requires_ro());assert_eq!(MAX_RO_RECORDS/8,STAT_BITMAP_MAX);
        assert!(MAX_RO_RECORDS < REF_MASK);
    }

    fn geometry() -> Geometry {
        Geometry {
            volume_bytes: 4096 * 1000,
            sector: 512,
            cluster: 4096,
            record_size: 1024,
            mft_offset: 4096,
            serial: 1,
        }
    }
    fn boot() -> [u8; 512] {
        let mut b = [0; 512];
        b[3..11].copy_from_slice(b"NTFS    ");
        b[11..13].copy_from_slice(&512u16.to_le_bytes());
        b[13] = 8;
        b[40..48].copy_from_slice(&8192u64.to_le_bytes());
        b[48..56].copy_from_slice(&4u64.to_le_bytes());
        b[64] = (-10i8) as u8;
        b[510..].copy_from_slice(&[0x55, 0xaa]);
        b
    }
    #[test]
    fn geometry_bounds_and_malformed_sectors() {
        let b = boot();
        let g = Geometry::parse(&b, 8192 * 512).unwrap();
        assert_eq!(g.serial, 0);
        assert_eq!(
            (g.cluster, g.record_size, g.mft_offset),
            (4096, 1024, 16384)
        );
        assert!(Geometry::parse(&b, 8192 * 512 - 1).is_err());
        for len in 0..512 {
            assert!(Geometry::parse(&b[..len], 8192 * 512).is_err());
        }
        for spc in [0, 3, 7, 129, 255] {
            let mut bad = b;
            bad[13] = spc;
            assert!(Geometry::parse(&bad, 8192 * 512).is_err());
        }
        for code in [0, 1, (-128i8) as u8, (-63i8) as u8, (-8i8) as u8] {
            let mut bad = b;
            bad[64] = code;
            if code == 1 {
                continue;
            }
            assert!(Geometry::parse(&bad, 8192 * 512).is_err());
        }
        let mut bad = b;
        bad[40..48].fill(0xff);
        assert!(Geometry::parse(&bad, u64::MAX).is_err());
        let mut bad = b;
        bad[48..56].fill(0xff);
        assert!(Geometry::parse(&bad, u64::MAX).is_err());
    }
    #[test]
    fn signed_fragmented_and_sparse_runs() {
        let g = geometry();
        // LCN 10, LCN 8, sparse, then relative LCN 11 (sparse retains previous LCN).
        let runs = Runs::decode(
            &[0x11, 2, 10, 0x11, 1, 0xfe, 0x01, 3, 0x11, 1, 3, 0],
            g,
            true,
        )
        .unwrap();
        assert_eq!(runs.count, 4);
        assert_eq!(runs.covered, 7 * 4096);
        assert_eq!(runs.values[0].disk, 10 * 4096);
        assert_eq!(runs.values[1].disk, 8 * 4096);
        assert_eq!(runs.values[2].disk, SPARSE);
        assert_eq!(runs.values[3].disk, 11 * 4096);
        assert!(Runs::decode(&[0x01, 2, 0], g, false).is_err());
        // Negative LCN, invalid nibble lengths, zero run, past device,
        // truncated offset, unterminated runlist.
        for bad in [
            &[0x11, 1, 0xff, 0][..],
            &[0x10, 1, 0][..],
            &[0x19, 1, 0][..],
            &[0x11, 0, 1, 0][..],
            &[0x12, 0xff, 0xff, 1, 0][..],
            &[0x11, 1][..],
            &[0x11, 1, 2][..],
        ] {
            assert!(Runs::decode(bad, g, true).is_err());
        }
        let mut too_many = Vec::new();
        for _ in 0..33 {
            too_many.extend([0x11, 1, 1]);
        }
        too_many.push(0);
        assert_eq!(Runs::decode(&too_many, g, true).err(), Some(EOPNOTSUPP));
    }
    fn record_with_usa() -> [u8; 1024] {
        let mut rec = [0u8; 1024];
        rec[..4].copy_from_slice(b"FILE");
        rec[4..6].copy_from_slice(&48u16.to_le_bytes());
        rec[6..8].copy_from_slice(&3u16.to_le_bytes());
        rec[20..22].copy_from_slice(&56u16.to_le_bytes());
        rec[48..54].copy_from_slice(&[0xaa, 0xbb, 0x11, 0x22, 0x33, 0x44]);
        rec[510..512].copy_from_slice(&[0xaa, 0xbb]);
        rec[1022..1024].copy_from_slice(&[0xaa, 0xbb]);
        rec
    }
    #[test]
    fn usa_checks_all_words_before_mutating() {
        let mut r = record_with_usa();
        fixup(&mut r).unwrap();
        assert_eq!(&r[510..512], &[0x11, 0x22]);
        assert_eq!(&r[1022..], &[0x33, 0x44]);
        let mut bad = record_with_usa();
        bad[1022] ^= 1;
        let snapshot = bad;
        assert!(fixup(&mut bad).is_err());
        assert_eq!(bad, snapshot);
        let mut bad = record_with_usa();
        bad[4..6].copy_from_slice(&509u16.to_le_bytes());
        assert!(fixup(&mut bad).is_err());
    }
    #[test]
    fn unicode_names_and_bounds() {
        let input: Vec<u8> = "Привет🌍"
            .encode_utf16()
            .flat_map(u16::to_le_bytes)
            .collect();
        let mut out = [0u8; 255];
        let n = utf16_name(&input, &mut out).unwrap();
        assert_eq!(&out[..n], "Привет🌍".as_bytes());
        for bad in [
            &[][..],
            &[0, 0][..],
            &[0, 0xd8][..],
            &[b'/', 0][..],
            &[b'.', 0][..],
            &[1][..],
        ] {
            assert!(utf16_name(bad, &mut out).is_err());
        }
        let huge: Vec<u8> = "文"
            .repeat(100)
            .encode_utf16()
            .flat_map(u16::to_le_bytes)
            .collect();
        assert_eq!(utf16_name(&huge, &mut out), Err(EOPNOTSUPP));
    }
    #[test]
    fn deterministic_malformed_metadata_never_panics() {
        let mut random = 0x9e3779b97f4a7c15u64;
        let mut b = [0u8; 1024];
        for i in 0..5000 {
            for byte in &mut b {
                random ^= random << 13;
                random ^= random >> 7;
                random ^= random << 17;
                *byte = random as u8;
            }
            let n = i % 1025;
            let _ = Geometry::parse(&b[..n], u64::MAX);
            let _ = Runs::decode(&b[..n], geometry(), true);
            let _ = visit(&b[..n], |_| Ok(()));
            let _ = fixup(&mut b[..n]);
            // Try malformed headers that reach deeper checks, not just magic.
            b[..4].copy_from_slice(b"FILE");
            let _ = fixup(&mut b);
        }
    }
    #[test]
    fn real_ntfs_fixture_through_same_parser() {
        let mut image =
            fs::read("images/good.img").expect("generate fixtures with scripts/test-vm.sh");
        let ctx = (&mut image as *mut Vec<u8>).cast();
        let mut scratch = [0u8; MAX_RECORD];
        let volume = Volume::open(ctx, image.len() as u64, &mut scratch).unwrap();
        let root = volume.record(ctx, 5, &mut scratch).unwrap();
        let root_seq = info(root).unwrap().sequence;
        let mut names = Vec::new();
        for n in 16..volume.records {
            let record = match volume.record(ctx, n, &mut scratch) {
                Ok(r) => r,
                Err(ENOENT) => continue,
                Err(e) => panic!("record {n}: {e}"),
            };
            let mut out = DirectoryEntry {
                info: FileInfo {
                    size: 0,
                    sequence: 0,
                    directory: 0,
                    reserved: [0; 3],
                    nlink: 0,
                    times: [0; 4],
                },
                name_len: 0,
                name: [0; 255],
            };
            if dirent(record, 5, root_seq, &mut out).unwrap() {
                let name = std::str::from_utf8(&out.name[..out.name_len as usize])
                    .unwrap()
                    .to_owned();
                let mut payload = vec![0u8; out.info.size as usize];
                let copied = read_file(
                    &volume,
                    ctx,
                    n,
                    out.info.sequence,
                    0,
                    &mut payload,
                    &mut scratch,
                )
                .unwrap();
                assert_eq!(copied, payload.len());
                let expected = match name.as_str() {
                    "hello.txt" => "images/hello.txt",
                    "large.bin" => "images/large.bin",
                    "Привет.txt" => "images/unicode.txt",
                    _ => panic!("unexpected {name}"),
                };
                assert_eq!(payload, fs::read(expected).unwrap());
                names.push(name);
            }
        }
        assert_eq!(names.len(), 3);
        for bad in ["bad-boot", "bad-usa", "bad-run", "bad-dirty"] {
            let mut img = fs::read(format!("images/{bad}.img")).unwrap();
            let ctx = (&mut img as *mut Vec<u8>).cast();
            assert!(
                Volume::open(ctx, img.len() as u64, &mut scratch).is_err(),
                "{bad}"
            );
        }
    }
    fn table_for(v: &Volume, ctx: *mut c_void, scratch: &mut [u8]) -> Vec<u8> {
        let seq = info(v.record(ctx, 10, scratch).unwrap()).unwrap().sequence;
        let mut table = vec![0; UPCASE_BYTES];
        assert_eq!(
            read_file(v, ctx, 10, seq, 0, &mut table, scratch).unwrap(),
            UPCASE_BYTES
        );
        table
    }

    fn lookup_test(
        v: &Volume,
        ctx: *mut c_void,
        parent: u64,
        table: &[u8],
        name: &str,
    ) -> (u64, FileInfo) {
        let mut dir = [0u8; MAX_RECORD];
        let mut file = [0u8; MAX_RECORD];
        let mut work = vec![0; INDEX_WORK];
        let seq = u16_at(v.record(ctx, parent, &mut dir).unwrap(),16).unwrap();
        index_lookup(
            v,
            ctx,
            parent,
            seq,
            table,
            name.as_bytes(),
            &mut dir,
            &mut file,
            &mut work,
        )
        .unwrap_or_else(|e| panic!("lookup {parent}/{name}: {e}"))
        .unwrap_or_else(|| panic!("missing {parent}/{name}"))
    }

    #[test]
    fn actual_i30_tree_nested_unicode_and_live_file_verification() {
        let mut image = fs::read("images/complex.img").unwrap();
        let ctx = (&mut image as *mut Vec<u8>).cast();
        let mut scratch = [0u8; MAX_RECORD];
        let v = Volume::open(ctx, image.len() as u64, &mut scratch).unwrap();
        let table = table_for(&v, ctx, &mut scratch);
        let (docs, dinfo) = lookup_test(&v, ctx, 5, &table, "DOCS");
        assert_eq!(dinfo.directory, 1);
        let (nested, _) = lookup_test(&v, ctx, docs, &table, "子目录");
        let (file, finfo) = lookup_test(&v, ctx, nested, &table, "ДАННЫЕ.TXT");
        let mut resident = [0u8; MAX_RECORD];
        let cached =
            FileMapping::new(&v, ctx, file, finfo.sequence, &mut scratch, &mut resident).unwrap();
        let mut got = [0u8; 64];
        let n = cached.read(&v, ctx, 0, &mut got, Some(&resident)).unwrap();
        assert_eq!(&got[..n], b"Nested Unicode directories\n");
        let _ = lookup_test(&v, ctx, docs, &table, "GRÜßE.TXT");
        let (wide, winfo) = lookup_test(&v, ctx, 5, &table, "wide");
        let mut work = vec![0; INDEX_WORK];
        let mut entries = Vec::new();
        assert!(walk_index(
            &v,
            ctx,
            wide,
            winfo.sequence,
            &mut scratch,
            &mut work,
            |reference, name, dir| {
                assert_eq!(dir & 0x10000000, 0);
                let mut utf8 = [0u8; 255];
                let n = utf16_name(name, &mut utf8)?;
                entries.push((
                    reference & REF_MASK,
                    std::str::from_utf8(&utf8[..n]).unwrap().to_owned(),
                ));
                Ok(true)
            }
        )
        .unwrap());
        assert_eq!(entries.len(), 180);
        for (i, (record, name)) in entries.iter().enumerate() {
            assert_eq!(name, &format!("entry-{i:03}-long-name.txt"));
            assert_eq!(lookup_test(&v, ctx, wide, &table, name).0, *record);
            assert_eq!(
                lookup_test(&v, ctx, wide, &table, &name.to_uppercase()).0,
                *record
            );
        }
        let mut dir = [0u8; MAX_RECORD];
        let mut file = [0u8; MAX_RECORD];
        assert!(index_lookup(
            &v,
            ctx,
            wide,
            winfo.sequence,
            &table,
            b"absent.txt",
            &mut dir,
            &mut file,
            &mut work
        )
        .unwrap()
        .is_none());

        // Corrupt an actual INDX sector trailer. No writes by the parser;
        // the copy in the test's private RAM is deliberately damaged.
        let record = v.record(ctx, wide, &mut scratch).unwrap();
        let mut bitmap_buf = [0u8; INDEX_VISITED];
        let tree = IndexTree::open(record, v.geometry, ctx, &mut bitmap_buf).unwrap();
        let disk = tree.allocation.unwrap().0.values[0].disk as usize;
        image[disk + 510] ^= 0xff;
        assert!(walk_index(
            &v,
            ctx,
            wide,
            winfo.sequence,
            &mut scratch,
            &mut work,
            |_, _, _| Ok(true)
        )
        .is_err());
    }

    #[test]
    fn ascii_fast_paths_keep_exact_volume_upcase_and_mixed_name_equivalence() {
        let mut table = vec![0u8; UPCASE_BYTES];
        for word in 0..=u16::MAX {
            let at = word as usize * 2;
            let mapped = if (b'a' as u16..=b'z' as u16).contains(&word) {
                word - 32
            } else if word == 0x017f {
                b'S' as u16
            }
            // different UTF-8 byte length
            else if word == b'!' as u16 {
                b'?' as u16
            }
            // nonstandard, valid collation
            else {
                word
            };
            table[at..at + 2].copy_from_slice(&mapped.to_le_bytes());
        }
        assert_eq!(
            unsafe { rntfs_validate_upcase(table.as_ptr(), table.len()) },
            0
        );
        let mut ascii = [0u16; 255];
        let mut mixed = [0u16; 255];
        assert_eq!(folded_name(&table, b"s!", &mut ascii).unwrap(), 2);
        assert_eq!(folded_name(&table, "ſ?".as_bytes(), &mut mixed).unwrap(), 2);
        assert_eq!(&ascii[..2], &mixed[..2]);
        assert!(names_equal(&table, b"s!", "ſ?".as_bytes()).unwrap());
        assert!(names_equal(&table, b"s!", b"S?").unwrap());
        assert!(!names_equal(&table, b"s!", b"T?").unwrap());
        assert!(!names_equal(&table, b"s!", b"S").unwrap());
        assert!(names_equal(&table[..2], b"x", b"x").is_err());
        assert!(names_equal(&table, &[0xff], &[0xff]).is_err());
    }

    #[test]
    fn bounded_directory_snapshot_matches_tree_and_revalidates_live_record() {
        let mut image = fs::read("images/complex.img").unwrap();
        let ctx = (&mut image as *mut Vec<u8>).cast();
        let mut dir = [0u8; MAX_RECORD];
        let mut file = [0u8; MAX_RECORD];
        let mut work = vec![0; INDEX_WORK];
        let v = Volume::open(ctx, image.len() as u64, &mut dir).unwrap();
        let table = table_for(&v, ctx, &mut dir);
        let (wide, info_) = lookup_test(&v, ctx, 5, &table, "wide");
        let mut bitmap = [0u8; INDEX_VISITED];
        let (capacity, name_capacity) = dir_cache_capacity(&v, ctx, wide, info_.sequence, &mut dir, &mut bitmap).unwrap();
        assert!((180..=DIR_CACHE_LIMIT).contains(&capacity));
        let mut cache = vec![EMPTY_CACHED_ENTRY; capacity];
        let mut names = vec![0u8; name_capacity];
        let count = collect_dir_cache(
            &v,
            ctx,
            wide,
            info_.sequence,
            &table,
            &mut dir,
            &mut work,
            &mut cache,
            &mut names,
        )
        .unwrap();
        assert_eq!(count, 180);
        cache.truncate(count);
        for (i, entry) in cache.iter().enumerate() {
            let want = format!("ENTRY-{i:03}-LONG-NAME.TXT");
            let (n, meta) = cached_dir_lookup(
                &v,
                ctx,
                wide,
                info_.sequence,
                &table,
                want.as_bytes(),
                &cache,
                &names,
                &mut file,
            )
            .unwrap()
            .unwrap();
            let (n2, meta2) = lookup_test(&v, ctx, wide, &table, &want);
            assert_eq!(n, n2);
            assert_eq!(meta.sequence, meta2.sequence);
            assert_eq!(meta.size, meta2.size);
            assert_eq!(entry.utf8(&names).unwrap(), want.to_lowercase().as_bytes());
            let mut resident = [0u8; MAX_RECORD];
            let cached_mapping = FileMapping::from_record(
                &v,
                meta.sequence,
                &file[..v.geometry.record_size],
                &mut resident,
            )
            .unwrap();
            let mut out = [0u8; 64];
            let read = cached_mapping
                .read(&v, ctx, 0, &mut out, Some(&resident))
                .unwrap();
            assert_eq!(
                &out[..read],
                format!("Indexed directory record {i:03}\n").as_bytes()
            );
        }
        for missing in [b"nonexistent".as_slice(), b"aaa", b"zzz"] {
            assert!(cached_dir_lookup(
                &v,
                ctx,
                wide,
                info_.sequence,
                &table,
                missing,
                &cache,
                &names,
                &mut file
            )
            .unwrap()
            .is_none());
        }
        assert!(collect_dir_cache(
            &v,
            ctx,
            wide,
            info_.sequence,
            &table,
            &mut dir,
            &mut work,
            &mut cache[..3],
            &mut names
        )
        .is_err()); // incomplete snapshots not publishable
                    // A too-small or forged arena must fail safely, not expose names.
        assert!(collect_dir_cache(
            &v,
            ctx,
            wide,
            info_.sequence,
            &table,
            &mut dir,
            &mut work,
            &mut cache,
            &mut names[..1]
        )
        .is_err());
        let mut bad_offset = cache.clone();
        bad_offset[0].name_at = u32::MAX;
        assert!(cached_dir_lookup(
            &v,
            ctx,
            wide,
            info_.sequence,
            &table,
            b"entry-000-long-name.txt",
            &bad_offset,
            &names,
            &mut file
        )
        .is_err());
        // Forged stale cached sequence must not grant access.
        let mut corrupt = cache.clone();
        corrupt[0].reference ^= 1u64 << 48;
        assert!(cached_dir_lookup(
            &v,
            ctx,
            wide,
            info_.sequence,
            &table,
            b"entry-000-long-name.txt",
            &corrupt,
            &names,
            &mut file
        )
        .is_err());
    }

    #[test]
    fn folio_order_tracks_interior_mapping_boundaries() {
        let mut values=[EMPTY_RUN;MAX_RUNS];
        values[0]=Run{logical:0,bytes:4096,disk:100*4096};
        values[1]=Run{logical:4096,bytes:65536,disk:200*4096};
        let mut f=FileMapping{size:69632,initialized:69632,resident_len:None,
            runs:Runs{values,count:2,covered:69632},compression_unit:0,listed:false};
        assert_eq!(preferred_folio_order(&f,4096,4),Ok(0));
        f.runs.values[0].bytes=16384;f.runs.values[1].logical=16384;
        f.runs.covered=81920;f.size=81920;f.initialized=81920;
        assert_eq!(preferred_folio_order(&f,4096,4),Ok(2));
        f.runs.count=1;f.runs.values[0].bytes=81920;assert_eq!(preferred_folio_order(&f,4096,4),Ok(4));
        // A small dense prefix in a large otherwise contiguous file should
        // not force the entire mapping down to order 0.
        f.runs.count=2;f.runs.values[0].bytes=4096;
        f.runs.values[1].logical=4096;f.runs.values[1].bytes=8*1024*1024-4096;
        f.runs.covered=8*1024*1024;f.size=f.runs.covered;f.initialized=f.size;
        assert_eq!(preferred_folio_order(&f,4096,4),Ok(4));
        f.compression_unit=65536;assert_eq!(preferred_folio_order(&f,4096,4),Ok(0));
    }
    #[test]
    fn cached_fragmented_and_true_sparse_runs() {
        let mut image = fs::read("images/complex.img").unwrap();
        let ctx = (&mut image as *mut Vec<u8>).cast();
        let mut scratch = [0u8; MAX_RECORD];
        let v = Volume::open(ctx, image.len() as u64, &mut scratch).unwrap();
        let table = table_for(&v, ctx, &mut scratch);
        let (fragment, metadata) = lookup_test(&v, ctx, 5, &table, "fragment.bin");
        let mut resident = [0; MAX_RECORD];
        let f = FileMapping::new(
            &v,
            ctx,
            fragment,
            metadata.sequence,
            &mut scratch,
            &mut resident,
        )
        .unwrap();
        assert!(f.runs.count >= 2);
        assert_eq!(
            map_direct_read(&v, &f, 0, 4096),
            Ok(Some(f.runs.values[0].disk))
        );
        let boundary = f.runs.values[0].bytes;
        assert!(boundary >= 4096);
        assert_eq!(map_direct_read(&v, &f, boundary - 4096, 8192), Ok(None));
        assert_eq!(map_direct_read(&v, &f, f.size, 4096), Ok(None));

        let mut output = vec![0u8; f.size as usize];
        assert_eq!(f.read(&v, ctx, 0, &mut output, None).unwrap(), output.len());
        for (i, &value) in output.iter().enumerate() {
            assert_eq!(value, ((i / 4096 * 17 + (i % 4096) * 31) % 251) as u8);
        }
        let mut sparse = fs::read("images/sparse-real.img").unwrap();
        let ctx = (&mut sparse as *mut Vec<u8>).cast();
        let v = Volume::open(ctx, sparse.len() as u64, &mut scratch).unwrap();
        let table = table_for(&v, ctx, &mut scratch);
        let (file, metadata) = lookup_test(&v, ctx, 5, &table, "sparse.bin");
        let f = FileMapping::new(
            &v,
            ctx,
            file,
            metadata.sequence,
            &mut scratch,
            &mut resident,
        )
        .unwrap();
        assert!(f.runs.values[..f.runs.count]
            .iter()
            .any(|r| r.disk == SPARSE));
        let mut out = vec![0u8; f.size as usize];
        assert_eq!(f.read(&v, ctx, 0, &mut out, None).unwrap(), out.len());
        for (i, &value) in out.iter().enumerate() {
            assert_eq!(value, if i % (1024 * 1024) == 0 { b'X' } else { 0 });
        }
        assert_eq!(f.read(&v, ctx, f.size, &mut out, None).unwrap(), 0);
    }

    #[test]
    fn resident_mft_dirty_and_usa_exact_mutation_proof() {
        let mut image = fs::read("images/good.img").unwrap();
        let ctx = (&mut image as *mut Vec<u8>).cast();
        let mut scratch = [0; MAX_RECORD];
        let v = Volume::open(ctx, image.len() as u64, &mut scratch).unwrap();
        let table = table_for(&v, ctx, &mut scratch);
        let (n, i) = lookup_test(&v, ctx, 5, &table, "hello.txt");
        let desc = journal::Desc {
            base: 1024 * 1024,
            bytes: journal::JOURNAL_BYTES,
            volume_bytes: v.geometry.volume_bytes,
            serial: v.geometry.serial,
            number: 16,
            sequence: 1,
            reserved: [0; 6],
        };
        let [dirty, target] = resident_blocks(&v, &desc, n).unwrap();
        let mut new = [0u8; 8192];
        let plan = resident_prepare(&v, ctx, &desc, n, i.sequence, 6, b"TEST", &mut new).unwrap();
        assert_eq!(plan, [dirty.disk, target.disk]);
        let old_dirty = &image[dirty.disk as usize..dirty.disk as usize + 4096];
        let old_target = &image[target.disk as usize..target.disk as usize + 4096];
        let mut dirty_decode = new[..4096].to_vec();
        let rec = block_record(&v, dirty, &mut dirty_decode).unwrap();
        fixup(rec).unwrap();
        assert_eq!(check_volume_info(rec), Err(EUCLEAN));
        let mut target_decode = new[4096..].to_vec();
        let rec = block_record(&v, target, &mut target_decode).unwrap();
        fixup(rec).unwrap();
        let (at, len) = resident_value(rec, i.sequence).unwrap();
        let mut expected = fs::read("images/hello.txt").unwrap();
        expected[6..10].copy_from_slice(b"TEST");
        assert_eq!(bytes(rec, at, len).unwrap(), expected);
        let mut checked = [0u8; 4096];
        assert_eq!(
            validate_resident_current(
                &v,
                target,
                old_target,
                &mut checked,
                &new[4096..],
                i.sequence,
                6,
                4
            ),
            Ok(())
        );
        // A torn new/old mixture is recoverable; unrelated bytes fail closed.
        let mut torn = old_target.to_vec();
        let half = target.inner + v.geometry.record_size / 2;
        torn[..half].copy_from_slice(&new[4096..4096 + half]);
        assert_eq!(
            validate_resident_current(
                &v,
                target,
                old_target,
                &mut checked,
                &torn,
                i.sequence,
                6,
                4
            ),
            Ok(())
        );
        let unrelated = if target.inner == 0 { 4095 } else { 0 };
        torn[unrelated] ^= 1;
        assert_eq!(
            validate_resident_current(
                &v,
                target,
                old_target,
                &mut checked,
                &torn,
                i.sequence,
                6,
                4
            ),
            Err(EUCLEAN)
        );
        assert_eq!(
            &image[dirty.disk as usize..dirty.disk as usize + 4096],
            old_dirty
        );
        // journal anchor cannot share the target record's block.
        let mut bad = desc;
        bad.number = n;
        assert!(resident_blocks(&v, &bad, n).is_err());
    }

    #[test]
    fn overwrite_proof_real_fixture_and_rejected_layouts() {
        let mut image = fs::read("images/complex.img").unwrap();
        let ctx = (&mut image as *mut Vec<u8>).cast();
        let mut scratch = [0; MAX_RECORD];
        let mut aux = [0; MAX_RECORD];
        let v = Volume::open(ctx, image.len() as u64, &mut scratch).unwrap();
        let table = table_for(&v, ctx, &mut scratch);
        for name in ["bench.bin", "fragment.bin"] {
            let (n, i) = lookup_test(&v, ctx, 5, &table, name);
            let f = FileMapping::new(&v, ctx, n, i.sequence, &mut scratch, &mut aux).unwrap();
            assert_eq!(
                verify_write_mapping(&v, ctx, n, i.sequence, &f, &mut scratch, &mut aux),
                Ok(()),
                "{name}"
            );
            let mut p = [0u64; 32];
            assert_eq!(
                plan_overwrite(&v, n, &f, 0, 131072, &mut p),
                Ok(()),
                "{name}"
            );
            assert_eq!(p[0], f.runs.values[0].disk);
            assert!(plan_overwrite(&v, n, &f, f.size, 4096, &mut p[..1]).is_err());
            assert_eq!(plan_overwrite(&v, n, &f, 1, 4096, &mut p[..2]), Ok(()));
            assert!(plan_overwrite(&v, n, &f, 1, 4096, &mut p[..1]).is_err());
            assert!(plan_overwrite(&v, n, &f, 0, 1, &mut p[..0]).is_err());
            assert!(plan_overwrite(&v, 5, &f, 0, 4096, &mut p[..1]).is_err());
            let mut bad = f;
            bad.runs.values[0].disk = SPARSE;
            assert!(plan_overwrite(&v, n, &bad, 0, 4096, &mut p[..1]).is_err());
            bad.runs.values[0] = v.mft.values[0];
            assert!(check_plain_map(&v, n, &bad).is_err());
        }
        // A corrupt allocation bitmap and crosslinked live MFT attribute
        // must defeat the ownership proof before any write is issued.
        let (target, ti) = lookup_test(&v, ctx, 5, &table, "bench.bin");
        let f = FileMapping::new(&v, ctx, target, ti.sequence, &mut scratch, &mut aux).unwrap();
        let cluster = f.runs.values[0].disk / v.geometry.cluster;
        let bs = info(v.record(ctx, 6, &mut scratch).unwrap())
            .unwrap()
            .sequence;
        let bitmap_map = FileMapping::new(&v, ctx, 6, bs, &mut scratch, &mut aux).unwrap();
        let logical_byte = cluster / 8;
        let run = bitmap_map.runs.values[..bitmap_map.runs.count]
            .iter()
            .find(|r| r.logical <= logical_byte && logical_byte < r.logical + r.bytes)
            .unwrap();
        let physical_byte = (run.disk + logical_byte - run.logical) as usize;
        let old = image[physical_byte];
        image[physical_byte] &= !(1u8 << (cluster % 8));
        assert_eq!(
            verify_write_mapping(&v, ctx, target, ti.sequence, &f, &mut scratch, &mut aux),
            Err(EUCLEAN)
        );
        image[physical_byte] = old;
        // Change a *single-extent* file's LCN to overlap the fragmented
        // target, keeping its entire mapping well inside the volume. This
        // reaches the explicit ownership check, not a generic bounds error.
        let other = target;
        let other_clusters = f.runs.covered / v.geometry.cluster;
        let (target, ti) = lookup_test(&v, ctx, 5, &table, "fragment.bin");
        let f = FileMapping::new(&v, ctx, target, ti.sequence, &mut scratch, &mut aux).unwrap();
        let cluster = f.runs.values[..f.runs.count]
            .iter()
            .map(|r| r.disk / v.geometry.cluster)
            .find(|lcn| lcn + other_clusters < v.geometry.volume_bytes / v.geometry.cluster)
            .unwrap();
        let rec = v.record(ctx, other, &mut scratch).unwrap();
        let a = data_attr(rec).unwrap().unwrap();
        let attr_at = (a.raw.as_ptr() as usize) - (rec.as_ptr() as usize);
        let pairs = u16_at(a.raw, 32).unwrap() as usize;
        let header = a.raw[pairs];
        let nb = (header & 15) as usize;
        let ob = (header >> 4) as usize;
        assert!(ob > 0 && ob <= 8 && cluster < (1u64 << (ob * 8 - 1)));
        let record_offset = other * v.geometry.record_size as u64;
        let mft_run = v.mft.values[..v.mft.count]
            .iter()
            .find(|r| {
                r.logical <= record_offset
                    && record_offset + v.geometry.record_size as u64 <= r.logical + r.bytes
            })
            .unwrap();
        let field =
            (mft_run.disk + record_offset - mft_run.logical) as usize + attr_at + pairs + 1 + nb;
        assert!(field % 512 + ob < 510);
        let old_lcn = image[field..field + ob].to_vec();
        image[field..field + ob].copy_from_slice(&cluster.to_le_bytes()[..ob]);
        assert_eq!(
            verify_write_mapping(&v, ctx, target, ti.sequence, &f, &mut scratch, &mut aux),
            Err(EUCLEAN)
        );
        image[field..field + ob].copy_from_slice(&old_lcn);
        assert_eq!(
            verify_write_mapping(&v, ctx, target, ti.sequence, &f, &mut scratch, &mut aux),
            Ok(())
        );
        let mut sparse = fs::read("images/sparse-real.img").unwrap();
        let ctx = (&mut sparse as *mut Vec<u8>).cast();
        let v = Volume::open(ctx, sparse.len() as u64, &mut scratch).unwrap();
        let table = table_for(&v, ctx, &mut scratch);
        let (n, i) = lookup_test(&v, ctx, 5, &table, "sparse.bin");
        let f = FileMapping::new(&v, ctx, n, i.sequence, &mut scratch, &mut aux).unwrap();
        assert_eq!(check_plain_map(&v, n, &f), Ok(()));
        assert_eq!(
            verify_write_mapping(&v, ctx, n, i.sequence, &f, &mut scratch, &mut aux),
            Ok(())
        );
        let mut plan = [0; 2];
        assert_eq!(plan_overwrite(&v, n, &f, 13, 37, &mut plan[..1]), Ok(()));
        assert_eq!(
            plan_overwrite(&v, n, &f, 4090, 20, &mut plan),
            Err(EOPNOTSUPP)
        );
        assert_eq!(
            plan_overwrite(&v, n, &f, 4096, 4096, &mut plan[..1]),
            Err(EOPNOTSUPP)
        );
        assert_eq!(
            map_direct_read(&v, &f, 0, 4096),
            Ok(Some(f.runs.values[0].disk))
        );
        assert_eq!(map_direct_read(&v, &f, 4096, 4096), Ok(None));
        assert_eq!(map_direct_read(&v, &f, 0, 8192), Ok(None));
    }

    #[test]
    fn malformed_index_nodes_and_child_limits_do_not_panic() {
        let v = Volume {
            geometry: geometry(),
            mft: Runs {
                values: [EMPTY_RUN; MAX_RUNS],
                count: 0,
                covered: 0,
            },
            records: 128,
            mft_listed: false,
            root_listed: false,
            large_boot_index: false,
        };
        let mut visited = [0u8; INDEX_VISITED];
        let mut workspace = vec![0; INDEX_WORK - INDEX_VISITED];
        let tree = IndexTree {
            root: &[],
            allocation: None,
            bitmap: None,
            block: 512,
            vcn_unit: 512,
        };
        let mut walker = IndexWalk {
            tree,
            volume: &v,
            ctx: core::ptr::null_mut(),
            parent: 5,
            seq: 1,
            visited: &mut visited,
            search: None,
            include_dos: false,
        };
        let mut r = 0x5ca1ab1eu32;
        let mut data = [0u8; 4096];
        for i in 0..3000 {
            for b in &mut data {
                r = r.wrapping_mul(1664525).wrapping_add(1013904223);
                *b = (r >> 24) as u8;
            }
            let n = 32 + i % 4065;
            data[..4].copy_from_slice(&16u32.to_le_bytes());
            data[4..8].copy_from_slice(&(n as u32).to_le_bytes());
            data[8..12].copy_from_slice(&(n as u32).to_le_bytes());
            data[12] = 0;
            let _ = walker.node(&data[..n], 0, &mut workspace, &mut |_, _, _, _| Ok(true));
        }
    }
    #[test]
    fn malformed_attribute_list_entries_no_panic() {
        let mut raw = [0u8; 256];
        let mut rand = 0x9e3779b9u32;
        for n in 0..1024 {
            for b in raw.iter_mut() {
                rand ^= rand << 13;
                rand ^= rand >> 17;
                rand ^= rand << 5;
                *b = rand as u8;
            }
            let mut off = 0;
            let data = &raw[..n % 256];
            for _ in 0..128 {
                match next_list_entry(data, &mut off) {
                    Ok(Some(_)) => {}
                    _ => break,
                }
            }
        }
    }
}

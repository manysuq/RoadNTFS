// SPDX-License-Identifier: GPL-2.0-only
//! Read-only NTFS $EA_INFORMATION/$EA projection. This is not POSIX ACL,
//! WSL ownership/mode, native security/trusted EA or EA write handling.
//! Exact raw byte names (not guessed Unicode/codepage) use canonical hex.
use super::*;

const EA_INFORMATION: u32 = 0xd0;
const EA: u32 = 0xe0;
const PREFIX: &[u8] = b"user.ntfs.ea.";
const NAME_MAX: usize = (255 - PREFIX.len()) / 2;
const VALUE_MAX: usize = 65536;
const ENTRY_MAX: usize = 1024;

#[derive(Clone, Copy)]
struct EaInfo {
    packed: usize,
    required: usize,
    unpacked: usize,
}
impl EaInfo {
    fn parse(a: Attr<'_>) -> Res<Self> {
        if a.kind != EA_INFORMATION || a.named || a.flags != 0 || !a.resident {
            return Err(EIO);
        }
        let raw = a.value()?;
        if raw.len() != 8 {
            return Err(EIO);
        }
        let info = Self {
            packed: u16_at(raw, 0)? as usize,
            required: u16_at(raw, 2)? as usize,
            unpacked: u32_at(raw, 4)? as usize,
        };
        if info.unpacked > VALUE_MAX {
            return Err(E2BIG);
        }
        Ok(info)
    }
}
struct Entry<'a> {
    name: &'a [u8],
    value: &'a [u8],
    required: bool,
}
fn next<'a>(raw: &'a [u8], pos: &mut usize) -> Res<Option<Entry<'a>>> {
    if *pos == raw.len() {
        return Ok(None);
    }
    let r = raw.get(*pos..).ok_or(EIO)?;
    let link = u32_at(r, 0)? as usize;
    let flags = *r.get(4).ok_or(EIO)?;
    let nl = *r.get(5).ok_or(EIO)? as usize;
    let vl = u16_at(r, 6)? as usize;
    if flags & !0x80 != 0 || nl == 0 {
        return Err(EIO);
    }
    let voff = 8usize
        .checked_add(nl)
        .and_then(|n| n.checked_add(1))
        .ok_or(OVERFLOW)?;
    let used = voff.checked_add(vl).ok_or(OVERFLOW)?;
    let aligned = used.checked_add(3).ok_or(OVERFLOW)? & !3;
    // Native Linux ntfs3 writes aligned nonzero entry sizes, including
    // the final one. Accept a zero next-offset only for a complete final
    // aligned record; never treat it as permission to ignore trailing EAs.
    let step = if link == 0 {
        if aligned != r.len() {
            return Err(EIO);
        }
        aligned
    } else {
        link
    };
    if step != aligned || step > r.len() {
        return Err(EIO);
    }
    let name = bytes(r, 8, nl)?;
    if name.contains(&0) || *r.get(voff.checked_sub(1).ok_or(EIO)?).ok_or(EIO)? != 0 {
        return Err(EIO);
    }
    let value = bytes(r, voff, vl)?;
    *pos = pos.checked_add(step).ok_or(OVERFLOW)?;
    Ok(Some(Entry {
        name,
        value,
        required: flags & 0x80 != 0,
    }))
}
fn visible(name: &[u8]) -> bool {
    if name.is_empty() || name.len() > NAME_MAX || name.first() == Some(&b'$') {
        return false;
    }
    // Windows/WSL and Linux system/security/trusted EAs must never be
    // projected as world-readable user.* xattrs. ASCII prefix comparison
    // is conservative; actual ordinary EA identity remains exact bytes.
    ![b"security." as &[u8], b"system.", b"trusted."]
        .iter()
        .any(|p| {
            name.get(..p.len())
                .is_some_and(|s| s.eq_ignore_ascii_case(p))
        })
}
fn validate(raw: &[u8], info: EaInfo) -> Res<()> {
    if raw.len() != info.unpacked {
        return Err(EIO);
    }
    let (mut pos, mut count, mut packed, mut required) = (0usize, 0usize, 0usize, 0usize);
    loop {
        let start = pos;
        let Some(e) = next(raw, &mut pos)? else {
            break;
        };
        count = count.checked_add(1).ok_or(OVERFLOW)?;
        if count > ENTRY_MAX {
            return Err(EOPNOTSUPP);
        }
        packed = packed
            .checked_add(5)
            .and_then(|n| n.checked_add(e.name.len()))
            .and_then(|n| n.checked_add(e.value.len()))
            .ok_or(OVERFLOW)?;
        required = required
            .checked_add(usize::from(e.required))
            .ok_or(OVERFLOW)?;
        // Real ntfs3 accepts both user.Case and user.case. Exact duplicate
        // byte names, however, are ambiguous and cannot be exposed.
        let mut prior = 0usize;
        while prior < start {
            let p = next(raw, &mut prior)?.ok_or(EIO)?;
            if p.name == e.name {
                return Err(EIO);
            }
        }
    }
    if packed != info.packed || required != info.required {
        return Err(EIO);
    }
    Ok(())
}
fn decode(encoded: &[u8], name: &mut [u8; NAME_MAX]) -> Res<usize> {
    if encoded.is_empty() || encoded.len() % 2 != 0 || encoded.len() > 2 * NAME_MAX {
        return Err(EINVAL);
    }
    fn nibble(b: u8) -> Res<u8> {
        match b {
            b'0'..=b'9' => Ok(b - b'0'),
            b'a'..=b'f' => Ok(b - b'a' + 10),
            _ => Err(EINVAL),
        }
    }
    for (out, p) in name.iter_mut().zip(encoded.chunks_exact(2)) {
        *out = (nibble(*p.first().ok_or(EINVAL)?)? << 4) | nibble(*p.get(1).ok_or(EINVAL)?)?;
    }
    let n = encoded.len() / 2;
    if name.get(..n).ok_or(EINVAL)?.contains(&0) {
        return Err(EINVAL);
    }
    Ok(n)
}
fn list(raw: &[u8], info: EaInfo, out: Option<&mut [u8]>) -> Res<usize> {
    validate(raw, info)?;
    let (mut pos, mut size) = (0usize, 0usize);
    while let Some(e) = next(raw, &mut pos)? {
        if visible(e.name) {
            size = size
                .checked_add(PREFIX.len())
                .and_then(|n| n.checked_add(e.name.len().checked_mul(2)?))
                .and_then(|n| n.checked_add(1))
                .ok_or(OVERFLOW)?;
        }
    }
    if size > VALUE_MAX {
        return Err(E2BIG);
    }
    let Some(out) = out else {
        return Ok(size);
    };
    let out = out.get_mut(..size).ok_or(ERANGE)?;
    let (mut pos, mut written) = (0usize, 0usize);
    while let Some(e) = next(raw, &mut pos)? {
        if !visible(e.name) {
            continue;
        }
        let n = PREFIX
            .len()
            .checked_add(e.name.len().checked_mul(2).ok_or(OVERFLOW)?)
            .and_then(|x| x.checked_add(1))
            .ok_or(OVERFLOW)?;
        let end = written.checked_add(n).ok_or(OVERFLOW)?;
        let dest = out.get_mut(written..end).ok_or(EIO)?;
        let (pre, rest) = dest.split_at_mut(PREFIX.len());
        pre.copy_from_slice(PREFIX);
        let hex_len = e.name.len().checked_mul(2).ok_or(OVERFLOW)?;
        let (hex, zero) = rest.split_at_mut(hex_len);
        for (pair, b) in hex.chunks_exact_mut(2).zip(e.name.iter()) {
            *pair.first_mut().ok_or(EIO)? = *HEX.get((b >> 4) as usize).ok_or(EIO)?;
            *pair.get_mut(1).ok_or(EIO)? = *HEX.get((b & 15) as usize).ok_or(EIO)?;
        }
        zero.fill(0);
        written = end;
    }
    if written != size {
        return Err(EIO);
    }
    Ok(size)
}
fn get(raw: &[u8], info: EaInfo, encoded: &[u8], out: Option<&mut [u8]>) -> Res<usize> {
    let mut name = [0u8; NAME_MAX];
    let n = decode(encoded, &mut name)?;
    let name = name.get(..n).ok_or(EINVAL)?;
    if !visible(name) {
        return Err(ENODATA);
    }
    validate(raw, info)?;
    let mut pos = 0usize;
    while let Some(e) = next(raw, &mut pos)? {
        if e.name == name {
            if let Some(out) = out {
                out.get_mut(..e.value.len())
                    .ok_or(ERANGE)?
                    .copy_from_slice(e.value);
            }
            return Ok(e.value.len());
        }
    }
    Err(ENODATA)
}
fn apply(raw: &[u8], info: EaInfo, encoded: Option<&[u8]>, out: Option<&mut [u8]>) -> Res<usize> {
    match encoded {
        Some(name) => get(raw, info, name, out),
        None => list(raw, info, out),
    }
}
fn ea_attr(record: &[u8], kind: u32) -> Res<Option<Attr<'_>>> {
    let mut found = None;
    visit(record, |a| {
        if a.kind == kind {
            if found.is_some() || a.named || a.flags != 0 {
                return Err(EIO);
            }
            found = Some(a);
        }
        Ok(())
    })?;
    Ok(found)
}
/// A complete bounded plain EA mapping. Every extent's mapping-pair LCN
/// accumulator restarts at zero; logical coverage continues exactly. Only
/// VCN0 owns the authoritative allocated/initialized/logical sizes.
struct EaRuns {
    runs: Runs,
    allocated: Option<u64>,
}
impl EaRuns {
    fn new() -> Self {
        Self {
            runs: Runs::empty([EMPTY_RUN; MAX_RUNS]),
            allocated: None,
        }
    }
    fn push(&mut self, a: Attr<'_>, g: Geometry, vcn: u64, info: EaInfo) -> Res<()> {
        if a.kind != EA
            || a.named
            || a.flags != 0
            || a.resident
            || u16_at(a.raw, 34)? != 0
            || u64_at(a.raw, 16)? != vcn
            || self.runs.covered.checked_div(g.cluster).ok_or(EIO)? != vcn
        {
            return Err(EIO);
        }
        if vcn == 0 {
            let alloc = u64_at(a.raw, 40)?;
            let size = u64_at(a.raw, 48)?;
            let init = u64_at(a.raw, 56)?;
            if self.allocated.replace(alloc).is_some()
                || alloc == 0
                || alloc % g.cluster != 0
                || size != info.unpacked as u64
                || size != init
                || size > alloc
            {
                return Err(EIO);
            }
        }
        let alloc = self.allocated.ok_or(EIO)?;
        let off = u16_at(a.raw, 32)? as usize;
        if off < 64 {
            return Err(EIO);
        }
        let before = self.runs.covered;
        self.runs
            .append_encoded(a.raw.get(off..).ok_or(EIO)?, g, false, true, EOPNOTSUPP)?;
        // reject_overlap checks each physical run against all earlier
        // extents too. VCN end must match exactly, not merely cover size.
        if self.runs.covered <= before
            || self.runs.covered > alloc
            || self.runs.covered.checked_rem(g.cluster).ok_or(EIO)? != 0
            || u64_at(a.raw, 24)?.checked_add(1)
                != Some(self.runs.covered.checked_div(g.cluster).ok_or(EIO)?)
        {
            return Err(EIO);
        }
        Ok(())
    }
    fn read(
        &self,
        v: &Volume,
        ctx: *mut c_void,
        info: EaInfo,
        encoded: Option<&[u8]>,
        out: Option<&mut [u8]>,
        work: &mut [u8],
    ) -> Res<usize> {
        if self.allocated != Some(self.runs.covered) || self.runs.count == 0 {
            return Err(EIO);
        }
        let target = work.get_mut(..info.unpacked).ok_or(ENOBUFS)?;
        self.runs.read(ctx, v.geometry, 0, target)?;
        apply(target, info, encoded, out)
    }
}
fn read_value(
    v: &Volume,
    ctx: *mut c_void,
    a: Attr<'_>,
    info: EaInfo,
    encoded: Option<&[u8]>,
    out: Option<&mut [u8]>,
    work: &mut [u8],
) -> Res<usize> {
    if a.kind != EA || a.named || a.flags != 0 {
        return Err(EIO);
    }
    if a.resident {
        return apply(a.value()?, info, encoded, out);
    }
    let mut map = EaRuns::new();
    map.push(a, v.geometry, 0, info)?;
    map.read(v, ctx, info, encoded, out, work)
}
fn absent(encoded: Option<&[u8]>) -> Res<usize> {
    if encoded.is_some() {
        Err(ENODATA)
    } else {
        Ok(0)
    }
}
fn plain(
    v: &Volume,
    ctx: *mut c_void,
    record: &[u8],
    encoded: Option<&[u8]>,
    out: Option<&mut [u8]>,
    work: &mut [u8],
) -> Res<usize> {
    match (ea_attr(record, EA_INFORMATION)?, ea_attr(record, EA)?) {
        (None, None) => absent(encoded),
        (Some(i), Some(a)) => read_value(v, ctx, a, EaInfo::parse(i)?, encoded, out, work),
        _ => Err(EIO),
    }
}
fn verify_record(record: &[u8], list: &[u8], reference: u64) -> Res<()> {
    visit(record, |a| {
        if !matches!(a.kind, EA_INFORMATION | EA) {
            return Ok(());
        }
        if a.named || a.flags != 0 {
            return Err(EIO);
        }
        let id = u16_at(a.raw, 14)?;
        let vcn = if a.resident { 0 } else { u64_at(a.raw, 16)? };
        let (mut at, mut found) = (0usize, false);
        while let Some(e) = next_list_entry(list, &mut at)? {
            if e.reference == reference
                && e.kind == a.kind
                && !e.named
                && e.id == id
                && e.vcn == vcn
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
#[inline(never)]
fn listed_value(
    v: &Volume,
    ctx: *mut c_void,
    num: u64,
    seq: u16,
    dir: bool,
    list: &[u8],
    scratch: &mut [u8],
    info: EaInfo,
    extent_count: usize,
    encoded: Option<&[u8]>,
    out: Option<&mut [u8]>,
    work: &mut [u8],
) -> Res<usize> {
    let mut map = EaRuns::new();
    let (mut pos, mut seen) = (0usize, 0usize);
    while let Some(e) = next_list_entry(list, &mut pos)? {
        if e.kind != EA {
            continue;
        }
        listed_record(v, ctx, num, seq, dir, e, scratch)?;
        let a = listed_stream_attr(scratch.get(..v.geometry.record_size).ok_or(EIO)?, e)?;
        if a.resident {
            if extent_count != 1 || e.vcn != 0 || seen != 0 || a.flags != 0 || a.named {
                return Err(EIO);
            }
            return apply(a.value()?, info, encoded, out);
        }
        map.push(a, v.geometry, e.vcn, info)?;
        seen = seen.checked_add(1).ok_or(OVERFLOW)?;
    }
    if seen != extent_count {
        return Err(EIO);
    }
    map.read(v, ctx, info, encoded, out, work)
}
#[inline(never)]
fn listed(
    v: &Volume,
    ctx: *mut c_void,
    num: u64,
    seq: u16,
    dir: bool,
    list: &[u8],
    scratch: &mut [u8],
    encoded: Option<&[u8]>,
    out: Option<&mut [u8]>,
    work: &mut [u8],
) -> Res<usize> {
    let base = v.record(ctx, num, scratch)?;
    let base_ref = num | ((seq as u64) << 48);
    verify_record(base, list, base_ref)?;
    let (mut pos, mut count, mut last_kind) = (0usize, 0usize, 0u32);
    let mut info = None;
    let mut previous = None;
    let mut ea_count = 0usize;
    loop {
        let start = pos;
        let Some(e) = next_list_entry(list, &mut pos)? else {
            break;
        };
        count = count.checked_add(1).ok_or(OVERFLOW)?;
        if count > 128 || e.kind < last_kind {
            return Err(EIO);
        }
        last_kind = e.kind;
        // Every referenced extension is checked at most once, even if it
        // contains unrelated DATA/FN. Hidden unlisted EA attributes fail.
        let mut seen = e.reference == base_ref;
        let mut prior = 0usize;
        while prior < start {
            let p = next_list_entry(list, &mut prior)?.ok_or(EIO)?;
            if p.reference == e.reference {
                seen = true;
            }
        }
        if !seen {
            listed_record(v, ctx, num, seq, dir, e, scratch)?;
            verify_record(
                scratch.get(..v.geometry.record_size).ok_or(EIO)?,
                list,
                e.reference,
            )?;
        }
        if !matches!(e.kind, EA_INFORMATION | EA) {
            continue;
        }
        if e.named {
            return Err(EIO);
        }
        if e.kind == EA_INFORMATION {
            if e.vcn != 0 || info.replace(e).is_some() {
                return Err(EIO);
            }
        } else {
            if previous.map_or(e.vcn != 0, |p| e.vcn <= p) {
                return Err(EIO);
            }
            previous = Some(e.vcn);
            ea_count = ea_count.checked_add(1).ok_or(OVERFLOW)?;
            if ea_count > MAX_RUNS {
                return Err(EOPNOTSUPP);
            }
        }
    }
    match (info, ea_count) {
        (None, 0) => absent(encoded),
        (Some(i), n) if n != 0 => {
            listed_record(v, ctx, num, seq, dir, i, scratch)?;
            let info = EaInfo::parse(listed_stream_attr(
                scratch.get(..v.geometry.record_size).ok_or(EIO)?,
                i,
            )?)?;
            listed_value(
                v, ctx, num, seq, dir, list, scratch, info, n, encoded, out, work,
            )
        }
        _ => Err(EIO),
    }
}

fn query(
    v: &Volume,
    ctx: *mut c_void,
    num: u64,
    seq: u16,
    scratch: &mut [u8],
    encoded: Option<&[u8]>,
    out: Option<&mut [u8]>,
    work: &mut [u8],
) -> Res<usize> {
    if let Some(encoded) = encoded {
        let mut name = [0u8; NAME_MAX];
        let n = decode(encoded, &mut name)?;
        if !visible(name.get(..n).ok_or(EINVAL)?) {
            return Err(ENODATA);
        }
    }
    if num < 16 {
        return absent(encoded);
    }
    let (record, list) = scratch.split_at_mut(MAX_RECORD);
    let r = v.record(ctx, num, record)?;
    if u16_at(r, 16)? != seq || u64_at(r, 32)? != 0 {
        return Err(EIO);
    }
    let directory = u16_at(r, 22)? & 2 != 0;
    if let Some(a) = attr_list(r)? {
        let n = load_attr_list(v, ctx, a, list)?;
        listed(
            v,
            ctx,
            num,
            seq,
            directory,
            list.get(..n).ok_or(EIO)?,
            record,
            encoded,
            out,
            work,
        )
    } else {
        plain(v, ctx, r, encoded, out, work)
    }
}
#[no_mangle]
pub(crate) extern "C" fn rntfs_ea_workspace_size() -> usize {
    VALUE_MAX
}
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_ea_query(
    ctx: *mut c_void,
    state: *const c_void,
    num: u64,
    seq: u16,
    mode: u32,
    name: *const u8,
    name_len: usize,
    scratch: *mut u8,
    out: *mut u8,
    len: usize,
    work: *mut u8,
    work_len: usize,
) -> i32 {
    if ctx.is_null()
        || scratch.is_null()
        || !matches!(mode, 0 | 1)
        || len > VALUE_MAX
        || (len != 0 && out.is_null())
        || (mode == 1 && (name.is_null() || name_len == 0 || name_len > 2 * NAME_MAX))
        || (mode == 0 && name_len != 0)
        || !matches!(work_len, 0 | VALUE_MAX)
        || (work_len != 0 && work.is_null())
    {
        return EINVAL;
    }
    let Some(v) = (unsafe { state.cast::<Volume>().as_ref() }) else {
        return EINVAL;
    };
    let scratch = unsafe { slice::from_raw_parts_mut(scratch, 2 * MAX_RECORD) };
    let encoded = if mode == 0 {
        None
    } else {
        Some(unsafe { slice::from_raw_parts(name, name_len) })
    };
    let out = if len == 0 {
        None
    } else {
        Some(unsafe { slice::from_raw_parts_mut(out, len) })
    };
    let work = if work_len == 0 {
        &mut [][..]
    } else {
        unsafe { slice::from_raw_parts_mut(work, work_len) }
    };
    match query(v, ctx, num, seq, scratch, encoded, out, work) {
        Ok(n) => n as i32,
        Err(e) => e,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{vec, vec::Vec};
    fn fixture(entries: &[(&[u8], &[u8], u8)]) -> (Vec<u8>, EaInfo) {
        let mut raw = Vec::new();
        let (mut packed, mut required) = (0usize, 0usize);
        for (name, value, flags) in entries {
            let size = (8 + name.len() + 1 + value.len() + 3) & !3;
            let at = raw.len();
            raw.resize(at + size, 0);
            raw[at..at + 4].copy_from_slice(&(size as u32).to_le_bytes());
            raw[at + 4] = *flags;
            raw[at + 5] = name.len() as u8;
            raw[at + 6..at + 8].copy_from_slice(&(value.len() as u16).to_le_bytes());
            raw[at + 8..at + 8 + name.len()].copy_from_slice(name);
            raw[at + 9 + name.len()..at + 9 + name.len() + value.len()].copy_from_slice(value);
            packed += 5 + name.len() + value.len();
            required += usize::from(flags & 0x80 != 0);
        }
        let info = EaInfo {
            packed,
            required,
            unpacked: raw.len(),
        };
        (raw, info)
    }
    #[test]
    fn native_ea_exact_names_values_and_privileged_suppression() {
        let long = vec![b'n'; 140];
        let (raw, info) = fixture(&[
            (b"user.Case", b"A", 0),
            (b"user.case", b"B", 0),
            (b"WIN\xff", b"data", 0x80),
            (b"empty", b"", 0),
            (b"$LXUID", b"secret", 0),
            (b"Trusted.Hidden", b"secret", 0),
            (b"system.ntfs_security", b"secret", 0),
            (b"security.label", b"secret", 0),
            (&long, b"hidden", 0),
        ]);
        assert_eq!(validate(&raw, info), Ok(()));
        let expected=b"user.ntfs.ea.757365722e43617365\0user.ntfs.ea.757365722e63617365\0user.ntfs.ea.57494eff\0user.ntfs.ea.656d707479\0";
        assert_eq!(list(&raw, info, None), Ok(expected.len()));
        let mut small = vec![0xaa; expected.len() - 1];
        assert_eq!(list(&raw, info, Some(&mut small)), Err(ERANGE));
        assert!(small.iter().all(|b| *b == 0xaa));
        let mut out = vec![0; expected.len()];
        assert_eq!(list(&raw, info, Some(&mut out)), Ok(expected.len()));
        assert_eq!(out, expected);
        let mut value = [0u8; 4];
        assert_eq!(get(&raw, info, b"57494eff", None), Ok(4));
        assert_eq!(
            get(&raw, info, b"57494eff", Some(&mut value[..3])),
            Err(ERANGE)
        );
        assert_eq!(get(&raw, info, b"57494eff", Some(&mut value)), Ok(4));
        assert_eq!(&value, b"data");
        assert_eq!(get(&raw, info, b"656d707479", None), Ok(0));
        for name in [
            b"244c58554944" as &[u8],
            b"547275737465642e48696464656e",
            b"73797374656d2e6e7466735f7365637572697479",
            b"73656375726974792e6c6162656c",
            b"6d697373696e67",
        ] {
            assert_eq!(get(&raw, info, name, None), Err(ENODATA));
        }
        for bad in [b"00" as &[u8], b"Ff", b"a", b"zz", b""] {
            assert_eq!(get(&raw, info, bad, None), Err(EINVAL));
        }
    }
    #[test]
    fn malformed_ea_refused_before_any_copy() {
        let (raw, info) = fixture(&[(b"name1", b"abc", 0), (b"name2", b"def", 0x80)]);
        let mut out = [0xaa; 128];
        for bad_info in [
            EaInfo {
                packed: info.packed + 1,
                ..info
            },
            EaInfo {
                required: 0,
                ..info
            },
            EaInfo {
                unpacked: info.unpacked - 1,
                ..info
            },
        ] {
            assert_eq!(list(&raw, bad_info, Some(&mut out)), Err(EIO));
            assert!(out.iter().all(|b| *b == 0xaa));
        }
        for (at, b) in [(0, 0), (0, 1), (4, 1), (5, 0), (8, 0), (13, 1), (6, 255)] {
            let mut r = raw.clone();
            r[at] = b;
            assert!(list(&r, info, Some(&mut out)).is_err(), "offset {at}");
            assert!(out.iter().all(|b| *b == 0xaa));
        }
        let (dup, info) = fixture(&[(b"same", b"a", 0), (b"same", b"b", 0)]);
        assert_eq!(validate(&dup, info), Err(EIO));
        let (mut valid, info) = fixture(&[(b"name", b"abc", 0)]);
        valid[..4].fill(0);
        assert_eq!(validate(&valid, info), Ok(()));
        valid.push(0);
        assert_eq!(
            validate(
                &valid,
                EaInfo {
                    unpacked: valid.len(),
                    ..info
                }
            ),
            Err(EIO)
        );
    }
    #[test]
    fn bounded_ea_chain_random_and_entry_limit() {
        let mut random = 0x9f4d261723541234u64;
        let mut data = vec![0u8; 1024];
        for i in 0..10000 {
            for b in &mut data {
                random ^= random << 13;
                random ^= random >> 7;
                random ^= random << 17;
                *b = random as u8;
            }
            let raw = &data[..i % data.len()];
            let info = EaInfo {
                packed: (random & 65535) as usize,
                required: ((random >> 32) & 255) as usize,
                unpacked: raw.len(),
            };
            let _ = validate(raw, info);
            let _ = list(raw, info, None);
            let _ = get(raw, info, b"ff", None);
        }
        let names: Vec<_> = (0..ENTRY_MAX + 1)
            .map(|i| i.to_string().into_bytes())
            .collect();
        let entries: Vec<_> = names.iter().map(|n| (n.as_slice(), &b""[..], 0)).collect();
        let (raw, info) = fixture(&entries);
        assert_eq!(validate(&raw, info), Err(EOPNOTSUPP));
    }
    #[test]
    fn split_ea_runlist_requires_exact_vcn_sizes_and_disjoint_physical_ranges() {
        fn attr(vcn: u64, last: u64, alloc: u64, size: u64, init: u64, pair: &[u8]) -> Vec<u8> {
            let mut r = vec![0; 64 + pair.len()];
            r[8] = 1;
            r[16..24].copy_from_slice(&vcn.to_le_bytes());
            r[24..32].copy_from_slice(&last.to_le_bytes());
            r[32..34].copy_from_slice(&64u16.to_le_bytes());
            r[40..48].copy_from_slice(&alloc.to_le_bytes());
            r[48..56].copy_from_slice(&size.to_le_bytes());
            r[56..64].copy_from_slice(&init.to_le_bytes());
            r[64..].copy_from_slice(pair);
            r
        }
        fn a(r: &[u8]) -> Attr<'_> {
            Attr {
                kind: EA,
                raw: r,
                resident: false,
                named: false,
                flags: 0,
            }
        }
        let g = Geometry {
            volume_bytes: 4096 * 1000,
            sector: 512,
            cluster: 4096,
            record_size: 1024,
            mft_offset: 16384,
            serial: 1,
        };
        let info = EaInfo {
            packed: 0,
            required: 0,
            unpacked: 4456,
        };
        let first = attr(0, 0, 8192, 4456, 4456, &[0x11, 1, 50, 0]);
        let second = attr(1, 1, 0, 0, 0, &[0x21, 1, 0x90, 0x01, 0]);
        let mut map = EaRuns::new();
        assert_eq!(map.push(a(&first), g, 0, info), Ok(()));
        assert_eq!(map.push(a(&second), g, 1, info), Ok(()));
        assert_eq!(map.runs.covered, 8192);
        assert_eq!(map.runs.values[1].logical, 4096);
        assert_eq!(map.runs.values[1].disk, 400 * 4096);
        for bad in [
            attr(1, 1, 0, 0, 0, &[0x11, 1, 50, 0]),
            attr(2, 2, 0, 0, 0, &[0x21, 1, 0x90, 0x01, 0]),
            attr(1, 2, 0, 0, 0, &[0x21, 1, 0x90, 0x01, 0]),
            attr(1, 1, 0, 0, 0, &[0x01, 1, 0]),
            attr(1, 1, 0, 0, 0, &[0]),
        ] {
            let mut m = EaRuns::new();
            m.push(a(&first), g, 0, info).unwrap();
            assert!(m.push(a(&bad), g, u64_at(&bad, 16).unwrap(), info).is_err());
        }
        let short = attr(0, 0, 8192, 4456, 4455, &[0x11, 1, 50, 0]);
        assert!(EaRuns::new().push(a(&short), g, 0, info).is_err());
    }
}

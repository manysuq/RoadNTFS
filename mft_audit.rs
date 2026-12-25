// SPDX-License-Identifier: GPL-2.0-only
//! Transaction-local MFT record grouping. No persistent trust/cache of
//! ownership or references. Preserve the exact old-overlay/raw-record
//! semantics and validate every initialized record's USA and in-use
//! state, including bitmap-free records.
use super::*;

const BLOCK: usize = 4096;
#[derive(Clone, Copy)]
pub(super) enum OverlayMode {
    EntireZero,
    SignatureZero,
}

struct Group {
    logical: u64,
    overlaid: bool,
    raw_identity: *const u8,
}
impl Group {
    fn new() -> Self {
        Self {
            logical: u64::MAX,
            overlaid: false,
            raw_identity: core::ptr::null(),
        }
    }
    fn invalidate(&mut self) {
        self.logical = u64::MAX;
        self.raw_identity = core::ptr::null();
    }
    fn supported(v: &Volume, buf: &[u8]) -> bool {
        let rs = v.geometry.record_size;
        rs >= 1024
            && rs <= BLOCK
            && BLOCK % rs == 0
            && buf.len() == BLOCK
            && v.geometry.cluster >= 4096
    }
    // Return the offset of one record in a raw 4KiB MFT group. The
    // logical group index is the cache key, NOT physical address: even
    // malformed aliased logical runs cannot accidentally reuse altered
    // bytes from a different logical group. The mapped full block is
    // independently validated by mft_block(), as in old_record().
    fn load<'o>(
        &mut self,
        v: &Volume,
        ctx: *mut c_void,
        n: u64,
        buf: &mut [u8],
        overlay: impl FnOnce(u64) -> Res<Option<&'o [u8]>>,
    ) -> Res<usize> {
        if n >= v.records || !Self::supported(v, buf) {
            return Err(EINVAL);
        }
        let rs = v.geometry.record_size;
        let per = (BLOCK / rs) as u64;
        let group = n.checked_div(per).ok_or(EIO)?;
        let inner = usize::try_from(n % per)
            .map_err(|_| OVERFLOW)?
            .checked_mul(rs)
            .ok_or(OVERFLOW)?;
        if self.logical != group || self.raw_identity != buf.as_ptr() {
            // Failed reads cannot make the prior cached identity usable.
            self.invalidate();
            // A whole logical group may lie within one validated MFT
            // mapping run; decode only initialized records actually
            // requested by the caller, never trailing preallocation.
            let loc = mft_block(v, n)?;
            if loc.inner != inner {
                return Err(EUCLEAN);
            }
            if let Some(raw) = overlay(loc.disk)? {
                if raw.len() != BLOCK {
                    return Err(EINVAL);
                }
                buf.copy_from_slice(raw);
                self.overlaid = true;
            } else {
                disk_read(ctx, v.geometry.volume_bytes, loc.disk, buf)?;
                self.overlaid = false;
            }
            self.logical = group;
            self.raw_identity = buf.as_ptr();
        }
        Ok(inner)
    }
}

// Deliberately retain the distinction in the existing functions:
// raw_record_mode treats a zero FILE signature as ENOENT;
// old_record() of an explicit old journal overlay requires the complete
// record to be zero. Every nonzero signature goes through complete USA
// validation before inspecting flags/sequence.
fn decode(rec: &mut [u8], overlaid: bool, mode: OverlayMode) -> Res<&[u8]> {
    if if overlaid && matches!(mode, OverlayMode::EntireZero) {
        rec.iter().all(|b| *b == 0)
    } else {
        rec.get(..4) == Some(&[0, 0, 0, 0])
    } {
        return Err(ENOENT);
    }
    fixup(rec)?;
    if u16_at(rec, 22)? & 1 == 0 {
        return Err(ENOENT);
    }
    if u16_at(rec, 16)? == 0 {
        return Err(if overlaid && matches!(mode, OverlayMode::SignatureZero) {
            EUCLEAN
        } else {
            EIO
        });
    }
    Ok(rec)
}

// Ownership audit scans all initialized records in logical order.
// Decode each disjoint record in place exactly once. No on-stack
// allocation and no additional C scratch; the existing 4KiB audit
// buffer holds a raw group instead of only one record.
pub(super) struct SequentialMft {
    group: Group,
    next: u64,
}
impl SequentialMft {
    pub(super) fn new() -> Self {
        Self {
            group: Group::new(),
            next: 0,
        }
    }
    pub(super) fn next<'a, 'o>(
        &mut self,
        v: &Volume,
        ctx: *mut c_void,
        n: u64,
        buf: &'a mut [u8],
        mode: OverlayMode,
        overlay: impl FnOnce(u64) -> Res<Option<&'o [u8]>>,
        fallback: impl FnOnce(&'a mut [u8]) -> Res<&'a [u8]>,
    ) -> Res<&'a [u8]> {
        if n != self.next {
            return Err(EUCLEAN);
        }
        self.next = self.next.checked_add(1).ok_or(OVERFLOW)?;
        if !Group::supported(v, buf) {
            self.group.invalidate();
            return fallback(buf);
        }
        let at = self.group.load(v, ctx, n, buf, overlay)?;
        let end = at.checked_add(v.geometry.record_size).ok_or(OVERFLOW)?;
        decode(buf.get_mut(at..end).ok_or(EIO)?, self.group.overlaid, mode)
    }
}

// Index in-order proof can reference the same MFT block more than once.
// Keep a raw group in the existing audit block, and decode each record
// into separate bounded scratch. If the record does not fit the spare
// scratch (e.g. 2/4 KiB geometry), fall back to old_record exactly as
// before. Cache lifetime is only one full-tree traversal.
pub(super) struct ReferenceMft {
    group: Group,
}
impl ReferenceMft {
    pub(super) fn new() -> Self {
        Self {
            group: Group::new(),
        }
    }
    pub(super) fn record<'a, 'o>(
        &mut self,
        v: &Volume,
        ctx: *mut c_void,
        n: u64,
        raw: &'a mut [u8],
        decoded: &'a mut [u8],
        mode: OverlayMode,
        overlay: impl FnOnce(u64) -> Res<Option<&'o [u8]>>,
        fallback: impl FnOnce(&'a mut [u8]) -> Res<&'a [u8]>,
    ) -> Res<&'a [u8]> {
        if !Group::supported(v, raw) || decoded.len() < v.geometry.record_size {
            self.group.invalidate();
            return fallback(raw);
        }
        let at = self.group.load(v, ctx, n, raw, overlay)?;
        let rec = decoded.get_mut(..v.geometry.record_size).ok_or(EIO)?;
        rec.copy_from_slice(bytes(raw, at, v.geometry.record_size)?);
        decode(rec, self.group.overlaid, mode)
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn sequential_and_reference_match_every_raw_fixture_record() {
        let mut image = std::fs::read("images/good.img").unwrap();
        let ctx = (&mut image as *mut std::vec::Vec<u8>).cast::<c_void>();
        let mut raw = [0u8; BLOCK];
        let mut individual = [0u8; BLOCK];
        let v = Volume::open(ctx, image.len() as u64, &mut raw).unwrap();
        assert_eq!(v.geometry.record_size, 1024);
        assert!(Group::supported(&v, &raw));
        let mut seq = SequentialMft::new();
        for n in 0..v.records {
            let expected = v.raw_record(ctx, n, &mut individual);
            let got = seq.next(
                &v,
                ctx,
                n,
                &mut raw,
                OverlayMode::EntireZero,
                |_| Ok(None),
                |buf| v.raw_record(ctx, n, buf),
            );
            assert_eq!(got, expected, "record {n}");
        }
        assert_eq!(
            seq.next(
                &v,
                ctx,
                0,
                &mut raw,
                OverlayMode::EntireZero,
                |_| Ok(None),
                |buf| v.raw_record(ctx, 0, buf)
            ),
            Err(EUCLEAN)
        );
        let mut refs = ReferenceMft::new();
        let mut decoded = [0u8; 1024];
        for n in (0..v.records).rev().flat_map(|n| [n, n]) {
            let expected = v.raw_record(ctx, n, &mut individual);
            let got = refs.record(
                &v,
                ctx,
                n,
                &mut raw,
                &mut decoded,
                OverlayMode::EntireZero,
                |_| Ok(None),
                |buf| v.raw_record(ctx, n, buf),
            );
            assert_eq!(got, expected, "reference {n}");
        }
        // Force bounded fallback on an undersized extra scratch, followed
        // by a cache reload for the same logical group.
        for n in [0, 1, 0] {
            let expected = v.raw_record(ctx, n, &mut individual);
            let target = if n == 1 {
                &mut decoded[..512]
            } else {
                &mut decoded[..]
            };
            let got = refs.record(
                &v,
                ctx,
                n,
                &mut raw,
                target,
                OverlayMode::EntireZero,
                |_| Ok(None),
                |buf| v.raw_record(ctx, n, buf),
            );
            assert_eq!(got, expected);
        }
    }

    #[test]
    fn old_group_source_is_exact_and_never_uses_torn_live_sibling() {
        let mut image = std::fs::read("images/good.img").unwrap();
        let ctx = (&mut image as *mut std::vec::Vec<u8>).cast::<c_void>();
        let mut raw = [0u8; BLOCK];
        let mut individual = [0u8; BLOCK];
        let v = Volume::open(ctx, image.len() as u64, &mut raw).unwrap();
        let loc = mft_block(&v, 0).unwrap();
        assert_eq!(loc.inner, 0);
        let disk = loc.disk as usize;
        let old = image[disk..disk + BLOCK].to_vec();
        let expected = (0..4)
            .map(|n| v.raw_record(ctx, n, &mut individual).map(|r| r.to_vec()))
            .collect::<std::vec::Vec<_>>();
        // Corrupt every live USA, but require complete OLD group images.
        for i in 0..4 {
            image[disk + i * 1024 + 510] ^= 1;
        }
        let mut seq = SequentialMft::new();
        let mut loads = 0;
        for n in 0..4 {
            let got = seq.next(
                &v,
                ctx,
                n,
                &mut raw,
                OverlayMode::EntireZero,
                |physical| {
                    assert_eq!(physical, loc.disk);
                    loads += 1;
                    Ok(Some(&old[..]))
                },
                |_| panic!("fixture geometry must use grouping"),
            );
            assert_eq!(got.map(|r| r.to_vec()), expected[n as usize]);
        }
        assert_eq!(loads, 1);
        let mut refs = ReferenceMft::new();
        let mut decoded = [0u8; 1024];
        let mut loads = 0;
        for n in [3, 0, 1, 3, 2, 0] {
            let got = refs.record(
                &v,
                ctx,
                n,
                &mut raw,
                &mut decoded,
                OverlayMode::SignatureZero,
                |physical| {
                    assert_eq!(physical, loc.disk);
                    loads += 1;
                    Ok(Some(&old[..]))
                },
                |_| panic!("fixture geometry must use grouping"),
            );
            assert_eq!(got.map(|r| r.to_vec()), expected[n as usize]);
        }
        assert_eq!(loads, 1);
        assert!(v.raw_record(ctx, 1, &mut individual).is_err());
    }

    #[test]
    fn exact_zero_signature_semantics() {
        let mut r = [0u8; 1024];
        assert_eq!(decode(&mut r, false, OverlayMode::EntireZero), Err(ENOENT));
        assert_eq!(decode(&mut r, true, OverlayMode::EntireZero), Err(ENOENT));
        r[100] = 1;
        assert_eq!(decode(&mut r, false, OverlayMode::EntireZero), Err(ENOENT));
        assert!(decode(&mut r, true, OverlayMode::EntireZero).is_err());
        assert_ne!(decode(&mut r, true, OverlayMode::EntireZero), Err(ENOENT));
        assert_eq!(
            decode(&mut r, true, OverlayMode::SignatureZero),
            Err(ENOENT)
        );
    }
}

// SPDX-License-Identifier: GPL-2.0-only
// Ownership selectors name only original file/VCN coordinates. Origin spans
// below come from separately verified original native FILEs, never from D.
use super::compact_ownership::{Error, Map, PairEncoder, Span, K, N};

pub const ORIGIN_CAP: usize = 32;
#[derive(Clone, Copy)]
pub struct Basis<'a> {
    streams: [&'a [Span]; 2],
}

impl<'a> Basis<'a> {
    /// Structural validation, not a permission to write. A live filesystem
    /// must separately prove identities, flags, bitmap and unique ownership.
    pub fn new(volume_pages: u64, streams: [&'a [Span]; 2]) -> Result<Self, Error> {
        for (owner, &pages) in [N, K].iter().enumerate() {
            let entries = streams[owner];
            if entries.is_empty() || entries.len() > ORIGIN_CAP {
                return Err(Error::Capacity);
            }
            let mut cursor = 0usize;
            for (i, &span) in entries.iter().enumerate() {
                let physical_end = span
                    .lcn
                    .checked_add(span.pages as u64)
                    .ok_or(Error::Invalid)?;
                if span.vcn != cursor
                    || span.pages == 0
                    || span.lcn == 0
                    || physical_end > volume_pages
                    || physical_end > i64::MAX as u64
                {
                    return Err(Error::Invalid);
                }
                cursor = cursor.checked_add(span.pages).ok_or(Error::Invalid)?;
                if cursor > pages {
                    return Err(Error::Invalid);
                }
                for (other, ss) in streams[..=owner].iter().enumerate() {
                    let end = if other == owner { i } else { ss.len() };
                    for &old in &ss[..end] {
                        if old.lcn < physical_end && span.lcn < old.lcn + old.pages as u64 {
                            return Err(Error::Invalid);
                        }
                    }
                }
            }
            if cursor != pages {
                return Err(Error::Invalid);
            }
        }
        Ok(Self { streams })
    }

    fn resolve_origin(&self, o: usize, v: usize) -> Result<(u64, usize), Error> {
        let ss = self.streams.get(o).ok_or(Error::Invalid)?;
        let after = ss.partition_point(|s| s.vcn <= v);
        let s = ss
            .get(after.checked_sub(1).ok_or(Error::Invalid)?)
            .ok_or(Error::Invalid)?;
        let off = v - s.vcn;
        if off >= s.pages {
            return Err(Error::Invalid);
        }
        Ok((s.lcn + off as u64, s.pages - off))
    }

    pub fn piece(&self, map: &Map, o: usize, v: usize) -> Result<(u64, usize), Error> {
        let (origin, orig_vcn, until_owner_changes) = map.origin_piece(o, v)?;
        let (physical, until_origin_changes) = self.resolve_origin(origin, orig_vcn)?;
        Ok((physical, until_owner_changes.min(until_origin_changes)))
    }

    pub fn encode(
        &self,
        map: &Map,
        o: usize,
        out: &mut [u8],
        limit: usize,
    ) -> Result<(usize, usize), Error> {
        let mut e = PairEncoder::new(out, limit);
        self.visit(map, o, |s| e.emit(s))?;
        e.finish()
    }

    /// Check a supplied native affine run completely even when an initially
    /// adjacent physical pair is separated by origin or ownership boundaries.
    pub fn verify(
        &self,
        map: &Map,
        o: usize,
        mut v: usize,
        mut lcn: u64,
        mut n: usize,
    ) -> Result<(), Error> {
        if n == 0 {
            return Err(Error::Invalid);
        }
        while n != 0 {
            let (want, lim) = self.piece(map, o, v)?;
            if want != lcn {
                return Err(Error::Invalid);
            }
            let k = n.min(lim);
            v = v.checked_add(k).ok_or(Error::Invalid)?;
            lcn = lcn.checked_add(k as u64).ok_or(Error::Invalid)?;
            n -= k;
        }
        Ok(())
    }

    /// Canonical native mapping runs after composing TWO kinds of boundaries:
    /// owner exchange and original fragmentation. Complete EOF is mandatory.
    pub fn visit<F>(&self, map: &Map, o: usize, mut emit: F) -> Result<usize, Error>
    where
        F: FnMut(Span) -> Result<(), Error>,
    {
        let end = *[N, K].get(o).ok_or(Error::Invalid)?;
        let mut v = 0;
        let mut count = 0;
        while v < end {
            let from = v;
            let (lcn, n) = self.piece(map, o, v)?;
            v += n;
            while v < end {
                let (next, count) = self.piece(map, o, v)?;
                if next != lcn + (v - from) as u64 {
                    break;
                }
                v += count;
            }
            emit(Span {
                vcn: from,
                lcn,
                pages: v - from,
            })?;
            count += 1;
        }
        if v != end {
            return Err(Error::Invalid);
        }
        Ok(count)
    }
}

#[cfg(test)]
mod tests {
    use super::super::compact_ownership::FREE;
    use super::*;
    fn span(vcn: usize, lcn: u64, pages: usize) -> Span {
        Span { vcn, lcn, pages }
    }
    #[test]
    fn native_and_owner_breakpoints_cover_every_page() {
        for cut in [1, 2, 16, 63, 512, 2048, N - 1] {
            let t = [span(0, 2000, cut), span(cut, 12000, N - cut)];
            let r = [span(0, 150, 16), span(16, 19000, K - 16)];
            let b = Basis::new(20000, [&t, &r]).unwrap();
            let mut m = Map::new([FREE; K]).unwrap();
            for batch in [[0, 511, 512, 2048], [0, 63, 64, 2048], [1, 62, 2047, N - 1]] {
                m = m.candidate(&batch.map(|v| v as u16)).unwrap();
                for (o, lim) in [(0, N), (1, K)] {
                    let mut v = 0;
                    b.visit(&m, o, |z| {
                        assert_eq!(v, z.vcn);
                        for j in 0..z.pages {
                            let (who, q, _) = m.origin_piece(o, v + j)?;
                            let (truth, _) = b.resolve_origin(who, q)?;
                            assert_eq!(truth, z.lcn + j as u64);
                        }
                        b.verify(&m, o, v, z.lcn, z.pages)?;
                        v += z.pages;
                        Ok(())
                    })
                    .unwrap();
                    assert_eq!(v, lim);
                    let mut dst = [0; 512];
                    let (n, k) = b.encode(&m, o, &mut dst, 32).unwrap();
                    assert!(n > 1 && k > 1 && k <= 32 && dst[n - 1] == 0);
                }
            }
        }
    }
    #[test]
    fn adjacent_native_origins_encode_one_canonical_span() {
        let t = [span(0, 300, 511), span(511, 811, N - 511)];
        let r = [span(0, 101, K)];
        let m = Map::new([FREE; K]).unwrap();
        let b = Basis::new(5000, [&t, &r]).unwrap();
        assert_eq!(
            b.visit(&m, 0, |s| {
                assert_eq!(s, span(0, 300, N));
                Ok(())
            })
            .unwrap(),
            1
        );
        assert!(b.verify(&m, 0, 510, 810, 3).is_ok());
    }
}

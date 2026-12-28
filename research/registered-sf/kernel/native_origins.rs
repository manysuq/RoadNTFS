// SPDX-License-Identifier: GPL-2.0-only
// Ownership selectors name only original file/VCN coordinates. Origin spans
// below come from separately verified original native FILEs, never from D.
use super::compact_ownership::{Error, WindowMap as Map, PairEncoder, Span, K, N};

pub const ORIGIN_CAP: usize = 32;
#[derive(Clone, Copy)]
pub struct Basis<'a> {
    pub dims:[usize;2],
    streams: [&'a [Span]; 2],
}

impl<'a> Basis<'a> {
    /// Structural validation, not a permission to write. A live filesystem
    /// must separately prove identities, flags, bitmap and unique ownership.
    pub fn new(volume_pages: u64, dims:[usize;2], streams: [&'a [Span]; 2]) -> Result<Self, Error> {
        for (owner, &pages) in dims.iter().enumerate() {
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
        Ok(Self { dims,streams })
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
        let end = *self.dims.get(o).ok_or(Error::Invalid)?;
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
    use super::*;
    fn s(vcn: usize,lcn:u64,pages:usize)->Span{Span{vcn,lcn,pages}}
    #[test]
    fn relative_windows_and_real_fragment_boundaries_are_independent() {
        for (n,k,at) in [(31,3,14),(1537,47,303),(4099,83,583)] {
            let t=[s(0,8000,at+1),s(at+1,20000,n-at-1)];
            let r=[s(0,400,k/2),s(k/2,36000,k-k/2)];
            let b=Basis::new(50000,[n,k],[&t,&r]).unwrap();
            let x=Map::parse(&[0;512],[n,k]).unwrap();
            let updated=x.proposed(at,k).unwrap();let m=Map::parse(&updated,[n,k]).unwrap();
            x.relation(&m).unwrap();
            for(o,lim)in [(0,n),(1,k)]{
                let mut v=0;
                b.visit(&m,o,|span|{
                    assert_eq!(span.vcn,v);
                    for i in v..v+span.pages {
                        let(src,q)=if o==1{(0,at+i)}else if i>=at&&i<at+k{(1,i-at)}else{(0,i)};
                        let physical=if src==0{
                            if q<at+1{8000+q}else{20000+q-at-1}
                        }else if q<k/2{400+q}else{36000+q-k/2};
                        assert_eq!(span.lcn+(i-v) as u64,physical as u64);
                    }
                    b.verify(&m,o,v,span.lcn,span.pages)?;v+=span.pages;Ok(())
                }).unwrap();
                assert_eq!(v,lim);let mut wire=[0;512];let(nbytes,nruns)=b.encode(&m,o,&mut wire,32).unwrap();
                assert!(nruns>=2);assert_eq!(wire[nbytes-1],0);
            }
        }
    }
}

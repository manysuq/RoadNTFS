// SPDX-License-Identifier: GPL-2.0-only
// Bounded hot-cluster exchange. No allocation, no I/O, no disk pointers
// in the slot table. Both original cluster extents are trusted arguments.
pub const N: usize = 4096;
pub const K: usize = 64;
pub const FREE: u16 = 0xffff;
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Error {
    Invalid,
    Capacity,
}
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Map {
    pub slots: [u16; K],
    sorted: [(u16, u16); K],
}
impl Map {
    pub fn new(slots: [u16; K]) -> Result<Self, Error> {
        let mut sorted = [(FREE, FREE); K];
        for (j, &v) in slots.iter().enumerate() {
            if v != FREE && usize::from(v) >= N {
                return Err(Error::Invalid);
            }
            sorted[j] = (v, j as u16);
        }
        sorted.sort_unstable();
        for x in sorted.windows(2) {
            if x[0].0 != FREE && x[0].0 == x[1].0 {
                return Err(Error::Invalid);
            }
        }
        Ok(Self { slots, sorted })
    }
    pub fn slot(&self, v: u16) -> Option<usize> {
        if usize::from(v) >= N {
            return None;
        }
        self.sorted
            .binary_search_by_key(&v, |x| x.0)
            .ok()
            .map(|i| self.sorted[i].1 as usize)
    }
    pub fn candidate(&self, changed: &[u16]) -> Result<Self, Error> {
        if changed.is_empty()
            || changed.iter().any(|v| usize::from(*v) >= N)
            || changed.windows(2).any(|p| p[0] >= p[1])
        {
            return Err(Error::Invalid);
        }
        let mut result = self.slots;
        let mut j = 0;
        for &v in changed {
            if let Some(old) = self.slot(v) {
                result[old] = FREE;
                continue;
            }
            // Inspect only original free slots: a slot released within this
            // operation is still the predecessor's selected DATA until fsync.
            while j < K && self.slots[j] != FREE {
                j += 1;
            }
            if j == K {
                return Err(Error::Capacity);
            }
            result[j] = v;
            j += 1;
        }
        Self::new(result)
    }
    pub fn phys(&self, owner: usize, v: usize, base: [u64; 2]) -> Result<u64, Error> {
        if base[0] == 0
            || base[1] == 0
            || base[0] > i64::MAX as u64 - N as u64
            || base[1] > i64::MAX as u64 - K as u64
            || !(base[0] + N as u64 <= base[1] || base[1] + K as u64 <= base[0])
        {
            return Err(Error::Invalid);
        }
        match owner {
            0 if v < N => Ok(self
                .slot(v as u16)
                .map_or(base[0] + v as u64, |j| base[1] + j as u64)),
            1 if v < K => Ok(if self.slots[v] == FREE {
                base[1] + v as u64
            } else {
                base[0] + u64::from(self.slots[v])
            }),
            _ => Err(Error::Invalid),
        }
    }
    pub fn encode(
        &self,
        owner: usize,
        base: [u64; 2],
        out: &mut [u8],
        limit: usize,
    ) -> Result<(usize, usize), Error> {
        let mut encoder = PairEncoder::new(out, limit);
        for span in self.spans(owner, base)? {
            encoder.emit(span)?;
        }
        encoder.finish()
    }
}

/// All coordinates are in native clusters. The current enrollment uses 4 KiB.
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
#[repr(C)]
pub struct Span {
    pub vcn: usize,
    pub lcn: u64,
    pub pages: usize,
}
/// Bounded canonical mapping-pair writer, shared by single- and multi-extent
/// origins. It does not own, validate or submit disk addresses.
pub struct PairEncoder<'a> {
    out: &'a mut [u8],
    limit: usize,
    pos: usize,
    runs: usize,
    last: i64,
}
impl<'a> PairEncoder<'a> {
    pub fn new(out: &'a mut [u8], limit: usize) -> Self {
        Self {
            out,
            limit,
            pos: 0,
            runs: 0,
            last: 0,
        }
    }
    fn width(x: i64) -> usize {
        let v = x.to_le_bytes();
        let mut n = 8;
        while n > 1
            && ((v[n - 1] == 0 && v[n - 2] & 128 == 0) || (v[n - 1] == 255 && v[n - 2] & 128 != 0))
        {
            n -= 1;
        }
        n
    }
    pub fn emit(&mut self, s: Span) -> Result<(), Error> {
        if self.runs >= self.limit {
            return Err(Error::Capacity);
        }
        let len = i64::try_from(s.pages).map_err(|_| Error::Invalid)?;
        let l = i64::try_from(s.lcn).map_err(|_| Error::Invalid)?;
        if len == 0 || l <= 0 {
            return Err(Error::Invalid);
        }
        let d = l.checked_sub(self.last).ok_or(Error::Invalid)?;
        let (ls, ds) = (Self::width(len), Self::width(d));
        let end = self.pos.checked_add(1 + ls + ds).ok_or(Error::Capacity)?;
        let b = self.out.get_mut(self.pos..end).ok_or(Error::Capacity)?;
        b[0] = (ls | ds << 4) as u8;
        b[1..1 + ls].copy_from_slice(&len.to_le_bytes()[..ls]);
        b[1 + ls..].copy_from_slice(&d.to_le_bytes()[..ds]);
        self.last = l;
        self.pos = end;
        self.runs += 1;
        Ok(())
    }
    pub fn finish(self) -> Result<(usize, usize), Error> {
        *self.out.get_mut(self.pos).ok_or(Error::Capacity)? = 0;
        Ok((self.pos + 1, self.runs))
    }
}
pub struct Spans<'a> {
    map: &'a Map,
    owner: usize,
    base: [u64; 2],
    pos: usize,
    end: usize,
}
impl Map {
    pub fn spans(&self, owner: usize, base: [u64; 2]) -> Result<Spans<'_>, Error> {
        self.phys(owner, 0, base)?; // complete checked domain, including touching/nonoverlap
        Ok(Spans {
            map: self,
            owner,
            base,
            pos: 0,
            end: if owner == 0 { N } else { K },
        })
    }
}
impl Map {
    // The safe ownership transformation is in logical coordinates of the
    // two original native files, independent of how each was allocated.
    pub fn origin_piece(&self, owner: usize, v: usize) -> Result<(usize, usize, usize), Error> {
        let end = *[N, K].get(owner).ok_or(Error::Invalid)?;
        if v >= end {
            return Err(Error::Invalid);
        }
        Ok(self.origin_piece_bounded(owner, v, end))
    }
    fn origin_piece_bounded(&self, owner: usize, v: usize, end: usize) -> (usize, usize, usize) {
        if owner == 0 {
            let k = self.sorted.partition_point(|x| usize::from(x.0) < v);
            if let Some(&(q, j)) = self.sorted.get(k) {
                if usize::from(q) == v {
                    return (1, usize::from(j), 1);
                }
                if q != FREE {
                    return (0, v, usize::from(q) - v);
                }
            }
            (0, v, end - v)
        } else {
            let q = self.slots[v];
            if q != FREE {
                return (0, usize::from(q), 1);
            }
            let n = self.slots[v + 1..]
                .iter()
                .position(|q| *q != FREE)
                .map(|x| x + 1)
                .unwrap_or(end - v);
            (1, v, n)
        }
    }
}
impl<'a> Spans<'a> {
    fn piece(&self, v: usize) -> (u64, usize) {
        let (o, at, n) = self.map.origin_piece_bounded(self.owner, v, self.end);
        (self.base[o] + at as u64, n)
    }
    pub fn verifier(self) -> Verifier<'a> {
        Verifier {
            spans: self,
            pending: None,
            consumed: 0,
            valid: true,
        }
    }
}
impl Iterator for Spans<'_> {
    type Item = Span;
    fn next(&mut self) -> Option<Span> {
        if self.pos == self.end {
            return None;
        }
        let v = self.pos;
        let (start, n) = self.piece(v);
        self.pos += n;
        while self.pos < self.end {
            let (addr, n) = self.piece(self.pos);
            if addr != start + (self.pos - v) as u64 {
                break;
            }
            self.pos += n;
        }
        Some(Span {
            vcn: v,
            lcn: start,
            pages: self.pos - v,
        })
    }
}
/// Stream equivalence with the complete native parser result, including
/// native subdivisions inside affine spans. No sampling.
pub struct Verifier<'a> {
    spans: Spans<'a>,
    pending: Option<Span>,
    consumed: usize,
    valid: bool,
}
impl Verifier<'_> {
    pub fn consume(&mut self, vcn: usize, mut lcn: u64, mut pages: usize) -> Result<(), Error> {
        if !self.valid
            || pages == 0
            || vcn != self.consumed
            || pages > self.spans.end - self.consumed
        {
            self.valid = false;
            return Err(Error::Invalid);
        }
        while pages > 0 {
            let Some(mut item) = self.pending.take().or_else(|| self.spans.next()) else {
                self.valid = false;
                return Err(Error::Invalid);
            };
            if item.vcn != self.consumed || item.lcn != lcn {
                self.valid = false;
                return Err(Error::Invalid);
            }
            let n = pages.min(item.pages);
            self.consumed += n;
            pages -= n;
            lcn += n as u64;
            if n < item.pages {
                item.vcn += n;
                item.lcn += n as u64;
                item.pages -= n;
                self.pending = Some(item);
            }
        }
        Ok(())
    }
    pub fn finish(self) -> Result<(), Error> {
        if self.valid && self.consumed == self.spans.end && self.pending.is_none() {
            Ok(())
        } else {
            Err(Error::Invalid)
        }
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    use std::collections::BTreeSet;
    fn partition(m: &Map, b: [u64; 2]) -> (BTreeSet<u64>, BTreeSet<u64>) {
        let t = (0..N)
            .map(|v| m.phys(0, v, b).unwrap())
            .collect::<BTreeSet<_>>();
        let r = (0..K)
            .map(|v| m.phys(1, v, b).unwrap())
            .collect::<BTreeSet<_>>();
        assert_eq!((t.len(), r.len()), (N, K));
        assert!(t.is_disjoint(&r));
        assert_eq!(
            t.union(&r).copied().collect::<BTreeSet<_>>(),
            (b[0]..b[0] + N as u64)
                .chain(b[1]..b[1] + K as u64)
                .collect()
        );
        (t, r)
    }
    #[test]
    fn exchange_keeps_current_data_immutable_until_publish() {
        for b in [[19000, 92], [16, 27000]] {
            let mut m = Map::new([FREE; K]).unwrap();
            let mut state = 1u32;
            for _ in 0..200 {
                state = state.wrapping_mul(1664525).wrapping_add(1013904223);
                let mut edit = vec![
                    (state % 113) as u16,
                    (state.rotate_left(7) % 113) as u16,
                    (state.rotate_left(15) % 113) as u16,
                ];
                edit.sort_unstable();
                edit.dedup();
                let cur = partition(&m, b);
                if let Ok(next) = m.candidate(&edit) {
                    partition(&next, b);
                    for i in 0..N {
                        let a = m.phys(0, i, b).unwrap();
                        let x = next.phys(0, i, b).unwrap();
                        if edit.contains(&(i as u16)) {
                            assert_ne!(a, x);
                            assert!(cur.1.contains(&x));
                        } else {
                            assert_eq!(a, x);
                        }
                    }
                    m = next;
                }
            }
        }
    }
    #[test]
    fn no_recycle_inside_same_publication() {
        let mut s = [FREE; K];
        for (i, v) in s.iter_mut().enumerate() {
            *v = i as u16;
        }
        let m = Map::new(s).unwrap();
        assert_eq!(m.candidate(&[0, 100]), Err(Error::Capacity));
        let a = m.candidate(&[0]).unwrap();
        assert!(a.candidate(&[100]).is_ok());
        assert_eq!(a.candidate(&[4, 4]), Err(Error::Invalid));
        assert_eq!(a.candidate(&[4096]), Err(Error::Invalid));
    }
    #[test]
    fn bytes_and_run_cap() {
        let m = Map::new([FREE; K]).unwrap();
        let n = m.candidate(&[17, 3000]).unwrap();
        let mut tmp = [0u8; 1024];
        assert_eq!(n.encode(0, [1000, 7000], &mut tmp, 32).unwrap().1, 5);
        assert_eq!(n.encode(1, [1000, 7000], &mut tmp, 32).unwrap().1, 3);
        assert_eq!(n.encode(0, [1000, 7000], &mut tmp, 4), Err(Error::Capacity));
        assert_eq!(
            n.encode(0, [1000, 7000], &mut tmp[..1], 32),
            Err(Error::Capacity)
        );
        assert_eq!(n.encode(0, [1000, 1200], &mut tmp, 32), Err(Error::Invalid));
    }
}

#[cfg(test)]
mod exact_span_tests {
    use super::*;
    fn pagewise(m: &Map, o: usize, b: [u64; 2]) -> Vec<Span> {
        let mut out: Vec<Span> = Vec::new();
        for v in 0..[N, K][o] {
            let l = m.phys(o, v, b).unwrap();
            match out.last_mut() {
                Some(r) if r.lcn + r.pages as u64 == l => r.pages += 1,
                _ => out.push(Span {
                    vcn: v,
                    lcn: l,
                    pages: 1,
                }),
            }
        }
        out
    }
    fn decode(b: &[u8]) -> Vec<Span> {
        let mut result = Vec::new();
        let mut at = 0;
        let mut v = 0usize;
        let mut l = 0i64;
        while b[at] != 0 {
            let tag = b[at];
            at += 1;
            let w = (tag & 15) as usize;
            let sign = (tag >> 4) as usize;
            let mut u = [0u8; 8];
            u[..w].copy_from_slice(&b[at..at + w]);
            at += w;
            let n = u64::from_le_bytes(u) as usize;
            let mut d = if b[at + sign - 1] & 128 != 0 {
                [255u8; 8]
            } else {
                [0u8; 8]
            };
            d[..sign].copy_from_slice(&b[at..at + sign]);
            at += sign;
            l += i64::from_le_bytes(d);
            result.push(Span {
                vcn: v,
                lcn: u64::try_from(l).unwrap(),
                pages: n,
            });
            v += n;
        }
        assert_eq!(at + 1, b.len());
        result
    }
    fn compare(m: &Map, b: [u64; 2]) {
        for o in 0..=1 {
            let reference = pagewise(m, o, b);
            let actual: Vec<_> = m.spans(o, b).unwrap().collect();
            assert_eq!(actual, reference);
            let mut dst = [0u8; 2048];
            let (n, nr) = m.encode(o, b, &mut dst, 2 * K + 1).unwrap();
            assert_eq!(decode(&dst[..n]), reference);
            assert_eq!(nr, reference.len());
            let mut v = m.spans(o, b).unwrap().verifier();
            for run in &reference {
                let mut at = 0;
                while at < run.pages {
                    let k = (1 + ((run.vcn + 3 * at) % 17)).min(run.pages - at);
                    v.consume(run.vcn + at, run.lcn + at as u64, k).unwrap();
                    at += k;
                }
            }
            v.finish().unwrap();
        }
    }
    #[test]
    fn exact_complete_native_mappings() {
        // Include both orders, directly touching native extents, first/last
        // slots, repeated edits, a completely full table and jumps from
        // original to reserve which happen still to be physically contiguous.
        for b in [[17, 17 + N as u64], [65, 1], [8313, 19], [91, 20890]] {
            let mut slots = [FREE; K];
            let bounds = [0, 1, 2, 63, 64, 127, 128, 4094, 4095];
            for (j, &v) in bounds.iter().enumerate() {
                slots[j] = v;
                compare(&Map::new(slots).unwrap(), b);
            }
            for (j, x) in slots.iter_mut().enumerate() {
                *x = (N - 1 - j) as u16;
            }
            compare(&Map::new(slots).unwrap(), b);
            for shape in 0..96 {
                let mut a = [FREE; K];
                for j in 0..K {
                    if (j * 17 + shape * 7) % 7 < (shape % 8) {
                        a[(j * 19 + shape) % K] = ((j * 251 + shape * 31) % N) as u16;
                    }
                }
                compare(&Map::new(a).unwrap(), b);
            }
        }
    }
}

#[path="window_ownership.rs"] mod window;
pub struct WindowMap(window::Window,bool);
#[repr(C)]
pub struct PlanWorkspace{pub old:WindowMap,pub trial:WindowMap,pub replay:WindowMap}
impl WindowMap {
 pub fn parse(b:&[u8;512],dims:[usize;2],tail:bool)->Result<Self,Error>{
  let g=window::Geometry::new(dims[0],dims[1]).map_err(werr)?;{let m=window::Window::decode(g,b).map_err(werr)?;if tail{m.tail_pair().map_err(werr)?;}Ok(Self(m,tail))}}
 pub fn origin_piece(&self,o:usize,v:usize)->Result<(usize,usize,usize),Error>{self.0.origin_piece(o,v).map_err(werr)}
 pub fn relation(&self,n:&Self)->Result<(),Error>{if self.1!=n.1{return Err(Error::Invalid);}self.0.relation_with_tail(&n.0,self.1).map_err(werr)}
 pub fn proposed(&self,v:usize,n:usize)->Result<[u8;512],Error>{(if self.1{self.0.exchange_matched_tail(v,n)}else{self.0.exchange(v,n)}).map(|p|p.encode()).map_err(werr)}
 pub fn parse_into(&mut self,b:&[u8;512],dims:[usize;2],tail:bool)->Result<(),Error>{
  let g=window::Geometry::new(dims[0],dims[1]).map_err(werr)?;window::Window::decode_into(g,b,&mut self.0).map_err(werr)?;
  if tail{self.0.tail_pair().map_err(werr)?;}self.1=tail;Ok(())
 }
 pub fn propose_into(&self,v:usize,n:usize,q:usize,out:&mut Self)->Result<(),Error>{self.0.exchange_into(v,n,q,self.1,true,&mut out.0).map_err(werr)?;out.1=self.1;Ok(())}
 pub fn relation_into(&self,n:&Self,tmp:&mut Self)->Result<(),Error>{if self.1!=n.1{return Err(Error::Invalid);}self.0.relation_into(&n.0,self.1,&mut tmp.0).map_err(werr)}
 pub fn encode_into(&self,out:&mut [u8;512]){self.0.encode_into(out)}
 pub fn relative_runs(&self)->usize{self.0.run_count()}
 pub fn reserve_code(&self,code:usize)->Option<usize>{self.0.locate(1,code)}

}
fn werr(e:window::Error)->Error{match e{window::Error::Capacity=>Error::Capacity,_=>Error::Invalid}}

// SPDX-License-Identifier: GPL-2.0-only
// Relative-coordinate two-owner permutation. Never stores arbitrary LBAs.
pub const N: usize = 4096;
pub const K: usize = 64;
pub const MAX: usize = 32;
pub const W: usize = 512;
const L: [usize; 2] = [N, K];
#[derive(Clone, Copy, PartialEq, Eq, Default, Debug)]
pub struct Segment {
    pub src: u16,
    pub n: u16,
}
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Map {
    ss: [[Segment; MAX]; 2],
    nr: [u8; 2],
}
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Error {
    Invalid,
    Capacity,
}
type R<T> = Result<T, Error>;
impl Map {
    fn blank() -> Self {
        Self {
            ss: [[Segment::default(); MAX]; 2],
            nr: [0; 2],
        }
    }
    pub fn seed() -> Self {
        let mut s = Self::blank();
        s.ss[0][0] = Segment {
            src: 0,
            n: N as u16,
        };
        s.ss[1][0] = Segment {
            src: N as u16,
            n: K as u16,
        };
        s.nr = [1, 1];
        s
    }
    pub fn spans(&self, o: usize) -> &[Segment] {
        &self.ss[o][..self.nr[o] as usize]
    }
    fn add(&mut self, o: usize, start: u16, n: u16) -> R<()> {
        let a = usize::from(start);
        let z = a + usize::from(n);
        if n == 0 || z > N + K || (a < N && z > N) {
            return Err(Error::Invalid);
        }
        let i = self.nr[o] as usize;
        if i > 0 {
            let s = &mut self.ss[o][i - 1];
            if usize::from(s.src) + usize::from(s.n) == a && (a < N) == (usize::from(s.src) < N) {
                s.n = s.n.checked_add(n).ok_or(Error::Invalid)?;
                return Ok(());
            }
        }
        if i == MAX {
            return Err(Error::Capacity);
        }
        self.ss[o][i] = Segment { src: start, n };
        self.nr[o] += 1;
        Ok(())
    }
    pub fn view(&self, o: usize, v: usize) -> R<(u16, usize)> {
        if o > 1 || v >= L[o] {
            return Err(Error::Invalid);
        }
        let mut at = 0;
        for s in self.spans(o) {
            let end = at + usize::from(s.n);
            if v < end {
                return Ok((s.src + (v - at) as u16, end - v));
            }
            at = end;
        }
        Err(Error::Invalid)
    }
    pub fn check(&self) -> R<()> {
        for (o, &pages) in L.iter().enumerate() {
            if usize::from(self.nr[o]) > MAX
                || self
                    .spans(o)
                    .iter()
                    .map(|s| usize::from(s.n))
                    .sum::<usize>()
                    != pages
            {
                return Err(Error::Invalid);
            }
            for (i, s) in self.spans(o).iter().enumerate() {
                let a = usize::from(s.src);
                let e = a + usize::from(s.n);
                if s.n == 0 || e > N + K || (a < N && e > N) {
                    return Err(Error::Invalid);
                }
                for p in (0..=o).flat_map(|u| {
                    self.spans(u)[..if u == o { i } else { usize::from(self.nr[u]) }].iter()
                }) {
                    let b = usize::from(p.src);
                    if a < b + usize::from(p.n) && b < e {
                        return Err(Error::Invalid);
                    }
                }
            }
        }
        Ok(())
    }
    pub fn parse(b: &[u8; W]) -> R<Self> {
        if b.iter().all(|n| *n == 0) {
            return Ok(Self::seed());
        }
        if &b[..4] != b"PM01" || b[6] != 0 || b[7] != 0 {
            return Err(Error::Invalid);
        }
        let mut m = Self::blank();
        let mut at = 8;
        for o in 0..2 {
            let nr = usize::from(b[4 + o]);
            if !(1..=MAX).contains(&nr) {
                return Err(Error::Invalid);
            }
            for _ in 0..nr {
                let a = u16::from_le_bytes([b[at], b[at + 1]]);
                let n = u16::from_le_bytes([b[at + 2], b[at + 3]]);
                m.add(o, a, n)?;
                at += 4;
            }
            if m.nr[o] as usize != nr {
                return Err(Error::Invalid);
            }
        }
        if b[at..].iter().any(|x| *x != 0) || m == Self::seed() {
            return Err(Error::Invalid);
        }
        m.check()?;
        Ok(m)
    }
    pub fn wire(&self) -> [u8; W] {
        let mut b = [0; W];
        if *self == Self::seed() {
            return b;
        }
        b[..4].copy_from_slice(b"PM01");
        b[4..6].copy_from_slice(&self.nr);
        let mut at = 8;
        for o in 0..2 {
            for s in self.spans(o) {
                b[at..at + 2].copy_from_slice(&s.src.to_le_bytes());
                b[at + 2..at + 4].copy_from_slice(&s.n.to_le_bytes());
                at += 4;
            }
        }
        b
    }
    fn rebuild(&self, o: usize, changes: &[(u16, u16)], out: &mut Self) -> R<()> {
        let mut k = 0;
        let mut pos = 0usize;
        for s in self.spans(o) {
            let end = pos + usize::from(s.n);
            let mut q = pos;
            while k < changes.len() && usize::from(changes[k].0) < end {
                let t = usize::from(changes[k].0);
                if t < q {
                    return Err(Error::Invalid);
                }
                if t > q {
                    out.add(o, s.src + (q - pos) as u16, (t - q) as u16)?;
                }
                out.add(o, changes[k].1, 1)?;
                q = t + 1;
                k += 1;
            }
            if q < end {
                out.add(o, s.src + (q - pos) as u16, (end - q) as u16)?;
            }
            pos = end;
        }
        if pos != L[o] || k != changes.len() {
            return Err(Error::Invalid);
        }
        Ok(())
    }
    pub fn candidate(&self, dirty: &[u16]) -> R<Self> {
        if dirty.is_empty()
            || dirty.windows(2).any(|p| p[0] >= p[1])
            || usize::from(*dirty.last().unwrap()) >= N
        {
            return Err(Error::Invalid);
        }
        if dirty.len() > K {
            return Err(Error::Capacity);
        }
        let mut used = 0u64;
        let mut tq = [(0u16, 0u16); K];
        let mut rq = tq;
        let mut qq = [0u16; K];
        for (j, s) in qq.iter_mut().enumerate() {
            *s = self.view(1, j)?.0;
        }
        // Reserve return-home candidates first, so an earlier edit cannot steal
        // a later edit's exact home. Remaining edits take increasing unused j.
        let mut picked = [K as u8; K];
        for (i, &v) in dirty.iter().enumerate() {
            if let Some(j) = qq.iter().position(|x| *x == v) {
                picked[i] = j as u8;
                used |= 1u64 << j;
            }
        }
        for (i, &v) in dirty.iter().enumerate() {
            let j = if usize::from(picked[i]) < K {
                usize::from(picked[i])
            } else {
                let j = (!used).trailing_zeros() as usize;
                if j >= K {
                    return Err(Error::Capacity);
                }
                used |= 1u64 << j;
                j
            };
            tq[i] = (v, qq[j]);
            rq[i] = (j as u16, self.view(0, usize::from(v))?.0);
        }
        rq[..dirty.len()].sort_unstable();
        let mut m = Self::blank();
        self.rebuild(0, &tq[..dirty.len()], &mut m)?;
        self.rebuild(1, &rq[..dirty.len()], &mut m)?;
        m.check()?;
        Ok(m)
    }
    pub fn exact_successor(&self, next: &Self) -> R<()> {
        let mut edited = [0u16; K];
        let mut n = 0;
        let mut v = 0;
        while v < N {
            let (a, x) = self.view(0, v)?;
            let (b, y) = next.view(0, v)?;
            let count = x.min(y);
            if a != b {
                if count > K - n {
                    return Err(Error::Invalid);
                }
                for d in 0..count {
                    edited[n] = (v + d) as u16;
                    n += 1;
                }
            }
            v += count;
        }
        if n == 0 || *next != self.candidate(&edited[..n])? {
            return Err(Error::Invalid);
        }
        Ok(())
    }
    pub fn phys(&self, o: usize, v: usize, base: [u64; 2]) -> R<u64> {
        if base[0] == 0
            || base[1] == 0
            || base[0] > i64::MAX as u64 - N as u64
            || base[1] > i64::MAX as u64 - K as u64
            || !(base[0] + N as u64 <= base[1] || base[1] + K as u64 <= base[0])
        {
            return Err(Error::Invalid);
        }
        let (code, _) = self.view(o, v)?;
        let c = u64::from(code);
        Ok(if c < N as u64 {
            base[0] + c
        } else {
            base[1] + (c - N as u64)
        })
    }
    pub fn encode(
        &self,
        o: usize,
        base: [u64; 2],
        out: &mut [u8],
        limit: usize,
    ) -> R<(usize, usize)> {
        if o > 1 {
            return Err(Error::Invalid);
        }
        let mut v = 0;
        let mut at = 0;
        let mut nr = 0;
        let mut last = 0i64;
        while v < L[o] {
            let first = self.phys(o, v, base)?;
            let start = v;
            v += self.view(o, v)?.1;
            while v < L[o] && self.phys(o, v, base)? == first + (v - start) as u64 {
                v += self.view(o, v)?.1;
            }
            nr += 1;
            if nr > limit {
                return Err(Error::Capacity);
            }
            let l = (v - start) as i64;
            let delta = first as i64 - last;
            last = first as i64;
            let width = |x: i64| {
                let v = x.to_le_bytes();
                let mut n = 8;
                while n > 1
                    && ((v[n - 1] == 0 && v[n - 2] & 128 == 0)
                        || (v[n - 1] == 255 && v[n - 2] & 128 != 0))
                {
                    n -= 1;
                }
                n
            };
            let (a, b) = (width(l), width(delta));
            let q = out.get_mut(at..at + 1 + a + b).ok_or(Error::Capacity)?;
            q[0] = (a | b << 4) as u8;
            q[1..1 + a].copy_from_slice(&l.to_le_bytes()[..a]);
            q[1 + a..].copy_from_slice(&delta.to_le_bytes()[..b]);
            at += 1 + a + b;
        }
        *out.get_mut(at).ok_or(Error::Capacity)? = 0;
        Ok((at + 1, nr))
    }
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn sequential_in_both_directions() {
        let mut p: Vec<u64> = (0..N + K).map(|i| i as u64).collect();
        let mut target = p[..N].to_vec();
        let mut m = Map::seed();
        let mut peak = [0, 0];
        for turn in 0..2 {
            for i in 0..N / 2 {
                let v = if turn == 0 { 2 * i } else { N - 2 - 2 * i };
                let edited = [v as u16, v as u16 + 1];
                let next = m.candidate(&edited).unwrap();
                m.exact_successor(&next).unwrap();
                assert_eq!(Map::parse(&next.wire()), Ok(next));
                for j in 0..2 {
                    let old = m.view(0, v + j).unwrap().0 as usize;
                    let dst = next.view(0, v + j).unwrap().0 as usize;
                    assert!((0..K).any(|s| m.view(1, s).unwrap().0 as usize == dst));
                    assert_ne!(old, dst);
                    target[v + j] = ((turn + 1) * N + v + j) as u64;
                    p[dst] = target[v + j];
                }
                for o in 0..2 {
                    peak[o] = peak[o].max(next.nr[o]);
                }
                m = next;
            }
        }
        for (v, t) in target.iter().enumerate() {
            assert_eq!(p[usize::from(m.view(0, v).unwrap().0)], *t);
        }
        assert!(peak[0] <= 5 && peak[1] <= 4, "{peak:?}");
    }
    #[test]
    fn repeat_may_return_to_original_native_homes() {
        let a = Map::seed();
        let b = a.candidate(&[0, 4095]).unwrap();
        let c = b.candidate(&[0, 4095]).unwrap();
        assert_eq!(a, c);
        b.exact_successor(&c).unwrap();
        assert_eq!(Map::parse(&c.wire()).unwrap(), a);
    }
}

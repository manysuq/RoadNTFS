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
    // Append an entire *validated* logical interval from one old owner,
    // preserving natural physical runs. No scratch proportional to bytes/pages.
    fn append_slice(&self,out:&mut Self,to:usize,old:usize,at:usize,n:usize)->R<()> {
        if at>L[old] || n>L[old]-at{return Err(Error::Invalid);}
        let mut v=at;let end=at+n;
        while v<end {let(p,tail)=self.view(old,v)?;let take=tail.min(end-v);
            out.add(to,p,u16::try_from(take).map_err(|_|Error::Invalid)?)?;v+=take;}
        Ok(())
    }
    // A trade of a target interval for an equally sized current prefix of the
    // reserve. A reserve location can move to an old target home. It is not
    // equivalent to indexing the original physical R[] by vcn modulo capacity.
    pub fn exchange(&self,v:usize,n:usize)->R<Self>{
        if n==0 || n>K || v>N || n>N-v{return Err(Error::Invalid);}
        let mut m=Self::blank();
        self.append_slice(&mut m,0,0,0,v)?;
        self.append_slice(&mut m,0,1,0,n)?;
        self.append_slice(&mut m,0,0,v+n,N-v-n)?;
        self.append_slice(&mut m,1,0,v,n)?;
        self.append_slice(&mut m,1,1,n,K-n)?;
        m.check()?;Ok(m)
    }
    pub fn exact_successor(&self,new:&Self)->R<()>{
        // Complete affine comparison, including the absence of a *second*
        // changed window. The separate reserve and complete map must then
        // equal the recomputed deterministic old-to-new exchange exactly.
        let (mut v,mut start,mut end)=(0,None,0);
        while v<N {let(a,x)=self.view(0,v)?;let(b,y)=new.view(0,v)?;let n=x.min(y);
            if a!=b {if let Some(_)=start {if v!=end{return Err(Error::Invalid);}}
                else{start=Some(v);}end=v+n;}
            v+=n;
        }
        let first=start.ok_or(Error::Invalid)?;
        if end-first>K || *new!=self.exchange(first,end-first)?{return Err(Error::Invalid);}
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

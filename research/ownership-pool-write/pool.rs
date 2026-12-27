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
        let count = match owner {
            0 => N,
            1 => K,
            _ => return Err(Error::Invalid),
        };
        let mut i = 0;
        let mut at = 0;
        let mut nr = 0;
        let mut last = 0i64;
        while i < count {
            let start = i;
            let first = self.phys(owner, i, base)?;
            i += 1;
            while i < count && self.phys(owner, i, base)? == first + (i - start) as u64 {
                i += 1;
            }
            nr += 1;
            if nr > limit {
                return Err(Error::Capacity);
            }
            let len = (i - start) as i64;
            let l = first as i64;
            let delta = l.checked_sub(last).ok_or(Error::Invalid)?;
            last = l;
            let width = |x: i64| {
                let v = x.to_le_bytes();
                let mut n = 8;
                while n > 1
                    && ((v[n - 1] == 0 && (v[n - 2] & 128) == 0)
                        || (v[n - 1] == 255 && (v[n - 2] & 128) != 0))
                {
                    n -= 1;
                }
                n
            };
            let (ls, ds) = (width(len), width(delta));
            let b = out.get_mut(at..at + 1 + ls + ds).ok_or(Error::Capacity)?;
            b[0] = (ls | ds << 4) as u8;
            b[1..1 + ls].copy_from_slice(&len.to_le_bytes()[..ls]);
            b[1 + ls..].copy_from_slice(&delta.to_le_bytes()[..ds]);
            at += b.len();
        }
        *out.get_mut(at).ok_or(Error::Capacity)? = 0;
        Ok((at + 1, nr))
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

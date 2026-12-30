// SPDX-License-Identifier: GPL-2.0-only
//! Exact equality for the bounded E2 volume, not a probabilistic filter.
//! Each native LCN must be inserted exactly once, including group zero.
//! The wire must be strictly ordered, of equal cardinality and a subset;
//! those three conditions imply equality of the sets.
const BYTES: usize = 4096;
fn part(lcn: u64) -> Option<(usize, u8)> {
    if lcn >= (BYTES * 8) as u64 { return None; }
    Some((lcn as usize / 8, 1 << (lcn % 8)))
}
pub(super) fn insert(bits: &mut [u8; BYTES], lcn: u64) -> bool {
    let Some((i, mask)) = part(lcn) else { return false; };
    if bits[i] & mask != 0 { return false; }
    bits[i] |= mask;
    true
}
pub(super) fn matches(bits: &[u8; BYTES], wire: &[u64], count: usize) -> bool {
    wire.len() == count
        && wire.windows(2).all(|k| k[0] < k[1])
        && wire.iter().all(|&lcn| part(lcn).is_some_and(|(i, mask)| bits[i] & mask != 0))
}
#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn exact_ordered_membership_matches_sort_oracle() {
        // Exhaust all 2^8 small sets including byte edges and the final LCN.
        let universe = [0, 1, 7, 8, 31, 32, 32766, 32767];
        for mask in 0..256 {
            let expected: Vec<u64> = universe.iter().enumerate()
                .filter(|(i, _)| mask & (1 << i) != 0).map(|(_,x)| *x).collect();
            let mut bits = [0;BYTES];
            for &x in expected.iter().rev() { assert!(insert(&mut bits,x)); }
            for &x in &expected { assert!(!insert(&mut bits,x)); }
            assert!(matches(&bits,&expected,expected.len()));
            assert!(!insert(&mut bits,32768));assert!(!insert(&mut bits,u64::MAX));
            assert!(!matches(&bits,&expected,expected.len()+1));
            if !expected.is_empty() {
                let mut other=expected.clone();
                *other.last_mut().unwrap()=32768;
                assert!(!matches(&bits,&other,expected.len()));
                other=expected.clone(); *other.last_mut().unwrap()=12345;
                assert!(!matches(&bits,&other,expected.len()));
            }
            if expected.len()>1 {
                let mut other=expected.clone();other.swap(0,1);
                assert!(!matches(&bits,&other,expected.len()));
                other[0]=other[1];assert!(!matches(&bits,&other,expected.len()));
            }
        }
    }
}

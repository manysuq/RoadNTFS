// SPDX-License-Identifier: GPL-2.0-only
// Read-only canonical view cross-check. Its input contains native-parser
// output from a preverified synthetic CLOSED image, not addresses for IO.
#[path = "../../compact_ownership.rs"]
mod compact_ownership;
use compact_ownership::{Map, FREE, K, N};
use std::io::{self, Read};
fn main() {
    let mut raw = String::new();
    io::stdin().read_to_string(&mut raw).unwrap();
    let mut it = raw
        .split_ascii_whitespace()
        .map(|x| x.parse::<u64>().unwrap());
    let base = [it.next().unwrap(), it.next().unwrap()];
    let mut slots = [FREE; K];
    for x in &mut slots {
        *x = u16::try_from(it.next().unwrap()).unwrap();
    }
    let map = Map::new(slots).unwrap();
    let mut all = 0;
    for (o, n) in [(0, N), (1, K)] {
        let nr = usize::try_from(it.next().unwrap()).unwrap();
        assert!((1..=32).contains(&nr));
        let mut cursor = map.spans(o, base).unwrap().verifier();
        let mut pages = Vec::new();
        for _ in 0..nr {
            let v = usize::try_from(it.next().unwrap()).unwrap();
            let l = it.next().unwrap();
            let c = usize::try_from(it.next().unwrap()).unwrap();
            cursor.consume(v, l, c).unwrap();
            assert_eq!(pages.len(), v);
            pages.extend((0..c).map(|d| l + d as u64));
        }
        cursor.finish().unwrap();
        assert_eq!(pages.len(), n);
        for len in 1..=4 {
            for start in 0..=n - len {
                for d in 0..len {
                    assert_eq!(map.phys(o, start + d, base).unwrap(), pages[start + d]);
                }
                all += 1;
            }
        }
    }
    assert_eq!(it.next(), None);
    println!(
        "SPAN_NATIVE_CLEAN_PASS owners=2 windows={} logical_clusters=4160",
        all
    );
}

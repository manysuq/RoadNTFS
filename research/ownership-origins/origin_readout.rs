// SPDX-License-Identifier: GPL-2.0-only
// Host reference user only: read numbers, return a native mapping; no IO source.
#[path = "../../compact_ownership.rs"]
mod compact_ownership;
#[path = "../../native_origins.rs"]
mod native_origins;
use compact_ownership::{Map, Span, K};
use native_origins::Basis;
use std::io::{self, Read};
fn main() {
    let mut raw = String::new();
    io::stdin().read_to_string(&mut raw).unwrap();
    let mut it = raw
        .split_ascii_whitespace()
        .map(|x| x.parse::<u64>().unwrap());
    let vol = it.next().unwrap();
    let mut owners: [Vec<Span>; 2] = [Vec::new(), Vec::new()];
    for ss in &mut owners {
        let n = usize::try_from(it.next().unwrap()).unwrap();
        assert!((1..=32).contains(&n));
        for _ in 0..n {
            ss.push(Span {
                vcn: it.next().unwrap() as usize,
                lcn: it.next().unwrap(),
                pages: it.next().unwrap() as usize,
            });
        }
    }
    let mut slots = [0u16; K];
    for v in &mut slots {
        *v = u16::try_from(it.next().unwrap()).unwrap();
    }
    assert_eq!(it.next(), None);
    let m = Map::new(slots).unwrap();
    let b = Basis::new(vol, [&owners[0], &owners[1]]).unwrap();
    for o in 0..2 {
        let mut spans = Vec::new();
        let n = b
            .visit(&m, o, |s| {
                spans.push(s);
                Ok(())
            })
            .unwrap();
        println!("{}", n);
        for s in spans {
            println!("{} {} {}", s.vcn, s.lcn, s.pages);
        }
    }
}

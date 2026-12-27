// SPDX-License-Identifier: GPL-2.0-only
// Host adapter for ordinary deterministic fixtures, not a kernel ABI.
mod pool;
use pool::{Map, K};
fn main() {
    let a: Vec<String> = std::env::args().skip(1).collect();
    assert_eq!(a.len(), 4);
    let base = [a[0].parse().unwrap(), a[1].parse().unwrap()];
    let slots = a[2]
        .split(',')
        .map(|x| x.parse::<u16>().unwrap())
        .collect::<Vec<_>>();
    assert_eq!(slots.len(), K);
    let edits = a[3]
        .split(',')
        .map(|x| x.parse::<u16>().unwrap())
        .collect::<Vec<_>>();
    let m = Map::new(slots.as_slice().try_into().unwrap()).unwrap();
    let n = match m.candidate(&edits) {
        Ok(x) => x,
        Err(e) => {
            println!("REFUSE {e:?}");
            return;
        }
    };
    let mut pairs = [([0u8; 1024], 0, 0); 2];
    for (o, (p, len, count)) in pairs.iter_mut().enumerate() {
        match n.encode(o, base, p, 32) {
            Ok((a, b)) => {
                *len = a;
                *count = b;
            }
            Err(e) => {
                println!("REFUSE {e:?}");
                return;
            }
        }
    }
    println!("FIT");
    println!(
        "{}",
        n.slots
            .iter()
            .map(|x| x.to_string())
            .collect::<Vec<_>>()
            .join(",")
    );
    for (p, n, r) in pairs {
        println!(
            "{} {}",
            r,
            p[..n]
                .iter()
                .map(|x| format!("{x:02x}"))
                .collect::<String>()
        );
    }
}

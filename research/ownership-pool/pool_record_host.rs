// SPDX-License-Identifier: GPL-2.0-only
// Test-only adapter appended to the ordinary driver parser; no raw host I/O.
mod pool_record;
fn main() {
    use std::io::{Read, Write};
    let a: Vec<String> = std::env::args().skip(1).collect();
    assert_eq!(a.len(), 9);
    let u = |i: usize| a[i].parse::<u64>().unwrap();
    let ids = [
        (u(3), u16::try_from(u(4)).unwrap()),
        (u(5), u16::try_from(u(6)).unwrap()),
    ];
    let s = a[7]
        .split(',')
        .map(|x| x.parse::<u16>().unwrap())
        .collect::<Vec<_>>();
    let slots: [u16; 64] = s.try_into().unwrap();
    let edits = a[8]
        .split(',')
        .map(|x| x.parse::<u16>().unwrap())
        .collect::<Vec<_>>();
    let mut input = Vec::new();
    std::io::stdin().read_to_end(&mut input).unwrap();
    assert_eq!(input.len(), 2560);
    let g = Geometry::parse(&input[..512], u(0)).unwrap();
    let raw = [
        input[512..1536].try_into().unwrap(),
        input[1536..].try_into().unwrap(),
    ];
    let mut out = [[0u8; pool_record::R]; 2];
    let mut enc = [0u8; pool_record::R];
    match pool_record::plan(
        g,
        ids,
        [u(1), u(2)],
        slots,
        &edits,
        &raw,
        &mut out,
        &mut enc,
    ) {
        Ok(next) => {
            let mut w = std::io::stdout().lock();
            w.write_all(b"FIT\n").unwrap();
            for v in next {
                w.write_all(&v.to_le_bytes()).unwrap();
            }
            for r in out {
                w.write_all(&r).unwrap();
            }
        }
        Err(e) => println!("REFUSE {e:?}"),
    }
}

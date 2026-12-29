// SPDX-License-Identifier: GPL-2.0-only
// Only a standalone in-memory shape demonstration; avoid external disk I/O.
use std::io::{self,Read,Write};
use standard_direct_native::{self as d,GROUP};
fn main(){
    let mut raw=Vec::new();io::stdin().read_to_end(&mut raw).unwrap();
    assert_eq!(raw.len(),2*GROUP);
    let primary:&[u8;GROUP]=raw[..GROUP].try_into().unwrap();
    let mirror:&[u8;GROUP]=raw[GROUP..].try_into().unwrap();
    d::check_guard(primary,primary,mirror,false).unwrap();
    let dirty=d::next_guard(primary,primary,mirror,false).unwrap();
    let clean=d::next_guard(primary,&dirty,&dirty,true).unwrap();
    d::check_guard(primary,&clean,&clean,false).unwrap();
    let mut out=io::stdout().lock();
    out.write_all(&dirty).unwrap();out.write_all(&clean).unwrap();
}

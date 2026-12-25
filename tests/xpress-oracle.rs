#![allow(dead_code)]
#[path = "../lzcopy.rs"]
mod lzcopy;
#[path = "../xpress.rs"]
mod xpress;
use std::io::{self, Read, Write};
type Res<T> = Result<T, i32>;
const EIO: i32 = -5;
const OVERFLOW: i32 = -75;
fn u16_at(r: &[u8], p: usize) -> Res<u16> {
    Ok(u16::from_le_bytes(
        r.get(p..p.checked_add(2).ok_or(OVERFLOW)?)
            .ok_or(EIO)?
            .try_into()
            .map_err(|_| EIO)?,
    ))
}
fn u32_at(r: &[u8], p: usize) -> Res<u32> {
    Ok(u32::from_le_bytes(
        r.get(p..p.checked_add(4).ok_or(OVERFLOW)?)
            .ok_or(EIO)?
            .try_into()
            .map_err(|_| EIO)?,
    ))
}
fn main() {
    let mut input = Vec::new();
    io::stdin().read_to_end(&mut input).unwrap();
    let n = u32_at(&input, 0).unwrap();
    let mut out = vec![0; n as usize];
    // Integer-only workspace, equivalent to kernel zeroed allocation.
    let mut work = unsafe { std::mem::zeroed::<xpress::Workspace>() };
    match xpress::decode(&input[4..], &mut out, &mut work) {
        Ok(()) => io::stdout().write_all(&out).unwrap(),
        Err(e) => {
            eprintln!("XPRESS error {}", e);
            std::process::exit(1)
        }
    }
}

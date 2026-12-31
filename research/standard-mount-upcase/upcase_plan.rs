// SPDX-License-Identifier: GPL-2.0-only
//! Independent exact page translation inside a previously decoded native run.
//! None means an unsupported fast shape, never a successful partial plan.
const B: u64 = 4096;
const EIO: i32 = -5;
const OVERFLOW: i32 = -75;
pub(super) fn page(off: u64, logical: u64, bytes: u64, disk: u64, limit: u64) -> Result<Option<u64>,i32> {
    if off % B != 0 || logical % B != 0 || bytes % B != 0 || bytes == 0 {return Ok(None);}
    let end=logical.checked_add(bytes).ok_or(OVERFLOW)?;
    if off < logical || off.checked_add(B).ok_or(OVERFLOW)? > end {return Err(EIO);}
    if disk == u64::MAX || disk == 0 || disk % B != 0 {return Ok(None);}
    let p=disk.checked_add(off-logical).ok_or(OVERFLOW)?;
    if p.checked_add(B).ok_or(OVERFLOW)? > limit {return Err(EIO);}
    Ok(Some(p))
}
#[cfg(test)]
mod tests {
 use super::*;
 #[test]fn all_pages_fragmented_and_boundaries(){
  for n in 1..=32u64 {for i in 0..n {let q=page((i+11)*B,11*B,n*B,97*B,(97+n)*B);assert_eq!(q,Ok(Some((97+i)*B)));}}
  assert_eq!(page(9*B,10*B,B,7*B,128*B),Err(EIO));
  assert_eq!(page(11*B,10*B,B,7*B,128*B),Err(EIO));
  assert_eq!(page(0,0,B,127*B,128*B),Ok(Some(127*B)));
  assert_eq!(page(0,0,B,128*B,128*B),Err(EIO));
 }
 #[test]fn unsuitable_shapes_and_overflow(){
  for disk in [u64::MAX,0,1,7*B+1]{assert_eq!(page(0,0,B,disk,128*B),Ok(None));}
  for (off,logical,len) in [(1,0,B),(0,1,B),(0,0,0),(0,0,B-1)]{assert_eq!(page(off,logical,len,7*B,128*B),Ok(None));}
  assert_eq!(page(u64::MAX-B+1,u64::MAX-B+1,B,7*B,u64::MAX),Err(OVERFLOW));
  assert_eq!(page(0,0,B,u64::MAX-B+1,u64::MAX),Err(OVERFLOW));
 }
}

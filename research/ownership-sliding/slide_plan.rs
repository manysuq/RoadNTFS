// SPDX-License-Identifier: GPL-2.0-only
// One no-IO candidate against a complete relative view. The host then
// independently checks the byte capacity of both actual native FILE records.
mod sliding;
use std::io::{self,Read,Write};
fn main(){
 let mut b=[0u8;sliding::W];let mut src=io::stdin().lock();src.read_exact(&mut b).unwrap();let mut tail=Vec::new();src.read_to_end(&mut tail).unwrap();
 let pages:Vec<u16>=tail.chunks_exact(2).map(|p|u16::from_le_bytes([p[0],p[1]])).collect();assert_eq!(pages.len()*2,tail.len());
 let m=sliding::Map::parse(&b).unwrap();match m.candidate(&pages){
  Ok(next)=>{m.exact_successor(&next).unwrap();io::stdout().write_all(&next.wire()).unwrap();}
  Err(sliding::Error::Capacity)=>println!("CAP"),
  Err(x)=>panic!("unexpected in normal workload: {x:?}"),
 }
}

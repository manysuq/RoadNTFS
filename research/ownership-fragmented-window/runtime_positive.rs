// SPDX-License-Identifier: GPL-2.0-only
#[path="runtime_window.rs"] mod runtime_window;
use runtime_window::{Geometry,Window,Error};
fn literal(p:usize,n:usize)->(usize,usize){if p<n{(0,p)}else{(1,p-n)}}
fn check(m:&Window,t:&[usize],q:&[usize]){
 for (o,codes) in [t,q].into_iter().enumerate(){let mut v=0;
  while v<codes.len(){let (so,p,n)=m.origin_piece(o,v).unwrap();assert!(n>0&&n<=codes.len()-v);
   for j in 0..n{assert_eq!(literal(codes[v+j],t.len()),(so,p+j));}v+=n;}
 }
}
fn main(){
 let mut passes=0;let mut caps=0;let mut cases=Vec::new();
 for (n,k) in [(7,1),(9,3),(127,7),(511,16),(1023,31),(1537,47),(2048,32),(4096,64),(8192,127),(16385,256),(65279,256)]{
  let g=Geometry::new(n,k).unwrap();let mut m=Window::initial(g);let mut t:Vec<_>=(0..n).collect();let mut q:Vec<_>=(n..n+k).collect();let mut local=0;
  let trace=(0..16).map(|i|(i*k)%(n-k+1)).collect::<Vec<_>>();
  for start in trace.iter().chain(trace.iter().rev()).copied().chain((0..32).map(|i|(i*1777)%(n-k+1))){
   let len=k.min(n-start);match m.exchange(start,len){
    Ok(next)=>{for j in 0..len{std::mem::swap(&mut t[start+j],&mut q[j]);}m.relation(&next).unwrap();check(&next,&t,&q);
      let decoded=Window::decode(g,&next.encode()).unwrap();assert_eq!(decoded,next);m=next;passes+=1;local+=1;},
    Err(Error::Capacity)=>caps+=1, Err(e)=>panic!("ordinary geometry: {e:?}")}}
  cases.push((n,k,local));
 }
 println!("WINDOW_RUNTIME_VALID_GEOMETRIES total_ordinary={} admitted={} capacity={} cases={:?}",passes+caps,passes,caps,cases);
}

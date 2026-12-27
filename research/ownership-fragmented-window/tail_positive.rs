// SPDX-License-Identifier: GPL-2.0-only
#[path="runtime_window.rs"] mod w;
use w::{Geometry,Window,Error};
fn main(){
 let mut accepted=0;let mut limited=0;let mut edges=0;
 for(n,k)in[(9,3),(127,7),(1537,47),(4101,83),(8192,127)]{
  for visible in [1,37,511,777,4095] {
   let mut t:Vec<_>=(0..n).collect();let mut q:Vec<_>=(n..n+k).collect();let g=Geometry::new(n,k).unwrap();let mut x=Window::initial(g);
   let jobs=[(0,k-1),(n-k+1,k-1),(n-1,1),(n-k,2),(k/2,1),(n-1,1),(0,k-1),(n-k+1,k-1)];
   for &(at,pages) in jobs.iter().cycle().take(32) {
    match x.exchange_matched_tail(at,pages){
     Ok(y)=>{for j in 0..pages {let v=at+j;let slot=if v==n-1{k-1}else{j};std::mem::swap(&mut t[v],&mut q[slot]);}
      x.relation_with_tail(&y,true).unwrap();let z=Window::decode(g,&y.encode()).unwrap();assert_eq!(y,z);z.tail_pair().unwrap();
      for (o,arr)in [&t,&q].into_iter().enumerate(){for(v,&code)in arr.iter().enumerate(){
       let (origin,p,_)=z.origin_piece(o,v).unwrap();let real=if origin==0{p}else{n+p};assert_eq!(real,code);
       let bytes=if v+1==arr.len(){visible}else{4096};assert_eq!(bytes,if code==n-1||code==n+k-1{visible}else{4096});}}
      if at+pages==n {edges+=1;}accepted+=1;x=y;},Err(Error::Capacity)=>limited+=1,Err(e)=>panic!("{e:?}")}
   }
  }
 }
 println!("MATCHED_TAIL_ORDINARY selections={accepted} capacity={limited} terminal={edges}");
}

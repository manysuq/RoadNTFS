// SPDX-License-Identifier: GPL-2.0-only
// Differential ordinary traces using literal page permutations. No disk I/O.
mod spans;
use spans::{Map,K,N,MAX,Error};
fn needed(x:&[u16])->usize{
 1+x.windows(2).filter(|p|usize::from(p[0])+1!=usize::from(p[1]) || (usize::from(p[0])<N)!=(usize::from(p[1])<N)).count()
}
fn run(edits:&[(usize,usize)])->(usize,usize){
 let(mut t,mut q)=((0..N as u16).collect::<Vec<_>>(),(N as u16..(N+K)as u16).collect::<Vec<_>>());
 let(mut m,mut fit,mut limited)=(Map::seed(),0,0);
 for &(at,n) in edits{
  assert!(n>0&&n<=K&&at+n<=N);
  let(mut nt,mut nq)=(t.clone(),q.clone());
  nt[at..at+n].copy_from_slice(&q[..n]);nq[..n].copy_from_slice(&t[at..at+n]);
  let perm_ok=needed(&nt)<=MAX && needed(&nq)<=MAX;
  match m.exchange(at,n){
   Ok(next)=>{assert!(perm_ok);assert_eq!(next.check(),Ok(()));assert_eq!(m.exact_successor(&next),Ok(()));assert_eq!(Map::parse(&next.wire()),Ok(next));
    for (owner,data) in [&nt,&nq].into_iter().enumerate(){for(i,v)in data.iter().enumerate(){assert_eq!(next.view(owner,i).unwrap().0,*v);}}
    t=nt;q=nq;m=next;fit+=1;},
   Err(Error::Capacity)=>{assert!(!perm_ok);limited+=1;},
   Err(e)=>panic!("ordinary admitted input returned {e:?}"),
  }
 }
 (fit,limited)
}
fn main(){
 let mut seq=vec![];for n in [1,32,64,256]{for i in 0..N/n{seq.push((i*n,n));}for i in (0..N/n).rev(){seq.push((i*n,n));}}
 let mut varied=vec![];let mut a=91usize;for i in 0..300{a=(a*313+107)%65521;let n=[1,2,5,16,32,64,128,256][i%8];varied.push((a%(N+1-n),n));}
 let w=[(0,256),(0,256),(N-256,256),(N-256,256),(17,1),(17,1)];let(sq,sc)=run(&seq);let(vq,vc)=run(&varied);let(hq,hc)=run(&w);
 assert_eq!((sq,sc),(seq.len(),0));assert_eq!((hq,hc),(6,0));assert!(vc>0&&vq>0);
 println!("WINDOW_MODEL_PASS sequential_reverse={sq} varied_fit={vq} varied_capacity={vc} edge_hot={hq} reserve={K}");
}

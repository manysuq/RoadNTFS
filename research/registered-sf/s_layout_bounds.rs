// SPDX-License-Identifier: GPL-2.0-only
//! Additional pure map/relationship unit tests, no disk access or kernel I/O.
#[path="kernel/window_ownership.rs"] mod window;
use window::{Error,Geometry,Window,TOTAL_RUNS,WIDE_RUNS};
fn all(m:&Window,o:usize)->Vec<usize>{
    let n=m.sizes()[0];(0..m.sizes()[o]).map(|v|{let(w,x,_)=m.origin_piece(o,v).unwrap();w*n+x}).collect()
}
fn literal_wire(t:&[usize],r:&[usize])->[u8;512]{
    let n=t.len();let k=r.len();let mut runs=[Vec::<(usize,usize)>::new(),Vec::new()];
    for (o,arr) in [t,r].into_iter().enumerate(){for &p in arr{
        if let Some((a,len))=runs[o].last_mut(){if *a+*len==p&&(*a<n)==(p<n){*len+=1;continue;}}
        runs[o].push((p,1));
    }}
    assert!(runs.iter().all(|v|v.len()<=WIDE_RUNS)&&runs.iter().map(Vec::len).sum::<usize>()<=TOTAL_RUNS);
    let mut x=[0;512];x[..4].copy_from_slice(b"RWM2");x[4..6].copy_from_slice(&(n as u16).to_le_bytes());x[6..8].copy_from_slice(&(k as u16).to_le_bytes());x[8]=runs[0].len()as u8;x[9]=runs[1].len()as u8;
    for (i,(a,len)) in runs.into_iter().flatten().enumerate(){x[12+4*i..14+4*i].copy_from_slice(&(a as u16).to_le_bytes());x[14+4*i..16+4*i].copy_from_slice(&(len as u16).to_le_bytes());}
    x
}
#[test]
fn actual_combined_capacity_refusal_keeps_predecessor(){
    let g=Geometry::new(4096,2048).unwrap();let mut m=Window::initial(g);let mut refused=false;
    for i in 0..96{
        let before=m.encode();match m.exchange_at(32+13*i,4,8+16*i,false,true){
            Ok(x)=>{assert!(m.relation(&x).is_ok());assert_eq!(Window::decode(g,&x.encode()).unwrap(),x);m=x;},
            Err(Error::Capacity)=>{assert!(m.run_count()>TOTAL_RUNS-5);assert_eq!(before,m.encode());refused=true;break;},
            Err(e)=>panic!("unexpected {e:?}"),
        }
    }
    assert!(refused);
}
#[test]
fn canonical_bijection_with_wrong_complement_not_a_transition(){
    let g=Geometry::new(64,16).unwrap();let a=Window::initial(g);let good=a.exchange_at(8,4,5,false,true).unwrap();
    let t=all(&good,0);let mut r=all(&good,1);r.swap(0,12);
    let malformed=Window::decode(g,&literal_wire(&t,&r)).unwrap();
    // Valid complete partition, exact same selected target, but reserve's
    // untouched complement was reordered: the transition must reject it.
    assert_eq!(all(&malformed,0),all(&good,0));assert_ne!(malformed,good);
    assert!(a.relation(&good).is_ok());assert!(a.relation(&malformed).is_err());
}

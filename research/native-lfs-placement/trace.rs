// SPDX-License-Identifier: GPL-2.0-only
// Static trace of #75's digest-pinned public synthetic sample through stdin.
// No paths, replay or actual LFS reservations; output numeric structural rows.
use native_lfs_wire::*;
use native_lfs_placement::*;
use std::io::{self,Read};
type Pages=Vec<Option<([u8;PAGE],RecordPage)>>;

fn page(p:&Pages,i:usize)->&([u8;PAGE],RecordPage){p[i].as_ref().expect("pinned sample page")}
fn source(logical:usize)->usize{if logical==47{2}else{logical}}
fn read_record(p:&Pages,g:Geometry,lsn:u64)->(RecordHeader,Placement,Vec<u8>){
    let loc=g.decode(lsn).unwrap();
    let (b,r)=page(p,source(loc.page));
    let h=RecordHeader::decode(&b[loc.offset..],g).unwrap();
    h.verify_location(g,*r,loc.offset).unwrap();assert_eq!(h.lsn,lsn);
    let plan=layout(g,loc,PayloadSpec{client_bytes:h.client_len,policy:EndPolicy::Pack}).unwrap();
    if plan.page_count()>1{assert_ne!(h.flags&1,0);}
    let mut payload=Vec::new();
    for f in plan.fragments(){
        let (b,r)=page(p,source(f.epoch().page));assert_eq!(r.logical(),f.epoch().page);
        assert_eq!(f.payload_offset(),payload.len());
        let off=f.offset()+f.header_bytes();
        payload.extend_from_slice(&b[off..off+f.payload_bytes()]);
        assert!(f.exclusive()<=PAGE);
    }
    assert_eq!(payload.len(),h.client_len as usize);
    (h,plan,payload)
}
fn fnv(b:&[u8])->u64{
    b.iter().fold(0xcbf29ce484222325u64,|h,&v|(h^v as u64).wrapping_mul(0x100000001b3))
}
fn main(){
    let lsns:Vec<u64>=std::env::args().skip(1).map(|s|s.parse().unwrap()).collect();
    assert!(!lsns.is_empty()&&lsns.len()<=1024&&lsns.windows(2).all(|w|w[0]<w[1]));
    let mut raw=Vec::new();io::stdin().take(2*1024*1024+1).read_to_end(&mut raw).unwrap();
    assert_eq!(raw.len(),2*1024*1024);
    let g=Geometry::new(raw.len() as u64).unwrap();
    let mut pages:Pages=vec![None;g.pages()];
    let mut restarts=Vec::new();
    for i in 0..g.pages(){
        let b=&raw[i*PAGE..(i+1)*PAGE];
        if b.iter().all(|&x|x==255){continue;}
        if i<2 {
            let d=unprotect(b,Magic::Restart).unwrap();
            restarts.push(Restart::decode(&d,g).unwrap());
        }else{
            let d=unprotect(b,Magic::Record).unwrap();let r=RecordPage::decode(&d,i,g).unwrap();
            pages[i]=Some((d,r));
        }
    }
    assert_eq!(restarts.len(),2);
    assert!(pages[47].is_none());
    let t=TailObservation::from_pair(g,page(&pages,2).1,page(&pages,3).1).unwrap();
    assert_eq!(t.destinations,[47,47]);
    println!("tails {} {} {} {} {} {}",t.destinations[0],t.destinations[1],
             t.last_end_lsns[0],t.last_end_lsns[1],t.next_offsets[0],t.next_offsets[1]);
    let mut roots=Vec::new();let mut unresolved=Vec::new();
    for restart in restarts {
        let (h,plan,b)=read_record(&pages,g,restart.client_restart);
        assert_eq!(h.record_type,2);let cp=Checkpoint::decode(&b,g,h.lsn).unwrap();
        assert_eq!(plan.end().epoch.page,47);
        assert!(t.next_offsets.contains(&(plan.end().exclusive as u16)));
        if cp.table_lsns[2]!=0{
            let (_,_,data)=read_record(&pages,g,cp.table_lsns[2]);
            let a=ActionHeader::decode(&data).unwrap();assert_eq!(a.redo,31);
            let d=a.redo_bytes(&data).unwrap();let table=TableHeader::decode(d).unwrap();
            for i in 0..table.capacity as usize{
                let e=table.entry(d,i).unwrap();
                if u32::from_le_bytes(e[..4].try_into().unwrap())==ALLOCATED{
                    let dp=DirtyPage::decode(e).unwrap();assert_ne!(dp.oldest,0);
                    unresolved.push(dp.oldest);
                }
            }
        }
        roots.push(Root{restart,checkpoint:cp,checkpoint_lsn:h.lsn});
    }
    let ret=Retention::from_both_active_roots(g,[roots[0],roots[1]],&unresolved).unwrap();
    let planner=ret.start(EndPolicy::Pack).unwrap();
    println!("retention {} {} {} {} {}",ret.oldest(),ret.latest_current(),
             unresolved.len(),planner.cursor_lsn().unwrap(),planner.remaining_pages().unwrap());
    // Pure hypothetical sizes, not native transactions or proposed writes.
    let batch=planner.reserve_batch(&[
        PayloadSpec{client_bytes:40,policy:EndPolicy::Pack},
        PayloadSpec{client_bytes:112,policy:EndPolicy::Pack},
        PayloadSpec{client_bytes:3136,policy:EndPolicy::Pack},
    ]).unwrap();
    println!("hypothetical {} {} {} {} {} {}",batch.records,batch.client_bytes,
             batch.first_lsn,batch.last_lsn,batch.next_lsn,batch.remaining_next);

    for lsn in lsns{
        let (h,p,payload)=read_record(&pages,g,lsn);
        print!("rec {} {} {} {} {} {} {} {} {} {:016x}",lsn,h.client_len,h.flags,
               p.page_count(),p.end().epoch.sequence,p.end().epoch.page,p.end().exclusive,
               p.next_lsn(),p.skipped_suffix(),fnv(&payload));
        for f in p.fragments(){
            print!(" {}:{}:{}:{}:{}:{}:{}",f.epoch().sequence,f.epoch().page,
                   f.offset(),f.header_bytes(),f.payload_offset(),f.payload_bytes(),f.pad_bytes());
        }
        println!();
    }
}


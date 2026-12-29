// SPDX-License-Identifier: GPL-2.0-only
// In-memory arithmetic and bounded wire structures only. No journal I/O,
// no replay, no cuts or persistence simulation.
use native_lfs_wire::{Geometry,Location,Restart,Checkpoint,RecordPage,PagePlace,PAGE,DATA_OFF,RECORD_HEADER};
use native_lfs_placement::*;

fn geom()->Geometry{Geometry::new(2*1024*1024).unwrap()}
fn loc(seq:u64,page:usize,offset:usize)->Location{Location{seq,page,offset}}
fn lsn(g:Geometry,s:u64,p:usize,o:usize)->u64{g.encode(loc(s,p,o)).unwrap()}
fn spec(client_bytes:u32,policy:EndPolicy)->PayloadSpec{PayloadSpec{client_bytes,policy}}
fn root(g:Geometry,oldest:u64,current:u64,start:u64,client_bytes:u32)->Root{
    Root{restart:Restart{chkdsk_lsn:0,current,free:u16::MAX,in_use:0,flags:0,
        seq_bits:g.seq_bits(),log_bytes:g.bytes(),last_client_len:client_bytes,
        revision:1,client_oldest:oldest,client_restart:current,client_sequence:0},
        checkpoint:Checkpoint{start,table_lsns:[0;4],table_lengths:[0;4],
            usn_restart_offset:0,last_lsn:0,cluster_bytes:4096,reserved:0,usn_reference:0,
            usn_base:0,oldest},checkpoint_lsn:current}
}

#[test]
fn observed_dirty_table_spans_into_tail_destination(){
    let g=geom();
    let at=g.decode(1072576).unwrap();assert_eq!(at,loc(2,46,3584));
    let p=layout(g,at,spec(3136,EndPolicy::Pack)).unwrap();
    let f=p.fragments().collect::<Vec<_>>();
    assert_eq!(f.len(),2);
    assert_eq!((f[0].epoch(),f[0].offset(),f[0].header_bytes(),f[0].payload_bytes(),f[0].exclusive()),
               (PageEpoch{sequence:2,page:46},3584,48,464,4096));
    assert_eq!((f[1].epoch(),f[1].offset(),f[1].payload_offset(),f[1].payload_bytes(),f[1].exclusive()),
               (PageEpoch{sequence:2,page:47},64,464,2672,2736));
    assert_eq!(p.next_lsn(),1072982);
}
#[test]
fn latest_checkpoint_and_seal_are_distinct_decisions(){
    let g=geom();
    let p=layout(g,g.decode(1073073).unwrap(),spec(112,EndPolicy::Pack)).unwrap();
    let q=layout(g,g.decode(1073073).unwrap(),spec(112,EndPolicy::Seal)).unwrap();
    assert_eq!(p.end(),q.end());assert_eq!(p.end().exclusive,3624);
    assert_eq!(p.next(),loc(2,47,3624));assert_eq!(q.next(),loc(2,48,64));
    assert_eq!(q.skipped_suffix(),472);
    assert_eq!(p.tail_consideration().unwrap().reserved_physical_slots,[2,3]);
}
#[test]
fn header_only_first_page_then_wrap(){
    let g=geom();let p=layout(g,loc(2,511,4048),spec(104,EndPolicy::Pack)).unwrap();
    let fs=p.fragments().collect::<Vec<_>>();
    assert_eq!(p.page_count(),2);assert_eq!(fs[0].payload_bytes(),0);assert_eq!(fs[0].header_bytes(),48);
    assert_eq!(fs[0].exclusive(),4096);
    assert_eq!(fs[1].epoch(),PageEpoch{sequence:3,page:4});
    assert_eq!(fs[1].payload_offset(),0);
    assert_eq!(fs[1].payload_bytes(),104);
    assert_eq!(p.next(),loc(3,4,168));
    assert_eq!(g.decode(p.next_lsn()).unwrap(),p.next());
}
#[test]
fn padding_and_unusable_suffix(){
    let g=geom();
    let p=layout(g,loc(2,7,4000),spec(41,EndPolicy::Pack)).unwrap();
    assert_eq!(p.end().exclusive,4096);assert_eq!(p.pad_bytes(),7);
    assert_eq!(p.next(),loc(2,8,64));assert_eq!(p.skipped_suffix(),0);
    assert_eq!(p.tail_consideration(),None);
    let p=layout(g,loc(2,7,4000),spec(33,EndPolicy::Pack)).unwrap();
    assert_eq!(p.end().exclusive,4088);assert_eq!(p.skipped_suffix(),8);
    assert_eq!(p.next(),loc(2,8,64));
    let p=layout(g,loc(2,7,4048),spec(1,EndPolicy::Pack)).unwrap();
    let fs=p.fragments().collect::<Vec<_>>();assert_eq!(fs[0].header_bytes(),48);
    assert_eq!(fs[1].payload_bytes(),1);assert_eq!(fs[1].pad_bytes(),7);assert_eq!(fs[1].exclusive(),72);
}
#[test]
fn impossible_geometry_and_sequence_refuse(){
    let g=geom();
    assert!(layout(g,loc(2,2,64),spec(1,EndPolicy::Pack)).is_err());
    assert!(layout(g,loc(2,4,4056),spec(1,EndPolicy::Pack)).is_err());
    assert!(layout(g,loc(2,4,64),spec(0,EndPolicy::Pack)).is_err());
    assert!(layout(g,loc(2,4,64),spec(g.bytes() as u32,EndPolicy::Pack)).is_err());
    assert_eq!(layout(g,loc((1u64<<45)-1,511,4048),spec(1,EndPolicy::Pack)),
               Err(Error::SequenceExhausted));
}
#[test]
fn preserve_both_checkpoint_roots_and_unresolved_frontier(){
    let g=geom();
    let r0=root(g,lsn(g,2,20,64),lsn(g,2,40,64),lsn(g,2,39,64),112);
    let r1=root(g,lsn(g,2,18,64),lsn(g,2,39,64),lsn(g,2,38,64),112);
    let dep=lsn(g,2,17,64);
    let retention=Retention::from_both_active_roots(g,[r0,r1],&[dep]).unwrap();
    assert_eq!(retention.oldest(),dep);
    let p=retention.start(EndPolicy::Pack).unwrap();
    assert_eq!(p.cursor(),loc(2,40,224));
    assert_eq!(p.remaining_pages(),Ok(508-(40-17)));
    assert!(Retention::from_both_active_roots(g,[r0,r1],&[lsn(g,2,41,64)]).is_err());
    let mut invalid=r1;invalid.restart.client_sequence=1;
    assert!(Retention::from_both_active_roots(g,[r0,invalid],&[]).is_err());
    invalid=r1;invalid.restart.free=0;invalid.restart.in_use=u16::MAX;
    assert!(Retention::from_both_active_roots(g,[r0,invalid],&[]).is_err());
    invalid=r1;invalid.restart.last_client_len=104;
    assert!(Retention::from_both_active_roots(g,[r0,invalid],&[]).is_err());
    invalid=r1;invalid.restart.current=lsn(g,2,39,232);
    assert!(Retention::from_both_active_roots(g,[r0,invalid],&[]).is_err());
}
#[test]
fn last_free_page_and_atomic_batch_refusal(){
    let g=Geometry::new(64*PAGE as u64).unwrap();
    let a=root(g,lsn(g,2,63,64),lsn(g,2,63,64),lsn(g,2,62,64),112);
    let b=root(g,lsn(g,2,4,64),lsn(g,2,62,64),lsn(g,2,61,64),112);
    let r=Retention::from_both_active_roots(g,[a,b],&[]).unwrap();
    assert_eq!(r.oldest(),lsn(g,2,4,64));let p=r.start(EndPolicy::Pack).unwrap();
    assert_eq!(p.remaining_pages(),Ok(1));assert_eq!(p.cursor(),loc(2,63,224));
    assert_eq!(p.reserve(spec(3825,EndPolicy::Pack)),Err(Error::Full));
    let x=p.reserve(spec(3824,EndPolicy::Pack)).unwrap();
    assert_eq!(x.placement.end().exclusive,4096);
    assert_eq!(x.next().cursor(),loc(3,4,64));assert_eq!(x.remaining_next,0);
    assert_eq!(x.next().reserve(spec(1,EndPolicy::Pack)),Err(Error::Full));
    assert_eq!(p.reserve_batch(&[spec(3824,EndPolicy::Pack),spec(1,EndPolicy::Pack)]),Err(Error::Full));
    assert_eq!(p.cursor(),loc(2,63,224));
    assert_eq!(p.reserve_batch(&[]),Err(Error::EmptyBatch));
}
#[test]
fn retained_epoch_across_wrap_alias_is_refused(){
    let g=Geometry::new(64*PAGE as u64).unwrap();
    // Latest record itself would alias the old root's retained page.
    let a=root(g,lsn(g,3,4,64),lsn(g,3,4,64),lsn(g,2,63,64),112);
    let b=root(g,lsn(g,2,4,64),lsn(g,2,63,64),lsn(g,2,62,64),112);
    assert_eq!(Retention::from_both_active_roots(g,[a,b],&[]),Err(Error::Retention));
}
#[test]
fn dedicated_tail_copies_are_observation_not_capacity(){
    let g=geom();
    let a=RecordPage{place:PagePlace::Tail{physical:2,destination:47},last_or_destination:47*4096,
        flags:1,count:1,position:1,next_offset:3624,last_end_lsn:1073073};
    let mut b=a;b.place=PagePlace::Tail{physical:3,destination:47};
    b.next_offset=2896;b.last_end_lsn=1072982;
    let t=TailObservation::from_pair(g,a,b).unwrap();
    assert_eq!(t.destinations,[47,47]);
    assert_eq!(t.last_end_lsns,[1073073,1072982]);
    assert_eq!(TailObservation::from_pair(g,a,a),Err(Error::InvalidTail));
}
#[test]
fn exhaustive_independent_span_oracle(){
    let g=Geometry::new(64*PAGE as u64).unwrap();let mut count=0;
    for start_page in [4,63]{
        for offset in (64..=4048).step_by(8){
            for len in [1u32,7,8,9,47,48,49,512,1024,3136,4032,4080,8192,16384]{
                for policy in [EndPolicy::Pack,EndPolicy::Seal]{
                    let p=layout(g,loc(2,start_page,offset),spec(len,policy)).unwrap();
                    let mut page=start_page;let mut seq=2;let mut off=offset;
                    let mut rem=len as usize;let mut cursor=0;let mut j=0;
                    let mut fs=p.fragments();
                    loop{
                        let h=if j==0{RECORD_HEADER}else{0};
                        let avail=PAGE-off-h;let n=rem.min(avail);rem-=n;
                        let pad=if rem==0{(8-(len as usize%8))%8}else{0};
                        let f=fs.next().unwrap();
                        assert_eq!((f.epoch(),f.offset(),f.header_bytes(),f.payload_offset(),f.payload_bytes(),f.pad_bytes()),
                                   (PageEpoch{sequence:seq,page},off,h,cursor,n,pad));
                        cursor+=n;j+=1;off+=h+n+pad;
                        assert!(off<=PAGE);
                        if rem==0{break;}
                        page+=1;if page==g.pages(){page=4;seq+=1;}off=DATA_OFF;
                    }
                    assert!(fs.next().is_none());assert_eq!(j,p.page_count());
                    assert_eq!(cursor,len as usize);
                    assert_eq!(p.end(),PageEnd{epoch:PageEpoch{sequence:seq,page},exclusive:off});
                    if policy==EndPolicy::Seal||off>PAGE-RECORD_HEADER{
                        page+=1;if page==g.pages(){page=4;seq+=1;}off=DATA_OFF;
                    }
                    assert_eq!(p.next(),loc(seq,page,off));count+=1;
                }
            }
        }
    }
    assert_eq!(count,27944);
}


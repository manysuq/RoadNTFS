// SPDX-License-Identifier: GPL-2.0-only
//! Static audit of the single #75 pinned public sample, provided via stdin by
//! verify.py after SHA-256 verification. Does not read image paths, mount,
//! replay, write journal bytes, or select a general recovery tail.
use native_lfs_wire::*;
use std::io::{self, Read};

fn u16_at(b:&[u8],i:usize)->u16{u16::from_le_bytes(b[i..i+2].try_into().unwrap())}
fn u32_at(b:&[u8],i:usize)->u32{u32::from_le_bytes(b[i..i+4].try_into().unwrap())}
type Pages=Vec<Option<([u8;PAGE],RecordPage)>>;

fn page(p:&Pages,i:usize)->&([u8;PAGE],RecordPage){
    p.get(i).and_then(Option::as_ref).expect("reference page present")
}
// Only describes the exact topology of this one pinned sample. The physical
// source is explicitly selected here, not by a general tail-recovery heuristic.
fn source(logical:usize)->usize{if logical==47{2}else{logical}}

fn record(p:&Pages,g:Geometry,lsn:u64)->(RecordHeader,Vec<u8>,Vec<usize>){
    let pos=g.decode(lsn).unwrap();
    let (b,ph)=page(p,source(pos.page));
    let bytes=&b[pos.offset..];
    let h=RecordHeader::decode(bytes,g).unwrap();
    assert_eq!(h.lsn,lsn);h.verify_location(g,*ph,pos.offset).unwrap();
    assert_eq!(h.client_sequence,0);
    let mut again=bytes.to_vec();h.encode(&mut again,g).unwrap();
    assert_eq!(again,bytes,"record header with unknown/reserved bytes preserved");
    let n=h.client_len as usize;
    assert!(n<=2*PAGE,"bounded reference record");
    let mut payload=bytes[RECORD_HEADER..].to_vec();payload.truncate(n);
    let mut sources=vec![ph.physical()];
    let mut logical=pos.page;
    while payload.len()<n {
        assert_ne!(h.flags&1,0); assert!(sources.len()<3);
        logical+=1;
        let (q,r)=page(p,source(logical));
        assert_eq!(r.logical(),logical);
        let take=(n-payload.len()).min(PAGE-DATA_OFF);
        payload.extend_from_slice(&q[DATA_OFF..DATA_OFF+take]);
        sources.push(r.physical());
    }
    assert_eq!(payload.len(),n);
    (h,payload,sources)
}
fn action(p:&Pages,g:Geometry,lsn:u64)->(RecordHeader, ActionHeader,Vec<u8>,Vec<usize>){
    let (h,b,phys)=record(p,g,lsn);
    assert_eq!(h.record_type,1);
    let a=ActionHeader::decode(&b).unwrap();
    let redo=a.redo_bytes(&b).unwrap();
    let undo=a.undo_bytes(&b).unwrap();
    let lcns=(0..a.lcn_count as usize).map(|i|a.lcn(&b,i).unwrap()).collect::<Vec<_>>();
    let mut encoded=b.clone();a.encode(&mut encoded,&lcns,redo,undo).unwrap();
    assert_eq!(encoded,b,"action, exact redo/undo and LCN encoding");
    (h,a,b,phys)
}
fn table(data:&[u8],kind:usize,g:Geometry)->(u16,u16,u16) {
    let t=TableHeader::decode(data).unwrap();
    let mut encoded=data.to_vec();
    for i in 0..t.capacity as usize{
        let e=t.entry(data,i).unwrap();
        if u32_at(e,0)!=ALLOCATED {continue;}
        let off=24+i*t.entry_size as usize;
        let dst=&mut encoded[off..off+t.entry_size as usize];
        match kind {
            0=>{
                let oa=OpenAttribute::decode(e).unwrap();oa.encode(dst).unwrap();
            }
            2=>{
                let dp=DirtyPage::decode(e).unwrap();
                // Native sample OAT allocated slots are 24..264 inclusive,
                // all on 40-byte boundaries. No arbitrary live-volume reads.
                assert!((24..=264).contains(&dp.target_attr));
                assert_eq!((dp.target_attr-24)%40,0);
                g.check_link(dp.oldest).unwrap();
                let lcns=(0..dp.lcn_count as usize).map(|j|dp.lcn(e,j).unwrap())
                    .collect::<Vec<_>>();
                dp.encode(dst,&lcns).unwrap();
            }
            3=>{
                let tr=Transaction::decode(e,g).unwrap();tr.encode(dst,g).unwrap();
            }
            _=>panic!("unsupported reference table"),
        }
    }
    t.encode(&mut encoded).unwrap();assert_eq!(encoded,data,"restart table exact roundtrip");
    if kind==0 {
        let oa=OpenAttribute::decode(t.at_offset(data,24).unwrap()).unwrap();
        assert_eq!((oa.ty,oa.file_reference),(0x80,1u64<<48));
    }
    (t.entry_size,t.capacity,t.allocated)
}
fn name_dump(data:&[u8])->usize {
    // The sample's name entries are bounded UTF-16LE byte arrays with a
    // terminator. We do not interpret or publish the names.
    let mut off=0;let mut count=0;
    while off<data.len(){
        if data.len()-off<6 {assert!(data[off..].iter().all(|&x|x==0));break;}
        let index=u16_at(data,off);let size=u16_at(data,off+2) as usize;
        if index==0 {assert!(data[off..].iter().all(|&x|x==0));break;}
        assert!(index>=24&&index<=264&&(index-24)%40==0&&index!=24);
        assert!(size>0&&size%2==0&&off+4+size+2<=data.len());
        assert_eq!(&data[off+4+size..off+6+size],&[0,0]);
        off+=6+size;count+=1;
    }
    count
}
fn main(){
    let mut raw=Vec::new();
    io::stdin().take(2*1024*1024+1).read_to_end(&mut raw).unwrap();
    assert_eq!(raw.len(),2*1024*1024);
    let g=Geometry::new(raw.len() as u64).unwrap();assert_eq!(g.seq_bits(),45);
    let mut pages:Pages=vec![None;g.pages()];
    let mut rst=Vec::new();let mut ff=0;let mut nr=0;
    for i in 0..g.pages(){
        let b=&raw[i*PAGE..(i+1)*PAGE];
        if b.iter().all(|&x|x==0xff){ff+=1;continue;}
        if i<2 {
            let d=unprotect(b,Magic::Restart).unwrap();
            let a=Restart::decode(&d,g).unwrap();
            let mut e=d;a.encode(&mut e,g).unwrap();
            assert_eq!(e,d);
            assert_eq!(&protect(&e,Magic::Restart,u16_at(b,30)).unwrap()[..],b);
            rst.push(a);continue;
        }
        let d=unprotect(b,Magic::Record).unwrap();
        let a=RecordPage::decode(&d,i,g).unwrap();
        let mut e=d;a.encode(&mut e,g).unwrap();
        assert_eq!(e,d);
        assert_eq!(&protect(&e,Magic::Record,u16_at(b,40)).unwrap()[..],b);
        pages[i]=Some((d,a));nr+=1;
    }
    assert_eq!((rst.len(),nr,ff),(2,45,465));
    assert_eq!((rst[0].current,rst[1].current),(1073073,1072982));
    assert!(pages[47].is_none());
    let (tail2,t2)=page(&pages,2);let (tail3,t3)=page(&pages,3);
    assert_eq!((t2.logical(),t3.logical(),t2.last_end_lsn,t3.last_end_lsn),
               (47,47,rst[0].current,rst[1].current));
    assert_eq!((t2.next_offset,t3.next_offset),(3624,2896));
    let old=g.decode(rst[1].current).unwrap().offset;
    assert_eq!(&tail2[old..old+160],&tail3[old..old+160]);
    println!("geometry {} {} {} {} {}",g.bytes(),g.seq_bits(),rst.len(),nr,ff);
    println!("tails {} {} {} {} {} {}",t2.physical(),t3.physical(),t2.logical(),
             t2.last_end_lsn,t3.last_end_lsn,old);

    for (i,r) in rst.into_iter().enumerate(){
        let (h,b,src)=record(&pages,g,r.client_restart);
        assert_eq!(src,[2]);assert_eq!((h.record_type,h.transaction,h.prev,h.undo_next),(2,0,0,0));
        let cp=Checkpoint::decode(&b,g,h.lsn).unwrap();
        assert_eq!((cp.cluster_bytes,cp.oldest),(512,r.client_oldest));
        let mut round=vec![0u8;112];cp.encode(&mut round,g,h.lsn).unwrap();
        assert_eq!(round,b,"complete client checkpoint serializer");
        println!("checkpoint {} {} {} {}",i,h.lsn,cp.start,cp.oldest);
        for j in 0..4{
            let l=cp.table_lsns[j];let n=cp.table_lengths[j];
            if l==0 {assert_eq!(n,0);continue;}
            let (_,a,buf,phys)=action(&pages,g,l);assert_eq!((a.redo,a.undo),(29+j as u16,0));
            let x=a.redo_bytes(&buf).unwrap();assert_eq!(x.len(),n as usize);
            assert!(a.undo_bytes(&buf).unwrap().is_empty());
            if j==1{
                let count=name_dump(x);
                println!("names {} {} {} {}",i,l,n,count);
            } else {
                let (size,cap,allocated)=table(x,j,g);
                println!("table {} {} {} {} {} {} {}",i,j,l,n,size,cap,allocated);
            }
            if i==1&&j==2{assert_eq!(phys,[46,2]);}
            else if i==0{assert_eq!(phys,[2]);}else{assert_eq!(phys,[46]);}
        }
    }
    let si=[(1061251,32,391),(1062161,33,393),(1068071,33,393),(1068435,37,401),
        (1068801,38,403),(1069189,39,405),(1071315,32,391),(1071678,40,407),
        (1072052,41,409),(1072423,42,411)];
    for (lsn,file,lcn) in si{
        let (h,a,b,_)=action(&pages,g,lsn);
        assert_eq!((a.redo,a.undo,a.redo_len,a.undo_len),(7,7,64,64));
        assert_eq!((a.record_offset,a.attr_offset,a.target_blocks,a.target_attr,
                    a.cluster_block_offset,a.target_vcn,a.lcn_count),(56,32,2,24,0,file*2,2));
        assert_eq!((a.lcn(&b,0).unwrap(),a.lcn(&b,1).unwrap()),(lcn,lcn+1));
        let diff=a.redo_bytes(&b).unwrap().iter().zip(a.undo_bytes(&b).unwrap())
            .enumerate().filter_map(|(i,(x,y))|if x!=y{Some(i)}else{None}).collect::<Vec<_>>();
        assert!(!diff.is_empty()&&*diff.last().unwrap()<16);
        let mut next=g.decode(lsn).unwrap();
        next.offset+=RECORD_HEADER+(b.len()+7)/8*8;
        let successor=g.encode(next).unwrap();
        let (hh,act,_,_)=action(&pages,g,successor);
        assert_eq!((hh.transaction,hh.prev,hh.undo_next),(h.transaction,h.lsn,0));
        assert_eq!((act.redo,act.undo),(27,1));
        println!("si {} {} {} {} {} {} {}",lsn,file,lcn,diff.len(),diff[0],
                 diff.last().unwrap(),successor);
    }
    for lsn in [1061114,1062275,1065071,1067203,1067887,1069005,1069950,1071139,1071882]{
        let (_,a,b,_)=action(&pages,g,lsn);
        assert_eq!((a.redo,a.undo,a.redo_len,a.undo_len,a.target_vcn),(7,7,40,40,10));
        let last=a.redo_bytes(&b).unwrap().iter().zip(a.undo_bytes(&b).unwrap())
            .enumerate().filter_map(|(i,(x,y))|if x!=y{Some(i)}else{None}).last().unwrap();
        assert!(last>=16);
        println!("short {} {}",lsn,last);
    }
    println!("exact-wire-roundtrips-ok");
}


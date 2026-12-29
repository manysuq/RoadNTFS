// SPDX-License-Identifier: GPL-2.0-only
// In-memory field/extent tests only; no storage or crash/recovery simulations.
use native_lfs_wire::*;

fn g()->Geometry {Geometry::new(2*1024*1024).unwrap()}
fn loc(page:usize,offset:usize)->u64{g().encode(Location{seq:2,page,offset}).unwrap()}
fn bytes16(b:&mut[u8],i:usize,x:u16){b[i..i+2].copy_from_slice(&x.to_le_bytes());}
fn bytes32(b:&mut[u8],i:usize,x:u32){b[i..i+4].copy_from_slice(&x.to_le_bytes());}

#[test]
fn native_sequence_geometry_exact_boundaries() {
    let a=g();assert_eq!(a.seq_bits(),45);assert_eq!(a.offset_bits(),19);
    assert_eq!(a.encode(Location{seq:2,page:47,offset:3464}).unwrap(),1073073);
    for seq in [0,1,2,(1u64<<45)-1] {
        for page in [4,5,47,511] {
            for offset in [64,72,4048] {
                let x=Location{seq,page,offset};
                assert_eq!(a.decode(a.encode(x).unwrap()).unwrap(),x);
            }
        }
    }
    assert!(a.encode(Location{seq:1u64<<45,page:4,offset:64}).is_err());
    assert!(a.encode(Location{seq:2,page:3,offset:64}).is_err());
    assert!(a.encode(Location{seq:2,page:512,offset:64}).is_err());
    assert!(a.encode(Location{seq:2,page:4,offset:65}).is_err());
    assert!(a.encode(Location{seq:2,page:4,offset:4056}).is_err());
    assert!(a.decode(0).is_err());
    assert!(a.decode((2u64<<19)|(1u64<<18)).is_err()); // spare offset bit
    assert_eq!(Geometry::new(2*1024*1024-PAGE as u64).unwrap().seq_bits(),46);
    assert!(Geometry::new(2*1024*1024-1).is_err());
}

#[test]
fn explicit_restart_structure_and_exact_usa() {
    let s=Restart{chkdsk_lsn:0,current:loc(47,3464),free:u16::MAX,in_use:0,
        flags:0,seq_bits:45,log_bytes:g().bytes(),last_client_len:112,revision:73,
        client_oldest:loc(47,2736),client_restart:loc(47,3464),client_sequence:0};
    let mut b=[0u8;PAGE];
    s.encode(&mut b,g()).unwrap();
    // Distinct bytes in the decoded data trailers, not crash simulation.
    for i in 1..=8 {bytes16(&mut b,i*SECTOR-2,(0x100+i) as u16);}
    let raw=protect(&b,Magic::Restart,0x55aa).unwrap();
    assert_eq!(&raw[0..8],b"RSTR\x1e\0\t\0");
    assert_eq!(&raw[64..68],&45u32.to_le_bytes());
    for i in 1..=8{
        assert_eq!(&raw[i*SECTOR-2..i*SECTOR],&0x55aau16.to_le_bytes());
        assert_eq!(&raw[30+2*i..32+2*i],&(0x100+i as u16).to_le_bytes());
    }
    let decoded=unprotect(&raw,Magic::Restart).unwrap();
    assert_eq!(Restart::decode(&decoded,g()).unwrap(),s);
    assert_eq!(protect(&decoded,Magic::Restart,0x55aa).unwrap(),raw);
    assert!(protect(&b,Magic::Restart,0).is_err());
    assert!(unprotect(&raw[..PAGE-8],Magic::Restart).is_err());
    assert!(unprotect(&raw,Magic::Record).is_err());
    let mut bad=s;bad.seq_bits=46;assert!(bad.encode(&mut b,g()).is_err());
    bad=s;bad.client_restart=loc(48,64);assert!(bad.encode(&mut b,g()).is_err());
}

#[test]
fn tail_location_and_record_header_link_roundtrip() {
    let p=RecordPage{place:PagePlace::Tail{physical:2,destination:47},
        last_or_destination:47*4096,flags:1,count:1,position:1,next_offset:3624,
        last_end_lsn:loc(47,3464)};
    let h=RecordHeader{lsn:loc(47,3464),prev:0,undo_next:0,client_len:112,
        client_sequence:0,client_index:0,record_type:2,transaction:0,flags:0};
    let mut b=[0u8;PAGE];p.encode(&mut b,g()).unwrap();
    h.encode(&mut b[3464..],g()).unwrap();
    let raw=protect(&b,Magic::Record,17).unwrap();
    assert_eq!(&raw[..8],b"RCRD(\0\t\0");
    let q=unprotect(&raw,Magic::Record).unwrap();
    let page=RecordPage::decode(&q,2,g()).unwrap();assert_eq!(page,p);
    let hd=RecordHeader::decode(&q[3464..],g()).unwrap();assert_eq!(hd,h);
    hd.verify_location(g(),page,3464).unwrap();
    assert!(hd.verify_location(g(),page,3456).is_err());
    assert_eq!(protect(&q,Magic::Record,17).unwrap(),raw);
    let mut wrong=p;wrong.place=PagePlace::Tail{physical:3,destination:46};
    assert!(wrong.encode(&mut b,g()).is_err());
    let mut wrong=h;wrong.prev=h.lsn;assert!(wrong.encode(&mut b[3464..],g()).is_err());
}

#[test]
fn action_equal_length_suffix_and_bounds() {
    let h=ActionHeader{redo:7,undo:7,redo_offset:40,redo_len:40,
        undo_offset:80,undo_len:40,target_attr:24,lcn_count:1,
        record_offset:56,attr_offset:32,cluster_block_offset:0,target_blocks:2,target_vcn:16};
    let mut red=[0u8;40];let undo=[0u8;40];red[..16].fill(3);
    let mut b=[0u8;120];h.encode(&mut b,&[20],&red,&undo).unwrap();
    let x=ActionHeader::decode(&b).unwrap();assert_eq!(x,h);
    assert_eq!(x.lcn(&b,0),Ok(20));
    assert_eq!(x.redo_bytes(&b).unwrap(),red);
    assert_eq!(x.undo_bytes(&b).unwrap(),undo);
    assert!(x.lcn(&b,1).is_err());
    assert!(ActionHeader::decode(&b[..119]).is_err());
    let mut bad=h;bad.undo_offset=48;assert!(bad.encode_header(&mut b).is_err());
    bad=h;bad.lcn_count=5;assert!(bad.encode_header(&mut b).is_err());
    bad=h;bad.redo_offset=32;assert!(bad.encode_header(&mut b).is_err());
    let mut same=h;same.undo_offset=40;
    assert!(same.encode(&mut b,&[20],&red,&undo).is_err());
    same.encode(&mut b,&[20],&red,&red).unwrap();
}

#[test]
fn checkpoint_reference_pairs_roundtrip() {
    let p=Checkpoint{start:loc(4,64),table_lsns:[loc(4,112),loc(4,232),0,0],
        table_lengths:[64,12,0,0],usn_restart_offset:0,last_lsn:0,cluster_bytes:4096,
        reserved:123,usn_reference:0,usn_base:0,oldest:loc(4,64)};
    let end=loc(4,344);let mut b=[0u8;112];
    p.encode(&mut b,g(),end).unwrap();
    assert_eq!(Checkpoint::decode(&b,g(),end).unwrap(),p);
    let mut bad=p;bad.table_lsns[2]=loc(4,64);assert!(bad.encode(&mut b,g(),end).is_err());
    bad=p;bad.table_lsns[0]=end;assert!(bad.encode(&mut b,g(),end).is_err());
    assert!(Checkpoint::decode(&b[..111],g(),end).is_err());
}

#[test]
fn restart_table_extent_and_free_list() {
    let t=TableHeader{entry_size:40,capacity:3,allocated:1,reserved:[0;3],
        free_goal:u32::MAX,first_free:64,last_free:104};
    let oa=OpenAttribute{bytes_per_index:0,ty:0x80,flags_raw:0,file_reference:1u64<<48,
        open_lsn:loc(4,64),opaque:0};
    let mut b=[0u8;144];
    oa.encode(&mut b[24..64]).unwrap();bytes32(&mut b,64,104);
    t.encode(&mut b).unwrap();
    let a=TableHeader::decode(&b).unwrap();assert_eq!(a,t);
    let mut invalid=t;invalid.entry_size=0;assert!(invalid.at_offset(&b,24).is_err());
    assert_eq!(OpenAttribute::decode(a.at_offset(&b,24).unwrap()).unwrap(),oa);
    assert!(a.at_offset(&b,25).is_err());assert!(a.entry(&b,3).is_err());
    assert!(TableHeader::decode(&b[..143]).is_err());
    // Invalid table link and inconsistent cardinality, no image/device writes.
    bytes32(&mut b,104,64);assert!(TableHeader::decode(&b).is_err());
    bytes32(&mut b,104,0);bytes16(&mut b,4,2);assert!(TableHeader::decode(&b).is_err());
}
#[test]
fn typed_dirty_and_transaction_entries() {
    let dp=DirtyPage{target_attr:24,transfer_len:4096,lcn_count:1,
        vcn:16,oldest:loc(4,64)};
    let mut b=[0u8;40];dp.encode(&mut b,&[20]).unwrap();
    let d=DirtyPage::decode(&b).unwrap();assert_eq!(d,dp);assert_eq!(d.lcn(&b,0),Ok(20));
    assert!(d.lcn(&b,1).is_err());
    assert!(dp.encode(&mut b,&[]).is_err());
    let tr=Transaction{state:1,reserved:[0;3],first:loc(4,64),
        prev:loc(4,112),undo_next:loc(4,64),undo_records:1,undo_len:40};
    tr.encode(&mut b,g()).unwrap();assert_eq!(Transaction::decode(&b,g()).unwrap(),tr);
    let mut bad=tr;bad.state=4;assert!(bad.encode(&mut b,g()).is_err());
}


#[test]
fn name_entry_wire_and_terminator() {
    let name=AttributeName{slot:64,utf16le:&[b'A',0,b'B',0]};
    let mut b=[0u8;14];
    assert_eq!(name.encode(&mut b).unwrap(),10);
    let (a,n)=AttributeName::decode_prefix(&b).unwrap().unwrap();
    assert_eq!((a,n),(name,10));
    assert_eq!(AttributeName::decode_prefix(&b[n..]).unwrap(),None);
    assert!(AttributeName::decode_prefix(&b[..9]).is_err());
    let bad=AttributeName{slot:0,utf16le:&[b'A',0]};
    assert!(bad.encode(&mut b).is_err());
}

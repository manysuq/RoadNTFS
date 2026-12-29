// SPDX-License-Identifier: GPL-2.0-only
// Static resident-I30 example, no storage IO.
use standard_direct_native::{parent as p,Times,GROUP};
const R:usize=1024;
fn w16(b:&mut[u8],i:usize,x:u16){b[i..i+2].copy_from_slice(&x.to_le_bytes())}
fn w32(b:&mut[u8],i:usize,x:u32){b[i..i+4].copy_from_slice(&x.to_le_bytes())}
fn w64(b:&mut[u8],i:usize,x:u64){b[i..i+8].copy_from_slice(&x.to_le_bytes())}
fn r16(b:&[u8],i:usize)->u16{u16::from_le_bytes(b[i..i+2].try_into().unwrap())}
const BIND:p::Binding=p::Binding{file:64,file_seq:1,parent:5,parent_seq:5,volume_clusters:32768};
fn start(id:u32,seq:u16,flags:u16,used:u32,tag:u16)->[u8;R]{
    let mut x=[0;R];x[..4].copy_from_slice(b"FILE");
    w16(&mut x,4,48);w16(&mut x,6,3);w64(&mut x,8,7);
    w16(&mut x,16,seq);w16(&mut x,18,1);w16(&mut x,20,56);w16(&mut x,22,flags);
    w32(&mut x,24,used);w32(&mut x,28,R as u32);w32(&mut x,44,id);
    w16(&mut x,48,tag);w16(&mut x,50,0x1234);w16(&mut x,52,0xabcd);
    w16(&mut x,510,tag);w16(&mut x,1022,tag);x
}
fn value(x:&mut[u8],start:usize,kind:u32,attrlen:u32,offset:u16,len:u32){
    w32(x,start,kind);w32(x,start+4,attrlen);w32(x,start+16,len);w16(x,start+20,offset);
}
fn key(size:u64,t:Times)->[u8;76]{
    let mut n=[0;76];w64(&mut n,0,5|(5<<48));w64(&mut n,8,10);
    w64(&mut n,16,t.mtime);w64(&mut n,24,t.ctime);w64(&mut n,32,40);
    w64(&mut n,40,8192);w64(&mut n,48,size);w32(&mut n,56,0x20);n[64]=5;
    for(i,c)in b"t.bin".iter().enumerate(){w16(&mut n,66+2*i,u16::from(*c));}
    n
}
fn target(tag:u16)->[u8;GROUP]{
    let mut x=start(64,1,1,312,tag);
    value(&mut x,56,0x10,72,24,48);
    for(i,t)in[10,20,30,40].into_iter().enumerate(){w64(&mut x,80+8*i,t)}
    w32(&mut x,112,0x20);
    value(&mut x,128,0x30,104,24,76);
    x[152..228].copy_from_slice(&key(0,Times{mtime:20,ctime:30}));
    w32(&mut x,232,0x80);w32(&mut x,236,72);x[240]=1;
    w64(&mut x,256,1);w16(&mut x,264,64);
    for p0 in[272,280,288]{w64(&mut x,p0,8192);}
    x[296..300].copy_from_slice(&[0x11,2,20,0]);w32(&mut x,304,u32::MAX);
    let mut z=[0x31;GROUP];z[..R].copy_from_slice(&x);z
}
fn parent(tag:u16)->[u8;GROUP]{
    let mut x=start(5,5,3,240,tag);
    value(&mut x,56,0x90,176,32,144);
    x[65]=4;w16(&mut x,66,24);x[80..88].copy_from_slice(b"$\0I\x003\x000\0");
    // Root value begins at 88, first entry at 120.
    w32(&mut x,88,0x30);w32(&mut x,92,1);w32(&mut x,96,4096);x[100]=1;
    w32(&mut x,104,16);w32(&mut x,108,128);w32(&mut x,112,128);
    w64(&mut x,120,64|(1<<48));w16(&mut x,128,96);w16(&mut x,130,76);
    x[136..212].copy_from_slice(&key(8192,Times{mtime:20,ctime:30}));
    w16(&mut x,224,16);w16(&mut x,228,2);
    w32(&mut x,232,u32::MAX);
    let mut z=[0x62;GROUP];z[R..2*R].copy_from_slice(&x);z
}
fn table()->Vec<u8>{
    let mut t=vec![0;131072];
    for c in 0..65536usize {
        w16(&mut t,2*c,(if (97..=122).contains(&c){c-32}else{c})as u16);
    }
    t
}
fn snap<'a>(t:&'a[u8;GROUP],parent:&'a[u8;GROUP],up:&'a[u8])->p::Snapshot<'a>{
    p::Snapshot{target:t,parent,pages:&[],upcase:up}
}
#[test]
fn exact_resident_duplicate_and_readmission(){
    let t=target(65534);let par=parent(20);let up=table();let seed=snap(&t,&par,&up);
    let a=p::admit(seed,seed,BIND).unwrap();
    assert_eq!((a.initial_exact,a.keys,a.pages,a.depth,a.location),(true,1,0,1,p::Location::Resident{offset_in_file:144}));
    let times=Times{mtime:111,ctime:222};let next=p::next(seed,seed,BIND,times).unwrap();
    assert!(next.index.is_none());
    let mut expected_t=t;let mut expected_p=par;
    w64(&mut expected_t,88,111);w64(&mut expected_t,96,222);
    expected_t[160..216].copy_from_slice(&key(8192,times)[8..64]);
    expected_p[R+144..R+200].copy_from_slice(&key(8192,times)[8..64]);
    for off in [48,510,1022]{w16(&mut expected_t,off,1);w16(&mut expected_p,R+off,21);}
    assert_eq!(next.target,expected_t);assert_eq!(next.parent,expected_p);
    let state=snap(&next.target,&next.parent,&up);
    let c=p::admit(seed,state,BIND).unwrap();
    assert!(!c.initial_exact);assert_eq!(c.times,times);
    let later=p::next(seed,state,BIND,Times{mtime:333,ctime:334}).unwrap();
    assert_eq!(r16(&later.target,48),2);assert_eq!(r16(&later.parent,R+48),22);
}
#[test]
fn independently_incompatible_reference_and_collateral_declarations(){
    let t=target(8);let par=parent(9);let mut up=table();let seed=snap(&t,&par,&up);
    let mut bad=par;w64(&mut bad,R+120,65|(1<<48));
    assert!(p::admit(snap(&t,&bad,&up),snap(&t,&bad,&up),BIND).is_err());
    let mut bad=par;bad[R+136]^=1;
    assert!(p::admit(snap(&t,&bad,&up),snap(&t,&bad,&up),BIND).is_err());
    let mut other=t;other[3*R+9]^=1;
    assert!(p::admit(seed,snap(&other,&par,&up),BIND).is_err());
    up[2*97]=97;up[2*97+1]=0;
    assert!(p::admit(snap(&t,&par,&up),snap(&t,&par,&up),BIND).is_err());
}

#[test]
fn external_locator_refuses_resident_tree(){
    let t=target(8);let par=parent(9);let up=table();let seed=snap(&t,&par,&up);
    assert!(p::admit(seed,seed,BIND).is_ok());
    assert!(matches!(p::locate_in(seed,seed,BIND,&mut Box::new(p::Workspace::EMPTY)),Err(standard_direct_native::Error::Unsupported)));
}

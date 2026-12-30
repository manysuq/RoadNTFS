// SPDX-License-Identifier: GPL-2.0-only
// Bounded standalone generator: one #97 4K/1K SI+Forget tail and cohort.
// Inputs are 4096-byte synthetic page arrays only. No disk/device interface.
use std::{env,fs,io::Write,path::Path};
const PAGE: usize=4096;
const FILE: usize=1024;
type Pg=[u8;PAGE];
type Fr=[u8;FILE];
type Res<T>=Result<T,&'static str>;
fn g16(a:&[u8],p:usize)->u16{u16::from_le_bytes(a[p..p+2].try_into().unwrap())}
fn g32(a:&[u8],p:usize)->u32{u32::from_le_bytes(a[p..p+4].try_into().unwrap())}
fn g64(a:&[u8],p:usize)->u64{u64::from_le_bytes(a[p..p+8].try_into().unwrap())}
fn s16(a:&mut[u8],p:usize,v:u16){a[p..p+2].copy_from_slice(&v.to_le_bytes())}
fn s32(a:&mut[u8],p:usize,v:u32){a[p..p+4].copy_from_slice(&v.to_le_bytes())}
fn s64(a:&mut[u8],p:usize,v:u64){a[p..p+8].copy_from_slice(&v.to_le_bytes())}
fn fixed<const N:usize>(raw:&[u8;N],magic:&[u8;4])->Res<[u8;N]>{
    if &raw[..4]!=magic||N%512!=0{return Err("signature/geometry")}
    let off=g16(raw,4) as usize;let n=g16(raw,6) as usize;
    if off<8||n!=N/512+1||off+2*n>510{return Err("USA bounds")}
    let mut x=*raw;let t=g16(raw,off);
    if t==0||t==u16::MAX{return Err("unsupported tag")}
    for i in 1..n{let end=i*512-2;if g16(raw,end)!=t{return Err("USA mismatch")} s16(&mut x,end,g16(raw,off+2*i));}
    Ok(x)
}
fn protect<const N:usize>(fixed:&[u8;N],newtag:u16)->Res<[u8;N]>{
    let off=g16(fixed,4) as usize;let n=g16(fixed,6) as usize;
    if n!=N/512+1||off<8||off+2*n>510||newtag==0||newtag==u16::MAX{return Err("protect geometry/tag")}
    let mut x=*fixed;s16(&mut x,off,newtag);
    for i in 1..n{let end=i*512-2;s16(&mut x,off+2*i,g16(fixed,end));s16(&mut x,end,newtag);}
    Ok(x)
}
fn record(lsn:u64,prev:u64,flags:u16,body:&[u8])->Vec<u8>{
    assert!(body.len()%8==0);
    let mut a=vec![0;48+body.len()];
    s64(&mut a,0,lsn);s64(&mut a,8,prev);s32(&mut a,24,body.len() as u32);
    s32(&mut a,32,1);s32(&mut a,36,24);s16(&mut a,40,flags);
    a[48..].copy_from_slice(body);a
}
fn action(old:&Fr,new:&Fr)->[u8;168]{
    // Exact #97 shape; independently read SI offsets from actual FILE, above.
    let mut a=[0u8;168];let vals=[7,7,40,63,104,63,24,1,56,33,4,2];
    for (i,v) in vals.iter().enumerate(){s16(&mut a,i*2,*v)}
    s64(&mut a,24,9);s64(&mut a,32,85854);
    a[40..103].copy_from_slice(&new[89..152]);
    a[104..167].copy_from_slice(&old[89..152]);a
}
fn forget()->[u8;40]{
    // Exact observed native fixed-size terminal, not invented Commit.
    let mut a=[0u8;40];let vals=[27,1,40,0,40,0,24,0,0,0,0,2];
    for (i,v) in vals.iter().enumerate(){s16(&mut a,i*2,*v)}
    a[32..40].fill(0xff);a
}
#[derive(Clone)]
struct Tx{tail:Pg,home:Pg,update:u64,terminal:u64,newtag:u16}
fn produce(active:&Pg,inactive:&Pg,home:&Pg,delta:u64)->Res<Tx>{
    if delta==0||delta%256!=0{return Err("bounded SI change must preserve first timestamp byte")}
    let active_fixed=fixed(active,b"RCRD")?;
    let inactive_fixed=fixed(inactive,b"RCRD")?;
    if g64(&active_fixed,8)!=26*4096||g64(&inactive_fixed,8)!=26*4096||
       g16(&active_fixed,20)!=1||g16(&active_fixed,22)!=1||g32(&active_fixed,16)&1==0||
       g64(&active_fixed,32)!=0x20352d||g64(&inactive_fixed,32)!=0x203477||
       g16(&active_fixed,24)!=2568{return Err("unexpected observed baseline")}
    let old0:Fr=home[2048..3072].try_into().unwrap();let old=fixed(&old0,b"FILE")?;
    if g32(&old,44)!=38||g16(&old,16)!=1||g16(&old,18)!=1||g64(&old,8)!=0x20317e||
       g16(&old,20)!=56||g32(&old,56)!=0x10||g32(&old,60)!=96||old[64]!=0||
       g32(&old,72)!=72||g16(&old,76)!=24{return Err("unsupported FILE/SI fixture")}
    let mut new=old;
    for off in [88,96]{let before=g64(&old,off);let next=before.checked_add(delta).ok_or("time overflow")?;s64(&mut new,off,next);}
    if new[88]!=old[88]||new[96]!=old[96]||new[80..88]!=old[80..88]||new[104..152]!=old[104..152]{return Err("SI scope")}
    let start=g16(&active_fixed,24) as usize;
    let seq=g64(&active_fixed,32)>>20;
    // 44-bit sequence width for exact observed 4,997,120-byte LFS.
    let lsn=(seq<<20)|((26*PAGE+start) as u64/8);
    let first=record(lsn,0,0,&action(&old,&new));let second_off=start+first.len();
    let term=(seq<<20)|((26*PAGE+second_off) as u64/8);
    let last=record(term,lsn,2,&forget());let end=second_off+last.len();
    if end>PAGE-48{return Err("no space without wrap")}
    let mut tail=active_fixed;
    // Only the unused forward suffix is reserved; historical root records stay exact.
    tail[start..].fill(0);tail[start..second_off].copy_from_slice(&first);
    tail[second_off..end].copy_from_slice(&last);
    s16(&mut tail,24,end as u16);s64(&mut tail,32,term);
    let a_tag=g16(active,40);let b_tag=g16(inactive,40);
    let newtag=a_tag.max(b_tag).checked_add(1).ok_or("tag overflow")?;
    if newtag==a_tag||newtag==b_tag||newtag==u16::MAX{return Err("no fresh tag")}
    // Conservative new-tag policy, NOT claimed to be the observed Windows tag schedule.
    let tail=protect(&tail,newtag)?;
    s64(&mut new,8,lsn);let fixed_new=protect(&new,g16(&old,48)+1)?;
    let mut newhome=*home;
    for i in [0,1]{
        let raw:Fr=home[i*FILE..(i+1)*FILE].try_into().unwrap();
        let data=fixed(&raw,b"FILE")?;if g32(&data,44)!=(36+i) as u32{return Err("neighbor identity")}
        let n=protect(&data,g16(&data,48)+1)?;
        newhome[i*FILE..(i+1)*FILE].copy_from_slice(&n);
    }
    newhome[2048..3072].copy_from_slice(&fixed_new);
    // Exact observed cohort policy: unallocated zero slot3 stays unchanged.
    if home[3072..].iter().any(|&b|b!=0){return Err("unexpected neighbor slot3")}
    Ok(Tx{tail,home:newhome,update:lsn,terminal:term,newtag})
}
#[derive(Clone,Copy,PartialEq,Eq)]
enum Recovery{Old,Redo,Already,Refuse}
fn cut(old:&Pg,new:&Pg,mask:u8)->Pg{
    let mut x=*old;
    for i in 0..8{if mask&(1<<i)!=0{x[i*512..(i+1)*512].copy_from_slice(&new[i*512..(i+1)*512]);}}
    x
}
fn recover(inactive:&Pg,tx:&Tx,oldhome:&Pg,tail:&Pg,home:&Pg)->(Recovery,Option<Pg>){
    // Complete actual generated conductive tail is the decision candidate:
    // independent rooted wire reachability is separately checked by Python.
    if tail==&tx.tail {
        for i in 0..8{
            let s=i*512;let end=s+512;
            if home[s..end]!=oldhome[s..end]&&home[s..end]!=tx.home[s..end]{return(Recovery::Refuse,None)}
        }
        if home==&tx.home{return(Recovery::Already,Some(tx.home))}
        return(Recovery::Redo,Some(tx.home));
    }
    // A qualified inactive predecessor, or an invalid torn inactive tail,
    // is not a decision. Exact active tail/root fallback checked independently.
    if (tail==inactive||fixed(tail,b"RCRD").is_err())&&home==oldhome{return(Recovery::Old,Some(*oldhome))}
    (Recovery::Refuse,None)
}
fn classify_counts(inactive:&Pg,tx:&Tx,oldhome:&Pg)->([u32;4],[u32;4],u32){
    let mut counts=[0u32;4];let mut repeat=[0u32;4];let mut bad=0;
    let index=|r|match r{Recovery::Old=>0,Recovery::Redo=>1,Recovery::Already=>2,Recovery::Refuse=>3};
    for t in 0..=255u8{
        let tail=cut(inactive,&tx.tail,t);
        for h in 0..=255u8{
            let home=cut(oldhome,&tx.home,h);let(r,v)=recover(inactive,tx,oldhome,&tail,&home);
            counts[index(r)]+=1;
            if let Some(b)=v{if r==Recovery::Old{assert_eq!(b,*oldhome)}else{assert_eq!(b,tx.home)}}
        }
    }
    // Repeated interrupted redo owns the same NEW cohort; completed NEW
    // sectors never revert. No real device atomicity assumption is hidden.
    for h in 0..=255u8{
        for again in 0..=255u8{
            let x=cut(oldhome,&tx.home,h|again);let(r,v)=recover(inactive,tx,oldhome,&tx.tail,&x);
            repeat[index(r)]+=1;assert_eq!(v,Some(tx.home));
        }
    }
    // Out-of-family bit flips in every byte of exact new home are refused;
    // a flip indistinguishable from an allowed old/new sector is an allowed tear.
    for i in 0..PAGE{
        let mut x=tx.home;x[i]^=0x80;
        let s=i/512*512;let end=s+512;
        if x[s..end]!=oldhome[s..end]&&x[s..end]!=tx.home[s..end]{
            assert!(recover(inactive,tx,oldhome,&tx.tail,&x).0==Recovery::Refuse);bad+=1;
        }
    }
    (counts,repeat,bad)
}
fn readpage(path:&Path)->Pg{
    let m=fs::symlink_metadata(path).expect("synthetic page metadata");
    assert!(m.is_file()&&m.len()==4096,"regular 4096-byte page only");
    let b=fs::read(path).expect("read synthetic page array");b.try_into().expect("4096-byte page required")
}
fn writepage(path:&Path,b:&Pg){
    fs::OpenOptions::new().write(true).create_new(true).open(path).unwrap().write_all(b).unwrap();
}
fn main(){
    let a:Vec<_>=env::args().collect();assert_eq!(a.len(),4,"input-dir output-dir positive delta");
    let i=Path::new(&a[1]);let o=Path::new(&a[2]);let delta=a[3].parse::<u64>().expect("delta");
    let active=readpage(&i.join("active-tail.bin"));let inactive=readpage(&i.join("inactive-tail.bin"));let home=readpage(&i.join("old-home.bin"));
    let tx=produce(&active,&inactive,&home,delta).expect("bounded native candidate");
    let(cnt,rep,bad)=classify_counts(&inactive,&tx,&home);
    writepage(&o.join("new-tail.bin"),&tx.tail);writepage(&o.join("new-home.bin"),&tx.home);
    println!("{{\"update\":{},\"terminal\":{},\"newtail_usa\":{},\"delta\":{},\"cut_counts\":{:?},\"repeat_counts\":{:?},\"out_of_family_refused\":{}}}",tx.update,tx.terminal,tx.newtag,delta,cnt,rep,bad);
}

// SPDX-License-Identifier: GPL-2.0-only
// Pure fixed-size extent codec. No heap, platform I/O, unsafe or stored physical targets.
// For every virtual cluster, owner 1 receives exactly the candidate owner 0
// did not take: the on-disk allocation bitmap is invariant.
pub const PAGES:usize=4096;
pub const MASK:usize=PAGES/8;

#[derive(Debug,PartialEq,Eq)]
pub enum PlanError{Capacity,Identity,Encoding}
pub fn side(mask:&[u8;MASK],v:usize)->usize {
    usize::from((mask[v/8]>>(v%8))&1)
}
fn width(x:i64)->usize {
    let a=x.to_le_bytes();let mut n=a.len();
    while n>1&&((a[n-1]==0&&a[n-2]&0x80==0)||(a[n-1]==0xff&&a[n-2]&0x80!=0)){n-=1;}
    n
}
// Emit canonical mapping pairs into caller-owned private scratch. Refusals
// never touch on-disk bytes. Require identical positive/signed semantics
// to the pre-existing independent ntfs-3g fixture oracle.
pub fn encode(mask:&[u8;MASK],owner:usize,bases:[u64;2],out:&mut [u8],max_runs:usize)
     ->Result<(usize,usize),PlanError>{
    if owner>1||bases[0]==0||bases[1]==0||bases[0].abs_diff(bases[1])<PAGES as u64||
       bases.iter().any(|b|*b>i64::MAX as u64-PAGES as u64){return Err(PlanError::Identity);}
    let mut v=0;let mut pos=0;let mut prev=0_i64;let mut count=0;
    while v<PAGES {
        let start=v;let k=side(mask,v);v+=1;
        while v<PAGES&&side(mask,v)==k{v+=1;}
        count+=1;if count>max_runs{return Err(PlanError::Capacity);}
        let total=(v-start)as i64;let l=(bases[owner^k]+start as u64)as i64;
        let delta=l.checked_sub(prev).ok_or(PlanError::Encoding)?;prev=l;
        let (ln,dn)=(width(total),width(delta));let need=1+ln+dn;
        let dst=out.get_mut(pos..pos+need).ok_or(PlanError::Capacity)?;
        dst[0]=(dn<<4|ln)as u8;
        dst[1..1+ln].copy_from_slice(&total.to_le_bytes()[..ln]);
        dst[1+ln..].copy_from_slice(&delta.to_le_bytes()[..dn]);pos+=need;
    }
    *out.get_mut(pos).ok_or(PlanError::Capacity)?=0;
    Ok((pos+1,count))
}
#[cfg(test)]
mod tests{
use super::*;
fn read(bytes:&[u8])->i64{
    let mut a=[if bytes.last().unwrap()&128!=0{255}else{0};8];a[..bytes.len()].copy_from_slice(bytes);i64::from_le_bytes(a)
}
fn decode(bytes:&[u8])->Vec<u64>{
    let mut p=0;let mut l=0_i64;let mut result=Vec::new();
    while bytes[p]!=0{let t=bytes[p];p+=1;let a=(t&15)as usize;let b=(t>>4)as usize;
        let n=read(&bytes[p..p+a]);p+=a;l+=read(&bytes[p..p+b]);p+=b;
        assert!(n>0&&l>0);for i in 0..n{result.push((l+i)as u64);}
    }assert_eq!(p+1,bytes.len());result
}
#[test]
fn reciprocal_under_overlapping_patches(){
    let bases=[190,73000];let mut mask=[0;MASK];let mut rng=7_u32;
    for _ in 0..45{
        rng=rng.wrapping_mul(1664525).wrapping_add(1013904223);
        let start=(rng as usize)%4000; let n=1+(rng.rotate_right(12)%90)as usize;
        for i in start..start+n{mask[i/8]^=1<<(i%8);}
        for o in 0..2{let mut buf=[0;1024];let (used,_)=encode(&mask,o,bases,&mut buf,256).unwrap();
            let mapped=decode(&buf[..used]);assert_eq!(mapped.len(),PAGES);
            for (i,p) in mapped.into_iter().enumerate(){assert_eq!(p,bases[o^side(&mask,i)]+i as u64);}
        }
    }
}
#[test]
fn refuses_nonreciprocal_or_unrepresentable_extents(){
    let mask=[0x55;MASK]; let mut out=[0;512];
    assert_eq!(encode(&mask,0,[1,1],&mut out,32),Err(PlanError::Identity));
    assert_eq!(encode(&mask,2,[1,8192],&mut out,32),Err(PlanError::Identity));
    assert_eq!(encode(&mask,0,[1,8192],&mut out,32),Err(PlanError::Capacity));
    assert_eq!(encode(&[0;MASK],0,[1,8192],&mut out[..2],32),Err(PlanError::Capacity));
}
}

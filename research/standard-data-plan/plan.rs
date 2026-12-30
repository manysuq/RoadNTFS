// SPDX-License-Identifier: GPL-2.0-only
// Internal immutable schedule, never an externally parsed on-disk format.
// Build from every canonical group once, and preserve exact raw coverage.
const B: usize = 4096;
const RS: usize = 1024;
const MAX_GROUPS: usize = 1024;
pub const MAX_SPAN: usize = 128 * 1024;
const HEADER: usize = 16;
const ENTRY: usize = 24;
pub const PLAN_BYTES: usize = HEADER + MAX_GROUPS * ENTRY;
const BAD: i32 = -117;
type Res<T> = Result<T, i32>;
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct Group {
    pub disk: u64,
    pub len: usize,
    // 0 coherent disk; 1 initial clean guard; 2 and 3 initial home groups.
    pub kind: u64,
}
fn word(p:&[u8],at:usize)->Res<u64>{
    let s=p.get(at..at.checked_add(8).ok_or(BAD)?).ok_or(BAD)?;
    Ok(u64::from_le_bytes(s.try_into().map_err(|_|BAD)?))
}
fn set_word(p:&mut[u8],at:usize,x:u64)->Res<()>{
    p.get_mut(at..at.checked_add(8).ok_or(BAD)?).ok_or(BAD)?.copy_from_slice(&x.to_le_bytes());Ok(())
}
fn entry_at(n:usize)->Res<usize>{
    if n>=MAX_GROUPS{return Err(BAD);}
    HEADER.checked_add(n.checked_mul(ENTRY).ok_or(BAD)?).ok_or(BAD)
}
fn get(p:&[u8],n:usize)->Res<Group>{
    let at=entry_at(n)?;
    Ok(Group{disk:word(p,at)?,len:usize::try_from(word(p,at+8)?).map_err(|_|BAD)?,kind:word(p,at+16)?})
}
fn set(p:&mut[u8],n:usize,g:Group)->Res<()>{
    let at=entry_at(n)?;set_word(p,at,g.disk)?;
    set_word(p,at+8,g.len as u64)?;set_word(p,at+16,g.kind)
}
fn end(g:Group)->Res<u64>{
    let pages=g.len.checked_add(B-1).ok_or(BAD)?/B;
    g.disk.checked_add((pages.checked_mul(B).ok_or(BAD)?)as u64).ok_or(BAD)
}
fn shape(g:Group,remaining:usize,volume:u64)->Res<()>{
    if g.disk%B as u64!=0||g.len==0||g.len>MAX_SPAN||g.kind>3||
       g.len>remaining||g.len%RS!=0||(g.len<remaining&&g.len%B!=0)||
       (g.kind!=0&&g.len>B)||end(g)?>volume{return Err(BAD);}
    Ok(())
}
fn count(p:&[u8],raw_len:usize)->Res<usize>{
    if p.len()!=PLAN_BYTES||raw_len==0||raw_len>MAX_GROUPS*B||raw_len%RS!=0||
       word(p,8)?!=raw_len as u64{return Err(BAD);}
    let n=usize::try_from(word(p,0)?).map_err(|_|BAD)?;
    if n==0||n>raw_len.div_ceil(B)||n>MAX_GROUPS{return Err(BAD);}
    Ok(n)
}
fn validate(p:&[u8],raw_len:usize,volume:u64)->Res<usize>{
    let n=count(p,raw_len)?;let mut remaining=raw_len;
    for i in 0..n{let g=get(p,i)?;shape(g,remaining,volume)?;remaining-=g.len;}
    if remaining!=0{return Err(BAD);}
    Ok(n)
}
pub fn build(p:&mut[u8],raw_len:usize,volume:u64,mut resolve:impl FnMut(usize)->Res<Group>)->Res<usize>{
    if p.len()!=PLAN_BYTES||raw_len==0||raw_len>MAX_GROUPS*B||raw_len%RS!=0{return Err(BAD);}
    p.fill(0);let(mut at,mut n)=(0usize,0usize);
    while at<raw_len{
        let g=resolve(at)?;
        if g.len!=(raw_len-at).min(B){return Err(BAD);}
        shape(g,raw_len-at,volume)?;
        if n!=0&&g.kind==0{
            let last=get(p,n-1)?;
            if last.kind==0&&last.disk.checked_add(last.len as u64)==Some(g.disk)&&
               last.len.checked_add(g.len).ok_or(BAD)?<=MAX_SPAN{
                set(p,n-1,Group{len:last.len+g.len,..last})?;at+=g.len;continue;
            }
        }
        set(p,n,g)?;n+=1;at+=g.len;
    }
    set_word(p,0,n as u64)?;set_word(p,8,raw_len as u64)?;
    validate(p,raw_len,volume)?;
    // During admission only, reject any physical overlap between distinct
    // scheduled extents, even a partial logical tail occupies a full group.
    for i in 0..n{
        let a=get(p,i)?;let ea=end(a)?;
        for j in 0..i{let b=get(p,j)?;if a.disk<end(b)?&&b.disk<ea{return Err(BAD);}}
    }
    Ok(n)
}
pub fn compare(p:&[u8],raw_len:usize,volume:u64,mut equal:impl FnMut(Group,usize)->Res<bool>)->Res<bool>{
    // Check complete coverage and bounds before using any scheduled offset.
    // The immutable admitted schedule is never reconstructed from live data.
    let n=validate(p,raw_len,volume)?;let mut at=0;
    for i in 0..n{
        let g=get(p,i)?;
        if !equal(g,at)?{return Ok(false);}
        at+=g.len;
    }
    if at!=raw_len{return Err(BAD);}
    Ok(true)
}
#[cfg(test)]
mod tests{
    use super::*;
    const V:u64=128<<20;
    fn group(raw_len:usize,at:usize,disk:u64,kind:u64)->Group{Group{disk,len:(raw_len-at).min(B),kind}}
    #[test]fn exact_extent_and_special_partial(){
        let len=66*B+RS;let mut p=vec![0;PLAN_BYTES];let mut visited=vec![];
        let n=build(&mut p,len,V,|at|{
            let i=at/B;
            Ok(group(len,at,0x10000+at as u64,if i==0{1}else if i==33{2}else{0}))
        }).unwrap();
        assert_eq!(n,5);
        assert!(compare(&p,len,V,|g,at|{visited.push((g,at));Ok(true)}).unwrap());
        assert_eq!(visited.iter().map(|(g,_)|g.len).sum::<usize>(),len);
        assert_eq!(visited[0].0.kind,1);assert_eq!(visited[2].0.kind,2);
        assert_eq!(visited.last().unwrap().0.len,RS);
        let mut calls=0;
        assert!(!compare(&p,len,V,|_,_|{calls+=1;Ok(calls<3)}).unwrap());
        assert_eq!(calls,3);
        assert_eq!(compare(&p,len,V,|_,_|Err(-5)),Err(-5));
    }
    #[test]fn bad_coverage_alias_and_bounds(){
        let len=2*B;let mut p=vec![0;PLAN_BYTES];
        assert_eq!(build(&mut p,len,V,|at|Ok(group(len,at,0x20000,0))),Err(BAD));
        assert_eq!(build(&mut p,len,V,|at|Ok(group(len,at,V+at as u64,0))),Err(BAD));
        assert_eq!(build(&mut p,len,V,|at|Ok(group(len,at,0x20000+at as u64+1,0))),Err(BAD));
        build(&mut p,len,V,|at|Ok(group(len,at,0x20000+at as u64,0))).unwrap();
        set_word(&mut p,HEADER+8,B as u64).unwrap();
        assert_eq!(compare(&p,len,V,|_,_|panic!("invalid plan used")),Err(BAD));
    }
    #[test]fn maximum_disjoint_schedule(){
        let len=MAX_GROUPS*B;let mut p=vec![0;PLAN_BYTES];
        assert_eq!(build(&mut p,len,V,|at|Ok(group(len,at,0x20000+2*at as u64,0))).unwrap(),MAX_GROUPS);
        assert!(compare(&p,len,V,|g,at|{assert_eq!(g.disk,0x20000+2*at as u64);Ok(true)}).unwrap());
    }
}

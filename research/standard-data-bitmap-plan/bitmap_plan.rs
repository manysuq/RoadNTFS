// SPDX-License-Identifier: GPL-2.0-only
// Mount-owned Standard DATA-only exact current bitmap plan, NOT an
// on-disk format or authority. Construct only after independent full
// native ownership/alias validation and use only after exact current
// canonical MFT and full static context equality.
const B:u64=4096;
const KEY:usize=4096;
pub const BYTES:usize=64;
const BAD:i32=-117;
type Res<T>=Result<T,i32>;

fn word(p:&[u8],at:usize)->Res<u64>{
    let end=at.checked_add(8).ok_or(BAD)?;
    Ok(u64::from_le_bytes(p.get(at..end).ok_or(BAD)?.try_into().map_err(|_|BAD)?))
}
fn set_word(p:&mut[u8],at:usize,x:u64)->Res<()>{
    let end=at.checked_add(8).ok_or(BAD)?;
    p.get_mut(at..end).ok_or(BAD)?.copy_from_slice(&x.to_le_bytes()); Ok(())
}
fn shape(volume:u64,m:usize,v:usize,bp:[u64;4])->Res<()>{
    // NTFS BPB volume bytes can omit the final 512-byte sector of a
    // cluster-aligned device. The native bound need only be sector-aligned;
    // BOTH actual bitmap allocations remain strictly cluster-aligned and
    // their exclusive ends must be at or below this exact native bound.
    if volume<B||volume%512!=0||m==0||m>8192||v==0||v>4096{return Err(BAD);}
    let [md,ml,vd,vl]=bp;
    if md==0||vd==0||md%B!=0||vd%B!=0||ml%B!=0||vl%B!=0||
        ml<m as u64||vl<v as u64{return Err(BAD);}
    let me=md.checked_add(ml).ok_or(BAD)?;
    let ve=vd.checked_add(vl).ok_or(BAD)?;
    if me>volume||ve>volume||(md<ve&&vd<me){return Err(BAD);}
    Ok(())
}
pub fn build(p:&mut[u8],volume:u64,m:usize,v:usize,bp:[u64;4])->Res<()>{
    if p.len()!=BYTES{return Err(BAD);}
    shape(volume,m,v,bp)?;
    // Version + exact mounted volume and prefix geometry, then all four
    // validated physical locator/allocation words. No inferred length.
    for (i,x) in [1,volume,m as u64,v as u64,bp[0],bp[1],bp[2],bp[3]].into_iter().enumerate(){
        set_word(p,i*8,x)?;
    }
    Ok(())
}
pub fn locators(p:&[u8],volume:u64,m:usize,v:usize)->Res<[u64;4]>{
    if p.len()!=BYTES||word(p,0)?!=1||word(p,8)?!=volume||
       word(p,16)?!=m as u64||word(p,24)?!=v as u64{return Err(BAD);}
    let bp=[word(p,32)?,word(p,40)?,word(p,48)?,word(p,56)?];
    shape(volume,m,v,bp)?;
    Ok(bp)
}
fn locator_window(key:&[u8],at:usize)->Res<&[u8]>{
    if key.len()!=KEY||at%8!=0{return Err(BAD);}
    key.get(at..at.checked_add(32).ok_or(BAD)?).ok_or(BAD)
}
pub fn key_matches(key:&[u8],at:usize,bp:[u64;4])->Res<bool>{
    let w=locator_window(key,at)?;
    for (i,x) in bp.into_iter().enumerate(){if word(w,i*8)?!=x{return Ok(false);}}
    Ok(true)
}
// Preserve the exact old QWORD serialization. The only modified slice
// contains the four locator words that the original static key zeroed.
pub fn final_key(context:&[u8],key:&mut[u8],at:usize,bp:[u64;4])->Res<()>{
    if key.len()!=KEY||!key_matches(context,at,[0;4])?{return Err(BAD);}
    key.copy_from_slice(context);
    for(i,x)in bp.into_iter().enumerate(){ set_word(key,at+i*8,x)?; }
    Ok(())
}
// Use exact original committed locator proof as well as validated scope.
// Both reads use the original coherent scalar disk reader and current
// prefix bytes. Reject malformed, mismatching or out-of-bound plans before
// any callback, including alias and arbitrary in-volume locator replacement.
pub fn read(p:&[u8],volume:u64,saved_key:&[u8],at:usize,mb:&mut[u8],vb:&mut[u8],
    mut read_exact:impl FnMut(u64,&mut[u8])->Res<()>)->Res<[u64;4]>{
    let bp=locators(p,volume,mb.len(),vb.len())?;
    if !key_matches(saved_key,at,bp)?{return Err(BAD);}
    read_exact(bp[0],mb)?;
    read_exact(bp[2],vb)?;
    Ok(bp)
}

#[cfg(test)]
mod tests{
    use super::*;
    const V:u64=128<<20;
    const AT:usize=208;
    const BP:[u64;4]=[0x10000,8192,0x100000,4096];
    fn keys()->(Vec<u8>,Vec<u8>){
        let mut ctx=vec![0xa7;KEY];ctx[AT..AT+32].fill(0);
        // Independent legacy serialization of complete witness context:
        // the original static bytes and four little-endian locators.
        let mut original=ctx.clone();
        for(i,x)in BP.into_iter().enumerate(){original[AT+8*i..AT+8*i+8].copy_from_slice(&x.to_le_bytes());}
        (ctx,original)
    }
    #[test]fn exact_both_current_reads_and_final_full_key(){
        for n in [10,138,512,8192]{
            let(mut p,mut mb,mut vb)=(vec![0;BYTES],vec![0;n],vec![0;4096]);
            let (ctx,original)=keys(); let mut key=vec![0;KEY];
            build(&mut p,V,n,4096,BP).unwrap();
            let(mut calls,mut observed)=(0,vec![]);
            let bp=read(&p,V,&original,AT,&mut mb,&mut vb,|off,dst|{
                calls+=1; observed.push((off,dst.len()));dst.fill(calls as u8); Ok(())
            }).unwrap();
            assert_eq!(calls,2);assert_eq!(observed,vec![(BP[0],n),(BP[2],4096)]);
            assert_eq!(mb,vec![1;n]);assert_eq!(vb,vec![2;4096]);
            final_key(&ctx,&mut key,AT,bp).unwrap();assert_eq!(key,original);
            assert!(key_matches(&key,AT,BP).unwrap());
        }
    }
    #[test]fn errors_preserve_first_failure_no_retry(){
        let (_,key)=keys();let(mut p,mut mb,mut vb)=(vec![0;BYTES],vec![0;10],vec![0;4096]);
        build(&mut p,V,10,4096,BP).unwrap();
        for bad in [1,2]{
            let mut observed=0;assert_eq!(read(&p,V,&key,AT,&mut mb,&mut vb,|_,_|{observed+=1;if observed==bad{Err(-5)}else{Ok(())}}),Err(-5));
            assert_eq!(observed,bad);
        }
    }
    #[test]fn no_read_before_complete_plan_and_final_key_locator_validation(){
        let (_,key)=keys();let(mut p,mut mb,mut vb)=(vec![0;BYTES],vec![0;10],vec![0;4096]);
        build(&mut p,V,10,4096,BP).unwrap();
        let original=p.clone();
        // Changes to every stored word, including different VALID in-bounds
        // physical addresses/allocated lengths, cannot schedule any read.
        for(i,x)in [(0,2),(1,V+B),(2,11),(3,4095),(4,BP[0]+B),(5,BP[1]+B),(6,BP[2]+B),(7,BP[3]+B)] {
            p.copy_from_slice(&original);set_word(&mut p,i*8,x).unwrap();
            assert_eq!(read(&p,V,&key,AT,&mut mb,&mut vb,|_,_|panic!("untrusted read")),Err(BAD));
        }
        let mut badkey=key.clone();badkey[AT]^=1;
        p.copy_from_slice(&original);
        assert_eq!(read(&p,V,&badkey,AT,&mut mb,&mut vb,|_,_|panic!("untrusted read")),Err(BAD));
        assert_eq!(read(&p,V,&key,KEY-8,&mut mb,&mut vb,|_,_|panic!("invalid key offset")),Err(BAD));
    }
    #[test]fn allocation_geometry_and_overlap_refusals(){
        let mut p=vec![0;BYTES];
        for bp in [
            [0,8192,BP[2],4096],[BP[0]+1,8192,BP[2],4096],[BP[0],0,BP[2],4096],
            [BP[0],8191,BP[2],4096],[BP[0],8192,BP[0]+4096,4096],
            [BP[0],8192,V,4096],[BP[0],8192,u64::MAX&!4095,8192],
        ]{ assert_eq!(build(&mut p,V,10,4096,bp),Err(BAD)); }
        assert_eq!(build(&mut p,V,0,4096,BP),Err(BAD));
        assert_eq!(build(&mut p,V,8193,4096,BP),Err(BAD));
        assert_eq!(build(&mut p,V,10,4097,BP),Err(BAD));
    }
    #[test]fn native_sector_bound_not_rounded_to_device_cluster(){
        // Real mkntfs 128MiB image BPB totals 262143 512-byte sectors.
        let volume=V-512;
        let mut p=vec![0;BYTES];
        build(&mut p,volume,10,4096,BP).unwrap();
        assert_eq!(locators(&p,volume,10,4096),Ok(BP));
        let (_,key)=keys();let(mut mb,mut vb)=(vec![0;10],vec![0;4096]);
        let mut observed=vec![];
        read(&p,volume,&key,AT,&mut mb,&mut vb,|off,dst|{observed.push((off,dst.len()));Ok(())}).unwrap();
        assert_eq!(observed,vec![(BP[0],10),(BP[2],4096)]);
        // Do not round the volume up to the underlying device. A whole
        // final cluster fits the device but crosses the native BPB limit.
        assert_eq!(build(&mut p,volume,10,4096,[BP[0],B,V-B,B]),Err(BAD));
        assert_eq!(build(&mut p,volume,10,4096,[BP[0],B,V-2*B,B]),Ok(()));
        assert_eq!(build(&mut p,volume-1,10,4096,BP),Err(BAD));
    }
    #[test]fn final_key_refuses_malformed_geometry_and_nonzero_static_slots(){
        let (mut ctx,original)=keys();let mut key=vec![0;KEY];
        for at in [1,KEY-8,usize::MAX]{assert_eq!(final_key(&ctx,&mut key,at,BP),Err(BAD));}
        ctx[AT+7]=1;assert_eq!(final_key(&ctx,&mut key,AT,BP),Err(BAD));
        assert_ne!(key,original);
    }
}

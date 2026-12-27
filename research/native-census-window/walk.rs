// SPDX-License-Identifier: GPL-2.0-only
// Transport only: even skipped unused FILE records arrive via the original
// decode and sequence checks, and every live attribute is visited afresh.
fn visit_native_mft(v:&Volume,ctx:*mut c_void,record:&mut[u8],window:&mut[u8],
                    mut visit_one:impl FnMut(u64,&[u8])->Res<()>)->Res<()>{
    let rs=v.geometry.record_size;let mut n=0u64;
    let per=if rs>=1024 && rs<=4096 && 4096%rs==0{4096/rs}else{0};
    if per>0 && v.geometry.cluster>=4096 && window.len()>=4096 {
        let mut plan=[0u64;32];
        while n<v.records{
            let avail=(v.records-n)/(per as u64);
            let count=avail.min((window.len()/4096).min(plan.len())as u64)as usize;
            if count==0{break;}
            let mut used=0;
            for (i,p) in plan.iter_mut().take(count).enumerate(){
                match mft_block(v,n+(i*per)as u64){
                    Ok(m)if m.inner==0=>{*p=m.disk;used+=1;},
                    Ok(_)=>return Err(EUCLEAN),
                    Err(EOPNOTSUPP)=>break,
                    Err(e)=>return Err(e)
                }
            }
            if used==0{break;}
            let buf=window.get_mut(..used*4096).ok_or(EINVAL)?;
            #[cfg(not(test))]
            {let rc=unsafe{rntfs_census_blocks(ctx,plan.as_ptr(),used,buf.as_mut_ptr())};if rc!=0{return Err(rc);}}
            #[cfg(test)]
            for (p,dst)in plan[..used].iter().zip(buf.chunks_exact_mut(4096)){
                let rc=unsafe{rntfs_read_disk(ctx,*p,dst.as_mut_ptr(),4096)};if rc!=0{return Err(rc);}
            }
            for raw in buf.chunks_exact_mut(rs){
                match Volume::native_record_decode(raw){
                    Ok(rec)=>visit_one(n,rec)?,
                    Err(ENOENT)=>(),Err(e)=>return Err(e)
                }
                n=n.checked_add(1).ok_or(OVERFLOW)?;
            }
        }
    }
    // Zero-window scalar policy and incomplete final block. Only the exact
    // initialized records are read, never the MFT allocation's physical tail.
    while n<v.records{
        match v.raw_record(ctx,n,record){
            Ok(rec)=>visit_one(n,rec)?,
            Err(ENOENT)=>(),Err(e)=>return Err(e)
        }
        n=n.checked_add(1).ok_or(OVERFLOW)?;
    }
    Ok(())
}

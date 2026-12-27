// SPDX-License-Identifier: GPL-2.0-only
// Per-superblock origin map. No extra disk-address list in the enrollment.
#[repr(C)]
struct OriginState {count:[usize;2], spans:[[pool_map::Span;32];2]}
impl OriginState {
    fn stream(&self,o:usize)->Res<&[pool_map::Span]>{
        let n=*self.count.get(o).ok_or(EINVAL)?;
        if n==0||n>32{return Err(EUCLEAN);}
        self.spans[o].get(..n).ok_or(EUCLEAN)
    }
    fn basis(&self,v:&Volume)->Res<native_origins::Basis<'_>>{
        native_origins::Basis::new(v.geometry.volume_bytes/(B as u64),[self.stream(0)?,self.stream(1)?]).map_err(|_|EUCLEAN)
    }
}
#[no_mangle]
pub extern "C" fn rntfs_native_origin_size()->usize {core::mem::size_of::<OriginState>()}
#[no_mangle]
pub unsafe extern "C" fn rntfs_native_origin_derive(state:*const c_void,
 target:u64,ts:u16,reserve:u64,rs:u16,plan:*const u64,n:usize,base:*const u8,tmp:*mut u8,out:*mut c_void)->i32 {
 if state.is_null() || plan.is_null() || !plan.is_aligned() || !(1..=2).contains(&n) ||
    base.is_null() || tmp.is_null() || out.is_null() || !out.cast::<OriginState>().is_aligned(){return EINVAL;}
 let Some(v)=(unsafe{state.cast::<Volume>().as_ref()})else{return EINVAL;};
 let p=unsafe{slice::from_raw_parts(plan,n)};let b=unsafe{slice::from_raw_parts(base,2*B)};
 let temp=unsafe{slice::from_raw_parts_mut(tmp,RS)};let o=unsafe{&mut *out.cast::<OriginState>()};
 let derive=(||->Res<()>{
    if v.geometry.sector!=512||v.geometry.cluster!=B as u64||v.geometry.record_size!=RS||
       v.requires_ro()||target==reserve{return Err(EOPNOTSUPP);}
    let ids=[target,reserve];let seqs=[ts,rs];let bl=[mft_block(v,target)?,mft_block(v,reserve)?];
    if bl[0]==bl[1]||p[0]!=bl[0].disk.min(bl[1].disk)||
        (n==1 && (bl[0].disk!=bl[1].disk||b[B..].iter().any(|q|*q!=0)))||
        (n==2 && (bl[0].disk==bl[1].disk||p[1]!=bl[0].disk.max(bl[1].disk))){return Err(EUCLEAN);}
    for i in 0..2{
        let index=p.iter().position(|q|*q==bl[i].disk).ok_or(EUCLEAN)?;
        let off=index.checked_mul(B).and_then(|x|x.checked_add(bl[i].inner)).ok_or(OVERFLOW)?;
        temp.copy_from_slice(b.get(off..off.checked_add(RS).ok_or(OVERFLOW)?).ok_or(EUCLEAN)?);fixup(temp)?;
        if u16_at(temp,22)?!=1||u64_at(temp,32)?!=0||ids[i]<16||u64::from(u32_at(temp,44)?)!=ids[i]||
            seqs[i]==0||u16_at(temp,16)?!=seqs[i]||u16_at(temp,18)?!=1||record_nlink(temp)?!=1{return Err(EUCLEAN);}
        let a=data_attr_observe(temp,|a|{
            if (a.kind==DATA&&a.named)||(!a.resident&&a.kind!=DATA){return Err(EOPNOTSUPP);}Ok(())
        })?.ok_or(EUCLEAN)?;
        if a.resident||a.named||a.flags!=0||u16_at(a.raw,34)?!=0{return Err(EOPNOTSUPP);}
        let (r,size,init)=a.nonresident(v.geometry,false)?;let rr=r.all()?;
        if rr.is_empty()||rr.len()>32{return Err(EOPNOTSUPP);}
        if size!=[pool_map::N,pool_map::K][i]as u64*B as u64||init!=size||u64_at(a.raw,40)?!=size{return Err(EUCLEAN);}
        for (j,run) in rr.iter().enumerate(){
            if run.logical%B as u64!=0 || run.bytes==0||run.bytes%B as u64!=0||run.disk==SPARSE||run.disk%B as u64!=0{return Err(EUCLEAN);}
            o.spans[i][j]=pool_map::Span{vcn:usize::try_from(run.logical/B as u64).map_err(|_|OVERFLOW)?,
                lcn:run.disk/B as u64,pages:usize::try_from(run.bytes/B as u64).map_err(|_|OVERFLOW)?};
        }
        o.count[i]=rr.len();
    }
    o.basis(v)?;Ok(())
 })();match derive{Ok(())=>0,Err(e)=>e}
}

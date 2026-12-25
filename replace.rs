// SPDX-License-Identifier: GPL-2.0-only
//! Atomic bounded same-parent rename-over-existing plain resident file.
//! Last-link victim must be closed; source may stay open. No replacement
//! directory, cross-parent, nonresident data, ADS, or MFT sharing.
use super::*;
const COUNT:usize=5;
const BYTES:usize=COUNT*4096;
#[derive(Clone,Copy)]
struct ReplacePlacement { source:ResizePlacement,victim:Placement,source_bitmap:BitmapBlock }
impl ReplacePlacement {
    fn plan(&self)->[u64;COUNT]{
        [self.source.dirty.disk,self.source.target.disk,self.source.parent.disk,self.victim.target.disk,self.victim.bitmap.disk]
    }
}
fn place(v:&Volume,j:&journal::Desc,b:&BitmapMap,parent:u64,src:u64,victim:u64)->Res<ReplacePlacement>{
    if src==victim||src<24||victim<24{return Err(EOPNOTSUPP);}
    let source=resize_placement(v,j,parent,src)?;
    let victim=placement(v,j,b,parent,victim)?;
    if source.dirty.disk!=victim.dirty.disk||source.parent.disk!=victim.parent.disk{return Err(EUCLEAN);}
    let source_bitmap=bitmap_block(v,b,src)?;
    let p=ReplacePlacement{source,victim,source_bitmap};let plan=p.plan();
    for (i,d) in plan.iter().enumerate(){if plan.get(..i).ok_or(EIO)?.contains(d){return Err(EOPNOTSUPP);}}
    Ok(p)
}
#[cfg(not(test))]
fn prove_source_bit(v:&Volume,ctx:*mut c_void,b:&BitmapMap,p:ReplacePlacement,number:u64,old:&[u8])->Res<()>{
    let bit=if p.source_bitmap.disk==p.victim.bitmap.disk {
        *bytes(old,4*4096,4096)?.get(p.source_bitmap.inner).ok_or(EIO)?
    }else{
        let mut one=[0u8;1];b.runs.read(ctx,v.geometry,number/8,&mut one)?;one[0]
    };
    if bit&p.source_bitmap.mask==0{return Err(EUCLEAN);}
    Ok(())
}
fn mutate(v:&Volume,table:&[u8],p:ReplacePlacement,spec:Spec<'_>,victim:u64,vseq:u16,
    blocks:&mut [u8],scratch:&mut [u8])->Res<()>{
    if blocks.len()!=BYTES||scratch.len()!=MAX_RECORD||vseq==0||spec.time>i64::MAX as u64{return Err(EINVAL);}
    let (dirty,rest)=blocks.split_at_mut(4096);
    let (source,rest)=rest.split_at_mut(4096);
    let (parent,rest)=rest.split_at_mut(4096);
    let (target,bitmap)=rest.split_at_mut(4096);
    // Prove ordinary singly linked residents, not merely an unchanged
    // FILE_NAME alongside some unsupported or unaccounted DATA stream.
    scratch.copy_from_slice(source);
    let original=block_record(v,p.source.target,scratch)?;fixup(original)?;
    let id=identity(original,spec.seq)?;
    if id.parent!=spec.parent||id.parent_seq!=spec.parent_seq{return Err(EUCLEAN);}
    let victim_record=block_record(v,p.victim.target,target)?;fixup(victim_record)?;
    let victim_id=identity(victim_record,vseq)?;
    if victim_id.parent!=spec.parent||victim_id.parent_seq!=spec.parent_seq||u16_at(victim_record,22)?!=1{return Err(EUCLEAN);}
    let old_victim=bytes(victim_record,victim_id.key_at,victim_id.key_len)?;
    let name_raw=old_victim.get(66..).ok_or(EIO)?;
    let mut name=[0u8;255];let n=utf16_name(name_raw,&mut name)?;
    if !names_equal(table,name.get(..n).ok_or(EIO)?,spec.name)?{return Err(EUCLEAN);}
    let rec=block_record(v,p.source.target,source)?;
    let keys=rename_target(v,table,rec,spec,spec.parent,spec.parent_seq)?;
    let pr=block_record(v,p.source.parent,parent)?;fixup(pr)?;
    let vspec=Spec{parent:spec.parent,parent_seq:spec.parent_seq,number:victim,seq:vseq,name:spec.name,time:spec.time};
    remove_leaf_entry(v,pr,table,vspec,old_victim,scratch)?;
    remove_leaf_entry(v,pr,table,spec,keys.old.get(..keys.old_len).ok_or(EIO)?,scratch)?;
    append_leaf_entry(v,pr,spec.parent,spec.parent_seq,table,spec.number,spec.seq,keys.new.get(..keys.new_len).ok_or(EIO)?,scratch)?;
    seal_usa(pr)?;
    // Retire last victim FILE and leave no live references. Old resident
    // bytes are preserved in both logged old picture and inactive record.
    p16(victim_record,22,0)?;p16(victim_record,18,0)?;
    let next=vseq.wrapping_add(1);p16(victim_record,16,if next==0||next==0xffff{1}else{next})?;
    seal_usa(victim_record)?;
    let bit=bitmap.get_mut(p.victim.bitmap.inner).ok_or(EIO)?;
    if *bit&p.victim.bitmap.mask==0{return Err(EUCLEAN);}*bit&=!p.victim.bitmap.mask;
    set_dirty_record(v,p.source.dirty,dirty)
}
#[cfg(not(test))]
#[inline(never)]
pub(crate) fn recover(v:&Volume,ctx:*mut c_void,table:&[u8],j:&journal::Journal,io:&mut KernelJournalIo,
    work:&mut [u8],scratch:&mut [u8],current:&mut [u8])->Res<[u64;COUNT]>{
    let h=j.header;
    let b=mft_bitmap(v,ctx,scratch)?;
    let p=place(v,&j.desc,&b,h.offset,h.target_number,h.argument)?;
    let plan=p.plan();let area=work.get_mut(..2*BYTES).ok_or(EIO)?;
    load_namespace_recovery(j,io,&plan,area,current)?;
    let (old,new)=area.split_at_mut(BYTES);
    prove_source_bit(v,ctx,&b,p,h.target_number,old)?;
    scratch.copy_from_slice(bytes(new,4096,4096)?);
    let src=block_record(v,p.source.target,scratch)?;fixup(src)?;
    let id=identity(src,h.target_sequence)?;
    if id.parent!=h.offset||id.parent_seq as u64!=h.length{return Err(EUCLEAN);}
    let time=u64_at(src,id.si_at.checked_add(16).ok_or(OVERFLOW)?)?;
    let key=bytes(src,id.key_at,id.key_len)?;let mut name=[0u8;255];
    let n=utf16_name(key.get(66..).ok_or(EIO)?,&mut name)?;
    mutate(v,table,p,Spec{parent:h.offset,parent_seq:h.length as u16,number:h.target_number,
        seq:h.target_sequence,name:name.get(..n).ok_or(EIO)?,time},h.argument,h.write_offset as u16,old,scratch)?;
    if old!=new{return Err(EUCLEAN);}
    Ok(plan)
}
#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_namespace_replace(ctx:*mut c_void,state:*const c_void,storage:*mut c_void,
    table:*const u8,parent:u64,pseq:u16,src:u64,sseq:u16,victim:u64,vseq:u16,name:*const u8,len:usize,time:u64,
    blocks:*mut u8,workspace:*mut u8,attempted:*mut u8)->i32{
    if ctx.is_null()||table.is_null()||name.is_null()||blocks.is_null()||workspace.is_null()||
        attempted.is_null()||len==0||len>MAX_NAME{return EINVAL;}
    unsafe{attempted.write(0);}
    let Some(v)=(unsafe{state.cast::<Volume>().as_ref()})else{return EINVAL;};
    let Some(j)=(unsafe{storage.cast::<journal::Journal>().as_mut()})else{return EINVAL;};
    let t=unsafe{slice::from_raw_parts(table,UPCASE_BYTES)};
    let blocks=unsafe{slice::from_raw_parts_mut(blocks,BYTES)};
    let Ok(work_len)=journal::metadata_workspace_bytes(COUNT)else{return EINVAL;};
    let work=unsafe{slice::from_raw_parts_mut(workspace,work_len)};
    let name=unsafe{slice::from_raw_parts(name,len)};
    let mut run=||->Res<()>{
        if j.header.pending(){return Err(EUCLEAN);}
        let scratch=work.get_mut(..MAX_RECORD).ok_or(EIO)?;
        let b=mft_bitmap(v,ctx,scratch)?;
        let p=place(v,&j.desc,&b,parent,src,victim)?;
        let plan=p.plan();
        for (off,b) in plan.iter().zip(blocks.chunks_exact_mut(4096)){disk_read(ctx,v.geometry.volume_bytes,*off,b)?;}
        prove_source_bit(v,ctx,&b,p,src,blocks)?;
        mutate(v,t,p,Spec{parent,parent_seq:pseq,number:src,seq:sseq,name,time},victim,vseq,blocks,scratch)?;
        unsafe{attempted.write(1);}
        let mut io=KernelJournalIo{ctx,limit:v.geometry.volume_bytes};
        j.transact_namespace(&mut io,journal::KIND_REPLACE,src,sseq,parent,pseq,victim,vseq as u64,0,&plan,blocks,work)
    };
    match run(){Ok(())=>0,Err(e)=>e}
}

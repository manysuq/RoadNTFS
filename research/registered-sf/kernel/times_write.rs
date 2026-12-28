// SPDX-License-Identifier: GPL-2.0-only
//! Explicit atime/mtime updates; SI only (NTFS duplicate FILE_NAME values
//! are deliberately left as-is). New journal operation stores BOTH images
//! and reconstructs the exact allowed change before any recovery write.
use super::*;

const BYTES: usize = 2 * journal::BLOCK;
const ATIME: u64 = 1;
const MTIME: u64 = 2;
#[derive(Clone, Copy)]
struct Spec { mask:u64, atime:u64, mtime:u64, ctime:u64 }
impl Spec {
    fn check(self)->Res<()> {
        if self.mask==0 || self.mask&!(ATIME|MTIME)!=0 ||
            self.ctime>i64::MAX as u64 ||
            (self.mask&ATIME!=0&&self.atime>i64::MAX as u64) ||
            (self.mask&MTIME!=0&&self.mtime>i64::MAX as u64) {return Err(EINVAL);}
        Ok(())
    }
}
pub(crate) fn si_location(record:&[u8],seq:u16)->Res<usize> {
    if seq==0||u16_at(record,16)?!=seq||u16_at(record,22)?&1==0||u64_at(record,32)?!=0 {
        return Err(EUCLEAN);
    }
    let mut at=None;
    visit(record,|a|{
        if a.kind==ATTR_LIST {return Err(EOPNOTSUPP);}
        if a.kind==0x10 {
            if at.is_some()||a.named||!a.resident||a.flags!=0{return Err(EUCLEAN);}
            let b=a.value()?;
            if !matches!(b.len(),48|72) {return Err(EOPNOTSUPP);}
            // Prototype implements no read-only/system/reparse/encrypted or
            // compressed flags/permission mutations. Leave those unrelated
            // unsupported records untouched.
            if u32_at(b,32)?&(0x1|0x4|0x400|0x800|0x4000)!=0 {return Err(EOPNOTSUPP);}
            for i in [0usize,8,16,24] {if u64_at(b,i)?>i64::MAX as u64{return Err(EUCLEAN);}}
            at=Some(value_offset(record,a)?.0);
        }
        Ok(())
    })?;
    if record_nlink(record)?==0{return Err(EUCLEAN);}
    at.ok_or(EUCLEAN)
}
fn patch(v:&Volume,target:MftBlock,raw:&mut [u8],seq:u16,spec:Spec)->Res<()> {
    spec.check()?;
    let rec=block_record(v,target,raw)?;
    fixup(rec)?;
    let at=si_location(rec,seq)?;
    if spec.mask&MTIME!=0 {p64(rec,at.checked_add(8).ok_or(OVERFLOW)?,spec.mtime)?;}
    p64(rec,at.checked_add(16).ok_or(OVERFLOW)?,spec.ctime)?;
    if spec.mask&ATIME!=0 {p64(rec,at.checked_add(24).ok_or(OVERFLOW)?,spec.atime)?;}
    seal_usa(rec)
}
#[cfg(not(test))]
pub(crate) fn recover(v:&Volume,j:&journal::Journal,io:&mut KernelJournalIo,work:&mut [u8],
    scratch:&mut [u8],current:&mut [u8])->Res<[u64;2]> {
    use journal::Io;
    let h=j.header;
    let [dirty,target]=resident_blocks(v,&j.desc,h.target_number)?;
    let plan=[dirty.disk,target.disk];j.compare_plan(&plan)?;
    let (old,new)=work.get_mut(..2*BYTES).ok_or(EINVAL)?.split_at_mut(BYTES);
    if scratch.len()!=journal::BLOCK||current.len()!=journal::BLOCK{return Err(EINVAL);}
    for (i,(a,b)) in old.chunks_exact_mut(journal::BLOCK).zip(new.chunks_exact_mut(journal::BLOCK)).enumerate() {
        j.read_old(io,i,a)?;j.read_new(io,i,b)?;
        io.read(*plan.get(i).ok_or(EIO)?,current)?;
        if current.iter().zip(a.iter().zip(b.iter())).any(|(x,(o,n))|x!=o&&x!=n){return Err(EUCLEAN);}
    }
    // Derive only allowed SI field values from the logged NEW FILE; then
    // recreate every raw byte of BOTH expected blocks from old images.
    scratch.copy_from_slice(bytes(new,journal::BLOCK,journal::BLOCK)?);
    let rec=block_record(v,target,scratch)?;fixup(rec)?;
    let at=si_location(rec,h.target_sequence)?;
    let spec=Spec{mask:h.offset,
        atime:u64_at(rec,at.checked_add(24).ok_or(OVERFLOW)?)?,
        mtime:u64_at(rec,at.checked_add(8).ok_or(OVERFLOW)?)?,
        ctime:u64_at(rec,at.checked_add(16).ok_or(OVERFLOW)?)?};
    let (d,t)=old.split_at_mut(journal::BLOCK);
    set_dirty_record(v,dirty,d)?;patch(v,target,t,h.target_sequence,spec)?;
    if old!=new{return Err(EUCLEAN);}
    Ok(plan)
}
#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_times_change(ctx:*mut c_void,state:*const c_void,storage:*mut c_void,
    number:u64,seq:u16,mask:u64,atime:u64,mtime:u64,ctime:u64,new_blocks:*mut u8,
    workspace:*mut u8,attempted:*mut u8)->i32 {
    if ctx.is_null()||new_blocks.is_null()||workspace.is_null()||attempted.is_null(){return EINVAL;}
    unsafe{attempted.write(0);}
    let Some(v)=(unsafe{state.cast::<Volume>().as_ref()})else{return EINVAL;};
    let Some(j)=(unsafe{storage.cast::<journal::Journal>().as_mut()})else{return EINVAL;};
    let mut run=||->Res<()> {
        let spec=Spec{mask,atime,mtime,ctime};spec.check()?;
        if j.header.pending(){return Err(EUCLEAN);}
        let [dirty,target]=resident_blocks(v,&j.desc,number)?;
        let out=unsafe{slice::from_raw_parts_mut(new_blocks,BYTES)};
        let work=unsafe{slice::from_raw_parts_mut(workspace,journal::metadata_workspace_bytes(2)?)};
        let (d,t)=out.split_at_mut(journal::BLOCK);
        disk_read(ctx,v.geometry.volume_bytes,dirty.disk,d)?;
        disk_read(ctx,v.geometry.volume_bytes,target.disk,t)?;
        set_dirty_record(v,dirty,d)?;patch(v,target,t,seq,spec)?;
        let plan=[dirty.disk,target.disk];
        let mut io=KernelJournalIo{ctx,limit:v.geometry.volume_bytes};
        unsafe{attempted.write(1);}
        j.transact_namespace(&mut io,journal::KIND_TIMES,number,seq,mask,1,0,0,0,&plan,out,work)
    };
    match run(){Ok(())=>0,Err(e)=>e}
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn reject_invalid_masks_and_selected_time_ranges() {
        let base=Spec{mask:ATIME|MTIME,atime:0,mtime:i64::MAX as u64,ctime:44};
        assert_eq!(base.check(),Ok(()));
        assert_eq!(Spec{mask:0,..base}.check(),Err(EINVAL));
        assert_eq!(Spec{mask:4,..base}.check(),Err(EINVAL));
        assert_eq!(Spec{atime:u64::MAX,..base}.check(),Err(EINVAL));
        assert_eq!(Spec{mtime:u64::MAX,..base}.check(),Err(EINVAL));
        assert_eq!(Spec{ctime:u64::MAX,..base}.check(),Err(EINVAL));
        assert_eq!(Spec{mask:ATIME,mtime:u64::MAX,..base}.check(),Ok(()));
    }
}

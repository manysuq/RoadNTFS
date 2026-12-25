// SPDX-License-Identifier: GPL-2.0-only
//! Bounded same-parent two-link resident files. No MFT reuse or data/volume
//! allocation, and no last-link deletion. Every FILE_NAME+I30 link is proved
//! exactly against the old resident leaf before adding/removing a second key.
use super::*;
const BLOCKS:usize=3;
const BYTES:usize=BLOCKS*4096;
#[derive(Clone,Copy)]
struct Key {
    attr_at:usize, attr_len:usize, parent:u64, pseq:u16,
    raw:[u8;MAX_FN], len:usize, name:[u8;MAX_NAME], name_len:usize,
}
const EMPTY:Key=Key{attr_at:0,attr_len:0,parent:0,pseq:0,raw:[0;MAX_FN],len:0,name:[0;MAX_NAME],name_len:0};
impl Key{
    fn value(&self)->Res<&[u8]>{self.raw.get(..self.len).ok_or(EIO)}
    fn name(&self)->Res<&[u8]>{self.name.get(..self.name_len).ok_or(EIO)}
    fn equal(&self,other:&Self)->Res<bool>{Ok(self.value()?==other.value()?)}
}
struct Id { keys:[Key;2], count:usize, si_at:usize,time:[u64;4], data_len:u64,allocated:u64,disks:[u64;4],disk_count:usize,next:u16 }
impl Id{fn all(&self)->Res<&[Key]>{self.keys.get(..self.count).ok_or(EIO)}}
#[inline(never)]
fn identity(v:&Volume,record:&[u8],seq:u16,count:usize,nr:bool)->Res<Id>{
    if !matches!(count,1|2)||u16_at(record,18)? as usize!=count||record_nlink(record)? as usize!=count||
        u16_at(record,22)?!=1||u16_at(record,16)?!=seq||seq==0||u64_at(record,32)?!=0{
        return Err(EOPNOTSUPP);
    }
    let resident_size=if nr{None}else{Some(resident_value(record,seq)?.1)};
    let next=u16_at(record,40)?;
    let mut keys=[EMPTY;2];let mut k=0usize;let mut si=None;let mut data=false;
    let mut instances=[0u16;8];let mut ninst=0usize;let mut last=0u32;
    let (mut size,mut allocated)=(0u64,0u64);let (mut disks,mut disk_count)=([0u64;4],0usize);
    let (mut ea_info,mut ea)=(None,None);
    visit(record,|a|{
        if a.kind<last||a.named||a.flags!=0||(!a.resident&&(!nr||a.kind!=DATA)){return Err(EOPNOTSUPP);}
        last=a.kind;
        let instance=u16_at(a.raw,14)?;
        if instances.get(..ninst).ok_or(EIO)?.contains(&instance)||instance>=next{return Err(EUCLEAN);}
        *instances.get_mut(ninst).ok_or(EOPNOTSUPP)?=instance;ninst=ninst.checked_add(1).ok_or(OVERFLOW)?;
        match a.kind{
            0x10=>{
                let v=a.value()?;
                if si.is_some()||v.len()!=72||u32_at(v,32)?&(0x1|0x4|0x200|0x400|0x800|0x4000)!=0{return Err(EOPNOTSUPP);}
                let t=[u64_at(v,0)?,u64_at(v,8)?,u64_at(v,16)?,u64_at(v,24)?];
                if t.iter().any(|x|*x>i64::MAX as u64){return Err(EUCLEAN);}
                si=Some((value_offset(record,a)?.0,t));
            }
            FILE_NAME=>{
                if a.raw.get(22)!=Some(&1){return Err(EUCLEAN);}
                let value=a.value()?;let n=*value.get(64).ok_or(EIO)? as usize;
                let reference=u64_at(value,0)?;let parent=reference&REF_MASK;let pseq=(reference>>48) as u16;
                if parent<16||pseq==0||n==0||n>MAX_NAME||
                    value.len()!=66usize.checked_add(n*2).ok_or(OVERFLOW)?||
                    !matches!(*value.get(65).ok_or(EIO)?,0|1)||u32_at(value,56)?&0x10000000!=0{return Err(EOPNOTSUPP);}
                let out=keys.get_mut(k).ok_or(EOPNOTSUPP)?;
                out.attr_at=(a.raw.as_ptr() as usize).checked_sub(record.as_ptr() as usize).ok_or(EIO)?;
                out.attr_len=a.raw.len();out.parent=parent;out.pseq=pseq;out.len=value.len();put(&mut out.raw,0,value)?;
                out.name_len=n;
                for (d,w) in out.name.iter_mut().zip(bytes(value,66,n*2)?.chunks_exact(2)){
                    let x=u16_at(w,0)?;if x>127{return Err(EOPNOTSUPP);}*d=x as u8;
                }
                valid_name(out.name()?)?;k=k.checked_add(1).ok_or(OVERFLOW)?;
            }
            DATA=>{
                if data||a.resident==nr{return Err(EUCLEAN);}data=true;
                if nr{
                    if v.geometry.cluster!=4096{return Err(EOPNOTSUPP);}
                    let (runs,n,init)=a.nonresident(v.geometry,false)?;
                    if n==0||init!=n||n>runs.covered||u64_at(a.raw,40)?!=runs.covered{return Err(EOPNOTSUPP);}
                    size=n;allocated=runs.covered;
                    for r in runs.values.get(..runs.count).ok_or(EIO)?{
                        if r.disk==SPARSE||r.bytes==0||r.disk%4096!=0||r.bytes%4096!=0{return Err(EUCLEAN);}
                        for i in 0..r.bytes/4096{
                            let disk=r.disk.checked_add(i.checked_mul(4096).ok_or(OVERFLOW)?).ok_or(OVERFLOW)?;
                            if disks.get(..disk_count).ok_or(EIO)?.contains(&disk){return Err(EUCLEAN);}
                            *disks.get_mut(disk_count).ok_or(EOPNOTSUPP)?=disk;disk_count+=1;
                        }
                    }
                    if allocated!=disk_count as u64*4096||disk_count==0{return Err(EUCLEAN);}
                }else{
                    let n=a.value()?.len();if resident_size!=Some(n){return Err(EUCLEAN);}
                    size=n as u64;allocated=size;
                }
            }
            0xd0|0xe0 if nr=>{
                if !a.resident{return Err(EOPNOTSUPP);}
                let slot=if a.kind==0xd0{&mut ea_info}else{&mut ea};
                if slot.is_some(){return Err(EUCLEAN);}*slot=Some(value_offset(record,a)?);
            }
            _=>return Err(EOPNOTSUPP),
        }
        Ok(())
    })?;
    if k!=count||!data{return Err(EUCLEAN);}
    match (ea_info,ea){
        (None,None)=>{},
        (Some((i,ni)),Some((a,na)))=>posix_ea::validate_native_posix_ea(bytes(record,i,ni)?,bytes(record,a,na)?,false)?,
        _=>return Err(EOPNOTSUPP),
    }
    let (si_at,time)=si.ok_or(EUCLEAN)?;
    Ok(Id{keys,count,si_at,time,data_len:size,allocated,disks,disk_count,next})
}

#[derive(Clone,Copy)]
struct Leaf{attr_at:usize,attr_len:usize,value_at:usize,value_len:usize,used:usize,positions:[(usize,usize);2]}
fn leaf_validate(v:&Volume,record:&[u8],table:&[u8],spec:Spec<'_>,id:&Id)->Res<Leaf>{
    parent_security(record,spec.parent_seq)?;
    let mut loc=None;
    visit(record,|a|{
        if matches!(a.kind,INDEX_ROOT|INDEX_ALLOCATION|BITMAP)&&a.is_i30()?{
            if loc.is_some()||a.kind!=INDEX_ROOT||!a.resident||a.flags!=0{return Err(EOPNOTSUPP);}
            loc=Some(((a.raw.as_ptr() as usize).checked_sub(record.as_ptr() as usize).ok_or(EIO)?,
                a.raw.len(),value_offset(record,a)?));
        }Ok(())
    })?;
    let (attr_at,attr_len,(value_at,value_len))=loc.ok_or(EOPNOTSUPP)?;
    let root=bytes(record,value_at,value_len)?;
    if u32_at(root,0)?!=FILE_NAME||u32_at(root,4)?!=1||u32_at(root,8)? as u64!=v.geometry.cluster||root.get(28)!=Some(&0){return Err(EOPNOTSUPP);}
    let h=root.get(16..).ok_or(EIO)?;
    let mut pos=u32_at(h,0)? as usize;let used=u32_at(h,4)? as usize;
    if pos!=16||used!=u32_at(h,8)? as usize||used!=h.len(){return Err(EUCLEAN);}
    let mut positions=[(0usize,0usize);2];let mut previous=None;
    let reference=spec.number|((spec.seq as u64)<<48);
    loop{
        let r=u64_at(h,pos)?;
        let len=u16_at(h,pos.checked_add(8).ok_or(OVERFLOW)?)? as usize;
        let kl=u16_at(h,pos.checked_add(10).ok_or(OVERFLOW)?)? as usize;
        let flags=u16_at(h,pos.checked_add(12).ok_or(OVERFLOW)?)?;
        if len<16||len%8!=0{return Err(EIO);}
        let entry=bytes(h,pos,len)?;
        if flags==2{
            if kl!=0||pos.checked_add(len).ok_or(OVERFLOW)?!=used{return Err(EIO);}break;
        }
        if flags!=0||r&REF_MASK<16||r>>48==0{return Err(EOPNOTSUPP);}
        let key=bytes(entry,16,kl)?;
        let n=*key.get(64).ok_or(EIO)? as usize;
        let ns=*key.get(65).ok_or(EIO)?;
        if n==0||ns>3||66usize.checked_add(n*2).ok_or(OVERFLOW)?!=kl||
            u64_at(key,0)?!=spec.parent|((spec.parent_seq as u64)<<48){return Err(EUCLEAN);}
        let name=bytes(key,66,n*2)?;
        if let Some(old)=previous {if cmp_raw(table,old,name)?!=core::cmp::Ordering::Less{return Err(EUCLEAN);}}
        previous=Some(name);
        if r&REF_MASK==spec.number{
            if r!=reference{return Err(EUCLEAN);}
            let mut found=false;
            for (i,k) in id.all()?.iter().enumerate(){
                let original=k.value()?;
                let equal=original==key||(id.disk_count!=0&&original.len()==key.len()&&
                    original.get(..8)==key.get(..8)&&original.get(56..)==key.get(56..));
                if k.parent==spec.parent&&k.pseq==spec.parent_seq&&equal{
                    let p=positions.get_mut(i).ok_or(EIO)?;
                    if found||p.1!=0{return Err(EUCLEAN);}
                    *p=(pos,len);found=true;
                }
            }
            if !found{return Err(EUCLEAN);}
        }
        pos=pos.checked_add(len).ok_or(OVERFLOW)?;
    }
    for (i,k) in id.all()?.iter().enumerate(){
        if k.parent==spec.parent{
            if k.pseq!=spec.parent_seq||positions.get(i).ok_or(EIO)?.1==0{return Err(EUCLEAN);}
        }else if positions.get(i).ok_or(EIO)?.1!=0{return Err(EUCLEAN);}
    }
    Ok(Leaf{attr_at,attr_len,value_at,value_len,used,positions})
}
fn remove_leaf(record:&mut [u8],leaf:Leaf,which:usize,scratch:&mut [u8])->Res<()>{
    let (pos,len)=*leaf.positions.get(which).ok_or(EIO)?;
    let root=bytes(record,leaf.value_at,leaf.value_len)?;
    let start=16usize.checked_add(pos).ok_or(OVERFLOW)?;let end=start.checked_add(len).ok_or(OVERFLOW)?;
    let n=leaf.value_len.checked_sub(len).ok_or(EIO)?;let out=scratch.get_mut(..n).ok_or(EIO)?;
    put(out,0,bytes(root,0,start)?)?;put(out,start,root.get(end..).ok_or(EIO)?)?;
    let use_=u32::try_from(leaf.used.checked_sub(len).ok_or(EIO)?).map_err(|_|OVERFLOW)?;
    p32(out,20,use_)?;p32(out,24,use_)?;
    replace_resident(record,leaf.attr_at,leaf.attr_len,out)
}
fn selected(table:&[u8],id:&Id,spec:Spec<'_>)->Res<usize>{
    let name=spec.name;valid_name(name)?;
    let mut raw=[0u8;2*MAX_NAME];
    for (dst,c) in raw.chunks_exact_mut(2).zip(name.iter()){p16(dst,0,*c as u16)?;}
    let n=name.len().checked_mul(2).ok_or(OVERFLOW)?;
    let mut found=None;
    for (i,key) in id.all()?.iter().enumerate(){
        if key.parent==spec.parent&&key.pseq==spec.parent_seq&&cmp_raw(table,bytes(&raw,0,n)?,key.value()?.get(66..).ok_or(EIO)?)?==core::cmp::Ordering::Equal{
            if found.is_some(){return Err(EUCLEAN);}found=Some(i);
        }
    }
    found.ok_or(ENOENT)
}
fn add_key(rec:&mut [u8],id:&Id,key:&[u8],time:u64)->Res<()>{
    let old=id.keys.first().ok_or(EIO)?;let pos=old.attr_at.checked_add(old.attr_len).ok_or(OVERFLOW)?;
    let used=u32_at(rec,24)? as usize;let allocated=u32_at(rec,28)? as usize;
    let extra=align8(24usize.checked_add(key.len()).ok_or(OVERFLOW)?)?;
    let new_used=used.checked_add(extra).ok_or(OVERFLOW)?;
    if id.next==u16::MAX||pos>used||allocated>rec.len()||new_used>allocated{return Err(ENOSPC);}
    for i in (pos..used).rev(){
        let x=*rec.get(i).ok_or(EIO)?;*rec.get_mut(i.checked_add(extra).ok_or(OVERFLOW)?).ok_or(EIO)?=x;
    }
    if put_resident(rec,pos,FILE_NAME,id.next,1,key)?!=pos.checked_add(extra).ok_or(OVERFLOW)?{return Err(EIO);}
    p32(rec,24,new_used as u32)?;p16(rec,40,id.next.checked_add(1).ok_or(OVERFLOW)?)?;
    p16(rec,18,2)?;p64(rec,id.si_at.checked_add(16).ok_or(OVERFLOW)?,time)
}
fn drop_key(rec:&mut [u8],id:&Id,which:usize,time:u64)->Res<()>{
    let key=id.keys.get(which).ok_or(EIO)?;
    let used=u32_at(rec,24)? as usize;
    let end=key.attr_at.checked_add(key.attr_len).ok_or(OVERFLOW)?;
    if end>used||used>rec.len(){return Err(EUCLEAN);}
    for i in end..used{
        let x=*rec.get(i).ok_or(EIO)?;*rec.get_mut(i.checked_sub(key.attr_len).ok_or(EIO)?).ok_or(EIO)?=x;
    }
    let new_used=used.checked_sub(key.attr_len).ok_or(EIO)?;
    rec.get_mut(new_used..used).ok_or(EIO)?.fill(0);
    p32(rec,24,new_used as u32)?;p16(rec,18,1)?;
    p64(rec,id.si_at.checked_add(16).ok_or(OVERFLOW)?,time)
}
// A cross-parent operation modifies only the target FILE and affected
// parent's leaf. The other existing parent is read-only and must have
// a distinct MFT block from every journal target (so even a torn replay
// cannot change the bytes we're using as an independent route witness).
fn prove_other(v:&Volume,ctx:*mut c_void,desc:&journal::Desc,table:&[u8],p:ResizePlacement,
    id:&Id,spec:Spec<'_>,other:&Key,scratch:&mut [u8])->Res<()>{
    let loc=mft_block(v,other.parent)?;
    let anchor=mft_block(v,desc.number)?;let root=mft_block(v,5)?;
    if p.plan().contains(&loc.disk)||loc.disk==anchor.disk||loc.disk==root.disk{return Err(EOPNOTSUPP);}
    let record=v.record(ctx,other.parent,scratch)?;
    let other_spec=Spec{parent:other.parent,parent_seq:other.pseq,..spec};
    leaf_validate(v,record,table,other_spec,id)?;
    Ok(())
}
#[inline(never)]
fn mutate(v:&Volume,ctx:*mut c_void,desc:&journal::Desc,table:&[u8],p:ResizePlacement,
    spec:Spec<'_>,unlink:bool,nr:bool,blocks:&mut [u8],scratch:&mut [u8])->Res<bool>{
    if blocks.len()!=BYTES||scratch.len()!=MAX_RECORD||spec.time>i64::MAX as u64||spec.number<24{return Err(EINVAL);}
    let (d,rest)=blocks.split_at_mut(4096);let (t,b)=rest.split_at_mut(4096);
    let rec=block_record(v,p.target,t)?;fixup(rec)?;
    let parent=block_record(v,p.parent,b)?;fixup(parent)?;
    let id=identity(v,rec,spec.seq,if unlink{2}else{1},nr)?;
    let leaf=leaf_validate(v,parent,table,spec,&id)?;
    let cross=id.all()?.iter().any(|k|k.parent!=spec.parent);
    // For ADD the single original key may live in another parent. For
    // REMOVE the other surviving link must be independently routable.
    for k in id.all()?{
        if k.parent!=spec.parent {
            prove_other(v,ctx,desc,table,p,&id,spec,k,scratch)?;
        }
    }
    if unlink{
        let which=selected(table,&id,spec)?;
        remove_leaf(parent,leaf,which,scratch)?;
        drop_key(rec,&id,which,spec.time)?;
    }else{
        valid_name(spec.name)?;
        let old=id.keys.first().ok_or(EIO)?;
        let mut key=[0u8;MAX_FN];
        let n=66usize.checked_add(spec.name.len().checked_mul(2).ok_or(OVERFLOW)?).ok_or(OVERFLOW)?;
        put(&mut key,0,bytes(old.value()?,0,66)?)?;
        p64(&mut key,0,spec.parent|((spec.parent_seq as u64)<<48))?;
        p64(&mut key,8,*id.time.first().ok_or(EIO)?)?;
        p64(&mut key,16,*id.time.get(1).ok_or(EIO)?)?;
        p64(&mut key,24,spec.time)?;
        p64(&mut key,32,*id.time.get(3).ok_or(EIO)?)?;
        p64(&mut key,40,id.allocated)?;p64(&mut key,48,id.data_len)?;
        *key.get_mut(64).ok_or(EIO)?=spec.name.len() as u8;*key.get_mut(65).ok_or(EIO)?=1;
        for (dst,c) in key.get_mut(66..n).ok_or(EIO)?.chunks_exact_mut(2).zip(spec.name.iter()){p16(dst,0,*c as u16)?;}
        let key=bytes(&key,0,n)?;
        append_leaf_entry(v,parent,spec.parent,spec.parent_seq,table,spec.number,spec.seq,key,scratch)?;
        add_key(rec,&id,key,spec.time)?;
    }
    seal_usa(parent)?;seal_usa(rec)?;set_dirty_record(v,p.dirty,d)?;
    Ok(cross)
}

#[cfg(not(test))]
#[inline(never)]
pub(crate) fn recover(v:&Volume,ctx:*mut c_void,table:&[u8],j:&journal::Journal,io:&mut KernelJournalIo,
    work:&mut [u8],scratch:&mut [u8],current:&mut [u8],unlink:bool,cross:bool,nr:bool)->Res<[u64;BLOCKS]>{
    use journal::Io;
    let h=j.header;
    let p=resize_placement(v,&j.desc,h.offset,h.target_number)?;
    let plan=p.plan();j.compare_plan(&plan)?;
    let (old,new)=work.get_mut(..2*BYTES).ok_or(EINVAL)?.split_at_mut(BYTES);
    if scratch.len()!=MAX_RECORD||current.len()!=MAX_RECORD{return Err(EINVAL);}
    for (i,(a,b)) in old.chunks_exact_mut(4096).zip(new.chunks_exact_mut(4096)).enumerate(){
        j.read_old(io,i,a)?;j.read_new(io,i,b)?;
        io.read(*plan.get(i).ok_or(EIO)?,current)?;
        if current.iter().zip(a.iter().zip(b.iter())).any(|(x,(o,n))|x!=o&&x!=n){return Err(EUCLEAN);}
    }
    // Determine the added/removed key by exact unchanged FILE_NAME bytes,
    // from the authenticated candidate's OLD/NEW records, then rederive
    // the entire transaction solely from the old structures and this key.
    scratch.copy_from_slice(bytes(old,4096,4096)?);current.copy_from_slice(bytes(new,4096,4096)?);
    let a=block_record(v,p.target,scratch)?;fixup(a)?;
    let b=block_record(v,p.target,current)?;fixup(b)?;
    let before=identity(v,a,h.target_sequence,if unlink{2}else{1},nr)?;
    let after=identity(v,b,h.target_sequence,if unlink{1}else{2},nr)?;
    let (two,one)=if unlink{(&before,&after)}else{(&after,&before)};
    let one=one.keys.first().ok_or(EIO)?;
    let mut changed=None;let mut kept=false;
    for x in two.all()?{
        if x.equal(one)?{if kept{return Err(EUCLEAN);}kept=true;}
        else{if changed.is_some(){return Err(EUCLEAN);}changed=Some(*x);}
    }
    if !kept{return Err(EUCLEAN);}
    let changed=changed.ok_or(EUCLEAN)?;
    let time=*after.time.get(2).ok_or(EIO)?;
    if nr{
        if before.disk_count!=after.disk_count||before.disks!=after.disks||before.data_len!=after.data_len||before.allocated!=after.allocated{return Err(EUCLEAN);}
        allocation::prove_link_mapping(v,ctx,&j.desc,h.offset,h.target_number,before.disks.get(..before.disk_count).ok_or(EIO)?,old,scratch)?;
    }
    if changed.parent!=h.offset||changed.pseq!=h.length as u16{return Err(EUCLEAN);}
    let actual=mutate(v,ctx,&j.desc,table,p,Spec{parent:h.offset,parent_seq:h.length as u16,number:h.target_number,
        seq:h.target_sequence,name:changed.name()?,time},unlink,nr,old,scratch)?;
    if actual!=cross||old!=new{return Err(EUCLEAN);}
    Ok(plan)
}
#[cfg(not(test))]
#[no_mangle]
pub(crate) unsafe extern "C" fn rntfs_hardlink_change(ctx:*mut c_void,state:*const c_void,
    storage:*mut c_void,table:*const u8,parent:u64,pseq:u16,number:u64,seq:u16,
    name:*const u8,len:usize,time:u64,unlink:u8,new_blocks:*mut u8,workspace:*mut u8,attempted:*mut u8,nr:u8)->i32{
    if ctx.is_null()||table.is_null()||name.is_null()||new_blocks.is_null()||workspace.is_null()||
        attempted.is_null()||unlink>1||nr>1||len>MAX_NAME{return EINVAL;}
    unsafe{attempted.write(0);}
    let Some(v)=(unsafe{state.cast::<Volume>().as_ref()})else{return EINVAL;};
    let Some(j)=(unsafe{storage.cast::<journal::Journal>().as_mut()})else{return EINVAL;};
    let mut run=||->Res<()>{
        if j.header.pending(){return Err(EUCLEAN);}
        let t=unsafe{slice::from_raw_parts(table,UPCASE_BYTES)};
        let name=unsafe{slice::from_raw_parts(name,len)};
        let blocks=unsafe{slice::from_raw_parts_mut(new_blocks,BYTES)};
        let work=unsafe{slice::from_raw_parts_mut(workspace,journal::metadata_workspace_bytes(BLOCKS)?)};
        let p=resize_placement(v,&j.desc,parent,number)?;let plan=p.plan();
        for (off,b) in plan.iter().zip(blocks.chunks_exact_mut(4096)){disk_read(ctx,v.geometry.volume_bytes,*off,b)?;}
        if nr!=0{
            let scratch=work.get_mut(..MAX_RECORD).ok_or(EIO)?;
            scratch.copy_from_slice(bytes(blocks,4096,4096)?);
            let record=block_record(v,p.target,scratch)?;fixup(record)?;
            let id=identity(v,record,seq,if unlink!=0{2}else{1},true)?;
            allocation::prove_link_mapping(v,ctx,&j.desc,parent,number,id.disks.get(..id.disk_count).ok_or(EIO)?,blocks,scratch)?;
        }
        let cross=mutate(v,ctx,&j.desc,t,p,Spec{parent,parent_seq:pseq,number,seq,name,time},unlink!=0,nr!=0,blocks,work.get_mut(..MAX_RECORD).ok_or(EIO)?)?;
        let mut io=KernelJournalIo{ctx,limit:v.geometry.volume_bytes};
        unsafe{attempted.write(1);}
        j.transact_namespace(&mut io,match (nr!=0,cross,unlink!=0){
                (false,false,false)=>journal::KIND_LINK_ADD,(false,false,true)=>journal::KIND_LINK_REMOVE,
                (false,true,false)=>journal::KIND_CROSS_LINK_ADD,(false,true,true)=>journal::KIND_CROSS_LINK_REMOVE,
                (true,false,false)=>journal::KIND_NR_LINK_ADD,(true,false,true)=>journal::KIND_NR_LINK_REMOVE,
                (true,true,false)=>journal::KIND_NR_CROSS_LINK_ADD,(true,true,true)=>journal::KIND_NR_CROSS_LINK_REMOVE},
            number,seq,parent,pseq,0,0,0,&plan,blocks,work)
    };
    match run(){Ok(())=>0,Err(e)=>e}
}

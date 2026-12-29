// SPDX-License-Identifier: GPL-2.0-only
pub struct CompiledStamp{guard:super::RawGuardProof,index:super::parent::IndexTape}
pub fn bind_compiled_stamp(seed:&[u8],live:&[u8],b:&BoundUpdate,r:&super::parent::RawFileProof,
                           w:&mut StampWork)->Result<CompiledStamp>{
    require(seed.len()==b.len&&live.len()==b.len,Error::Shape)?;
    let[_,index,guard,mirror]=b.region;
    let gp=super::RawGuardProof::bind(full_group(seed,guard)?,full_group(live,guard)?,
        full_group(live,mirror)?,&mut w.guard)?;
    let ix=super::parent::bind_index_tape(&b.loc,&b.proof,r,full_group(seed,index)?,full_group(live,index)?)?;
    Ok(CompiledStamp{guard:gp,index:ix})
}
pub fn prepare_compiled_stamp(seed:&[u8],live:&[u8],b:&BoundUpdate,r:&super::parent::RawFileProof,
    c:&CompiledStamp,t:super::Times,out:&mut[MetaDelta;2])->Result<()>{
    require(seed.len()==b.len&&live.len()==b.len,Error::Shape)?;
    let[target,index,guard,mirror]=b.region;
    c.guard.check(full_group(seed,guard)?,full_group(live,guard)?,full_group(live,mirror)?,true)?;
    let[file,node]=out;
    let old_file=full_group(live,target)?;let old_node=full_group(live,index)?;
    super::parent::next_compiled_pages(&b.loc,&b.proof,r,&c.index,full_group(seed,target)?,old_file,
        full_group(seed,index)?,old_node,t,&mut file.after,&mut node.after)?;
    require(&file.after!=old_file&&&node.after!=old_node,Error::State)?;
    file.physical=b.disk[0];file.offset=target.start as u64;
    node.physical=b.disk[1];node.offset=index.start as u64;
    Ok(())
}

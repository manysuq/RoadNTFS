// SPDX-License-Identifier: GPL-2.0-only
pub fn bind_raw_file(seed:&[u8],live:&[u8],b:&BoundUpdate,w:&mut StampWork)->Result<super::parent::RawFileProof>{
    require(seed.len()==b.len&&live.len()==b.len,Error::Shape)?;
    let target=b.region[0];
    super::parent::RawFileProof::bind(full_group(seed,target)?,full_group(live,target)?,&b.loc,&mut w.parent)
}
pub fn prepare_raw_bound(seed:&[u8],live:&[u8],b:&BoundUpdate,r:&super::parent::RawFileProof,
    t:super::Times,w:&mut StampWork,out:&mut[MetaDelta;2])->Result<()>{
    require(seed.len()==b.len&&live.len()==b.len,Error::Shape)?;
    let[target,index,guard,mirror]=b.region;
    super::check_guard_in(full_group(seed,guard)?,full_group(live,guard)?,
        full_group(live,mirror)?,true,&mut w.guard)?;
    let[file,node]=out;
    let old_file=full_group(live,target)?;let old_node=full_group(live,index)?;
    super::parent::next_raw_bound_pages(&b.loc,&b.proof,r,full_group(seed,target)?,old_file,
        full_group(seed,index)?,old_node,t,&mut file.after,&mut node.after)?;
    require(&file.after!=old_file&&&node.after!=old_node,Error::State)?;
    file.physical=b.disk[0];file.offset=target.start as u64;
    node.physical=b.disk[1];node.offset=index.start as u64;
    Ok(())
}

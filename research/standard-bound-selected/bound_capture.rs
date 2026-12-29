// SPDX-License-Identifier: GPL-2.0-only
// Immutable mount-bound shape and exact native coordinate/ownership proof.
// No retained page descriptors, raw caller pointers or new write authority.
pub struct BoundUpdate {
    proof: super::parent::IndexProof, len: usize, region: [Region;4],
    disk: [u64;4], loc: super::parent::SelectedLocator,
}
pub struct StampWork{guard:super::GuardWorkspace,parent:super::parent::Workspace}
impl StampWork{
    pub const EMPTY:Self=Self{guard:super::GuardWorkspace::EMPTY,parent:super::parent::Workspace::EMPTY};
}
pub fn bind_update(seed:&[u8],live:&[u8],layout:Layout,full:&[ReadSpan],
                   scope:&[ReadSpan],loc:&super::parent::SelectedLocator)->Result<BoundUpdate>{
    require(seed.len()==live.len()&&!scope.is_empty()&&scope.len()<=MAX_PLAN&&
        !full.is_empty()&&full.len()<=MAX_PLAN&&loc.is_bound_to(layout.binding),Error::Identity)?;
    let s=Shape::parse(seed)?;let c=Shape::parse(live)?;
    require(s.layout==layout&&c.layout==layout&&s.fields==c.fields&&
        s.index_start==c.index_start&&s.index_count==c.index_count,Error::Identity)?;
    let(node,lcn,dup)=loc.location();
    require(loc.ordinary_path().last()==Some(&node),Error::Identity)?;
    let(old_lcn,index)=s.block(seed,node)?;
    require(old_lcn==lcn&&c.block(live,node)?==(lcn,index),Error::Identity)?;
    let mft=s.fields[1];
    let region=[group_region(mft,layout.binding.file)?,index,group_region(mft,3)?,s.fields[4]];
    let mut disk=[0u64;4];
    for(i,&r) in region.iter().enumerate(){
        let end=r.start.checked_add(r.len).ok_or(Error::Shape)?;
        require(r.len==GROUP&&end<=seed.len(),Error::Shape)?;
        disk[i]=physical_for(full,r)?;
        require(disk[i]!=0&&physical_for(scope,r)?==disk[i],Error::Identity)?;
        for j in 0..i{
            let prev_end=region[j].start.checked_add(GROUP).ok_or(Error::Shape)?;
            require(disk[i]!=disk[j]&&(prev_end<=r.start||end<=region[j].start),Error::Identity)?;
        }
    }
    require(disk[1]==lcn.checked_mul(GROUP as u64).ok_or(Error::Shape)?,Error::Identity)?;
    let proof=super::parent::IndexProof::bind(full_group(seed,index)?,node,dup)?;
    Ok(BoundUpdate{proof,len:seed.len(),region,disk,loc:*loc})
}
pub fn prepare_bound(seed:&[u8],live:&[u8],b:&BoundUpdate,t:super::Times,
    w:&mut StampWork,out:&mut[MetaDelta;2])->Result<()>{
    require(seed.len()==b.len&&live.len()==b.len,Error::Shape)?;
    let[target,index,guard,mirror]=b.region;
    super::check_guard_in(full_group(seed,guard)?,full_group(live,guard)?,
        full_group(live,mirror)?,true,&mut w.guard)?;
    let[file,node]=out;
    let old_file=full_group(live,target)?;let old_node=full_group(live,index)?;
    super::parent::next_bound_pages(&b.loc,&b.proof,full_group(seed,target)?,old_file,
        full_group(seed,index)?,old_node,t,&mut w.parent,&mut file.after,&mut node.after)?;
    require(&file.after!=old_file&&&node.after!=old_node,Error::State)?;
    file.physical=b.disk[0];file.offset=target.start as u64;
    node.physical=b.disk[1];node.offset=index.start as u64;
    Ok(())
}

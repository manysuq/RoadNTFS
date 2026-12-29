// SPDX-License-Identifier: GPL-2.0-only
// Included only in the distinct ordinary synthetic Standard stage.
// Initial exact role subset of the complete already-admitted native plan.
// The ordinary filesystem workload assumes no out-of-band writers.
// This is not a full-current external-mutation check or write authority.
fn scope_region(full:&[ReadSpan],out:&mut[ReadSpan],count:&mut usize,bundle:usize,r:Region)->Result<()>{
    let mut at=r.start as u64;
    let end=at.checked_add(r.len as u64).ok_or(Error::Shape)?;
    require(r.len>0&&end<=bundle as u64,Error::Shape)?;
    while at<end{
        let mut found=None;
        for span in full{
            let last=span.offset.checked_add(span.bytes).ok_or(Error::Shape)?;
            if span.offset<=at&&at<last{
                require(found.is_none(),Error::Identity)?;
                found=Some((span,last));
            }
        }
        let(p,last)=found.ok_or(Error::Identity)?;
        let n=end.min(last)-at;
        let physical=p.physical.checked_add(at-p.offset).ok_or(Error::Shape)?;
        add_plan(out,count,bundle,physical,Region{start:at as usize,len:n as usize})?;
        at=at.checked_add(n).ok_or(Error::Shape)?;
    }
    Ok(())
}
pub fn ordinary_scope(seed:&[u8],current:&[u8],layout:Layout,full:&[ReadSpan],
    loc:&super::parent::SelectedLocator,out:&mut[ReadSpan])->Result<(usize,usize)>{
    require(current.len()==seed.len()&&!full.is_empty()&&full.len()<=MAX_PLAN&&out.len()>=MAX_PLAN,Error::Shape)?;
    let shape=Shape::parse(seed)?;let cur=Shape::parse(current)?;
    require(shape.layout==layout&&cur.layout==layout&&cur.fields==shape.fields&&cur.index_start==shape.index_start&&
        cur.index_count==shape.index_count,Error::Identity)?;
    let [boot,mft,mb,vb,mirror,up,_log,control]=shape.fields;
    let mut count=0;
    scope_region(full,out,&mut count,seed.len(),boot)?;
    // All necessary native FILE groups, including the dirty volume and
    // both actual bitmap locators, full root/INDEX_ALLOCATION/bitmap
    // record, UpCase mapping and original fixed registration identities.
    let mut groups=[0u32;6];let mut used=0usize;
    for id in [0,5,10,layout.binding.file,layout.reserve,layout.control]{
        let g=id/4;
        if groups[..used].contains(&g){continue;}
        groups[used]=g;used+=1;
        scope_region(full,out,&mut count,seed.len(),group_region(mft,id)?)?;
    }
    // Preserve full actual native bitmap, mirror, UpCase & old control
    // streams. LogFile payload and unrelated MFT/tree bytes were fully
    // admitted initially but are not rescanned on the ordinary fast path.
    for r in [mb,vb,mirror,up,control]{scope_region(full,out,&mut count,seed.len(),r)?;}
    let path=loc.ordinary_path();
    let (selected,lcn,_)=loc.location();
    require(path.len()>0&&path.len()<8&&path.last()==Some(&selected),Error::Identity)?;
    for(i,&node)in path.iter().enumerate(){
        require(node<shape.index_count&&!path[..i].contains(&node),Error::Identity)?;
        let(l,r)=shape.block(seed,node)?;let(l2,r2)=cur.block(current,node)?;
        require(l==l2&&r==r2&&physical_for(full,r)?==l.checked_mul(GROUP as u64).ok_or(Error::Shape)?,Error::Identity)?;
        if node==selected{require(l==lcn,Error::Identity)?;}
        scope_region(full,out,&mut count,seed.len(),r)?;
    }
    require(count>0,Error::Identity)?;
    Ok((count,path.len()))
}


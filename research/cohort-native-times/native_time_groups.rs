// SPDX-License-Identifier: GPL-2.0-only
// Included inside namespace::times_write. Leaves physical I/O/commit to caller.
// The caller owns an unpublished output workspace; discard whole output on Err.
#[derive(Clone,Copy,Debug,Eq,PartialEq,Default)]
pub(crate) struct ContentClock {pub owner:u64,pub seq:u16,pub rank:u64,pub ticks:u64}
#[derive(Clone,Copy,Debug,Eq,PartialEq,Default)]
pub(crate) struct GroupPlan {pub owners:[ContentClock;2],pub n:usize,pub homes:[u64;2],pub groups:usize}
// Last *operation*, not greatest wall clock. Equal ranks must be the same write.
fn co_time_plan(v:&Volume,control:u64,input:&[ContentClock])->Res<GroupPlan> {
    if input.is_empty() || input.len()>128 || control<16{return Err(EINVAL);}
    let mut p=GroupPlan::default();
    for &s in input {
        if s.owner<16||s.owner==control||s.seq==0||s.rank==0||s.ticks>i64::MAX as u64{return Err(EINVAL);}
        if let Some(i)=p.owners[..p.n].iter().position(|o|o.owner==s.owner) {
            let old=p.owners[i];
            if old.seq!=s.seq || (old.rank==s.rank && old.ticks!=s.ticks){return Err(EINVAL);}
            if s.rank>old.rank {p.owners[i]=s;}
        } else {
            if p.n>=p.owners.len(){return Err(E2BIG);}
            p.owners[p.n]=s;p.n+=1;
        }
    }
    p.owners[..p.n].sort_unstable_by_key(|s|s.owner);
    let no=[mft_block(v,3)?.disk,mft_block(v,5)?.disk,mft_block(v,control)?.disk];
    for s in &p.owners[..p.n] {
        let q=mft_block(v,s.owner)?;
        if no.contains(&q.disk) {return Err(EOPNOTSUPP);}
        if !p.homes[..p.groups].contains(&q.disk){p.homes[p.groups]=q.disk;p.groups+=1;}
    }
    p.homes[..p.groups].sort_unstable();Ok(p)
}
// Read a native group once from the currently selected logical view (not
// necessarily home), then patch *all* its distinct owners into that snapshot.
fn co_time_stage(v:&Volume,control:u64,input:&[ContentClock],mut read:impl FnMut(u64,&mut[u8])->Res<()>,out:&mut[u8])->Res<GroupPlan>{
    let p=co_time_plan(v,control,input)?;
    if out.len()!=2*journal::BLOCK{return Err(EINVAL);}
    for (i,&home) in p.homes[..p.groups].iter().enumerate(){
        let buf=&mut out[i*journal::BLOCK..(i+1)*journal::BLOCK];read(home,buf)?;
        for s in &p.owners[..p.n]{
            let loc=mft_block(v,s.owner)?;if loc.disk!=home {continue;}
            {let rec=block_record(v,loc,buf)?;
             if u16_at(rec,22)?&3!=1 || u64::from(u32_at(rec,44)?)!=s.owner{return Err(EUCLEAN);}}
            patch(v,loc,buf,s.seq,Spec{mask:MTIME,atime:0,mtime:s.ticks,ctime:s.ticks})?;
        }
    }
    Ok(p)
}

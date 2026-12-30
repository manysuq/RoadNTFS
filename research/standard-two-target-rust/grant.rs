// SPDX-License-Identifier: GPL-2.0-only
// Research-only V2 full native grant. No kernel ABI or writer authorization.
// Reuse the actual decoded native record/run/protected-owner admission.
pub const V2_DOMAIN:&[u8]=b"ROADNTFS-ST2-FULL-GRANT-V2\0";
pub const V2_CONTROL:&[u8]=b"ROADNTFS-ST2-RESEARCH-CONTROL-V2\0";
pub const V2_DATA:u64=16*1024*1024;
pub const V2_NSPAN:usize=16*MAX_RUNS;
pub const V2_NGROUP:usize=8192;
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct V2Layout {
    pub version:u64,pub target:[Binding;2],pub root_seq:u16,
    pub reserve:u32,pub reserve_seq:u16,pub control:u32,pub control_seq:u16
}
#[derive(Clone,Copy)]
pub struct V2Wire<'a>{pub lcns:&'a[u64],pub bytes:&'a[u8]}
impl<'a> V2Wire<'a>{
    pub fn page(self,lcn:u64)->Result<&'a[u8;GROUP]>{
        let i=self.lcns.binary_search(&lcn).map_err(|_|Error::Identity)?;
        self.bytes.get(i*GROUP..(i+1)*GROUP).and_then(|b|b.try_into().ok()).ok_or(Error::Shape)
    }
}
#[derive(Clone,Copy)]
pub struct V2Snapshot<'a>{
    pub base:Snapshot<'a>,pub parent_index:[&'a[Block<'a>];2],pub wire:V2Wire<'a>
}
fn v2_header(l:V2Layout,mut emit:impl FnMut(&[u8])->Result<()>)->Result<()> {
    for v in [l.version,u64::from(l.root_seq),u64::from(l.reserve),u64::from(l.reserve_seq),
        u64::from(l.control),u64::from(l.control_seq),V2_DATA] {emit_u64(&mut emit,v)?;}
    for b in l.target {
        for v in [u64::from(b.file),u64::from(b.file_seq),u64::from(b.parent),
            u64::from(b.parent_seq),b.volume_clusters] {emit_u64(&mut emit,v)?;}
    } Ok(())
}
pub fn v2_seed_chunks(s:V2Snapshot<'_>,l:V2Layout,mut emit:impl FnMut(&[u8])->Result<()>)->Result<()> {
    emit(V2_DOMAIN)?;v2_header(l,&mut emit)?;
    let b=s.base;
    for(tag,bytes)in [(1,b.boot.as_slice()),(2,b.mft),(3,b.mft_bitmap),(4,b.volume_bitmap),
        (5,b.mirror.as_slice()),(6,b.upcase),(7,b.logfile),(8,b.control)] {emit_field(&mut emit,tag,bytes)?;}
    for (tag,pages) in [(9,b.index),(11,s.parent_index[0]),(13,s.parent_index[1])]{
        emit_u64(&mut emit,tag)?;emit_u64(&mut emit,pages.len()as u64)?;
        for p in pages {emit_u64(&mut emit,p.lcn)?;emit_field(&mut emit,tag+1,p.bytes)?;}
    }
    emit_u64(&mut emit,15)?;emit_u64(&mut emit,s.wire.lcns.len()as u64)?;
    for (i,&lcn) in s.wire.lcns.iter().enumerate(){
        emit_u64(&mut emit,lcn)?;
        emit_field(&mut emit,16,s.wire.bytes.get(i*GROUP..(i+1)*GROUP).ok_or(Error::Shape)?)?;
    } Ok(())
}
fn v2_profile(s:V2Snapshot<'_>,l:V2Layout)->Result<()>{
    let b=s.base;let a=l.target[0];let z=l.target[1];
    let ids=[a.file,z.file,a.parent,z.parent,l.reserve,l.control];
    require(l.version==2&&a.volume_clusters==32768&&z.volume_clusters==32768&&
        l.root_seq!=0&&l.reserve_seq!=0&&l.control_seq!=0&&
        [a.file_seq,z.file_seq,a.parent_seq,z.parent_seq].iter().all(|&x|x!=0)&&
        ids.iter().enumerate().all(|(i,&n)|n>=16&&!ids[..i].contains(&n)),Error::Identity)?;
    require(&b.boot[3..11]==b"NTFS    "&&u16le(b.boot,11)?==512&&b.boot[13]==8&&
        b.boot[64] as i8 == -10&&b.boot[68]==1&&u64le(b.boot,40)?.checked_add(1)==Some(32768*8),Error::Unsupported)?;
    require(b.mft.len()%RECORD==0&&b.mft.len()/RECORD<=NREC&&b.mft.len()>=16*RECORD&&
        b.volume_bitmap.len()==4096&&b.mft_bitmap.len()>0&&b.mft_bitmap.len()<=4096&&
        b.mft.len()/RECORD<=b.mft_bitmap.len()*8&&b.upcase.len()==131072&&
        b.logfile.len()>=50*GROUP&&b.logfile.len()<=16*1024*1024&&b.logfile.len()%GROUP==0&&
        b.logfile.iter().all(|&x|x==255)&&b.control.len()==38*GROUP&&
        [b.index,s.parent_index[0],s.parent_index[1]].iter().all(|p|!p.is_empty()&&p.len()<=128)&&
        ids.iter().all(|&n|(n as usize)<b.mft.len()/RECORD)&&
        s.wire.lcns.len()>0&&s.wire.lcns.len()<=V2_NGROUP&&
        s.wire.bytes.len()==s.wire.lcns.len()*GROUP&&
        s.wire.lcns.windows(2).all(|p|p[0]<p[1]),Error::Unsupported)?;
    // Explicit synthetic V2 control content, NOT RTL5 authorization. The
    // old control ABI is never opened by this standalone research gate.
    require(b.control.starts_with(V2_CONTROL),Error::Identity)?;
    let mut at=V2_CONTROL.len();
    v2_header(l,|bytes|{
        require(b.control.get(at..at+bytes.len())==Some(bytes),Error::Identity)?;
        at+=bytes.len();Ok(())
    })?;
    require(b.control[at..].iter().all(|&x|x==0),Error::Identity)
}
fn v2_allocatable(s:Snapshot<'_>)->Result<u64>{Ok(u64le(s.boot,40)?/8)}
// Full allocation census beyond the existing protected-run alias scan;
// reserve and both DATA streams are protected by exact owner/SEQ/kind/map.
fn v2_census(s:Snapshot<'_>,scratch:&mut[u8;RECORD],seen:&mut[u8;4096])->Result<u64>{
    let limit=v2_allocatable(s)?;require(limit==32767,Error::Shape)?;seen.fill(0);
    let mut count=0u64;
    for id in 0..s.mft.len()/RECORD{
        if decode_record(record(s,id)?,id,bit(s.mft_bitmap,id)?,scratch)?.is_none(){continue}
        attrs(scratch,|a|{
            if !a.nonresident{return Ok(())}
            require(a.flags==0&&u16le(a.raw,34)?==0,Error::Unsupported)?;
            runs(a,limit,|_,disk,n|{
                if let Some(lcn)=disk{
                    for c in lcn..lcn+n {
                        let j=c as usize;
                        require(bit(s.volume_bitmap,j)?&&!bit(seen,j)?,Error::Changed)?;
                        seen[j/8]|=1<<(j%8);count+=1;
                    }
                }else{require(id==8&&a.kind==DATA&&a.name==b"$\0B\0a\0d\0"&&u64le(a.raw,56)?==0,Error::Unsupported)?;}
                Ok(())
            })?;Ok(())
        })?;
    }
    for i in 0..limit as usize{require(bit(s.volume_bitmap,i)?==bit(seen,i)?,Error::Changed)?;}
    Ok(count)
}
fn v2_wants(s:V2Snapshot<'_>,l:V2Layout,spans:&mut[Span],scratch:&mut[u8;RECORD])->Result<usize>{
    let b=s.base;let mut n=0;require(spans.len()>=V2_NSPAN,Error::Unsupported)?;
    let v=v2_allocatable(b)?;
    let mut add=|owner,seq,kind,name,visible,exact_alloc| {
        add_stream(b,v,Want{owner,seq,kind,name,visible:Some(visible),exact_alloc},spans,&mut n,scratch).map(|_|())
    };
    for(owner,kind,len,exact) in [(0,DATA,b.mft.len(),false),(0,BITMAP,b.mft_bitmap.len(),true),
        (1,DATA,GROUP,true),(2,DATA,b.logfile.len(),true),(6,DATA,b.volume_bitmap.len(),true),(10,DATA,b.upcase.len(),true)]{
        add(owner,None,kind,Name::Unnamed,len as u64,exact)?;
    }
    for t in l.target{add(t.file,Some(t.file_seq),DATA,Name::Unnamed,V2_DATA,true)?;}
    add(l.reserve,Some(l.reserve_seq),DATA,Name::Unnamed,V2_DATA,true)?;
    add(l.control,Some(l.control_seq),DATA,Name::Unnamed,b.control.len()as u64,true)?;
    add(5,Some(l.root_seq),INDEX_ALLOC,Name::I30,(b.index.len()*GROUP)as u64,true)?;
    for (i,t) in l.target.iter().enumerate(){add(t.parent,Some(t.parent_seq),INDEX_ALLOC,Name::I30,(s.parent_index[i].len()*GROUP)as u64,true)?;}
    let p=&spans[..n];
    require(p.iter().find(|r|r.owner==0&&r.kind==DATA&&r.vcn==0).map(|r|r.lcn)==Some(u64le(b.boot,48)?)&&
        p.iter().find(|r|r.owner==1&&r.kind==DATA&&r.vcn==0).map(|r|r.lcn)==Some(u64le(b.boot,56)?),Error::Identity)?;
    for (i,a) in p.iter().enumerate(){
        require(a.lcn>0&&a.clusters>0&&a.lcn+a.clusters<=v,Error::Identity)?;
        for q in &p[..i]{require(a.lcn>=q.lcn+q.clusters||q.lcn>=a.lcn+a.clusters,Error::Changed)?;}
        for c in a.lcn..a.lcn+a.clusters{require(bit(b.volume_bitmap,c as usize)?,Error::Changed)?;}
    } Ok(n)
}
fn v2_map(p:&[Span],owner:u32,kind:u32,name:Name,vcn:u64)->Result<u64>{
    let s=p.iter().find(|r|r.owner==owner&&r.kind==kind&&r.name==name&&
        vcn>=r.vcn&&vcn-r.vcn<r.clusters).ok_or(Error::Identity)?;
    Ok(s.lcn+vcn-s.vcn)
}
fn v2_stream(w:V2Wire<'_>,p:&[Span],owner:u32,kind:u32,bytes:&[u8])->Result<()>{
    for (i,b) in bytes.chunks(GROUP).enumerate(){
        let l=v2_map(p,owner,kind,Name::Unnamed,i as u64)?;
        require(&w.page(l)?[..b.len()]==b,Error::Changed)?;
    } Ok(())
}
fn v2_indexes(w:V2Wire<'_>,p:&[Span],owner:u32,index:&[Block<'_>])->Result<()>{
    for(i,b)in index.iter().enumerate(){
        require(v2_map(p,owner,INDEX_ALLOC,Name::I30,i as u64)?==b.lcn&&w.page(b.lcn)?==b.bytes,Error::Identity)?;
    } Ok(())
}
fn v2_wire(s:V2Snapshot<'_>,l:V2Layout,p:&[Span],plan:&mut[u64])->Result<usize>{
    require(plan.len()>=V2_NGROUP,Error::Unsupported)?;
    let mut n=1usize;plan[0]=0;
    for r in p{
        // DATA of the explicit two targets and exclusive reserve is map
        // protected, not mutable expected metadata or a write permit.
        if r.kind==DATA&&[l.target[0].file,l.target[1].file,l.reserve].contains(&r.owner){continue}
        for c in r.lcn..r.lcn+r.clusters {
            require(n<plan.len(),Error::Unsupported)?;plan[n]=c;n+=1;
        }
    }
    plan[..n].sort_unstable();
    require(plan[..n].windows(2).all(|p|p[0]<p[1])&&s.wire.lcns==&plan[..n],Error::Identity)?;
    let b=s.base;require(&s.wire.page(0)?[..512]==b.boot,Error::Changed)?;
    for (o,k,v) in [(0,DATA,b.mft),(0,BITMAP,b.mft_bitmap),(1,DATA,b.mirror.as_slice()),
        (2,DATA,b.logfile),(6,DATA,b.volume_bitmap),(10,DATA,b.upcase),(l.control,DATA,b.control)]{
        v2_stream(s.wire,p,o,k,v)?;
    }
    v2_indexes(s.wire,p,5,b.index)?;
    for(i,t)in l.target.iter().enumerate(){v2_indexes(s.wire,p,t.parent,s.parent_index[i])?;}
    Ok(n)
}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct V2Coordinates{pub target:u64,pub parent:u64,pub leaf:u64}
pub struct V2Registered<'a>{
    seed:V2Snapshot<'a>,layout:V2Layout,coords:[V2Coordinates;2],
    guard:[u64;2],loc:[parent::SelectedLocator;2],allocated:u64
}
impl<'a> V2Registered<'a>{
    pub fn snapshot(&self)->V2Snapshot<'a>{self.seed}
    pub fn layout(&self)->V2Layout{self.layout}
    pub fn coords(&self)->[V2Coordinates;2]{self.coords}
    pub fn guard(&self)->[u64;2]{self.guard}
    pub fn allocated(&self)->u64{self.allocated}
    pub(crate) fn locator(&self,t:usize)->Result<&parent::SelectedLocator>{self.loc.get(t).ok_or(Error::Identity)}
}
fn v2_target(s:V2Snapshot<'_>,l:V2Layout,p:&[Span],t:usize,w:&mut Workspace)
    ->Result<(V2Coordinates,parent::SelectedLocator)>{
    let b=s.base;let binding=l.target[t];
    let d=group(b,binding.parent)?;
    let root=group(b,5)?;
    let root_binding=Binding{file:binding.parent,file_seq:binding.parent_seq,parent:5,parent_seq:l.root_seq,volume_clusters:binding.volume_clusters};
    parent::prove_root_directory(d,root,b.index,b.upcase,root_binding,&mut w.parent)?;
    let snapshot=parent::Snapshot{target:group(b,binding.file)?,parent:d,pages:s.parent_index[t],upcase:b.upcase};
    let loc=parent::locate_scoped(snapshot,snapshot,binding,&mut w.parent,true)?;
    let (_,leaf,_)=loc.location();
    let c=V2Coordinates{target:map_mft_group(p,binding.file)?,parent:map_mft_group(p,binding.parent)?,leaf};
    require(c.target!=c.parent&&c.target!=c.leaf&&c.parent!=c.leaf,Error::Identity)?;
    Ok((c,loc))
}
/// Bounded external pin + full native census + unique physical expected
/// plan. Nothing here mounts, performs I/O or validates old RTL5 control.
pub fn validate_v2<'a,H:TrustedSha256>(s:V2Snapshot<'a>,l:V2Layout,expected:[u8;32],mut hash:H,
    spans:&mut[Span],scratch:&mut[u8;RECORD],seen:&mut[u8;4096],plan:&mut[u64],w:&mut Workspace)->Result<V2Validated<'a>>{
    v2_profile(s,l)?;v2_seed_chunks(s,l,|b|hash.update(b))?;
    require(hash.finish()?==expected,Error::Identity)?;
    let n=v2_wants(s,l,spans,scratch)?;let p=&mut spans[..n];
    let _=all_records(s.base,v2_allocatable(s.base)?,p,scratch)?;
    let allocated=v2_census(s.base,scratch,seen)?;
    v2_wire(s,l,p,plan)?;
    let guard=[map_mft_group(p,3)?,u64le(s.base.boot,56)?];
    require(guard[0]==u64le(s.base.boot,48)?&&guard[0]!=guard[1],Error::Identity)?;
    check_guard_in(group(s.base,3)?,group(s.base,3)?,s.base.mirror,false,&mut w.guard)?;
    let (a,la)=v2_target(s,l,p,0,w)?;let (b,lb)=v2_target(s,l,p,1,w)?;
    // Whole physical FILE/INDX W/W and W/R against each other's selected
    // parent and output, plus global guard/root/reserve/control roles.
    let root=map_mft_group(p,5)?;
    let reserve=map_mft_group(p,l.reserve)?;
    let control=map_mft_group(p,l.control)?;
    Ok(V2Validated{proposal:V2Registered{seed:s,layout:l,coords:[a,b],guard,loc:[la,lb],allocated},shared:[root,reserve,control]})
}
/// Native/pin/census facts validated but no target-admission capability.
/// Keeping it distinct makes actual overlap denial observable in tests.
pub struct V2Validated<'a>{proposal:V2Registered<'a>,shared:[u64;3]}
impl<'a> V2Validated<'a>{
    pub fn coords(&self)->[V2Coordinates;2]{self.proposal.coords}
    pub fn admit(self)->Result<V2Registered<'a>>{
        let [a,b]=self.proposal.coords;let [g,m]=self.proposal.guard;
        for c in [a.target,a.leaf,b.target,b.leaf]{
            require(![g,m].contains(&c)&&!self.shared.contains(&c),Error::Identity)?;
        }
        require(![b.target,b.leaf,b.parent].contains(&a.target)&&![b.target,b.leaf,b.parent].contains(&a.leaf)&&
            ![a.target,a.leaf,a.parent].contains(&b.target)&&![a.target,a.leaf,a.parent].contains(&b.leaf),Error::Identity)?;
        Ok(self.proposal)
    }
}
pub fn register_v2<'a,H:TrustedSha256>(s:V2Snapshot<'a>,l:V2Layout,expected:[u8;32],hash:H,
    spans:&mut[Span],scratch:&mut[u8;RECORD],seen:&mut[u8;4096],plan:&mut[u64],w:&mut Workspace)->Result<V2Registered<'a>>{
    validate_v2(s,l,expected,hash,spans,scratch,seen,plan,w)?.admit()
}

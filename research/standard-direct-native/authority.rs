// SPDX-License-Identifier: GPL-2.0-only
//! Supplemental complete native owner census for direct Standard research.
//! Exact protected named identity is only root FILE 5's $I30 INDEX_ALLOCATION.
//! This pure gate consumes coherent externally captured bytes and a trusted
//! seed hash. It cannot provide locking, block I/O or durable write authority.
use super::{parent::{self,Admission,Binding,Block},check_guard_in,GuardWorkspace,require,u16le,u32le,u64le,Error,Result,GROUP,RECORD};
const DATA:u32=0x80;
const BITMAP:u32=0xb0;
const INDEX_ALLOC:u32=0xa0;
const ATTR_LIST:u32=0x20;
const I30:&[u8]=b"$\0I\x003\x000\0";
const NREC:usize=4096;
const MAX_RUNS:usize=32;
pub const MAX_SPANS:usize=10*MAX_RUNS;

#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct Layout{
    pub binding:Binding,
    pub reserve:u32,pub reserve_seq:u16,
    pub control:u32,pub control_seq:u16,
}
#[derive(Clone,Copy)]
pub struct Snapshot<'a>{
    pub boot:&'a[u8;512],
    /// Logical initialized MFT records, including raw unused records.
    /// Caller must assemble from independently resolved native mapping.
    pub mft:&'a[u8],
    pub mft_bitmap:&'a[u8],
    pub volume_bitmap:&'a[u8],
    pub mirror:&'a[u8;GROUP],
    pub index:&'a[Block<'a>],
    pub upcase:&'a[u8],
    pub logfile:&'a[u8],
    pub control:&'a[u8],
}

/// Must be a trusted implementation (kernel sha256 in a future integration).
/// Never accept a caller-selected hash function in a deployed mount.
pub trait TrustedSha256{
    fn update(&mut self,chunk:&[u8])->Result<()>;
    fn finish(self)->Result<[u8;32]>;
}
pub struct PinnedSeed<'a>{seed:Snapshot<'a>,layout:Layout}
fn emit_u64(f:&mut impl FnMut(&[u8])->Result<()>,x:u64)->Result<()>{f(&x.to_le_bytes())}
fn emit_field(f:&mut impl FnMut(&[u8])->Result<()>,tag:u64,v:&[u8])->Result<()>{
    emit_u64(f,tag)?;emit_u64(f,v.len()as u64)?;f(v)
}
/// Stable domain-separated framing. Every variable-sized field is length
/// prefixed; logical index ordering and each physical LCN are bound too.
pub fn seed_chunks(s:Snapshot<'_>,l:Layout,mut emit:impl FnMut(&[u8])->Result<()>)->Result<()>{
    emit(b"ROADNTFS-DIRECT-NATIVE-PIN-V1\0")?;
    for v in [u64::from(l.binding.file),u64::from(l.binding.file_seq),u64::from(l.binding.parent),
        u64::from(l.binding.parent_seq),l.binding.volume_clusters,u64::from(l.reserve),
        u64::from(l.reserve_seq),u64::from(l.control),u64::from(l.control_seq)]{emit_u64(&mut emit,v)?;}
    for(tag,bytes)in [(1,s.boot.as_slice()),(2,s.mft),(3,s.mft_bitmap),(4,s.volume_bitmap),
        (5,s.mirror.as_slice()),(6,s.upcase),(7,s.logfile),(8,s.control)]{
        emit_field(&mut emit,tag,bytes)?;
    }
    emit_u64(&mut emit,9)?;emit_u64(&mut emit,s.index.len()as u64)?;
    for b in s.index{emit_u64(&mut emit,b.lcn)?;emit_field(&mut emit,10,b.bytes)?;}
    Ok(())
}
/// Verify an EXTERNAL trusted expected pin. The caller must not construct
/// expected from media at mount; it belongs to the explicit synthetic
/// enrollment. Even a verified seed is not actual current ownership.
pub fn bind_seed<'a,H:TrustedSha256>(s:Snapshot<'a>,l:Layout,expected:[u8;32],mut h:H)->Result<PinnedSeed<'a>>{
    profile(s,l)?;
    seed_chunks(s,l,|x|h.update(x))?;
    require(h.finish()?==expected,Error::Identity)?;
    Ok(PinnedSeed{seed:s,layout:l})
}

#[derive(Clone,Copy,Debug,Eq,PartialEq)]
#[repr(u8)]
pub enum Name{Unnamed=0,I30=1}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
#[repr(C)]
pub struct Span{
    pub owner:u32,pub sequence:u16,pub kind:u32,pub name:Name,
    pub vcn:u64,pub lcn:u64,pub clusters:u64,
    seen:bool,
}
impl Span{
    pub const EMPTY:Self=Self{owner:0,sequence:0,kind:0,name:Name::Unnamed,vcn:0,lcn:0,clusters:0,seen:false};
}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct Summary{
    pub records:usize,pub allocated_records:usize,pub nonresident_streams:usize,
    pub physical_runs:usize,pub sparse_runs:usize,pub protected_spans:usize,
    pub protected_clusters:u64,pub alias_comparisons:u64,
    pub parent:Admission,
}

fn profile(s:Snapshot<'_>,l:Layout)->Result<()>{
    let b=l.binding;
    require(b.file>=16&&b.file_seq!=0&&b.parent==5&&b.parent_seq!=0&&b.volume_clusters==32768&&
        l.reserve>=16&&l.control>=16&&l.reserve_seq!=0&&l.control_seq!=0&&
        l.reserve!=b.file&&l.control!=b.file&&l.reserve!=l.control,Error::Identity)?;
    require(&s.boot[3..11]==b"NTFS    "&&u16le(s.boot,11)?==512&&s.boot[13]==8&&
        s.boot[64] as i8 == -10&&s.boot[68]==1&&
        u64le(s.boot,40)?.checked_add(1)==Some(b.volume_clusters*8),Error::Unsupported)?;
    require(s.mft.len()%RECORD==0&&s.mft.len()/RECORD<=NREC&&
        s.mft.len()>=16*RECORD&&s.volume_bitmap.len()==4096&&
        s.mft_bitmap.len()>0&&s.mft_bitmap.len()<=4096&&
        s.mft.len()/RECORD<=s.mft_bitmap.len()*8&&
        s.index.len()<=128&&s.upcase.len()==131072&&
        s.logfile.len()>=50*GROUP&&s.logfile.len()<=16*1024*1024&&
        s.logfile.len()%GROUP==0&&s.control.len()==38*GROUP,Error::Unsupported)?;
    for n in [b.file,l.reserve,l.control]{
        require((n as usize)<=s.mft.len()/RECORD-1,Error::Identity)?;
    }
    Ok(())
}
fn bit(b:&[u8],i:usize)->Result<bool>{Ok(b.get(i/8).ok_or(Error::Shape)?&(1<<(i%8))!=0)}
fn group(s:Snapshot<'_>,id:u32)->Result<&[u8;GROUP]>{
    let at=(id as usize/4)*GROUP;
    s.mft.get(at..at+GROUP).and_then(|b|b.try_into().ok()).ok_or(Error::Shape)
}
fn record(s:Snapshot<'_>,id:usize)->Result<&[u8]>{
    let at=id.checked_mul(RECORD).ok_or(Error::Shape)?;
    s.mft.get(at..at+RECORD).ok_or(Error::Shape)
}

fn decode_record(raw:&[u8],id:usize,allocated:bool,out:&mut[u8;RECORD])->Result<Option<u16>>{
    require(raw.len()==RECORD,Error::Shape)?;
    if raw.iter().all(|&b|b==0){require(!allocated,Error::Identity)?;return Ok(None)}
    require(&raw[..4]==b"FILE",Error::Shape)?;
    let usa=u16le(raw,4)? as usize;let first=u16le(raw,20)? as usize;
    let used=u32le(raw,24)? as usize;let tag=u16le(raw,usa)?;
    require(u16le(raw,6)?==3&&usa>=48&&usa%2==0&&usa+6<=first&&
        first%8==0&&first<=RECORD-4&&used>=first+4&&used<=RECORD&&
        u32le(raw,28)? as usize==RECORD&&tag!=0&&tag!=u16::MAX,Error::Shape)?;
    out.copy_from_slice(raw);
    for(j,end)in[510usize,1022].into_iter().enumerate(){
        require(u16le(raw,end)?==tag,Error::Fixup)?;
        out[end..end+2].copy_from_slice(&raw[usa+2+2*j..usa+4+2*j]);
    }
    let flags=u16le(out,22)?;
    require((flags&1!=0)==allocated,Error::Identity)?;
    if !allocated{return Ok(None)}
    let sequence=u16le(out,16)?;
    require(flags&!15==0&&sequence!=0&&u32le(out,44)? as usize==id&&
        u64le(out,32)?==0,Error::Unsupported)?;
    Ok(Some(sequence))
}

#[derive(Clone,Copy)]
struct Attr<'a>{kind:u32,raw:&'a[u8],name:&'a[u8],nonresident:bool,flags:u16}
fn attrs(r:&[u8;RECORD],mut visit:impl FnMut(Attr<'_>)->Result<()>)->Result<()>{
    let mut at=u16le(r,20)? as usize;let end=u32le(r,24)? as usize;
    loop{
        require(at+4<=end,Error::Shape)?;
        let kind=u32le(r,at)?;
        if kind==u32::MAX{
            require((4..=8).contains(&(end-at)),Error::Shape)?;return Ok(())
        }
        require(at+16<=end&&kind!=0&&kind!=ATTR_LIST,Error::Unsupported)?;
        let size=u32le(r,at+4)? as usize;
        require(size>=24&&size%8==0&&size<=end-at,Error::Shape)?;
        let a=&r[at..at+size];let flags=u16le(a,12)?;
        let(floor,limit,nonresident)=match a[8]{
            0=>{
                let off=u16le(a,20)? as usize;let len=u32le(a,16)? as usize;
                require(off>=24&&off<=size&&len<=size-off,Error::Shape)?;
                (24,off,false)
            },
            1=>{
                require(size>=64&&u64le(a,16)?==0,Error::Unsupported)?;
                let off=u16le(a,32)? as usize;
                require(off>=64&&off<size,Error::Shape)?;
                (64,off,true)
            },
            _=>return Err(Error::Shape)
        };
        let n=a[9]as usize*2;
        let name=if n==0{&a[..0]}else{
            let off=u16le(a,10)? as usize;
            require(off>=floor&&off%2==0&&off<=limit&&n<=limit-off,Error::Shape)?;
            &a[off..off+n]
        };
        visit(Attr{kind,raw:a,name,nonresident,flags})?;
        at+=size;
    }
}
/// Complete native mapping-pair walk, never samples an extent. Sparse
/// bystanders are allowed but cannot own protected physical clusters.
fn runs(a:Attr<'_>,volume:u64,mut visit:impl FnMut(u64,Option<u64>,u64)->Result<()>)->Result<u64>{
    require(a.nonresident,Error::Shape)?;
    let mut at=u16le(a.raw,32)? as usize;
    let mut logical=0u64;let mut disk=0i128;let mut nr=0;
    loop{
        let h=*a.raw.get(at).ok_or(Error::Shape)?;at+=1;
        if h==0{break}
        nr+=1;
        let l=(h&15)as usize;let d=(h>>4)as usize;
        require(nr<=MAX_RUNS&&(1..=8).contains(&l)&&d<=8&&at+l+d<=a.raw.len(),Error::Unsupported)?;
        let mut le=[0;8];le[..l].copy_from_slice(&a.raw[at..at+l]);at+=l;
        let n=u64::from_le_bytes(le);
        require(n>0,Error::Shape)?;
        let physical=if d==0{None}else{
            let mut delta=if a.raw[at+d-1]&128!=0{[255;8]}else{[0;8]};
            delta[..d].copy_from_slice(&a.raw[at..at+d]);at+=d;
            disk+=i64::from_le_bytes(delta)as i128;
            require(disk>=0&&disk+n as i128<=volume as i128,Error::Shape)?;
            Some(disk as u64)
        };
        visit(logical,physical,n)?;
        logical=logical.checked_add(n).ok_or(Error::Shape)?;
    }
    if logical>0{require(u64le(a.raw,24)?.checked_add(1)==Some(logical),Error::Shape)?;}
    Ok(logical)
}
#[derive(Clone,Copy)]
struct Want{
    owner:u32,seq:Option<u16>,kind:u32,name:Name,visible:Option<u64>,exact_alloc:bool,
}
fn match_name(n:Name,raw:&[u8])->bool{
    match n{Name::Unnamed=>raw.is_empty(),Name::I30=>raw==I30}
}
fn add_stream(s:Snapshot<'_>,volume:u64,want:Want,spans:&mut[Span],used:&mut usize,
    scratch:&mut[u8;RECORD])->Result<u64>{
    let id=want.owner as usize;
    require(bit(s.mft_bitmap,id)?,Error::Identity)?;
    let seq=decode_record(record(s,id)?,id,true,scratch)?.ok_or(Error::Identity)?;
    require(want.seq.map_or(true,|x|x==seq),Error::Identity)?;
    let mut visible=None;
    attrs(scratch,|a|{
        if a.kind!=want.kind||!match_name(want.name,a.name){return Ok(())}
        require(visible.is_none()&&a.nonresident&&a.flags==0,Error::Unsupported)?;
        let alloc=u64le(a.raw,40)?;let size=u64le(a.raw,48)?;let init=u64le(a.raw,56)?;
        let rounded=size.checked_add(GROUP as u64-1).ok_or(Error::Shape)?/GROUP as u64*GROUP as u64;
        require(size>0&&size==init&&alloc%GROUP as u64==0&&alloc>=rounded&&
                (!want.exact_alloc||rounded==alloc)&&want.visible.map_or(true,|x|x==size),Error::Identity)?;
        let end=runs(a,volume,|vcn,lcn,clusters|{
            let p=lcn.ok_or(Error::Unsupported)?;
            require(p>0&&*used<spans.len(),Error::Unsupported)?;
            spans[*used]=Span{owner:want.owner,sequence:seq,kind:want.kind,name:want.name,
                vcn,lcn:p,clusters,seen:false};
            *used+=1;Ok(())
        })?;
        require(end==alloc/GROUP as u64,Error::Shape)?;
        visible=Some(size);Ok(())
    })?;
    visible.ok_or(Error::Identity)
}
fn protected<'a>(s:Snapshot<'a>,l:Layout,spans:&mut[Span],scratch:&mut[u8;RECORD])->Result<usize>{
    let b=l.binding;let volume=b.volume_clusters;
    require(spans.len()>=MAX_SPANS,Error::Unsupported)?;
    let mut used=0usize;
    let specs=[
        Want{owner:0,seq:None,kind:DATA,name:Name::Unnamed,visible:Some(s.mft.len()as u64),exact_alloc:false},
        Want{owner:0,seq:None,kind:BITMAP,name:Name::Unnamed,visible:Some(s.mft_bitmap.len()as u64),exact_alloc:true},
        Want{owner:1,seq:None,kind:DATA,name:Name::Unnamed,visible:Some(GROUP as u64),exact_alloc:true},
        Want{owner:2,seq:None,kind:DATA,name:Name::Unnamed,visible:Some(s.logfile.len()as u64),exact_alloc:true},
        Want{owner:6,seq:None,kind:DATA,name:Name::Unnamed,visible:Some(s.volume_bitmap.len()as u64),exact_alloc:true},
        Want{owner:10,seq:None,kind:DATA,name:Name::Unnamed,visible:Some(s.upcase.len()as u64),exact_alloc:true},
        Want{owner:b.file,seq:Some(b.file_seq),kind:DATA,name:Name::Unnamed,visible:None,exact_alloc:true},
        Want{owner:l.reserve,seq:Some(l.reserve_seq),kind:DATA,name:Name::Unnamed,visible:None,exact_alloc:true},
        Want{owner:l.control,seq:Some(l.control_seq),kind:DATA,name:Name::Unnamed,visible:Some(s.control.len()as u64),exact_alloc:true},
    ];
    for w in specs{let size=add_stream(s,volume,w,spans,&mut used,scratch)?;
        if matches!(w.owner,x if x==b.file||x==l.reserve){require(size%GROUP as u64==0,Error::Unsupported)?;}}
    if !s.index.is_empty(){
        add_stream(s,volume,Want{owner:b.parent,seq:Some(b.parent_seq),kind:INDEX_ALLOC,name:Name::I30,
            visible:Some((s.index.len()*GROUP)as u64),exact_alloc:true},spans,&mut used,scratch)?;
    }
    let p=&spans[..used];
    // Exactly one named protected identity is supported. Full MFT runs
    // cover the parent/target/guard/control record groups (and all other
    // native FILEs), a strict superset of the #74 group protections.
    require(p.iter().find(|r|r.owner==0&&r.kind==DATA&&r.vcn==0).map(|r|r.lcn)==Some(u64le(s.boot,48)?)&&
        p.iter().find(|r|r.owner==1&&r.kind==DATA&&r.vcn==0).map(|r|r.lcn)==Some(u64le(s.boot,56)?),Error::Identity)?;
    for(i,a)in p.iter().enumerate(){
        require(a.lcn>0&&a.clusters>0&&a.lcn+a.clusters<=volume&&
            (a.name==Name::Unnamed||(a.owner==5&&a.kind==INDEX_ALLOC&&a.sequence==b.parent_seq)),Error::Identity)?;
        for q in &p[..i]{
            require(a.lcn>=q.lcn+q.clusters||q.lcn>=a.lcn+a.clusters,Error::Changed)?;
        }
        for cluster in a.lcn..a.lcn+a.clusters{require(bit(s.volume_bitmap,cluster as usize)?,Error::Changed)?;}
    }
    Ok(used)
}

#[derive(Default)]
struct Counts{allocated:usize,streams:usize,physical:usize,sparse:usize,compares:u64}
fn all_records(s:Snapshot<'_>,volume:u64,protected:&mut[Span],scratch:&mut[u8;RECORD])->Result<Counts>{
    let records=s.mft.len()/RECORD;
    // Exact bitmap includes the declared padding, not a sampled prefix.
    for i in records..s.mft_bitmap.len()*8{require(!bit(s.mft_bitmap,i)?,Error::Changed)?;}
    let mut c=Counts::default();
    for id in 0..records{
        let allocated=bit(s.mft_bitmap,id)?;
        let seq=match decode_record(record(s,id)?,id,allocated,scratch)?{
            None=>continue,Some(v)=>v,
        };
        c.allocated+=1;
        attrs(scratch,|a|{
            if !a.nonresident{return Ok(())}
            c.streams+=1;
            runs(a,volume,|vcn,lcn,n|{
                let disk=match lcn{Some(x)=>x,None=>{c.sparse+=1;return Ok(())}};
                c.physical+=1;
                let end=disk+n;
                for p in protected.iter_mut(){
                    c.compares+=1;
                    if disk<p.lcn+p.clusters&&p.lcn<end{
                        // Exact named permission is not a blanket named
                        // exception: match actual owner, sequence, native
                        // attribute kind, precise UTF16 name and whole run.
                        require(!p.seen&&p.owner as usize==id&&p.sequence==seq&&
                            p.kind==a.kind&&match_name(p.name,a.name)&&a.flags==0&&
                            p.vcn==vcn&&p.lcn==disk&&p.clusters==n,Error::Changed)?;
                        p.seen=true;
                    }
                }
                Ok(())
            })?;
            Ok(())
        })?;
    }
    require(protected.iter().all(|p|p.seen),Error::Changed)?;
    Ok(c)
}
fn map_mft_group(spans:&[Span],id:u32)->Result<u64>{
    let logical=u64::from(id)/4;
    let r=spans.iter().find(|r|r.owner==0&&r.kind==DATA&&r.name==Name::Unnamed&&
        logical>=r.vcn&&logical-r.vcn<r.clusters).ok_or(Error::Identity)?;
    Ok(r.lcn+logical-r.vcn)
}
/// Audit a coherent current snapshot against an externally pinned baseline,
/// with a caller-provided bounded heap span workspace and 1KiB FILE scratch.
/// Caller must also retain the existing #74 admission and exact control
/// checks. This proof neither samples media nor grants a write or clean flag.
/// Reusable caller-owned decoded FILE workspaces; allocate off-stack.
pub struct Workspace{guard:GuardWorkspace,parent:parent::Workspace}
impl Workspace{pub const EMPTY:Self=Self{guard:GuardWorkspace::EMPTY,parent:parent::Workspace::EMPTY};}

pub fn audit(pinned:&PinnedSeed<'_>,cur:Snapshot<'_>,dirty:bool,
    span_scratch:&mut[Span],record_scratch:&mut[u8;RECORD],workspace:&mut Workspace)->Result<Summary>{
    let seed=pinned.seed;let l=pinned.layout;let b=l.binding;
    profile(cur,l)?;
    require(seed.boot==cur.boot&&seed.mft.len()==cur.mft.len()&&
        seed.mft_bitmap==cur.mft_bitmap&&seed.volume_bitmap==cur.volume_bitmap&&
        seed.upcase==cur.upcase&&seed.control==cur.control&&
        seed.logfile==cur.logfile&&seed.logfile.iter().all(|&x|x==255),Error::Changed)?;
    // Every allowed modified group is independently checked in full before
    // accepting any variant. All other raw current FILEs stay byte-exact.
    let sg=group(seed,3)?;let cg=group(cur,3)?;
    check_guard_in(sg,sg,seed.mirror,false,&mut workspace.guard)?;
    check_guard_in(sg,cg,cur.mirror,dirty,&mut workspace.guard)?;
    let st=group(seed,b.file)?;let ct=group(cur,b.file)?;
    let sp=group(seed,b.parent)?;let cp=group(cur,b.parent)?;
    let s=parent::Snapshot{target:st,parent:sp,pages:seed.index,upcase:seed.upcase};
    let c=parent::Snapshot{target:ct,parent:cp,pages:cur.index,upcase:cur.upcase};
    let pa=parent::admit_in(s,c,b,&mut workspace.parent)?;
    let records=seed.mft.len()/RECORD;
    for id in 0..records{
        let group=id/4;
        if group==0||group==b.file as usize/4||group==b.parent as usize/4{continue}
        require(record(seed,id)?==record(cur,id)?,Error::Changed)?;
    }
    let used=protected(seed,l,span_scratch,record_scratch)?;
    let ranges=&mut span_scratch[..used];
    // Ensure every completely supplied protected metadata group maps through
    // the fully protected MFT stream. Actual read provenance is a separate
    // caller obligation, not established by this pure function.
    for id in [3,b.file,b.parent,l.reserve,l.control]{
        let _=group(seed,id)?;
        let _=group(cur,id)?;
        let _=map_mft_group(ranges,id)?;
    }
    let totals=all_records(cur,b.volume_clusters,ranges,record_scratch)?;
    Ok(Summary{records,allocated_records:totals.allocated,
        nonresident_streams:totals.streams,physical_runs:totals.physical,sparse_runs:totals.sparse,
        protected_spans:used,protected_clusters:ranges.iter().map(|p|p.clusters).sum(),
        alias_comparisons:totals.compares,parent:pa})
}

#[cfg(test)]
mod tests{
    extern crate std;
    use super::*;
    use std::{boxed::Box,vec};
    const OTHER:&[u8]=b"$\0S\0D\0S\0";
    fn w16(r:&mut[u8],i:usize,x:u16){r[i..i+2].copy_from_slice(&x.to_le_bytes());}
    fn w32(r:&mut[u8],i:usize,x:u32){r[i..i+4].copy_from_slice(&x.to_le_bytes());}
    fn w64(r:&mut[u8],i:usize,x:u64){r[i..i+8].copy_from_slice(&x.to_le_bytes());}
    fn described(id:u32,seq:u16,kind:u32,name:&[u8],lcn:u8,n:u8)->[u8;RECORD]{
        let mut r=[0;RECORD];r[..4].copy_from_slice(b"FILE");
        w16(&mut r,4,48);w16(&mut r,6,3);w16(&mut r,16,seq);
        w16(&mut r,18,1);w16(&mut r,20,56);w16(&mut r,22,if id==5{3}else{1});
        w32(&mut r,24,144);w32(&mut r,28,1024);w32(&mut r,44,id);
        w16(&mut r,48,1);w16(&mut r,510,1);w16(&mut r,1022,1);
        let a=56;w32(&mut r,a,kind);w32(&mut r,a+4,80);r[a+8]=1;
        r[a+9]=(name.len()/2)as u8;w16(&mut r,a+10,64);
        w64(&mut r,a+24,u64::from(n)-1);w16(&mut r,a+32,72);
        for at in [a+40,a+48,a+56]{w64(&mut r,at,u64::from(n)*4096);}
        r[a+64..a+64+name.len()].copy_from_slice(name);
        r[a+72..a+76].copy_from_slice(&[0x11,n,lcn,0]);w32(&mut r,136,u32::MAX);
        r
    }
    fn check(a:[u8;RECORD],b:[u8;RECORD])->Result<Counts>{
        let mut mft=vec![0;8*RECORD];
        mft[5*RECORD..6*RECORD].copy_from_slice(&a);
        mft[6*RECORD..7*RECORD].copy_from_slice(&b);
        let boot=[0;512];let mirror=[0;GROUP];
        let s=Snapshot{boot:&boot,mft:&mft,mft_bitmap:&[0b01100000],
            volume_bitmap:&[],mirror:&mirror,index:&[],upcase:&[],logfile:&[],control:&[]};
        let mut spans=vec![Span{owner:5,sequence:5,kind:INDEX_ALLOC,name:Name::I30,
            vcn:0,lcn:100,clusters:2,seen:false}];
        let mut scratch=Box::new([0;RECORD]);
        all_records(s,1024,&mut spans,&mut scratch)
    }
    #[test]
    fn exact_named_identity_only(){
        let a=described(5,5,INDEX_ALLOC,I30,100,2);
        let b=described(6,6,DATA,OTHER,110,2);
        let c=check(a,b).unwrap();
        assert_eq!((c.allocated,c.streams,c.physical,c.compares),(2,2,2,2));
        for other in [described(5,5,INDEX_ALLOC,OTHER,100,2),
            described(5,6,INDEX_ALLOC,I30,100,2),
            described(5,5,DATA,I30,100,2),
            described(5,5,INDEX_ALLOC,&[],100,2),
            described(5,5,INDEX_ALLOC,I30,99,3)]{
            assert!(check(other,b).is_err());
        }
    }
    #[test]
    fn no_bystander_overlap_named_or_unnamed(){
        let a=described(5,5,INDEX_ALLOC,I30,100,2);
        for bad in [described(6,6,DATA,OTHER,101,2),
            described(6,6,DATA,&[],99,2),
            described(6,6,INDEX_ALLOC,I30,100,2)]{
            assert!(matches!(check(a,bad),Err(Error::Changed)));
        }
        let missing=described(5,5,INDEX_ALLOC,I30,110,2);
        assert!(check(missing,described(6,6,DATA,OTHER,120,2)).is_err());
    }
}

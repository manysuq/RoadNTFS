// SPDX-License-Identifier: GPL-2.0-only
//! Bounded canonical seed transport and current mapped snapshot capture.
//! The caller holds its serializer and supplies coherent block reads;
//! this module cannot write, mount, authorize a writer, or exclude raw writers.
use core::{mem::MaybeUninit,slice};
use super::{authority::{self as a,Layout,Snapshot,Span,Summary,TrustedSha256},parent::{Block,Binding},
    Error,Result,require,GROUP,RECORD};

const DOMAIN:&[u8]=b"ROADNTFS-DIRECT-NATIVE-PIN-V1\0";
pub const MAX_BUNDLE:usize=24*1024*1024;
const MAX_INDEX:usize=128;
const INDEX_WIRE:usize=24+GROUP;
const VOLUME:u64=128*1024*1024;
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
struct Region{start:usize,len:usize}
impl Region{
    fn bytes(self,b:&[u8])->&[u8]{&b[self.start..self.start+self.len]}
    fn bytes_mut(self,b:&mut[u8])->&mut[u8]{&mut b[self.start..self.start+self.len]}
}
struct Cursor<'a>{bytes:&'a[u8],pos:usize}
impl<'a> Cursor<'a>{
    fn take(&mut self,n:usize)->Result<&'a[u8]>{
        let end=self.pos.checked_add(n).ok_or(Error::Shape)?;
        let result=self.bytes.get(self.pos..end).ok_or(Error::Shape)?;
        self.pos=end;Ok(result)
    }
    fn q(&mut self)->Result<u64>{Ok(u64::from_le_bytes(self.take(8)?.try_into().map_err(|_|Error::Shape)?))}
    fn field(&mut self,tag:u64)->Result<Region>{
        require(self.q()?==tag,Error::Shape)?;
        let len=usize::try_from(self.q()?).map_err(|_|Error::Shape)?;
        let start=self.pos;self.take(len)?;Ok(Region{start,len})
    }
}
#[derive(Clone,Copy)]
struct Shape{layout:Layout,fields:[Region;8],index_start:usize,index_count:usize}
fn u32q(c:&mut Cursor<'_>)->Result<u32>{u32::try_from(c.q()?).map_err(|_|Error::Shape)}
fn u16q(c:&mut Cursor<'_>)->Result<u16>{u16::try_from(c.q()?).map_err(|_|Error::Shape)}
impl Shape{
    fn parse(b:&[u8])->Result<Self>{
        require(b.len()<=MAX_BUNDLE,Error::Unsupported)?;
        let mut c=Cursor{bytes:b,pos:0};
        require(c.take(DOMAIN.len())?==DOMAIN,Error::Shape)?;
        let layout=Layout{binding:Binding{file:u32q(&mut c)?,file_seq:u16q(&mut c)?,
            parent:u32q(&mut c)?,parent_seq:u16q(&mut c)?,volume_clusters:c.q()?},
            reserve:u32q(&mut c)?,reserve_seq:u16q(&mut c)?,control:u32q(&mut c)?,control_seq:u16q(&mut c)?};
        let fields=[c.field(1)?,c.field(2)?,c.field(3)?,c.field(4)?,c.field(5)?,c.field(6)?,c.field(7)?,c.field(8)?];
        require(c.q()?==9,Error::Shape)?;
        let index_count=usize::try_from(c.q()?).map_err(|_|Error::Shape)?;
        require(index_count>0&&index_count<=MAX_INDEX,Error::Unsupported)?;
        let index_start=c.pos;
        for _ in 0..index_count{let l=c.q()?;require(l>0&&l<VOLUME/GROUP as u64,Error::Identity)?;
            require(c.field(10)?.len==GROUP,Error::Shape)?;}
        require(c.pos==b.len(),Error::Shape)?;
        Ok(Self{layout,fields,index_start,index_count})
    }
    fn block(self,b:&[u8],i:usize)->Result<(u64,Region)>{
        require(i<self.index_count,Error::Shape)?;
        let mut c=Cursor{bytes:b,pos:self.index_start+i*INDEX_WIRE};
        let l=c.q()?;let r=c.field(10)?;require(r.len==GROUP,Error::Shape)?;Ok((l,r))
    }
    fn snapshot<'a,'b>(self,b:&'a[u8],slots:&'b mut [MaybeUninit<Block<'a>>;MAX_INDEX])->Result<Snapshot<'b>>
    where 'a:'b{
        for (i,p) in slots[..self.index_count].iter_mut().enumerate(){
            let(l,r)=self.block(b,i)?;
            p.write(Block{lcn:l,bytes:r.bytes(b).try_into().map_err(|_|Error::Shape)?});
        }
        // Every element in this exact prefix was initialized above. Any
        // previous descriptor is overwritten before use, no references escape.
        let index=unsafe{slice::from_raw_parts(slots.as_ptr().cast::<Block<'a>>(),self.index_count)};
        let [boot,mft,mb,vb,mirror,up,log,control]=self.fields;
        Ok(Snapshot{boot:boot.bytes(b).try_into().map_err(|_|Error::Shape)?,
            mft:mft.bytes(b),mft_bitmap:mb.bytes(b),volume_bitmap:vb.bytes(b),
            mirror:mirror.bytes(b).try_into().map_err(|_|Error::Shape)?,index,
            upcase:up.bytes(b),logfile:log.bytes(b),control:control.bytes(b)})
    }
}
/// A mount-owned allocation (not a stack local). The block slots contain
/// MaybeUninit only; the borrowing descriptors are overwritten on each call.
pub struct Workspace<'a>{
    seed_blocks:[MaybeUninit<Block<'a>>;MAX_INDEX],
    current_blocks:[MaybeUninit<Block<'a>>;MAX_INDEX],
    spans:[Span;a::MAX_SPANS],record:[u8;RECORD],audit:a::Workspace,
}
impl Workspace<'_>{
    pub const EMPTY:Self=Self{seed_blocks:[MaybeUninit::uninit();MAX_INDEX],
        current_blocks:[MaybeUninit::uninit();MAX_INDEX],spans:[Span::EMPTY;a::MAX_SPANS],
        record:[0;RECORD],audit:a::Workspace::EMPTY};
}
/// No allocation or persistent parser-owned references. Reader returns
/// only after completing the exact requested current bytes.
pub trait ReadExact{fn read(&mut self,physical:u64,out:&mut[u8])->Result<()>;}

// The exact same complete visible native run walk serves capture and plan.
fn stream_parts(spans:&[Span],owner:u32,kind:u32,name:a::Name,len:usize,
    mut visit:impl FnMut(u64,usize,usize)->Result<()>)->Result<()>{
    let mut at=0usize;
    for s in spans.iter().filter(|s|s.owner==owner&&s.kind==kind&&s.name==name){
        let v=usize::try_from(s.vcn).map_err(|_|Error::Shape)?.checked_mul(GROUP).ok_or(Error::Shape)?;
        require(v==at||at==len&&v>=at,Error::Identity)?;
        if at==len{continue}
        let allocated=usize::try_from(s.clusters).map_err(|_|Error::Shape)?.checked_mul(GROUP).ok_or(Error::Shape)?;
        let n=allocated.min(len-at);
        let physical=s.lcn.checked_mul(GROUP as u64).ok_or(Error::Shape)?;
        require(n>0&&physical.checked_add(n as u64).is_some_and(|end|end<=VOLUME),Error::Shape)?;
        visit(physical,at,n)?;
        at+=n;
    }
    require(at==len,Error::Identity)
}
fn stream(reader:&mut impl ReadExact,spans:&[Span],owner:u32,kind:u32,name:a::Name,
    dst:&mut[u8])->Result<()>{
    stream_parts(spans,owner,kind,name,dst.len(),|physical,at,n|reader.read(physical,&mut dst[at..at+n]))
}
/// ABI deliberately comprises only integer offsets, not references or
/// caller-supplied pointers. A plan is materialized only after the actual
/// full live/cohort audit passed. It names each current native payload byte,
/// excluding only trusted framing, and can never authorize a store.
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
#[repr(C)]
pub struct ReadSpan{pub physical:u64,pub offset:u64,pub bytes:u64}
impl ReadSpan{pub const EMPTY:Self=Self{physical:0,offset:0,bytes:0};}
// At most all protected runs plus every independent index block and boot.
pub const MAX_PLAN:usize=a::MAX_SPANS+MAX_INDEX+1;
fn add_plan(out:&mut[ReadSpan],count:&mut usize,bundle_len:usize,physical:u64,region:Region)->Result<()>{
    let bytes=region.len as u64;let offset=region.start as u64;
    require(*count<out.len()&&bytes>0&&physical%GROUP as u64==0&&
        physical.checked_add(bytes).is_some_and(|n|n<=VOLUME)&&
        offset.checked_add(bytes).is_some_and(|n|n<=bundle_len as u64),Error::Shape)?;
    for x in &out[..*count]{
        require(physical>=x.physical+x.bytes||x.physical>=physical+bytes,Error::Identity)?;
        require(offset>=x.offset+x.bytes||x.offset>=offset+bytes,Error::Shape)?;
    }
    out[*count]=ReadSpan{physical,offset,bytes};*count+=1;Ok(())
}
fn derive_plan(shape:Shape,seed:&[u8],spans:&[Span],out:&mut[ReadSpan])->Result<usize>{
    require(out.len()>=MAX_PLAN,Error::Unsupported)?;
    let [boot,mft,mb,vb,mirror,up,log,control]=shape.fields;
    let mut count=0;let extent=seed.len();
    add_plan(out,&mut count,extent,0,boot)?;
    use a::Name::{Unnamed,I30};
    for (r,owner,kind) in [(mft,0,0x80),(mb,0,0xb0),(vb,6,0x80),
        (mirror,1,0x80),(up,10,0x80),(log,2,0x80),(control,shape.layout.control,0x80)]{
        stream_parts(spans,owner,kind,Unnamed,r.len,|physical,at,n|{
            add_plan(out,&mut count,extent,physical,Region{start:r.start+at,len:n})
        })?;
    }
    for i in 0..shape.index_count{
        let(l,r)=shape.block(seed,i)?;let v=i as u64;
        let p=spans.iter().find(|p|p.owner==5&&p.kind==0xa0&&p.name==I30&&v>=p.vcn&&v-p.vcn<p.clusters).ok_or(Error::Identity)?;
        require(l==p.lcn+v-p.vcn,Error::Identity)?;
        add_plan(out,&mut count,extent,l.checked_mul(GROUP as u64).ok_or(Error::Shape)?,r)?;
    }
    // Wire headers are not media bytes. All payload lengths are included,
    // exactly once; disjoint bound output cannot conceal missing regions.
    let payload:usize=shape.fields.iter().map(|r|r.len).sum::<usize>()+shape.index_count*GROUP;
    require(out[..count].iter().map(|r|r.bytes).sum::<u64>()==payload as u64,Error::Identity)?;
    Ok(count)
}
fn record(mft:&[u8],id:u32)->Result<&[u8]>{
    let off=(id as usize).checked_mul(RECORD).ok_or(Error::Shape)?;
    mft.get(off..off+RECORD).ok_or(Error::Shape)
}

/// Snapshot a *live* cohort while the caller excludes its own mutations.
/// Seed header is trusted only after external SHA binding and full seed
/// audit. Current boot and first MFT FILE0 are checked before using the
/// pinned MFT map; current stream-owner FILEs are checked before each
/// other mapping. A pure proof still cannot make an external raw writer
/// impossible; this transport is restricted to the exclusive lab cohort.
///
/// For this gate root has external INDX and its FILE is immutable. No
/// resident-I30 writer is admitted; neither dirty volume nor recovery mode
/// are enabled by the read-only adapter.
pub fn capture<'a,H:TrustedSha256>(seed:&'a[u8],current:&'a mut[u8],expected:[u8;32],
    layout:Layout,hash:H,reader:&mut impl ReadExact,w:&mut Workspace<'a>,dirty:bool)->Result<Summary>{
    run_capture(seed,current,expected,layout,hash,reader,w,dirty,None).map(|(summary,_)|summary)
}
/// Materialize the exact current read plan after full admission; no
/// persistent borrowed Rust references, no repeat hash/copy/decode needed
/// provided the entire plan is observed equal to its validated baseline.
pub fn capture_plan<'a,H:TrustedSha256>(seed:&'a[u8],current:&'a mut[u8],expected:[u8;32],
    layout:Layout,hash:H,reader:&mut impl ReadExact,w:&mut Workspace<'a>,dirty:bool,
    plan:&mut[ReadSpan])->Result<(Summary,usize)>{
    run_capture(seed,current,expected,layout,hash,reader,w,dirty,Some(plan))
}
fn run_capture<'a,H:TrustedSha256>(seed:&'a[u8],current:&'a mut[u8],expected:[u8;32],
    layout:Layout,hash:H,reader:&mut impl ReadExact,w:&mut Workspace<'a>,dirty:bool,
    plan:Option<&mut[ReadSpan]>)->Result<(Summary,usize)>{
    require(current.len()==seed.len(),Error::Shape)?;
    let shape=Shape::parse(seed)?;
    require(shape.layout==layout,Error::Identity)?;
    let s=shape.snapshot(seed,&mut w.seed_blocks)?;
    let pin=a::bind_seed(s,layout,expected,hash)?;
    let first=a::audit(&pin,s,false,&mut w.spans,&mut w.record,&mut w.audit)?;
    let spans=&w.spans[..first.protected_spans];
    require(matches!(first.parent.location,super::parent::Location::External{..}),Error::Unsupported)?;
    let [boot,mft,mb,vb,mirror,up,log,control]=shape.fields;
    // The wire headers are copied from the verified seed only. Every
    // payload is independently read; no initialized seed payload can
    // accidentally stand in for an unread live region.
    current.copy_from_slice(seed);
    for r in shape.fields{r.bytes_mut(current).fill(0);}
    for i in 0..shape.index_count{let(_,r)=shape.block(seed,i)?;r.bytes_mut(current).fill(0);}
    reader.read(0,boot.bytes_mut(current))?;
    require(boot.bytes(current)==s.boot,Error::Changed)?;
    let first_lcn=super::u64le(s.boot,48)?;
    let first_off=first_lcn.checked_mul(GROUP as u64).ok_or(Error::Shape)?;
    reader.read(first_off,&mut w.record)?;
    require(w.record.as_slice()==record(s.mft,0)?,Error::Changed)?;
    use a::Name::{Unnamed,I30};
    stream(reader,spans,0,0x80,Unnamed,mft.bytes_mut(current))?;
    // The immutable stream-owning FILEs must be the current native
    // records. For this external-I30 subset that includes all of root5.
    let live=mft.bytes(current);
    for id in [0,1,2,5,6,10,layout.reserve,layout.control]{
        require(record(live,id)?==record(s.mft,id)?,Error::Changed)?;
    }
    stream(reader,spans,0,0xb0,Unnamed,mb.bytes_mut(current))?;
    stream(reader,spans,6,0x80,Unnamed,vb.bytes_mut(current))?;
    stream(reader,spans,1,0x80,Unnamed,mirror.bytes_mut(current))?;
    stream(reader,spans,10,0x80,Unnamed,up.bytes_mut(current))?;
    stream(reader,spans,2,0x80,Unnamed,log.bytes_mut(current))?;
    stream(reader,spans,layout.control,0x80,Unnamed,control.bytes_mut(current))?;
    for i in 0..shape.index_count{
        let(l,r)=shape.block(seed,i)?;
        let v=i as u64;
        let p=spans.iter().find(|p|p.owner==5&&p.kind==0xa0&&p.name==I30&&v>=p.vcn&&v-p.vcn<p.clusters).ok_or(Error::Identity)?;
        require(l==p.lcn+v-p.vcn,Error::Identity)?;
        reader.read(l.checked_mul(GROUP as u64).ok_or(Error::Shape)?,r.bytes_mut(current))?;
    }
    let c=shape.snapshot(current,&mut w.current_blocks)?;
    let summary=a::audit(&pin,c,dirty,&mut w.spans,&mut w.record,&mut w.audit)?;
    let count=match plan{
        Some(p)=>derive_plan(shape,seed,&w.spans[..summary.protected_spans],p)?,
        None=>0,
    };
    Ok((summary,count))
}


// Pure framing and mapped-read unit cases only; no storage I/O.
#[cfg(test)]
mod tests{
    extern crate std;
    use super::*;
    use std::{vec,vec::Vec};
    fn q(b:&mut Vec<u8>,n:u64){b.extend_from_slice(&n.to_le_bytes());}
    fn frame()->Vec<u8>{
        let mut b=DOMAIN.to_vec();
        for n in [64,1,5,5,32768,68,1,75,1]{q(&mut b,n);}
        for tag in 1..=8{q(&mut b,tag);q(&mut b,0);}
        q(&mut b,9);q(&mut b,1);q(&mut b,4101);q(&mut b,10);q(&mut b,4096);
        b.extend_from_slice(&[0;GROUP]);b
    }
    #[test]
    fn canonical_framing_has_no_trailing_or_short_payload(){
        let b=frame();let shape=Shape::parse(&b).unwrap();
        assert_eq!(shape.index_count,1);
        assert_eq!(shape.block(&b,0).unwrap().0,4101);
        for n in [0,1,DOMAIN.len(),DOMAIN.len()+71,b.len()-1]{
            assert!(Shape::parse(&b[..n]).is_err());
        }
        let mut long=b.clone();long.push(0);assert!(Shape::parse(&long).is_err());
        let mut wrong=b.clone();wrong[0]=0;assert!(Shape::parse(&wrong).is_err());
        let mut wrong=b.clone();wrong[DOMAIN.len()+72]=2;assert!(Shape::parse(&wrong).is_err());
        let mut wrong=b.clone();wrong[shape.index_start..shape.index_start+8].fill(0);
        assert!(Shape::parse(&wrong).is_err());
    }
    struct Reader{calls:Vec<(u64,usize)>}
    impl ReadExact for Reader{
        fn read(&mut self,physical:u64,out:&mut[u8])->Result<()>{
            self.calls.push((physical,out.len()));out.fill((physical/GROUP as u64)as u8);Ok(())
        }
    }
    fn span(vcn:u64,lcn:u64,n:u64)->Span{
        let mut p=Span::EMPTY;p.owner=0;p.kind=0x80;p.vcn=vcn;p.lcn=lcn;p.clusters=n;p
    }
    #[test]
    fn complete_visible_native_run_coverage_and_partial_final_record(){
        let spans=[span(0,100,1),span(1,200,2),span(3,300,1)];
        let mut r=Reader{calls:vec![]};let mut bytes=vec![0;GROUP+RECORD];
        stream(&mut r,&spans,0,0x80,a::Name::Unnamed,&mut bytes).unwrap();
        assert_eq!(r.calls,vec![(100*GROUP as u64,GROUP),(200*GROUP as u64,RECORD)]);
        assert!(bytes[..GROUP].iter().all(|&x|x==100));
        assert!(bytes[GROUP..].iter().all(|&x|x==200));
        let short=[span(0,100,1)];assert!(stream(&mut r,&short,0,0x80,a::Name::Unnamed,&mut bytes).is_err());
        let gap=[span(0,100,1),span(2,200,1)];assert!(stream(&mut r,&gap,0,0x80,a::Name::Unnamed,&mut bytes).is_err());
    }
}


// Extra pure plan invariants (no I/O).
#[cfg(test)]
mod plan_tests{
    use super::*;
    #[test]
    fn exact_nonoverlapping_wire_and_physical_spans(){
        let mut p=[ReadSpan::EMPTY;3];let mut n=0;
        add_plan(&mut p,&mut n,20000,0,Region{start:100,len:512}).unwrap();
        add_plan(&mut p,&mut n,20000,4096,Region{start:800,len:4096}).unwrap();
        assert_eq!(n,2);
        // Reject overlap in either coordinate system, and out-of-bundle.
        assert!(add_plan(&mut p,&mut n,20000,4096,Region{start:6000,len:5}).is_err());
        assert!(add_plan(&mut p,&mut n,20000,8192,Region{start:900,len:5}).is_err());
        assert!(add_plan(&mut p,&mut n,20000,8192,Region{start:19999,len:2}).is_err());
        assert_eq!(n,2);
        add_plan(&mut p,&mut n,20000,8192,Region{start:6000,len:1024}).unwrap();
        assert_eq!(n,3);
        assert!(add_plan(&mut p,&mut n,20000,12288,Region{start:8000,len:5}).is_err());
    }
}


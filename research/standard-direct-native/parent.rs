// SPDX-License-Identifier: GPL-2.0-only
//! Pure bounded FILE_NAME and complete I30 tree duplicate binding.
//! All supplied images must come from independently owned, coherent
//! native mappings. No I/O, locks, reservation or write authority here.
use super::{File,Error,Result,Times,check_time,require,u16le,u32le,u64le,w16,w64,RECORD,GROUP,ATTR_LIST,DATA};
use core::cmp::Ordering;

const MAX_NODES:usize=128;
const MAX_DEPTH:usize=8;
const ROOT:usize=usize::MAX;
const REF_MASK:u64=(1u64<<48)-1;
const FN:u32=0x30;
const INDEX_ROOT:u32=0x90;
const INDEX_ALLOC:u32=0xa0;
const BITMAP:u32=0xb0;
const I30:&[u8]=b"$\0I\x003\x000\0";
const UPCASE_LEN:usize=65536*2;

#[derive(Clone,Copy)]
pub struct Block<'a>{pub lcn:u64,pub bytes:&'a[u8;GROUP]}
#[derive(Clone,Copy)]
pub struct Snapshot<'a>{
    pub target:&'a[u8;GROUP],
    pub parent:&'a[u8;GROUP],
    pub pages:&'a[Block<'a>],
    /// Caller independently resolves and binds native $UpCase bytes.
    pub upcase:&'a[u8],
}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct Binding{
    pub file:u32,pub file_seq:u16,pub parent:u32,pub parent_seq:u16,
    pub volume_clusters:u64,
}
impl Binding{
    fn file_ref(self)->u64{u64::from(self.file)|(u64::from(self.file_seq)<<48)}
    fn parent_ref(self)->u64{u64::from(self.parent)|(u64::from(self.parent_seq)<<48)}
    fn check(self)->Result<()>{
        require(self.file>=16&&self.parent==5&&self.file_seq!=0&&self.parent_seq!=0&&
            self.volume_clusters>0,Error::Identity)
    }
}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub enum Location{
    Resident{offset_in_file:usize},
    External{vcn:usize,lcn:u64,offset_in_indx:usize},
}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct Admission{
    pub initial_exact:bool,pub times:Times,pub location:Location,
    pub keys:usize,pub pages:usize,pub depth:usize,
}
pub struct IndexDelta{pub vcn:usize,pub lcn:u64,pub bytes:[u8;GROUP]}
pub struct Candidate{
    pub target:[u8;GROUP],
    pub parent:[u8;GROUP],
    pub index:Option<IndexDelta>,
}
/// Caller-owned output buffers, intended for bounded off-stack allocation.
/// No value of this type authorizes I/O; discard it after any returned error.
pub struct CandidateSlots{
    pub target:[u8;GROUP],
    pub parent:[u8;GROUP],
    pub index:[u8;GROUP],
    pub selected:Option<(usize,u64)>,
}
impl CandidateSlots{
    pub const EMPTY:Self=Self{target:[0;GROUP],parent:[0;GROUP],index:[0;GROUP],selected:None};
}
#[derive(Clone,Copy,Eq,PartialEq)]
struct Name {len:usize,units:[u16;255],namespace:u8,home:u64}
impl Name{
    fn from_key(v:View<'_>,at:usize,len:usize)->Result<Self>{
        require(len>=68,Error::Shape)?;
        let n=v.byte(at+64)? as usize;let namespace=v.byte(at+65)?;
        require(n>0&&len==66+2*n&&namespace<=3,Error::Unsupported)?;
        let mut units=[0;255];
        for(i,x)in units[..n].iter_mut().enumerate(){*x=v.u16(at+66+2*i)?;require(*x!=0,Error::Shape)?;}
        Ok(Self{len:n,units,namespace,home:v.u64(at)?})
    }
    fn fold(&self,up:&[u8])->Result<[u16;255]>{
        let mut out=[0;255];
        for(i,x)in out[..self.len].iter_mut().enumerate(){*x=u16le(up,2*self.units[i] as usize)?;}
        Ok(out)
    }
}
struct Target{
    si:usize,fn_dup:usize,name:Name,dup:[u8;56],
    canonical:[u8;56],times:Times,
}

fn resident(a:&[u8],name:&[u8])->Result<(usize,usize)>{
    require(a[8]==0&&u16le(a,12)?==0,Error::Unsupported)?;
    let off=u16le(a,20)? as usize;let len=u32le(a,16)? as usize;
    require(off>=24&&off%8==0&&off<=a.len()&&len<=a.len()-off,Error::Shape)?;
    attr_name(a,name,24,off)?;
    Ok((off,len))
}
fn attr_name(a:&[u8],want:&[u8],floor:usize,limit:usize)->Result<()>{
    let n=2*a[9] as usize;require(n==want.len(),Error::Unsupported)?;
    if n==0{return Ok(())}
    let off=u16le(a,10)? as usize;
    require(off>=floor&&off%2==0&&off<=limit&&n<=limit-off&&
            a.get(off..off+n)==Some(want),Error::Shape)
}
fn target(file:&File,b:Binding)->Result<Target>{
    let si=file.si(b.file,b.file_seq)?;
    let mut found=None;let mut size=None;
    // This profile deliberately keeps ordinary archived files only,
    // with no extended/reparse attributes or stream/accounting changes.
    require(u32le(&file.decoded,si+24)?==0x20,Error::Unsupported)?;
    file.attrs(|pos,kind,a|{
        if matches!(kind,0xc0|0xd0|0xe0){return Err(Error::Unsupported)}
        if kind==FN{
            require(found.is_none(),Error::Unsupported)?;
            let(off,len)=resident(a,&[])?;
            let v=View::plain(&a[off..off+len]);
            let name=Name::from_key(v,0,len)?;
            require(name.namespace!=2&&name.home==b.parent_ref(),Error::Identity)?;
            let at=pos+off+8;
            let dup=v.array::<56>(8)?;
            found=Some((at,name,dup));
        }
        if kind==DATA{
            require(size.is_none(),Error::Unsupported)?;
            size=Some((u64le(a,40)?,u64le(a,48)?));
        }
        Ok(())
    })?;
    let(fn_dup,name,dup)=found.ok_or(Error::Shape)?;
    let(alloc,len)=size.ok_or(Error::Shape)?;
    require(fn_dup>=file.first&&fn_dup+56<=file.used&&
            (si+16<=fn_dup||fn_dup+56<=si),Error::Shape)?;
    let mut canonical=[0;56];
    canonical[..32].copy_from_slice(&file.decoded[si-8..si+24]);
    w64(&mut canonical,32,alloc);w64(&mut canonical,40,len);
    canonical[48..52].copy_from_slice(&file.decoded[si+24..si+28]);
    let times=Times{mtime:u64le(&file.decoded,si)?,ctime:u64le(&file.decoded,si+8)?};
    Ok(Target{si,fn_dup,name,dup,canonical,times})
}
fn file_group_into(seed:&[u8;GROUP],cur:&[u8;GROUP],number:u32,flags:u16,
    base:&mut File,current:&mut File)->Result<()>{
    let at=(number as usize%4)*RECORD;
    require(seed[..at]==cur[..at]&&seed[at+RECORD..]==cur[at+RECORD..],Error::Changed)?;
    File::parse_kind_into(&seed[at..at+RECORD],flags,base)?;
    File::parse_kind_into(&cur[at..at+RECORD],flags,current)
}
fn file_eq(a:&File,b:&File,fields:&[(usize,usize)])->Result<()>{
    require(a.usa==b.usa&&a.first==b.first&&a.used==b.used&&
            a.number==b.number&&a.sequence==b.sequence,Error::Identity)?;
    for &(at,len) in fields{require(at>=a.first&&at<=a.used&&len<=a.used-at,Error::Shape)?;}
    // All actual restored trailer bytes are compared here (unless part of
    // an exact derived value). Skipping the mechanical USA array does not
    // ignore extra logical data: each replacement is compared at its
    // restored sector trailer. Both raw records were independently fixed up.
    for i in 0..RECORD{
        if (a.usa..a.usa+6).contains(&i)||fields.iter().any(|&(p,n)|(p..p+n).contains(&i)){continue}
        require(a.decoded[i]==b.decoded[i],Error::Changed)?;
    }
    Ok(())
}

/// Logical byte view of an encoded INDX, replacing every sector trailer
/// with its verified USA value. A selected duplicate can cross a trailer.
#[derive(Clone,Copy)]
struct View<'a>{bytes:&'a[u8],usa:Option<usize>}
impl<'a> View<'a>{
    fn plain(bytes:&'a[u8])->Self{Self{bytes,usa:None}}
    fn indx(bytes:&'a[u8;GROUP],vcn:usize)->Result<Self>{
        require(&bytes[..4]==b"INDX"&&u64le(bytes,16)?==vcn as u64,Error::Identity)?;
        let off=u16le(bytes,4)? as usize;let first=u32le(bytes,24)? as usize;
        require(u16le(bytes,6)?==9&&off>=40&&off%2==0&&off+18<=510&&
            off+18<=24usize.checked_add(first).ok_or(Error::Shape)?,Error::Shape)?;
        let tag=u16le(bytes,off)?;
        require(tag!=0&&tag!=u16::MAX,Error::Fixup)?;
        for end in (510..GROUP).step_by(512){require(u16le(bytes,end)?==tag,Error::Fixup)?;}
        Ok(Self{bytes,usa:Some(off)})
    }
    fn byte(self,i:usize)->Result<u8>{
        require(i<self.bytes.len(),Error::Shape)?;
        let src=match self.usa{
            Some(u) if i%512>=510 => u+2+2*(i/512)+(i%512-510),
            _=>i,
        };
        self.bytes.get(src).copied().ok_or(Error::Shape)
    }
    fn array<const N:usize>(self,at:usize)->Result<[u8;N]>{
        let mut b=[0;N];require(at<=self.bytes.len()&&N<=self.bytes.len()-at,Error::Shape)?;
        for(i,x)in b.iter_mut().enumerate(){*x=self.byte(at+i)?;}
        Ok(b)
    }
    fn u16(self,at:usize)->Result<u16>{Ok(u16::from_le_bytes(self.array(at)?))}
    fn u32(self,at:usize)->Result<u32>{Ok(u32::from_le_bytes(self.array(at)?))}
    fn u64(self,at:usize)->Result<u64>{Ok(u64::from_le_bytes(self.array(at)?))}
}

struct Parent<'a>{file:&'a File,root_off:usize,root_len:usize}
impl Parent<'_>{
    fn root(&self)->View<'_>{View::plain(&self.file.decoded[self.root_off..self.root_off+self.root_len])}
}
fn validate_allocation(a:&[u8],pages:&[Block<'_>],b:Binding)->Result<()>{
    let n=pages.len();require(n>0&&n<=MAX_NODES,Error::Unsupported)?;
    let bytes=(n*GROUP)as u64;
    require(a[8]==1&&a.len()>=64&&u16le(a,12)?==0&&u16le(a,34)?==0&&
        u64le(a,16)?==0&&u64le(a,24)?==n as u64-1&&
        u64le(a,40)?==bytes&&u64le(a,48)?==bytes&&u64le(a,56)?==bytes,Error::Unsupported)?;
    let mut pos=u16le(a,32)? as usize;
    require(pos>=72&&pos<=a.len(),Error::Shape)?;
    attr_name(a,I30,64,pos)?;
    let mut vcn=0usize;let mut lcn=0i128;
    loop{
        let h=*a.get(pos).ok_or(Error::Shape)?;pos+=1;
        if h==0{break}
        let len=(h&15)as usize;let delta=(h>>4)as usize;
        require((1..=8).contains(&len)&&(1..=8).contains(&delta)&&pos+len+delta<=a.len(),Error::Shape)?;
        let mut w=[0;8];w[..len].copy_from_slice(&a[pos..pos+len]);pos+=len;
        let count=u64::from_le_bytes(w);
        let mut d=if a[pos+delta-1]&128!=0{[255;8]}else{[0;8]};
        d[..delta].copy_from_slice(&a[pos..pos+delta]);pos+=delta;
        lcn+=i64::from_le_bytes(d) as i128;
        require(count>0&&count<=n as u64-vcn as u64&&lcn>0&&
                lcn+count as i128<=b.volume_clusters as i128,Error::Shape)?;
        for j in 0..count as usize{
            require(pages[vcn+j].lcn==lcn as u64+j as u64,Error::Identity)?;
        }
        vcn+=count as usize;
    }
    require(vcn==n&&pages.iter().enumerate().all(|(i,p)|pages[..i].iter().all(|q|q.lcn!=p.lcn)),Error::Identity)?;
    Ok(())
}
fn parent<'a>(file:&'a File,pages:&[Block<'_>],b:Binding)->Result<Parent<'a>>{
    require(file.number==b.parent&&file.sequence==b.parent_seq&&u16le(&file.decoded,18)?==1,Error::Identity)?;
    let mut root=None;let mut alloc=false;let mut bits=false;
    file.attrs(|pos,kind,a|{
        match kind{
            ATTR_LIST=>return Err(Error::Unsupported),
            INDEX_ROOT=>{
                require(root.is_none(),Error::Unsupported)?;
                let(off,len)=resident(a,I30)?;
                let r=&a[off..off+len];
                require(r.len()>=32&&u32le(r,0)?==FN&&u32le(r,4)?==1&&
                    u32le(r,8)?==GROUP as u32&&r[12..16]==[1,0,0,0],Error::Unsupported)?;
                let flags=u32le(r,28)?;
                require(flags==u32::from(!pages.is_empty()),Error::Shape)?;
                root=Some((pos+off,len));
            },
            INDEX_ALLOC=>{
                require(!alloc&&!pages.is_empty(),Error::Unsupported)?;
                validate_allocation(a,pages,b)?;alloc=true;
            },
            BITMAP=>{
                require(!bits&&!pages.is_empty(),Error::Unsupported)?;
                let(off,len)=resident(a,I30)?;
                let val=&a[off..off+len];let n=pages.len();
                require(len>0&&len<=MAX_NODES/8+8&&n<=len*8,Error::Shape)?;
                // No inactive holes or unaccounted in-use index blocks.
                for i in 0..len*8{
                    require((val[i/8]>>(i%8))&1==u8::from(i<n),Error::Unsupported)?;
                }
                bits=true;
            },
            _=>{},
        }
        Ok(())
    })?;
    require(alloc==!pages.is_empty()&&bits==alloc,Error::Shape)?;
    let(root_off,root_len)=root.ok_or(Error::Shape)?;
    Ok(Parent{file,root_off,root_len})
}
fn check_upcase(a:&[u8],b:&[u8])->Result<()>{
    require(a.len()==UPCASE_LEN&&a==b,Error::Changed)?;
    for v in 0..65536usize {
        let fold=u16le(a,v*2)? as usize;
        require(u16le(a,fold*2)? as usize==fold,Error::Unsupported)?;
    }
    for c in 0x61..=0x7ausize{require(u16le(a,c*2)? as usize==c-32,Error::Unsupported)?;}
    Ok(())
}

#[derive(Clone,Copy)]
struct Node{first:usize,end:usize,internal:bool}
fn node(view:View<'_>,header:usize)->Result<Node>{
    let off=view.u32(header)? as usize;let used=view.u32(header+4)? as usize;
    let total=view.u32(header+8)? as usize;let flags=view.u32(header+12)?;
    require(off>=16&&off%8==0&&used%8==0&&off+16<=used&&used<=total&&
            total==view.bytes.len().checked_sub(header).ok_or(Error::Shape)?&&flags<=1,Error::Shape)?;
    Ok(Node{first:header+off,end:header+used,internal:flags==1})
}
fn view_node<'a>(p:&'a Parent<'_>,pages:&'a[Block<'a>],id:usize)->Result<(View<'a>,Node)>{
    let(view,header)=if id==ROOT{(p.root(),16)}
        else{
            let b=pages.get(id).ok_or(Error::Shape)?;
            (View::indx(b.bytes,id)?,24)
        };
    let n=node(view,header)?;
    Ok((view,n))
}
#[derive(Clone,Copy)]
struct Entry{size:usize,key:usize,ref_id:u64,last:bool,child:Option<usize>}
fn entry(view:View<'_>,n:Node,pos:usize)->Result<Entry>{
    require(pos>=n.first&&pos<=n.end&&16<=n.end-pos,Error::Shape)?;
    let ref_id=view.u64(pos)?;let size=view.u16(pos+8)? as usize;
    let key=view.u16(pos+10)? as usize;let flags=view.u16(pos+12)?;
    require(size>=16&&size%8==0&&size<=n.end-pos&&flags<=3&&view.u16(pos+14)?==0,Error::Shape)?;
    let last=flags&2!=0;let has=flags&1!=0;
    require(has==n.internal,Error::Shape)?;
    let needs=16+key+if has{8}else{0};
    require(size==(needs+7)&!7,Error::Unsupported)?;
    let child=if has{
        Some(usize::try_from(view.u64(pos+size-8)?).map_err(|_|Error::Shape)?)
    }else{None};
    if last{require(key==0&&pos+size==n.end,Error::Shape)?;}
    else{require(key>=68&&ref_id>>48!=0&&pos+size<n.end,Error::Shape)?;}
    Ok(Entry{size,key,ref_id,last,child})
}
#[derive(Clone,Copy)]
struct Frame{node:usize,pos:usize,child_done:bool}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
struct Found{node:usize,dup:usize}
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
struct Walk{found:Found,keys:usize,pages:usize,depth:usize}
fn walk<'a>(p:&'a Parent<'_>,pages:&'a[Block<'a>],up:&[u8],target:&Name,b:Binding)->Result<Walk>{
    require(pages.len()<=MAX_NODES,Error::Unsupported)?;
    let(_,root)=view_node(p,pages,ROOT)?;
    let mut stack=[Frame{node:ROOT,pos:0,child_done:false};MAX_DEPTH];
    stack[0].pos=root.first;
    let mut depth=1usize;let mut max_depth=1usize;let mut visited=[false;MAX_NODES];
    let mut keys=0usize;let mut found=None;
    let mut prev=[0;255];let mut prev_len=0usize;
    let tfold=target.fold(up)?;
    while depth>0{
        let frame=stack[depth-1];
        let(view,n)=view_node(p,pages,frame.node)?;
        let e=entry(view,n,frame.pos)?;
        if let Some(child)=e.child{
            if !frame.child_done{
                require(depth<MAX_DEPTH&&child<pages.len()&&!visited[child],Error::Unsupported)?;
                visited[child]=true;stack[depth-1].child_done=true;
                let(_,cn)=view_node(p,pages,child)?;
                stack[depth]=Frame{node:child,pos:cn.first,child_done:false};
                depth+=1;max_depth=max_depth.max(depth);continue
            }
        }
        if e.last{depth-=1;continue}
        let at=frame.pos+16;
        let name=Name::from_key(view,at,e.key)?;
        require(name.home==b.parent_ref(),Error::Identity)?;
        let fold=name.fold(up)?;
        // Native sort uses folded name first. This deliberately refuses
        // equal folded names rather than guessing case/DOS tie semantics.
        if keys>0{require(prev[..prev_len].cmp(&fold[..name.len])==Ordering::Less,Error::Unsupported)?;}
        prev=fold;prev_len=name.len;keys+=1;
        if e.ref_id&REF_MASK==u64::from(b.file)||fold[..name.len]==tfold[..target.len]{
            require(found.is_none()&&e.ref_id==b.file_ref()&&name==*target,Error::Identity)?;
            found=Some(Found{node:frame.node,dup:at+8});
        }
        stack[depth-1]=Frame{node:frame.node,pos:frame.pos+e.size,child_done:false};
    }
    require(visited[..pages.len()].iter().all(|x|*x),Error::Shape)?;
    Ok(Walk{found:found.ok_or(Error::Identity)?,keys,pages:pages.len(),depth:max_depth})
}
fn duplicate(p:&Parent<'_>,pages:&[Block<'_>],f:Found)->Result<[u8;56]>{
    view_node(p,pages,f.node)?.0.array(f.dup)
}
fn compare_index(a:&Block<'_>,b:&Block<'_>,node_id:usize,dup:usize)->Result<()>{
    let v=View::indx(a.bytes,node_id)?;let w=View::indx(b.bytes,node_id)?;
    let usa=v.usa.ok_or(Error::Shape)?;
    require(v.usa==w.usa&&a.lcn==b.lcn&&dup>=24&&dup<=GROUP-56&&
        dup>=usa+18,Error::Identity)?;
    for i in 0..GROUP{
        if (usa..usa+18).contains(&i)||(dup..dup+56).contains(&i){continue}
        require(v.byte(i)?==w.byte(i)?,Error::Changed)?;
    }
    Ok(())
}

/// Four caller-owned decoded FILE slots. Kernel integration must allocate
/// this bounded workspace off-stack; the convenience wrappers are host-only.
pub struct Workspace{target_seed:File,target_cur:File,parent_seed:File,parent_cur:File}
impl Workspace{
    pub const EMPTY:Self=Self{target_seed:File::EMPTY,target_cur:File::EMPTY,
        parent_seed:File::EMPTY,parent_cur:File::EMPTY};
}
struct Checked{target:Target,root_off:usize,walk:Walk,admission:Admission}
fn checked<'a>(seed:Snapshot<'a>,current:Snapshot<'a>,b:Binding,w:&mut Workspace)->Result<Checked>{
    b.check()?;check_upcase(seed.upcase,current.upcase)?;
    require(seed.pages.len()==current.pages.len(),Error::Changed)?;
    file_group_into(seed.target,current.target,b.file,1,&mut w.target_seed,&mut w.target_cur)?;
    let old=target(&w.target_seed,b)?;let now=target(&w.target_cur,b)?;
    require(old.si==now.si&&old.fn_dup==now.fn_dup&&old.name==now.name,Error::Changed)?;
    file_eq(&w.target_seed,&w.target_cur,&[(old.si,16),(old.fn_dup,56)])?;
    file_group_into(seed.parent,current.parent,b.parent,3,&mut w.parent_seed,&mut w.parent_cur)?;
    let prior=parent(&w.parent_seed,seed.pages,b)?;let cur=parent(&w.parent_cur,current.pages,b)?;
    require(prior.root_off==cur.root_off&&prior.root_len==cur.root_len,Error::Changed)?;
    let w0=walk(&prior,seed.pages,seed.upcase,&old.name,b)?;
    let w1=walk(&cur,current.pages,current.upcase,&now.name,b)?;
    require(w0==w1,Error::Changed)?;
    let f=w1.found;
    let location=if f.node==ROOT {
        let at=prior.root_off+f.dup;
        file_eq(prior.file,cur.file,&[(at,56)])?;
        Location::Resident{offset_in_file:at}
    }else{
        require(seed.parent==current.parent,Error::Changed)?;
        let p=current.pages.get(f.node).ok_or(Error::Shape)?;
        Location::External{vcn:f.node,lcn:p.lcn,offset_in_indx:f.dup}
    };
    let mut unchanged=seed.target==current.target&&seed.parent==current.parent;
    for(i,(a,c))in seed.pages.iter().zip(current.pages).enumerate(){
        require(a.lcn==c.lcn,Error::Identity)?;
        if a.bytes!=c.bytes{unchanged=false;}
        if f.node==i{compare_index(a,c,i,f.dup)?;}
        else{require(a.bytes==c.bytes,Error::Changed)?;}
    }
    // A formatter may produce stale FILE_NAME duplicate fields in an
    // initially pinned image. Only the exact seed is allowed to be stale.
    // Later admission requires *both* independent duplicates equal the
    // complete reconstruction from current SI and immutable DATA.
    if !unchanged{
        require(now.dup==now.canonical&&duplicate(&cur,current.pages,f)?==now.canonical,Error::Changed)?;
    }
    let admission=Admission{initial_exact:unchanged,times:now.times,location,
        keys:w1.keys,pages:w1.pages,depth:w1.depth};
    Ok(Checked{target:now,root_off:cur.root_off,walk:w1,admission})
}
pub fn admit_in<'a>(seed:Snapshot<'a>,current:Snapshot<'a>,b:Binding,w:&mut Workspace)->Result<Admission>{
    Ok(checked(seed,current,b,w)?.admission)
}
pub fn admit<'a>(seed:Snapshot<'a>,current:Snapshot<'a>,b:Binding)->Result<Admission>{
    let mut w=Workspace::EMPTY;
    admit_in(seed,current,b,&mut w)
}

fn patch_indx_into(raw:&[u8;GROUP],node:usize,dup:usize,new:&[u8;56],out:&mut[u8;GROUP])->Result<()>{
    let view=View::indx(raw,node)?;let usa=view.usa.ok_or(Error::Shape)?;
    require(dup>=usa+18&&dup<=GROUP-56,Error::Shape)?;
    out.copy_from_slice(raw);
    // Materialize the exact logical representation. This preserves even
    // the selected duplicate bytes at a restored sector-trailer position.
    for i in (510..GROUP).step_by(512){
        out[i]=view.byte(i)?;out[i+1]=view.byte(i+1)?;
    }
    out[dup..dup+56].copy_from_slice(new);
    let tag=u16le(raw,usa)?;
    let next=if tag==65534{1}else{tag+1};
    w16(out,usa,next);
    for(j,i)in(510..GROUP).step_by(512).enumerate(){
        let word=u16le(out,i)?;
        w16(out,usa+2+2*j,word);w16(out,i,next);
    }
    let again=View::indx(out,node)?;
    require(again.array::<56>(dup)?==*new,Error::Changed)?;
    Ok(())
}

/// Pure candidate. No write permission: all live current comparisons,
/// owner/bitmap checks, quiescence, dirty gating and checked transport
/// completion remain external. The output comprises *only* the affected
/// target group, parent group, and optional single logical INDX block.
pub fn next_in<'a>(seed:Snapshot<'a>,current:Snapshot<'a>,b:Binding,t:Times,
    w:&mut Workspace,out:&mut CandidateSlots)->Result<()>{
    out.selected=None;
    check_time(t)?;
    let Checked{target,root_off,walk,..}=checked(seed,current,b,w)?;
    let mut dup=target.canonical;
    w64(&mut dup,8,t.mtime);w64(&mut dup,16,t.ctime);
    w64(&mut w.target_cur.decoded,target.si,t.mtime);
    w64(&mut w.target_cur.decoded,target.si+8,t.ctime);
    w.target_cur.decoded[target.fn_dup..target.fn_dup+56].copy_from_slice(&dup);
    out.target.copy_from_slice(current.target);out.parent.copy_from_slice(current.parent);
    out.index.fill(0);
    let slot=(b.file as usize%4)*RECORD;
    // Parent DIR uses separately validated flags; target uses the original
    // FILE-only scope and never modifies attribute shape or allocation.
    w.target_cur.reseal_to(&mut out.target[slot..slot+RECORD],&mut w.target_seed)?;
    let f=walk.found;
    if f.node==ROOT{
        let at=root_off+f.dup;
        require(at>=w.parent_cur.first&&at<=w.parent_cur.used&&56<=w.parent_cur.used-at,Error::Shape)?;
        w.parent_cur.decoded[at..at+56].copy_from_slice(&dup);
        let slot=(b.parent as usize%4)*RECORD;
        w.parent_cur.reseal_to(&mut out.parent[slot..slot+RECORD],&mut w.parent_seed)?;
    }else{
        let block=current.pages.get(f.node).ok_or(Error::Shape)?;
        patch_indx_into(block.bytes,f.node,f.dup,&dup,&mut out.index)?;
        out.selected=Some((f.node,block.lcn));
    }
    Ok(())
}
pub fn next<'a>(seed:Snapshot<'a>,current:Snapshot<'a>,b:Binding,t:Times)->Result<Candidate>{
    let mut w=Workspace::EMPTY;let mut out=CandidateSlots::EMPTY;
    next_in(seed,current,b,t,&mut w,&mut out)?;
    let index=out.selected.map(|(vcn,lcn)|IndexDelta{vcn,lcn,bytes:out.index});
    Ok(Candidate{target:out.target,parent:out.parent,index})
}

/// Mount-local immutable locator produced ONLY by a complete seed/current
/// native tree admission. Contains no borrowed refs, raw pointer or
/// caller-supplied physical authority. Root FILE and every other key,
/// mapping, name and node shape are fixed. The caller must also compare
/// every actual current cohort byte to its validated expected image at
/// each admission, and may advance that image only after checked exact
/// successor publication. No inference of unchanged media from this proof.
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct SelectedLocator{
    binding:Binding,si:usize,fn_dup:usize,node:usize,lcn:u64,dup:usize,
    keys:usize,pages:usize,depth:usize,
}
impl SelectedLocator{
    pub fn location(&self)->(usize,u64,usize){(self.node,self.lcn,self.dup)}
    pub fn offsets(&self)->(usize,usize){(self.si,self.fn_dup)}
    pub fn tree_shape(&self)->(usize,usize,usize){(self.keys,self.pages,self.depth)}
}
/// Full initial proof; only the externally allocated I30 case is
/// supported by the actual writer. All names, ordering, unique selected
/// identity, every INDX and root shape are validated by checked().
pub fn locate_in<'a>(seed:Snapshot<'a>,current:Snapshot<'a>,b:Binding,w:&mut Workspace)->Result<SelectedLocator>{
    let c=checked(seed,current,b,w)?;
    let (node,lcn,dup)=match c.admission.location{
        Location::External{vcn,lcn,offset_in_indx}=>(vcn,lcn,offset_in_indx),
        _=>return Err(Error::Unsupported),
    };
    Ok(SelectedLocator{binding:b,si:c.target.si,fn_dup:c.target.fn_dup,node,lcn,dup,
        keys:c.admission.keys,pages:c.admission.pages,depth:c.admission.depth})
}
fn locator_target(seed:&[u8;GROUP],cur:&[u8;GROUP],loc:&SelectedLocator,w:&mut Workspace)->Result<Target>{
    let b=loc.binding;
    file_group_into(seed,cur,b.file,1,&mut w.target_seed,&mut w.target_cur)?;
    let old=target(&w.target_seed,b)?;let now=target(&w.target_cur,b)?;
    require(old.si==loc.si&&old.fn_dup==loc.fn_dup&&now.si==loc.si&&now.fn_dup==loc.fn_dup&&old.name==now.name,Error::Identity)?;
    file_eq(&w.target_seed,&w.target_cur,&[(loc.si,16),(loc.fn_dup,56)])?;
    Ok(now)
}
/// Check the exact selected entry at its already proven boundary. The
/// 56-byte duplicate begins at key+8; the entry starts 16 bytes before
/// the key. It is not a new scan and cannot select another name/record.
fn locator_entry(block:&Block<'_>,loc:&SelectedLocator,want:&Name)->Result<[u8;56]>{
    require(block.lcn==loc.lcn,Error::Identity)?;
    let view=View::indx(block.bytes,loc.node)?;let n=node(view,24)?;
    let pos=loc.dup.checked_sub(24).ok_or(Error::Shape)?;
    let e=entry(view,n,pos)?;
    require(!e.last&&e.ref_id==loc.binding.file_ref(),Error::Identity)?;
    let name=Name::from_key(view,pos+16,e.key)?;
    require(name==*want&&name.home==loc.binding.parent_ref(),Error::Identity)?;
    view.array::<56>(loc.dup)
}
fn locator_current<'a>(seed:Snapshot<'a>,current:Snapshot<'a>,b:Binding,loc:&SelectedLocator,w:&mut Workspace)->Result<Target>{
    b.check()?;
    require(loc.binding==b&&loc.pages>0&&loc.pages<=MAX_NODES&&loc.node<loc.pages&&
        loc.keys>0&&loc.depth>1&&loc.depth<=MAX_DEPTH&&seed.pages.len()==loc.pages&&
        current.pages.len()==loc.pages,Error::Identity)?;
    // These are exact immutable memory comparisons, in addition to the
    // caller's complete current-media comparison. They independently
    // refuse changed/unexpected tree/root/name mappings even if a stale
    // locator were supplied. No repeated UpCase decoding or tree walk.
    require(seed.parent==current.parent&&seed.upcase.len()==UPCASE_LEN&&seed.upcase==current.upcase,Error::Changed)?;
    let now=locator_target(seed.target,current.target,loc,w)?;
    for(i,(old,cur))in seed.pages.iter().zip(current.pages).enumerate(){
        require(old.lcn==cur.lcn,Error::Identity)?;
        if i!=loc.node{require(old.bytes==cur.bytes,Error::Changed)?;}
    }
    let old=&seed.pages[loc.node];let cur=&current.pages[loc.node];
    compare_index(old,cur,loc.node,loc.dup)?;
    let _=locator_entry(old,loc,&now.name)?;
    let duplicate=locator_entry(cur,loc,&now.name)?;
    // Exactly the original seed is allowed to have formatter-stale
    // duplicates. Every actual revised image must already be canonical.
    if seed.target!=current.target||old.bytes!=cur.bytes{
        require(now.dup==now.canonical&&duplicate==now.canonical,Error::Changed)?;
    }
    Ok(now)
}
fn next_tag(x:u16)->u16{if x==65534{1}else{x+1}}
/// Local exact transition from a previously fully admitted immutable
/// tree, with complete actual current comparison still external. All
/// successor values and freshly encoded USA are verified locally from
/// the *actual* predecessor; no key/ref/name/shape change is possible.
/// Full next_in + successor admit_in is the independent shadow oracle.
pub fn next_local_in<'a>(seed:Snapshot<'a>,current:Snapshot<'a>,b:Binding,loc:&SelectedLocator,t:Times,
    w:&mut Workspace,out:&mut CandidateSlots)->Result<()>{
    out.selected=None;check_time(t)?;
    let target=locator_current(seed,current,b,loc,w)?;
    let old_file_tag=w.target_cur.tag;
    let prior=&current.pages[loc.node];let v=View::indx(prior.bytes,loc.node)?;
    let old_indx_usa=v.usa.ok_or(Error::Shape)?;let old_indx_tag=u16le(prior.bytes,old_indx_usa)?;
    let mut dup=target.canonical;
    w64(&mut dup,8,t.mtime);w64(&mut dup,16,t.ctime);
    w64(&mut w.target_cur.decoded,loc.si,t.mtime);
    w64(&mut w.target_cur.decoded,loc.si+8,t.ctime);
    w.target_cur.decoded[loc.fn_dup..loc.fn_dup+56].copy_from_slice(&dup);
    out.target.copy_from_slice(current.target);out.parent.copy_from_slice(current.parent);
    let at=(b.file as usize%4)*RECORD;
    w.target_cur.reseal_to(&mut out.target[at..at+RECORD],&mut w.target_seed)?;
    patch_indx_into(prior.bytes,loc.node,loc.dup,&dup,&mut out.index)?;
    // Exact local successor shape/bytes relative to immutable seed, plus
    // canonical duplicate contents, both freshly advanced actual USA
    // tags, complete unchanged bystander FILE bytes and selected identity.
    let after=locator_target(seed.target,&out.target,loc,w)?;
    require(after.times==t&&after.dup==dup&&after.canonical==dup&&
        w.target_cur.tag==next_tag(old_file_tag),Error::Changed)?;
    let selected=Block{lcn:loc.lcn,bytes:&out.index};
    compare_index(&seed.pages[loc.node],&selected,loc.node,loc.dup)?;
    let view=View::indx(selected.bytes,loc.node)?;
    require(view.usa==Some(old_indx_usa)&&u16le(selected.bytes,old_indx_usa)?==next_tag(old_indx_tag)&&
        locator_entry(&selected,loc,&after.name)?==dup,Error::Changed)?;
    out.selected=Some((loc.node,loc.lcn));Ok(())
}


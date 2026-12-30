// SPDX-License-Identifier: GPL-2.0-only
// New separately versioned initial-only enrollment. No mutable decisions,
// native log changes, or runtime writer authorization in this research stage.
pub const EN_MAGIC:&[u8;8]=b"ST2ENR01";
pub const EN_SLOT:usize=16*GROUP;
pub const EN_LEN:usize=256+512+6*GROUP+4;
pub const EN_PAGES:usize=38;
#[repr(C)]
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct OriginRun{pub vcn:u64,pub lcn:u64,pub pages:u64}
impl OriginRun{const EMPTY:Self=Self{vcn:0,lcn:0,pages:0};}
#[repr(C)]
#[derive(Clone,Copy,Debug,Eq,PartialEq)]
pub struct Origin{pub id:u32,pub seq:u16,pub reserved:u16,pub bytes:u64,pub group:u64,pub count:usize,pub runs:[OriginRun;32]}
impl Origin{
    pub fn piece(&self,v:u64)->Result<(u64,u64)>{
        require(v<self.bytes/GROUP as u64&&self.count>0&&self.count<=32,Error::Identity)?;
        let r=self.runs[..self.count].iter().find(|r|v>=r.vcn&&v-r.vcn<r.pages).ok_or(Error::Identity)?;
        let d=v-r.vcn;Ok((r.lcn+d,r.pages-d))
    }
}
fn origin_into(p:&[Span],id:u32,seq:u16,bytes:u64,group:u64,o:&mut Origin)->Result<()>{
    o.id=id;o.seq=seq;o.reserved=0;o.bytes=bytes;o.group=group;o.count=0;
    o.runs.fill(OriginRun::EMPTY);
    let mut v=0u64;
    for r in p.iter().filter(|x|x.owner==id&&x.kind==DATA&&x.name==Name::Unnamed){
        require(r.sequence==seq&&o.count<32&&r.vcn==v&&r.clusters>0,Error::Identity)?;
        o.runs[o.count]=OriginRun{vcn:v,lcn:r.lcn,pages:r.clusters};o.count+=1;
        v=v.checked_add(r.clusters).ok_or(Error::Shape)?;
    }
    require(v*GROUP as u64==bytes&&o.count>0,Error::Identity)
}
fn crc32(b:&[u8])->u32{
    let mut c=u32::MAX;for &x in b{c^=u32::from(x);for _ in 0..8{c=(c>>1)^((0u32.wrapping_sub(c&1))&0xedb88320);}}!c
}
fn qeq(b:&[u8],at:usize,x:u64)->Result<()>{require(u64le(b,at)?==x,Error::Identity)}
fn eq_page(b:&[u8],p:&[u8;GROUP])->Result<()>{require(b==p,Error::Changed)}
fn check_enrollment(r:&V2Registered<'_>,wire:&[u8])->Result<()> {
    require(wire.len()==EN_LEN&&wire.get(..8)==Some(EN_MAGIC)&&
        u32le(wire,8)?==3&&u32le(wire,12)?as usize==EN_LEN&&
        u32le(wire,EN_LEN-4)?==crc32(&wire[..EN_LEN-4]),Error::Shape)?;
    let l=r.layout;let s=r.seed;let g=r.guard;let a=r.origins;
    qeq(wire,16,128*1024*1024)?;qeq(wire,24,V2_DATA)?;qeq(wire,32,V2_RESERVE)?;
    let scale=GROUP as u64;
    for(i,x)in [r.control_at,r.control_group,g[0],g[1]].into_iter().enumerate(){qeq(wire,40+8*i,x*scale)?;}
    for(i,x)in [l.target[0].file,l.target[1].file,l.reserve,l.control,l.target[0].parent,l.target[1].parent].into_iter().enumerate(){qeq(wire,72+8*i,u64::from(x))?;}
    for(i,x)in [l.target[0].file_seq,l.target[1].file_seq,l.reserve_seq,l.control_seq,l.target[0].parent_seq,l.target[1].parent_seq].into_iter().enumerate(){qeq(wire,120+8*i,u64::from(x))?;}
    qeq(wire,168,u64::from(l.root_seq))?;
    for(i,o)in a.iter().enumerate(){
        qeq(wire,176+8*i,o.piece(0)?.0*scale)?;qeq(wire,200+8*i,o.group*scale)?;
    }
    let cookie=&wire[224..256];require(cookie.iter().any(|&v|v!=0),Error::Identity)?;
    // Every enrolled physical group remains independently disjoint.
    // The full run census has already proved all DATA/control ownership.
    let sites=[r.control_group,g[0],g[1],a[0].group,a[1].group,a[2].group];
    require(sites.iter().enumerate().all(|(i,&x)|x>=4&&!sites[..i].contains(&x)),Error::Identity)?;
    require(&wire[256..768]==s.base.boot,Error::Changed)?;
    for(i,&lcn)in sites.iter().enumerate(){eq_page(&wire[768+i*GROUP..768+(i+1)*GROUP],s.wire.page(lcn)?)?;}
    // Old Standard requires exact initial replicated controls, omitted
    // decision banks and zero padding. New version has different magic
    // and no possible session state transitions. Every byte constrained.
    let ctl=s.base.control;
    require(ctl.len()==EN_PAGES*GROUP&&ctl[EN_SLOT..EN_SLOT+EN_LEN]==*wire,Error::Changed)?;
    for i in 0..EN_PAGES{
        let at=i*GROUP;let p=&ctl[at..at+GROUP];
        if matches!(i,0|1|4|5|8|9){
            let magic=if i<4{b"ST2HD001"}else if i<8{b"ST2MD001"}else{b"ST2CK001"};
            require(&p[..8]==magic&&&p[8..40]==cookie&&p[40..GROUP-4].iter().all(|&x|x==0)&&
                u32le(p,GROUP-4)?==crc32(&p[..GROUP-4]),Error::Changed)?;
        }else if at>=EN_SLOT&&at<EN_SLOT+EN_LEN {
            let used=(EN_SLOT+EN_LEN-at).min(GROUP);
            require(p[..used]==wire[at-EN_SLOT..at-EN_SLOT+used]&&p[used..].iter().all(|&x|x==0),Error::Changed)?;
        }else{require(p.iter().all(|&x|x==0),Error::Changed)?;}
    }
    Ok(())
}
/// Both external pins checked before trusting enrollment or seed layout.
/// native_enrollment is the actual separately resolved native root-control
/// identity/read from the caller, not an arbitrary physical pointer.
pub fn validate_enrolled<'a,H:TrustedSha256,J:TrustedSha256>(s:V2Snapshot<'a>,l:V2Layout,
    expected_seed:[u8;32],seed_hash:H,native_enrollment:&[u8],expected_en:[u8;32],mut en_hash:J,
    spans:&mut[Span],scratch:&mut[u8;RECORD],seen:&mut[u8;4096],plan:&mut[u64],w:&mut Workspace,origins:&'a mut [Origin;3])->Result<V2Validated<'a>>{
    require(native_enrollment.len()==EN_LEN,Error::Shape)?;
    en_hash.update(native_enrollment)?;require(en_hash.finish()?==expected_en,Error::Identity)?;
    let v=validate_v2(s,l,expected_seed,seed_hash,spans,scratch,seen,plan,w,origins)?;
    check_enrollment(&v.proposal,native_enrollment)?;Ok(v)
}

fn plain_origin(s:Snapshot<'_>,id:u32,seq:u16,size:u64,scratch:&mut[u8;RECORD])->Result<()> {
    require(decode_record(record(s,id as usize)?,id as usize,true,scratch)?==Some(seq)&&
        u16le(scratch,22)?==1&&u16le(scratch,18)?==1,Error::Identity)?;
    let mut data=0;let mut names=0;
    attrs(scratch,|a|{
        if a.kind==DATA {data+=1;require(a.nonresident&&a.name.is_empty()&&a.flags==0&&u16le(a.raw,34)?==0&&
            u64le(a.raw,40)?==size&&u64le(a.raw,48)?==size&&u64le(a.raw,56)?==size,Error::Identity)?;}
        else{require(!a.nonresident,Error::Unsupported)?;}
        if a.kind==0x30{let off=u16le(a.raw,20)?as usize;let n=u32le(a.raw,16)?as usize;
            require(n>=66&&off+n<=a.raw.len()&&a.raw[off+65]!=2,Error::Identity)?;names+=1;}
        Ok(())
    })?;require(data==1&&names==1,Error::Identity)
}

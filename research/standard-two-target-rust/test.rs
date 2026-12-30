// SPDX-License-Identifier: GPL-2.0-only
#[path="direct_native/lib.rs"] mod native;
use native::{Error,Result,GROUP,Times,parent::{self,Block,Binding},authority::*,capture::*};
use std::{env,fs,process::{Command,Stdio},io::Write};
struct Cursor<'a>{b:&'a[u8],i:usize}
impl<'a> Cursor<'a>{
    fn take(&mut self,n:usize)->&'a[u8]{let a=self.i;self.i+=n;&self.b[a..self.i]}
    fn q(&mut self)->u64{u64::from_le_bytes(self.take(8).try_into().unwrap())}
    fn u16(&mut self)->u16{self.q().try_into().unwrap()}
    fn u32(&mut self)->u32{self.q().try_into().unwrap()}
    fn field(&mut self,tag:u64)->&'a[u8]{assert_eq!(self.q(),tag);let n=self.q() as usize;self.take(n)}
    fn binding(&mut self)->Binding{Binding{file:self.u32(),file_seq:self.u16(),parent:self.u32(),parent_seq:self.u16(),volume_clusters:self.q()}}
    fn indexes(&mut self,tag:u64)->Vec<Block<'a>>{
        assert_eq!(self.q(),tag);let n=self.q();assert!((1..=128).contains(&n));
        (0..n).map(|_|Block{lcn:self.q(),bytes:self.field(tag+1).try_into().unwrap()}).collect()
    }
}
struct Input<'a>{layout:V2Layout,boot:&'a[u8;512],mft:&'a[u8],mb:&'a[u8],vb:&'a[u8],mirror:&'a[u8;GROUP],
    up:&'a[u8],log:&'a[u8],ctl:&'a[u8],root:Vec<Block<'a>>,parents:[Vec<Block<'a>>;2],lcns:Vec<u64>,wire:Vec<u8>}
impl<'a> Input<'a>{
    fn parse(raw:&'a[u8])->Self{
        let mut c=Cursor{b:raw,i:0};assert_eq!(c.take(V2_DOMAIN.len()),V2_DOMAIN);
        let version=c.q();let root_seq=c.u16();let reserve=c.u32();let reserve_seq=c.u16();let control=c.u32();let control_seq=c.u16();assert_eq!(c.q(),V2_DATA);
        let layout=V2Layout{version,root_seq,reserve,reserve_seq,control,control_seq,target:[c.binding(),c.binding()]};
        let boot=c.field(1).try_into().unwrap();let mft=c.field(2);let mb=c.field(3);let vb=c.field(4);let mirror=c.field(5).try_into().unwrap();
        let up=c.field(6);let log=c.field(7);let ctl=c.field(8);
        let root=c.indexes(9);let parents=[c.indexes(11),c.indexes(13)];
        assert_eq!(c.q(),15);let n=c.q()as usize;assert!((1..=V2_NGROUP).contains(&n));
        let mut lcns=Vec::new();let mut wire=Vec::new();
        for _ in 0..n{lcns.push(c.q());let b=c.field(16);assert_eq!(b.len(),GROUP);wire.extend_from_slice(b);}
        assert_eq!(c.i,raw.len());Self{layout,boot,mft,mb,vb,mirror,up,log,ctl,root,parents,lcns,wire}
    }
    fn snap(&self)->V2Snapshot<'_>{
        V2Snapshot{base:Snapshot{boot:self.boot,mft:self.mft,mft_bitmap:self.mb,volume_bitmap:self.vb,mirror:self.mirror,index:&self.root,upcase:self.up,logfile:self.log,control:self.ctl},
            parent_index:[&self.parents[0],&self.parents[1]],wire:V2Wire{lcns:&self.lcns,bytes:&self.wire}}
    }
    fn validate(&self,expected:[u8;32])->Result<V2Validated<'_>>{
        validate_v2(self.snap(),self.layout,expected,HostSha(Vec::new()),&mut vec![Span::EMPTY;V2_NSPAN],&mut Box::new([0;1024]),
            &mut Box::new([0;4096]),&mut vec![0;V2_NGROUP],&mut Box::new(native::authority::Workspace::EMPTY))
    }
    fn register(&self,expected:[u8;32])->Result<V2Registered<'_>>{self.validate(expected)?.admit()}
}
struct HostSha(Vec<u8>);
fn hex(s:&str)->[u8;32]{let mut b=[0;32];assert_eq!(s.len(),64);for (i,x)in b.iter_mut().enumerate(){*x=u8::from_str_radix(&s[i*2..i*2+2],16).unwrap();}b}
impl TrustedSha256 for HostSha{
    fn update(&mut self,b:&[u8])->Result<()>{self.0.extend_from_slice(b);Ok(())}
    fn finish(self)->Result<[u8;32]>{
        let mut child=Command::new("/usr/bin/sha256sum").stdin(Stdio::piped()).stdout(Stdio::piped()).spawn().map_err(|_|Error::State)?;
        child.stdin.take().ok_or(Error::State)?.write_all(&self.0).map_err(|_|Error::State)?;
        let out=child.wait_with_output().map_err(|_|Error::State)?;
        if !out.status.success(){return Err(Error::State)}let s=std::str::from_utf8(&out.stdout).map_err(|_|Error::State)?;
        Ok(hex(&s[..64]))
    }
}
fn forged<'a>(s:V2Snapshot<'a>,l:V2Layout)->Result<V2Validated<'a>>{
    let mut h=HostSha(Vec::new());v2_seed_chunks(s,l,|b|h.update(b))?;let pin=h.finish()?;
    validate_v2(s,l,pin,HostSha(Vec::new()),&mut vec![Span::EMPTY;V2_NSPAN],&mut Box::new([0;1024]),
        &mut Box::new([0;4096]),&mut vec![0;V2_NGROUP],&mut Box::new(native::authority::Workspace::EMPTY))
}
fn time(i:u64)->Times{Times{mtime:135000000000000000+i,ctime:135000000000000001+i}}
fn act(target:usize,rank:u64,i:u64)->V2Action{V2Action::Times{target,rank,times:time(i)}}
fn offer(o:&mut V2Owner<'_, '_>,a:V2Action){if let V2Action::Times{target,rank,times}=a{o.offer(target,rank,times).unwrap();}}
fn build(o:&mut V2Owner<'_,'_>,a:V2Action,observed:&[u8],w:&mut StampWork,shadow:&mut parent::CandidateSlots)->(u64,Vec<u8>){
    let token=o.prepare(a,observed,w,shadow).unwrap();let (pair,before,again)=o.pending().unwrap();assert_eq!(again,token);
    let mut next=observed.to_vec();
    for (i,p) in pair.iter().enumerate(){let off=p.offset as usize;assert_eq!(&observed[off..off+GROUP],before[i]);next[off..off+GROUP].copy_from_slice(&p.after);}
    (token,next)
}
fn main(){
    let args:Vec<_>=env::args().collect();let raw=fs::read(&args[1]).unwrap();let input=Input::parse(&raw);
    let expected=hex(&args[2]);let mut canonical=Vec::new();
    v2_seed_chunks(input.snap(),input.layout,|b|{canonical.extend_from_slice(b);Ok(())}).unwrap();
    assert_eq!(canonical,raw);let verified=input.validate(expected).unwrap();
    if args[3]=="interleaved"{
        let [a,b]=verified.coords();assert_eq!(a.target,b.parent);assert_eq!(verified.admit().err(),Some(Error::Identity));
        println!("{{\"full_native_facts_passed\":true,\"cross_parent_refused\":true,\"collision_lcn\":{}}}",a.target);return
    }
    let reg=verified.admit().unwrap();let allocated=reg.allocated();let coords=reg.coords();let guard=reg.guard();let groups=input.lcns.len();
    let mut live=input.wire.clone();let mut work=Box::new(StampWork::EMPTY);let mut shadow=Box::new(parent::CandidateSlots::EMPTY);
    let mut owner=V2Owner::bind(reg,&mut live,&mut work).unwrap();let oracle=fs::read(&args[4]).unwrap();
    let actions=[V2Action::SetDirty,act(0,1,1),act(1,1,3),act(0,2,5),act(0,1,1),act(1,2,7),V2Action::ClearDirty];
    let mut observed=input.wire.clone();let n=observed.len();assert_eq!(oracle.len(),n*actions.len());
    for (i,a)in actions.into_iter().enumerate(){
        offer(&mut owner,a);let (token,next)=build(&mut owner,a,&observed,&mut work,&mut shadow);
        assert_eq!(&next,&oracle[i*n..(i+1)*n],"independent Python actual native successor {i}");
        owner.publish_model(a,token,&next).unwrap();assert_eq!(owner.expected(),next);observed=next;
        if i==2{assert_eq!(owner.published_rank(0).unwrap(),1);assert_eq!(owner.published_rank(1).unwrap(),1);}
        if i==4{assert_eq!(owner.published_rank(0).unwrap(),2);}
    }
    assert!(owner.offer(0,3,time(9)).is_err());assert_eq!(owner.published_rank(1).unwrap(),2);
    drop(owner);
    // Exact externally pinned seed cannot be substituted by a mutating claim.
    let mut bad=expected;bad[0]^=1;assert!(input.register(bad).is_err());
    // Even if a deliberately contradictory research witness is separately
    // pinned, full wire/decoded snapshot/control/sequence gate refuses it.
    let mut s=input.snap();let mut badwire=input.wire.clone();badwire[0]^=1;s.wire.bytes=&badwire;
    assert_eq!(forged(s,input.layout).err(),Some(Error::Changed));
    let mut s=input.snap();let mut badctl=input.ctl.to_vec();badctl[0]^=1;s.base.control=&badctl;
    assert_eq!(forged(s,input.layout).err(),Some(Error::Identity));
    let mut l=input.layout;l.target[0].file_seq+=1;
    let mut badctl=input.ctl.to_vec();let at=V2_CONTROL.len()+8*8;
    badctl[at..at+8].copy_from_slice(&u64::from(l.target[0].file_seq).to_le_bytes());
    let mut s=input.snap();s.base.control=&badctl;
    assert_eq!(forged(s,l).err(),Some(Error::Identity));
    let mut badlive=input.wire.clone();badlive[0]^=1;
    assert!(V2Owner::bind(input.register(expected).unwrap(),&mut badlive,&mut work).is_err());
    let mut refused=0;
    for k in 0..7{
        let reg=input.register(expected).unwrap();let mut live=input.wire.clone();let mut o=V2Owner::bind(reg,&mut live,&mut work).unwrap();
        let (token,dirty)=build(&mut o,V2Action::SetDirty,&input.wire,&mut work,&mut shadow);
        o.publish_model(V2Action::SetDirty,token,&dirty).unwrap();
        let action=act(0,1,1);offer(&mut o,action);
        if k==0 {assert!(o.prepare(V2Action::ClearDirty,&dirty,&mut work,&mut shadow).is_err());}
        else if k==1 {let mut stale=dirty.clone();stale[0]^=1;assert!(o.prepare(action,&stale,&mut work,&mut shadow).is_err());}
        else{
            let(token,mut next)=build(&mut o,action,&dirty,&mut work,&mut shadow);
            match k {2=>assert!(o.publish_model(action,token+1,&next).is_err()),
                3=>assert!(o.publish_model(act(1,1,1),token,&next).is_err()),
                4=>{let i=input.lcns.binary_search(&coords[0].leaf).unwrap()*GROUP;next[i+100]^=1;assert!(o.publish_model(action,token,&next).is_err());},
                5=>{let i=input.lcns.binary_search(&coords[1].target).unwrap()*GROUP;next[i+120]^=1;assert!(o.publish_model(action,token,&next).is_err());},
                6=>assert!(o.publish_model(act(0,1,3),token,&next).is_err()),_=>unreachable!()}
        }
        assert_eq!(o.state_code(),3);assert_eq!(o.expected(),dirty);assert!(o.offer(1,1,time(3)).is_err());refused+=1;
    }
    for phase in [V2Action::SetDirty,V2Action::ClearDirty]{
        let reg=input.register(expected).unwrap();let mut live=input.wire.clone();let mut o=V2Owner::bind(reg,&mut live,&mut work).unwrap();
        let mut observed=input.wire.clone();
        if phase==V2Action::ClearDirty{let(t,next)=build(&mut o,V2Action::SetDirty,&observed,&mut work,&mut shadow);o.publish_model(V2Action::SetDirty,t,&next).unwrap();observed=next;}
        let(t,mut next)=build(&mut o,phase,&observed,&mut work,&mut shadow);
        let at=input.lcns.binary_search(&guard[1]).unwrap()*GROUP;
        next[at..at+GROUP].copy_from_slice(&observed[at..at+GROUP]);
        assert!(o.publish_model(phase,t,&next).is_err()&&o.state_code()==3);assert_eq!(o.expected(),observed);refused+=1;
    }
    let mut live=input.wire.clone();let mut o=V2Owner::bind(input.register(expected).unwrap(),&mut live,&mut work).unwrap();
    let(t,dirty)=build(&mut o,V2Action::SetDirty,&input.wire,&mut work,&mut shadow);o.publish_model(V2Action::SetDirty,t,&dirty).unwrap();
    let a=act(0,1,1);offer(&mut o,a);let(t,next)=build(&mut o,a,&dirty,&mut work,&mut shadow);o.publish_model(a,t,&next).unwrap();
    assert!(o.publish_model(a,t,&next).is_err()&&o.state_code()==3);assert_eq!(o.expected(),next);refused+=1;
    println!("{{\"native_successors_compared\":7,\"private_fail_closed_cases\":{},\"grant_and_initial_pin_refusals\":5,\"allocated_clusters\":{},\"wire_groups\":{},\"captured_bytes\":{},\"target_groups\":[[{},{}],[{},{}]],\"guard\":[{},{}]}}",
        refused,allocated,groups,n,coords[0].target,coords[0].leaf,coords[1].target,coords[1].leaf,guard[0],guard[1]);
}

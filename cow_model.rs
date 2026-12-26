//! Tiny encoded-block COW extent-exchange persistence model; no I/O to images.
use std::collections::{BTreeMap,BTreeSet};
const B:usize=256; type Block=[u8;B]; const CRC:usize=B-4;
const NR:usize=6; const NP:usize=3; const PHYS:usize=16; const RING:usize=4;
const META:usize=PHYS; const VOLUME:usize=META+NP; const HEAD:usize=VOLUME+2; const WAL:usize=HEAD+2;
const SLOT:usize=6; const NB:usize=WAL+RING*SLOT; const VID:u64=0x4510_cca0;
const T:[usize;2]=[0,2]; const POOLS:[usize;4]=[1,3,4,5]; const UNUSED:u16=u16::MAX;
const M_META:u32=0x4d465431; const M_VOL:u32=0x564f4c31; const M_HEAD:u32=0x434f4e31;
const M_DESC:u32=0x434f5731; const M_MARK:u32=0x4d415231;
type Res<T>=Result<T,&'static str>;
fn put16(b:&mut Block,i:usize,v:u16){b[i..i+2].copy_from_slice(&v.to_le_bytes());}
fn put32(b:&mut Block,i:usize,v:u32){b[i..i+4].copy_from_slice(&v.to_le_bytes());}
fn put64(b:&mut Block,i:usize,v:u64){b[i..i+8].copy_from_slice(&v.to_le_bytes());}
fn g16(b:&Block,i:usize)->u16{u16::from_le_bytes(b[i..i+2].try_into().unwrap())}
fn g32(b:&Block,i:usize)->u32{u32::from_le_bytes(b[i..i+4].try_into().unwrap())}
fn g64(b:&Block,i:usize)->u64{u64::from_le_bytes(b[i..i+8].try_into().unwrap())}
const fn crc_table()->[u32;256]{let mut t=[0;256];let mut i=0;while i<256{let mut x=i as u32;let mut j=0;while j<8{x=(x>>1)^if x&1!=0{0x82f63b78}else{0};j+=1;}t[i]=x;i+=1;}t}
const CT:[u32;256]=crc_table();
fn crc(x:&[u8])->u32{let mut c=!0u32;for &v in x{c=(c>>8)^CT[((c^v as u32)&255)as usize];}!c}
fn seal(mut b:Block)->Block{let x=crc(&b[..CRC]);put32(&mut b,CRC,x);b}
fn sealed(b:&Block)->bool{crc(&b[..CRC])==g32(b,CRC)}
fn frame(magic:u32)->Block{let mut b=[0;B];put32(&mut b,0,magic);put64(&mut b,8,VID);b}
fn exact_frame(b:&Block,magic:u32)->Res<()>{if !sealed(b)||g32(b,0)!=magic||g64(b,8)!=VID{Err("invalid frame")}else{Ok(())}}
fn data(seq:u64,index:usize)->Block{std::array::from_fn(|i|((seq*53+(index as u64)*19+i as u64*13+(i>>3)as u64*7)%251+1)as u8)}
#[derive(Clone,Copy,Debug,Eq,PartialEq)] struct Rec{id:u16,seq:u16,attrs:u32,len:usize,map:[u16;4]}
fn expected_len(i:usize)->usize{if T.contains(&i){4}else{2}}
fn attrs(i:usize)->u32{0x5ab20000|(i as u32)}
#[derive(Clone,Debug,Eq,PartialEq)] struct Meta([Rec;NR]);
impl Meta{
 fn seed()->Self{let mut next=0u16;Self(std::array::from_fn(|i|{let len=expected_len(i);let mut map=[UNUSED;4];for x in &mut map[..len]{*x=next;next+=1;}Rec{id:(16+i)as u16,seq:1,attrs:attrs(i),len,map}}))}
 fn valid(&self)->Res<()>{let mut used=[false;PHYS];for (i,r) in self.0.iter().enumerate(){if r.id!=(16+i)as u16||r.seq!=1||r.attrs!=attrs(i)||r.len!=expected_len(i)||r.map[r.len..].iter().any(|&v|v!=UNUSED){return Err("record identity/shape");}for &p in &r.map[..r.len]{let u=used.get_mut(p as usize).ok_or("physical bounds")?;if *u{return Err("crosslink");}*u=true;}}if used.iter().all(|v|*v){Ok(())}else{Err("allocation permutation")}}
 fn page(&self,id:usize)->Block{let mut b=frame(M_META);put32(&mut b,16,id as u32);for k in 0..2{let r=self.0[id*2+k];let at=32+k*32;put16(&mut b,at,r.id);put16(&mut b,at+2,r.seq);put32(&mut b,at+4,r.attrs);put32(&mut b,at+8,r.len as u32);for(j,&v)in r.map.iter().enumerate(){put16(&mut b,at+16+j*2,v);}}seal(b)}
 fn from_pages(p:&[Block;NP])->Res<Self>{let mut m=Self::seed();for (i,b) in p.iter().enumerate(){exact_frame(b,M_META)?;if g32(b,16)!=i as u32{return Err("page identity");}for k in 0..2{let at=32+k*32;m.0[i*2+k]=Rec{id:g16(b,at),seq:g16(b,at+2),attrs:g32(b,at+4),len:g32(b,at+8)as usize,map:std::array::from_fn(|j|g16(b,at+16+j*2))};}if m.page(i)!=*b{return Err("unrecognized changed page bytes");}}m.valid()?;Ok(m)}
 fn witness(&self)->u32{let mut b=vec![];for i in 0..NP{b.extend_from_slice(&g32(&self.page(i),CRC).to_le_bytes());}crc(&b)}
 fn touched(t:usize,p:usize)->Res<Vec<usize>>{if !T.contains(&t)||!POOLS.contains(&p){return Err("target/pool identity");}let mut x=vec![t/2,p/2];x.sort_unstable();x.dedup();Ok(x)}
 fn exchange(&self,t:usize,start:usize,p:usize)->Res<(Self,[u16;2])>{Self::touched(t,p)?;if start%2!=0||start.checked_add(2).ok_or("range overflow")?>self.0[t].len{return Err("range");}self.valid()?;let mut m=self.clone();let shadow=[self.0[p].map[0],self.0[p].map[1]];for i in 0..2{m.0[t].map[start+i]=shadow[i];m.0[p].map[i]=self.0[t].map[start+i];}m.valid()?;Ok((m,shadow))}
}
#[derive(Clone,Copy,Debug,Eq,PartialEq)] enum Phase{Clean=0,Entering=1,Active=2,Leaving=3}
#[derive(Clone,Copy,Debug,Eq,PartialEq)] struct Head{gen:u64,retired:u64,phase:Phase,witness:u32}
fn encode_head(h:Head)->Block{let mut b=frame(M_HEAD);put64(&mut b,16,h.gen);put64(&mut b,24,h.retired);put32(&mut b,32,h.phase as u32);put32(&mut b,36,h.witness);seal(b)}
fn decode_head(b:&Block)->Res<Head>{exact_frame(b,M_HEAD)?;let phase=match g32(b,32){0=>Phase::Clean,1=>Phase::Entering,2=>Phase::Active,3=>Phase::Leaving,_=>return Err("control phase")};let h=Head{gen:g64(b,16),retired:g64(b,24),phase,witness:g32(b,36)};if h.gen==0||matches!(phase,Phase::Active|Phase::Clean)&&h.witness!=0||encode_head(h)!=*b{return Err("control encoding");}Ok(h)}
fn vol(copy:usize,dirty:bool)->Block{let mut b=frame(M_VOL);put32(&mut b,16,copy as u32);put32(&mut b,20,dirty as u32);put64(&mut b,24,0x4510_feed);seal(b)}
#[derive(Clone)] struct Disk{stable:Vec<Block>,pending:BTreeMap<usize,Block>}
impl Disk{
 fn seed()->Self{let mut stable=vec![[0;B];NB];let m=Meta::seed();for i in 0..PHYS{stable[i]=data(0,i);}for i in 0..NP{stable[META+i]=m.page(i);}for i in 0..2{stable[VOLUME+i]=vol(i,false);}stable[HEAD+1]=encode_head(Head{gen:1,retired:0,phase:Phase::Clean,witness:0});Self{stable,pending:BTreeMap::new()}}
 fn head(&self)->Res<Head>{let mut hs:Vec<_>=(0..2).filter_map(|i|decode_head(&self.stable[HEAD+i]).ok()).collect();hs.sort_by_key(|h|h.gen);if hs.len()==2&&hs[0].gen==hs[1].gen&&hs[0]!=hs[1]{return Err("conflicting heads");}hs.last().copied().ok_or("no control head")}
 fn raw_meta(&self)->Res<Meta>{Meta::from_pages(&std::array::from_fn(|i|self.stable[META+i]))}
 fn dirty(&self)->bool{(0..2).all(|i|self.stable[VOLUME+i]==vol(i,true))}
 fn raw_clean(&self)->bool{(0..2).all(|i|self.stable[VOLUME+i]==vol(i,false))}
 fn visible(&self,m:&Meta)->Vec<Block>{T.iter().flat_map(|&t|m.0[t].map[..4].iter().map(|&p|self.stable[p as usize])).collect()}
 // Enumerate independent None/full/first-half/last-half persistence of
 // every outstanding write. No ordering promise before successful flush.
 fn crashes(&self,mut visit:impl FnMut(Disk)){let p:Vec<_>=self.pending.iter().collect();let combinations=4usize.pow(p.len()as u32);for mut code in 0..combinations{let mut stable=self.stable.clone();for (&at,bytes) in &p{match code%4{0=>{},1=>stable[at]=**bytes,2=>stable[at][..B/2].copy_from_slice(&bytes[..B/2]),_=>stable[at][B/2..].copy_from_slice(&bytes[B/2..])}code/=4;}visit(Disk{stable,pending:BTreeMap::new()});}}
}
#[derive(Clone)] struct Snap{disk:Disk,acked:u64,label:&'static str}
struct Io{disk:Disk,acked:u64,trace:Vec<Snap>,capture:bool}
impl Io{
 fn new(disk:Disk,acked:u64,capture:bool)->Self{Self{disk,acked,trace:vec![],capture}}
 fn snap(&mut self,label:&'static str){if self.capture{self.trace.push(Snap{disk:self.disk.clone(),acked:self.acked,label});}}
 fn write(&mut self,at:usize,b:Block,label:&'static str){assert!(at<NB);self.disk.pending.insert(at,b);self.snap(label);}
 fn flush(&mut self,label:&'static str){for (at,b) in std::mem::take(&mut self.disk.pending){self.disk.stable[at]=b;}self.snap(label);}
 fn publish(&mut self,h:&mut Head,phase:Phase,retired:u64)->Res<()> {let witness=if matches!(phase,Phase::Entering|Phase::Leaving){self.disk.raw_meta()?.witness()}else{0};let next=Head{gen:h.gen.checked_add(1).ok_or("head exhausted")?,retired,phase,witness};self.write(HEAD+(next.gen%2)as usize,encode_head(next),"control-write");self.flush("control-durable");*h=next;Ok(())}
 fn dirty_pages(&mut self,d:bool){for i in 0..2{self.write(VOLUME+i,vol(i,d),"dirty-page");}self.flush("dirty-flush");}
 fn ack(&mut self,seq:u64){assert_eq!(seq,self.acked+1);self.acked=seq;self.snap("ACK");}
}
#[derive(Clone,Copy,Debug,Eq,PartialEq)] struct Desc{seq:u64,t:usize,p:usize,start:usize,pc:usize,pages:[usize;2],old:[u32;2],new:[u32;2],phys:[u16;2],data:[u32;2]}
fn desc_block(d:Desc)->Block{let mut b=frame(M_DESC);put64(&mut b,16,d.seq);for(i,v)in [d.t,d.p,d.start,d.pc,d.pages[0],d.pages[1]].into_iter().enumerate(){put32(&mut b,24+4*i,v as u32);}for i in 0..2{put32(&mut b,48+4*i,d.old[i]);put32(&mut b,56+4*i,d.new[i]);put16(&mut b,64+2*i,d.phys[i]);put32(&mut b,72+4*i,d.data[i]);}seal(b)}
fn parse_desc(b:&Block)->Res<Desc>{exact_frame(b,M_DESC)?;let d=Desc{seq:g64(b,16),t:g32(b,24)as usize,p:g32(b,28)as usize,start:g32(b,32)as usize,pc:g32(b,36)as usize,pages:[g32(b,40)as usize,g32(b,44)as usize],old:[g32(b,48),g32(b,52)],new:[g32(b,56),g32(b,60)],phys:[g16(b,64),g16(b,66)],data:[g32(b,72),g32(b,76)]};if d.seq==0||d.pc==0||d.pc>2||(d.pc==1&&(d.pages[1]!=0||d.old[1]!=0||d.new[1]!=0))||desc_block(d)!=*b{return Err("descriptor shape");}Ok(d)}
fn wal(seq:u64)->usize{WAL+(((seq-1)%RING as u64)as usize)*SLOT}
fn marker(seq:u64,dc:u32)->Block{let mut b=frame(M_MARK);put64(&mut b,16,seq);put32(&mut b,24,dc);seal(b)}
fn parse_marker(b:&Block)->Res<Option<(u64,u32)>>{if !sealed(b){return Ok(None);}exact_frame(b,M_MARK)?;let s=g64(b,16);let c=g32(b,24);if s==0||marker(s,c)!=*b{return Err("marker encoding");}Ok(Some((s,c)))}
#[derive(Clone)]struct Entry{d:Desc,before:[Block;2],after:[Block;2]}
struct Verified{entries:Vec<Entry>,end:Meta}
fn verify_pending(disk:&Disk,h:Head)->Res<Verified>{
 let mut markers=BTreeMap::new();for i in 0..RING{let at=WAL+i*SLOT;if let Some((seq,c))=parse_marker(&disk.stable[at+5])?{if seq<=h.retired{continue;}if seq>h.retired.checked_add(RING as u64).ok_or("seq overflow")?||wal(seq)!=at||markers.insert(seq,c).is_some(){return Err("marker slot/window");}}}
 let mut entries=Vec::new();let mut olds:[Option<Block>;NP]=[None;NP];let mut pools=BTreeSet::new();
 for (i,(seq,dc))in markers.into_iter().enumerate(){if seq!=h.retired.checked_add(i as u64+1).ok_or("seq overflow")?{return Err("marker gap");}let at=wal(seq);let b=&disk.stable[at];if !sealed(b)||g32(b,CRC)!=dc{return Err("descriptor digest");}let d=parse_desc(b)?;if d.seq!=seq||!pools.insert(d.p){return Err("seq/pool reused");}let touched=Meta::touched(d.t,d.p)?;if d.pc!=touched.len()||d.pages[..d.pc]!=touched{return Err("page plan");}let mut e=Entry{d,before:[[0;B];2],after:[[0;B];2]};for j in 0..d.pc{e.before[j]=disk.stable[at+1+j*2];e.after[j]=disk.stable[at+2+j*2];if !sealed(&e.before[j])||!sealed(&e.after[j])||g32(&e.before[j],CRC)!=d.old[j]||g32(&e.after[j],CRC)!=d.new[j]{return Err("metadata image digest");}let k=d.pages[j];if olds[k].is_none(){olds[k]=Some(e.before[j]);}}
 for (&p,&c) in d.phys.iter().zip(d.data.iter()){if p as usize>=PHYS||crc(&disk.stable[p as usize])!=c{return Err("shadow version lost");}}entries.push(e);}
 let pages=std::array::from_fn(|i|olds[i].unwrap_or(disk.stable[META+i]));let mut m=Meta::from_pages(&pages)?;
 for e in &entries{let d=e.d;let (n,shadow)=m.exchange(d.t,d.start,d.p)?;if shadow!=d.phys{return Err("shadow identity");}for j in 0..d.pc{let page=d.pages[j];if e.before[j]!=m.page(page)||e.after[j]!=n.page(page){return Err("not exact ownership exchange");}}m=n;}
 Ok(Verified{entries,end:m})
}
fn home_prefix(io:&mut Io,h:&mut Head,entries:&[Entry])->Res<()>{if entries.is_empty(){return Ok(());}let mut final_pages:[Option<Block>;NP]=[None;NP];for e in entries{for j in 0..e.d.pc{final_pages[e.d.pages[j]]=Some(e.after[j]);}}for (i,b) in final_pages.into_iter().enumerate(){if let Some(b)=b{io.write(META+i,b,"home-page");}}io.flush("metadata-home-durable");io.publish(h,Phase::Active,entries.last().unwrap().d.seq)}
struct Runtime{h:Head,live:Meta,pending:Vec<u64>}
impl Runtime{
 fn enter(io:&mut Io)->Res<Self>{let mut h=io.disk.head()?;if h.phase!=Phase::Clean||!io.disk.raw_clean(){return Err("exclusive native-clean enter required");}let v=verify_pending(&io.disk,h)?;if !v.entries.is_empty(){return Err("pending clean head");}let r=h.retired;io.publish(&mut h,Phase::Entering,r)?;io.dirty_pages(true);let r=h.retired;io.publish(&mut h,Phase::Active,r)?;Ok(Self{h,live:v.end,pending:vec![]})}
 fn append(&mut self,io:&mut Io,t:usize,start:usize,p:usize)->Res<()> {if self.h.phase!=Phase::Active||!io.disk.dirty()||self.pending.len()>=RING{return Err("inactive/full");}let prior=verify_pending(&io.disk,self.h)?;if prior.end!=self.live||prior.entries.iter().any(|e|e.d.p==p){return Err("pool pinned / live proof");}let (new,shadow)=self.live.exchange(t,start,p)?;let seq=self.h.retired.checked_add(self.pending.len()as u64+1).ok_or("seq overflow")?;let pages=Meta::touched(t,p)?;let at=wal(seq);let mut d=Desc{seq,t,p,start,pc:pages.len(),pages:[0;2],old:[0;2],new:[0;2],phys:shadow,data:[0;2]};
 for i in 0..2{let b=data(seq,i);d.data[i]=crc(&b);io.write(shadow[i]as usize,b,"shadow-data");}
 for (j,&id) in pages.iter().enumerate(){d.pages[j]=id;let old=self.live.page(id);let newp=new.page(id);d.old[j]=g32(&old,CRC);d.new[j]=g32(&newp,CRC);io.write(at+1+2*j,old,"old-meta-log");io.write(at+2+2*j,newp,"new-meta-log");}
 let db=desc_block(d);io.write(at,db,"desc");io.flush("payload-durable");io.write(at+5,marker(seq,g32(&db,CRC)),"marker");io.flush("marker-durable");self.live=new;self.pending.push(seq);io.ack(seq);Ok(())}
 fn checkpoint(&mut self,io:&mut Io,n:usize)->Res<()>{let verified=verify_pending(&io.disk,self.h)?;if verified.end!=self.live||verified.entries.iter().map(|e|e.d.seq).collect::<Vec<_>>()!=self.pending||n==0||n>self.pending.len(){return Err("checkpoint proof");}home_prefix(io,&mut self.h,&verified.entries[..n])?;self.pending.drain(..n);Ok(())}
 fn leave(mut self,io:&mut Io)->Res<()> {if !self.pending.is_empty(){let n=self.pending.len();self.checkpoint(io,n)?;}if io.disk.raw_meta()?!=self.live||!io.disk.dirty(){return Err("unclean handoff");}let r=self.h.retired;io.publish(&mut self.h,Phase::Leaving,r)?;io.dirty_pages(false);io.publish(&mut self.h,Phase::Clean,r)}
}
fn recover_clean(io:&mut Io)->Res<u64>{let mut h=io.disk.head()?;match h.phase{Phase::Clean=>{let v=verify_pending(&io.disk,h)?;if !v.entries.is_empty()||!io.disk.raw_clean(){return Err("bad clean state");}return Ok(h.retired)},Phase::Entering=>{if !verify_pending(&io.disk,h)?.entries.is_empty()||io.disk.raw_meta()?.witness()!=h.witness{return Err("enter metadata witness");}io.dirty_pages(true);let r=h.retired;io.publish(&mut h,Phase::Active,r)?;},Phase::Leaving=>{if !verify_pending(&io.disk,h)?.entries.is_empty()||io.disk.raw_meta()?.witness()!=h.witness{return Err("leave metadata witness");}io.disk.raw_meta()?.valid()?;io.dirty_pages(false);let r=h.retired;io.publish(&mut h,Phase::Clean,r)?;return Ok(r)},Phase::Active=>{}}
 if !io.disk.dirty(){return Err("active without durable dirty guard");}let v=verify_pending(&io.disk,h)?;home_prefix(io,&mut h,&v.entries)?;if io.disk.raw_meta()?!=v.end{return Err("home mismatch");}let r=h.retired;io.publish(&mut h,Phase::Leaving,r)?;io.dirty_pages(false);io.publish(&mut h,Phase::Clean,r)?;Ok(r)}
const OPS:[(usize,usize,usize);5]=[(0,0,1),(0,0,3),(2,2,4),(0,2,1),(2,2,3)];
fn oracle(n:u64)->Vec<Block>{let seed=Disk::seed();let m=Meta::seed();let mut v=seed.visible(&m);for (i,&(t,start,_))in OPS[..n as usize].iter().enumerate(){let ti=T.iter().position(|&x|x==t).unwrap();for j in 0..2{v[ti*4+start+j]=data((i+1)as u64,j);}}v}
fn scenario(capture:bool)->Io{let mut io=Io::new(Disk::seed(),0,capture);let mut r=Runtime::enter(&mut io).unwrap();for &(t,start,p)in &OPS[..3]{r.append(&mut io,t,start,p).unwrap();}r.checkpoint(&mut io,1).unwrap();let(t,start,p)=OPS[3];r.append(&mut io,t,start,p).unwrap();r.checkpoint(&mut io,2).unwrap();let(t,start,p)=OPS[4];r.append(&mut io,t,start,p).unwrap();r.leave(&mut io).unwrap();io}
#[test]
fn exact_permutation_shared_page_reuse_and_native_handoff(){let io=scenario(false);assert_eq!(io.disk.head().unwrap().retired,5);assert!(io.disk.raw_clean());assert_eq!(io.disk.visible(&io.disk.raw_meta().unwrap()),oracle(5));}
#[test]
fn every_enter_append_checkpoint_leave_cut(){let io=scenario(true);let mut cuts=0usize;let mut raw_clean=0;let mut raw_bad_dirty=0;for s in &io.trace{s.disk.crashes(|d|{cuts+=1;if d.raw_clean(){raw_clean+=1;let m=d.raw_meta().expect("native clean cannot have crosslink/torn metadata");let v=d.visible(&m);assert!((s.acked..=(s.acked+1).min(5)).any(|n|oracle(n)==v),"raw clean {} ACK{}",s.label,s.acked);}else if d.raw_meta().is_err(){raw_bad_dirty+=1;}let mut rec=Io::new(d,s.acked,false);let n=recover_clean(&mut rec).unwrap_or_else(|e|panic!("{} ACK{}: {e}",s.label,s.acked));assert!(n>=s.acked&&n<=(s.acked+1).min(5));assert!(rec.disk.raw_clean());assert_eq!(rec.disk.visible(&rec.disk.raw_meta().unwrap()),oracle(n));});}assert!(raw_bad_dirty>0&&raw_clean>0);println!("{cuts} persistence cuts; {raw_clean} native-clean raw states; {raw_bad_dirty} dirty/torn or crosslinked raw states correctly recovered");}
#[test]
fn interrupted_recovery_from_crosslinked_or_torn_page(){let io=scenario(true);let mut tested=0;let mut selected=None;for s in &io.trace{if s.label!="home-page"||s.acked!=3{continue;}s.disk.crashes(|d|{if selected.is_none()&&d.raw_meta().is_err()&&d.dirty(){selected=Some(d);}});if selected.is_some(){break;}}let mut rec=Io::new(selected.expect("actual modeled raw crosslink/torn page"),3,true);assert_eq!(recover_clean(&mut rec).unwrap(),3);for s in &rec.trace{s.disk.crashes(|d|{tested+=1;let mut r=Io::new(d,3,false);assert_eq!(recover_clean(&mut r).unwrap(),3);assert!(r.disk.raw_clean());assert_eq!(r.disk.visible(&r.disk.raw_meta().unwrap()),oracle(3));});}println!("{tested} recovery recuts");}
#[test]
fn pinned_pool_reuse_refused_before_any_io(){let mut io=Io::new(Disk::seed(),0,true);let mut r=Runtime::enter(&mut io).unwrap();r.append(&mut io,0,0,1).unwrap();let prior=io.trace.len();assert_eq!(r.append(&mut io,0,2,1),Err("pool pinned / live proof"));assert_eq!(io.trace.len(),prior);r.checkpoint(&mut io,1).unwrap();r.append(&mut io,0,2,1).unwrap();r.leave(&mut io).unwrap();assert!(io.disk.raw_clean());io.disk.raw_meta().unwrap().valid().unwrap();}
#[test]
fn recuts_from_valid_crc_crosslink_across_distinct_metadata_pages(){
 let io=scenario(true);let mut selected=None;
 for s in &io.trace{if s.label!="home-page"||s.acked!=4{continue;}
  s.disk.crashes(|d|{if selected.is_none()&&d.dirty()&&(0..NP).all(|i|sealed(&d.stable[META+i]))&&d.raw_meta()==Err("crosslink"){selected=Some(d);}});
  if selected.is_some(){break;}
 }
 let mut rec=Io::new(selected.expect("actual modeled CRC-valid crosslink between separately written pages"),4,true);
 assert_eq!(recover_clean(&mut rec).unwrap(),4);let mut cuts=0;
 for snap in &rec.trace{snap.disk.crashes(|d|{cuts+=1;let mut r=Io::new(d,4,false);assert_eq!(recover_clean(&mut r).unwrap(),4);assert!(r.disk.raw_clean());assert_eq!(r.disk.visible(&r.disk.raw_meta().unwrap()),oracle(4));});}
 println!("{cuts} repeat recovery cuts from CRC-valid crosslink (not merely checksum tear)");
}

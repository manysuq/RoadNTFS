// SPDX-License-Identifier: GPL-2.0-only
// Relative coordinates only; the independently verified native basis owns LCNs.
// RWM1 retains the original prefix exchange, 32 runs per owner. RWM2 uses
// the same 496-byte map body with a checked finite larger run budget.
pub const LEGACY_RUNS: usize = 32;
pub const WIDE_RUNS: usize = 96;
pub const TOTAL_RUNS: usize = (496-12)/4;
pub const WIRE: usize = 512;
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub enum Error { Geometry, Invalid, Capacity }
type Res<T> = Result<T, Error>;
#[derive(Clone, Copy, PartialEq, Eq, Debug)]
pub struct Geometry { n: u16, k: u16 }
impl Geometry {
    pub fn new(target: usize, reserve: usize) -> Res<Self> {
        if reserve == 0 || reserve > 2048 || target < reserve || target > u16::MAX as usize-reserve { return Err(Error::Geometry); }
        Ok(Self{n:target as u16,k:reserve as u16})
    }
    pub fn sizes(self) -> [usize;2] { [self.n as usize,self.k as usize] }
}
#[derive(Clone,Copy,PartialEq,Eq,Default,Debug)]
struct Span { first: u16, n: u16 }
#[derive(Clone,Copy,PartialEq,Eq,Debug)]
pub struct Window { g: Geometry, runs: [[Span;WIDE_RUNS];2], count:[u8;2], wide:bool }
impl Window {
    fn blank(g: Geometry, wide:bool) -> Self { Self{g,runs:[[Span::default();WIDE_RUNS];2],count:[0;2],wide} }
    fn reset(&mut self,g:Geometry,wide:bool){self.g=g;self.wide=wide;self.count=[0;2];self.runs[0].fill(Span::default());self.runs[1].fill(Span::default());}
    pub fn initial(g:Geometry)->Self {
        let mut m=Self::blank(g,false);m.runs[0][0]=Span{first:0,n:g.n};m.runs[1][0]=Span{first:g.n,n:g.k};
        m.count=[1,1];m
    }
    fn is_initial(&self)->bool { self.count==[1,1]&&self.runs[0][0]==Span{first:0,n:self.g.n}&&self.runs[1][0]==Span{first:self.g.n,n:self.g.k} }
    pub fn sizes(&self)->[usize;2]{self.g.sizes()}
    pub fn run_count(&self)->usize {usize::from(self.count[0])+usize::from(self.count[1])}
    fn active(&self,o:usize)->&[Span]{&self.runs[o][..self.count[o] as usize]}
    fn push(&mut self,o:usize,first:usize,n:usize)->Res<()> {
        let [a,b]=self.sizes();let end=first.checked_add(n).ok_or(Error::Invalid)?;
        if o>1||n==0||end>a+b||(first<a&&end>a){return Err(Error::Invalid);}
        let j=self.count[o] as usize;
        if j!=0 {
            let last=&mut self.runs[o][j-1];let p=usize::from(last.first);
            if p+usize::from(last.n)==first && (p<a)==(first<a) {last.n=u16::try_from(end-p).map_err(|_|Error::Invalid)?;return Ok(());}
        }
        if j==(if self.wide{WIDE_RUNS}else{LEGACY_RUNS}) || self.run_count()==TOTAL_RUNS{return Err(Error::Capacity);}
        self.runs[o][j]=Span{first:first as u16,n:n as u16};self.count[o]+=1;Ok(())
    }
    fn at(&self,o:usize,v:usize)->Res<(usize,usize)>{
        if o>1||v>=self.sizes()[o]{return Err(Error::Invalid);}
        let mut pos=0;for span in self.active(o) {
            let end=pos+usize::from(span.n);
            if v<end{return Ok((usize::from(span.first)+v-pos,end-v));}pos=end;
        }
        Err(Error::Invalid)
    }
    pub fn locate(&self,o:usize,code:usize)->Option<usize>{
        if o>1{return None;}
        let mut v=0;
        for s in self.active(o){let p=usize::from(s.first);let n=usize::from(s.n);
            if code>=p&&code-p<n{return Some(v+code-p);}
            v+=n;
        }
        None
    }
    pub fn origin_piece(&self,o:usize,v:usize)->Res<(usize,usize,usize)>{
        let (p,n)=self.at(o,v)?;let target=usize::from(self.g.n);
        Ok(if p<target{(0,p,n)}else{(1,p-target,n)})
    }
    fn slice_to(&self,dst:&mut Self,to:usize,from:usize,mut v:usize,n:usize)->Res<()>{
        let end=v.checked_add(n).ok_or(Error::Invalid)?;
        if from>1||end>self.sizes()[from]{return Err(Error::Invalid);}
        while v<end{let (p,tail)=self.at(from,v)?;let take=tail.min(end-v);dst.push(to,p,take)?;v+=take;}
        Ok(())
    }
    /// A target interval trades exactly its complete old coordinates with a
    /// disjoint peer interval. If partial EOF is present, its two terminal
    /// physical blocks are always paired and never made fully visible.
    pub fn exchange_at(&self,start:usize,n:usize,q:usize,partial:bool,wide:bool)->Res<Self>{
        let mut r=Self::blank(self.g,wide);self.exchange_into(start,n,q,partial,wide,&mut r)?;Ok(r)
    }
    pub fn exchange_into(&self,start:usize,n:usize,q:usize,partial:bool,wide:bool,r:&mut Self)->Res<()>{
        let [a,b]=self.sizes();let usable=b.checked_sub(usize::from(partial)).ok_or(Error::Invalid)?;
        if partial{self.tail_pair()?;}
        if n==0||n>usable||start>=a||n>a-start||(!wide&&(q!=0||self.wide)){return Err(Error::Invalid);}
        let terminal=partial&&start+n==a;let full=n-usize::from(terminal);
        if q>usable||full>usable-q||(full==0&&q!=0){return Err(Error::Invalid);}
        r.reset(self.g,wide);
        self.slice_to(r,0,0,0,start)?;
        self.slice_to(r,0,1,q,full)?;
        if terminal{self.slice_to(r,0,1,b-1,1)?;}
        self.slice_to(r,0,0,start+n,a-start-n)?;
        self.slice_to(r,1,1,0,q)?;
        self.slice_to(r,1,0,start,full)?;
        if terminal{
            self.slice_to(r,1,1,q+full,b-1-q-full)?;
            self.slice_to(r,1,0,a-1,1)?;
        }else{self.slice_to(r,1,1,q+full,b-q-full)?;}
        if partial{r.tail_pair()?;}
        // Slicing a checked bijection into disjoint intervals and exchanging
        // equal lengths preserves its complete union and ownership exactly.
        if r.is_initial(){r.wide=false;}
        Ok(())
    }
    pub fn exchange(&self,start:usize,n:usize)->Res<Self>{self.exchange_at(start,n,0,false,false)}
    pub fn exchange_matched_tail(&self,start:usize,n:usize)->Res<Self>{self.exchange_at(start,n,0,true,false)}
    pub fn tail_pair(&self)->Res<()>{
        let [a,b]=self.sizes();let t=self.at(0,a-1)?.0;let q=self.at(1,b-1)?.0;
        if !((t==a-1 && q==a+b-1)||(q==a-1 && t==a+b-1)){return Err(Error::Invalid);}Ok(())
    }
    pub fn relation(&self,new:&Self)->Res<()>{self.relation_with_tail(new,false)}
    pub fn relation_with_tail(&self,new:&Self,partial:bool)->Res<()>{
        let mut expected=Self::blank(self.g,false);self.relation_into(new,partial,&mut expected)
    }
    pub fn relation_into(&self,new:&Self,partial:bool,expected:&mut Self)->Res<()>{
        if self.g!=new.g || self.wide&&!new.wide&&!new.is_initial(){return Err(Error::Invalid);}
        let [a,b]=self.sizes();let(mut v,mut start,mut end)=(0,None,0);
        while v<a{
            let(p,x)=self.at(0,v)?;let(q,y)=new.at(0,v)?;let n=x.min(y);
            if p!=q{if start.is_some() && end!=v{return Err(Error::Invalid);}start.get_or_insert(v);end=v+n;}v+=n;
        }
        let s=start.ok_or(Error::Invalid)?;let len=end-s;
        if len>b{return Err(Error::Invalid);}
        let wide=new.wide||self.wide;
        let full=len-usize::from(partial&&end==a);
        // Infer the unique former reserve VCN from the new first coordinate.
        // No independently supplied physical pointer or reserve-offset claim.
        let q=if wide&&full!=0{self.locate(1,new.at(0,s)?.0).ok_or(Error::Invalid)?}else{0};
        self.exchange_into(s,len,q,partial,wide,expected)?;
        if *expected!=*new{return Err(Error::Invalid);}Ok(())
    }
    pub fn encode(&self)->[u8;WIRE]{let mut x=[0;WIRE];self.encode_into(&mut x);x}
    pub fn encode_into(&self,x:&mut[u8;WIRE]){
        x.fill(0);if self.is_initial(){return;}
        x[..4].copy_from_slice(if self.wide{b"RWM2"}else{b"RWM1"});
        x[4..6].copy_from_slice(&self.g.n.to_le_bytes());x[6..8].copy_from_slice(&self.g.k.to_le_bytes());
        x[8..10].copy_from_slice(&self.count);let mut p=12;
        for o in 0..2{for s in self.active(o){x[p..p+2].copy_from_slice(&s.first.to_le_bytes());x[p+2..p+4].copy_from_slice(&s.n.to_le_bytes());p+=4;}}
    }
    pub fn decode(g:Geometry,x:&[u8;WIRE])->Res<Self>{let mut r=Self::blank(g,false);Self::decode_into(g,x,&mut r)?;Ok(r)}
    pub fn decode_into(g:Geometry,x:&[u8;WIRE],r:&mut Self)->Res<()>{
        if x[..496].iter().all(|b|*b==0){r.reset(g,false);r.runs[0][0]=Span{first:0,n:g.n};r.runs[1][0]=Span{first:g.n,n:g.k};r.count=[1,1];return Ok(());}
        let get=|p:usize|u16::from_le_bytes([x[p],x[p+1]]);
        let wide=match &x[..4]{b"RWM1"=>false,b"RWM2"=>true,_=>return Err(Error::Invalid)};
        let max=if wide{WIDE_RUNS}else{LEGACY_RUNS};
        if get(4)!=g.n||get(6)!=g.k||get(10)!=0||usize::from(x[8])+usize::from(x[9])>TOTAL_RUNS{return Err(Error::Invalid);}
        r.reset(g,wide);let mut p=12;
        for (o,&pages) in g.sizes().iter().enumerate(){
            let count=usize::from(x[8+o]);if !(1..=max).contains(&count){return Err(Error::Invalid);}
            let mut end=0;
            for _ in 0..count{let(a,n)=(usize::from(get(p)),usize::from(get(p+2)));p+=4;
                for o2 in 0..=o{for s in r.active(o2){let lo=usize::from(s.first);
                    if a<lo+usize::from(s.n)&&lo<a+n{return Err(Error::Invalid);}}}
                r.push(o,a,n)?;end+=n;
            }
            if r.count[o] as usize!=count||end!=pages{return Err(Error::Invalid);}
        }
        if x[p..496].iter().any(|b|*b!=0)||r.is_initial(){return Err(Error::Invalid);}
        Ok(())
    }
}

#[cfg(test)]
mod tests{
 use super::*;
 fn coords(w:&Window,o:usize)->Vec<usize>{(0..w.sizes()[o]).map(|v|w.at(o,v).unwrap().0).collect()}
 #[test]fn arbitrary_intervals_and_tail(){
  for partial in [false,true]{let g=Geometry::new(37,13).unwrap();let mut w=Window::initial(g);
   for e in 0..500{let start=(e*17)%37;let n=(1+(e*7)%7).min(37-start);let full=n-usize::from(partial&&start+n==37);let q=if full==0{0}else{(e*3)%(13-usize::from(partial)-full+1)};
    let mut t=coords(&w,0);let mut r=coords(&w,1);for j in 0..full{core::mem::swap(&mut t[start+j],&mut r[q+j]);}
    if n!=full{core::mem::swap(&mut t[36],&mut r[12]);}
    let next=w.exchange_at(start,n,q,partial,true).unwrap();assert_eq!(coords(&next,0),t);assert_eq!(coords(&next,1),r);
    assert_eq!(Window::decode(g,&next.encode()).unwrap(),next);assert!(w.relation_with_tail(&next,partial).is_ok());w=next;
   }
  }
 }
 #[test]fn wider_bound_and_legacy_refusal(){let g=Geometry::new(4096,83).unwrap();let mut old=Window::initial(g);let mut wide=old;
  for j in 0..40{let v=32+j*13;wide=wide.exchange_at(v,4,0,false,true).unwrap();if let Ok(x)=old.exchange(v,4){old=x;}}
  assert!(wide.count[0]>LEGACY_RUNS as u8);assert_eq!(&wide.encode()[..4],b"RWM2");assert_eq!(Window::decode(g,&wide.encode()).unwrap(),wide);
  let mut fake=wide.encode();fake[..4].copy_from_slice(b"RWM1");assert!(Window::decode(g,&fake).is_err());
  fake=wide.encode();fake[8]=96;fake[9]=96;assert!(Window::decode(g,&fake).is_err());
 }
 #[test]fn exact_relation_not_just_changed_target(){let g=Geometry::new(64,16).unwrap();let a=Window::initial(g);let b=a.exchange_at(8,4,5,false,true).unwrap();assert!(a.relation(&b).is_ok());
  let c=b.exchange_at(33,2,1,false,true).unwrap();assert!(a.relation(&c).is_err());
  let d=b.exchange_at(8,4,5,false,true).unwrap();assert_eq!(d,a);assert!(b.relation(&d).is_ok());
  assert!(a.exchange_at(8,4,5,false,false).is_err());assert!(a.exchange_at(8,4,13,true,true).is_err());
 }
}

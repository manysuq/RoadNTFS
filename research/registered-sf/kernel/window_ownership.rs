// SPDX-License-Identifier: GPL-2.0-only
// Relative ownership only. An independently checked per-mount native basis
// supplies the real LCNs. No submitted physical block address belongs here.
pub const MAX_RUNS: usize = 32;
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
pub struct Window { g: Geometry, runs: [[Span;MAX_RUNS];2], count:[u8;2] }
impl Window {
    fn blank(g: Geometry) -> Self { Self{g,runs:[[Span::default();MAX_RUNS];2],count:[0;2]} }
    pub fn initial(g:Geometry)->Self {
        let mut m=Self::blank(g);m.runs[0][0]=Span{first:0,n:g.n};m.runs[1][0]=Span{first:g.n,n:g.k};
        m.count=[1,1];m
    }
    pub fn sizes(&self)->[usize;2]{self.g.sizes()}
    fn active(&self,o:usize)->&[Span]{&self.runs[o][..self.count[o] as usize]}
    fn push(&mut self,o:usize,first:usize,n:usize)->Res<()> {
        let [a,b]=self.sizes();let end=first.checked_add(n).ok_or(Error::Invalid)?;
        if o>1||n==0||end>a+b||(first<a&&end>a){return Err(Error::Invalid);}
        let j=self.count[o] as usize;
        if j!=0 {
            let last=&mut self.runs[o][j-1];let p=usize::from(last.first);
            if p+usize::from(last.n)==first && (p<a)==(first<a) {last.n=u16::try_from(end-p).map_err(|_|Error::Invalid)?;return Ok(());}
        }
        if j==MAX_RUNS{return Err(Error::Capacity);}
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
    pub fn exchange(&self,start:usize,n:usize)->Res<Self>{
        let [a,b]=self.sizes();
        if n==0||n>b||start>=a||n>a-start{return Err(Error::Invalid);}
        let mut r=Self::blank(self.g);
        self.slice_to(&mut r,0,0,0,start)?;self.slice_to(&mut r,0,1,0,n)?;
        self.slice_to(&mut r,0,0,start+n,a-start-n)?;
        self.slice_to(&mut r,1,0,start,n)?;self.slice_to(&mut r,1,1,n,b-n)?;
        // Slicing a validated bijection into a mutually disjoint partition
        // and exchanging equal intervals preserves all original coordinates.
        Ok(r)
    }
    /// On two streams with the same partial-EOF length, the two terminal
    /// logical pages may only own each other's terminal original cluster.
    /// Full-size VCNs shall never acquire either partly visible allocation.
    pub fn tail_pair(&self)->Res<()>{
        let [a,b]=self.sizes();let t=self.at(0,a-1)?.0;let q=self.at(1,b-1)?.0;
        if !((t==a-1 && q==a+b-1)||(q==a-1 && t==a+b-1)){return Err(Error::Invalid);}Ok(())
    }
    pub fn exchange_matched_tail(&self,start:usize,n:usize)->Res<Self>{
        let [a,b]=self.sizes();self.tail_pair()?;
        if b<2||n==0||n>b-1||start>=a||n>a-start{return Err(Error::Invalid);}
        if start+n<a{return self.exchange(start,n);}
        let mut r=Self::blank(self.g);let full=n-1;
        self.slice_to(&mut r,0,0,0,start)?;
        self.slice_to(&mut r,0,1,0,full)?;
        self.slice_to(&mut r,0,1,b-1,1)?;
        self.slice_to(&mut r,1,0,start,full)?;
        self.slice_to(&mut r,1,1,full,b-1-full)?;
        self.slice_to(&mut r,1,0,a-1,1)?;
        r.tail_pair()?;Ok(r)
    }
    pub fn relation(&self,new:&Self)->Res<()>{self.relation_with_tail(new,false)}
    pub fn relation_with_tail(&self,new:&Self,partial:bool)->Res<()>{
        if self.g!=new.g{return Err(Error::Geometry);}
        let [a,b]=self.sizes();let(mut v,mut start,mut end)=(0,None,0);
        while v<a{
            let(p,x)=self.at(0,v)?;let(q,y)=new.at(0,v)?;let n=x.min(y);
            if p!=q{if start.is_some() && end!=v{return Err(Error::Invalid);}start.get_or_insert(v);end=v+n;}v+=n;
        }
        let s=start.ok_or(Error::Invalid)?;if end-s>b{return Err(Error::Invalid);}
        let expected=if partial{self.exchange_matched_tail(s,end-s)?}else{self.exchange(s,end-s)?};
        if expected!=*new{return Err(Error::Invalid);}Ok(())
    }
    pub fn encode(&self)->[u8;WIRE]{
        if self==&Self::initial(self.g){return [0;WIRE];}
        let mut x=[0;WIRE];x[..4].copy_from_slice(b"RWM1");
        x[4..6].copy_from_slice(&self.g.n.to_le_bytes());x[6..8].copy_from_slice(&self.g.k.to_le_bytes());
        x[8..10].copy_from_slice(&self.count);let mut p=12;
        for o in 0..2{for s in self.active(o){x[p..p+2].copy_from_slice(&s.first.to_le_bytes());x[p+2..p+4].copy_from_slice(&s.n.to_le_bytes());p+=4;}}
        x
    }
    pub fn decode(g:Geometry,x:&[u8;WIRE])->Res<Self>{
        if x[..496].iter().all(|b|*b==0){return Ok(Self::initial(g));}
        let get=|p:usize|u16::from_le_bytes([x[p],x[p+1]]);
        if &x[..4]!=b"RWM1"||get(4)!=g.n||get(6)!=g.k||get(10)!=0{return Err(Error::Invalid);}
        let mut r=Self::blank(g);let mut p=12;
        for (o,&pages) in g.sizes().iter().enumerate(){
            let count=usize::from(x[8+o]);if !(1..=MAX_RUNS).contains(&count){return Err(Error::Invalid);}
            let mut end=0;
            for _ in 0..count{let(a,n)=(usize::from(get(p)),usize::from(get(p+2)));p+=4;
                for o2 in 0..=o{for s in r.active(o2){let lo=usize::from(s.first);
                    if a<lo+usize::from(s.n)&&lo<a+n{return Err(Error::Invalid);}}}
                r.push(o,a,n)?;end+=n;}
            if r.count[o] as usize!=count||end!=pages{return Err(Error::Invalid);}
        }
        if x[p..496].iter().any(|b|*b!=0)||r==Self::initial(g){return Err(Error::Invalid);}
        Ok(r)
    }
}

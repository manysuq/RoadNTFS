#[path="window_ownership.rs"] mod window;
/// Geometry-free relative selector. Native origins provide physical placement.
pub struct WindowMap(window::Map);
impl WindowMap {
    pub fn parse(b:&[u8;512])->Result<Self,Error>{window::Map::parse(b).map(Self).map_err(werr)}
    pub fn origin_piece(&self,o:usize,v:usize)->Result<(usize,usize,usize),Error>{
        let(p,n)=self.0.view(o,v).map_err(werr)?;let p=usize::from(p);
        if p<N{Ok((0,p,n))}else if p<N+K{Ok((1,p-N,n))}else{Err(Error::Invalid)}
    }
    pub fn relation(&self,new:&Self)->Result<(),Error>{self.0.exact_successor(&new.0).map_err(werr)}
    pub fn proposed(&self,v:usize,n:usize)->Result<[u8;512],Error>{self.0.exchange(v,n).map(|p|p.wire()).map_err(werr)}
}
fn werr(e:window::Error)->Error {match e{window::Error::Capacity=>Error::Capacity,window::Error::Invalid=>Error::Invalid}}

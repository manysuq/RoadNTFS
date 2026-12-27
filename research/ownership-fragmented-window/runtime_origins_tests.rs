#[cfg(test)]
mod tests {
    use super::*;
    fn s(vcn: usize,lcn:u64,pages:usize)->Span{Span{vcn,lcn,pages}}
    #[test]
    fn relative_windows_and_real_fragment_boundaries_are_independent() {
        for (n,k,at) in [(31,3,14),(1537,47,303),(4099,83,583)] {
            let t=[s(0,8000,at+1),s(at+1,20000,n-at-1)];
            let r=[s(0,400,k/2),s(k/2,36000,k-k/2)];
            let b=Basis::new(50000,[n,k],[&t,&r]).unwrap();
            let x=Map::parse(&[0;512],[n,k]).unwrap();
            let updated=x.proposed(at,k).unwrap();let m=Map::parse(&updated,[n,k]).unwrap();
            x.relation(&m).unwrap();
            for(o,lim)in [(0,n),(1,k)]{
                let mut v=0;
                b.visit(&m,o,|span|{
                    assert_eq!(span.vcn,v);
                    for i in v..v+span.pages {
                        let(src,q)=if o==1{(0,at+i)}else if i>=at&&i<at+k{(1,i-at)}else{(0,i)};
                        let physical=if src==0{
                            if q<at+1{8000+q}else{20000+q-at-1}
                        }else if q<k/2{400+q}else{36000+q-k/2};
                        assert_eq!(span.lcn+(i-v) as u64,physical as u64);
                    }
                    b.verify(&m,o,v,span.lcn,span.pages)?;v+=span.pages;Ok(())
                }).unwrap();
                assert_eq!(v,lim);let mut wire=[0;512];let(nbytes,nruns)=b.encode(&m,o,&mut wire,32).unwrap();
                assert!(nruns>=2);assert_eq!(wire[nbytes-1],0);
            }
        }
    }
}

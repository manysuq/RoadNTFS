    // Append an entire *validated* logical interval from one old owner,
    // preserving natural physical runs. No scratch proportional to bytes/pages.
    fn append_slice(&self,out:&mut Self,to:usize,old:usize,at:usize,n:usize)->R<()> {
        if at>L[old] || n>L[old]-at{return Err(Error::Invalid);}
        let mut v=at;let end=at+n;
        while v<end {let(p,tail)=self.view(old,v)?;let take=tail.min(end-v);
            out.add(to,p,u16::try_from(take).map_err(|_|Error::Invalid)?)?;v+=take;}
        Ok(())
    }
    // A trade of a target interval for an equally sized current prefix of the
    // reserve. A reserve location can move to an old target home. It is not
    // equivalent to indexing the original physical R[] by vcn modulo capacity.
    pub fn exchange(&self,v:usize,n:usize)->R<Self>{
        if n==0 || n>K || v>N || n>N-v{return Err(Error::Invalid);}
        let mut m=Self::blank();
        self.append_slice(&mut m,0,0,0,v)?;
        self.append_slice(&mut m,0,1,0,n)?;
        self.append_slice(&mut m,0,0,v+n,N-v-n)?;
        self.append_slice(&mut m,1,0,v,n)?;
        self.append_slice(&mut m,1,1,n,K-n)?;
        m.check()?;Ok(m)
    }
    pub fn exact_successor(&self,new:&Self)->R<()>{
        // Complete affine comparison, including the absence of a *second*
        // changed window. The separate reserve and complete map must then
        // equal the recomputed deterministic old-to-new exchange exactly.
        let (mut v,mut start,mut end)=(0,None,0);
        while v<N {let(a,x)=self.view(0,v)?;let(b,y)=new.view(0,v)?;let n=x.min(y);
            if a!=b {if let Some(_)=start {if v!=end{return Err(Error::Invalid);}}
                else{start=Some(v);}end=v+n;}
            v+=n;
        }
        let first=start.ok_or(Error::Invalid)?;
        if end-first>K || *new!=self.exchange(first,end-first)?{return Err(Error::Invalid);}
        Ok(())
    }

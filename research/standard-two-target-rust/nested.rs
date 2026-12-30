// SPDX-License-Identifier: GPL-2.0-only
// Only the new research V2 grant may call these qualified nested proofs.
// Root-only V1 binding remains unchanged.
pub(crate) fn prove_root_directory(dir:&[u8;GROUP],root:&[u8;GROUP],pages:&[Block<'_>],
    upcase:&[u8],b:Binding,w:&mut Workspace)->Result<()> {
    b.check()?;check_upcase(upcase,upcase)?;
    let at=(b.file as usize%4)*RECORD;
    File::parse_kind_into(&dir[at..at+RECORD],3,&mut w.target_seed)?;
    let d=&w.target_seed;
    require(d.number==b.file&&d.sequence==b.file_seq&&u16le(&d.decoded,18)?==1,Error::Identity)?;
    let mut name=None;
    d.attrs(|_,kind,a|{
        if kind==ATTR_LIST{return Err(Error::Unsupported)}
        if kind==FN {
            require(name.is_none(),Error::Unsupported)?;
            let(off,len)=resident(a,&[])?;
            let x=Name::from_key(View::plain(&a[off..off+len]),0,len)?;
            require(x.namespace!=2&&x.home==b.parent_ref(),Error::Identity)?;
            name=Some(x);
        }Ok(())
    })?;
    let at=(b.parent as usize%4)*RECORD;
    File::parse_kind_into(&root[at..at+RECORD],3,&mut w.parent_seed)?;
    let p=parent(&w.parent_seed,pages,b)?;
    let _=walk(&p,pages,upcase,&name.ok_or(Error::Identity)?,b)?;
    Ok(())
}
pub(crate) fn admit_scoped(seed:Snapshot<'_>,current:Snapshot<'_>,b:Binding,w:&mut Workspace,nested:bool)->Result<Admission>{
    Ok(checked_scoped(seed,current,b,w,nested)?.admission)
}

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Isolated stage of actual #93 native source. No runtime or kernel changes."""
import argparse,hashlib,importlib.util
from pathlib import Path
H=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('old',H.parent/'standard-native-cohort-lease'/'stage.py')
old=importlib.util.module_from_spec(spec);spec.loader.exec_module(old)
PINS={'lib.rs':'9d171acdb353a7d12ea15f3d9d30c249a87076d1bbedca1199d39e430d1e8e3a',
      'parent.rs':'b0345f875cd1a2c6fd138bab35c4847c53d188bb5bdc19f568ae3288209401bc',
      'authority.rs':'43895549cd03e3f86c3c2d658a29762480680121bfc535d9aba091003517b073',
      'capture.rs':'406b379ba20a74a7d510d1ec9bcefbe594961e9b565c57ed32b8be6f2ef700bb'}
def verify_old(out):
    for name,pin in PINS.items():assert hashlib.sha256((out/'direct_native'/name).read_bytes()).hexdigest()==pin,name
def stage(out):
    old.stage(out);verify_old(out)
    p=out/'direct_native'/'parent.rs';s=p.read_text()
    def sub(a,b):
        nonlocal s
        assert s.count(a)==1,(a[:120],s.count(a));s=s.replace(a,b)
    # Keep old root contract and all actual parsing/checking, add a separate
    # explicitly qualified nested-parent scope. Old entry points cannot use
    # a nested locator as the old single-target grant.
    sub('fn checked<\'a>(seed:Snapshot<\'a>,current:Snapshot<\'a>,b:Binding,w:&mut Workspace)->Result<Checked>{\n    b.check()?;check_upcase(seed.upcase,current.upcase)?;',
        '''fn checked<'a>(seed:Snapshot<'a>,current:Snapshot<'a>,b:Binding,w:&mut Workspace)->Result<Checked>{
    checked_scoped(seed,current,b,w,false)
}
fn scoped_binding(b:Binding,nested:bool)->Result<()>{
    if !nested{return b.check();}
    require(b.file>=16&&b.parent>=16&&b.file!=b.parent&&b.file_seq!=0&&
        b.parent_seq!=0&&b.volume_clusters>0,Error::Identity)
}
fn checked_scoped<'a>(seed:Snapshot<'a>,current:Snapshot<'a>,b:Binding,w:&mut Workspace,nested:bool)->Result<Checked>{
    scoped_binding(b,nested)?;check_upcase(seed.upcase,current.upcase)?;''')
    sub('''    out.selected=None;
    check_time(t)?;
    let Checked{target,root_off,walk,..}=checked(seed,current,b,w)?;''',
        '''    next_scoped_in(seed,current,b,t,w,out,false)
}
pub(crate) fn next_scoped_in<'a>(seed:Snapshot<'a>,current:Snapshot<'a>,b:Binding,t:Times,
    w:&mut Workspace,out:&mut CandidateSlots,nested:bool)->Result<()>{
    out.selected=None;
    check_time(t)?;
    let Checked{target,root_off,walk,..}=checked_scoped(seed,current,b,w,nested)?;''')
    sub('    keys:usize,pages:usize,depth:usize,path:[usize;MAX_DEPTH],path_len:usize,\n}',
        '    keys:usize,pages:usize,depth:usize,path:[usize;MAX_DEPTH],path_len:usize,nested:bool,\n}')
    sub('''    let c=checked(seed,current,b,w)?;
    let (node,lcn,dup)=match c.admission.location{''',
        '''    locate_scoped(seed,current,b,w,false)
}
pub(crate) fn locate_scoped<'a>(seed:Snapshot<'a>,current:Snapshot<'a>,b:Binding,w:&mut Workspace,nested:bool)->Result<SelectedLocator>{
    let c=checked_scoped(seed,current,b,w,nested)?;
    let (node,lcn,dup)=match c.admission.location{''')
    sub('keys:c.admission.keys,pages:c.admission.pages,depth:c.admission.depth,path:c.walk.path,path_len:c.walk.path_len})',
        'keys:c.admission.keys,pages:c.admission.pages,depth:c.admission.depth,path:c.walk.path,path_len:c.walk.path_len,nested})')
    sub('''        self.binding==b&&b.check().is_ok()&&self.pages>0&&self.pages<=MAX_NODES&&''',
        '''        !self.nested&&self.is_profile_bound(b)
    }
    fn is_profile_bound(&self,b:Binding)->bool{
        self.binding==b&&scoped_binding(b,self.nested).is_ok()&&self.pages>0&&self.pages<=MAX_NODES&&''')
    sub('require(loc.is_bound_to(loc.binding)&&proof.matches(loc),Error::Identity)?;',
        'require(loc.is_profile_bound(loc.binding)&&proof.matches(loc),Error::Identity)?;')
    sub('require(loc.is_bound_to(loc.binding),Error::Identity)?;',
        'require(loc.is_profile_bound(loc.binding),Error::Identity)?;')
    sub('self.binding==loc.binding&&loc.is_bound_to(self.binding)&&',
        'self.binding==loc.binding&&loc.is_profile_bound(self.binding)&&')
    s+='\n'+(H/'nested.rs').read_text();p.write_text(s)
    p=out/'direct_native'/'authority.rs';p.write_text(p.read_text()+'\n'+(H/'grant.rs').read_text())
    p=out/'direct_native'/'capture.rs';p.write_text(p.read_text()+'\n'+(H/'union.rs').read_text())
    return out
if __name__=='__main__':
    q=argparse.ArgumentParser();q.add_argument('--out',type=Path,required=True);a=q.parse_args();stage(a.out)

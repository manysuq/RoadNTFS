#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate joint-best Standard normal-contract SHADOW; never skip live checks."""
import argparse,hashlib,importlib.util,json,shutil
from pathlib import Path
H=Path(__file__).resolve().parent
P=H.parent/'standard-data-control-transport'
sp=importlib.util.spec_from_file_location('std_control',P/'stage.py')
base=importlib.util.module_from_spec(sp);sp.loader.exec_module(base)

def stage(out):
    original=base.stage(out)
    expected=json.loads((P/'tested-sources.json').read_text())['candidate']
    assert expected==original['candidate'],'joint-best source drift'
    def sub(name,old,new):
        p=out/name;data=p.read_text()
        assert data.count(old)==1,(name,old[:150],data.count(old))
        p.write_text(data.replace(old,new))
    v='vfs.c';s='standard_kernel.h';pool='pool_map.h'
    sub(v,'struct rntfs_sb;\n/* One reusable',
           'struct rntfs_sb;\nstatic void standard_session_latch(struct rntfs_sb *);\n/* One reusable')
    sub(v,'struct rntfs_buffered_batch;\nstruct typed_active;',
           '''struct rntfs_buffered_batch;
static int standard_session_sink_check(struct rntfs_sb *,const struct rntfs_buffered_batch *);
struct typed_active;''')
    sub(v,'    struct standard_work *standard_work;',
           '''    struct standard_work *standard_work;
    struct standard_session_shadow *standard_session_shadow;
    bool standard_normal_shadow_requested;''')
    sub(v,'struct rntfs_context {\n','struct rntfs_context {\n    bool standard_normal_shadow_requested;\n')
    sub(v,'    lockdep_assert_held(&mnt->write_lock);\n    WRITE_ONCE(mnt->write_failed, true);',
           '''    lockdep_assert_held(&mnt->write_lock);
    if(mnt->standard_session_shadow)standard_session_latch(mnt);
    WRITE_ONCE(mnt->write_failed, true);''')
    sub(v,'    kvfree(mnt->standard_work);mnt->standard_work=NULL;',
           '''    if(mnt->standard_session_shadow)standard_session_free(mnt);
    kvfree(mnt->standard_work);mnt->standard_work=NULL;''')
    sub(v,'\tmount->experimental_overwrite = !sb_rdonly(sb);',
           '''\tmount->experimental_overwrite = !sb_rdonly(sb);
    mount->standard_normal_shadow_requested=opt->standard_normal_shadow_requested;''')
    sub(v,'    if(!standard_data_only||!opt->experimental_overwrite||(fc->sb_flags&SB_RDONLY))return -EOPNOTSUPP;',
           '''    if(!standard_data_only||!opt->experimental_overwrite||(fc->sb_flags&SB_RDONLY))return -EOPNOTSUPP;
    if(opt->standard_normal_shadow_requested&&!standard_normal_contract_shadow)return -EOPNOTSUPP;''')
    sub(v,'    mnt = sb->s_fs_info;\n    /* Existing active SB cannot silently bypass/alter new redo mode,',
           '''    mnt = sb->s_fs_info;
    if(mnt->standard_normal_shadow_requested!=opt->standard_normal_shadow_requested){
        dput(fc->root);fc->root=NULL;deactivate_locked_super(sb);return -EBUSY;
    }
    /* Existing active SB cannot silently bypass/alter new redo mode,''')
    sub(v,'''    if(strcmp(p->key,"standard_data_only"))return -ENOPARAM;
    if(p->type!=fs_value_is_flag)return -EINVAL;
    opt->experimental_overwrite=true;
    return 0;''',
           '''    if(!strcmp(p->key,"standard_strict_terminal_session")||
       !strcmp(p->key,"standard_normal_contract_fast"))return -EOPNOTSUPP;
    if(!strcmp(p->key,"standard_normal_contract_shadow_no_raw_writers")){
        if(p->type!=fs_value_is_flag)return -EINVAL;
        opt->standard_normal_shadow_requested=true;return 0;
    }
    if(strcmp(p->key,"standard_data_only"))return -ENOPARAM;
    if(p->type!=fs_value_is_flag)return -EINVAL;
    opt->experimental_overwrite=true;
    return 0;''')
    # Session wrapper uses the prior include's native mapping/protected work.
    sub(s,'#include "control_decision.h"','#include "control_decision.h"\n#include "session_kernel.h"')
    sub(s,'    if(mnt->census_valid!=1)return -EOPNOTSUPP;\n    pr_info("STANDARD_MOUNT',
           '''    if(mnt->census_valid!=1)return -EOPNOTSUPP;
    if(mnt->standard_normal_shadow_requested){rc=standard_session_allocate(sb);if(rc)return rc;}
    pr_info("STANDARD_MOUNT''')
    sub(s,'    struct typed_work *w;size_t i;int rc;u64 previous=0;',
           '    struct typed_work *w;size_t i;int rc,prediction=0;u64 previous=0;')
    sub(s,'''    w=&sw->work;
    rc=standard_home(sb,sw);if(rc)return rc;
    rc=standard_controls(sb,sw,false);if(rc)return rc;
    rc=origin_audit(sb,w);if(rc)return rc;''',
           '''    if(mnt->standard_session_shadow&&mnt->standard_session_shadow->gate.phase!=RNSG_NEW)
        prediction=standard_session_predict(inode,batch);
    w=&sw->work;
    /* The original independent live exact validator still dominates ALL submissions. */
    rc=standard_home(sb,sw);if(rc)return mnt->standard_session_shadow?standard_session_legacy_failure(mnt,prediction,rc):rc;
    rc=standard_controls(sb,sw,false);if(rc)return mnt->standard_session_shadow?standard_session_legacy_failure(mnt,prediction,rc):rc;
    rc=origin_audit(sb,w);if(rc)return mnt->standard_session_shadow?standard_session_legacy_failure(mnt,prediction,rc):rc;''')
    sub(s,'''end>mnt->profile->logical[0]||(i&&off<previous))return -EUCLEAN;''',
           '''end>mnt->profile->logical[0]||(i&&off<previous))return mnt->standard_session_shadow?standard_session_legacy_failure(mnt,prediction,-EUCLEAN):-EUCLEAN;''')
    sub(s,'''if(rc!=1||p!=live||p==U64_MAX||p%B||p>SWAP_VOLUME-B||left<B)return -EUCLEAN;''',
           '''if(rc!=1||p!=live||p==U64_MAX||p%B||p>SWAP_VOLUME-B||left<B)return mnt->standard_session_shadow?standard_session_legacy_failure(mnt,prediction,-EUCLEAN):-EUCLEAN;''')
    sub(s,'''    mnt->standard_admitted=batch;
    rc=wf_data(sb,mnt->range_side,batch);
    mnt->standard_admitted=NULL;
    if(rc)return rc;
    rc=fence(sb);if(rc)return rc;
    return 0;''',
           '''    if(mnt->standard_session_shadow){
        rc=standard_session_after_oracle(inode,batch,prediction);if(rc)return rc;
    }
    mnt->standard_admitted=batch;
    rc=wf_data(sb,mnt->range_side,batch);
    mnt->standard_admitted=NULL;
    if(mnt->standard_session_shadow)rc=standard_session_io_done(mnt,rc);
    if(rc)return rc;
    if(mnt->standard_session_shadow){rc=standard_session_fence_start(mnt);if(rc)return rc;}
    rc=fence(sb);
    if(mnt->standard_session_shadow)rc=standard_session_fence_done(mnt,rc);
    if(rc)return rc;
    if(mnt->standard_session_shadow){rc=standard_session_publish(mnt);if(rc)return rc;}
    return 0;''')
    sub(s,'    WRITE_ONCE(mnt->redo_closing,true);\n    if(mnt->write_failed)rc=-EIO;',
           '''    if(mnt->standard_session_shadow)standard_session_shutdown(mnt);
    WRITE_ONCE(mnt->redo_closing,true);
    if(mnt->write_failed)rc=-EIO;''')
    sub(pool,'''    mnt->standard_admitted!=batch||memchr_inv(view,0,512))return -EUCLEAN;
 lockdep_assert_held(&mnt->write_lock);
 if(!mnt->experimental_overwrite''',
           '''    mnt->standard_admitted!=batch||memchr_inv(view,0,512))return -EUCLEAN;
 lockdep_assert_held(&mnt->write_lock);
 if(mnt->standard_session_shadow&&standard_session_sink_check(mnt,batch))return -EUCLEAN;
 if(!mnt->experimental_overwrite''')
    for f in ('session_gate.h','session_kernel.h'): shutil.copyfile(H/f,out/f)
    candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.iterdir())}
    changed={n for n in candidate if n not in expected or candidate[n]!=expected[n]}
    assert changed=={'vfs.c','standard_kernel.h','pool_map.h','session_gate.h','session_kernel.h'}
    return dict(base=expected,candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--out',type=Path,required=True)
    print(json.dumps(stage(a.parse_args().out.absolute()),sort_keys=True,indent=2))

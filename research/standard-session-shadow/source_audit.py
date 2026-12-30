#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Independent source projection: old exact writer and sink remain byte-equal."""
import argparse,hashlib
from pathlib import Path

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def audit(old,new):
    a={p.name:sha(p) for p in old.iterdir()};b={p.name:sha(p) for p in new.iterdir()}
    assert set(a)<=set(b)
    changed={k for k in b if k not in a or a[k]!=b[k]}
    assert changed=={'vfs.c','standard_kernel.h','pool_map.h','session_gate.h','session_kernel.h'}
    live=(new/'standard_kernel.h').read_text()
    def reverse(x,y):
        nonlocal live
        assert live.count(x)==1,(x[:120],live.count(x))
        live=live.replace(x,y)
    reverse('#include "session_kernel.h"\n','')
    reverse('    if(mnt->standard_normal_shadow_requested){rc=standard_session_allocate(sb);if(rc)return rc;}\n','')
    reverse('int rc,prediction=0;u64 previous=0;','int rc;u64 previous=0;')
    reverse('    if(mnt->standard_session_shadow&&mnt->standard_session_shadow->gate.phase!=RNSG_NEW)\n'
            '        prediction=standard_session_predict(inode,batch);\n','')
    reverse('    /* The original independent live exact validator still dominates ALL submissions. */\n','')
    for f in ('standard_home(sb,sw)','standard_controls(sb,sw,false)','origin_audit(sb,w)'):
        reverse(f'rc={f};if(rc)return mnt->standard_session_shadow?standard_session_legacy_failure(mnt,prediction,rc):rc;',
                f'rc={f};if(rc)return rc;')
    for mark in ('end>mnt->profile->logical[0]||(i&&off<previous))',
                 'if(rc!=1||p!=live||p==U64_MAX||p%B||p>SWAP_VOLUME-B||left<B)'):
        reverse(mark+'return mnt->standard_session_shadow?standard_session_legacy_failure(mnt,prediction,-EUCLEAN):-EUCLEAN;',
                mark+'return -EUCLEAN;')
    reverse('    if(mnt->standard_session_shadow){\n'
            '        rc=standard_session_after_oracle(inode,batch,prediction);if(rc)return rc;\n    }\n','')
    reverse('    if(mnt->standard_session_shadow)rc=standard_session_io_done(mnt,rc);\n','')
    reverse('    if(mnt->standard_session_shadow){rc=standard_session_fence_start(mnt);if(rc)return rc;}\n'
            '    rc=fence(sb);\n'
            '    if(mnt->standard_session_shadow)rc=standard_session_fence_done(mnt,rc);\n'
            '    if(rc)return rc;\n'
            '    if(mnt->standard_session_shadow){rc=standard_session_publish(mnt);if(rc)return rc;}\n',
            '    rc=fence(sb);if(rc)return rc;\n')
    reverse('    if(mnt->standard_session_shadow)standard_session_shutdown(mnt);\n','')
    assert live==(old/'standard_kernel.h').read_text(),'legacy source projection changed'
    old_sink=(old/'pool_map.h').read_text()
    new_sink=(new/'pool_map.h').read_text()
    check=' if(mnt->standard_session_shadow&&standard_session_sink_check(mnt,batch))return -EUCLEAN;\n'
    assert new_sink.count(check)==1 and new_sink.replace(check,'')==old_sink
    actual=(new/'standard_kernel.h').read_text()
    publish=actual[actual.index('static int standard_publish_locked('):actual.index('static void standard_shutdown(')]
    sequence=['standard_session_predict(inode,batch)','standard_home(sb,sw)',
              'standard_controls(sb,sw,false)','origin_audit(sb,w)',
              'rntfs_lab_cached_alloc_piece(', 'standard_session_after_oracle(',
              'wf_data(sb,mnt->range_side,batch)','standard_session_io_done(',
              'standard_session_fence_start(', 'fence(sb)', 'standard_session_fence_done(',
              'standard_session_publish(']
    pos=[publish.index(marker) for marker in sequence]
    assert pos==sorted(pos) and len(pos)==len(set(pos))
    assert new_sink.index('standard_session_sink_check(')<new_sink.index('submit_bio(w->span[i].bio)')
    assert new_sink.index('submit_bio(w->span[i].bio)')<new_sink.index('wait_for_completion(&sp->complete)')
    v=(new/'vfs.c').read_text()
    assert 'if(opt->standard_normal_shadow_requested&&!standard_normal_contract_shadow)return -EOPNOTSUPP;' in v
    assert 'if(mnt->standard_normal_shadow_requested!=opt->standard_normal_shadow_requested)' in v
    assert 'if(!strcmp(p->key,"standard_strict_terminal_session")||\n       !strcmp(p->key,"standard_normal_contract_fast"))return -EOPNOTSUPP;' in v
    assert 'static int rntfs_reconfigure(struct fs_context *fc)\n{\n    return -EOPNOTSUPP;' in v
    assert 'if(mnt->standard_session_shadow)standard_session_latch(mnt);\n    WRITE_ONCE(mnt->write_failed, true);' in v
    assert 'static bool standard_normal_contract_shadow;' in (new/'session_kernel.h').read_text()
    print('PASS exact old standard_kernel.h projection and pool_map.h sink projection byte-identical')
    print('PASS prospective -> all live exact checks -> physical plan -> typed sink -> completion -> checked fence -> publication')
    print('PASS explicit shadow-only dual opt-in, remount/mode mismatch rejection, strict/fast disabled, write-fail revocation')
    print(f'PASS {len(a)-3} original staged source files unchanged, only 3 original files augmented and 2 new headers')

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('old',type=Path);p.add_argument('new',type=Path)
    a=p.parse_args();audit(a.old,a.new)

#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate synthetic DATA-only module; all transformations are drift-checked."""
import argparse,hashlib,importlib.util,json,re,shutil
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('canonical_stage',HERE.parent/'registered-sf'/'stage.py')
canonical=importlib.util.module_from_spec(spec);spec.loader.exec_module(canonical)

def stage(out):
    original=canonical.stage(out)
    def sub(name,old,new,n=1):
        p=out/name;s=p.read_text()
        assert s.count(old)==n,(name,old[:80],s.count(old),n)
        p.write_text(s.replace(old,new))
    def deny_body(name,func):
        p=out/name;s=p.read_text()
        pattern=r'(?m)^(?:static )?int '+func+r'\([^;{}]*?\)\s*\{'
        matches=list(re.finditer(pattern,s));assert len(matches)==1,func
        m=matches[0]
        p.write_text(s[:m.end()]+'\n    return -EROFS; /* Standard has exactly one admitted DATA sink. */'+s[m.end():])
    v='vfs.c';g='guest_swap_kernel.h'
    sub(v,'#include "swap_fixture.h"','#include "swap_fixture.h"\n#include <crypto/sha2.h>')
    sub(v,'#define RNTFS_NAME "rustntfs"','#define RNTFS_NAME "rntfsstdlab"')
    sub(v,'    struct typed_active *typed_pending;','''    struct typed_active *typed_pending;
    struct standard_work *standard_work;
    const struct rntfs_buffered_batch *standard_admitted;
    u8 standard_enrollment_pin[SHA256_DIGEST_SIZE];''')
    sub(v,'m->profile=candidate;candidate=NULL;rc=0;',
        'memcpy(m->standard_enrollment_pin,digest,sizeof(digest));m->profile=candidate;candidate=NULL;rc=0;')
    sub(v,'rc = rntfs_open_recovery(sb, state,','rc = rntfs_open(sb, state,')
    sub(v,'rc=swap_mount(sb);if(rc)goto fail;','rc=standard_mount(sb);if(rc)goto fail;')
    sub(v,'rc=typed_buffered_setup(sb);if(rc)goto fail;','rc=standard_setup(sb);if(rc)goto fail;')
    sub(v,'if(mnt&&mnt->typed_ready)typed_shutdown(sb);','if(mnt&&mnt->typed_ready)standard_shutdown(sb);')
    sub(v,'static void rntfs_redo_free_resources(struct rntfs_sb *mnt)\n{',
        'static void rntfs_redo_free_resources(struct rntfs_sb *mnt)\n{\n    kvfree(mnt->standard_work);mnt->standard_work=NULL;')
    # Existing setattr and namespace entry points reject absent journal.
    # Preserve setattr instead of permitting generic in-memory simple_setattr.
    sub(v,'S_IFREG | (((struct rntfs_sb *)sb->s_fs_info)->experimental_overwrite ? 0644 : 0444)',
        'S_IFREG | (number==((struct rntfs_sb *)sb->s_fs_info)->profile->id[0] ? 0644 : 0444)')
    sub(v,'int rc = generic_file_open(inode, file);',
        '''int rc;
    if((file->f_mode&FMODE_WRITE)&&(inode->i_ino!=mnt->profile->id[0]||
       (file->f_flags&(O_APPEND|O_DIRECT|O_TRUNC))))return -EOPNOTSUPP;
    rc=generic_file_open(inode,file);''')
    sub(v,'if(mnt->typed_ready){\n            struct timespec64 now=',
        'if(false){ /* Standard intentionally freezes SI. */\n            struct timespec64 now=')
    sub(v,'if(mnt->typed_ready){struct rntfs_dirtystamp mark=','if(false){struct rntfs_dirtystamp mark=')
    # The entire mount parser is just the new explicit opt-in, not inherited
    # options for any strict, redo, or recovery protocol.
    p=out/v;s=p.read_text();begin=s.index('static int rntfs_parse_param(');end=s.index('static void rntfs_free_context',begin)
    p.write_text(s[:begin]+'''static int rntfs_parse_param(struct fs_context *fc,struct fs_parameter *p)
{
    struct rntfs_context *opt=fc->fs_private;
    if(strcmp(p->key,"standard_data_only"))return -ENOPARAM;
    if(p->type!=fs_value_is_flag)return -EINVAL;
    opt->experimental_overwrite=true;
    return 0;
}

'''+s[end:])
    sub(v,'opt->filled_super = false;\n    rc = get_tree_bdev',
        '''if(!standard_data_only||!opt->experimental_overwrite||(fc->sb_flags&SB_RDONLY))return -EOPNOTSUPP;
    opt->filled_super = false;
    rc = get_tree_bdev''')
    sub(v,'EXPERIMENTAL typed buffered / single-active MFT handoff','EXPERIMENTAL Standard fixed allocated DATA only')
    for f in ('rntfs_write_block','rntfs_write_disk_raw','rntfs_write_disk_batch',
              'rntfs_write_redo_record','rntfs_write_redo_spans','rntfs_write_redo_marker_fua'):
        deny_body(v,f)
    # Census must not accept a replacement snapshot in this immutable mode.
    sub(g,'    return rc;\n}\nstatic int check_payload',
        '''    if(!rc&&(mode!=2||mnt->census_valid!=1||(mnt->typed_ready&&stats[4]!=1))){
        mnt->census_valid=0;rc=-EUCLEAN;
    }
    return rc;
}
static int check_payload''')
    sub(g,'    if(!count)return 0;\n    if(iocb->ki_pos+count>',
        '    if(!count)return 0;\n    if((iocb->ki_pos%B)||(count%B))return -EOPNOTSUPP;\n    if(iocb->ki_pos+count>')
    sub(g,'''    if(mnt->time_call.rank==U64_MAX){rc=-EOVERFLOW;goto out;}
    rc=rntfs_ticks(current_time(inode),&mnt->time_call.ticks);if(rc)goto out;
    ++mnt->time_call.rank;
''','')
    sub(g,'static int typed_buffered_commit(struct address_space *mapping,struct rntfs_buffered_batch *b)',
        'static int standard_publish_locked(struct inode *,struct rntfs_buffered_batch *);\nstatic int typed_buffered_commit(struct address_space *mapping,struct rntfs_buffered_batch *b)')
    # Remove all ACTIVE/depth/recovery machinery from the reachable WB route.
    p=out/g;s=p.read_text();begin=s.index('    /* Only one ACTIVE epoch; prior HOME+CLEAN before old extent reuse. */',s.index('static int typed_buffered_commit'));end=s.index('    if(!rc){',begin)
    p.write_text(s[:begin]+'    rc=standard_publish_locked(inode,b);\n'+s[end:])
    sub(g,'pr_info("TYPED_WB epoch=%llu pages=%zu members=%zu\\n",mnt->typed_epoch,b->count,b->nr);',
        'pr_info("STANDARD_WB batch=%llu pages=%zu members=%zu\\n",mnt->buffered_epochs,b->count,b->nr);')
    p=out/g;p.write_text(p.read_text()+'\n#include "standard_kernel.h"\n')
    shutil.copyfile(HERE/'standard_kernel.h',out/'standard_kernel.h')
    pool='pool_map.h'
    sub(pool,'if(!extent_submit)return batch->borrowed?-EUCLEAN:wf_data_small(sb,view,batch);',
        '''if(!extent_submit||!batch->borrowed||batch->tail_valid||
    mnt->standard_admitted!=batch||memchr_inv(view,0,512))return -EUCLEAN;''')
    sub(pool,'if(!IS_ALIGNED(p,B)||check_add_overflow(p,(u64)B,&end)||end>bdev_nr_bytes(sb->s_bdev))goto out;',
        '''if(p!=batch->plan[i]||!IS_ALIGNED(p,B)||check_add_overflow(p,(u64)B,&end)||end>bdev_nr_bytes(sb->s_bdev))goto out;''')
    hashes={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.iterdir())}
    return {'canonical':original,'staged':hashes}
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path)
    print(json.dumps(stage(p.parse_args().out.absolute()),indent=2))

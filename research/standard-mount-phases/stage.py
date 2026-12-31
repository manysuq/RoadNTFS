#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Measurement-only phase split of the qualified explicit NORMAL mount path."""
import argparse,hashlib,importlib.util,json
from pathlib import Path
H=Path(__file__).resolve().parent;P=H.parent/'standard-mount-parallel'
def stage(out):
 sp=importlib.util.spec_from_file_location('std_mount_parallel',P/'stage.py')
 base=importlib.util.module_from_spec(sp);sp.loader.exec_module(base)
 got=base.stage(out);expected=json.loads((P/'staged-sources.json').read_text());assert got==expected
 def sub(n,a,b):
  p=out/n;s=p.read_text();assert s.count(a)==1,(n,a[:100],s.count(a));p.write_text(s.replace(a,b))
 f='vfs.c'
 # Local timing only. Capture monotonically defined intervals before any
 # diagnostic print. No changed reads, approvals, allocations or returns.
 sub(f,'size_t off, state_size = rntfs_state_size();','size_t off, state_size = rntfs_state_size();\n    u64 mp[10]={ktime_get_ns()};')
 sub(f,'\trc = rntfs_open(sb, state, bdev_nr_bytes(sb->s_bdev), scratch, RNTFS_SCRATCH);','    mp[1]=ktime_get_ns();\n\trc = rntfs_open(sb, state, bdev_nr_bytes(sb->s_bdev), scratch, RNTFS_SCRATCH);')
 sub(f,'\tfor (off = 0; off < UPCASE_BYTES; off += RNTFS_SCRATCH) {','    mp[2]=ktime_get_ns();\n\tfor (off = 0; off < UPCASE_BYTES; off += RNTFS_SCRATCH) {')
 sub(f,'\trc = rntfs_validate_upcase(table, UPCASE_BYTES);','    mp[3]=ktime_get_ns();\n\trc = rntfs_validate_upcase(table, UPCASE_BYTES);')
 sub(f,'    rc=en_native_bind(sb,&root_info);if(rc)goto fail;','    mp[4]=ktime_get_ns();\n    rc=en_native_bind(sb,&root_info);if(rc)goto fail;\n    mp[5]=ktime_get_ns();')
 sub(f,'    rc=standard_mount(sb);if(rc)goto fail;\n    rc=standard_setup(sb);if(rc)goto fail;',
       '    mp[6]=ktime_get_ns();\n    rc=standard_mount(sb);if(rc)goto fail;\n    mp[7]=ktime_get_ns();\n    rc=standard_setup(sb);if(rc)goto fail;\n    mp[8]=ktime_get_ns();')
 sub(f,'\tkfree(scratch);\n\tpr_info("rustntfs: mounted %s, %llu MFT records\\n",',
       '''\tkfree(scratch);
    mp[9]=ktime_get_ns();
    pr_info("MOUNT_FILL_PHASES alloc_ns=%llu parser_root_ns=%llu upcase_read_ns=%llu upcase_init_ns=%llu enrollment_ns=%llu journal_ns=%llu standard_mount_ns=%llu standard_setup_ns=%llu root_ns=%llu total_ns=%llu\\n",
       mp[1]-mp[0],mp[2]-mp[1],mp[3]-mp[2],mp[4]-mp[3],mp[5]-mp[4],mp[6]-mp[5],mp[7]-mp[6],mp[8]-mp[7],mp[9]-mp[8],mp[9]-mp[0]);
\tpr_info("rustntfs: mounted %s, %llu MFT records\\n",''')
 f='standard_kernel.h'
 sub(f,'struct standard_work *sw;struct typed_work *w;int rc;\n    if(standard_mount_parallel',
       'struct standard_work *sw;struct typed_work *w;int rc;\n    u64 mp[7]={ktime_get_ns()};\n    if(standard_mount_parallel')
 sub(f,'    rc=standard_home(sb,sw);if(rc)return rc;','    mp[1]=ktime_get_ns();\n    rc=standard_home(sb,sw);if(rc)return rc;\n    mp[2]=ktime_get_ns();')
 sub(f,'    rc=rntfs_typed_clean_volume(sb,mnt->parser,w->a);if(rc)return rc;','    mp[3]=ktime_get_ns();\n    rc=rntfs_typed_clean_volume(sb,mnt->parser,w->a);if(rc)return rc;\n    mp[4]=ktime_get_ns();')
 sub(f,'    if(mnt->census_valid!=1)return -EOPNOTSUPP;\n    cold_capture_report(mnt);','    mp[5]=ktime_get_ns();\n    if(mnt->census_valid!=1)return -EOPNOTSUPP;\n    cold_capture_report(mnt);')
 sub(f,'    pr_info("STANDARD_MOUNT native_initial=1 log_empty=1 metadata_immutable=1\\n");',
       '''    mp[6]=ktime_get_ns();
    pr_info("MOUNT_STANDARD_PHASES alloc_ns=%llu home_ns=%llu derive_ns=%llu clean_ns=%llu tail_ns=%llu session_ns=%llu total_ns=%llu\\n",mp[1]-mp[0],mp[2]-mp[1],mp[3]-mp[2],mp[4]-mp[3],mp[5]-mp[4],mp[6]-mp[5],mp[6]-mp[0]);
    pr_info("STANDARD_MOUNT native_initial=1 log_empty=1 metadata_immutable=1\\n");''')
 sub(f,'''    int rc=standard_empty_log_scratch(sb,sw->work.a,sw->work.b);if(rc)return rc;
    rc=standard_controls(sb,sw,true);if(rc)return rc;
    return origin_audit(sb,&sw->work);''',
       '''    u64 t0=ktime_get_ns(),t1,t2,t3;int rc;
    rc=standard_empty_log_scratch(sb,sw->work.a,sw->work.b);if(rc)return rc;
    t1=ktime_get_ns();rc=standard_controls(sb,sw,true);if(rc)return rc;
    t2=ktime_get_ns();rc=origin_audit(sb,&sw->work);if(rc)return rc;
    t3=ktime_get_ns();
    pr_info("MOUNT_TAIL_PHASES log_ns=%llu controls_ns=%llu census_ns=%llu primary_ns=%llu total_ns=%llu\\n",t1-t0,t2-t1,t3-t2,t3-t1,t3-t0);
    return rc;''')
 sub(f,'u64 start=ktime_get_ns(),main_start,main_end,joined_at,lo,hi,overlap,worker_ns;',
       'u64 start=ktime_get_ns(),main_start,ctrl_end,main_end,joined_at,lo,hi,overlap,worker_ns,tail_end;')
 sub(f,'    main_rc=standard_controls(sb,sw,true);\n    if(!main_rc)',
       '    main_rc=standard_controls(sb,sw,true);ctrl_end=ktime_get_ns();\n    if(!main_rc)')
 sub(f,'    kvfree(t);return rc;\n}\nstatic int standard_mount(',
       '''    tail_end=ktime_get_ns();
    if(!rc)pr_info("MOUNT_TAIL_PHASES log_ns=%llu controls_ns=%llu census_ns=%llu primary_ns=%llu total_ns=%llu\\n",worker_ns,ctrl_end-main_start,main_end-ctrl_end,main_end-main_start,tail_end-start);
    kvfree(t);return rc;
}
static int standard_mount(''')
 candidate={p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in sorted(out.iterdir())}
 changed={n for n in candidate if n not in got['candidate']or candidate[n]!=got['candidate'][n]};assert changed=={'vfs.c','standard_kernel.h'},changed
 return dict(base=got['candidate'],candidate=candidate,changed=sorted(changed))
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path);a=p.parse_args();print(json.dumps(stage(a.out.absolute()),indent=2,sort_keys=True))

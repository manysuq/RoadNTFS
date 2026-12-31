#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate conditional synthetic direct group candidate from pinned live g1 source.
Full-each-request comparison by default within this opt-in experiment;
bounded request proof requires its own separate module AND mount flags."""
import argparse,hashlib,json,shutil
from pathlib import Path
H=Path(__file__).resolve().parent;p=argparse.ArgumentParser(description=__doc__);p.add_argument('--base',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
sha=lambda q:hashlib.sha256(q.read_bytes()).hexdigest()
manifest=H.parent/'standard-direct-g1-live'/'staged-sources.json';assert sha(manifest)=='775d69da49785fd0178dde90295cb829c26780ca71b4371e3b7f330d56a469da';base=json.loads(manifest.read_text())['staged'];assert not a.out.exists()
for n,d in base.items():
 q=a.base/n;assert q.is_file()and not q.is_symlink()and sha(q)==d,n
for n in base:
 q=a.out/n;q.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(a.base/n,q)
def sub(n,old,new):
 p=a.out/n;s=p.read_text();assert s.count(old)==1,(n,old[:150],s.count(old));p.write_text(s.replace(old,new))
v='vfs.c';h='direct_g1.h'
sub(v,'#define RNTFS_NAME "rntfsdirectg1"\nstatic bool standard_direct_g1;\nmodule_param(standard_direct_g1,bool,0400);',
 '''#define RNTFS_NAME "rntfsdirectgrp"
static bool standard_direct_group,standard_direct_group_bounded;
module_param(standard_direct_group,bool,0400);
module_param(standard_direct_group_bounded,bool,0400);''')
sub(v,'struct rntfs_sb {\n    struct wdio_live_work *direct_live;',
 '''#define WDIO_GROUP_PAGES 4096u
#define WDIO_GROUP_REQS 128u
struct wdio_group_work {
    DECLARE_BITMAP(touched,WDIO_GROUP_PAGES);
    u64 fence_map[WDIO_GROUP_PAGES],sorted[WDIO_GROUP_PAGES];
    unsigned int requests,total_pages,touched_pages,sorted_nr;
    u64 serial,durable_serial,base_seq;
    bool active;
};
struct rntfs_sb {
    struct wdio_group_work *direct_group;
    u64 group_started,group_bounded_home,group_cap_rejects,group_peak_requests,group_peak_pages,group_peak_touched;
    u64 group_fence_maps,group_fence_pages,group_fence_cache_pre,group_fence_cache_post,group_fence_probe_rejects,group_fence_range_rejects;
    struct wdio_live_work *direct_live;''')
sub(v,'    bool direct_requested;','    bool direct_requested,direct_bounded_requested;')
sub(v,'if(!standard_data_only||!standard_direct_g1||!opt->experimental_overwrite||!opt->direct_requested||',
    'if(!standard_data_only||!standard_direct_group||!opt->experimental_overwrite||!opt->direct_requested||\n       opt->direct_bounded_requested!=standard_direct_group_bounded||')
sub(v,'if(!strcmp(p->key,"standard_direct_g1_no_raw_metadata_writers")){opt->direct_requested=true;return 0;}',
    '''if(!strcmp(p->key,"standard_direct_group_no_raw_metadata_writers")){opt->direct_requested=true;return 0;}
    if(!strcmp(p->key,"standard_direct_group_bounded")){opt->direct_bounded_requested=true;return 0;}''')
sub(v,'mount->direct_ready ? "EXPERIMENTAL NORMAL synthetic direct fixed DATA g1" :',
    'mount->direct_ready ? (standard_direct_group_bounded?"EXPERIMENTAL NORMAL synthetic bounded direct group":"EXPERIMENTAL NORMAL synthetic full-proof direct group") :')
sub(v,'    kvfree(mnt->direct_live);mnt->direct_live=NULL;',
    '    kvfree(mnt->direct_group);mnt->direct_group=NULL;\n    kvfree(mnt->direct_live);mnt->direct_live=NULL;')
sub(v,'        pr_info("DIRECT_G1_SUMMARY completed=',
'''        if(mount->direct_group){
            const struct wdio_group_work *g=mount->direct_group;
            pr_info("DIRECT_GROUP bounded=%u started=%llu serial=%llu durable_serial=%llu active=%u pending_requests=%u pending_pages=%u pending_touched=%u cap_rejects=%llu peak_requests=%llu peak_pages=%llu peak_touched=%llu bounded_home=%llu fence_maps=%llu fence_pages=%llu fence_cache_pre=%llu fence_cache_post=%llu fence_probe_rejects=%llu fence_range_rejects=%llu\\n",
                standard_direct_group_bounded,mount->group_started,g->serial,g->durable_serial,g->active,g->requests,g->total_pages,g->touched_pages,
                mount->group_cap_rejects,mount->group_peak_requests,mount->group_peak_pages,mount->group_peak_touched,mount->group_bounded_home,
                mount->group_fence_maps,mount->group_fence_pages,mount->group_fence_cache_pre,mount->group_fence_cache_post,mount->group_fence_probe_rejects,mount->group_fence_range_rejects);
        }
        pr_info("DIRECT_G1_SUMMARY completed=''')
sub('standard_kernel.h','if(!standard_direct_g1||census_mode!=2||joint_s_layout!=2||',
    'if(!standard_direct_group||!mnt->profile||mnt->profile->tp!=WDIO_GROUP_PAGES||mnt->profile->logical[0]!=WDIO_GROUP_PAGES*(u64)B||census_mode!=2||joint_s_layout!=2||')
sub('standard_kernel.h','    if(!mnt->direct_live)return -ENOMEM;\n    mutex_init(&mnt->direct_outer);',
 '''    if(!mnt->direct_live)return -ENOMEM;
    mnt->direct_group=kvzalloc(sizeof(*mnt->direct_group),GFP_NOFS);
    if(!mnt->direct_group)return -ENOMEM;
    mutex_init(&mnt->direct_outer);''')
sub(h,'return standard_direct_g1&&mnt->direct_ready',
    'return standard_direct_group&&mnt->direct_group&&mnt->direct_ready')
# Keep all original live/cached map, BIO/callback, write lease and full
# proof helpers. Replace only the high-level single-pending writer and
# fence lifecycle; same fsync/syncfs/terminal close wrappers.
q=a.out/h;t=q.read_text();i=t.index('static ssize_t wdio_write(');j=t.index('static int wdio_fsync(',i);q.write_text(t[:i]+'#include "group.h"\n'+t[j:])
shutil.copyfile(H/'group.h',a.out/'group.h')
assert all(sha(a.out/n)==d for n,d in base.items() if n not in (v,h,'standard_kernel.h'))
print(json.dumps(dict(base=base,staged={str(q.relative_to(a.out)):sha(q)for q in sorted(a.out.rglob('*'))if q.is_file()}),indent=2))

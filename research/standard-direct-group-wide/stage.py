#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Separate bounded 1MiB aligned direct request stage.
Preserve all original map/home/census/owner/cache checks and checked fence.
Only the explicitly double-opted wide arm accepts >32 pages per request.
Group remains max 4096 pages / 128 requests; no durability at pwrite.
"""
import argparse,hashlib,json,shutil
from pathlib import Path
H=Path(__file__).resolve().parent
p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--base',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
a=p.parse_args()
sha=lambda q:hashlib.sha256(q.read_bytes()).hexdigest()
manifest=H.parent/'standard-direct-group-home'/'staged-sources.json'
assert sha(manifest)=='1bede1ca9bf975f96138895f4319d7595446342802a900ded0a4f0826075e56b'
base=json.loads(manifest.read_text())['staged'];assert not a.out.exists()
for n,d in base.items():
 q=a.base/n;assert q.is_file()and not q.is_symlink()and sha(q)==d,n
for n in base:
 q=a.out/n;q.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(a.base/n,q)
def sub(n,old,new):
 q=a.out/n;s=q.read_text();assert s.count(old)==1,(n,old[:150],s.count(old));q.write_text(s.replace(old,new))
sub('vfs.c','module_param(standard_direct_home_shadow,bool,0400);','''module_param(standard_direct_home_shadow,bool,0400);
static bool standard_direct_wide;
module_param(standard_direct_wide,bool,0400);''')
sub('vfs.c','    u64 home_calls,home_success,home_ns,home_exact_blocks,home_exact_bytes,home_exact_hits,home_shadow_calls,home_poison;','''    u64 home_calls,home_success,home_ns,home_exact_blocks,home_exact_bytes,home_exact_hits,home_shadow_calls,home_poison;
    u64 wide_max_request,wide_max_parent,wide_cross_word,wide_high_parent;''')
sub('vfs.c','    bool direct_requested,direct_bounded_requested,direct_home_exact_requested,direct_home_shadow_requested;','''    bool direct_requested,direct_bounded_requested,direct_home_exact_requested,direct_home_shadow_requested,direct_wide_requested;''')
sub('vfs.c','       opt->direct_home_exact_requested!=standard_direct_home_exact||','''       opt->direct_home_exact_requested!=standard_direct_home_exact||
       opt->direct_wide_requested!=standard_direct_wide||''')
sub('vfs.c','    if(!strcmp(p->key,"standard_direct_group_home_exact")){opt->direct_home_exact_requested=true;return 0;}','''    if(!strcmp(p->key,"standard_direct_group_home_exact")){opt->direct_home_exact_requested=true;return 0;}
    if(!strcmp(p->key,"standard_direct_group_wide")){opt->direct_wide_requested=true;return 0;}''')
sub('vfs.c','            pr_info("DIRECT_GROUP_HOME exact=','''            pr_info("DIRECT_GROUP_WIDE wide=%u cap_pages=%u max_request=%llu max_parent=%llu cross_word=%llu high_parent=%llu\\n",
                standard_direct_wide,wdio_cap(),mount->wide_max_request,mount->wide_max_parent,mount->wide_cross_word,mount->wide_high_parent);
            pr_info("DIRECT_GROUP_HOME exact=''')
sub('direct_g1.h','''#define WDIO_PAGES 32u
struct wdio_plan;
struct wdio_slot {struct wdio_plan *plan;struct bio *bio;void *old_private;bio_end_io_t *old_end;u32 mask;unsigned int bytes;bool done;};
struct wdio_plan {struct inode *inode;struct block_device *bdev;u64 start,end;unsigned int nr;u64 physical[WDIO_PAGES];spinlock_t hook_lock;wait_queue_head_t hook_wait;struct wdio_slot slot[WDIO_PAGES];unsigned int slots,inflight,callbacks,next_page;u32 submitted,finished;bool protocol,io_error,waiting;};''','''#include "coverage.h"
struct wdio_plan;
struct wdio_slot {struct wdio_plan *plan;struct bio *bio;void *old_private;bio_end_io_t *old_end;unsigned int first,nr,bytes;bool done;};
struct wdio_plan {
    struct inode *inode;struct block_device *bdev;u64 start,end;unsigned int nr,capacity;
    u64 *physical;
    spinlock_t hook_lock;wait_queue_head_t hook_wait;
    unsigned int slots,inflight,callbacks,next_page;struct wdio_cover submitted,finished;
    bool protocol,io_error,waiting;
    struct wdio_slot slot[];
};
static unsigned int wdio_cap(void){return standard_direct_wide?WDIO_WIDE_PAGES:WDIO_NARROW_PAGES;}
/* One bounded allocation before any lower BIO; actual page count reserves
 * at most one slot per page and one u64 physical address per page.
 * Flex slots and physical tail are both private CPU data, never passed
 * to DMA or virt_to_page; process-context kvzalloc/kvfree permits the
 * ordinary vmalloc fallback for the larger plan. No callback allocation. */
static struct wdio_plan *wdio_alloc(unsigned int capacity)
{
    struct wdio_plan *p;size_t bytes;
    static_assert(__alignof__(struct wdio_slot)>=__alignof__(u64));
    if(!capacity||capacity>wdio_cap())return NULL;
    if(check_add_overflow(struct_size(p,slot,capacity),array_size(capacity,sizeof(u64)),&bytes))return NULL;
    p=kvzalloc(bytes,GFP_NOFS);
    if(!p)return NULL;
    p->capacity=capacity;p->physical=(u64 *)(p->slot+capacity);
    spin_lock_init(&p->hook_lock);init_waitqueue_head(&p->hook_wait);
    return p;
}''')
sub('direct_g1.h','!p->nr||p->nr>WDIO_PAGES||','!p->nr||p->nr>p->capacity||p->capacity>wdio_cap()||!p->physical||')
sub('direct_g1.h','    first=(iter->pos-p->start)/B;last=first+1;if(first>=p->nr)return -EUCLEAN;','    first=(iter->pos-p->start)/B;last=first+1;if(first>=p->nr||p->nr>p->capacity||p->capacity>wdio_cap())return -EUCLEAN;')
sub('live_shadow.h','!plan->nr||plan->nr>WDIO_PAGES||','!plan->nr||plan->nr>plan->capacity||plan->capacity>wdio_cap()||')
sub('group.h','count>WDIO_PAGES*B','count>wdio_cap()*B')
sub('group.h','''    p=kzalloc(sizeof(*p),GFP_NOFS);if(!p)return -ENOMEM;
    spin_lock_init(&p->hook_lock);init_waitqueue_head(&p->hook_wait);''','''    p=wdio_alloc(count/B);if(!p)return -ENOMEM;''')
sub('group.h','    mnt->direct_cache_pre++;','    mnt->direct_cache_pre++;mnt->wide_max_request=max_t(u64,mnt->wide_max_request,p->nr);')
sub('group.h','inode_unlock(inode);kfree(p);return rc;','inode_unlock(inode);kvfree(p);return rc;')
sub('group.h','    p=kzalloc(sizeof(*p),GFP_NOFS);if(!p){rc=-ENOMEM;goto fail_nop;}','    p=wdio_alloc(1);if(!p){rc=-ENOMEM;goto fail_nop;}')
sub('group.h','mnt->direct_pin=NULL;kfree(p);return 0;','mnt->direct_pin=NULL;kvfree(p);return 0;')
sub('group.h','fail:\n    kfree(p);','fail:\n    kvfree(p);')
sub('write_hook.h','''static u32 wh_mask(unsigned int first,unsigned int n)
{
    return n==32?U32_MAX:((1U<<n)-1)<<first;
}
''','')
sub('write_hook.h','    else p->finished|=s->mask;','''    else if(!wdio_cover_contains(&p->submitted,p->nr,s->first,s->nr)||
            !wdio_cover_insert(&p->finished,p->nr,s->first,s->nr))p->protocol=true;''')
sub('write_hook.h','    u32 pages;\n','')
sub('write_hook.h','       !bytes||bytes%B||bytes>WDIO_PAGES*B||file_offset<0||file_offset%B||','''       !p->capacity||p->capacity>wdio_cap()||!p->nr||p->nr>p->capacity||
       !bytes||bytes%B||bytes>(u64)p->capacity*B||bytes>bdev_nr_bytes(p->bdev)||file_offset<0||file_offset%B||''')
sub('write_hook.h','if(p->slots>=WDIO_PAGES||first>=p->nr||','if(p->slots>=p->capacity||first>=p->nr||')
sub('write_hook.h','''    pages=wh_mask(first,n);
    if(p->submitted&pages)goto reject;
    slot=&p->slot[p->slots++];slot->plan=p;slot->bio=bio;slot->old_private=bio->bi_private;
    slot->old_end=bio->bi_end_io;slot->mask=pages;slot->bytes=bytes;
    p->submitted|=pages;p->next_page+=n;p->inflight++;''','''    if(!wdio_cover_insert(&p->submitted,p->nr,first,n))goto reject;
    slot=&p->slot[p->slots++];slot->plan=p;slot->bio=bio;slot->old_private=bio->bi_private;
    slot->old_end=bio->bi_end_io;slot->first=first;slot->nr=n;slot->bytes=bytes;
    p->next_page+=n;p->inflight++;
    /* Only observe real parent coverage. NOT extra authority. */
    mnt->wide_max_parent=max_t(u64,mnt->wide_max_parent,n);
    if(first/64u!=(first+n-1u)/64u)mnt->wide_cross_word++;
    if(first+n>WDIO_NARROW_PAGES)mnt->wide_high_parent++;''')
sub('write_hook.h','    unsigned int j;\n    u32 all;','    unsigned int j,next=0;')
sub('write_hook.h','''    all=p->next_page&&p->next_page<=WDIO_PAGES?wh_mask(0,p->next_page):0;
    bad=p->protocol||p->inflight||p->callbacks!=p->slots||p->submitted!=all||
        (p->finished&~p->submitted)||p->next_page>p->nr||p->slots>WDIO_PAGES;
    for(j=0;j<min_t(unsigned int,p->slots,WDIO_PAGES);j++)if(!p->slot[j].done)bad=true;
    if(rc>0&&(p->io_error||p->next_page!=p->nr||p->finished!=p->submitted||rc!=p->end-p->start))bad=true;''','''    bad=!wdio_cover_accounted(&p->submitted,&p->finished,p->capacity,p->nr,
        p->next_page,p->slots,p->callbacks,p->inflight,p->protocol)||p->capacity>wdio_cap();
    /* Verify every reserved actual parent independently, not only the
     * aggregate bitmap. Each range exactly partitions the issued prefix. */
    for(j=0;j<min_t(unsigned int,p->slots,p->capacity);j++){
        const struct wdio_slot *s=&p->slot[j];
        if(!s->done||s->plan!=p||s->first!=next||
           !wdio_cover_valid(p->nr,s->first,s->nr)||s->bytes!=(u64)s->nr*B){bad=true;break;}
        next+=s->nr;
    }
    if(next!=p->next_page)bad=true;
    if(rc>0&&(p->io_error||p->next_page!=p->nr||!wdio_cover_equal(&p->finished,&p->submitted)||rc!=p->end-p->start))bad=true;''')
shutil.copyfile(H/'coverage.h',a.out/'coverage.h')
changed={n for n,d in base.items()if sha(a.out/n)!=d}
assert changed=={'vfs.c','direct_g1.h','group.h','write_hook.h','live_shadow.h'},changed
print(json.dumps(dict(base=base,staged={str(q.relative_to(a.out)):sha(q)for q in sorted(a.out.rglob('*'))if q.is_file()}),indent=2))

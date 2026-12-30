/* SPDX-License-Identifier: GPL-2.0-only
 * HOST SHIM: exercises exact session_kernel.h wrapper control flow.
 * These are NOT Linux headers, a kernel build, real BIOs, or NTFS.
 */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define CHECK(x) do{if(!(x)){fprintf(stderr,"%s:%d %s\n",__FILE__,__LINE__,#x);exit(1);}}while(0)
typedef uint64_t u64;
typedef uint32_t u32;
typedef uint8_t u8;
#define B 4096u
#define SWAP_VOLUME (128ull*1024*1024)
#define BITS_PER_LONG 64
#define GFP_NOFS 0
#define U64_MAX UINT64_MAX
#define RMASK 512u
#define PS_N (mnt->profile->tp)
#define DIV_ROUND_UP_ULL(x,n) (((x)+(n)-1)/(n))
#define module_param(a,b,c) _Static_assert(1,"host shim")
#define struct_size(p,m,n) (sizeof(*(p))+sizeof((p)->m[0])*(n))
struct mutex { bool held; };
#define DEFINE_MUTEX(x) struct mutex x={false}
#define lockdep_assert_held(x) CHECK((x)->held)
static void mutex_lock(struct mutex *m){CHECK(!m->held);m->held=true;}
static void mutex_unlock(struct mutex *m){CHECK(m->held);m->held=false;}
static void *kvzalloc(size_t n,int flags){(void)flags;return calloc(1,n);}
static void kvfree(void *p){free(p);}
static unsigned warns;
#define WARN_ON_ONCE(x) do{if(x)warns++;}while(0)
static void pr_info(const char *fmt, ...){(void)fmt;}
static void *memchr_inv(const void *p,int val,size_t n)
{
    const u8 *x=p;for(size_t i=0;i<n;i++)if(x[i]!=(u8)val)return (void *)(x+i);return NULL;
}
struct profile {size_t tp;u64 logical[2],id[2];};
struct parser {u64 map[8];};
struct folio {u64 pos;};
static u64 folio_pos(const struct folio *f){return f->pos;}
struct inode;
struct standard_session_shadow;
struct rntfs_sb {
    struct mutex write_lock;
    struct profile *profile;
    bool standard_normal_shadow_requested,write_failed,redo_closing;
    unsigned census_valid;
    struct standard_session_shadow *standard_session_shadow;
    struct inode *typed_pin;
    u8 range_side[RMASK];
    struct parser *parser;
    u64 native_origin[8];
};
struct super_block {struct rntfs_sb *s_fs_info;};
struct rntfs_file_data {struct parser *parser;};
struct inode {struct super_block *i_sb;u64 i_ino;u32 i_generation;struct rntfs_file_data *i_private;};
struct rntfs_buffered_batch {size_t capacity,count;struct folio *folios[8];u64 plan[8];};
static unsigned origin_reads,parser_reads;
static u64 rphys(const struct rntfs_sb *mnt,const u8 *view,size_t page)
{
    (void)view;origin_reads++;return page<8?mnt->native_origin[page]:U64_MAX;
}
static int rntfs_lab_cached_alloc_piece(const void *state,const void *file,u64 off,u64 logical,u64 *p,u64 *len)
{
    (void)state;const struct parser *parser=file;parser_reads++;
    if(off>=logical||off/B>=8)return -EUCLEAN;
    *p=parser->map[off/B];*len=B;return 1;
}
#include "session_kernel.h"

struct lab {
    struct profile profile;
    struct parser parser;
    struct rntfs_sb mnt;
    struct super_block sb;
    struct rntfs_file_data file;
    struct inode inode;
    struct folio folio[8];
    struct rntfs_buffered_batch batch;
};
static void setup(struct lab *l,bool requested,bool module_opt)
{
    memset(l,0,sizeof(*l));standard_normal_contract_shadow=module_opt;
    l->profile.tp=8;l->profile.logical[0]=8*B;l->profile.id[0]=72;
    l->mnt.profile=&l->profile;l->mnt.parser=&l->parser;l->mnt.census_valid=1;
    l->mnt.standard_normal_shadow_requested=requested;l->mnt.typed_pin=&l->inode;
    l->sb.s_fs_info=&l->mnt;l->inode.i_sb=&l->sb;l->inode.i_private=&l->file;
    l->inode.i_ino=72;l->inode.i_generation=3;l->file.parser=&l->parser;
    for(size_t i=0;i<8;i++){
        l->mnt.native_origin[i]=((u64)i*3+100)*B;l->parser.map[i]=l->mnt.native_origin[i];
        l->folio[i].pos=(u64)i*B;
    }
    l->batch.count=2;l->batch.capacity=8;l->batch.folios[0]=&l->folio[1];l->batch.folios[1]=&l->folio[6];
    l->batch.plan[0]=l->parser.map[1];l->batch.plan[1]=l->parser.map[6];
    origin_reads=parser_reads=0;
}
static void release(struct lab *l)
{
    if(l->mnt.standard_session_shadow){
        CHECK(!rnsg_pending(&l->mnt.standard_session_shadow->gate));
        standard_session_shutdown(&l->mnt);
    }
    mutex_unlock(&l->mnt.write_lock);standard_session_free(&l->mnt);
    CHECK(!l->mnt.standard_session_shadow&&!warns);
}
static void ack(struct lab *l)
{
    CHECK(standard_session_sink_check(&l->mnt,&l->batch)==0);
    CHECK(standard_session_io_done(&l->mnt,0)==0);
    CHECK(standard_session_fence_start(&l->mnt)==0);
    CHECK(standard_session_fence_done(&l->mnt,0)==0);
    CHECK(standard_session_publish(&l->mnt)==0);
}
static void baseline(void)
{
    struct lab l;setup(&l,false,true);
    CHECK(standard_session_allocate(&l.sb)==0&&!l.mnt.standard_session_shadow);
    mutex_lock(&l.mnt.write_lock);
    CHECK(standard_session_predict(&l.inode,&l.batch)==0);
    CHECK(standard_session_after_oracle(&l.inode,&l.batch,0)==0);
    CHECK(standard_session_sink_check(&l.mnt,&l.batch)==0);
    CHECK(standard_session_io_done(&l.mnt,-EIO)==-EIO);
    CHECK(standard_session_fence_done(&l.mnt,-EIO)==-EIO);
    CHECK(!origin_reads&&!parser_reads);release(&l);
    setup(&l,true,false);
    CHECK(standard_session_allocate(&l.sb)==-EOPNOTSUPP&&!l.mnt.standard_session_shadow);
}
static void repeated(void)
{
    struct lab l;setup(&l,true,true);CHECK(standard_session_allocate(&l.sb)==0);
    mutex_lock(&l.mnt.write_lock);
    for(unsigned i=0;i<128;i++){
        int prediction=i?standard_session_predict(&l.inode,&l.batch):0;
        CHECK(prediction==0);
        /* The host shim does not run the real legacy audit. We supply the
         * exact independently mocked plan that the actual stage must
         * produce before calling after_oracle. Source audit checks order. */
        CHECK(standard_session_after_oracle(&l.inode,&l.batch,prediction)==0);
        ack(&l);
    }
    struct standard_session_shadow *s=l.mnt.standard_session_shadow;
    CHECK(s->initial_maps==1&&s->map_pages==8&&s->prospective_hits==127&&
          s->exact_compares==128&&s->gate.published==128&&!s->mismatches&&
          origin_reads==8&&parser_reads==8);
    /* Unchanged old certificate cannot discover an out-of-contract change.
     * Simulate the independent live oracle detecting it: reject before
     * lower submission and retain no further qualified authority. */
    CHECK(standard_session_predict(&l.inode,&l.batch)==0);
    CHECK(standard_session_legacy_failure(&l.mnt,0,-EUCLEAN)==-EUCLEAN);
    CHECK(s->gate.phase==RNSG_DEAD&&s->mismatches==1&&s->oracle_rejects==1&&
          s->gate.published==128);
    CHECK(standard_session_sink_check(&l.mnt,&l.batch)==-EUCLEAN);
    release(&l);
}
static void bad_map(bool duplicate)
{
    struct lab l;setup(&l,true,true);CHECK(standard_session_allocate(&l.sb)==0);
    mutex_lock(&l.mnt.write_lock);
    if(duplicate)l.parser.map[7]=l.mnt.native_origin[7]=l.parser.map[2];
    else l.parser.map[7]+=B;
    /* Page 7 not in current batch, full map construction must still reject. */
    CHECK(standard_session_after_oracle(&l.inode,&l.batch,0)==-EUCLEAN);
    CHECK(l.mnt.standard_session_shadow->gate.phase==RNSG_DEAD&&
          !l.mnt.standard_session_shadow->gate.published);
    CHECK(standard_session_sink_check(&l.mnt,&l.batch)==-EUCLEAN);
    release(&l);
}
static void failures(unsigned variant)
{
    struct lab l;setup(&l,true,true);CHECK(standard_session_allocate(&l.sb)==0);
    mutex_lock(&l.mnt.write_lock);
    CHECK(standard_session_after_oracle(&l.inode,&l.batch,0)==0);
    if(variant==0)CHECK(standard_session_io_done(&l.mnt,-EIO)==-EIO);
    if(variant==1){
        CHECK(standard_session_io_done(&l.mnt,0)==0&&standard_session_fence_start(&l.mnt)==0);
        CHECK(standard_session_fence_done(&l.mnt,-EIO)==-EIO);
    }
    if(variant==2){
        standard_session_latch(&l.mnt);
        CHECK(rnsg_pending(&l.mnt.standard_session_shadow->gate));
        CHECK(standard_session_io_done(&l.mnt,0)==-ECANCELED);
    }
    CHECK(standard_session_publish(&l.mnt)==-ESTALE);
    CHECK(!l.mnt.standard_session_shadow->gate.published);
    release(&l);
}
static void mismatch(void)
{
    struct lab l;setup(&l,true,true);CHECK(standard_session_allocate(&l.sb)==0);
    mutex_lock(&l.mnt.write_lock);
    CHECK(standard_session_after_oracle(&l.inode,&l.batch,0)==0);ack(&l);
    int prediction=standard_session_predict(&l.inode,&l.batch);CHECK(!prediction);
    /* Deliberate mismatch between immutable map and independently supplied
     * legacy plan, no lower submit. */
    l.batch.plan[1]+=B;
    CHECK(standard_session_after_oracle(&l.inode,&l.batch,prediction)==-EUCLEAN);
    CHECK(l.mnt.standard_session_shadow->gate.published==1&&
          l.mnt.standard_session_shadow->mismatches==1);
    CHECK(standard_session_sink_check(&l.mnt,&l.batch)==-EUCLEAN);
    release(&l);
}
int main(void)
{
    baseline();repeated();bad_map(true);bad_map(false);
    failures(0);failures(1);failures(2);mismatch();
    printf("PASS host-shaped adapter: baseline/no opt-in, 128 shadow publications (1 map/127 predictions/128 oracle comparisons), full-map duplicate/mismatch, IO/fence/revoke, legacy rejection, changed live plan; cases=8\n");
    return 0;
}

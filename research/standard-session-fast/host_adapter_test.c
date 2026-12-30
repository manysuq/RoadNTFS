/* SPDX-License-Identifier: GPL-2.0-only
 * Exact staged session_kernel.h logic in host-shaped shim, NOT Linux or real IO.
 * Mock complete native audit and independent physical plan explicitly supplied. */
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdatomic.h>
#include <sys/stat.h>
#define CHECK(x) do{if(!(x)){fprintf(stderr,"%s:%d %s\n",__FILE__,__LINE__,#x);exit(1);}}while(0)
typedef uint64_t u64;typedef uint32_t u32;typedef uint8_t u8;
#define B 4096u
#define SWAP_VOLUME (128ull*1024*1024)
#define BITS_PER_LONG 64
#define PAGE_SIZE B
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
static void *memchr_inv(const void *p,int val,size_t n){const u8*x=p;for(size_t i=0;i<n;i++)if(x[i]!=(u8)val)return (void*)(x+i);return NULL;}
struct profile {size_t tp;u64 logical[2],id[2],seq[2];};
struct parser {u64 map[8];};struct folio {u64 pos;};
static u64 folio_pos(const struct folio *f){return f->pos;}
struct inode;struct standard_session_shadow;
struct device {bool ro;u64 size;};
struct rntfs_sb {
 struct mutex write_lock;struct profile *profile;
 bool standard_normal_shadow_requested,standard_normal_fast_requested,write_failed,redo_closing,typed_ready,census_disabled,redo_async;
 size_t standard_fast_volume_state_bytes,census_len;u64 standard_fast_map_generation;
 atomic_int standard_fast_observed_error;
 unsigned census_valid;u64 typed_epoch,typed_layout,sc_layout,ss_serial,sc_epoch;
 const void *sp_crc,*journal,*redo,*typed_pending;void *census_current,*census_saved;
 struct standard_session_shadow *standard_session_shadow;struct inode *typed_pin;
 u8 range_side[RMASK];struct parser *parser;u64 native_origin[8];
};
struct super_block {struct rntfs_sb *s_fs_info;struct device *s_bdev;bool ro;size_t s_blocksize;};
struct rntfs_file_data {struct parser *parser;void *resident;u64 compression_unit,parser_charge,typed_epoch;size_t parser_bytes;};
struct inode {struct super_block *i_sb;u64 i_ino;u32 i_generation,i_nlink,i_mode;u64 size;struct rntfs_file_data *i_private;};
struct rntfs_buffered_batch {size_t capacity,count;struct folio *folios[8];u64 plan[8];};
static size_t rntfs_lab_file_state_size(void){return sizeof(struct parser);}
static size_t rntfs_state_size(void){return sizeof(struct parser);}
static bool sb_rdonly(const struct super_block *sb){return sb->ro;}
static bool bdev_read_only(const struct device *d){return d->ro;}
static u64 bdev_nr_bytes(const struct device *d){return d->size;}
static unsigned bdev_logical_block_size(const struct device*d){(void)d;return 512;}
static unsigned bdev_physical_block_size(const struct device*d){(void)d;return B;}
static u64 i_size_read(const struct inode *i){return i->size;}
static int atomic_read(const atomic_int *x){return atomic_load(x);}
static int atomic_cmpxchg(atomic_int*x,int old,int val){atomic_compare_exchange_strong(x,&old,val);return old;}
static bool standard_fast_error(const struct rntfs_sb*m){return m->standard_normal_fast_requested&&atomic_read(&m->standard_fast_observed_error);}
static unsigned origin_reads,parser_reads,checked_parser_reads;
static u64 rphys(const struct rntfs_sb *mnt,const u8 *view,size_t page){(void)view;origin_reads++;return page<8?mnt->native_origin[page]:U64_MAX;}
static int rntfs_lab_cached_alloc_piece(const void *state,const void *file,u64 off,u64 logical,u64*p,u64*len){(void)state;const struct parser*parser=file;parser_reads++;if(off>=logical||off/B>=8)return -EUCLEAN;*p=parser->map[off/B];*len=B;return 1;}
static int rntfs_lab_fast_cached_piece(const void*state,size_t sl,const void*file,size_t fl,u64 off,u64 logical,u64*p,u64*len){if(sl!=sizeof(struct parser)||fl!=sizeof(struct parser))return -EINVAL;checked_parser_reads++;return rntfs_lab_cached_alloc_piece(state,file,off,logical,p,len);}
#include "session_kernel.h"
struct lab {struct profile profile;struct parser parser,alternate;struct rntfs_sb mnt;struct super_block sb;struct device dev;struct rntfs_file_data file;struct inode inode;struct folio folio[8];struct rntfs_buffered_batch batch;int current,saved;};
static void setup(struct lab*l,bool shadow,bool fast,bool enable_shadow,bool enable_fast){
 memset(l,0,sizeof(*l));standard_normal_contract_shadow=enable_shadow;standard_normal_contract_fast=enable_fast;
 l->profile.tp=8;l->profile.logical[0]=8*B;l->profile.id[0]=72;l->profile.seq[0]=3;
 l->mnt.profile=&l->profile;l->mnt.parser=&l->parser;l->mnt.census_valid=1;l->mnt.census_len=4096;
 l->mnt.census_current=&l->current;l->mnt.census_saved=&l->saved;l->mnt.typed_ready=true;l->mnt.typed_pin=&l->inode;
 l->mnt.standard_normal_shadow_requested=shadow;l->mnt.standard_normal_fast_requested=fast;
 l->mnt.standard_fast_volume_state_bytes=sizeof(struct parser);l->mnt.standard_fast_map_generation=1;atomic_init(&l->mnt.standard_fast_observed_error,0);
 l->dev.size=SWAP_VOLUME;l->sb.s_fs_info=&l->mnt;l->sb.s_bdev=&l->dev;l->sb.s_blocksize=B;
 l->inode.i_sb=&l->sb;l->inode.i_private=&l->file;l->inode.i_ino=72;l->inode.i_generation=3;l->inode.i_mode=S_IFREG|0644;l->inode.i_nlink=1;l->inode.size=8*B;
 l->file.parser=&l->parser;l->file.parser_bytes=sizeof(struct parser);
 for(size_t i=0;i<8;i++){l->mnt.native_origin[i]=((u64)i*3+100)*B;l->parser.map[i]=l->alternate.map[i]=l->mnt.native_origin[i];l->folio[i].pos=(u64)i*B;}
 l->batch.count=2;l->batch.capacity=8;l->batch.folios[0]=&l->folio[1];l->batch.folios[1]=&l->folio[6];l->batch.plan[0]=l->parser.map[1];l->batch.plan[1]=l->parser.map[6];
 origin_reads=parser_reads=checked_parser_reads=0;
}
static void open_fast(struct lab*l){setup(l,false,true,false,true);CHECK(!standard_session_allocate(&l->sb));mutex_lock(&l->mnt.write_lock);CHECK(!standard_fast_write_admission(&l->inode));}
static void release(struct lab*l){if(l->mnt.standard_session_shadow){CHECK(!rnsg_pending(&l->mnt.standard_session_shadow->gate));standard_session_shutdown(&l->mnt);}mutex_unlock(&l->mnt.write_lock);standard_session_free(&l->mnt);CHECK(!l->mnt.standard_session_shadow&&!warns);}
static int prepare(struct lab*l,bool first){int p=first?0:standard_session_predict(&l->inode,&l->batch);int d=standard_fast_census_decision(&l->inode,p);CHECK(d==(first?0:1));return standard_session_after_oracle(&l->inode,&l->batch,p);}
static void complete(struct lab*l){CHECK(!standard_session_sink_check(&l->mnt,&l->batch));CHECK(!standard_session_io_done(&l->mnt,0));CHECK(!standard_session_fence_start(&l->mnt));CHECK(!standard_session_fence_done(&l->mnt,0));CHECK(!standard_session_publish(&l->mnt));}
static void optin(void){struct lab l;setup(&l,false,false,false,true);CHECK(!standard_session_allocate(&l.sb)&&!l.mnt.standard_session_shadow);mutex_lock(&l.mnt.write_lock);release(&l);
 setup(&l,false,true,false,false);CHECK(standard_session_allocate(&l.sb)==-EOPNOTSUPP);setup(&l,true,true,true,true);CHECK(standard_session_allocate(&l.sb)==-EOPNOTSUPP);}
static void repeated(void){struct lab l;open_fast(&l);for(unsigned i=0;i<128;i++){CHECK(!prepare(&l,!i));CHECK(!standard_session_sink_check(&l.mnt,&l.batch));CHECK(!rnsg_fast_can_omit(&l.mnt.standard_session_shadow->fast_cert,&l.mnt.standard_session_shadow->gate,&l.mnt.standard_session_shadow->fast_cert.id,false));complete(&l);CHECK(!standard_fast_write_admission(&l.inode));}
 struct standard_session_shadow*s=l.mnt.standard_session_shadow;CHECK(s->initial_maps==1&&s->map_pages==8&&s->fast_full_census==1&&s->fast_omitted_census==127&&s->exact_compares==128&&s->gate.published==128&&checked_parser_reads==8);release(&l);}
static void identity_reject(unsigned variant){struct lab l;open_fast(&l);CHECK(!prepare(&l,true));complete(&l);struct standard_session_shadow*s=l.mnt.standard_session_shadow;
 switch(variant){
  case 0:l.mnt.typed_epoch=1;break;case 1:l.file.typed_epoch=1;break;case 2:l.mnt.typed_layout=1;break;
  case 3:l.inode.i_ino++;break;case 4:l.inode.i_generation++;break;case 5:l.file.parser=&l.alternate;break;
  case 6:l.file.parser_bytes--;break;case 7:l.mnt.standard_fast_volume_state_bytes--;break;case 8:l.mnt.standard_fast_map_generation++;break;
  case 9:l.mnt.census_current=&l.saved;break;case 10:l.mnt.census_len--;break;case 11:l.mnt.census_valid=0;break;
  case 12:l.mnt.typed_pending=&l;break;case 13:l.mnt.range_side[0]=1;break;case 14:l.inode.i_nlink=2;break;
  case 15:l.inode.size-=B;break;case 16:l.dev.ro=true;break;case 17:l.dev.size-=B;break;
  case 18:atomic_store(&l.mnt.standard_fast_observed_error,1);break;case 19:l.mnt.census_disabled=true;break;
  case 20:l.mnt.write_failed=true;break;case 21:l.mnt.redo_closing=true;break;case 22:l.mnt.parser=&l.alternate;break;
  default:CHECK(false);
 }
 CHECK(standard_fast_write_admission(&l.inode)<0);int p=standard_session_predict(&l.inode,&l.batch);CHECK(standard_fast_census_decision(&l.inode,p)<0&&s->fast_omitted_census==0);CHECK(standard_session_legacy_failure(&l.mnt,p,-EUCLEAN)==-EUCLEAN);CHECK(!s->fast_cert.valid&&s->gate.published==1&&s->gate.phase==RNSG_DEAD);CHECK(standard_session_sink_check(&l.mnt,&l.batch)==-EUCLEAN);release(&l);}
static void map_reject(unsigned variant){struct lab l;open_fast(&l);if(variant==0)l.parser.map[7]+=B;else if(variant==1)l.parser.map[7]=l.mnt.native_origin[7]=l.parser.map[2];else{CHECK(!prepare(&l,true));complete(&l);l.batch.plan[1]+=B;}
 int p=variant==2?standard_session_predict(&l.inode,&l.batch):0;CHECK(!p);CHECK(standard_fast_census_decision(&l.inode,p)==(variant==2?1:0));CHECK(standard_session_after_oracle(&l.inode,&l.batch,p)==-EUCLEAN);CHECK(l.mnt.standard_session_shadow->gate.published==(variant==2?1:0));CHECK(!l.mnt.standard_session_shadow->fast_cert.valid);release(&l);}
static void failure(unsigned variant){struct lab l;open_fast(&l);CHECK(!prepare(&l,true));struct standard_session_shadow*s=l.mnt.standard_session_shadow;CHECK(!standard_session_sink_check(&l.mnt,&l.batch));CHECK(standard_fast_census_decision(&l.inode,0)<0); /* pending may not omit */
 if(variant==0){CHECK(standard_session_io_done(&l.mnt,-EIO)==-EIO);}
 else if(variant==1){CHECK(!standard_session_io_done(&l.mnt,0)&&!standard_session_fence_start(&l.mnt));CHECK(standard_session_fence_done(&l.mnt,-EIO)==-EIO);}
 else if(variant==2){standard_session_latch(&l.mnt);CHECK(rnsg_pending(&s->gate));CHECK(standard_session_io_done(&l.mnt,0)==-ECANCELED);}
 else if(variant==3){CHECK(!standard_session_io_done(&l.mnt,0)&&!standard_session_fence_start(&l.mnt));standard_session_latch(&l.mnt);CHECK(rnsg_pending(&s->gate));CHECK(standard_session_fence_done(&l.mnt,0)==-ECANCELED);}
 else if(variant==4){atomic_store(&l.mnt.standard_fast_observed_error,1);CHECK(standard_session_sink_check(&l.mnt,&l.batch)<0);CHECK(standard_session_io_done(&l.mnt,-EUCLEAN)==-EUCLEAN);}
 else if(variant==5){CHECK(!standard_session_io_done(&l.mnt,0)&&!standard_session_fence_start(&l.mnt)&&!standard_session_fence_done(&l.mnt,0));atomic_store(&l.mnt.standard_fast_observed_error,1);}
 CHECK(standard_session_publish(&l.mnt)<0);standard_session_latch(&l.mnt);CHECK(!s->gate.published&&!rnsg_pending(&s->gate)&&!s->fast_cert.valid&&!rnsg_fast_can_omit(&s->fast_cert,&s->gate,&s->fast_cert.id,false));release(&l);}
int main(void){optin();repeated();for(unsigned i=0;i<23;i++)identity_reject(i);for(unsigned i=0;i<3;i++)map_reject(i);for(unsigned i=0;i<6;i++)failure(i);puts("PASS exact host adapter (mocked legacy/native inputs): 128 checked publications, 1 full census + 127 conditional omissions, 23 identity/error rejects, 3 map rejects, 6 in-flight IO/fence/revoke/error rejects; no false ACK");return 0;}

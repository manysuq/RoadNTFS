/* SPDX-License-Identifier: GPL-2.0-only */
/* Standalone memory-only registration/expected ownership witness.
 * Not a kernel ABI, write sink, or Standard mount grant. Caller serializes
 * every operation with one old-style lock. No storage writes in this layer. */
#ifndef ST2_OWNER_H
#define ST2_OWNER_H
#include <stddef.h>
#include <stdint.h>
enum { P=4096, R=1024, N=2, RUNS=32, READS=96, UNION=194,
       PAGES=4096, VOLUME=32767, VERSION=1, MAGIC=0x53543252 };
enum phase { DIRTY=1,TIMES=2,CLEAN=3 };
enum state { EMPTY,READY,DIRTY_READY,CLOSED,FAILED };
enum err { INVALID=-1,CONFLICT=-2,MISMATCH=-3,BUSY=-4,ERROR=-5,UNSUPPORTED=-6 };
struct run { uint32_t vcn,lcn,n; };
struct target {
    uint64_t ino,parent,bytes;
    uint32_t seq,parent_seq,file_group,parent_group,leaf,root_leaf;
    uint32_t data_id,leaf_id,nruns,nreads;
    struct run runs[RUNS]; uint32_t reads[READS];
};
struct grant {
    uint32_t magic,version,flags,reserved,clusters,cluster_size,record_size;
    uint64_t volume_serial;
    uint32_t targets,ncommon,guard[2],common[READS];
    struct target t[N];
};
/* Supplied by separate native census, never by the claimed grant.
 * name: 0 unnamed, 1 exact $I30, 2 other; used: boolean. */
struct allocation { uint32_t ino,type,id,name,used; };
struct facts { struct grant shape; const struct allocation *alloc; size_t count; };
typedef int (*read_fn)(void *,uint32_t,uint8_t[P]);
struct read { read_fn fn; void *ctx; };
struct stamp { uint64_t rank,ticks; };
struct local {
    uint64_t pin,last_rank,published_rank,published_ticks;
    struct stamp mark[PAGES];
};
struct page { uint32_t lcn; uint8_t readers,writer,role,bytes[P]; };
struct pair { uint64_t rank,ticks; uint32_t phase,target,lcn[2]; uint8_t after[2][P]; };
struct pending {
    uint64_t token,pin,rank,ticks;
    uint32_t phase,target,count,index[2],batch[PAGES];
    struct pair pair;
};
/* Host test seam ONLY. Does not confer device I/O proof. Existing checked
 * sink, independent native producer and errseq are mandatory in runtime. */
struct checked { unsigned members,completed,predecessor,fence,readback,errseq; };
struct owner {
    struct grant grant; struct local local[N]; uint64_t last_token;
    uint32_t count,state; struct page pages[UNION]; struct pending active;
};
int admit(struct owner *,const struct grant *,const struct facts *,struct read,struct read);
int pin(struct owner *,uint64_t,uint32_t,uint64_t,uint64_t,unsigned *);
int map(struct owner *,unsigned,uint64_t,uint32_t,uint32_t);
int mark(struct owner *,unsigned,uint64_t,uint64_t,uint32_t,uint32_t);
int prepare(struct owner *,unsigned,unsigned,uint64_t,const uint32_t *,size_t,
            const struct pair *,const struct pair *,struct read,uint64_t *);
int publish(struct owner *,unsigned,unsigned,uint64_t,uint64_t,struct checked,struct read);
void poison(struct owner *);
#endif

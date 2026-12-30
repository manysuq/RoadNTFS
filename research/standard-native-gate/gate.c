/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include "gate.h"
#include <errno.h>
#include <fcntl.h>
#include <stdatomic.h>
#include <stdlib.h>
#include <string.h>
#include <sys/random.h>
#include <sys/stat.h>
#include <time.h>
#include <unistd.h>

struct backing {
    pthread_mutex_t lock; /* controller lifecycle only */
    int fd;
    bool gate_live;
};
struct plan {
    unsigned count, mask;
    struct write_spec entries[MAX_PLAN];
};
/* All mutable authority and completion state is protected by this mutex.
 * Never hold it while scanning, pwrite(), fsync(), or waiting at a hook. */
struct gate {
    pthread_mutex_t lock;
    struct backing *b;
    enum contract contract;
    enum phase phase;
    struct incarnation instance;
    uint64_t generation, scan_counter, lease_counter;
    struct certificate cert;
    struct lease_token lease;
    bool certified, exhausted, fence_pending;
    unsigned submitted, inflight, complete, unknown;
    struct plan *plan;
    struct stats stats;
};
static _Atomic uint64_t next_instance=1;
static void check_pthread(int r) { if (r) abort(); }

size_t data_offset(unsigned slot)
{
    return slot < DATA_SLOTS ? (2u+3u*slot)*PAGE_BYTES : IMAGE_BYTES;
}

void fixture_reference(uint8_t out[IMAGE_BYTES])
{
    for (size_t i=0;i<IMAGE_BYTES;i++)
        out[i]=(uint8_t)((i*131u)^(i>>3)^(i>>12)^0x69u);
    for (unsigned i=0;i<DATA_SLOTS;i++) memset(out+data_offset(i),0,PAGE_BYTES);
}

struct backing *backing_new(void)
{
    /* No caller-provided path, disk, fd, existing image or mount. */
    char path[]="/tmp/roadntfs-native-gate-XXXXXX";
    struct backing *b=calloc(1,sizeof(*b));
    uint8_t *image=malloc(IMAGE_BYTES);
    int fd=-1;
    struct stat st;
    if (!b || !image) goto fail;
    fd=mkostemp(path,O_CLOEXEC);
    if (fd<0) goto fail;
    if (unlink(path)<0) { close(fd); fd=-1; goto fail; }
    int fdflags=fcntl(fd,F_GETFD);
    if (fstat(fd,&st)<0 || !S_ISREG(st.st_mode) || st.st_nlink!=0 ||
        fdflags<0 || !(fdflags&FD_CLOEXEC)) goto fail;
    fixture_reference(image);
    if (pwrite(fd,image,IMAGE_BYTES,0)!=IMAGE_BYTES || fsync(fd)<0) goto fail;
    if (pthread_mutex_init(&b->lock,NULL)) goto fail;
    b->fd=fd;
    free(image);
    return b;
fail:
    if (fd>=0) close(fd);
    free(b); free(image);
    return NULL;
}
int backing_destroy(struct backing *b)
{
    if (!b) return EINVAL;
    check_pthread(pthread_mutex_lock(&b->lock));
    if (b->gate_live) { check_pthread(pthread_mutex_unlock(&b->lock)); return EBUSY; }
    check_pthread(pthread_mutex_unlock(&b->lock));
    close(b->fd);
    check_pthread(pthread_mutex_destroy(&b->lock));
    free(b);
    return 0;
}
int backing_snapshot(struct backing *b, uint8_t out[IMAGE_BYTES])
{
    return pread(b->fd,out,IMAGE_BYTES,0)==IMAGE_BYTES ? 0 : EIO;
}

static bool new_instance(struct incarnation *id)
{
    uint64_t old=atomic_load(&next_instance);
    for (;;) {
        if (old==UINT64_MAX) return false;
        if (atomic_compare_exchange_weak(&next_instance,&old,old+1)) break;
    }
    id->serial=old;
    id->pid=(uint64_t)getpid();
    size_t read=0;
    while (read<sizeof(id->random)) {
        ssize_t n=getrandom((uint8_t *)id->random+read,sizeof(id->random)-read,0);
        if (n<0 && errno==EINTR) continue;
        if (n<=0) return false;
        read+=(size_t)n;
    }
    return true;
}
static bool same_instance(struct incarnation a, struct incarnation b)
{
    return a.random[0]==b.random[0] && a.random[1]==b.random[1] &&
        a.pid==b.pid && a.serial==b.serial;
}
struct gate *gate_open(struct backing *b, enum contract contract)
{
    if (!b || (contract!=PRIVATE_MEDIATED && contract!=NORMAL_MOUNT_ASSUMPTION)) return NULL;
    struct gate *g=calloc(1,sizeof(*g));
    if (!g) return NULL;
    if (!new_instance(&g->instance)) { free(g); return NULL; }
    if (pthread_mutex_init(&g->lock,NULL)) { free(g); return NULL; }
    check_pthread(pthread_mutex_lock(&b->lock));
    if (b->gate_live) {
        check_pthread(pthread_mutex_unlock(&b->lock));
        check_pthread(pthread_mutex_destroy(&g->lock));
        free(g); return NULL;
    }
    b->gate_live=true;
    check_pthread(pthread_mutex_unlock(&b->lock));
    g->b=b; g->contract=contract; g->phase=IDLE;
    return g;
}

static void invalidate_locked(struct gate *g)
{
    g->certified=false;
    g->stats.invalidations++;
    if (g->generation<UINT64_MAX) ++g->generation;
    if (g->generation==UINT64_MAX) g->exhausted=true;
}
static void release_plan_locked(struct gate *g)
{
    if (g->inflight || g->fence_pending) abort();
    free(g->plan);
    g->plan=NULL; g->submitted=g->complete=0; g->phase=IDLE;
}
static void maybe_drain_locked(struct gate *g)
{
    if (g->phase==DRAIN && !g->inflight && !g->fence_pending) release_plan_locked(g);
}
static void revoke_locked(struct gate *g)
{
    invalidate_locked(g);
    /* QUALIFY owns the scan phase until its actual lower reads return.
     * IDLE may still own pending unknown writes; their count is separate. */
    if (g->phase!=IDLE && g->phase!=QUALIFY) {
        g->phase=DRAIN;
        maybe_drain_locked(g);
    }
}
int gate_revoke(struct gate *g)
{
    check_pthread(pthread_mutex_lock(&g->lock));
    revoke_locked(g);
    check_pthread(pthread_mutex_unlock(&g->lock));
    return 0;
}
int gate_close(struct gate *g)
{
    /* The trusted host controller must have joined/quiesced callers. */
    check_pthread(pthread_mutex_lock(&g->lock));
    if (g->unknown || g->inflight || g->fence_pending || g->phase==QUALIFY) {
        check_pthread(pthread_mutex_unlock(&g->lock)); return EBUSY;
    }
    revoke_locked(g);
    if (g->phase!=IDLE || g->plan) abort();
    check_pthread(pthread_mutex_unlock(&g->lock));
    check_pthread(pthread_mutex_lock(&g->b->lock));
    if (!g->b->gate_live) abort();
    g->b->gate_live=false;
    check_pthread(pthread_mutex_unlock(&g->b->lock));
    check_pthread(pthread_mutex_destroy(&g->lock));
    free(g);
    return 0;
}
static int reject_locked(struct gate *g,int err)
{
    g->stats.rejected++;
    check_pthread(pthread_mutex_unlock(&g->lock));
    return err;
}

void barrier_init(struct barrier *b)
{
    *b=(struct barrier){0};
    check_pthread(pthread_mutex_init(&b->lock,NULL));
    check_pthread(pthread_cond_init(&b->cv,NULL));
}
static void wait_true(struct barrier *b,const bool *value)
{
    struct timespec deadline;
    if (clock_gettime(CLOCK_REALTIME,&deadline)) abort();
    deadline.tv_sec+=10;
    while (!*value) check_pthread(pthread_cond_timedwait(&b->cv,&b->lock,&deadline));
}
static void lower_barrier(const struct io_hook *hook)
{
    if (!hook || !hook->barrier) return;
    struct barrier *b=hook->barrier;
    check_pthread(pthread_mutex_lock(&b->lock));
    b->entered=true;
    check_pthread(pthread_cond_broadcast(&b->cv));
    wait_true(b,&b->released);
    check_pthread(pthread_mutex_unlock(&b->lock));
}
void barrier_wait_entered(struct barrier *b)
{
    check_pthread(pthread_mutex_lock(&b->lock));
    wait_true(b,&b->entered);
    check_pthread(pthread_mutex_unlock(&b->lock));
}
void barrier_release(struct barrier *b)
{
    check_pthread(pthread_mutex_lock(&b->lock));
    b->released=true;
    check_pthread(pthread_cond_broadcast(&b->cv));
    check_pthread(pthread_mutex_unlock(&b->lock));
}
void barrier_destroy(struct barrier *b)
{
    check_pthread(pthread_cond_destroy(&b->cv));
    check_pthread(pthread_mutex_destroy(&b->lock));
}

static int scan_protected(struct gate *g,uint64_t *read_bytes)
{
    uint8_t *reference=malloc(IMAGE_BYTES), *buf=malloc(64*1024);
    int result=0;
    *read_bytes=0;
    if (!reference || !buf) { result=ENOMEM; goto out; }
    fixture_reference(reference);
    size_t offset=0;
    /* All protected bytes, exactly, excluding immutable known DATA pages. */
    for (unsigned p=0;p<=DATA_SLOTS;p++) {
        const size_t end=p<DATA_SLOTS ? data_offset(p) : IMAGE_BYTES;
        while (offset<end) {
            size_t n=end-offset;
            if (n>64*1024) n=64*1024;
            ssize_t got=pread(g->b->fd,buf,n,(off_t)offset);
            if (got>0) *read_bytes+=(uint64_t)got;
            if (got!=(ssize_t)n) { result=EIO; goto out; }
            if (memcmp(reference+offset,buf,n)) { result=EUCLEAN; goto out; }
            offset+=n;
        }
        if (p<DATA_SLOTS) offset=end+PAGE_BYTES;
    }
out:
    free(reference); free(buf);
    return result;
}
int gate_qualify(struct gate *g,struct certificate *out,const struct io_hook *hook)
{
    if (!out) return EINVAL;
    *out=(struct certificate){0};
    check_pthread(pthread_mutex_lock(&g->lock));
    if (g->phase!=IDLE || g->unknown) return reject_locked(g,EBUSY);
    if (g->exhausted || g->scan_counter==UINT64_MAX) return reject_locked(g,EOVERFLOW);
    g->certified=false; g->phase=QUALIFY; g->stats.scan_starts++;
    uint64_t epoch=g->generation, scan=++g->scan_counter;
    check_pthread(pthread_mutex_unlock(&g->lock));

    lower_barrier(hook); /* intentionally outside authority lock */
    uint64_t bytes;
    int err=scan_protected(g,&bytes);

    check_pthread(pthread_mutex_lock(&g->lock));
    if (g->phase!=QUALIFY) abort();
    g->stats.scan_bytes+=bytes;
    if (g->generation!=epoch || g->exhausted) err=ECANCELED;
    if (!err) {
        g->cert=(struct certificate){g->instance,epoch,scan};
        g->certified=true;
        g->stats.valid_scans++;
        *out=g->cert;
    }
    g->phase=IDLE;
    check_pthread(pthread_mutex_unlock(&g->lock));
    return err;
}
static bool cert_valid_locked(struct gate *g,struct certificate cert)
{
    return g->certified && !g->exhausted && same_instance(cert.instance,g->instance)
        && cert.generation==g->generation && cert.scan==g->cert.scan;
}
static bool lease_valid_locked(struct gate *g,struct lease_token token)
{
    return g->plan && cert_valid_locked(g,(struct certificate){
        token.instance, token.generation, token.scan}) && token.lease==g->lease.lease;
}
int gate_begin(struct gate *g,struct certificate cert,const struct write_spec *spec,
               unsigned count,struct lease_token *out)
{
    if (!out) return EINVAL;
    *out=(struct lease_token){0};
    if (!spec || !count || count>MAX_PLAN) return EINVAL;
    /* Copy immutable owner plan before acquiring the admission lock.
     * The caller must not concurrently mutate its own input memory during this call.
     * Range identity is an index into the already qualified fixed DATA map. */
    struct plan *p=calloc(1,sizeof(*p));
    if (!p) return ENOMEM;
    p->count=count; p->mask=(1u<<count)-1;
    unsigned seen=0;
    for (unsigned i=0;i<count;i++) {
        p->entries[i]=spec[i];
        unsigned slot=p->entries[i].data_slot;
        if (slot>=DATA_SLOTS || (seen&(1u<<slot))) { free(p); return EINVAL; }
        seen|=1u<<slot;
    }
    check_pthread(pthread_mutex_lock(&g->lock));
    g->stats.authority_checks++;
    int err=0;
    if (g->phase!=IDLE || g->unknown) err=EBUSY;
    else if (!cert_valid_locked(g,cert)) err=ESTALE;
    else if (g->lease_counter==UINT64_MAX) err=EOVERFLOW;
    if (err) { free(p); return reject_locked(g,err); }
    g->lease=(struct lease_token){g->instance,cert.generation,cert.scan,++g->lease_counter};
    g->phase=OWNER; g->plan=p; g->submitted=g->inflight=g->complete=0;
    *out=g->lease;
    check_pthread(pthread_mutex_unlock(&g->lock));
    return 0;
}
static enum fault fault_of(const struct io_hook *h) {return h?h->fault:NO_FAULT;}

int gate_write(struct gate *g,struct lease_token token,unsigned plan_slot,
               const struct io_hook *hook)
{
    check_pthread(pthread_mutex_lock(&g->lock));
    g->stats.authority_checks++;
    if (!lease_valid_locked(g,token)) return reject_locked(g,ESTALE);
    if (g->phase!=OWNER || plan_slot>=g->plan->count ||
        (g->submitted&(1u<<plan_slot))) {
        revoke_locked(g); return reject_locked(g,EINVAL);
    }
    unsigned bit=1u<<plan_slot;
    /* Pin the plan by the in-flight reservation before dropping the lock.
     * No mutable payload is exposed to the caller. */
    const struct write_spec *entry=&g->plan->entries[plan_slot];
    g->submitted|=bit; g->inflight|=bit; g->stats.owner_submits++;
    check_pthread(pthread_mutex_unlock(&g->lock));

    lower_barrier(hook);
    enum fault fault=fault_of(hook);
    bool actual=fault!=WRITE_EIO;
    int err=EIO;
    if (actual) {
        size_t len=fault==SHORT_WRITE?SECTOR_BYTES:PAGE_BYTES;
        ssize_t n=pwrite(g->b->fd,entry->bytes,len,(off_t)data_offset(entry->data_slot));
        if (n==PAGE_BYTES) err=0;
    }

    check_pthread(pthread_mutex_lock(&g->lock));
    if (!(g->inflight&bit)) abort();
    if (actual) ++g->stats.lower_writes;
    g->inflight&=~bit;
    if (!err && g->phase!=DRAIN) g->complete|=bit;
    bool cancelled=g->phase==DRAIN;
    if (err && !cancelled) revoke_locked(g);
    maybe_drain_locked(g);
    check_pthread(pthread_mutex_unlock(&g->lock));
    return err?err:(cancelled?ECANCELED:0);
}
int gate_flush(struct gate *g,struct lease_token token,const struct io_hook *hook)
{
    check_pthread(pthread_mutex_lock(&g->lock));
    g->stats.authority_checks++;
    if (!lease_valid_locked(g,token)) return reject_locked(g,ESTALE);
    if (g->phase!=OWNER) return reject_locked(g,EALREADY);
    if (g->inflight || g->complete!=g->plan->mask) {
        revoke_locked(g); return reject_locked(g,EIO);
    }
    g->phase=FENCE; g->fence_pending=true;
    check_pthread(pthread_mutex_unlock(&g->lock));

    lower_barrier(hook);
    bool actual=fault_of(hook)!=FLUSH_EIO;
    int err=actual && fsync(g->b->fd)==0 ? 0 : EIO;

    check_pthread(pthread_mutex_lock(&g->lock));
    if (actual) ++g->stats.lower_fsyncs;
    if (!g->fence_pending) abort();
    g->fence_pending=false;
    bool cancelled=g->phase==DRAIN;
    if (!err && !cancelled) g->phase=FENCED;
    else if (err && !cancelled) revoke_locked(g);
    maybe_drain_locked(g);
    check_pthread(pthread_mutex_unlock(&g->lock));
    return err?err:(cancelled?ECANCELED:0);
}
int gate_publish(struct gate *g,struct lease_token token)
{
    check_pthread(pthread_mutex_lock(&g->lock));
    g->stats.authority_checks++;
    if (!lease_valid_locked(g,token)) return reject_locked(g,ESTALE);
    if (g->phase!=FENCED) return reject_locked(g,EAGAIN);
    if (g->inflight || g->fence_pending || g->complete!=g->plan->mask) abort();
    ++g->stats.checked_acks;
    release_plan_locked(g);
    check_pthread(pthread_mutex_unlock(&g->lock));
    return 0;
}
static bool valid_range(size_t offset,size_t count)
{
    return count && count<=PAGE_BYTES && offset<IMAGE_BYTES && count<=IMAGE_BYTES-offset
        && offset%SECTOR_BYTES==0 && count%SECTOR_BYTES==0;
}
int gate_unknown_write(struct gate *g,size_t offset,const uint8_t *bytes,
                       size_t count,const struct io_hook *hook)
{
    if (!bytes || !valid_range(offset,count)) return EINVAL;
    /* Retain private immutable bytes even if caller changes its buffer after return. */
    uint8_t *buf=malloc(count);
    if (!buf) return ENOMEM;
    memcpy(buf,bytes,count);
    check_pthread(pthread_mutex_lock(&g->lock));
    if (g->phase!=IDLE || g->unknown>=MAX_PLAN) {
        free(buf); return reject_locked(g,EBUSY);
    }
    if (g->exhausted) { free(buf); return reject_locked(g,EOVERFLOW); }
    invalidate_locked(g); ++g->unknown; ++g->stats.external_submits;
    check_pthread(pthread_mutex_unlock(&g->lock));

    lower_barrier(hook);
    enum fault fault=fault_of(hook);
    bool actual=fault!=WRITE_EIO;
    int err=EIO;
    if (actual) {
        size_t len=fault==SHORT_WRITE && count>SECTOR_BYTES?SECTOR_BYTES:count;
        if (pwrite(g->b->fd,buf,len,(off_t)offset)==(ssize_t)count) err=0;
    }
    free(buf);
    check_pthread(pthread_mutex_lock(&g->lock));
    if (!g->unknown || g->phase!=IDLE) abort();
    if (actual) ++g->stats.lower_writes;
    --g->unknown;
    check_pthread(pthread_mutex_unlock(&g->lock));
    return err;
}
struct observation gate_observe(struct gate *g)
{
    check_pthread(pthread_mutex_lock(&g->lock));
    struct observation o={g->phase,g->generation,g->submitted,g->inflight,
        g->complete,g->unknown,g->certified,g->fence_pending,g->exhausted,g->stats};
    check_pthread(pthread_mutex_unlock(&g->lock));
    return o;
}
int test_violate_normal_contract(struct gate *g,size_t offset,const uint8_t *bytes,size_t count)
{
    /* Deliberate negative control on the NEW synthetic tempfile: bypass the
     * contract, emulate external raw mutation, show O(1) authority cannot know.
     * This routine is NOT present in a production or device interface. */
    if (g->contract!=NORMAL_MOUNT_ASSUMPTION || !bytes || !valid_range(offset,count)) return EPERM;
    return pwrite(g->b->fd,bytes,count,(off_t)offset)==(ssize_t)count?0:EIO;
}
int test_near_generation_exhaustion(struct gate *g)
{
    check_pthread(pthread_mutex_lock(&g->lock));
    if (g->phase!=IDLE || g->unknown || g->certified || g->generation!=0)
        return reject_locked(g,EBUSY);
    g->generation=UINT64_MAX-1;
    check_pthread(pthread_mutex_unlock(&g->lock));
    return 0;
}

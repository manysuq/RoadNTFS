/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include "gate.h"
#include <errno.h>
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/wait.h>
#include <unistd.h>

#define CHECK(x) do { if (!(x)) { fprintf(stderr,"FAIL %s:%d: %s\n",__FILE__,__LINE__,#x); exit(1); } } while(0)
struct lab { struct backing *b; struct gate *g; uint8_t *expected; };
static unsigned cases, counterexamples;
static uint64_t publications;
static struct lab fresh(enum contract mode)
{
    struct lab l={0};
    l.b=backing_new(); CHECK(l.b);
    l.g=gate_open(l.b,mode); CHECK(l.g);
    CHECK(!gate_open(l.b,mode)); /* no two controller gates on one object */
    l.expected=malloc(IMAGE_BYTES); CHECK(l.expected);
    fixture_reference(l.expected);
    return l;
}
static void compare(struct lab *l)
{
    uint8_t *actual=malloc(IMAGE_BYTES); CHECK(actual);
    CHECK(backing_snapshot(l->b,actual)==0);
    CHECK(memcmp(actual,l->expected,IMAGE_BYTES)==0);
    free(actual);
}
static void record(const char *name,struct gate *g,bool expected_counterexample)
{
    struct observation o=gate_observe(g);
    CHECK(o.phase==IDLE && !o.inflight && !o.fence_pending && !o.unknown);
    printf("PASS %s scans=%" PRIu64 " valid=%" PRIu64 " scan_bytes=%" PRIu64
           " authority=%" PRIu64 " submits=%" PRIu64 " pwrite=%" PRIu64
           " fsync=%" PRIu64 " ack=%" PRIu64 " invalidations=%" PRIu64
           " rejected=%" PRIu64 " counterexample=%u\n",name,o.stats.scan_starts,
           o.stats.valid_scans,o.stats.scan_bytes,o.stats.authority_checks,
           o.stats.owner_submits,o.stats.lower_writes,o.stats.lower_fsyncs,
           o.stats.checked_acks,o.stats.invalidations,o.stats.rejected,
           expected_counterexample?1u:0u);
    cases++; publications+=o.stats.checked_acks;
    if (expected_counterexample) counterexamples++;
}
static void finish(const char *name,struct lab *l,bool counterexample)
{
    compare(l);
    record(name,l->g,counterexample);
    CHECK(gate_close(l->g)==0);
    CHECK(backing_destroy(l->b)==0);
    free(l->expected);
}
static struct certificate qualify(struct gate *g)
{
    struct certificate c;
    CHECK(gate_qualify(g,&c,NULL)==0);
    return c;
}
static void specs(struct write_spec s[2],unsigned a,unsigned b,uint8_t v)
{
    s[0].data_slot=a; memset(s[0].bytes,v,PAGE_BYTES);
    s[1].data_slot=b; memset(s[1].bytes,v^0xd3,PAGE_BYTES);
}
static struct lease_token begin(struct gate *g,struct certificate c,struct write_spec s[2])
{
    struct lease_token t;
    CHECK(gate_begin(g,c,s,2,&t)==0);
    return t;
}
static void expect_spec(struct lab *l,const struct write_spec *s,size_t count)
{
    memcpy(l->expected+data_offset(s->data_slot),s->bytes,count);
}
static void full_pair(struct lab *l,struct lease_token t,struct write_spec s[2])
{
    CHECK(gate_write(l->g,t,0,NULL)==0);
    CHECK(gate_write(l->g,t,1,NULL)==0);
    expect_spec(l,s,PAGE_BYTES); expect_spec(l,s+1,PAGE_BYTES);
}
static void publish(struct gate *g,struct lease_token t)
{
    CHECK(gate_flush(g,t,NULL)==0);
    CHECK(gate_publish(g,t)==0);
}
static void amortized(enum contract mode,const char *name)
{
    struct lab l=fresh(mode);
    struct certificate c=qualify(l.g);
    struct lease_token stale={0};
    for (unsigned i=0;i<128;i++) {
        struct write_spec s[2],saved[2];
        specs(s,i%DATA_SLOTS,(i+3)%DATA_SLOTS,(uint8_t)(i+0x34));
        memcpy(saved,s,sizeof(saved));
        struct lease_token t=begin(l.g,c,s);
        /* Caller edits inputs after begin: retained plan remains the original. */
        memset(s,0xff,sizeof(s));
        CHECK(gate_write(l.g,t,1,NULL)==0);
        CHECK(gate_write(l.g,t,0,NULL)==0);
        expect_spec(&l,saved,PAGE_BYTES);
        expect_spec(&l,saved+1,PAGE_BYTES);
        publish(l.g,t);
        stale=t;
    }
    struct observation o=gate_observe(l.g);
    CHECK(o.stats.scan_starts==1 && o.stats.valid_scans==1);
    CHECK(o.stats.scan_bytes==IMAGE_BYTES-DATA_SLOTS*PAGE_BYTES);
    CHECK(o.stats.authority_checks==128*5 && o.stats.owner_submits==256 &&
          o.stats.lower_writes==256 && o.stats.lower_fsyncs==128 &&
          o.stats.checked_acks==128 && o.stats.invalidations==0);
    CHECK(gate_publish(l.g,stale)==ESTALE);
    finish(name,&l,false);
}
enum operation { DO_WRITE,DO_FLUSH,DO_UNKNOWN,DO_SCAN };
struct job {
    enum operation op;
    struct gate *g;
    struct lease_token token;
    unsigned plan_slot;
    struct io_hook hook;
    int result;
    size_t offset;
    uint8_t bytes[PAGE_BYTES];
    struct certificate cert;
};
static void *run(void *arg)
{
    struct job *j=arg;
    switch (j->op) {
    case DO_WRITE: j->result=gate_write(j->g,j->token,j->plan_slot,&j->hook); break;
    case DO_FLUSH: j->result=gate_flush(j->g,j->token,&j->hook); break;
    case DO_UNKNOWN: j->result=gate_unknown_write(j->g,j->offset,j->bytes,PAGE_BYTES,&j->hook); break;
    case DO_SCAN: j->result=gate_qualify(j->g,&j->cert,&j->hook); break;
    }
    return NULL;
}
static pthread_t start(struct job *j,struct barrier *b)
{
    pthread_t th;
    barrier_init(b); j->hook.barrier=b;
    CHECK(pthread_create(&th,NULL,run,j)==0);
    barrier_wait_entered(b);
    return th;
}
static void complete(pthread_t th,struct barrier *b,struct job *j,int expected)
{
    barrier_release(b);
    CHECK(pthread_join(th,NULL)==0);
    CHECK(j->result==expected);
    barrier_destroy(b);
}
static void check_busy(struct gate *g)
{
    uint8_t bytes[PAGE_BYTES]={0};
    struct certificate c;
    CHECK(gate_unknown_write(g,0,bytes,PAGE_BYTES,NULL)==EBUSY);
    CHECK(gate_qualify(g,&c,NULL)==EBUSY);
}
static void concurrent_success(void)
{
    struct lab l=fresh(PRIVATE_MEDIATED);
    struct certificate c=qualify(l.g);
    struct write_spec s[2]; specs(s,1,6,0xa9);
    struct lease_token t=begin(l.g,c,s);
    struct barrier a,b,f;
    struct job j={.op=DO_WRITE,.g=l.g,.token=t,.plan_slot=0},
               k={.op=DO_WRITE,.g=l.g,.token=t,.plan_slot=1},
               fl={.op=DO_FLUSH,.g=l.g,.token=t};
    pthread_t ja=start(&j,&a),kb=start(&k,&b);
    CHECK(gate_observe(l.g).inflight==3);
    uint8_t forbidden[PAGE_BYTES]={0};
    CHECK(test_violate_normal_contract(l.g,0,forbidden,PAGE_BYTES)==EPERM);
    check_busy(l.g);
    CHECK(gate_publish(l.g,t)==EAGAIN);
    complete(kb,&b,&k,0);
    CHECK(gate_observe(l.g).inflight==1 && gate_observe(l.g).complete==2);
    complete(ja,&a,&j,0);
    expect_spec(&l,s,PAGE_BYTES); expect_spec(&l,s+1,PAGE_BYTES);
    CHECK(gate_observe(l.g).complete==3);
    pthread_t tf=start(&fl,&f);
    CHECK(gate_observe(l.g).phase==FENCE);
    /* These calls return while the actual fsync worker is held at the lower
       barrier: no authority mutex is held across lower I/O. */
    check_busy(l.g);
    CHECK(gate_publish(l.g,t)==EAGAIN);
    complete(tf,&f,&fl,0);
    CHECK(gate_observe(l.g).phase==FENCED);
    check_busy(l.g);
    CHECK(gate_publish(l.g,t)==0);
    CHECK(gate_observe(l.g).stats.checked_acks==1);
    finish("concurrent_submits_and_checked_fence",&l,false);
}
static void revoke_writes(void)
{
    struct lab l=fresh(PRIVATE_MEDIATED);
    struct certificate c=qualify(l.g);
    struct write_spec s[2]; specs(s,0,7,0xa2);
    struct lease_token t=begin(l.g,c,s),unused;
    struct barrier a,b;
    struct job j={.op=DO_WRITE,.g=l.g,.token=t,.plan_slot=0},
               k={.op=DO_WRITE,.g=l.g,.token=t,.plan_slot=1};
    pthread_t ja=start(&j,&a),kb=start(&k,&b);
    CHECK(gate_revoke(l.g)==0);
    CHECK(gate_observe(l.g).phase==DRAIN && !gate_observe(l.g).certified);
    check_busy(l.g);
    CHECK(gate_begin(l.g,c,s,2,&unused)==EBUSY);
    CHECK(gate_publish(l.g,t)==ESTALE);
    complete(ja,&a,&j,ECANCELED);
    CHECK(gate_observe(l.g).phase==DRAIN && gate_observe(l.g).inflight==2);
    check_busy(l.g);
    complete(kb,&b,&k,ECANCELED);
    CHECK(gate_observe(l.g).phase==IDLE);
    expect_spec(&l,s,PAGE_BYTES); expect_spec(&l,s+1,PAGE_BYTES);
    CHECK(gate_begin(l.g,c,s,2,&unused)==ESTALE);
    CHECK(gate_flush(l.g,t,NULL)==ESTALE);
    CHECK(gate_observe(l.g).stats.checked_acks==0);
    finish("revocation_drains_both_lower_writes",&l,false);
}
static void revoke_fence(void)
{
    struct lab l=fresh(PRIVATE_MEDIATED);
    struct certificate c=qualify(l.g);
    struct write_spec s[2]; specs(s,0,4,0x33);
    struct lease_token t=begin(l.g,c,s);
    full_pair(&l,t,s);
    struct barrier b; struct job f={.op=DO_FLUSH,.g=l.g,.token=t};
    pthread_t th=start(&f,&b);
    CHECK(gate_revoke(l.g)==0);
    CHECK(gate_observe(l.g).phase==DRAIN && gate_observe(l.g).fence_pending);
    check_busy(l.g);
    CHECK(gate_publish(l.g,t)==ESTALE);
    complete(th,&b,&f,ECANCELED);
    CHECK(gate_observe(l.g).phase==IDLE && gate_observe(l.g).stats.checked_acks==0);
    finish("revocation_during_fsync_drains_before_reopen",&l,false);
}
static void external_race(bool protected_bytes)
{
    struct lab l=fresh(PRIVATE_MEDIATED);
    struct certificate c=qualify(l.g),other;
    struct write_spec s[2]; specs(s,0,1,0x55);
    struct lease_token t;
    struct barrier a,b; struct job j={.op=DO_UNKNOWN,.g=l.g,.offset=protected_bytes?0:data_offset(2)},
                                    k={.op=DO_UNKNOWN,.g=l.g,.offset=data_offset(4)};
    memset(j.bytes,0x31,sizeof(j.bytes));
    memset(k.bytes,0xff,sizeof(k.bytes));
    pthread_t ja=start(&j,&a),kb=start(&k,&b);
    struct observation o=gate_observe(l.g);
    CHECK(!o.certified && o.generation==c.generation+2 && o.unknown==2);
    CHECK(gate_qualify(l.g,&other,NULL)==EBUSY);
    CHECK(gate_begin(l.g,c,s,2,&t)==EBUSY);
    complete(kb,&b,&k,0);
    CHECK(gate_observe(l.g).unknown==1);
    CHECK(gate_qualify(l.g,&other,NULL)==EBUSY);
    complete(ja,&a,&j,0);
    memcpy(l.expected+j.offset,j.bytes,PAGE_BYTES);
    memcpy(l.expected+k.offset,k.bytes,PAGE_BYTES);
    CHECK(gate_begin(l.g,c,s,2,&t)==ESTALE);
    CHECK(gate_qualify(l.g,&other,NULL)==(protected_bytes?EUCLEAN:0));
    if (!protected_bytes) {
        CHECK(other.generation==c.generation+2);
        t=begin(l.g,other,s);
        full_pair(&l,t,s); publish(l.g,t);
    }
    CHECK(gate_observe(l.g).stats.checked_acks==(protected_bytes?0u:1u));
    finish(protected_bytes?"pending_unknown_protected_rejects_requalification":
           "pending_unknown_data_requires_fresh_qualification",&l,false);
}
static void failure_unknown(enum fault fault)
{
    struct lab l=fresh(PRIVATE_MEDIATED);
    struct certificate old=qualify(l.g),current;
    uint8_t bytes[PAGE_BYTES]; memset(bytes,0x3c,sizeof(bytes));
    struct io_hook h={fault,NULL};
    CHECK(gate_unknown_write(l.g,0,bytes,PAGE_BYTES,&h)==EIO);
    struct observation o=gate_observe(l.g);
    CHECK(o.generation==old.generation+1 && !o.certified && !o.unknown);
    struct write_spec s[2]; specs(s,1,2,0x63); struct lease_token t;
    CHECK(gate_begin(l.g,old,s,2,&t)==ESTALE);
    if (fault==SHORT_WRITE) memcpy(l.expected,bytes,SECTOR_BYTES);
    CHECK(gate_qualify(l.g,&current,NULL)==(fault==SHORT_WRITE?EUCLEAN:0));
    CHECK(gate_observe(l.g).stats.checked_acks==0);
    finish(fault==SHORT_WRITE?"unknown_short_write_invalidates_and_corrupts_protected":
           "unknown_write_eio_invalidates_before_lower_submit",&l,false);
}
static void revoke_after_fence(void)
{
    struct lab l=fresh(PRIVATE_MEDIATED);
    struct certificate c=qualify(l.g);
    struct write_spec s[2]; specs(s,1,2,0x63);
    struct lease_token t=begin(l.g,c,s);
    full_pair(&l,t,s);
    CHECK(gate_flush(l.g,t,NULL)==0);
    CHECK(gate_observe(l.g).phase==FENCED && gate_observe(l.g).stats.checked_acks==0);
    CHECK(gate_revoke(l.g)==0);
    CHECK(gate_publish(l.g,t)==ESTALE && gate_observe(l.g).stats.checked_acks==0);
    finish("revocation_after_successful_fence_before_ack",&l,false);
}
static void fresh_scan_token(void)
{
    struct lab l=fresh(PRIVATE_MEDIATED);
    struct certificate old=qualify(l.g),current=qualify(l.g);
    CHECK(old.generation==current.generation && old.scan!=current.scan);
    struct write_spec s[2]; specs(s,1,2,0x63); struct lease_token t;
    CHECK(gate_begin(l.g,old,s,2,&t)==ESTALE);
    t=begin(l.g,current,s); full_pair(&l,t,s); publish(l.g,t);
    CHECK(gate_observe(l.g).stats.scan_starts==2 && gate_observe(l.g).stats.checked_acks==1);
    finish("superseded_scan_token_same_generation_reject",&l,false);
}
static void revoke_scan(void)
{
    struct lab l=fresh(PRIVATE_MEDIATED);
    struct barrier b; struct job j={.op=DO_SCAN,.g=l.g};
    pthread_t worker=start(&j,&b);
    CHECK(gate_observe(l.g).phase==QUALIFY);
    check_busy(l.g);
    CHECK(gate_revoke(l.g)==0);
    /* No release until lower scan returns, despite invalidation. */
    CHECK(gate_observe(l.g).phase==QUALIFY);
    check_busy(l.g);
    complete(worker,&b,&j,ECANCELED);
    CHECK(gate_observe(l.g).phase==IDLE && !gate_observe(l.g).certified);
    qualify(l.g);
    CHECK(gate_observe(l.g).stats.valid_scans==1);
    finish("revoked_qualification_keeps_scan_gate_closed",&l,false);
}
static void failure_write(enum fault fault)
{
    struct lab l=fresh(PRIVATE_MEDIATED);
    struct certificate c=qualify(l.g);
    struct write_spec s[2]; specs(s,3,7,0x65);
    struct lease_token t=begin(l.g,c,s);
    struct barrier a;
    struct job j={.op=DO_WRITE,.g=l.g,.token=t,.plan_slot=1};
    pthread_t ja=start(&j,&a);
    struct io_hook h={fault,NULL};
    CHECK(gate_write(l.g,t,0,&h)==EIO);
    CHECK(gate_observe(l.g).phase==DRAIN && gate_observe(l.g).inflight==2);
    CHECK(gate_publish(l.g,t)==ESTALE);
    check_busy(l.g);
    complete(ja,&a,&j,ECANCELED);
    expect_spec(&l,s+1,PAGE_BYTES);
    if (fault==SHORT_WRITE) expect_spec(&l,s,SECTOR_BYTES);
    CHECK(gate_observe(l.g).stats.checked_acks==0);
    finish(fault==SHORT_WRITE?"short_pwrite_drains_other_io":"write_eio_drains_other_io",&l,false);
}
static void failure_flush(void)
{
    struct lab l=fresh(PRIVATE_MEDIATED);
    struct certificate c=qualify(l.g);
    struct write_spec s[2]; specs(s,1,3,0x65);
    struct lease_token t=begin(l.g,c,s);
    full_pair(&l,t,s);
    struct io_hook h={FLUSH_EIO,NULL};
    CHECK(gate_flush(l.g,t,&h)==EIO);
    CHECK(gate_publish(l.g,t)==ESTALE && gate_flush(l.g,t,NULL)==ESTALE);
    CHECK(gate_observe(l.g).stats.checked_acks==0);
    finish("flush_eio_no_ack",&l,false);
}
static void invalid_slot_or_early_flush(bool early)
{
    struct lab l=fresh(PRIVATE_MEDIATED);
    struct certificate c=qualify(l.g);
    struct write_spec s[2]; specs(s,1,2,0xa0);
    struct lease_token t;
    struct write_spec invalid[2]; specs(invalid,3,3,0x10);
    CHECK(gate_begin(l.g,c,invalid,2,&t)==EINVAL);
    invalid[1].data_slot=DATA_SLOTS;
    CHECK(gate_begin(l.g,c,invalid,2,&t)==EINVAL);
    t=begin(l.g,c,s);
    CHECK(gate_write(l.g,t,0,NULL)==0);
    expect_spec(&l,s,PAGE_BYTES);
    CHECK((early?gate_flush(l.g,t,NULL):gate_write(l.g,t,0,NULL))==(early?EIO:EINVAL));
    CHECK(gate_publish(l.g,t)==ESTALE && gate_observe(l.g).stats.checked_acks==0);
    finish(early?"incomplete_flush_revokes":"duplicate_plan_slot_revokes",&l,false);
}
static void stale_tokens(void)
{
    struct lab l=fresh(PRIVATE_MEDIATED);
    struct certificate c=qualify(l.g);
    struct write_spec s[2]; specs(s,1,2,0x5e);
    struct lease_token t=begin(l.g,c,s);
    full_pair(&l,t,s); publish(l.g,t);
    struct lease_token fresh_token=begin(l.g,c,s);
    CHECK(gate_write(l.g,t,0,NULL)==ESTALE && gate_publish(l.g,t)==ESTALE);
    full_pair(&l,fresh_token,s); publish(l.g,fresh_token);
    CHECK(gate_revoke(l.g)==0);
    struct certificate next=qualify(l.g);
    CHECK(next.generation!=c.generation);
    CHECK(gate_begin(l.g,c,s,2,&fresh_token)==ESTALE);
    CHECK(gate_begin(l.g,next,s,2,&fresh_token)==0);
    full_pair(&l,fresh_token,s); publish(l.g,fresh_token);
    CHECK(gate_observe(l.g).stats.checked_acks==3);
    finish("stale_lease_and_certificate_reject",&l,false);
}
static void generation_exhaustion(void)
{
    struct lab l=fresh(PRIVATE_MEDIATED);
    CHECK(test_near_generation_exhaustion(l.g)==0);
    struct certificate c=qualify(l.g),unused;
    CHECK(c.generation==UINT64_MAX-1);
    uint8_t bytes[PAGE_BYTES]; memset(bytes,0x78,sizeof(bytes));
    CHECK(gate_unknown_write(l.g,data_offset(0),bytes,PAGE_BYTES,NULL)==0);
    memcpy(l.expected+data_offset(0),bytes,PAGE_BYTES);
    struct observation o=gate_observe(l.g);
    CHECK(o.exhausted && o.generation==UINT64_MAX && !o.certified);
    CHECK(gate_unknown_write(l.g,data_offset(1),bytes,PAGE_BYTES,NULL)==EOVERFLOW);
    CHECK(gate_qualify(l.g,&unused,NULL)==EOVERFLOW);
    CHECK(gate_revoke(l.g)==0 && gate_observe(l.g).generation==UINT64_MAX);
    struct write_spec s[2]; specs(s,1,2,0xa9); struct lease_token t;
    CHECK(gate_begin(l.g,c,s,2,&t)==ESTALE);
    finish("generation_exhaustion_no_wrap",&l,false);
}
static void normal_counterexample(void)
{
    struct lab l=fresh(NORMAL_MOUNT_ASSUMPTION);
    struct certificate c=qualify(l.g),unused;
    uint8_t bytes[PAGE_BYTES]; memset(bytes,0x02,sizeof(bytes));
    /* Only the lab's own synthetic backing; deliberately violate the normal
       mount contract and demonstrate why it is not a strict proof. */
    CHECK(test_violate_normal_contract(l.g,0,bytes,PAGE_BYTES)==0);
    memcpy(l.expected,bytes,PAGE_BYTES);
    struct write_spec s[2]; specs(s,1,2,0x53);
    struct lease_token t=begin(l.g,c,s);
    full_pair(&l,t,s); publish(l.g,t);
    CHECK(gate_observe(l.g).stats.checked_acks==1);
    CHECK(gate_qualify(l.g,&unused,NULL)==EUCLEAN);
    finish("counterexample_out_of_contract_unmediated_mutation",&l,true);
}
static void reopen_abandoned(void)
{
    struct lab l=fresh(PRIVATE_MEDIATED);
    struct certificate old=qualify(l.g);
    struct write_spec s[2]; specs(s,3,6,0xa7);
    struct lease_token stale=begin(l.g,old,s),t;
    CHECK(gate_write(l.g,stale,0,NULL)==0);
    expect_spec(&l,s,PAGE_BYTES);
    CHECK(gate_observe(l.g).stats.checked_acks==0);
    CHECK(gate_close(l.g)==0); compare(&l);
    l.g=gate_open(l.b,PRIVATE_MEDIATED); CHECK(l.g);
    CHECK(gate_begin(l.g,old,s,2,&t)==ESTALE);
    CHECK(gate_publish(l.g,stale)==ESTALE);
    struct certificate now=qualify(l.g);
    CHECK(gate_begin(l.g,old,s,2,&t)==ESTALE);
    CHECK(gate_observe(l.g).stats.scan_bytes==IMAGE_BYTES-DATA_SLOTS*PAGE_BYTES);
    t=begin(l.g,now,s); full_pair(&l,t,s); publish(l.g,t);
    finish("abandoned_session_reopen_full_admission",&l,false);
}
struct child_tokens { struct certificate c; struct lease_token t; };
static void crash_reopen(void)
{
    /* True abrupt child process termination, not a power cut. The trusted
       controller retains the synthetic file while no gate exists in parent;
       only one process owns write authority at a time. No socket is used. */
    struct lab l=fresh(PRIVATE_MEDIATED);
    CHECK(gate_close(l.g)==0); l.g=NULL;
    int fds[2]; CHECK(pipe(fds)==0);
    CHECK(fflush(NULL)==0); /* do not duplicate inherited stdout under sanitizer runtimes */
    pid_t pid=fork(); CHECK(pid>=0);
    if (pid==0) {
        close(fds[0]);
        struct gate *child=gate_open(l.b,PRIVATE_MEDIATED);
        if (!child) _exit(70);
        struct child_tokens tokens={0};
        struct write_spec s[2]; specs(s,2,5,0xa7);
        if (gate_qualify(child,&tokens.c,NULL) || gate_begin(child,tokens.c,s,2,&tokens.t)
            || gate_write(child,tokens.t,0,NULL)) _exit(71);
        if (write(fds[1],&tokens,sizeof(tokens))!=(ssize_t)sizeof(tokens)) _exit(72);
        /* No flush, publication, close, destructor, or persistent certificate. */
        _exit(47);
    }
    close(fds[1]);
    struct child_tokens old={0};
    size_t n=0;
    while (n<sizeof(old)) {
        ssize_t got=read(fds[0],(uint8_t *)&old+n,sizeof(old)-n);
        if (got<0 && errno==EINTR) continue;
        CHECK(got>0); n+=(size_t)got;
    }
    close(fds[0]);
    int status; CHECK(waitpid(pid,&status,0)==pid && WIFEXITED(status) && WEXITSTATUS(status)==47);
    struct write_spec s[2]; specs(s,2,5,0xa7);
    expect_spec(&l,s,PAGE_BYTES); compare(&l);
    l.g=gate_open(l.b,PRIVATE_MEDIATED); CHECK(l.g);
    /* The test pipe is only a negative replay probe of obsolete tokens. */
    struct lease_token t;
    CHECK(gate_begin(l.g,old.c,s,2,&t)==ESTALE);
    CHECK(gate_publish(l.g,old.t)==ESTALE);
    struct certificate c=qualify(l.g);
    CHECK(c.instance.pid!=(uint64_t)pid);
    CHECK(gate_begin(l.g,old.c,s,2,&t)==ESTALE);
    CHECK(gate_observe(l.g).stats.scan_bytes==IMAGE_BYTES-DATA_SLOTS*PAGE_BYTES);
    t=begin(l.g,c,s); full_pair(&l,t,s); publish(l.g,t);
    CHECK(gate_observe(l.g).stats.checked_acks==1);
    finish("abrupt_child_exit_reopen_requires_full_admission",&l,false);
}
int main(int argc,char **argv)
{
    bool skip_child=argc==2 && !strcmp(argv[1],"--skip-child");
    CHECK(argc==1 || skip_child);
    amortized(PRIVATE_MEDIATED,"amortized_private_mediated");
    amortized(NORMAL_MOUNT_ASSUMPTION,"amortized_normal_contract_if_obeyed");
    concurrent_success();
    revoke_writes(); revoke_fence();
    external_race(true); external_race(false);
    failure_unknown(WRITE_EIO); failure_unknown(SHORT_WRITE);
    revoke_after_fence(); fresh_scan_token(); revoke_scan();
    failure_write(WRITE_EIO); failure_write(SHORT_WRITE); failure_flush();
    invalid_slot_or_early_flush(false); invalid_slot_or_early_flush(true);
    stale_tokens(); generation_exhaustion();
    normal_counterexample();
    reopen_abandoned();
    if (skip_child) puts("SKIP abrupt_child_exit_reopen_requires_full_admission (not requested)");
    else crash_reopen();
    printf("SUMMARY cases=%u effect_ack=%" PRIu64 " expected_contract_counterexamples=%u\n",
           cases,publications,counterexamples);
    return 0;
}

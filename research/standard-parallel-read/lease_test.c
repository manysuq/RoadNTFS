/* SPDX-License-Identifier: GPL-2.0-only */
/* Actual host concurrency model of reader lease vs publisher, not kernel I/O. */
#define _GNU_SOURCE
#include <assert.h>
#include <pthread.h>
#include <sched.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#define N 4
struct state {
 pthread_rwlock_t lease;pthread_mutex_t state_lock,folio[N];pthread_barrier_t entered,release;
 unsigned acquired,released,submitted,completed,active,peak,acks,errors,epoch,closing;
 int fail_id,poison,close;atomic_int attempted,finished;int writer_rc;
};
struct arg{struct state *s;unsigned id;};
static void syncbar(pthread_barrier_t *b){int x=pthread_barrier_wait(b);assert(x==0||x==PTHREAD_BARRIER_SERIAL_THREAD);}
static void *read_one(void *ptr){
 struct arg *a=ptr;struct state*s=a->s;unsigned id=a->id,epoch;
 assert(!pthread_mutex_lock(&s->folio[id]));assert(!pthread_rwlock_rdlock(&s->lease));assert(!pthread_mutex_lock(&s->state_lock));
 assert(!s->closing&&!s->errors);s->acquired++;s->submitted++;s->active++;if(s->active>s->peak)s->peak=s->active;epoch=s->epoch;
 assert(!pthread_mutex_unlock(&s->state_lock));syncbar(&s->entered);syncbar(&s->release);
 /* Actual completion/error postcheck before releasing the lease. */
 assert(!pthread_mutex_lock(&s->state_lock));s->completed++;assert(s->active);s->active--;
 if((int)id==s->fail_id||epoch!=s->epoch||s->closing)s->errors=1;
 s->released++;
 assert(!pthread_mutex_unlock(&s->state_lock));assert(!pthread_rwlock_unlock(&s->lease));assert(!pthread_mutex_unlock(&s->folio[id]));return NULL;
}
static void *publish(void *ptr){
 struct state*s=ptr;atomic_store(&s->attempted,1);
 assert(!pthread_rwlock_wrlock(&s->lease));assert(!pthread_mutex_lock(&s->state_lock));
 assert(!s->active&&s->acquired==s->released&&s->submitted==s->completed);
 if(s->errors||s->closing)s->writer_rc=-1;
 else if(s->close){s->closing=1;s->writer_rc=0;}
 else {s->acks++;s->writer_rc=0;}
 assert(!pthread_mutex_unlock(&s->state_lock));assert(!pthread_rwlock_unlock(&s->lease));atomic_store(&s->finished,1);return NULL;
}
static void one(int fail,int poison,int close){
 struct state s={0};s.fail_id=fail;s.poison=poison;s.close=close;s.acks=1;s.epoch=7;
 assert(!pthread_rwlock_init(&s.lease,NULL));assert(!pthread_mutex_init(&s.state_lock,NULL));assert(!pthread_barrier_init(&s.entered,NULL,N+1));assert(!pthread_barrier_init(&s.release,NULL,N+1));
 pthread_t readers[N],writer;struct arg args[N];
 for(unsigned i=0;i<N;i++){assert(!pthread_mutex_init(&s.folio[i],NULL));args[i]=(struct arg){&s,i};assert(!pthread_create(&readers[i],NULL,read_one,&args[i]));}
 syncbar(&s.entered);assert(!pthread_create(&writer,NULL,publish,&s));
 while(!atomic_load(&s.attempted))sched_yield();
 assert(!pthread_mutex_lock(&s.state_lock));assert(s.active==N&&s.peak==N&&s.acks==1&&!atomic_load(&s.finished));
 /* Deliberate inconsistent identity negative, NOT a valid writer operation. */
 if(poison)s.epoch++;
 assert(!pthread_mutex_unlock(&s.state_lock));syncbar(&s.release);
 for(unsigned i=0;i<N;i++){assert(!pthread_join(readers[i],NULL));assert(!pthread_mutex_destroy(&s.folio[i]));}
 assert(!pthread_join(writer,NULL));assert(atomic_load(&s.finished));
 assert(s.acquired==N&&s.released==N&&s.submitted==N&&s.completed==N&&!s.active&&s.peak==N);
 if(fail>=0||poison){assert(s.errors&&s.writer_rc==-1&&s.acks==1&&!s.closing);}
 else if(close){assert(!s.errors&&!s.writer_rc&&s.acks==1&&s.closing);}
 else{assert(!s.errors&&!s.writer_rc&&s.acks==2&&!s.closing);}
 /* Closing and error are sticky on any later admission under the same gate. */
 assert(!pthread_rwlock_wrlock(&s.lease));assert(!pthread_mutex_lock(&s.state_lock));unsigned before=s.acks;
 if(!s.closing&&!s.errors)s.acks++;
 assert(s.acks==before+(!s.closing&&!s.errors));assert(!pthread_mutex_unlock(&s.state_lock));assert(!pthread_rwlock_unlock(&s.lease));
 assert(!pthread_barrier_destroy(&s.entered)&&!pthread_barrier_destroy(&s.release));assert(!pthread_mutex_destroy(&s.state_lock));assert(!pthread_rwlock_destroy(&s.lease));
}
int main(void){for(unsigned t=0;t<100;t++){one(-1,0,0);one(t%N,0,0);one(-1,1,0);one(-1,0,1);}puts("PARALLEL_READ_HOST_LEASE 400 actual concurrent cases PASS (model only)");}

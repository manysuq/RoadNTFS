/* SPDX-License-Identifier: GPL-2.0-only */
/* Actual host pthread model of joined read-only mount qualification; not kernel I/O. */
#include <assert.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
struct task {
 pthread_mutex_t lock;pthread_cond_t wake;
 int start,release,done,log_rc,observed_error;
 unsigned char private_log[4096];
};
static void *read_log(void *arg){
 struct task*t=arg;assert(!pthread_mutex_lock(&t->lock));t->start=1;assert(!pthread_cond_broadcast(&t->wake));
 while(!t->release){assert(!pthread_cond_wait(&t->wake,&t->lock));}
 assert(!pthread_mutex_unlock(&t->lock));
 memset(t->private_log,0xff,sizeof(t->private_log));assert(!pthread_mutex_lock(&t->lock));
 if(t->log_rc)t->observed_error=1;
 t->done=1;assert(!pthread_cond_broadcast(&t->wake));assert(!pthread_mutex_unlock(&t->lock));return NULL;
}
static void one(int log,int primary,int latch,int fallback){
 struct task t={0};unsigned char private_census[4096]={0};int rc,admitted=0,census=0;
 t.log_rc=log;assert(!pthread_mutex_init(&t.lock,NULL));assert(!pthread_cond_init(&t.wake,NULL));
 if(fallback){rc=log?log:primary;admitted=!rc;assert(!t.start&&!t.done&&!t.release);}
 else{
  pthread_t th;assert(!pthread_create(&th,NULL,read_log,&t));assert(!pthread_mutex_lock(&t.lock));
  while(!t.start)assert(!pthread_cond_wait(&t.wake,&t.lock));
  /* Complete primary while the private log worker is still blocked. */
  memset(private_census,0x24,sizeof(private_census));census=!primary;
  assert(!t.done&&!admitted);t.release=1;assert(!pthread_cond_broadcast(&t.wake));assert(!pthread_mutex_unlock(&t.lock));
  assert(!pthread_join(th,NULL));assert(t.done&&t.start&&t.release);
  rc=log?log:primary;if(!rc&&latch)rc=-5;
  if(rc)census=0;
  admitted=!rc&&census;
  for(unsigned i=0;i<sizeof(private_census);i++)assert(private_census[i]==0x24&&t.private_log[i]==0xff);
  assert(!!t.observed_error==!!log);
 }
 assert(admitted==(!log&&!primary&&(!latch||fallback)));
 assert(rc==(log?log:primary?primary:(!fallback&&latch)?-5:0));
 assert(!pthread_cond_destroy(&t.wake)&&!pthread_mutex_destroy(&t.lock));
}
int main(void){
 for(unsigned i=0;i<100;i++){
  one(0,0,0,0);one(-5,0,0,0);one(0,-117,0,0);one(-95,-117,0,0);one(0,0,1,0);one(0,0,0,1);one(-5,-117,0,1);
 }
 puts("MOUNT_PARALLEL_HOST_JOIN 700 concurrent/fallback cases PASS (model only)");
}

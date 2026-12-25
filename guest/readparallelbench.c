/* SPDX-License-Identifier: GPL-2.0-only */
/* Direct final ordinary concurrent readonly data benchmark, guest only. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>
#define MIB (1024UL*1024)
#define CHUNK (128UL*1024)
#define PAGE 4096UL
#define FILE_SIZE (64UL*MIB)
#define RANDOM_COUNT 4096UL
static void stop(int good){printf("READPARALLEL_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL %s errno=%d\n",label,errno);stop(0);}}
static void load(const char *p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static double now(void){struct timespec t;ck(!clock_gettime(CLOCK_MONOTONIC,&t),"clock_gettime");return t.tv_sec*1000+t.tv_nsec/1000000.0;}
static void drop(void){sync();int fd=open("/proc/sys/vm/drop_caches",O_WRONLY);ck(fd>=0&&write(fd,"3\n",2)==2,"drop guest cache");close(fd);}
static unsigned long long sectors(void){FILE*f=fopen("/sys/block/vda/stat","r");ck(f!=NULL,"guest block stats");unsigned long long a,b,c;ck(fscanf(f,"%llu %llu %llu",&a,&b,&c)==3,"block stat values");fclose(f);return c;}
static unsigned char expected(size_t off){return ((off/65536)*11+(off%65536)*37)%251;}
static size_t request_offset(size_t i,int random,unsigned rep){return random?((i*4093u+rep*19u)%16384u)*PAGE:i*CHUNK;}
static void wait_barrier(pthread_barrier_t *b){int rc=pthread_barrier_wait(b);ck(rc==0||rc==PTHREAD_BARRIER_SERIAL_THREAD,"thread barrier");}
struct job {pthread_barrier_t *ready,*start;size_t first,last;int random;unsigned rep;uint64_t total,sum;int error;};
static void *reader(void *arg){struct job*j=arg;int fd=open("/mnt/bench.bin",O_RDONLY);unsigned char *buf=malloc(CHUNK);if(fd<0||!buf)j->error=1;wait_barrier(j->ready);wait_barrier(j->start);
 size_t n=j->random?PAGE:CHUNK;
 if(!j->error)for(size_t i=j->first;i<j->last;i++){size_t off=request_offset(i,j->random,j->rep);if(pread(fd,buf,n,off)!=(ssize_t)n||buf[0]!=expected(off)||buf[n-1]!=expected(off+n-1)){j->error=1;break;}j->total+=n;j->sum+=buf[0]+buf[n-1];}
 if(fd>=0)close(fd);
 free(buf);return NULL;}
static void workload(const char *driver,unsigned rep,unsigned nthreads,int random,int warm){pthread_t threads[4];struct job jobs[4]={0};pthread_barrier_t ready,start;size_t count=random?RANDOM_COUNT:FILE_SIZE/CHUNK,n=random?PAGE:CHUNK;
 ck(nthreads>=1&&nthreads<=4&&count%nthreads==0,"thread geometry");ck(!pthread_barrier_init(&ready,NULL,nthreads+1)&&!pthread_barrier_init(&start,NULL,nthreads+1),"init barriers");
 for(unsigned i=0;i<nthreads;i++){jobs[i].ready=&ready;jobs[i].start=&start;jobs[i].first=count*i/nthreads;jobs[i].last=count*(i+1)/nthreads;jobs[i].random=random;jobs[i].rep=rep;ck(!pthread_create(&threads[i],NULL,reader,&jobs[i]),"start reader");}
 wait_barrier(&ready);unsigned long long io0=sectors();double t=now();wait_barrier(&start);uint64_t bytes=0,sum=0;
 for(unsigned i=0;i<nthreads;i++){ck(!pthread_join(threads[i],NULL)&&!jobs[i].error,"exact reader data");bytes+=jobs[i].total;sum+=jobs[i].sum;}double elapsed=now()-t;unsigned long long io1=sectors();
 uint64_t want=0;for(size_t i=0;i<count;i++){size_t at=request_offset(i,random,rep);want+=expected(at)+expected(at+n-1);}ck(bytes==count*n&&sum==want&&io1>=io0,"exact parallel count/checksum");
 ck(!pthread_barrier_destroy(&ready)&&!pthread_barrier_destroy(&start),"destroy barriers");printf("PARBENCH driver=%s workload=%s cache=%s threads=%u rep=%u ms=%.3f bytes=%llu sum=%llu sectors=%llu\n",driver,random?"random4k":"seq64MiB",warm?"warm":"cold",nthreads,rep,elapsed,(unsigned long long)bytes,(unsigned long long)sum,io1-io0);
}
static void variant(int rust,unsigned rep){load(rust?"/rust_ntfs.ko":"/ntfs3.ko");ck(!mount("/dev/vda","/mnt",rust?"rustntfs":"ntfs3",MS_RDONLY,rust?NULL:"iocharset=utf8"),"readonly mount");const char *name=rust?"rustntfs":"ntfs3";for(unsigned n=1;n<=4;n*=2)for(int random=0;random<2;random++){drop();workload(name,rep,n,random,0);workload(name,rep,n,random,1);}ck(!umount("/mnt"),"clean unmount");ck(!syscall(SYS_delete_module,rust?"rust_ntfs":"ntfs3",0),"unload");drop();}
int main(void){if(getpid()!=1)return 125;setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/proc",0755);mkdir("/sys",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");ck(!mount("proc","/proc","proc",0,NULL),"proc");ck(!mount("sysfs","/sys","sysfs",0,NULL),"sysfs");for(unsigned rep=0;rep<4;rep++){variant(!(rep%2),rep);variant(rep%2,rep);}stop(1);}

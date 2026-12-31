/* SPDX-License-Identifier: GPL-2.0-only */
/* Synthetic diagnostic PID1: actual read lease pending + checked writer.
 * Separate delayed-lease test module; never a timing candidate. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/klog.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>
#define B 4096
#define OPT "standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_log_batch=1 standard_control_grouped=1 standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2 standard_fixed_data_wide=1 standard_parallel_single_read=1"
#define MOUNT "standard_data_only,standard_normal_contract_fast_no_raw_metadata_writers"
#define FLAGS (MS_NOSUID|MS_NODEV|MS_NOATIME)
static const unsigned logical[4]={1500,1700,1900,2100};
static unsigned char expected[4][B],wdata[16*B];static char msgs[1<<20];
static void stop(int ok){printf("SWAP_GUEST=%s\n",ok?"PASS":"FAIL");fflush(NULL);reboot(RB_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*s){if(!x){printf("failure: %s (%d %s)\n",s,errno,strerror(errno));stop(0);}}
static uint64_t ns(void){struct timespec t;ck(!clock_gettime(CLOCK_MONOTONIC_RAW,&t),"clock");return(uint64_t)t.tv_sec*1000000000+t.tv_nsec;}
static void ctl(const char*p,const char*v){int f=open(p,O_WRONLY);ck(f>=0,p);ck(write(f,v,strlen(v))==(ssize_t)strlen(v),p);close(f);}
static int flag(const char*p){return access(p,F_OK)==0;}
struct reader{int fd;unsigned idx;ssize_t got;int error;unsigned char data[B];};
static void *read_one(void *ptr){struct reader*a=ptr;errno=0;a->got=pread(a->fd,a->data,B,(off_t)logical[a->idx]*B);a->error=errno;return NULL;}
static void wait_markers(unsigned nr){
 uint64_t deadline=ns()+UINT64_C(4000000000);struct timespec pause={0,1000000};
 for(;;){int n=klogctl(3,msgs,sizeof(msgs)-1);ck(n>0,"read lease marker log");msgs[n]=0;unsigned found=0;
  for(unsigned i=0;i<nr;i++){char marker[90];snprintf(marker,sizeof(marker),"PARALLEL_READ_TEST_LEASE pos=%lld",(long long)logical[i]*B);if(strstr(msgs,marker))found++;}
  if(found==nr)return;
  ck(ns()<deadline,"all active lease markers");nanosleep(&pause,NULL);
 }
}
static void trace(void){
 int n=klogctl(3,msgs,sizeof(msgs)-1);ck(n>0,"log");msgs[n]=0;
 const char *tags[]={"STANDARD_PARALLEL_READ ","STANDARD_SUMMARY ","STANDARD_FAST_SUMMARY ","STANDARD_DIRECT_SUMMARY ","STANDARD_LARGE_SINGLE_READ ","STANDARD_WB ","I/O error","buffered DATA writeback failed"};
 for(unsigned k=0;k<sizeof(tags)/sizeof(tags[0]);k++){char *p=msgs;while((p=strstr(p,tags[k]))!=NULL){char *end=strchr(p,'\n');ck(end!=NULL,"trace");printf("%.*s\n",(int)(end-p),p);p=end+1;}}
}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 int fault=flag("/fault"),admit=flag("/admission"),qualified=flag("/qualified");unsigned nr=flag("/multi")?4:1;
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","3\n");ctl("/proc/sys/vm/dirty_bytes","134217728\n");ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 int md=open("/rust_ntfs.ko",O_RDONLY);ck(md>=0,"module");ck(!syscall(SYS_finit_module,md,OPT,0),"load");close(md);
 ck(!mount("/dev/vda","/mnt","rntfsstdlab",FLAGS,MOUNT),"mount");
 if(flag("/verify")){ck(!umount("/mnt"),"no-write reopen");trace();puts("PARALLEL_REOPEN=PASS");stop(1);return 0;}
 int f=open("/mnt/stream.bin",O_RDWR);ck(f>=0,"target");struct stat st;ck(!fstat(f,&st)&&st.st_size==16777216,"target size");
 int oracle=open("/expected",O_RDONLY);ck(oracle>=0&&read(oracle,expected,sizeof(expected))==(ssize_t)sizeof(expected)&&!close(oracle),"native host old data");
 if(qualified){memset(wdata,0x39,16*B);ck(pwrite(f,wdata,16*B,1200*B)==16*B&&!fsync(f),"first checked successful publication");puts("QUALIFIED_FIRST=PASS");}
 memset(wdata,0x4c,B);
 if(!admit)ck(pwrite(f,wdata,B,1400*B)==B,"accepted volatile DATA before active reader");
 struct reader rd[4]={0};pthread_t th[4];
 for(unsigned i=0;i<nr;i++){rd[i].idx=i;rd[i].fd=open("/mnt/stream.bin",O_RDONLY);ck(rd[i].fd>=0&&!posix_fadvise(rd[i].fd,0,0,POSIX_FADV_RANDOM),"reader random fd");ck(!pthread_create(&th[i],NULL,read_one,&rd[i]),"create reader");}
 wait_markers(nr);
 errno=0;uint64_t t=ns();ssize_t writer=admit?pwrite(f,wdata,B,1400*B):fsync(f);int we=errno;uint64_t elapsed=ns()-t;
 unsigned success=0,errors=0;
 for(unsigned i=0;i<nr;i++){
  ck(!pthread_join(th[i],NULL),"reader join");
  if(rd[i].got==B){ck(!memcmp(rd[i].data,expected[i],B),"successful read exact bytes");success++;}
  else{ck(fault&&rd[i].got==-1&&rd[i].error==EIO,"reader failure only actual EIO");errors++;}
  ck(!close(rd[i].fd),"reader close");
 }
 int repeat=0,next=0;
 if(fault){
  ck(rd[0].got==-1&&rd[0].error==EIO&&errors>0,"actual fault reader");ck(writer==-1&&we==EIO,"waiting writer must fail after read EIO");
  errno=0;ck(fsync(f)==-1&&errno==EIO,"later fsync error");repeat=errno;
  errno=0;ck(pwrite(f,wdata,B,1401*B)==-1&&errno==EIO,"later pwrite error");next=errno;
 }else{
  ck(success==nr&&!errors&&writer==(admit?B:0),"waiting writer success after read completion");
  if(admit)ck(!fsync(f),"ordinary checked publication after admission");
 }
 close(f);ck(!umount("/mnt"),"unmount");trace();
 printf("PARALLEL_MIXED_RESULT writer_rc=%zd writer_errno=%d writer_ns=%llu readers=%u successes=%u errors=%u repeat_errno=%d next_errno=%d admission=%d fault=%d\n",writer,we,(unsigned long long)elapsed,nr,success,errors,repeat,next,admit,fault);stop(1);return 0;
}

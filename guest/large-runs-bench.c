/* SPDX-License-Identifier: GPL-2.0-only */
/* Same-guest repeated read benchmark; drops guest cache, never host cache. */
#define _GNU_SOURCE
#include <stdlib.h>
#include <stdio.h>
#include <unistd.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <linux/reboot.h>
#include <sys/syscall.h>
#include <sys/stat.h>
#include <sys/mman.h>
#include <fcntl.h>
#include <errno.h>
#include <stdint.h>
#include <string.h>
#include <time.h>
#define BLOCK 4096U
#define FILE_SIZE (4200U*BLOCK)
#define RANDOM_READS 2048U
static unsigned char buf[128*1024];
static void stop(int ok) { printf("LARGE_RUN_BENCH=%s\n",ok?"PASS":"FAIL"); fflush(stdout); sync(); reboot(LINUX_REBOOT_CMD_POWER_OFF); for(;;)pause(); }
static void check(int ok,const char*what){if(!ok){fprintf(stderr,"FAIL: %s (%m)\n",what);stop(0);}}
static void module(const char*p){int fd=open(p,O_RDONLY);check(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static uint64_t ns(void){struct timespec t;check(!clock_gettime(CLOCK_MONOTONIC,&t),"clock_gettime");return (uint64_t)t.tv_sec*1000000000ull+t.tv_nsec;}
static void cold(void){sync();int fd=open("/proc/sys/vm/drop_caches",O_WRONLY);check(fd>=0,"guest drop_caches open");check(write(fd,"3\n",2)==2,"guest drop_caches");close(fd);}
static unsigned char expected(size_t at){return (at*37+(at>>9)+13)%251;}
static uint32_t step(uint32_t x){x^=x<<13;x^=x>>17;return x^(x<<5);}
static uint64_t expected_sum(int work){uint64_t sum=0;
 if(work==0||work==2){for(size_t off=0;off<FILE_SIZE;off+=BLOCK)sum+=expected(off)+expected(off+BLOCK-1);}
 else {uint32_t x=0x9e3779b9;for(unsigned i=0;i<RANDOM_READS;i++){x=step(x);size_t off=(x%4200)*BLOCK;sum+=expected(off)+expected(off+BLOCK-1);}}
 return sum;
}
static void measure(const char*fs,const char*dataset,int work,int rep,int warm){
 if(!warm)cold();
 int fd=open("/mnt/heavy.bin",O_RDONLY);check(fd>=0,"open benchmark file");
 uint64_t sum=0,start=ns();size_t units=0;
 if(work==0){for(size_t off=0;off<FILE_SIZE;){size_t n=FILE_SIZE-off;if(n>sizeof(buf))n=sizeof(buf);check(pread(fd,buf,n,off)==(ssize_t)n,"sequential benchmark");for(size_t i=0;i<n;i+=BLOCK)sum+=buf[i]+buf[i+BLOCK-1];off+=n;units+=n;}}
 else if(work==1){uint32_t x=0x9e3779b9;for(unsigned i=0;i<RANDOM_READS;i++){x=step(x);size_t off=(x%4200)*BLOCK;check(pread(fd,buf,BLOCK,off)==BLOCK,"random benchmark");sum+=buf[0]+buf[BLOCK-1];units++;}}
 else{volatile const unsigned char*p=mmap(NULL,FILE_SIZE,PROT_READ,MAP_PRIVATE,fd,0);check(p!=MAP_FAILED,"mmap benchmark");for(size_t off=0;off<FILE_SIZE;off+=BLOCK){sum+=p[off]+p[off+BLOCK-1];units++;}check(!munmap((void*)p,FILE_SIZE),"munmap");}
 uint64_t end=ns();close(fd);check(sum==expected_sum(work),"benchmark checksum");
 printf("LARGE_BENCH driver=%s dataset=%s workload=%s cache=%s rep=%d ms=%.3f units=%zu sum=%llu\n",fs,dataset,work==0?"seq128K":work==1?"random4K":"mmap-page-touch",warm?"warm":"cold",rep,(end-start)/1000000.0,units,(unsigned long long)sum);
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);mkdir("/proc",0755);
 check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");check(!mount("proc","/proc","proc",0,NULL)||errno==EBUSY,"proc");
#ifdef RNTFS_READSPAN_COMPARE
 module("/ntfs3.ko");
 const char *devs[]={"/dev/vda","/dev/vdb"};
 const char *datasets[]={"81-runs","4096-runs"};
 const char *labels[]={"rust-old","rust-new","ntfs3"};
 for(int dataset=0;dataset<2;dataset++)for(int rep=0;rep<6;rep++)for(int order=0;order<3;order++){
  int driver=(rep+order)%3;
  const char *fs=driver==2?"ntfs3":"rustntfs";
  if(driver!=2)module(driver==0?"/rust_ntfs_old.ko":"/rust_ntfs.ko");
  check(!mount(devs[dataset],"/mnt",fs,MS_RDONLY,NULL),"benchmark mount");
  for(int work=0;work<3;work++)for(int warm=0;warm<2;warm++)measure(labels[driver],datasets[dataset],work,rep,warm);
  check(!umount("/mnt"),"benchmark unmount");
  if(driver!=2)check(!syscall(SYS_delete_module,"rust_ntfs",0),"unload exact variant");
 }
 check(!syscall(SYS_delete_module,"ntfs3",0),"unload stock");
#else
 module("/rust_ntfs.ko");module("/ntfs3.ko");const char*devs[]={"/dev/vda","/dev/vdb"};const char*datasets[]={"81-runs","4096-runs"};const char*drivers[]={"rustntfs","ntfs3"};
 for(int dataset=0;dataset<2;dataset++)for(int rep=0;rep<3;rep++)for(int order=0;order<2;order++){
  const char*fs=drivers[(rep+order)%2];check(!mount(devs[dataset],"/mnt",fs,MS_RDONLY,NULL),"benchmark mount");
  for(int work=0;work<3;work++)for(int warm=0;warm<2;warm++)measure(fs,datasets[dataset],work,rep,warm);
  check(!umount("/mnt"),"benchmark unmount");
 }
#endif
 stop(1);
}

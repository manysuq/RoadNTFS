/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>
#include "wofbench-pattern.h"
#define TOTAL (32u<<20)
#define BUFFER (1u<<20)
#define RANDOM_N 2048u
static void stop(int good){printf("WOF_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*what){if(!x){fprintf(stderr,"FAIL %s (%m)\n",what);stop(0);}}
static void module(const char*p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static uint64_t ns(void){struct timespec t;ck(!clock_gettime(CLOCK_MONOTONIC,&t),"clock");return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;}
static unsigned char expected(size_t off,size_t u){
#ifdef WOF_BENCH_VARIED
return varied_byte(off,u);
#else
size_t chunk=off/u,rel=off%u;switch(chunk%4){case 0:return 'A';case 1:return (rel*37+19)%251;case 2:if(u==32768){static const unsigned char v[]={0xe8,0x32,0,0,0,0xe8,0xea,0xff,0xff,0xff,'A','B','C'};return v[rel%sizeof(v)];}return ((rel%73)*17+23)%251;default:return 'B';}
#endif
}
static void drop(void){int fd=open("/proc/sys/vm/drop_caches",O_WRONLY);ck(fd>=0,"drop cache open");ck(write(fd,"3\n",2)==2,"drop guest caches");ck(!close(fd),"drop close");}
static int open_file(void){int fd=open("/mnt/wof.bin",O_RDONLY);struct stat st;ck(fd>=0&&!fstat(fd,&st)&&S_ISREG(st.st_mode)&&st.st_size==TOTAL,"benchmark WOF open/size");return fd;}
static void verify(size_t unit){int fd=open_file();unsigned char *p=mmap(NULL,TOTAL,PROT_READ,MAP_PRIVATE,fd,0);ck(p!=MAP_FAILED,"verify mmap");for(size_t i=0;i<TOTAL;i++)if(p[i]!=expected(i,unit)){fprintf(stderr,"verify mismatch offset=%zu got=%u expected=%u\n",i,p[i],expected(i,unit));stop(0);}ck(!munmap(p,TOTAL),"verify unmmap");close(fd);}
static void report(const char*d,size_t u,int round,const char*w,uint64_t t,uint64_t n){printf("WOF_BENCH driver=%s unit=%zu round=%d work=%s ns=%llu bytes=%llu MiBps=%.2f\n",d,u,round,w,(unsigned long long)t,(unsigned long long)n,(double)n*1e9/1048576.0/t);}
static void seq(const char*d,size_t u,int round,const char*w,unsigned char *b){int fd=open_file();uint64_t t=ns();for(size_t off=0;off<TOTAL;off+=BUFFER){ck(read(fd,b,BUFFER)==BUFFER,"seq read");ck(b[0]==expected(off,u)&&b[BUFFER-1]==expected(off+BUFFER-1,u),"seq sentinel");}uint64_t elapsed=ns()-t;ck(read(fd,b,1)==0,"seq eof");close(fd);report(d,u,round,w,elapsed,TOTAL);}
static void mmap_scan(const char*d,size_t u,int round){int fd=open_file();unsigned char*p=mmap(NULL,TOTAL,PROT_READ,MAP_PRIVATE,fd,0);ck(p!=MAP_FAILED,"mmap");uint64_t t=ns();for(size_t off=0;off<TOTAL;off+=4096)ck(p[off]==expected(off,u),"mmap sentinel");uint64_t elapsed=ns()-t;ck(!munmap(p,TOTAL),"mmap unmap");close(fd);report(d,u,round,"cold_mmap",elapsed,TOTAL);}
static void random_read(const char*d,size_t u,int round,unsigned char*b){int fd=open_file();ck(!posix_fadvise(fd,0,0,POSIX_FADV_RANDOM),"fadvise random");uint32_t r=0x5a1a7u;uint64_t t=ns();for(unsigned i=0;i<RANDOM_N;i++){r^=r<<13;r^=r>>17;r^=r<<5;size_t off=(r%(TOTAL/4096))*4096;ck(pread(fd,b,4096,off)==4096,"random read");ck(b[0]==expected(off,u)&&b[4095]==expected(off+4095,u),"random sentinel");}uint64_t elapsed=ns()-t;close(fd);report(d,u,round,"cold_random4k",elapsed,(uint64_t)RANDOM_N*4096);}
static void bench(const char*d,int dev,size_t u,int round,unsigned char*b){char disk[]="/dev/vda";disk[7]+=dev;ck(!mount(disk,"/mnt",d,MS_RDONLY,NULL),"bench mount");if(round==0)verify(u);drop();seq(d,u,round,"cold_seq",b);seq(d,u,round,"warm_seq",b);drop();mmap_scan(d,u,round);drop();random_read(d,u,round,b);ck(!umount("/mnt"),"bench unmount");}
int main(void){if(getpid()!=1)return 125;setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/proc",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");ck(!mount("proc","/proc","proc",0,NULL),"proc");module("/ntfs3.ko");module("/rust_ntfs.ko");unsigned char *b=malloc(BUFFER);ck(b!=NULL,"buffer");size_t units[]={4096,8192,16384,32768};for(int round=0;round<3;round++)for(int i=0;i<4;i++){if(round&1){bench("rustntfs",i,units[i],round,b);bench("ntfs3",i,units[i],round,b);}else{bench("ntfs3",i,units[i],round,b);bench("rustntfs",i,units[i],round,b);}}free(b);ck(!syscall(SYS_delete_module,"ntfs3",0),"unload ntfs3");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");stop(1);}

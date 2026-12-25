/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <stdlib.h>
#include <stdio.h>
#include <unistd.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <linux/reboot.h>
#include <sys/syscall.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <errno.h>
#include <string.h>
#include <stdint.h>
#include <time.h>
static void stop(int ok) { printf("TIMES_GUEST=%s\n",ok?"PASS":"FAIL"); fflush(stdout); sync(); reboot(LINUX_REBOOT_CMD_POWER_OFF); for(;;)pause(); }
static void check(int ok,const char*what){if(!ok){fprintf(stderr,"FAIL: %s (%m)\n",what);stop(0);}}
static void module(const char*p){int fd=open(p,O_RDONLY);check(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void report(const char*fs,const char*dev,const char*path){struct statx sx;struct stat st;
 check(!syscall(SYS_statx,AT_FDCWD,path,AT_SYMLINK_NOFOLLOW,STATX_BASIC_STATS|STATX_BTIME,&sx),"statx");
 check(!lstat(path,&st),"lstat");
 check(st.st_atim.tv_sec==sx.stx_atime.tv_sec&&st.st_atim.tv_nsec==sx.stx_atime.tv_nsec&&st.st_mtim.tv_sec==sx.stx_mtime.tv_sec&&st.st_mtim.tv_nsec==sx.stx_mtime.tv_nsec&&st.st_ctim.tv_sec==sx.stx_ctime.tv_sec&&st.st_ctim.tv_nsec==sx.stx_ctime.tv_nsec,"statx/lstat timestamps agree");
 printf("STAT_TIME fs=%s dev=%s path=%s mask=%x at=%lld:%u mt=%lld:%u ct=%lld:%u bt=%lld:%u\n",fs,dev,path,sx.stx_mask,(long long)sx.stx_atime.tv_sec,sx.stx_atime.tv_nsec,(long long)sx.stx_mtime.tv_sec,sx.stx_mtime.tv_nsec,(long long)sx.stx_ctime.tv_sec,sx.stx_ctime.tv_nsec,(long long)sx.stx_btime.tv_sec,sx.stx_btime.tv_nsec);
}
static void files(const char*fs,const char*dev,const char**paths,size_t n){check(!mount(dev,"/mnt",fs,MS_RDONLY,NULL),"RO mount");for(size_t i=0;i<n;i++)report(fs,dev,paths[i]);check(!umount("/mnt"),"unmount");}
static uint64_t ns(void){struct timespec t;check(!clock_gettime(CLOCK_MONOTONIC,&t),"clock_gettime");return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;}
static void cold(void){sync();int fd=open("/proc/sys/vm/drop_caches",O_WRONLY);check(fd>=0&&write(fd,"3\n",2)==2,"drop guest cache");close(fd);}
static void bench(const char*fs,int rep,int warm){if(!warm)cold();uint64_t start=ns(),sum=0;char path[128];
 for(unsigned i=0;i<180;i++){struct statx s;snprintf(path,sizeof(path),"/mnt/wide/entry-%03u-long-name.txt",i);check(!syscall(SYS_statx,AT_FDCWD,path,AT_SYMLINK_NOFOLLOW,STATX_BASIC_STATS|STATX_BTIME,&s),"bench statx");sum+=s.stx_size;}
 uint64_t end=ns();printf("TIME_BENCH driver=%s cache=%s rep=%d ms=%.3f size_sum=%llu\n",fs,warm?"warm":"cold",rep,(end-start)/1000000.0,(unsigned long long)sum);
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);mkdir("/proc",0755);
 check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");check(!mount("proc","/proc","proc",0,NULL)||errno==EBUSY,"proc");module("/rust_ntfs.ko");module("/ntfs3.ko");
 const char *regular[]={"/mnt","/mnt/hello.txt","/mnt/large.bin","/mnt/Привет.txt"};
 const char *complex[]={"/mnt","/mnt/docs","/mnt/docs/子目录","/mnt/wide","/mnt/wide/entry-179-long-name.txt","/mnt/docs/Grüße.txt"};
 const char *links[]={"/mnt/link","/mnt/unicode-link"};
 const char *drivers[]={"rustntfs","ntfs3"};
 for(unsigned i=0;i<2;i++){const char*fs=drivers[i];files(fs,"/dev/vda",regular,4);files(fs,"/dev/vdb",regular,4);files(fs,"/dev/vdc",complex,6);files(fs,"/dev/vdd",links,2);files(fs,"/dev/vdf",complex,6);}
 files("rustntfs","/dev/vde",regular,4);
 for(int rep=0;rep<3;rep++)for(int order=0;order<2;order++){const char*fs=drivers[(rep+order)%2];check(!mount("/dev/vdc","/mnt",fs,MS_RDONLY,NULL),"benchmark mount");bench(fs,rep,0);bench(fs,rep,1);check(!umount("/mnt"),"benchmark unmount");}
 stop(1);
}

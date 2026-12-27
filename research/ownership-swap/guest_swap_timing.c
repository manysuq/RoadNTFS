/* SPDX-License-Identifier: GPL-2.0-only
 * PID1 for fresh disposable VFS comparison. No input paths from user. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>
#define N (16U<<20)
static unsigned char expected[2][N];
static void end(int ok){printf("SWAP_GUEST=%s\n",ok?"PASS":"FAIL");fflush(NULL);reboot(RB_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *s){if(!x){printf("TIMING_FAILURE %s (%d %s)\n",s,errno,strerror(errno));end(0);}}
static uint64_t ns(void){struct timespec t;ck(!clock_gettime(CLOCK_MONOTONIC_RAW,&t),"clock");return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;}
static void mod(const char *p,const char *opt){int fd=open(p,O_RDONLY);ck(fd>=0,"module FD");ck(syscall(SYS_finit_module,fd,opt,0)==0,p);ck(!close(fd),"module close");}
static unsigned long long sectors(void){FILE *f=fopen("/proc/diskstats","r");char l[512],name[40];unsigned long long z=0;int found=0;ck(f!=NULL,"diskstats");
while(fgets(l,sizeof(l),f)){if(sscanf(l,"%*u %*u %39s %*u %*u %*u %*u %*u %*u %llu",name,&z)==2&&!strcmp(name,"vda")){found=1;break;}}ck(!fclose(f)&&found,"vda stats");return z;}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);int m=open("/mode",O_RDONLY);char mode;ck(m>=0&&read(m,&mode,1)==1&&!close(m)&&(mode=='n'||mode=='s'),"mode");
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 if(mode=='n'){mod("/nls_utf8.ko","");mod("/ntfs3.ko","");}else{mod("/rust_ntfs.ko","ownership_cut=0");}
 ck(!mount("/dev/vda","/mnt",mode=='n'?"ntfs3":"rustntfs",MS_NOSUID|MS_NODEV,mode=='n'?"iocharset=utf8":"experimental_overwrite"),"mount");
 for(int i=0;i<2;i++){char p[24];snprintf(p,sizeof(p),"/value%d",i);int fd=open(p,O_RDONLY);ck(fd>=0&&read(fd,expected[i],N)==N&&!close(fd),"bring new source into guest memory");}
 int fd=open("/mnt/stream.bin",O_RDWR);ck(fd>=0,"open existing target");uint64_t wr[2],fs[2];unsigned long long sw[2];
 for(int i=0;i<2;i++){unsigned long long sa=sectors();uint64_t a=ns();ssize_t amt=pwrite(fd,expected[i],N,0);uint64_t b=ns();int r=fsync(fd);uint64_t c=ns();unsigned long long sb=sectors();
 ck(amt==N&&!r&&sb>=sa,"whole write/fsync");wr[i]=b-a;fs[i]=c-b;sw[i]=sb-sa;}
 /* Do not read target / fsync again between timed epochs and unmount. Full
  * correctness oracle runs independently on host-side regular image after exit. */
 unsigned long long sa=sectors();uint64_t a=ns();int rc=close(fd);int um=umount("/mnt");uint64_t b=ns();unsigned long long sb=sectors();ck(!rc&&!um&&sb>=sa,"close/umount");
 for(int i=0;i<2;i++)printf("PAIR_EPOCH mode=%c index=%d write_ns=%llu fsync_ns=%llu sectors=%llu\n",mode,i+1,(unsigned long long)wr[i],(unsigned long long)fs[i],sw[i]);
 printf("PAIR_DRAIN mode=%c drain_ns=%llu sectors=%llu\n",mode,(unsigned long long)(b-a),sb-sa);end(1);
}

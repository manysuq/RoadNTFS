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
struct counters {unsigned long long req,sectors,flush;};
static struct counters stats(void){
 FILE *f=fopen("/proc/diskstats","r");char l[512],v[40];unsigned ma,mi;unsigned long long c[17];int found=0;ck(f!=NULL,"diskstats");
 while(fgets(l,sizeof(l),f)){
   int n=sscanf(l,"%u %u %39s %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu",
    &ma,&mi,v,&c[0],&c[1],&c[2],&c[3],&c[4],&c[5],&c[6],&c[7],&c[8],&c[9],&c[10],&c[11],&c[12],&c[13],&c[14],&c[15],&c[16]);
   if(n==20&&!strcmp(v,"vda")){found=1;break;}
 }
 ck(!fclose(f)&&found,"vda stats incl flush");return (struct counters){c[4],c[6],c[15]};
}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);int m=open("/mode",O_RDONLY);char mode;ck(m>=0&&read(m,&mode,1)==1&&!close(m)&&(mode=='n'||mode=='s'||mode=='b'),"mode");
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 if(mode=='n'){mod("/nls_utf8.ko","");mod("/ntfs3.ko","");}else{mod(mode=='b'?"/rust_ntfs_bulk.ko":"/rust_ntfs.ko","ownership_cut=0");}
 ck(!mount("/dev/vda","/mnt",mode=='n'?"ntfs3":"rustntfs",MS_NOSUID|MS_NODEV,mode=='n'?"iocharset=utf8":"experimental_overwrite"),"mount");
 for(int i=0;i<2;i++){char p[24];snprintf(p,sizeof(p),"/value%d",i);int fd=open(p,O_RDONLY);ck(fd>=0&&read(fd,expected[i],N)==N&&!close(fd),"bring new source into guest memory");}
 int fd=open("/mnt/stream.bin",O_RDWR);ck(fd>=0,"open existing target");uint64_t wr[2],fs[2];unsigned long long sw[2],req[2],fl[2];
 for(int i=0;i<2;i++){struct counters sa=stats();uint64_t a=ns();ssize_t amt=pwrite(fd,expected[i],N,0);uint64_t b=ns();int r=fsync(fd);uint64_t c=ns();struct counters sb=stats();
 ck(amt==N&&!r&&sb.sectors>=sa.sectors&&sb.req>=sa.req&&sb.flush>=sa.flush,"whole write/fsync");wr[i]=b-a;fs[i]=c-b;sw[i]=sb.sectors-sa.sectors;req[i]=sb.req-sa.req;fl[i]=sb.flush-sa.flush;}
 /* Do not read target / fsync again between timed epochs and unmount. Full
  * correctness oracle runs independently on host-side regular image after exit. */
 struct counters sa=stats();uint64_t a=ns();int rc=close(fd);int um=umount("/mnt");uint64_t b=ns();struct counters sb=stats();ck(!rc&&!um&&sb.sectors>=sa.sectors&&sb.req>=sa.req&&sb.flush>=sa.flush,"close/umount");
 for(int i=0;i<2;i++)printf("PAIR_EPOCH mode=%c index=%d write_ns=%llu fsync_ns=%llu sectors=%llu requests=%llu flushes=%llu\n",mode,i+1,(unsigned long long)wr[i],(unsigned long long)fs[i],sw[i],req[i],fl[i]);
 printf("PAIR_DRAIN mode=%c drain_ns=%llu sectors=%llu requests=%llu flushes=%llu\n",mode,(unsigned long long)(b-a),sb.sectors-sa.sectors,sb.req-sa.req,sb.flush-sa.flush);end(1);
}

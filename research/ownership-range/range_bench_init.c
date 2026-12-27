/* SPDX-License-Identifier: GPL-2.0-only
 * Boot PID1 in a fresh QEMU fixture. Compare accepted user bytes, completed
 * fsyncs and separately final drain; guest diskstats are not device latency. */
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
#define B 4096
#define ITERS 16
static void stop(int ok){printf("SWAP_GUEST=%s\n",ok?"PASS":"FAIL");fflush(NULL);reboot(RB_POWER_OFF);for(;;)pause();}
static void ck(int x,const char*s){if(!x){printf("failure: %s (%d %s)\n",s,errno,strerror(errno));stop(0);}}
static uint64_t ns(void){struct timespec t;ck(!clock_gettime(CLOCK_MONOTONIC_RAW,&t),"clock");return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;}
static void module(const char*p,const char*opts){int fd=open(p,O_RDONLY);ck(fd>=0,p);ck(!syscall(SYS_finit_module,fd,opts,0),p);close(fd);}
struct io{unsigned long long rd,wr,fl;};
static struct io used(void){
 FILE*f=fopen("/proc/diskstats","r");char l[512],nm[48];unsigned ma,mi;unsigned long long v[17];ck(f!=NULL,"diskstats");
 while(fgets(l,sizeof(l),f)){int n=sscanf(l,"%u %u %47s %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu %llu",
 &ma,&mi,nm,v,v+1,v+2,v+3,v+4,v+5,v+6,v+7,v+8,v+9,v+10,v+11,v+12,v+13,v+14,v+15,v+16);
 if(n==20&&!strcmp(nm,"vda")){fclose(f);return(struct io){v[2],v[6],v[15]};}}
 fclose(f);ck(0,"no whole virtio disk stats");return(struct io){0};
}
static void ctl(const char*p,const char*v){int f=open(p,O_WRONLY);ck(f>=0,p);ck(write(f,v,strlen(v))==(ssize_t)strlen(v),p);close(f);}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");
 ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","3\n"); /* equal: avoid serial console throttle in either driver */
 ctl("/proc/sys/vm/dirty_bytes","134217728\n");ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 int native=access("/nls_utf8.ko",F_OK)==0;
 if(native){module("/nls_utf8.ko","");module("/ntfs3.ko","");}
 else module("/rust_ntfs.ko","typed_delay_ms=60000");
 ck(!mount("/dev/vda","/mnt",native?"ntfs3":"rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,native?"iocharset=utf8":"experimental_overwrite"),"mount");
 int f=open("/mnt/stream.bin",O_RDWR);ck(f>=0,"target");unsigned char page[B];
 struct io p=used();uint64_t start=ns(),fs=0;
 for(unsigned e=0;e<ITERS;e++){
   for(unsigned k=0;k<2;k++){
     unsigned v=k?3000+(e%4):17+(e%4);
     for(unsigned j=0;j<B;j++)page[j]=(unsigned char)(e*61+k*37+j*11);
     ck(pwrite(f,page,B,(off_t)v*B)==B,"pwrite");
   }
   ck(!fsync(f),"fsync");fs=ns();
 }
 struct io a=used();ck(!close(f),"close");ck(!umount("/mnt"),"drain");uint64_t end=ns();struct io z=used();
 printf("RANGE_BENCH driver=%s epochs=%u pwrites=32 user_bytes=%u fsync_ns=%llu total_ns=%llu fsync_rd=%llu fsync_wr=%llu fsync_flushes=%llu total_rd=%llu total_wr=%llu total_flushes=%llu\n",
 native?"ntfs3":"road",ITERS,ITERS*B*2,(unsigned long long)(fs-start),(unsigned long long)(end-start),a.rd-p.rd,a.wr-p.wr,a.fl-p.fl,z.rd-p.rd,z.wr-p.wr,z.fl-p.fl);
 stop(1);return 0;
}

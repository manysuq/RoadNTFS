/* SPDX-License-Identifier: GPL-2.0-only
 * One identical guest binary for the RoadNTFS research fixture and stock
 * ntfs3. Private regular-file image and preallocated target only. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>
#define N (16U<<20)
#define W (16U<<10)
#define TX 16
static void done(int ok){
    printf("SWAP_GUEST=%s\n",ok?"PASS":"FAIL");fflush(stdout);
    reboot(RB_POWER_OFF);for(;;)pause();
}
static void check(int ok,const char *label){
    if(!ok){printf("failure: %s (%d %s)\n",label,errno,strerror(errno));done(0);}
}
static uint64_t ns(void){
    struct timespec t;check(!clock_gettime(CLOCK_MONOTONIC,&t),"clock");return (uint64_t)t.tv_sec*1000000000+t.tv_nsec;
}
static unsigned long long sectors(void){
    FILE *f=fopen("/proc/diskstats","r");char line[512],name[32];unsigned ma,mi;unsigned long long a,b,c,d,e,g,h;
    check(f!=NULL,"diskstats");
    while(fgets(line,sizeof(line),f))
        if(sscanf(line,"%u %u %31s %llu %llu %llu %llu %llu %llu %llu",&ma,&mi,name,&a,&b,&c,&d,&e,&g,&h)==10&&!strcmp(name,"vda")){fclose(f);return h;}
    fclose(f);check(0,"no vda");return 0;
}
static void mod(const char *p){
    int fd=open(p,O_RDONLY);check(fd>=0,"module FD");
    check(syscall(SYS_finit_module,fd,"",0)==0,p);close(fd);
}
static unsigned char expected[N],observed[N],data[TX][W];
int main(void){
    if(getpid()!=1)return 125;
    setbuf(stdout,NULL);
    check(mount("devtmpfs","/dev","devtmpfs",0,NULL)==0||errno==EBUSY,"devtmpfs");
    check(!mount("proc","/proc","proc",0,NULL),"proc");
    int native=!access("/ntfs3.ko",F_OK);
    if(native){mod("/nls_utf8.ko");mod("/ntfs3.ko");}else mod("/rust_ntfs.ko");
    check(!mount("/dev/vda","/mnt",native?"ntfs3":"rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,
                  native?"iocharset=utf8":"experimental_overwrite"),"mount");
    int fd=open("/mnt/stream.bin",O_RDWR),e=open("/expected",O_RDONLY);
    check(fd>=0&&e>=0,"regular target");check(read(e,expected,N)==N,"fixture");close(e);
    check(pread(fd,observed,N,0)==N&&!memcmp(observed,expected,N),"warm entire existing target");
    for(unsigned t=0;t<TX;t++)for(unsigned j=0;j<W;j++)data[t][j]=(unsigned char)(61*t+17*j+j/4096+3);
    check(!syncfs(fd),"pre-drain");unsigned long long s0=sectors();
    uint64_t start=ns(),pwns=0,fsns=0;
    for(unsigned t=0;t<TX;t++){
        off_t off=(64+16*t)*4096ULL;uint64_t a=ns();
        check(pwrite(fd,data[t],W,off)==W,"pwrite");uint64_t b=ns();
        check(!fsync(fd),"fsync");uint64_t c=ns();pwns+=b-a;fsns+=c-b;
    }
    uint64_t fs_end=ns();check(!syncfs(fd),"post-drain");uint64_t drained=ns();
    unsigned long long s1=sectors();check(s1>=s0,"sectors monotone");
    printf("RANGE_BENCH driver=%s tx=%u bytes=%u pwrite_ns=%llu fsync_ns=%llu total_ns=%llu drained_ns=%llu sectors=%llu\n",
           native?"ntfs3":"roadntfs",TX,TX*W,(unsigned long long)pwns,(unsigned long long)fsns,
           (unsigned long long)(fs_end-start),(unsigned long long)(drained-start),s1-s0);
    for(unsigned t=0;t<TX;t++)memcpy(expected+(64+16*t)*4096,data[t],W);
    check(!posix_fadvise(fd,0,0,POSIX_FADV_DONTNEED),"evict clean file folios");
    check(pread(fd,observed,N,0)==N&&!memcmp(observed,expected,N),"all target bytes");
    close(fd);check(!umount("/mnt"),"unmount");done(1);
}

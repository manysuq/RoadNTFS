/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <errno.h>
#include <cpuid.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>
#define BLK 4096
#define LEN (4*1024*1024)
static unsigned char expected[LEN], got[LEN], buf[128*1024];
static void stop(int good){printf("CRCBENCH_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL %s errno=%d\n",label,errno);stop(0);}}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static double ms(void){struct timespec t;clock_gettime(CLOCK_MONOTONIC_RAW,&t);return t.tv_sec*1000.0+t.tv_nsec/1000000.0;}
static void workload(int driver,int rep,int mode){
 const char *names[]={"seq128k32","seq16k64","rand4k128","partial257x128"};
 const size_t lens[]={128*1024,16*1024,BLK,257};
 const int counts[]={32,64,128,128};
 int fd=open("/mnt/bench.bin",O_RDWR|O_DSYNC);ck(fd>=0,"open");
 size_t len=lens[mode];
 double total=0;
 for(int i=0;i<counts[mode];i++){
  size_t off=mode<2?(size_t)i*len:(size_t)((i*37+rep*19)%1024)*BLK+(mode==3?123:0);
  for(size_t j=0;j<len;j++)buf[j]=(j*7+i*19+mode*23+rep*11)%251;
  double start=ms();ck(pwrite(fd,buf,len,off)==(ssize_t)len,"pwrite");total+=ms()-start;
  memcpy(expected+off,buf,len);
 }
 ck(!fsync(fd),"fsync");ck(pread(fd,got,LEN,0)==LEN&&!memcmp(got,expected,LEN),"exact payload");close(fd);
 const char *drivers[]={"table","kernel","ntfs3"};
 printf("CRCBENCH driver=%s workload=%s rep=%d ms=%.3f bytes=%zu\n",drivers[driver],names[mode],rep,total,len*(size_t)counts[mode]);
}
static void driver(int which,int rep){
 const char *devs[]={"/dev/vda","/dev/vdb","/dev/vdc"};
 const char *mods[]={"/rust_ntfs_baseline.ko","/rust_ntfs.ko","/ntfs3.ko"};
 int rust=which<2;
 if(rust)module(mods[which]);
 const char *fs=rust?"rustntfs":"ntfs3";
 const char *opts=rust?(rep?"experimental_journal":"experimental_journal_init"):"iocharset=utf8";
 ck(!mount(devs[which],"/mnt",fs,0,opts),"mount");
 int fd=open("/mnt/bench.bin",O_RDONLY);ck(fd>=0&&pread(fd,expected,LEN,0)==LEN,"initial file");close(fd);
 for(int m=0;m<4;m++)workload(which,rep,m);
 ck(!umount("/mnt"),"unmount");
 if(rust)ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload rust variant");
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);
 mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
 unsigned int a,b,c,d;ck(__get_cpuid(1,&a,&b,&c,&d),"CPUID feature leaf");printf("CRCBENCH_CPUID sse42=%d pclmul=%d\n",!!(c&bit_SSE4_2),!!(c&bit_PCLMUL));
 module("/ntfs3.ko");
 static const int order[6][3]={{0,1,2},{1,2,0},{2,0,1},{0,2,1},{2,1,0},{1,0,2}};
 for(int rep=0;rep<6;rep++)for(int i=0;i<3;i++)driver(order[rep][i],rep);
 ck(!syscall(SYS_delete_module,"ntfs3",0),"unload native");
 stop(1);
}

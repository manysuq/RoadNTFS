/* SPDX-License-Identifier: GPL-2.0-only */
/* Three identical private volumes; report total accepted writes + fsync. */
#define _GNU_SOURCE
#include <errno.h>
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
#define LEN (2*1024*1024)
static unsigned char expected[LEN], got[LEN], buf[BLK];
static const char *names[]={"sync-rust","deferred-rust","ntfs3"};
static void stop(int good){printf("DBENCH_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL %s errno=%d\n",label,errno);stop(0);}}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static double ms(void){struct timespec t;clock_gettime(CLOCK_MONOTONIC_RAW,&t);return t.tv_sec*1000.0+t.tv_nsec/1000000.0;}
static void workload(int driver,int rep,int mode){
 const char *work[]={"seq4k256","window-random4k256","random4k128","partial257x128","odsync4k64"};
 const int counts[]={256,256,128,128,64};
 size_t len=mode==3?257:BLK;
 int fd=open("/mnt/bench.bin",O_RDWR|(mode==4?O_DSYNC:0));ck(fd>=0,"open");
 double start=ms();
 for(int i=0;i<counts[mode];i++){
  size_t off;
  if(mode==0)off=(size_t)i*BLK;
  else if(mode==1)off=(size_t)((i/32)*32+(i*13)%32)*BLK+1024*1024;
  else if(mode==2)off=(size_t)((i*37+rep*19)%512)*BLK;
  else if(mode==3)off=(size_t)i*512+123;
  else off=(size_t)((i*7+rep*13)%512)*BLK;
  for(size_t j=0;j<len;j++)buf[j]=(j*7+i*19+mode*23+rep*11)%251;
  ck(pwrite(fd,buf,len,off)==(ssize_t)len,"pwrite");memcpy(expected+off,buf,len);
 }
 ck(!fsync(fd),"final fsync");double elapsed=ms()-start;
 ck(pread(fd,got,LEN,0)==LEN&&!memcmp(got,expected,LEN),"exact payload");close(fd);
 printf("DBENCH driver=%s workload=%s rep=%d ms=%.3f bytes=%zu\n",names[driver],work[mode],rep,elapsed,len*(size_t)counts[mode]);
}
static void driver(int which,int rep){
 const char *devs[]={"/dev/vda","/dev/vdb","/dev/vdc"};
 const char *fs=which==2?"ntfs3":"rustntfs",*opt;
 if(which==2)opt="iocharset=utf8";
 else if(which==0)opt=rep?"experimental_journal":"experimental_journal_init";
 else opt=rep?"experimental_journal,experimental_deferred_data":"experimental_journal_init,experimental_deferred_data";
 ck(!mount(devs[which],"/mnt",fs,0,opt),"mount");
 int fd=open("/mnt/bench.bin",O_RDONLY);ck(fd>=0&&pread(fd,expected,LEN,0)==LEN,"initial payload");close(fd);
 for(int m=0;m<5;m++)workload(which,rep,m);
 ck(!umount("/mnt"),"unmount");
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);
 mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
 module("/rust_ntfs.ko");module("/ntfs3.ko");
 for(int rep=0;rep<3;rep++)for(int x=0;x<3;x++)driver((rep+x)%3,rep);
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");
 ck(!syscall(SYS_delete_module,"ntfs3",0),"unload native");
 stop(1);
}

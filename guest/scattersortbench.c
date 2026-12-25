/* SPDX-License-Identifier: GPL-2.0-only */
/* Same guest, identical files and durable pwrite+fsync for every capacity. */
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
#define B 4096
#define LEN (1024*B)
static unsigned char expected[LEN], got[LEN], buf[B];
static const char *names[]={"unsorted32","sorted32","unsorted64","sorted64","unsorted128","sorted128","ntfs3"};
static const char *work[]={"seq4k256","window-random4k256","random4k128","partial257x128","odsync4k64","seq4k1024","random4k512","partial257x1024","repeat-random4k1024"};
static const int counts[]={256,256,128,128,64,1024,512,1024,1024};
static void stop(int good){printf("SORTBENCH_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL %s errno=%d\n",label,errno);stop(0);}}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static double ms(void){struct timespec t;clock_gettime(CLOCK_MONOTONIC_RAW,&t);return t.tv_sec*1000.0+t.tv_nsec/1000000.0;}
static size_t offset(int mode,int i,int rep){
 switch(mode){
 case 0:return (size_t)i*B;
 case 1:return (size_t)((i/32)*32+(i*13)%32)*B+1024*1024;
 case 2:return (size_t)((i*37+rep*19)%512)*B;
 case 3:case 7:return (size_t)i*512+123;
 case 4:return (size_t)((i*7+rep*13)%512)*B;
 case 5:return (size_t)i*B;
 case 6:return (size_t)((i*37+rep*19)%1024)*B;
 case 8:return (size_t)(((i*13+rep*19)%64)*7)*B;
 default:stop(0);return 0;
 }
}
static void workload(int driver,int rep,int mode){
 size_t len=(mode==3||mode==7)?257:B;int fd=open("/mnt/bench.bin",O_RDWR|(mode==4?O_DSYNC:0));ck(fd>=0,"open");
 double start=ms();
 for(int i=0;i<counts[mode];i++){
  size_t off=offset(mode,i,rep);ck(off+len<=LEN,"range");
  for(size_t j=0;j<len;j++)buf[j]=(j*7+i*19+mode*23+rep*11)%251;
  ck(pwrite(fd,buf,len,off)==(ssize_t)len,"pwrite");memcpy(expected+off,buf,len);
 }
 ck(!fsync(fd),"final fsync");double elapsed=ms()-start;
 ck(pread(fd,got,LEN,0)==LEN&&!memcmp(got,expected,LEN),"exact payload");close(fd);
 printf("SORTBENCH driver=%s workload=%s rep=%d ms=%.3f bytes=%zu\n",names[driver],work[mode],rep,elapsed,len*(size_t)counts[mode]);
}
static void driver(int which,int rep){
 const char *devs[]={"/dev/vda","/dev/vdb","/dev/vdc","/dev/vdd","/dev/vde","/dev/vdf","/dev/vdg"};
 const char *opts[]={"experimental_buffered_data,experimental_buffered_slots=32","experimental_buffered_data,experimental_buffered_slots=64","experimental_buffered_data,experimental_buffered_slots=128","iocharset=utf8"};
 /* The only difference between the paired Rust modules is raw physical
  * submission order; neither module is loaded outside this guest. */
 if(which!=6)module(which%2==0?"/rust_ntfs_baseline.ko":"/rust_ntfs.ko");
 ck(!mount(devs[which],"/mnt",which==6?"ntfs3":"rustntfs",0,opts[which/2]),"mount");
 int fd=open("/mnt/bench.bin",O_RDONLY);ck(fd>=0&&pread(fd,expected,LEN,0)==LEN,"initial payload");close(fd);
 for(int m=0;m<9;m++)workload(which,rep,m);
 ck(!umount("/mnt"),"unmount");
 if(which!=6)ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload selected Rust module");
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/ntfs3.ko");
 for(int rep=0;rep<7;rep++)for(int x=0;x<7;x++)driver((rep+x)%7,rep);
 ck(!syscall(SYS_delete_module,"ntfs3",0),"unload native");stop(1);
}

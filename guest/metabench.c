/* SPDX-License-Identifier: GPL-2.0-only */
/* Same guest, identical private seeds; durable metadata syscall workloads. */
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
#define GROUP 6
#define REPS 3
static void stop(int good){printf("MBENCH_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL %s errno=%d\n",label,errno);stop(0);}}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static double ms(void){struct timespec t;clock_gettime(CLOCK_MONOTONIC_RAW,&t);return t.tv_sec*1000.0+t.tv_nsec/1000000.0;}
static void path(char *p,size_t n,int i){snprintf(p,n,"/mnt/meta-%02d/file.bin",i);}
#ifdef METABENCH_NAMEEDIT
static void renamed(char *p,size_t n,int i){snprintf(p,n,"/mnt/meta-%02d/renamed.bin",i);}
static void absent(const char *p){struct stat st;ck(stat(p,&st)<0&&errno==ENOENT,"name absent");}
#endif
static void flush(int fd){ck(!syncfs(fd),"syncfs durable metadata");}
static void expected(int i,unsigned char data[96]){
 memset(data,0,96);
 for(int j=16;j<48;j++)data[j]=(i*19+(j-16)*7+13)%251;
 for(int j=24;j<48;j++)data[j]=(i*11+7*23+(j-24)*5+31)%251;
}
static void verify(int i,int fd){
 unsigned char want[96],got[97];struct stat st;expected(i,want);
 ck(!fstat(fd,&st)&&st.st_size==96,"size");
 ck(pread(fd,got,sizeof(got),0)==96&&!memcmp(got,want,96),"payload");
}
static void sample(int rust,int rep,const char *work,int n,double elapsed){
 printf("MBENCH driver=%s workload=%s rep=%d ms=%.3f ops=%d\n",rust?"rustntfs":"ntfs3",work,rep,elapsed,n);
}
static void driver(int rust,int rep){
 const char *dev=rust?"/dev/vda":"/dev/vdb",*fs=rust?"rustntfs":"ntfs3";
 const char *opts=rust?(rep?"experimental_journal":"experimental_journal_init"):"iocharset=utf8";
 ck(!mount(dev,"/mnt",fs,0,opts),"mount");
 int fds[GROUP];char p[96];double total=0;
 for(int x=0;x<GROUP;x++){
  path(p,sizeof(p),rep*GROUP+x);
  double at=ms();int fd=open(p,O_CREAT|O_EXCL|O_RDWR|O_DSYNC,0644);ck(fd>=0,"resident create");flush(fd);total+=ms()-at;fds[x]=fd;
 }
 sample(rust,rep,"create6",GROUP,total);total=0;
 for(int x=0;x<GROUP;x++){
  int i=rep*GROUP+x;unsigned char data[64];for(int j=0;j<64;j++)data[j]=(i*19+j*7+13)%251;
  double at=ms();ck(pwrite(fds[x],data,sizeof(data),16)==sizeof(data),"resident grow");flush(fds[x]);total+=ms()-at;
 }
 sample(rust,rep,"extend6",GROUP,total);total=0;
 for(int k=0;k<8;k++)for(int x=0;x<GROUP;x++){
  int i=rep*GROUP+x;unsigned char data[32];for(int j=0;j<32;j++)data[j]=(i*11+k*23+j*5+31)%251;
  double at=ms();ck(pwrite(fds[x],data,sizeof(data),24)==sizeof(data),"resident overwrite");flush(fds[x]);total+=ms()-at;
 }
 sample(rust,rep,"overwrite48",GROUP*8,total);total=0;
 for(int k=0;k<4;k++)for(int x=0;x<GROUP;x++){
  double at=ms();ck(!ftruncate(fds[x],k%2?96:48),"resident truncate");flush(fds[x]);total+=ms()-at;
 }
 sample(rust,rep,"resize24",GROUP*4,total);
 for(int x=0;x<GROUP;x++)verify(rep*GROUP+x,fds[x]);
#ifdef METABENCH_NAMEEDIT
 total=0;
 for(int x=0;x<GROUP;x++){
  int i=rep*GROUP+x;char dst[96];path(p,sizeof(p),i);renamed(dst,sizeof(dst),i);
  double at=ms();ck(!rename(p,dst),"resident rename");flush(fds[x]);total+=ms()-at;
  absent(p);verify(i,fds[x]);close(fds[x]);
 }
 sample(rust,rep,"rename6",GROUP,total);total=0;
 for(int x=GROUP/2;x<GROUP;x++){
  int i=rep*GROUP+x;char dir[96],dst[96];snprintf(dir,sizeof(dir),"/mnt/meta-%02d",i);renamed(dst,sizeof(dst),i);
  int dfd=open(dir,O_RDONLY|O_DIRECTORY);ck(dfd>=0,"parent directory");
  double at=ms();ck(!unlink(dst),"closed resident unlink");flush(dfd);total+=ms()-at;
  close(dfd);absent(dst);
 }
 sample(rust,rep,"unlink3",GROUP/2,total);
#else
 for(int x=0;x<GROUP;x++)close(fds[x]);
#endif
 ck(!umount("/mnt"),"unmount");
}
static void verify_all(const char *dev,const char *fs,unsigned long flags,const char *opt){
 ck(!mount(dev,"/mnt",fs,flags,opt),"independent reopen");
 for(int i=0;i<GROUP*REPS;i++){
  char p[96];path(p,sizeof(p),i);
#ifdef METABENCH_NAMEEDIT
  absent(p);renamed(p,sizeof(p),i);if(i%GROUP>=GROUP/2){absent(p);continue;}
#endif
  int fd=open(p,O_RDONLY);ck(fd>=0,"reopen");verify(i,fd);close(fd);
 }
 ck(!umount("/mnt"),"unmount reopened");
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);
 mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
 module("/rust_ntfs.ko");module("/ntfs3.ko");
 for(int rep=0;rep<REPS;rep++){driver(!(rep%2),rep);driver(rep%2,rep);}
 verify_all("/dev/vda","rustntfs",0,"experimental_journal");
 verify_all("/dev/vda","ntfs3",MS_RDONLY,"iocharset=utf8");
 verify_all("/dev/vdb","ntfs3",MS_RDONLY,"iocharset=utf8");
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");
 ck(!syscall(SYS_delete_module,"ntfs3",0),"unload native");
 stop(1);
}

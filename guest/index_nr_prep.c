/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
static void stop(int good){printf("INDEX_NR_PREP=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
 int fd=open("/ntfs3.ko",O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),"stock module");close(fd);
 ck(!mount("/dev/vda","/mnt","ntfs3",0,"iocharset=utf8"),"stock RW seed");
 ck(!mkdir("/mnt/wideindex",0755),"wide directory");ck(!mkdir("/mnt/reserve",0755),"reserve directory");
 for(unsigned i=0;i<80;i++){char p[96];snprintf(p,sizeof(p),"/mnt/wideindex/entry-%03u",i);fd=open(p,O_CREAT|O_EXCL|O_WRONLY,0644);if(fd<0)stop(0);close(fd);}
 puts("PASS: 80 ordinarily named files, forcing INDX leaves");
 for(unsigned n=1;n<=3;n++){
   char p[96];snprintf(p,sizeof(p),"/mnt/wideindex/entry-%03u",n<=2?n+4:18);
   fd=open(p,O_WRONLY);ck(fd>=0,"open native mapped target");
   unsigned char x[12*4096];size_t size=n==2?4105:4096;
#ifdef INR_LARGE_PREP
   if(n==3)size=3*4096; /* existing internal separator 018 */
#endif
   for(size_t i=0;i<size;i++)x[i]=(unsigned char)((i*17+n*23)%251+1);
   ck(write(fd,x,size)==(ssize_t)size&&!fsync(fd),"native nonresident initialized data");
   struct stat st;ck(!fstat(fd,&st)&&st.st_size==(off_t)size&&st.st_blocks==(blkcnt_t)(((size+4095)/4096)*8),"actual native cluster count");close(fd);
 }

#ifdef INR_LARGE_PREP
 const unsigned counts[]={3,8,11,12};
 for(unsigned z=0;z<sizeof(counts)/sizeof(counts[0]);z++){
   unsigned n=counts[z];char p[96];snprintf(p,sizeof(p),"/mnt/wideindex/entry-%03u",n+4);
   fd=open(p,O_WRONLY);ck(fd>=0,"open large ordinary mapped target");
   unsigned char x[12*4096];size_t size=n*4096-(n==8?37:0);
   for(size_t i=0;i<size;i++)x[i]=(unsigned char)((i*17+n*23)%251+1);
   ck(write(fd,x,size)==(ssize_t)size&&!fsync(fd),"native larger nonresident complete initialized data");
   struct stat st;ck(!fstat(fd,&st)&&st.st_size==(off_t)size&&st.st_blocks==(blkcnt_t)(n*8),"actual larger native cluster count");close(fd);
 }
#endif
 for(unsigned i=0;i<5;i++){char p[96];snprintf(p,sizeof(p),"/mnt/reserve/anchor-%u",i);fd=open(p,O_CREAT|O_EXCL|O_WRONLY,0644);if(fd<0)stop(0);close(fd);}
 unsigned char b[4096]={0};
 fd=open("/mnt/reserve/crosslink-src",O_CREAT|O_EXCL|O_WRONLY,0644);ck(fd>=0&&write(fd,b,sizeof(b))==sizeof(b)&&!fsync(fd),"source for synthetic crosslink-refusal fixture");close(fd);
 fd=open("/mnt/.rustntfs-journal",O_CREAT|O_EXCL|O_WRONLY,0644);ck(fd>=0,"native journal allocation");for(unsigned i=0;i<64;i++)if(write(fd,b,sizeof(b))!=sizeof(b))stop(0);ck(!fsync(fd),"journal zeroed");close(fd);
 for(unsigned i=0;i<48;i++){char p[96];snprintf(p,sizeof(p),"/mnt/reserve/r-%03u",i);fd=open(p,O_CREAT|O_EXCL|O_WRONLY,0644);if(fd<0)stop(0);close(fd);}
 fd=open("/mnt/reserve/sentinel",O_CREAT|O_EXCL|O_WRONLY,0644);ck(fd>=0,"native high-MFT sentinel");close(fd);sync();
 for(unsigned i=0;i<48;i++){char p[96];snprintf(p,sizeof(p),"/mnt/reserve/r-%03u",i);if(unlink(p))stop(0);}
 puts("PASS: freed initialized MFT slots");sync();ck(!umount("/mnt"),"native clean unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");stop(1);
}

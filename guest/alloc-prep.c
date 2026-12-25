/* SPDX-License-Identifier: GPL-2.0-only */
/* Independent native ntfs3 namespace/journal fixture setup. */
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
static void stop(int good){printf("ALLOC_PREP=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);
 if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
 int fd=open("/ntfs3.ko",O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),"stock module");close(fd);
 ck(!mount("/dev/vda","/mnt","ntfs3",0,"iocharset=utf8"),"stock RW seed");
 ck(!mkdir("/mnt/sandbox",0755),"empty resident I30 directory");
 ck(!mkdir("/mnt/reserve",0755),"native temporary reserve directory");
 // Anchor must not share a physical MFT block with the directory whose
 // index can be torn by a metadata transaction.
 for(unsigned i=0;i<5;i++){char p[96];snprintf(p,sizeof(p),"/mnt/reserve/anchor-%u",i);
   fd=open(p,O_CREAT|O_EXCL|O_WRONLY,0644);if(fd<0)stop(0);close(fd);}
 fd=open("/mnt/.rustntfs-journal",O_CREAT|O_EXCL|O_WRONLY,0644);ck(fd>=0,"native journal allocation");
 unsigned char b[4096]={0};for(unsigned i=0;i<64;i++)if(write(fd,b,sizeof(b))!=sizeof(b))stop(0);
 ck(!fsync(fd),"preallocated clean journal zeros");close(fd);
 fd=open("/mnt/occupied.bin",O_CREAT|O_EXCL|O_WRONLY,0644);ck(fd>=0,"native independent occupied cluster");
 memset(b,0x4f,sizeof(b));ck(write(fd,b,sizeof(b))==sizeof(b),"occupied cluster payload");ck(!fsync(fd),"occupied sync");close(fd);
 for(unsigned i=0;i<40;i++){char p[96];snprintf(p,sizeof(p),"/mnt/reserve/r-%03u",i);
   fd=open(p,O_CREAT|O_EXCL|O_WRONLY,0644);if(fd<0)stop(0);close(fd);}
 fd=open("/mnt/reserve/sentinel",O_CREAT|O_EXCL|O_WRONLY,0644);ck(fd>=0,"native highest-record sentinel");close(fd);
#ifdef RNTFS_CROSS_LINK_PREP
 ck(!mkdir("/mnt/linkdst",0755),"independent empty resident I30 destination");
#endif
#ifdef RNTFS_DIR_MOVE_PREP
 ck(!mkdir("/mnt/linkdst",0755),"native destination ancestor");
 for(unsigned i=0;i<4;i++){char p[96];snprintf(p,sizeof(p),"/mnt/reserve/dpad-a-%u",i);
   fd=open(p,O_CREAT|O_EXCL|O_WRONLY,0644);if(fd<0)stop(0);close(fd);}
 ck(!mkdir("/mnt/linkdst/inner",0755),"nested destination resident leaf");
 for(unsigned i=0;i<4;i++){char p[96];snprintf(p,sizeof(p),"/mnt/reserve/dpad-b-%u",i);
   fd=open(p,O_CREAT|O_EXCL|O_WRONLY,0644);if(fd<0)stop(0);close(fd);}
 ck(!mkdir("/mnt/sandbox/moving",0755),"source directory");
 ck(!mkdir("/mnt/sandbox/moving/child",0755),"nonempty source subtree");
 fd=open("/mnt/sandbox/moving/child/item.txt",O_CREAT|O_EXCL|O_WRONLY,0644);
 ck(fd>=0&&write(fd,"subtree",7)==7&&!fsync(fd),"nested source payload");close(fd);
 for(unsigned i=0;i<4;i++){char p[96];snprintf(p,sizeof(p),"/mnt/reserve/dpad-c-%u",i);
   fd=open(p,O_CREAT|O_EXCL|O_WRONLY,0644);if(fd<0)stop(0);close(fd);}
 ck(!mkdir("/mnt/sandbox/sibling",0755),"destination sharing the old parent as ancestor");
#endif
#ifdef RNTFS_NR_LINK_NATIVE_PREP
 ck(!mkdir("/mnt/linkdst",0755),"native independent destination parent");
 for(unsigned i=0;i<4;i++){char p[96];snprintf(p,sizeof(p),"/mnt/reserve/nrl-pad-%u",i);
   fd=open(p,O_CREAT|O_EXCL|O_WRONLY,0644);if(fd<0)stop(0);close(fd);}
 fd=open("/mnt/sandbox/native.bin",O_CREAT|O_EXCL|O_WRONLY,0644);
 ck(fd>=0,"native nonresident source");
 for(unsigned i=0;i<8192;i+=sizeof(b)){for(unsigned k=0;k<sizeof(b);k++)b[k]=((i+k)*37)%251;ck(write(fd,b,sizeof(b))==sizeof(b),"native file bytes");}
 ck(!fsync(fd),"native source fsync");close(fd);
#endif
 sync();
 for(unsigned i=0;i<40;i++){char p[96];snprintf(p,sizeof(p),"/mnt/reserve/r-%03u",i);if(unlink(p))stop(0);}
 puts("PASS: stock allocated and freed initialized MFT entries");
 sync();ck(!umount("/mnt"),"stock clean unmount");
 ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");
 stop(1);
}

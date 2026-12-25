/* SPDX-License-Identifier: GPL-2.0-only */
/* Exercise physically discontiguous data plans and partial edge blocks. */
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
#include <unistd.h>
#define BLK 4096
#define LEN (96*BLK)
static unsigned char expected[LEN], got[LEN], buf[128*1024];
static void stop(int good){printf("JFRAG_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void verify(int fd){ck(pread(fd,got,LEN,0)==LEN&&!memcmp(got,expected,LEN),"exact complete fragmented file");}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);
 mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
 module("/rust_ntfs.ko");
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal_init"),"journal mount");
 int fd=open("/mnt/fragment.bin",O_RDWR|O_DSYNC);ck(fd>=0,"fragmented file open");
 for(size_t i=0;i<LEN;i++)expected[i]=((i/BLK)*17+(i%BLK)*31)%251;
 verify(fd);
 const size_t offsets[]={17,31*BLK,64*BLK+123};
 const size_t lengths[]={32*BLK-34,32*BLK,32*BLK-123};
 for(int x=0;x<3;x++){
  for(size_t i=0;i<lengths[x];i++)buf[i]=(i*19+x*37+73)%251;
  ck(pwrite(fd,buf,lengths[x],offsets[x])==(ssize_t)lengths[x],"journal fragmented write");
  memcpy(expected+offsets[x],buf,lengths[x]);
  ck(!fsync(fd),"fsync");verify(fd);
 }
 close(fd);ck(!umount("/mnt"),"unmount committed");
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"journal reopen");
 fd=open("/mnt/fragment.bin",O_RDONLY);ck(fd>=0,"reopen fragmented");verify(fd);close(fd);
 ck(!umount("/mnt"),"unmount reopened");
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"native RO mount");
 fd=open("/mnt/fragment.bin",O_RDONLY);ck(fd>=0,"open native");verify(fd);close(fd);
 ck(!umount("/mnt"),"native unmount");
 ck(!syscall(SYS_delete_module,"ntfs3",0),"unload native");
 stop(1);
}

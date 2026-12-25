/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <stdlib.h>
#include <stdio.h>
#include <unistd.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <linux/reboot.h>
#include <sys/syscall.h>
#include <sys/stat.h>
#include <sys/mman.h>
#include <fcntl.h>
#include <string.h>
#include <errno.h>
static void stop(int ok) { printf("ATTRLIST_GUEST=%s\n",ok?"PASS":"FAIL"); fflush(stdout); sync(); reboot(LINUX_REBOOT_CMD_POWER_OFF); for(;;)pause(); }
static void check(int ok,const char*what){if(!ok){fprintf(stderr,"FAIL: %s (%s)\n",what,strerror(errno));stop(0);} printf("PASS: %s\n",what);}
static void module(const char*p){int fd=open(p,O_RDONLY);check(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static unsigned char expected[255123],got[255123];
static void verify(const char*fs,const char*dev){
 check(!mount(dev,"/mnt",fs,MS_RDONLY,NULL),"ro mount");
 int fd=open("/mnt/large.bin",O_RDONLY);check(fd>=0,"open split data");
 check(pread(fd,got,sizeof(got),0)==sizeof(got)&&!memcmp(got,expected,sizeof(got)),"full split extent read");
 check(pread(fd,got,421,31*4096-200)==421&&!memcmp(got,expected+31*4096-200,421),"cross-extent unaligned");
 unsigned char*p=mmap(NULL,sizeof(got),PROT_READ,MAP_PRIVATE,fd,0);
 check(p!=MAP_FAILED&&!memcmp(p,expected,sizeof(got)),"mmap split data");
 munmap(p,sizeof(got));close(fd);
 check(!umount("/mnt"),"unmount");
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);
 check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
 for(size_t i=0;i<sizeof(expected);i++)expected[i]=(i*37+(i>>9)+13)%251;
 module("/rust_ntfs.ko");verify("rustntfs","/dev/vda");verify("rustntfs","/dev/vde");verify("rustntfs","/dev/vdf");verify("rustntfs","/dev/vdg");
 for(char c='b';c<='d';c++){
  char dev[]="/dev/vda";dev[7]=c;
  check(!mount(dev,"/mnt","rustntfs",MS_RDONLY,NULL),"bad-list mount");
  int fd=open("/mnt/large.bin",O_RDONLY);check(fd<0,"invalid extent rejected");
  check(!umount("/mnt"),"bad-list unmount");
 }
 check(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");
 module("/ntfs3.ko");verify("ntfs3","/dev/vda");verify("ntfs3","/dev/vde");verify("ntfs3","/dev/vdf");verify("ntfs3","/dev/vdg");stop(1);
}

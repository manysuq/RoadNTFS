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
#include <fcntl.h>
#include <dirent.h>
#include <string.h>
#include <errno.h>
static void stop(int ok) { printf("MFTLIST_GUEST=%s\n",ok?"PASS":"FAIL"); fflush(stdout); sync(); reboot(LINUX_REBOOT_CMD_POWER_OFF); for(;;)pause(); }
static void check(int ok,const char*what){if(!ok){fprintf(stderr,"FAIL: %s (%m)\n",what);stop(0);} printf("PASS: %s\n",what);}
static void module(const char*p){int fd=open(p,O_RDONLY);check(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static unsigned char expected[255123],out[255123];
static void __attribute__((unused)) verify(const char*fs,const char*dev){
 check(!mount(dev,"/mnt",fs,MS_RDONLY,NULL),"ro mount split MFT");
 int fd=open("/mnt/large.bin",O_RDONLY);check(fd>=0,"lookup in second MFT segment");
 check(pread(fd,out,sizeof(out),0)==sizeof(out)&&!memcmp(out,expected,sizeof(out)),"second MFT extent file payload");
 close(fd);check(!umount("/mnt"),"unmount");
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);
 check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
 for(size_t i=0;i<sizeof(expected);i++)expected[i]=(i*37+(i>>9)+13)%251;
 module("/rust_ntfs.ko");
#ifdef MFTLIST_RW_REFUSE
 check(mount("/dev/vda","/mnt","rustntfs",0,"experimental_overwrite")<0&&errno==EOPNOTSUPP,"listed MFT explicitly forbids RW");
#else
 verify("rustntfs","/dev/vda");verify("rustntfs","/dev/vdb");
 check(mount("/dev/vdc","/mnt","rustntfs",MS_RDONLY,NULL)<0,"unreachable MFT extension refused");
 check(mount("/dev/vdd","/mnt","rustntfs",MS_RDONLY,NULL)<0,"wrong MFT extension generation refused");
 check(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");
 module("/ntfs3.ko");verify("ntfs3","/dev/vda");verify("ntfs3","/dev/vdb");
#endif
 stop(1);
}

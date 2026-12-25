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
#include <dirent.h>
#include <string.h>
#include <errno.h>
static void stop(int ok) { printf("SECTOR_GUEST=%s\n",ok?"PASS":"FAIL"); fflush(stdout); sync(); reboot(LINUX_REBOOT_CMD_POWER_OFF); for(;;)pause(); }
static void check(int ok,const char*what){if(!ok){fprintf(stderr,"FAIL: %s (%m)\n",what);stop(0);} printf("PASS: %s\n",what);}
static void module(const char*p){int fd=open(p,O_RDONLY);check(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static unsigned char expected[255123],out[255123];
static void __attribute__((unused)) verify(const char*fs){
 check(!mount("/dev/vda","/mnt",fs,MS_RDONLY,NULL),"ro native logical-sector mount");
 int fd=open("/mnt/large.bin",O_RDONLY);check(fd>=0,"lookup larger record");
 check(pread(fd,out,sizeof(out),0)==sizeof(out)&&!memcmp(out,expected,sizeof(out)),"large file exact payload");
 check(pread(fd,out,4096,4093)==4096&&!memcmp(out,expected+4093,4096),"unaligned-sector boundary pread");
 unsigned char*p=mmap(NULL,sizeof(out),PROT_READ,MAP_PRIVATE,fd,0);check(p!=MAP_FAILED&&!memcmp(p,expected,sizeof(out)),"mmap data");munmap(p,sizeof(out));close(fd);
 fd=open("/mnt/resident.bin",O_RDONLY);check(fd>=0&&read(fd,out,4096)==2000,"2000-byte resident/nonresident payload");
 for(unsigned i=0;i<2000;i++)if(out[i]!=(i*17)%251)check(0,"resident bytes");
 close(fd);check(1,"2000-byte payload exact");
 DIR*d=opendir("/mnt");check(d!=NULL,"root directory");
 struct dirent*e;unsigned count=0;while((e=readdir(d)))if(!strncmp(e->d_name,"entry-",6))count++;
 check(count==80,"80 index entries on larger sector volume");closedir(d);
 for(unsigned i=0;i<80;i++){char path[80];snprintf(path,sizeof(path),"/mnt/entry-%03u",i);fd=open(path,O_RDONLY);if(fd<0)check(0,"indexed lookup");close(fd);}
 check(1,"all indexed lookup names");check(!umount("/mnt"),"unmount");
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);
 check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
 module("/rust_ntfs.ko");
#ifdef SECTOR_RW_REFUSE
 check(mount("/dev/vda","/mnt","rustntfs",0,"experimental_overwrite")<0&&errno==EOPNOTSUPP,"non-512 geometry explicitly forbids RW");
#else
 for(size_t i=0;i<sizeof(expected);i++)expected[i]=(i*37+(i>>9)+13)%251;
 verify("rustntfs");check(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");verify("ntfs3");
#endif
 stop(1);
}

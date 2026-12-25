/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <linux/reboot.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>
static void stop(int good){printf("MFTGROUP_MOUNT_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL %s errno=%d\n",label,errno);stop(0);}}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void unload(const char *name){ck(!syscall(SYS_delete_module,name,0),"unload");}
static uint64_t __attribute__((unused)) now(void){struct timespec t;ck(!clock_gettime(CLOCK_MONOTONIC_RAW,&t),"clock");return (uint64_t)t.tv_sec*1000000000ull+t.tv_nsec;}
static void verify(void){DIR *d=opendir("/mnt/sandbox");ck(d!=NULL,"sandbox directory");struct dirent *e;while((e=readdir(d)))ck(!strcmp(e->d_name,".")||!strcmp(e->d_name,".."),"expected empty sandbox");closedir(d);}
#ifndef MFTGROUP_MOUNT_INIT
static void drop(void){sync();int fd=open("/proc/sys/vm/drop_caches",O_WRONLY);ck(fd>=0&&write(fd,"3\n",2)==2,"drop guest caches only");close(fd);}
static void mounted(int variant,int cold,unsigned rep){
 const char *dev=variant?"/dev/vdb":"/dev/vda";const char *name=variant?"baseline":"grouped";
 module(variant?"/rust_ntfs_old.ko":"/rust_ntfs.ko");if(cold)drop();
 uint64_t t=now();ck(!mount(dev,"/mnt","rustntfs",0,"experimental_journal"),"clean journal mount");
 uint64_t ns=now()-t;verify();ck(!umount("/mnt"),"clean unmount");unload("rust_ntfs");
 printf("MOUNT %s %s %u %" PRIu64 "\n",name,cold?"cold":"repeat",rep,ns);
}
#endif
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 umask(022);mkdir("/dev",0755);mkdir("/mnt",0755);mkdir("/proc",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");ck(!mount("proc","/proc","proc",0,NULL),"guest proc");
#ifdef MFTGROUP_MOUNT_INIT
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal_init"),"init clean journal");verify();ck(!umount("/mnt"),"clean init unmount");unload("rust_ntfs");
#else
 // Warm-ish repeat and forced guest-cache-cold comparisons. Driver order
 // alternates within each regime; module loading and verify are excluded.
 for(int cold=0;cold<=1;cold++)for(unsigned r=0;r<12;r++){mounted(r%2,cold,r);mounted(!(r%2),cold,r);}
 module("/ntfs3.ko");for(int i=0;i<2;i++){ck(!mount(i?"/dev/vdb":"/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock native verify mount");verify();ck(!umount("/mnt"),"native unmount");}unload("ntfs3");
#endif
 stop(1);
}

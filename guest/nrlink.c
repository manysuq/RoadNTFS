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
#ifdef NRLINK_NATIVE
#define PATH "/mnt/sandbox/native.bin"
#else
#define PATH "/mnt/sandbox/alloc.txt"
#endif
#ifdef NRLINK_CROSS
#define ALIAS "/mnt/linkdst/alias.txt"
#define THIRD "/mnt/linkdst/third.txt"
#else
#define ALIAS "/mnt/sandbox/alias.txt"
#define THIRD "/mnt/sandbox/third.txt"
#endif
#ifndef NRLINK_CLUSTERS
#define NRLINK_CLUSTERS 2
#endif
static unsigned char expected[16384],buf[16384];static size_t size;static unsigned clusters=NRLINK_CLUSTERS;
static void stop(int good){printf("NRLINK_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void unload(const char *p){ck(!syscall(SYS_delete_module,p,0),"unload");}
static void journal(const char *opt){ck(!mount("/dev/vda","/mnt","rustntfs",0,opt),"journal mount");}
static void baseline(void){
#ifdef NRLINK_NATIVE
 size=8192;for(size_t i=0;i<size;i++)expected[i]=(i*37)%251;
#else
 memset(expected,0,sizeof(expected));memcpy(expected,"basePOST",8);memcpy(expected+700,"NEWDATA!",8);
#if NRLINK_CLUSTERS == 1
 size=708;
#else
 static const char payload[]="CROSS-BOUNDARY!";memcpy(expected+4090,payload,sizeof(payload)-1);memcpy(expected+4093,"SPAN123",7);size=4090+sizeof(payload)-1;
#if NRLINK_CLUSTERS == 4 && !defined(NRLINK_PREP)
 size=16384;
#endif
#endif
#endif
}
static struct stat statfd(int fd){struct stat s;ck(!fstat(fd,&s),"fstat");return s;}
static void verify_fd(int fd,unsigned count){
 struct stat s=statfd(fd);ck(s.st_size==(off_t)size&&s.st_nlink==count&&s.st_blocks==(blkcnt_t)(clusters*8),"exact size/link count/allocated sectors");
 ck(pread(fd,buf,sizeof(buf),0)==(ssize_t)size&&!memcmp(buf,expected,size),"exact nonresident bytes");ck(!pread(fd,buf,1,size),"EOF");
}
static unsigned long ino(const char *path,unsigned count){int fd=open(path,O_RDONLY);ck(fd>=0,"open by name");verify_fd(fd,count);unsigned long i=statfd(fd).st_ino;close(fd);return i;}
static void check_links(int two){unsigned long a=ino(PATH,two?2:1);if(two)ck(a==ino(ALIAS,2),"both names same inode");else ck(access(ALIAS,F_OK)<0&&errno==ENOENT,"secondary name absent");}
static void native(int two){unload("rust_ntfs");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 remount");check_links(two);ck(!umount("/mnt"),"native unmount");unload("ntfs3");}
static void __attribute__((unused)) cut(void){for(;;){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);usleep(50000);}}
static void __attribute__((unused)) smoke(void){
 int fd=open(PATH,O_RDWR);ck(fd>=0,"open original");struct stat before=statfd(fd);verify_fd(fd,1);
 ck(!link(PATH,ALIAS),"create second nonresident hardlink");verify_fd(fd,2);ck(ino(ALIAS,2)==before.st_ino,"new VFS dentry shares inode");
 ck(link(PATH,ALIAS)<0&&errno==EEXIST,"duplicate hardlink refused");
 ck(link(PATH,THIRD)<0&&errno==EOPNOTSUPP,"third link conservatively unsupported");
 ck(ftruncate(fd,size+1)<0&&errno==EOPNOTSUPP,"multi-link resize unsupported");
 ck(rename(PATH,THIRD)<0&&errno==EOPNOTSUPP,"multi-link rename unsupported");
 size_t off=clusters==1?700:4092;
 unsigned char saved[8];memcpy(saved,expected+off,8);
 ck(pwrite(fd,"ALIASED!",8,off)==8,"ordinary overwrite shared by both links");memcpy(expected+off,"ALIASED!",8);
 int alt=open(ALIAS,O_RDWR);ck(alt>=0,"alias FD");verify_fd(alt,2);ck(pwrite(alt,saved,8,off)==8,"restore original bytes through alias");memcpy(expected+off,saved,8);verify_fd(fd,2);
 close(alt);close(fd);ck(!umount("/mnt"),"clean hardlinked unmount");native(1);
 module("/rust_ntfs.ko");journal("experimental_journal");check_links(1);fd=open(PATH,O_RDWR);ck(fd>=0,"open FD before unlink original");
 ck(!unlink(PATH),"remove original link while FD open");ck(access(PATH,F_OK)<0&&errno==ENOENT,"original absent");verify_fd(fd,1);ck(ino(ALIAS,1)==before.st_ino,"remaining path same inode");
 ck(unlink(ALIAS)<0&&errno==EBUSY,"last link with open FD safely refused");
#ifndef NRLINK_NATIVE
 unsigned char last=expected[size-1];
 ck(!ftruncate(fd,size-1),"remaining singly linked file may shrink");size--;verify_fd(fd,1);
 ck(pwrite(fd,&last,1,size)==1,"restore EOF through remaining linked FD");expected[size++]=last;verify_fd(fd,1);
#endif
 ck(!link(ALIAS,PATH),"restore original name by second link");verify_fd(fd,2);
 ck(!unlink(ALIAS),"remove other alias while FD valid");verify_fd(fd,1);ck(ino(PATH,1)==before.st_ino,"original remaining identity");
 close(fd);ck(!umount("/mnt"),"clean final unlink");native(0);
}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");baseline();
#if defined(NRLINK_PREP)
 clusters=2;journal("experimental_journal");check_links(0);
 int fd=open(PATH,O_RDWR);ck(fd>=0,"open two-cluster source");ck(!ftruncate(fd,12288),"grow to three");size=12288;clusters=3;verify_fd(fd,1);
 ck(!ftruncate(fd,16384),"grow to four");size=16384;clusters=4;verify_fd(fd,1);close(fd);ck(!umount("/mnt"),"clean growth unmount");native(0);stop(1);
#elif defined(NRLINK_INIT)
 journal("experimental_journal_init");check_links(0);ck(!umount("/mnt"),"clean native fixture init");native(0);stop(1);
#elif defined(NRLINK_SMOKE)
 journal("experimental_journal");smoke();stop(1);
#elif defined(NRLINK_ADD_INIT)
 journal("experimental_journal");check_links(0);ck(!link(PATH,ALIAS),"prepare two links");check_links(1);ck(!umount("/mnt"),"unmount two links");native(1);stop(1);
#elif defined(NRLINK_ADD_FAIL) || defined(NRLINK_REMOVE_FAIL)
 int remove=0;
#ifdef NRLINK_REMOVE_FAIL
 remove=1;
#endif
 journal("experimental_journal");check_links(remove);int rc=remove?unlink(ALIAS):link(PATH,ALIAS);
 if(!rc){check_links(!remove);ck(!umount("/mnt"),"completed unmount");native(!remove);puts("METADATA_FAULT_SWEEP_COMPLETE");stop(1);}
 ck(errno==EIO,"injected metadata fault EIO");ck((remove?unlink(ALIAS):link(PATH,ALIAS))<0,"latched namespace");cut();
#elif defined(NRLINK_RECOVERY_FAIL)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"injected/tampered recovery refused");cut();
#elif defined(NRLINK_ONE) || defined(NRLINK_TWO)
 int two=0;
#ifdef NRLINK_TWO
 two=1;
#endif
 journal("experimental_journal");check_links(two);ck(!umount("/mnt"),"recovery unmount");native(two);stop(1);
#elif defined(NRLINK_REFUSE)
 if(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0){ck(errno==EUCLEAN||errno==EIO||errno==EOPNOTSUPP,"corrupt metadata refused at mount");stop(1);}
 check_links(0);ck(link(PATH,ALIAS)<0&&(errno==EUCLEAN||errno==EIO||errno==EOPNOTSUPP),"nonresident ownership refused");check_links(0);ck(!umount("/mnt"),"refused clean unmount");stop(1);
#else
#error test mode required
#endif
}

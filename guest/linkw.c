/* SPDX-License-Identifier: GPL-2.0-only */
/* Bounded hardlink actual VFS/NTFS fixture, guest PID1 only. */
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
#define PATH "/mnt/sandbox/alloc.txt"
#ifdef LINKW_CROSS
#define ALIAS "/mnt/linkdst/alias.txt"
#define THIRD "/mnt/linkdst/third.txt"
#else
#define ALIAS "/mnt/sandbox/alias.txt"
#define THIRD "/mnt/sandbox/third.txt"
#endif
static void stop(int good){printf("LINKW_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void unload(const char *p){ck(!syscall(SYS_delete_module,p,0),"unload");}
static void journal(void){ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"journal mount");}
static struct stat statfd(int fd){struct stat s;ck(!fstat(fd,&s),"fstat");return s;}
static void verify_fd(int fd,unsigned count,const char *data,size_t size){
    struct stat s=statfd(fd);char b[32];ck(s.st_size==(off_t)size&&s.st_nlink==count&&s.st_blocks==0,"exact size/link count/resident blocks");
    ck(pread(fd,b,sizeof(b),0)==(ssize_t)size&&!memcmp(b,data,size),"exact resident bytes");
}
static unsigned long ino(const char *path,unsigned count,const char *data,size_t size){
    int fd=open(path,O_RDONLY);ck(fd>=0,"open by name");verify_fd(fd,count,data,size);unsigned long i=statfd(fd).st_ino;close(fd);return i;
}
static void check_links(int two){unsigned long a=ino(PATH,two?2:1,"base",4);if(two)ck(a==ino(ALIAS,2,"base",4),"both names same inode");
    else ck(access(ALIAS,F_OK)<0&&errno==ENOENT,"secondary name absent");}
static void native(int two){unload("rust_ntfs");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 remount");check_links(two);ck(!umount("/mnt"),"native unmount");unload("ntfs3");}
static void __attribute__((unused)) cut(void){for(;;){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);usleep(50000);}}
static void __attribute__((unused)) smoke(void){
    int fd=open(PATH,O_RDWR);ck(fd>=0,"open original");struct stat before=statfd(fd);verify_fd(fd,1,"base",4);
    ck(!link(PATH,ALIAS),"create second hardlink");verify_fd(fd,2,"base",4);ck(ino(ALIAS,2,"base",4)==before.st_ino,"new VFS dentry shares inode");
    ck(link(PATH,ALIAS)<0&&errno==EEXIST,"duplicate hardlink refused");
    ck(link(PATH,THIRD)<0&&errno==EOPNOTSUPP,"third link conservatively unsupported");
    ck(ftruncate(fd,12)<0&&errno==EOPNOTSUPP,"multi-link resize unsupported");
    ck(rename(PATH,THIRD)<0&&errno==EOPNOTSUPP,"multi-link rename unsupported");
    ck(pwrite(fd,"TEST",4,0)==4,"ordinary same-size update shared by both links");
    int alt=open(ALIAS,O_RDWR);ck(alt>=0,"open alias FD");verify_fd(alt,2,"TEST",4);
    ck(pwrite(alt,"base",4,0)==4,"restore bytes through alias FD");verify_fd(fd,2,"base",4);
    close(alt);close(fd);ck(!umount("/mnt"),"clean hardlinked unmount");native(1);
    module("/rust_ntfs.ko");journal();check_links(1);fd=open(PATH,O_RDWR);ck(fd>=0,"open FD before unlink of original name");
    ck(!unlink(PATH),"remove original link while FD open");ck(access(PATH,F_OK)<0&&errno==ENOENT,"original path gone");verify_fd(fd,1,"base",4);
    ck(ino(ALIAS,1,"base",4)==before.st_ino,"remaining path same inode");
    ck(unlink(ALIAS)<0&&errno==EBUSY,"last link with open FD safely refused");
    ck(!ftruncate(fd,8),"remaining singly linked resident can grow");char larger[8]={'b','a','s','e',0,0,0,0};verify_fd(fd,1,larger,8);
    ck(!ftruncate(fd,4),"shrink to original bytes");verify_fd(fd,1,"base",4);
    ck(!link(ALIAS,PATH),"restore original name by second link");verify_fd(fd,2,"base",4);
    ck(!unlink(ALIAS),"remove other opened alias while FD valid");verify_fd(fd,1,"base",4);
    ck(ino(PATH,1,"base",4)==before.st_ino,"original remaining identity");
#ifdef LINKW_CROSS
    ck(!link(PATH,"/mnt/linkdst/alloc.txt"),"identical basename in another parent");
    ck(ino("/mnt/linkdst/alloc.txt",2,"base",4)==before.st_ino,"same name distinct parent identity");
    ck(!unlink("/mnt/linkdst/alloc.txt"),"select matching parent, not other same basename");
    verify_fd(fd,1,"base",4);ck(ino(PATH,1,"base",4)==before.st_ino,"source matching basename remains");
#endif

    close(fd);ck(!umount("/mnt"),"clean final unlink");native(0);
}
int main(void){
    setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
    mkdir("/dev",0755);mkdir("/mnt",0755);
    ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#if defined(LINKW_SMOKE)
    journal();smoke();stop(1);
#elif defined(LINKW_ADD_INIT)
    journal();check_links(0);ck(!link(PATH,ALIAS),"prepare two links");check_links(1);ck(!umount("/mnt"),"unmount two links");native(1);stop(1);
#elif defined(LINKW_ADD_FAIL) || defined(LINKW_REMOVE_FAIL)
    int remove=0;
#ifdef LINKW_REMOVE_FAIL
    remove=1;
#endif
    journal();check_links(remove);
    int rc=remove?unlink(ALIAS):link(PATH,ALIAS);
    if(!rc){check_links(!remove);ck(!umount("/mnt"),"completed unmount");native(!remove);puts("METADATA_FAULT_SWEEP_COMPLETE");stop(1);}
    ck(errno==EIO,"injected metadata fault EIO");ck((remove?unlink(ALIAS):link(PATH,ALIAS))<0,"latched namespace");cut();
#elif defined(LINKW_RECOVERY_FAIL)
    ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"injected/tampered recovery refused");cut();
#elif defined(LINKW_ONE) || defined(LINKW_TWO)
    int two=0;
#ifdef LINKW_TWO
    two=1;
#endif
    journal();check_links(two);ck(!umount("/mnt"),"recovery unmount");native(two);stop(1);
#else
#error test mode required
#endif
}

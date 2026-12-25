/* SPDX-License-Identifier: GPL-2.0-only */
/* Strict staged data through bulk growth and bounded allocated hardlinks. */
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
#define B 4096
#ifdef SF_NATIVE
#define TARGET "/mnt/sandbox/native.bin"
#else
#define TARGET "/mnt/sandbox/alloc.txt"
#endif
#ifdef SF_CROSS
#define ALIAS "/mnt/linkdst/alias.txt"
#define THIRD "/mnt/linkdst/third.txt"
#else
#define ALIAS "/mnt/sandbox/alias.txt"
#define THIRD "/mnt/sandbox/third.txt"
#endif
#define BULKSIZE (11*B+333)
static const char __attribute__((unused)) bulk[]="BULK-EXTEND-NEW!";
static void stop(int good){printf("STAGINGFINAL2_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void __attribute__((unused)) cut(void){for(;;){puts("STAGINGFINAL2_POWER_CUT_READY");fflush(stdout);usleep(50000);}}
static void pattern(unsigned char *p,int phase,size_t n){for(size_t i=0;i<n;i++)p[i]=(i*19+phase*37+73)%251;}
static int __attribute__((unused)) stage(const char *p){int fd=open(p,O_RDWR);ck(fd>=0,"open allocated inode for pending data");unsigned char b[37];pattern(b,0,37);ck(pwrite(fd,b,37,13)==37,"first staged bytes");size_t n=SF_CLUSTERS>1?4:19;off_t off=SF_CLUSTERS>1?B+2:101;pattern(b,1,n);ck(pwrite(fd,b,n,off)==(ssize_t)n,"second staged bytes");return fd;}
static void __attribute__((unused)) verify_patch(const char *p){int fd=open(p,O_RDONLY);ck(fd>=0,"native staged data reopen");unsigned char a[37],b[37];pattern(a,0,37);ck(pread(fd,b,37,13)==37&&!memcmp(a,b,37),"native first staged bytes");size_t n=SF_CLUSTERS>1?4:19;off_t off=SF_CLUSTERS>1?B+2:101;pattern(a,1,n);ck(pread(fd,b,n,off)==(ssize_t)n&&!memcmp(a,b,n),"native second staged bytes");close(fd);}
static struct stat checkstat(const char *p){struct stat s;ck(!stat(p,&s),"stat named source/alias");return s;}
static void __attribute__((unused)) links(int two){struct stat a=checkstat(TARGET),b;ck(a.st_nlink==(nlink_t)(two?2:1)&&a.st_blocks==(blkcnt_t)(SF_CLUSTERS*8),"exact link count and allocated sectors");if(two){b=checkstat(ALIAS);ck(a.st_ino==b.st_ino&&a.st_size==b.st_size&&b.st_nlink==2,"alias preserves source inode identity and size");}else ck(stat(ALIAS,&b)<0&&errno==ENOENT,"secondary name absent");}
static void __attribute__((unused)) bulkstat(int after){struct stat s=checkstat(TARGET);ck(s.st_size==(off_t)(after?BULKSIZE:12288+15)&&s.st_blocks==(blkcnt_t)((after?12:4)*8),"exact bulk size and physical sectors");}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);umask(022);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#if defined(SF_RECOVER_BULK)||defined(SF_RECOVER_ADD)||defined(SF_RECOVER_REMOVE)
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"recover prior DATA only");
 #ifdef SF_RECOVER_BULK
 bulkstat(0);
 #else
 links(
 #ifdef SF_RECOVER_REMOVE
 1
 #else
 0
 #endif
 );
 #endif
 ck(!umount("/mnt"),"clean recovery unmount");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload recovered Rust");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock recovered RO");
 #ifdef SF_RECOVER_BULK
 bulkstat(0);
 #else
 links(
 #ifdef SF_RECOVER_REMOVE
 1
 #else
 0
 #endif
 );
 #endif
 ck(!umount("/mnt"),"native recovery unmount");stop(1);
#elif defined(SF_VERIFY_BULK)||defined(SF_VERIFY_ADD)||defined(SF_VERIFY_REMOVE)
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock native RO");verify_patch(TARGET);
 #ifdef SF_VERIFY_BULK
 bulkstat(1);int fd=open(TARGET,O_RDONLY);char buf[sizeof(bulk)];ck(fd>=0&&pread(fd,buf,sizeof(bulk)-1,BULKSIZE-(sizeof(bulk)-1))==sizeof(bulk)-1&&!memcmp(buf,bulk,sizeof(bulk)-1),"native far-offset payload");close(fd);
 #else
 links(
 #ifdef SF_VERIFY_ADD
 1
 #else
 0
 #endif
 );
 #ifdef SF_VERIFY_ADD
 verify_patch(ALIAS);
 #endif
 #endif
 ck(!umount("/mnt"),"native unmount");stop(1);
#else
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal,experimental_deferred_data"),"strict staged mount");
 #if defined(SF_BULK)||defined(SF_BULK_FAIL)
 bulkstat(0);int fd=stage(TARGET);
 #ifdef SF_BULK_FAIL
 ck(pwrite(fd,bulk,sizeof(bulk)-1,BULKSIZE-(sizeof(bulk)-1))<0&&errno==EIO,"actual prior DATA EIO blocks bulk allocation");ck(fsync(fd)<0&&errno==EIO,"durability error latched");
 #else
 ck(pwrite(fd,bulk,sizeof(bulk)-1,BULKSIZE-(sizeof(bulk)-1))==sizeof(bulk)-1,"staged fragmented old prefix grows to twelve clusters");bulkstat(1);
 #endif
 #elif defined(SF_ADD)||defined(SF_ADD_FAIL)
 links(0);int fd=stage(TARGET);
 #ifdef SF_ADD_FAIL
 ck(link(TARGET,ALIAS)<0&&errno==EIO,"actual prior DATA EIO blocks allocated hardlink add");ck(fsync(fd)<0&&errno==EIO,"durability error latched");
 #else
 ck(!link(TARGET,ALIAS),"allocated hardlink add after same-inode stage");links(1);(void)fd;
 #endif
 #elif defined(SF_REMOVE)||defined(SF_REMOVE_FAIL)||defined(SF_NOOP_LINKED)
 links(1);int fd=stage(ALIAS);
 #ifdef SF_NOOP_LINKED
 struct stat s=checkstat(TARGET);ck(!ftruncate(fd,s.st_size),"equal-size linked truncate no-op");ck(link(TARGET,THIRD)<0&&errno==EOPNOTSUPP,"third link early refusal");ck(ftruncate(fd,s.st_size+1)<0&&errno==EOPNOTSUPP,"linked growth early refusal");ck(ftruncate(fd,s.st_size-1)<0&&errno==EOPNOTSUPP,"linked shrink early refusal");ck(pwrite(fd,"X",1,s.st_size)<0&&errno==EOPNOTSUPP,"linked extending pwrite early refusal");links(1);
 #elif defined(SF_REMOVE_FAIL)
 ck(unlink(ALIAS)<0&&errno==EIO,"actual prior DATA EIO blocks allocated hardlink remove");ck(fsync(fd)<0&&errno==EIO,"durability error latched");
 #else
 ck(!unlink(ALIAS),"remove staged alias while FD remains open");links(0);struct stat s;ck(!fstat(fd,&s)&&s.st_nlink==1&&s.st_ino==checkstat(TARGET).st_ino,"held alias FD preserves allocated inode");
 #endif
 #elif defined(SF_NOOP_WIDE)
 bulkstat(1);int fd=stage(TARGET);ck(!ftruncate(fd,BULKSIZE),"equal-size twelve-cluster truncate no-op");ck(ftruncate(fd,12*B+1)<0&&errno==EOPNOTSUPP,"bulk cap exceeded early refusal");ck(link(TARGET,ALIAS)<0&&errno==EOPNOTSUPP,"large nonresident link early refusal");ck(unlink(TARGET)<0&&errno==EBUSY,"open last link early refusal");
 #else
 #error scenario required
 #endif
 cut();
#endif
 return 125;
}

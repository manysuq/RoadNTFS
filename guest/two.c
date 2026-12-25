/* SPDX-License-Identifier: GPL-2.0-only */
/* Actual 1->2 allocation, adjacent / signed noncontiguous mapping pairs. */
#define _GNU_SOURCE
#ifdef RNTFS_BATCH_ALLOC_TEST
#define SMALL_JOURNAL_OPTIONS "experimental_journal,experimental_batch_alloc"
#else
#define SMALL_JOURNAL_OPTIONS "experimental_journal"
#endif
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/statfs.h>
#include <sys/syscall.h>
#include <unistd.h>
#define FIRST "/mnt/sandbox/alloc.txt"
#define SECOND "/mnt/sandbox/truncate.txt"
#define THIRD "/mnt/sandbox/third.txt"
#if defined(TWO_BACK) || defined(TWO_BACK_FAIL) || defined(TWO_BACK_RECOVER_OLD) || defined(TWO_BACK_RECOVER_NEW)
#define TWO_BACK_TARGET
#define PATH SECOND
#else
#define PATH FIRST
#endif
static unsigned char expected[8192],buf[8192];static size_t size;
static const char payload[]="CROSS-BOUNDARY!";
static void stop(int good){printf("TWO_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) mountjournal(void){ck(!mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS),"explicit journal mount");}
static void __attribute__((unused)) baseline(void){memset(expected,0,sizeof(expected));
#ifdef TWO_BACK_TARGET
 memcpy(expected,"KEEP",4);memcpy(expected+4090,"LAST",4);size=4096;
#else
 memcpy(expected,"basePOST",8);memcpy(expected+700,"NEWDATA!",8);size=708;
#endif
}
static void __attribute__((unused)) cross(void){baseline();memcpy(expected+4090,payload,sizeof(payload)-1);size=4090+sizeof(payload)-1;}
static void verify_fd(int fd){struct stat st;ck(!fstat(fd,&st)&&st.st_size==(off_t)size,"size exact");
 ck(st.st_blocks==(size>4096?16:size?8:0),"physical allocated sectors exact");
 ck(pread(fd,buf,sizeof(buf),0)==(ssize_t)size&&!memcmp(buf,expected,size),"exact logical bytes including zero gap");
 ck(pread(fd,buf,1,size)==0,"exact EOF");}
static void verify(void){int fd=open(PATH,O_RDONLY);ck(fd>=0,"open verification file");verify_fd(fd);close(fd);}
static unsigned long long __attribute__((unused)) native(void){
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 RO mount");verify();
 struct statfs st;ck(!statfs("/mnt",&st)&&st.f_bsize==4096,"stock statfs 4KiB geometry");
 printf("NATIVE_FREE_CLUSTERS=%llu\n",(unsigned long long)st.f_bfree);
 ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");
 return (unsigned long long)st.f_bfree;
}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#if defined(TWO_PREP_ADJACENT)
 module("/rust_ntfs.ko");mountjournal();baseline();verify();
 int fd=open(SECOND,O_RDWR);ck(fd>=0,"open neighboring allocated file");ck(!ftruncate(fd,0),"free adjacent cluster");
 close(fd);ck(!umount("/mnt"),"prepared adjacent clean unmount");stop(1);
#elif defined(TWO_PREP_BACK)
 module("/rust_ntfs.ko");mountjournal();baseline();verify();
 int fd=open(THIRD,O_CREAT|O_EXCL|O_RDWR,0644);ck(fd>=0,"create independent adjacent blocker");
 ck(pwrite(fd,"BLOCK",5,704)==5,"allocate third cluster");ck(!fsync(fd),"blocker fsync");close(fd);
 fd=open(FIRST,O_RDWR);ck(fd>=0,"open earlier file");ck(!ftruncate(fd,0),"free lower LCN");close(fd);
 ck(!umount("/mnt"),"prepared backward clean unmount");stop(1);
#elif defined(TWO_SUCCESS) || defined(TWO_ADJACENT) || defined(TWO_BACK)
 baseline();unsigned long long before=native();module("/rust_ntfs.ko");mountjournal();
 int fd=open(PATH,O_RDWR);ck(fd>=0,"open one-cluster target");verify_fd(fd);
 struct stat st;ck(!fstat(fd,&st),"original inode");ino_t ino=st.st_ino;
#if defined(TWO_ADJACENT)
 ck(!ftruncate(fd,8192),"ftruncate promotes to two adjacent clusters");size=8192;verify_fd(fd);
 ck(pwrite(fd,"END!",4,8188)==4,"last four bytes in second cluster");memcpy(expected+8188,"END!",4);
#elif defined(TWO_BACK)
 int ap=open(PATH,O_WRONLY|O_APPEND);ck(ap>=0,"actual O_APPEND descriptor");
 ck(write(ap,payload,sizeof(payload)-1)==(ssize_t)sizeof(payload)-1,"append allocates backward second cluster");close(ap);
 memcpy(expected+4096,payload,sizeof(payload)-1);size=4096+sizeof(payload)-1;
#else
 ck(pwrite(fd,payload,sizeof(payload)-1,4090)==(ssize_t)sizeof(payload)-1,"pwrite spans existing and new noncontiguous clusters");cross();
#endif
 verify_fd(fd);
 ck(pwrite(fd,"SPAN123",7,4093)==7,"ordinary overwrite crosses both allocated clusters");memcpy(expected+4093,"SPAN123",7);verify_fd(fd);
 ck(!fstat(fd,&st)&&st.st_ino==ino,"same open inode/cache after second allocation");
 ck(ftruncate(fd,49153)<0,"larger than twelve-cluster ceiling refused");verify_fd(fd);
 ck(!fsync(fd),"fsync two clusters");close(fd);ck(!umount("/mnt"),"clean Rust unmount");
 mountjournal();verify();ck(!umount("/mnt"),"Rust reopen");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");
 unsigned long long after=native();ck(after+1==before,"stock statfs exactly one additional cluster");stop(1);
#elif defined(TWO_FAIL) || defined(TWO_BACK_FAIL) || defined(TWO_ADJ_FAIL)
 module("/rust_ntfs.ko");baseline();mountjournal();verify();
#ifdef TWO_BACK_FAIL
 int fd=open(PATH,O_RDWR|O_DSYNC|O_APPEND);ck(fd>=0,"open append transaction");
 ck(write(fd,payload,sizeof(payload)-1)<0&&errno==EIO,"injected backward append EIO");
#elif defined(TWO_ADJ_FAIL)
 int fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0,"open adjacent truncate growth transaction");
 ck(ftruncate(fd,8192)<0&&errno==EIO,"injected adjacent ftruncate EIO");
#else
 int fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0,"open growth transaction");
 ck(pwrite(fd,payload,sizeof(payload)-1,4090)<0&&errno==EIO,"injected two-cluster extension EIO");
#endif
 ck(fsync(fd)<0&&errno==EIO,"failure latch");ck(pwrite(fd,"X",1,0)<0&&errno==EIO,"subsequent write refused");ck(pread(fd,buf,sizeof(buf),0)<0&&errno==EIO,"read refused pending recovery");cut();
#elif defined(TWO_RECOVERY_FAIL)
 module("/rust_ntfs.ko");ck(mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS)<0,"interrupted rollback refuses mount");cut();
#elif defined(TWO_RECOVER_OLD) || defined(TWO_RECOVER_NEW) || defined(TWO_BACK_RECOVER_OLD) || defined(TWO_BACK_RECOVER_NEW) || defined(TWO_ADJ_RECOVER_OLD) || defined(TWO_ADJ_RECOVER_NEW)
 module("/rust_ntfs.ko");
#ifdef TWO_RECOVER_NEW
 cross();
#elif defined(TWO_BACK_RECOVER_NEW)
 baseline();memcpy(expected+4096,payload,sizeof(payload)-1);size=4096+sizeof(payload)-1;
#elif defined(TWO_ADJ_RECOVER_NEW)
 baseline();size=8192;
#else
 baseline();
#endif
 mountjournal();verify();ck(!umount("/mnt"),"recovery clean unmount");
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");native();stop(1);
#elif defined(TWO_REFUSE)
 module("/rust_ntfs.ko");baseline();if(mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS)<0){ck(errno==EUCLEAN||errno==EIO||errno==EOPNOTSUPP,"corruption refused by stronger mount audit");stop(1);}verify();int fd=open(PATH,O_RDWR);ck(fd>=0,"open malformed ownership fixture");
 ck(pwrite(fd,payload,sizeof(payload)-1,4090)<0&&(errno==EUCLEAN||errno==EOPNOTSUPP),"unsafe second-cluster allocation refused");
 verify_fd(fd);ck(!fsync(fd),"preflight refusal not poisoned");close(fd);ck(!umount("/mnt"),"clean refusal unmount");stop(1);
#elif defined(TWO_RECOVERY_REFUSE)
 module("/rust_ntfs.ko");ck(mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS)<0,"dishonest checksum-valid log or owner alias refused");stop(1);
#else
#error test mode required
#endif
}

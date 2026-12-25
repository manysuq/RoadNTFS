/* SPDX-License-Identifier: GPL-2.0-only */
/* Actual bounded 2->3->4 growth, signed fragmented mapping pairs. */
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
#define PATH "/mnt/sandbox/alloc.txt"
#define SECOND "/mnt/sandbox/truncate.txt"
#define THIRD "/mnt/sandbox/third.txt"
#define FOURTH "/mnt/sandbox/fourth.txt"
#define B 4096
static unsigned char expected[16384],buf[16384];static size_t size,clusters;
static const char payload[]="CROSS-BOUNDARY!";
static void stop(int good){printf("MANY_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) mountjournal(void){ck(!mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS),"explicit journal mount");}
static void __attribute__((unused)) base2(void){memset(expected,0,sizeof(expected));memcpy(expected,"basePOST",8);memcpy(expected+700,"NEWDATA!",8);
 memcpy(expected+4090,payload,sizeof(payload)-1);memcpy(expected+4093,"SPAN123",7);size=4090+sizeof(payload)-1;clusters=2;}
static void __attribute__((unused)) forward3(void){base2();memcpy(expected+8190,payload,sizeof(payload)-1);size=8190+sizeof(payload)-1;clusters=3;}
static void __attribute__((unused)) back3(void){forward3();size=12288;}
static void __attribute__((unused)) back4(void){back3();memcpy(expected+12288,payload,sizeof(payload)-1);size=12288+sizeof(payload)-1;clusters=4;}
static void verify_fd(int fd){struct stat st;ck(!fstat(fd,&st)&&st.st_size==(off_t)size,"size exact");
 ck(st.st_blocks==(blkcnt_t)(clusters*8),"physical allocated sectors exact");
 ck(pread(fd,buf,sizeof(buf),0)==(ssize_t)size&&!memcmp(buf,expected,size),"exact logical bytes including initialized gaps");ck(pread(fd,buf,1,size)==0,"exact EOF");}
static void verify(void){int fd=open(PATH,O_RDONLY);ck(fd>=0,"open verification file");verify_fd(fd);close(fd);}
static unsigned long long __attribute__((unused)) native(void){
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 RO mount");verify();
 struct statfs st;ck(!statfs("/mnt",&st)&&st.f_bsize==B,"native statfs geometry");
 printf("NATIVE_FREE_CLUSTERS=%llu\n",(unsigned long long)st.f_bfree);
 ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");return (unsigned long long)st.f_bfree;
}
static void __attribute__((unused)) blocker(const char *path){
 int fd=open(path,O_CREAT|O_EXCL|O_RDWR,0644);ck(fd>=0,"create independent adjacent blocker");
 ck(pwrite(fd,"BLOCK",5,704)==5,"allocate blocker cluster");ck(!fsync(fd),"blocker fsync");close(fd);
}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#if defined(MANY_PREP_FORWARD)
 module("/rust_ntfs.ko");mountjournal();base2();verify();blocker(THIRD);
 ck(!umount("/mnt"),"prepared positive fragmented clean unmount");stop(1);
#elif defined(MANY_PREP_BACK)
 module("/rust_ntfs.ko");mountjournal();forward3();verify();blocker(FOURTH);
 int fd=open(SECOND,O_RDWR);ck(fd>=0,"open earlier allocated neighbor");
 ck(!ftruncate(fd,0),"free lower LCN for backward allocation");close(fd);
 fd=open(PATH,O_RDWR);ck(fd>=0,"open 3-cluster target");
 ck(!ftruncate(fd,12288),"fill retained three-cluster capacity");back3();verify_fd(fd);close(fd);
 ck(!umount("/mnt"),"prepared backward clean unmount");stop(1);
#elif defined(MANY_ADJACENT) || defined(MANY_FORWARD) || defined(MANY_BACK)
#ifdef MANY_BACK
 back3();
#else
 base2();
#endif
 unsigned long long before=native();module("/rust_ntfs.ko");mountjournal();
 int fd=open(PATH,O_RDWR);ck(fd>=0,"open existing mapped file");verify_fd(fd);struct stat st;ck(!fstat(fd,&st),"original inode");ino_t ino=st.st_ino;
#if defined(MANY_ADJACENT)
 ck(!ftruncate(fd,12288),"ftruncate grows 2 to 3 adjacent clusters");size=12288;clusters=3;verify_fd(fd);
 ck(pwrite(fd,payload,sizeof(payload)-1,12280)==(ssize_t)sizeof(payload)-1,"pwrite crossing from third to fourth adjacent cluster");
 memcpy(expected+12280,payload,sizeof(payload)-1);size=12280+sizeof(payload)-1;clusters=4;verify_fd(fd);
 ck(!ftruncate(fd,16384),"retain four and grow to whole capacity");size=16384;
#elif defined(MANY_FORWARD)
 ck(pwrite(fd,payload,sizeof(payload)-1,8190)==(ssize_t)sizeof(payload)-1,"pwrite grows fragmented mapping from 2 to 3");forward3();
#else
 int ap=open(PATH,O_WRONLY|O_APPEND);ck(ap>=0,"actual append descriptor");
 ck(write(ap,payload,sizeof(payload)-1)==(ssize_t)sizeof(payload)-1,"O_APPEND grows 3 to 4 with backward LCN");close(ap);back4();
#endif
 verify_fd(fd);ck(!fstat(fd,&st)&&st.st_ino==ino,"same inode and cached map after growth");
 ck(ftruncate(fd,49153)<0,"beyond twelve-cluster ceiling refused");verify_fd(fd);
 ck(!fsync(fd),"durable fsync");close(fd);ck(!umount("/mnt"),"clean Rust unmount");
 mountjournal();verify();ck(!umount("/mnt"),"Rust reopen");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");
 unsigned long long after=native();
#ifdef MANY_ADJACENT
 ck(after+2==before,"native statfs exactly two additional clusters");
#else
 ck(after+1==before,"native statfs exactly one additional cluster");
#endif
 stop(1);
#elif defined(MANY_FAIL) || defined(MANY_BACK_FAIL)
 module("/rust_ntfs.ko");
#ifdef MANY_BACK_FAIL
 back3();mountjournal();verify();int fd=open(PATH,O_RDWR|O_DSYNC|O_APPEND);ck(fd>=0,"open backward growth transaction");
 ck(write(fd,payload,sizeof(payload)-1)<0&&errno==EIO,"injected backward append EIO");
#else
 base2();mountjournal();verify();int fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0,"open forward growth transaction");
 ck(pwrite(fd,payload,sizeof(payload)-1,8190)<0&&errno==EIO,"injected forward growth EIO");
#endif
 ck(fsync(fd)<0&&errno==EIO,"failure latch");ck(pwrite(fd,"X",1,0)<0&&errno==EIO,"further write refused");ck(pread(fd,buf,sizeof(buf),0)<0&&errno==EIO,"read refused pending recovery");cut();
#elif defined(MANY_RECOVERY_FAIL)
 module("/rust_ntfs.ko");ck(mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS)<0,"interrupted rollback refuses mount");cut();
#elif defined(MANY_RECOVER_OLD) || defined(MANY_RECOVER_NEW) || defined(MANY_BACK_RECOVER_OLD) || defined(MANY_BACK_RECOVER_NEW)
 module("/rust_ntfs.ko");
#if defined(MANY_BACK_RECOVER_NEW)
 back4();
#elif defined(MANY_BACK_RECOVER_OLD)
 back3();
#elif defined(MANY_RECOVER_NEW)
 forward3();
#else
 base2();
#endif
 mountjournal();verify();ck(!umount("/mnt"),"recovery clean unmount");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");native();stop(1);
#elif defined(MANY_REFUSE)
 module("/rust_ntfs.ko");base2();if(mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS)<0){ck(errno==EUCLEAN||errno==EIO||errno==EOPNOTSUPP,"corruption refused by stronger mount audit");stop(1);}verify();int fd=open(PATH,O_RDWR);ck(fd>=0,"open corrupt ownership fixture");
 ck(pwrite(fd,payload,sizeof(payload)-1,8190)<0&&(errno==EUCLEAN||errno==EOPNOTSUPP),"unsafe multi-cluster allocation refused");verify_fd(fd);ck(!fsync(fd),"preflight not poisoned");close(fd);ck(!umount("/mnt"),"clean refusal unmount");stop(1);
#elif defined(MANY_RECOVERY_REFUSE)
 module("/rust_ntfs.ko");ck(mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS)<0,"dishonest many allocation log or owner alias refused");stop(1);
#else
#error test mode required
#endif
}

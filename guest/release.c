/* SPDX-License-Identifier: GPL-2.0-only */
/* Actual multi-cluster truncate-to-zero and positive tail release. */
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
#define B 4096
#ifndef REL_N
#error cluster count required
#endif
static unsigned char expected[16384],buf[16384];static size_t size,clusters;
static const char payload[]="CROSS-BOUNDARY!";
static void stop(int good){printf("RELEASE_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) mountjournal(void){ck(!mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS),"explicit journal mount");}
static void __attribute__((unused)) baseline(void){
 memset(expected,0,sizeof(expected));clusters=REL_N;
 if(REL_N==3){
  size=3*B;for(size_t i=0;i<size;i++)expected[i]=(unsigned char)((i*17+9)%251+1);
 }else{
  memcpy(expected,"basePOST",8);memcpy(expected+700,"NEWDATA!",8);memcpy(expected+4090,payload,sizeof(payload)-1);memcpy(expected+4093,"SPAN123",7);size=4090+sizeof(payload)-1;
  if(REL_N==4){memcpy(expected+8190,payload,sizeof(payload)-1);memcpy(expected+12288,payload,sizeof(payload)-1);size=12288+sizeof(payload)-1;}
 }
}
static size_t __attribute__((unused)) tail_size(void){return REL_N==2?300:REL_N==3?4219:4417;}
static void __attribute__((unused)) empty(void){memset(expected,0,sizeof(expected));size=0;clusters=0;}
static void __attribute__((unused)) tail(void){baseline();size=tail_size();clusters=(size+B-1)/B;memset(expected+size,0,sizeof(expected)-size);}
static void verify_fd(int fd){struct stat st;ck(!fstat(fd,&st)&&st.st_size==(off_t)size,"size exact");
 ck(st.st_blocks==(blkcnt_t)(clusters*8),"physical allocated sectors exact");
 ck(pread(fd,buf,sizeof(buf),0)==(ssize_t)size&&!memcmp(buf,expected,size),"exact logical bytes and zero gap");ck(pread(fd,buf,1,size)==0,"exact EOF");}
static void verify(void){int fd=open(PATH,O_RDONLY);ck(fd>=0,"open verification file");verify_fd(fd);close(fd);}
static unsigned long long __attribute__((unused)) native(void){
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 RO mount");verify();
 struct statfs st;ck(!statfs("/mnt",&st)&&st.f_bsize==B,"native statfs geometry");
 printf("NATIVE_FREE_CLUSTERS=%llu\n",(unsigned long long)st.f_bfree);
 ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");return (unsigned long long)st.f_bfree;
}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#if defined(REL_ZERO) || defined(REL_ZERO_TRUNC) || defined(REL_REALLOCATE) || defined(REL_TAIL)
 baseline();unsigned long long before=native();module("/rust_ntfs.ko");mountjournal();
 int fd=open(PATH,O_RDWR);ck(fd>=0,"open original mapped file");verify_fd(fd);struct stat st;ck(!fstat(fd,&st),"original inode");ino_t ino=st.st_ino;
#if defined(REL_TAIL)
 ck(!ftruncate(fd,tail_size()),"actual positive truncate releases trailing allocation");tail();verify_fd(fd);
 ck(!fstat(fd,&st)&&st.st_ino==ino,"same inode after tail release");verify();
 ck(!ftruncate(fd,clusters*B),"regrow within retained prefix, zero tail slack");size=clusters*B;verify_fd(fd);
 ck(!ftruncate(fd,size),"equal size remains no-op");verify_fd(fd);
#elif defined(REL_ZERO_TRUNC)
 int tr=open(PATH,O_WRONLY|O_TRUNC);ck(tr>=0,"actual O_TRUNC multi-cluster file");close(tr);empty();verify_fd(fd);
#else
 ck(!ftruncate(fd,0),"actual zero truncate releases all mapped clusters");empty();verify_fd(fd);
#ifdef REL_REALLOCATE
 ck(pwrite(fd,"NEW",3,700)==3,"same old FD re-promotes empty resident");memcpy(expected+700,"NEW",3);size=703;clusters=1;verify_fd(fd);
 int tr=open(PATH,O_WRONLY|O_TRUNC);ck(tr>=0,"second O_TRUNC on reallocated inode");close(tr);empty();verify_fd(fd);
#endif
#endif
 ck(!fstat(fd,&st)&&st.st_ino==ino,"same live inode after release");verify();
 ck(!fsync(fd),"durable fsync");close(fd);ck(!umount("/mnt"),"clean Rust unmount");mountjournal();verify();ck(!umount("/mnt"),"Rust reopen");
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");unsigned long long after=native();
 ck(after==before+REL_N-clusters,"native statfs confirms exact released cluster count");stop(1);
#elif defined(REL_ZERO_FAIL) || defined(REL_TAIL_FAIL)
 module("/rust_ntfs.ko");baseline();mountjournal();verify();int fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0,"open release transaction");
#ifdef REL_TAIL_FAIL
 ck(ftruncate(fd,tail_size())<0&&errno==EIO,"injected positive release EIO");
#else
 ck(ftruncate(fd,0)<0&&errno==EIO,"injected zero release EIO");
#endif
 ck(fsync(fd)<0&&errno==EIO,"failure latch");ck(pwrite(fd,"X",1,0)<0&&errno==EIO,"further write refused");ck(pread(fd,buf,sizeof(buf),0)<0&&errno==EIO,"read refused pending recovery");cut();
#elif defined(REL_RECOVERY_FAIL)
 module("/rust_ntfs.ko");ck(mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS)<0,"interrupted rollback refuses mount");cut();
#elif defined(REL_RECOVER_OLD) || defined(REL_RECOVER_ZERO) || defined(REL_RECOVER_TAIL)
 module("/rust_ntfs.ko");
#ifdef REL_RECOVER_ZERO
 empty();
#elif defined(REL_RECOVER_TAIL)
 tail();
#else
 baseline();
#endif
 mountjournal();verify();ck(!umount("/mnt"),"recovery clean unmount");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");native();stop(1);
#elif defined(REL_REFUSE_ZERO) || defined(REL_REFUSE_TAIL) || defined(REL_REFUSE_WIDE_ZERO) || defined(REL_REFUSE_WIDE_TAIL)
 module("/rust_ntfs.ko");baseline();
#if defined(REL_REFUSE_ZERO) || defined(REL_REFUSE_TAIL)
 if(mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS)<0){
  ck(errno==EUCLEAN||errno==EIO||errno==EOPNOTSUPP,"corrupt metadata refused by global mount audit");stop(1);
 }
#else
 mountjournal();
#endif
 verify();int fd=open(PATH,O_RDWR);ck(fd>=0,"open corrupt or unsupported allocation fixture");
#if defined(REL_REFUSE_WIDE_ZERO) || defined(REL_REFUSE_WIDE_TAIL)
#ifdef REL_REFUSE_WIDE_TAIL
 ck(ftruncate(fd,300)<0&&errno==EOPNOTSUPP,"multiple changed bitmap blocks refused, no retained fallback");
#else
 ck(ftruncate(fd,0)<0&&errno==EOPNOTSUPP,"multiple changed bitmap blocks refused");
#endif
#elif defined(REL_REFUSE_TAIL)
 ck(ftruncate(fd,tail_size())<0&&(errno==EUCLEAN||errno==EOPNOTSUPP),"unsafe tail release refused");
#else
 ck(ftruncate(fd,0)<0&&(errno==EUCLEAN||errno==EOPNOTSUPP),"unsafe full release refused");
#endif
 verify_fd(fd);ck(!fsync(fd),"preflight does not poison mount");close(fd);ck(!umount("/mnt"),"clean refused unmount");stop(1);
#elif defined(REL_RECOVERY_REFUSE)
 module("/rust_ntfs.ko");ck(mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS)<0,"invalid release log or witness refused");stop(1);
#else
#error test mode required
#endif
}

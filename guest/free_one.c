/* SPDX-License-Identifier: GPL-2.0-only */
/* Actual truncate-to-zero and immutable old cluster witness, guest only. */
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
static unsigned char expected[4096],b[4096];static size_t size;
static void stop(int good){printf("FREE_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) mountjournal(void){ck(!mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS),"explicit journal mount");}
static void __attribute__((unused)) baseline(void){memset(expected,0,sizeof(expected));memcpy(expected,"basePOST",8);memcpy(expected+700,"NEWDATA!",8);size=708;}
static void __attribute__((unused)) empty(void){memset(expected,0,sizeof(expected));size=0;}
static void verify_fd(int fd){struct stat st;ck(!fstat(fd,&st)&&st.st_size==(off_t)size,"size exact");
 if(!size)ck(st.st_blocks==0,"empty resident file has zero allocated blocks");
 if(size>512)ck(st.st_blocks==8,"one allocated 4KiB cluster");
 ck(pread(fd,b,sizeof(b),0)==(ssize_t)size&&!memcmp(b,expected,size),"exact logical data including gap");ck(pread(fd,b,1,size)==0,"exact EOF");}
static void verify(void){int fd=open(PATH,O_RDONLY);ck(fd>=0,"open verification file");verify_fd(fd);close(fd);}
static unsigned long long __attribute__((unused)) native(void){
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 RO mount");verify();
 struct statfs st;ck(!statfs("/mnt",&st)&&st.f_bsize==4096,"native statfs 4KiB geometry");
 printf("NATIVE_FREE_CLUSTERS=%llu\n",(unsigned long long)st.f_bfree);
 ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");
 return (unsigned long long)st.f_bfree;
}
#if defined(FREE_SUCCESS) || defined(FREE_REALLOCATE) || defined(FREE_SINGLE) || defined(FREE_WITNESS)
static void same_inode(int fd,ino_t original){struct stat st;ck(!fstat(fd,&st)&&st.st_ino==original,"same live inode after conversion");}
#endif
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#if defined(FREE_SUCCESS) || defined(FREE_REALLOCATE) || defined(FREE_SINGLE) || defined(FREE_WITNESS)
 baseline();unsigned long long before=native();module("/rust_ntfs.ko");mountjournal();
 int fd=open(PATH,O_RDWR);ck(fd>=0,"open current one-cluster file");verify_fd(fd);
 struct stat st;ck(!fstat(fd,&st),"original inode");ino_t inode=st.st_ino;
 ck(!ftruncate(fd,0),"actual ftruncate(0) converts and frees one cluster");empty();verify_fd(fd);same_inode(fd,inode);verify();
#if !defined(FREE_SINGLE) && !defined(FREE_WITNESS)
 ck(pwrite(fd,"REC",3,10)==3,"same open FD now uses resident mapping");memcpy(expected+10,"REC",3);size=13;verify_fd(fd);same_inode(fd,inode);
 ck(pwrite(fd,"NEW!",4,704)==4,"re-promotion allocation after freeing");memcpy(expected+704,"NEW!",4);size=708;verify_fd(fd);same_inode(fd,inode);
#ifndef FREE_REALLOCATE
 int tr=open(PATH,O_WRONLY|O_TRUNC);ck(tr>=0,"actual O_TRUNC existing file");same_inode(tr,inode);
 empty();verify_fd(fd);same_inode(fd,inode);close(tr);verify();
#endif
#endif
 ck(!fsync(fd),"durable fsync");close(fd);ck(!umount("/mnt"),"clean Rust unmount");mountjournal();verify();ck(!umount("/mnt"),"Rust reopen");
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");
 unsigned long long after=native();
#ifdef FREE_REALLOCATE
 ck(after==before,"native statfs confirms reallocation restores free count");
#else
 ck(after==before+1,"native statfs confirms exactly one data cluster freed");
#endif
 stop(1);
#elif defined(FREE_FAIL)
 module("/rust_ntfs.ko");baseline();mountjournal();verify();int fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0,"open free transaction");
 ck(ftruncate(fd,0)<0&&errno==EIO,"injected zero-truncate EIO");
 ck(fsync(fd)<0&&errno==EIO,"failure latch");ck(pwrite(fd,"X",1,0)<0&&errno==EIO,"subsequent write refused");ck(pread(fd,b,sizeof(b),0)<0&&errno==EIO,"read refused pending recovery");cut();
#elif defined(FREE_RECOVERY_FAIL)
 module("/rust_ntfs.ko");ck(mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS)<0,"interrupted rollback refuses mount");cut();
#elif defined(FREE_RECOVER_OLD) || defined(FREE_RECOVER_EMPTY)
 module("/rust_ntfs.ko");baseline();
#ifdef FREE_RECOVER_EMPTY
 empty();
#endif
 mountjournal();verify();ck(!umount("/mnt"),"recovery clean unmount");
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");native();stop(1);
#elif defined(FREE_REFUSE)
 module("/rust_ntfs.ko");
 if(mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS)<0){
   ck(errno==EUCLEAN||errno==EIO||errno==EOPNOTSUPP,"corrupt metadata refused at stronger mount preflight");stop(1);
 }
baseline();verify();
 int fd=open(PATH,O_RDWR);ck(fd>=0,"open corrupt ownership fixture");
 ck(ftruncate(fd,0)<0&&(errno==EUCLEAN||errno==EOPNOTSUPP),"unsafe one-cluster deallocation refused");verify_fd(fd);ck(!fsync(fd),"preflight does not poison mount");
 close(fd);ck(!umount("/mnt"),"refused clean unmount");stop(1);
#elif defined(FREE_RECOVERY_REFUSE)
 module("/rust_ntfs.ko");ck(mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS)<0,"invalid immutable witness or ownership refused before replay");stop(1);
#else
#error test mode required
#endif
}

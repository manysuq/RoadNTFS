/* SPDX-License-Identifier: GPL-2.0-only */
/* Disposable guest only: resident -> one-cluster allocation and recovery. */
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
#include <sys/syscall.h>
#include <unistd.h>
#define PATH "/mnt/sandbox/alloc.txt"
#define TRUNC_PATH "/mnt/sandbox/truncate.txt"
#define SIZE 708
#define OFFSET 700
static unsigned char expected[4096],b[4096];
static size_t size;
static void stop(int good){printf("ALLOC_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) mountjournal(const char *opt){ck(!mount("/dev/vda","/mnt","rustntfs",0,opt),"explicit journal mount");}
static void baseline(void){memset(expected,0,sizeof(expected));memcpy(expected,"base",4);size=4;}
static void __attribute__((unused)) converted(int post){baseline();memcpy(expected+OFFSET,"NEWDATA!",8);size=SIZE;if(post)memcpy(expected+4,"POST",4);}
static void __attribute__((unused)) trunc_expected(int grown){memset(expected,0,sizeof(expected));memcpy(expected,"KEEP",4);size=grown?4096:4;if(grown)memcpy(expected+4090,"LAST",4);}
static void verify_fd(int fd){
 struct stat st;ck(!fstat(fd,&st)&&st.st_size==(off_t)size,"logical size exact");
 if(size>512)ck(st.st_blocks==8,"allocated size exactly one 4KiB cluster");
 else ck(st.st_blocks==0,"resident data owns zero separate blocks");
 ck(pread(fd,b,sizeof(b),0)==(ssize_t)size&&!memcmp(b,expected,size),"file bytes incl zero gap exact");
 ck(pread(fd,b,1,size)==0,"EOF exact");
}
static void verify_path(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0,"open verification file");verify_fd(fd);close(fd);}
static void __attribute__((unused)) native(int converted_file,int post,int trunc_file){
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 remount");
 if(converted_file)converted(post);else baseline();verify_path(PATH);
 trunc_expected(trunc_file);verify_path(TRUNC_PATH);
 ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");
}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#if defined(ALLOCATE_INIT)
 mountjournal("experimental_journal_init");
 int fd=open(PATH,O_CREAT|O_EXCL|O_RDWR,0644);ck(fd>=0,"create resident target");
 ck(write(fd,"base",4)==4,"resident base bytes");baseline();verify_fd(fd);ck(!fsync(fd),"initial fsync");close(fd);
 fd=open(TRUNC_PATH,O_CREAT|O_EXCL|O_RDWR,0644);ck(fd>=0,"create independent truncate target");
 ck(write(fd,"KEEP",4)==4,"resident truncate base");trunc_expected(0);verify_fd(fd);ck(!fsync(fd),"initial second fsync");close(fd);
 ck(!umount("/mnt"),"initial clean unmount");native(0,0,0);stop(1);
#elif defined(ALLOCATE_SUCCESS)
 mountjournal(SMALL_JOURNAL_OPTIONS);baseline();int fd=open(PATH,O_RDWR);ck(fd>=0,"open existing resident file");verify_fd(fd);
 ck(ftruncate(fd,49153)<0,"oversize ftruncate refused before allocation");
 ck(pwrite(fd,"X",1,49152)<0,"oversize write refused before allocation");verify_fd(fd);
 ck(pwrite(fd,"NEWDATA!",8,OFFSET)==8,"resident promotion extending write");converted(0);verify_fd(fd);verify_path(PATH);
 ck(pwrite(fd,"POST",4,4)==4,"existing FD uses refreshed nonresident mapping");converted(1);verify_fd(fd);
 ck(ftruncate(fd,8193)<0,"post-promotion extension past two clusters refused");
 ck(pwrite(fd,"X",1,8192)<0,"nonresident extension past two clusters refused");verify_fd(fd);
 ck(!fsync(fd),"post-promotion overwrite fsync");close(fd);
 fd=open(TRUNC_PATH,O_RDWR);ck(fd>=0,"second resident fd");trunc_expected(0);verify_fd(fd);
 ck(!ftruncate(fd,4096),"resident ftruncate promotes to full cluster");memcpy(expected,"KEEP",4);size=4096;verify_fd(fd);
 ck(pwrite(fd,"LAST",4,4090)==4,"overwrite at end of allocated cluster");trunc_expected(1);verify_fd(fd);ck(!fsync(fd),"full cluster fsync");close(fd);
 ck(!umount("/mnt"),"allocation clean unmount");mountjournal(SMALL_JOURNAL_OPTIONS);converted(1);verify_path(PATH);trunc_expected(1);verify_path(TRUNC_PATH);
 ck(!umount("/mnt"),"Rust clean reopen");native(1,1,1);stop(1);
#elif defined(ALLOCATE_FAIL)
 baseline();mountjournal(SMALL_JOURNAL_OPTIONS);verify_path(PATH);
 int fd=open(PATH,O_RDWR|O_DSYNC);ck(fd>=0,"open allocation transaction");
 ck(pwrite(fd,"NEWDATA!",8,OFFSET)<0&&errno==EIO,"injected allocation EIO");
 ck(fsync(fd)<0&&errno==EIO,"allocation failure latch");
 ck(pwrite(fd,"X",1,0)<0&&errno==EIO,"further writes refused");
 ck(pread(fd,b,sizeof(b),0)<0&&errno==EIO,"reads refused until recovery");cut();
#elif defined(ALLOCATE_RECOVERY_FAIL)
 ck(mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS)<0,"interrupted allocation rollback refuses mount");cut();
#elif defined(ALLOCATE_RECOVER_OLD) || defined(ALLOCATE_RECOVER_NEW)
 baseline();
#ifdef ALLOCATE_RECOVER_NEW
 converted(0);
#endif
 mountjournal(SMALL_JOURNAL_OPTIONS);verify_path(PATH);trunc_expected(0);verify_path(TRUNC_PATH);
 ck(!umount("/mnt"),"allocation recovery clean unmount");
#ifdef ALLOCATE_RECOVER_NEW
 native(1,0,0);
#else
 native(0,0,0);
#endif
 stop(1);
#elif defined(ALLOCATE_REFUSE)

 if(mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS)<0){
   ck(errno==EUCLEAN||errno==EIO||errno==EOPNOTSUPP,"corrupt metadata refused at stronger mount preflight");stop(1);
 }
 baseline();verify_path(PATH);
 int fd=open(PATH,O_RDWR);ck(fd>=0,"open refusal fixture");
 ck(pwrite(fd,"NEWDATA!",8,OFFSET)<0,"candidate ownership refusal");
 ck(errno==EUCLEAN||errno==EOPNOTSUPP,"unsafe allocation rejected before write");verify_fd(fd);
 ck(!fsync(fd),"preflight refusal does not poison healthy mount");close(fd);ck(!umount("/mnt"),"refused allocation clean unmount");stop(1);
#elif defined(ALLOCATE_RECOVERY_REFUSE)
 ck(mount("/dev/vda","/mnt","rustntfs",0,SMALL_JOURNAL_OPTIONS)<0,"corrupt allocation log refused without replay");stop(1);
#else
#error test mode required
#endif
}

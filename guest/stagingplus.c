/* SPDX-License-Identifier: GPL-2.0-only */
/* Actual staged writes before newer allocation/namespace metadata kinds. */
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
#include <time.h>
#include <unistd.h>
#define B 4096
#define TARGET "/mnt/sandbox/alloc.txt"
#define OCC "/mnt/occupied.bin"
#define IDX "/mnt/reserve/crosslink-src"
#define PROOF "/mnt/reserve/proof.bin"
#define ALIAS "/mnt/sandbox/alias.txt"
#define CROSS_ALIAS "/mnt/linkdst/alias.txt"
#define IDIR "/mnt/wideindex/entry-015-dir"
#define IDIR_NEW "/mnt/wideindex/entry-015-dir-renamed"
#define OWN "/mnt/wideindex/entry-015-new"
#define OWN_NEW "/mnt/wideindex/entry-079-new"
#define SEP "/mnt/sandbox/item-18.txt"
#define SEP_NEW "/mnt/sandbox/item-18-extra.txt"
static const char cross[] __attribute__((unused))="CROSS-BOUNDARY!";
static const struct timespec old_at __attribute__((unused))={1700000000,123456700},old_mt __attribute__((unused))={1700000001,234567800};
static const struct timespec new_at __attribute__((unused))={1720000000,987654300},new_mt __attribute__((unused))={1720000001,876543200};
static void stop(int good){printf("STAGINGPLUS_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void __attribute__((unused)) cut(void){for(;;){puts("STAGINGPLUS_POWER_CUT_READY");fflush(stdout);usleep(50000);}}
static void __attribute__((unused)) pattern(unsigned char *p,int phase,size_t n){for(size_t i=0;i<n;i++)p[i]=(i*19+phase*37+73)%251;}
static int __attribute__((unused)) stage(const char *p,int wide){
 int fd=open(p,O_RDWR);ck(fd>=0,"stage allocated source");unsigned char b[37];
 pattern(b,0,37);ck(pwrite(fd,b,37,13)==37,"first staged partial block");
 size_t n=wide?4:19;off_t off=wide?B+2:101;pattern(b,1,n);ck(pwrite(fd,b,n,off)==(ssize_t)n,"second staged partial block");return fd;
}
static void __attribute__((unused)) verify_patch(const char *p,int wide){int fd=open(p,O_RDONLY);ck(fd>=0,"native staged data reopen");unsigned char a[37],b[37];
 pattern(a,0,37);ck(pread(fd,b,37,13)==37&&!memcmp(a,b,37),"native first staged bytes");size_t n=wide?4:19;off_t off=wide?B+2:101;pattern(a,1,n);ck(pread(fd,b,n,off)==(ssize_t)n&&!memcmp(a,b,n),"native second staged bytes");close(fd);}
static void __attribute__((unused)) file_size(const char *p,off_t size){struct stat st;ck(!stat(p,&st)&&S_ISREG(st.st_mode)&&st.st_size==size,"native file size");}
static void __attribute__((unused)) absent(const char *p){struct stat st;ck(stat(p,&st)<0&&errno==ENOENT,"native name absent");}
static void __attribute__((unused)) directory(const char *p){struct stat st;ck(!stat(p,&st)&&S_ISDIR(st.st_mode),"native directory exists");}
static void __attribute__((unused)) value(const char *p,off_t off,const char *want,size_t n){int fd=open(p,O_RDONLY);unsigned char b[32];ck(fd>=0&&n<=sizeof(b),"native open value");ck(pread(fd,b,n,off)==(ssize_t)n&&!memcmp(b,want,n),"native exact value");close(fd);}
static void __attribute__((unused)) times_eq(int fd,struct timespec at,struct timespec mt){struct stat st;ck(!fstat(fd,&st)&&st.st_atim.tv_sec==at.tv_sec&&st.st_atim.tv_nsec==at.tv_nsec&&st.st_mtim.tv_sec==mt.tv_sec&&st.st_mtim.tv_nsec==mt.tv_nsec,"exact explicit times");}
static void __attribute__((unused)) set_times(int fd,struct timespec at,struct timespec mt){struct timespec ts[2]={at,mt};ck(!futimens(fd,ts),"explicit timestamp mutation");times_eq(fd,at,mt);}
static void __attribute__((unused)) links(const char *alias,int two){struct stat a,b;ck(!stat(TARGET,&a)&&a.st_nlink==(unsigned)(two?2:1),"native exact link count");value(TARGET,0,"base",4);if(two){ck(!stat(alias,&b)&&a.st_ino==b.st_ino&&b.st_nlink==2,"native alias shares inode");value(alias,0,"base",4);}else absent(alias);}
static __attribute__((unused)) const char *structural_name(void){
#if defined(SP_PROMOTE)||defined(SP_VERIFY_PROMOTE)
 return "/mnt/sandbox/item-05.txt";
#elif defined(SP_SPLIT)||defined(SP_VERIFY_SPLIT)
 return "/mnt/sandbox/item-38.txt";
#elif defined(SP_ROOT_PROMOTE)||defined(SP_VERIFY_ROOT_PROMOTE)
 return "/mnt/sandbox/item-089.txt";
#elif defined(SP_DEEP_SPLIT)||defined(SP_VERIFY_DEEP_SPLIT)
 return "/mnt/sandbox/item-107.txt";
#else
 return "";
#endif
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);umask(022);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#if defined(SP_VERIFY_TWO)||defined(SP_VERIFY_MAPPED)||defined(SP_VERIFY_MANY)||defined(SP_VERIFY_FREE_MANY)||defined(SP_VERIFY_TAIL)||defined(SP_VERIFY_UNLINK)||defined(SP_VERIFY_TIMES)||defined(SP_VERIFY_LINK_ADD)||defined(SP_VERIFY_LINK_REMOVE)||defined(SP_VERIFY_CROSS_ADD)||defined(SP_VERIFY_CROSS_REMOVE)||defined(SP_VERIFY_INDEX_MKDIR)||defined(SP_VERIFY_INDEX_DIR_RENAME)||defined(SP_VERIFY_INDEX_RMDIR)||defined(SP_VERIFY_INDEX_CROSSLEAF)||defined(SP_VERIFY_SEPARATOR_RESIZE)||defined(SP_VERIFY_SEPARATOR_RENAME)||defined(SP_VERIFY_PROMOTE)||defined(SP_VERIFY_SPLIT)||defined(SP_VERIFY_ROOT_PROMOTE)||defined(SP_VERIFY_DEEP_SPLIT)
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock native RO");
 #if defined(SP_VERIFY_TWO)
 verify_patch(TARGET,0);file_size(TARGET,4090+sizeof(cross)-1);value(TARGET,4090,cross,sizeof(cross)-1);
 #elif defined(SP_VERIFY_MAPPED)
 verify_patch(TARGET,1);file_size(TARGET,7004);value(TARGET,7000,"MORE",4);
 #elif defined(SP_VERIFY_MANY)
 verify_patch(TARGET,1);file_size(TARGET,8190+sizeof(cross)-1);value(TARGET,8190,cross,sizeof(cross)-1);
 #elif defined(SP_VERIFY_FREE_MANY)
 file_size(TARGET,0);
 #elif defined(SP_VERIFY_TAIL)
 file_size(TARGET,4219);verify_patch(TARGET,1);
 #elif defined(SP_VERIFY_UNLINK)
 absent(TARGET);
 #elif defined(SP_VERIFY_TIMES)
 int fd=open(TARGET,O_RDONLY);ck(fd>=0,"native times target");times_eq(fd,new_at,new_mt);close(fd);verify_patch(TARGET,0);file_size(TARGET,708);
 #elif defined(SP_VERIFY_LINK_ADD)||defined(SP_VERIFY_LINK_REMOVE)||defined(SP_VERIFY_CROSS_ADD)||defined(SP_VERIFY_CROSS_REMOVE)
 verify_patch(OCC,0);
 #if defined(SP_VERIFY_CROSS_ADD)||defined(SP_VERIFY_CROSS_REMOVE)
 links(CROSS_ALIAS,
 #ifdef SP_VERIFY_CROSS_ADD
 1
 #else
 0
 #endif
 );
 #else
 links(ALIAS,
 #ifdef SP_VERIFY_LINK_ADD
 1
 #else
 0
 #endif
 );
 #endif
 #elif defined(SP_VERIFY_INDEX_MKDIR)
 verify_patch(IDX,0);directory(IDIR);
 #elif defined(SP_VERIFY_INDEX_DIR_RENAME)
 verify_patch(IDX,0);absent(IDIR);directory(IDIR_NEW);
 #elif defined(SP_VERIFY_INDEX_RMDIR)
 verify_patch(IDX,0);absent(IDIR);
 #elif defined(SP_VERIFY_INDEX_CROSSLEAF)
 verify_patch(IDX,0);absent(OWN);file_size(OWN_NEW,4);value(OWN_NEW,0,"base",4);
 #elif defined(SP_VERIFY_SEPARATOR_RESIZE)
 verify_patch(PROOF,0);file_size(SEP,20);value(SEP,12,"NEWDATA!",8);
 #elif defined(SP_VERIFY_SEPARATOR_RENAME)
 verify_patch(PROOF,0);absent(SEP);file_size(SEP_NEW,4);value(SEP_NEW,0,"base",4);
 #else
 verify_patch(PROOF,0);absent(structural_name());directory("/mnt/sandbox");
 #endif
 ck(!umount("/mnt"),"native unmount");stop(1);
#elif defined(SP_RECOVER_UNLINK)
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"recover prior staged data only");file_size(TARGET,8190+sizeof(cross)-1);ck(!umount("/mnt"),"recovery unmount");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload recovered Rust");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"native recovered named file");file_size(TARGET,8190+sizeof(cross)-1);ck(!umount("/mnt"),"native recovery unmount");stop(1);
#elif defined(SP_TIMES_PREP)
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"journal mount");int fd=open(TARGET,O_RDWR);ck(fd>=0,"nonresident times baseline");set_times(fd,old_at,old_mt);close(fd);ck(!umount("/mnt"),"baseline unmount");stop(1);
#else
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal,experimental_deferred_data"),"strict staging mount");
 #if defined(SP_TWO)
 int fd=stage(TARGET,0);ck(pwrite(fd,cross,sizeof(cross)-1,4090)==sizeof(cross)-1,"staged inode grows one to two clusters");
 #elif defined(SP_MAPPED)
 int fd=stage(TARGET,1);ck(pwrite(fd,"MORE",4,7000)==4,"staged inode grows within mapped clusters");
 #elif defined(SP_MANY)
 int fd=stage(TARGET,1);ck(pwrite(fd,cross,sizeof(cross)-1,8190)==sizeof(cross)-1,"staged inode grows multi-cluster allocation");
 #elif defined(SP_NOOP_WIDE)
 int fd=stage(TARGET,1);ck(!ftruncate(fd,8190+sizeof(cross)-1),"equal-size multi-cluster truncate no-op");
 struct timespec omit[2]={{0,UTIME_OMIT},{0,UTIME_OMIT}};ck(!futimens(fd,omit),"both omitted timestamp fields no-op");
 ck(ftruncate(fd,16385)<0&&errno==EOPNOTSUPP,"out-of-bounds truncate early refusal");
 ck(link(TARGET,"/mnt/sandbox/invalid-link.txt")<0&&errno==EOPNOTSUPP,"nonresident hardlink early refusal");
 ck(unlink(TARGET)<0&&errno==EBUSY,"open nonresident unlink early refusal");
 #elif defined(SP_FREE_MANY)
 int fd=stage(TARGET,1);ck(!ftruncate(fd,0),"free all clusters after same-inode stage");
 #elif defined(SP_TAIL)
 int fd=stage(TARGET,1);ck(!ftruncate(fd,4219),"positive truncate frees trailing cluster after stage");
 #elif defined(SP_UNLINK_FAIL)
 int fd=stage(TARGET,1);close(fd);ck(unlink(TARGET)<0&&errno==EIO,"actual prior staged target EIO prevents closed nonresident unlink");ck(open(TARGET,O_RDONLY)<0&&errno==EIO,"failure latch refuses later open");
 #elif defined(SP_UNLINK)
 int fd=stage(TARGET,1);close(fd);ck(!unlink(TARGET),"closed nonresident pending inode unlink");
 #elif defined(SP_TIMES)
 int fd=stage(TARGET,0);set_times(fd,new_at,new_mt);
 #elif defined(SP_LINK_ADD)||defined(SP_LINK_REMOVE)||defined(SP_CROSS_ADD)||defined(SP_CROSS_REMOVE)
 int staged=stage(OCC,0);(void)staged;
 #if defined(SP_LINK_ADD)
 ck(!link(TARGET,ALIAS),"same-parent hardlink after stage");
 #elif defined(SP_LINK_REMOVE)
 ck(!unlink(ALIAS),"secondary unlink after stage");
 #elif defined(SP_CROSS_ADD)
 ck(!link(TARGET,CROSS_ALIAS),"cross-parent hardlink after stage");
 #else
 ck(!unlink(CROSS_ALIAS),"cross-parent secondary unlink after stage");
 #endif
 #elif defined(SP_INDEX_MKDIR)||defined(SP_INDEX_DIR_RENAME)||defined(SP_INDEX_RMDIR)||defined(SP_INDEX_CROSSLEAF)
 int staged=stage(IDX,0);(void)staged;
 #if defined(SP_INDEX_MKDIR)
 ck(!mkdir(IDIR,0755),"indexed mkdir after stage");
 #elif defined(SP_INDEX_DIR_RENAME)
 ck(!rename(IDIR,IDIR_NEW),"indexed directory rename after stage");
 #elif defined(SP_INDEX_RMDIR)
 ck(!rmdir(IDIR),"indexed rmdir after stage");
 #else
 ck(!rename(OWN,OWN_NEW),"cross-leaf rename after stage");
 #endif
 #elif defined(SP_SEPARATOR_RESIZE)||defined(SP_SEPARATOR_RENAME)
 int staged=stage(PROOF,0);(void)staged;
 #ifdef SP_SEPARATOR_RESIZE
 int child=open(SEP,O_RDWR);ck(child>=0&&pwrite(child,"NEWDATA!",8,12)==8,"separator resize after stage");close(child);
 #else
 ck(!rename(SEP,SEP_NEW),"separator rename after stage");
 #endif
 #else
 int staged=stage(PROOF,0);ck(open(structural_name(),O_CREAT|O_EXCL|O_RDWR,0644)<0&&errno==EIO,"actual fault after first structural transaction, before retry publishes name");ck(fsync(staged)<0&&errno==EIO,"subsequent failure latch");
 #endif
 cut();
#endif
 return 125;
}

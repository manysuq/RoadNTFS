/* SPDX-License-Identifier: GPL-2.0-only */
/* Actual staged interaction with newer separator/unlink/directory moves. */
#define _GNU_SOURCE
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
#define B 4096
#define OCC "/mnt/occupied.bin"
#define PROOF "/mnt/reserve/proof.bin"
#define ASEP "/mnt/sandbox/item-017.txt"
#define ASEP_NEW "/mnt/sandbox/item-017-extra.txt"
#define APRED "/mnt/sandbox/item-016.txt"
#define RSEP "/mnt/sandbox/item-18.txt"
#define RPRED "/mnt/sandbox/item-17.txt"
#define NR1 "/mnt/wideindex/entry-005"
#define NR2 "/mnt/wideindex/entry-006"
#define SRC "/mnt/sandbox/moving"
#define DST "/mnt/linkdst/inner/moved-folder"
static void stop(int good){printf("STAGINGLATER_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void __attribute__((unused)) cut(void){for(;;){puts("STAGINGLATER_POWER_CUT_READY");fflush(stdout);usleep(50000);}}
static void __attribute__((unused)) pattern(unsigned char *p,int phase,size_t n){for(size_t i=0;i<n;i++)p[i]=(i*19+phase*37+73)%251;}
static int __attribute__((unused)) stage(const char *p,int wide){int fd=open(p,O_RDWR);ck(fd>=0,"stage allocated source");unsigned char b[37];pattern(b,0,37);ck(pwrite(fd,b,37,13)==37,"first staged bytes");size_t n=wide?4:19;off_t off=wide?B+2:101;pattern(b,1,n);ck(pwrite(fd,b,n,off)==(ssize_t)n,"second staged bytes");return fd;}
static void __attribute__((unused)) patch(const char *p,int wide){int fd=open(p,O_RDONLY);ck(fd>=0,"native staged data reopen");unsigned char a[37],b[37];pattern(a,0,37);ck(pread(fd,b,37,13)==37&&!memcmp(a,b,37),"native first staged bytes");size_t n=wide?4:19;off_t off=wide?B+2:101;pattern(a,1,n);ck(pread(fd,b,n,off)==(ssize_t)n&&!memcmp(a,b,n),"native second staged bytes");close(fd);}
static void __attribute__((unused)) absent(const char *p){struct stat st;ck(stat(p,&st)<0&&errno==ENOENT,"native name absent");}
static void __attribute__((unused)) file_size(const char *p,off_t size){struct stat st;ck(!stat(p,&st)&&S_ISREG(st.st_mode)&&st.st_size==size,"native file size");}
static void __attribute__((unused)) value(const char *p,off_t off,const char *want,size_t n){int fd=open(p,O_RDONLY);unsigned char b[32];ck(fd>=0&&n<=sizeof(b),"native open value");ck(pread(fd,b,n,off)==(ssize_t)n&&!memcmp(b,want,n),"native exact value");close(fd);}
static void __attribute__((unused)) subtree(int moved){const char *name=moved?DST:SRC;struct stat st;absent(moved?SRC:DST);ck(!stat(name,&st)&&S_ISDIR(st.st_mode),"native moved/original directory");char path[256];snprintf(path,sizeof(path),"%s/child/item.txt",name);value(path,0,"subtree",7);}
static void __attribute__((unused)) old_state(void){
#if defined(SL_RECOVER_NR)
 file_size(NR2,4105);file_size(NR1,4096);
#elif defined(SL_RECOVER_DIR)
 subtree(0);
#elif defined(SL_RECOVER_SEP)
 file_size(RSEP,4);value(RSEP,0,"base",4);value(RPRED,0,"pred",4);
#endif
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);umask(022);mkdir("/dev",0755);mkdir("/mnt",0755);mkdir("/mnt2",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#if defined(SL_RECOVER_NR)||defined(SL_RECOVER_DIR)||defined(SL_RECOVER_SEP)
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"recover prior data only");old_state();ck(!umount("/mnt"),"clean recovery unmount");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload recovered Rust");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock recovered RO");old_state();ck(!umount("/mnt"),"native recovery unmount");stop(1);
#elif defined(SL_VERIFY_ALLOC_SEP_RESIZE)||defined(SL_VERIFY_ALLOC_SEP_RENAME)||defined(SL_VERIFY_ROOT_DELETE)||defined(SL_VERIFY_ALLOC_DELETE)||defined(SL_VERIFY_NR1)||defined(SL_VERIFY_NR2)||defined(SL_VERIFY_DIR_MOVE)
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock native RO");
 #if defined(SL_VERIFY_ALLOC_SEP_RESIZE)
 patch(PROOF,0);file_size(ASEP,20);value(ASEP,12,"NEWDATA!",8);
 #elif defined(SL_VERIFY_ALLOC_SEP_RENAME)
 patch(PROOF,0);absent(ASEP);file_size(ASEP_NEW,4);value(ASEP_NEW,0,"base",4);
 #elif defined(SL_VERIFY_ROOT_DELETE)
 patch(PROOF,0);absent(RSEP);file_size(RPRED,4);value(RPRED,0,"pred",4);
 #elif defined(SL_VERIFY_ALLOC_DELETE)
 patch(PROOF,0);absent(ASEP);file_size(APRED,4);value(APRED,0,"pred",4);
 #elif defined(SL_VERIFY_NR1)
 absent(NR1);file_size(NR2,4105);
 #elif defined(SL_VERIFY_NR2)
 absent(NR2);file_size(NR1,4096);
 #elif defined(SL_VERIFY_DIR_MOVE)
 patch(OCC,0);subtree(1);
 #endif
 ck(!umount("/mnt"),"native unmount");stop(1);
#else
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal,experimental_deferred_data"),"strict staged mount");
 #if defined(SL_ALLOC_SEP_RESIZE)
 int staged=stage(PROOF,0);(void)staged;int fd=open(ASEP,O_RDWR);ck(fd>=0&&pwrite(fd,"NEWDATA!",8,12)==8,"allocated separator resize after stage");close(fd);
 #elif defined(SL_ALLOC_SEP_RENAME)
 int staged=stage(PROOF,0);(void)staged;ck(!rename(ASEP,ASEP_NEW),"allocated separator rename after stage");
 #elif defined(SL_ROOT_DELETE)
 int staged=stage(PROOF,0);(void)staged;ck(!unlink(RSEP),"root separator delete after stage");
 #elif defined(SL_ALLOC_DELETE)
 int staged=stage(PROOF,0);(void)staged;ck(!unlink(ASEP),"allocated separator delete after stage");
 #elif defined(SL_NR1)
 int fd=stage(NR1,0);close(fd);ck(!unlink(NR1),"closed indexed one-cluster pending inode unlink");
 #elif defined(SL_NR2)
 int fd=stage(NR2,1);close(fd);ck(!unlink(NR2),"closed indexed two-cluster pending inode unlink");
 #elif defined(SL_NR_FAIL)
 int fd=stage(NR2,1);close(fd);ck(unlink(NR2)<0&&errno==EIO,"actual pending target EIO blocks indexed nonresident unlink");ck(open(NR2,O_RDONLY)<0&&errno==EIO,"latched open refusal");
 #elif defined(SL_DIR_MOVE)
 int staged=stage(OCC,0);(void)staged;ck(!rename(SRC,DST),"cross-parent directory move after stage");
 #elif defined(SL_DIR_MOVE_FAIL)
 int staged=stage(OCC,0);ck(rename(SRC,DST)<0&&errno==EIO,"prior stage EIO blocks directory move");ck(fsync(staged)<0&&errno==EIO,"durability error latched");
 #elif defined(SL_SEP_DELETE_FAIL)
 int staged=stage(PROOF,0);ck(unlink(RSEP)<0&&errno==EIO,"prior stage EIO blocks separator deletion");ck(fsync(staged)<0&&errno==EIO,"durability error latched");
 #elif defined(SL_MFT_CONFLICT)
 int staged=stage(OCC,0);(void)staged;struct statfs before,after;ck(!statfs("/mnt",&before),"active counts");
 ck(mount("/dev/vda","/mnt2","rustntfs",0,"experimental_mft_init")<0&&errno==EBUSY,"active staged superblock refuses fresh MFT initialization");
 ck(mount("/dev/vda","/mnt2","rustntfs",0,"experimental_mft_init,experimental_deferred_data")<0&&errno==EINVAL,"MFT plus deferred option invalid");
 ck(mount("/dev/vda","/mnt2","rustntfs",0,"experimental_mft_init,experimental_buffered_data")<0&&errno==EINVAL,"MFT plus raw buffered option invalid");
 ck(mount("/dev/vda","/mnt2","rustntfs",0,"experimental_mft_init,experimental_journal_init")<0&&errno==EINVAL,"MFT and journal creation separate mounts");
 ck(!statfs("/mnt",&after)&&before.f_files==after.f_files&&before.f_ffree==after.f_ffree,"active native record counts unchanged");
 #else
 #error scenario required
 #endif
 cut();
#endif
 return 125;
}

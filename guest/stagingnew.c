/* SPDX-License-Identifier: GPL-2.0-only */
/* Actual staged data drain before newly integrated allocation/index/MOVE. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#define OCC "/mnt/occupied.bin"
#define ALLOC "/mnt/sandbox/alloc.txt"
#define MOVE "/mnt/sandbox/native-renamed.bin"
#define OLD "/mnt/sandbox/src/victim.txt"
#define NEW "/mnt/sandbox/long-moved-victim.txt"
#define MOVED "/mnt/sandbox/src/into/n.bin"
#define IDX "/mnt/reserve/crosslink-src"
#define ENTRY "/mnt/wideindex/entry-015-new"
#define RENAMED "/mnt/wideindex/entry-015-renamed"
static void stop(int good){printf("STAGINGNEW_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){for(;;){puts("STAGINGNEW_POWER_CUT_READY");fflush(stdout);usleep(50000);}}
static void __attribute__((unused)) pattern(unsigned char *p,int phase,size_t n){for(size_t i=0;i<n;i++)p[i]=(i*19+phase*37+73)%251;}
static int __attribute__((unused)) stage(const char *p){
 int fd=open(p,O_RDWR);ck(fd>=0,"stage existing allocated source");
 unsigned char b[37];pattern(b,0,37);ck(pwrite(fd,b,37,13)==37,"stage partial one");
 pattern(b,1,19);ck(pwrite(fd,b,19,101)==19,"stage partial two");
 return fd;
}
static void __attribute__((unused)) verify_patch(const char *p){
 int fd=open(p,O_RDONLY);ck(fd>=0,"native staged file reopen");unsigned char a[37],b[37];
 pattern(a,0,37);ck(pread(fd,b,37,13)==37&&!memcmp(a,b,37),"first durable staged bytes");
 pattern(a,1,19);ck(pread(fd,b,19,101)==19&&!memcmp(a,b,19),"second durable staged bytes");close(fd);
}
static void __attribute__((unused)) file_size(const char *p,off_t size){
 struct stat st;ck(!stat(p,&st)&&S_ISREG(st.st_mode)&&st.st_size==size,"native exact size");
}
static void __attribute__((unused)) absent(const char *p){struct stat st;ck(stat(p,&st)<0&&errno==ENOENT,"name absent");}
static void __attribute__((unused)) verify_value(const char *p,off_t off,const char *value,size_t n){
 int fd=open(p,O_RDONLY);unsigned char b[32];ck(fd>=0&&n<=sizeof(b),"native value open");
 ck(pread(fd,b,n,off)==(ssize_t)n&&!memcmp(b,value,n),"native exact value");close(fd);
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);
 mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#if defined(STAGINGNEW_VERIFY_ALLOC)||defined(STAGINGNEW_VERIFY_GROW)||defined(STAGINGNEW_VERIFY_FREE)||defined(STAGINGNEW_VERIFY_MOVE)||defined(STAGINGNEW_VERIFY_MOVE_DATA)||defined(STAGINGNEW_VERIFY_INDEX_CREATE)||defined(STAGINGNEW_VERIFY_INDEX_RESIZE)||defined(STAGINGNEW_VERIFY_INDEX_RENAME)||defined(STAGINGNEW_VERIFY_INDEX_UNLINK)
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"native read-only");
 #if defined(STAGINGNEW_VERIFY_ALLOC)
 verify_patch(OCC);file_size(ALLOC,708);verify_value(ALLOC,700,"NEWDATA!",8);
 #elif defined(STAGINGNEW_VERIFY_GROW)
 verify_patch(ALLOC);file_size(ALLOC,904);verify_value(ALLOC,900,"MORE",4);
 #elif defined(STAGINGNEW_VERIFY_FREE)
 file_size(ALLOC,0);
 #elif defined(STAGINGNEW_VERIFY_MOVE)
 verify_patch(MOVE);absent(OLD);file_size(NEW,6);verify_value(NEW,0,"keepme",6);
 #elif defined(STAGINGNEW_VERIFY_MOVE_DATA)
 absent(MOVE);verify_patch(MOVED);file_size(MOVED,8192);
 #elif defined(STAGINGNEW_VERIFY_INDEX_CREATE)
 verify_patch(IDX);file_size(ENTRY,0);
 #elif defined(STAGINGNEW_VERIFY_INDEX_RESIZE)
 verify_patch(IDX);file_size(ENTRY,20);verify_value(ENTRY,12,"NEWDATA!",8);
 #elif defined(STAGINGNEW_VERIFY_INDEX_RENAME)
 verify_patch(IDX);absent(ENTRY);file_size(RENAMED,4);verify_value(RENAMED,0,"base",4);
 #elif defined(STAGINGNEW_VERIFY_INDEX_UNLINK)
 verify_patch(IDX);absent(ENTRY);
 #endif
 ck(!umount("/mnt"),"native unmount");
#elif defined(STAGINGNEW_MODE_RAW)||defined(STAGINGNEW_MODE_JOURNAL)
 mkdir("/mnt2",0755);module("/rust_ntfs.ko");
 #define MOUNT1(flags,opt) ck(!mount("/dev/vda","/mnt","rustntfs",flags,opt),"initial explicit mode")
 #define DENY(flags,opt) ck(mount("/dev/vda","/mnt2","rustntfs",flags,opt)<0&&errno==EBUSY,"conflicting active superblock mode refused: " #opt)
 #define SHARE(flags,opt) do{ck(!mount("/dev/vda","/mnt2","rustntfs",flags,opt),"matching mode can share: " #opt);ck(!umount("/mnt2"),"shared mount deactivated");}while(0)
 #define UNMOUNT() ck(!umount("/mnt"),"original mount remains valid and clean")
 #ifdef STAGINGNEW_MODE_RAW
 MOUNT1(MS_RDONLY,NULL);DENY(0,"experimental_overwrite");SHARE(MS_RDONLY,NULL);UNMOUNT();
 MOUNT1(0,"experimental_overwrite");DENY(MS_RDONLY,NULL);DENY(0,"experimental_journal");DENY(0,"experimental_journal_init");DENY(0,"experimental_buffered_data");SHARE(0,"experimental_overwrite");UNMOUNT();
 MOUNT1(0,"experimental_buffered_data");DENY(0,"experimental_overwrite");DENY(0,"experimental_journal");SHARE(0,"experimental_buffered_data");UNMOUNT();
 #else
 MOUNT1(0,"experimental_journal");DENY(MS_RDONLY,NULL);DENY(0,"experimental_overwrite");DENY(0,"experimental_buffered_data");DENY(0,"experimental_journal,experimental_deferred_data");DENY(0,"experimental_journal_init");SHARE(0,"experimental_journal");UNMOUNT();
 MOUNT1(0,"experimental_journal,experimental_deferred_data");DENY(0,"experimental_journal");DENY(0,"experimental_journal_init,experimental_deferred_data");DENY(0,"experimental_overwrite");DENY(0,"experimental_buffered_data");SHARE(0,"experimental_journal,experimental_deferred_data");UNMOUNT();
 #endif
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"clean module unload after matching and conflicting mounts");
#elif defined(STAGINGNEW_RECOVER_GROW)
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"recover prior data, no metadata transaction");
 file_size(ALLOC,708);verify_value(ALLOC,700,"NEWDATA!",8);ck(!umount("/mnt"),"recovery unmount");
#else
 module("/rust_ntfs.ko");ck(!mount("/dev/vda","/mnt","rustntfs",0,
    "experimental_journal,experimental_deferred_data"),"strict deferred mount");
 #if defined(STAGINGNEW_ALLOC)
 int data=stage(OCC),fd=open(ALLOC,O_RDWR);ck(fd>=0&&pwrite(fd,"NEWDATA!",8,700)==8,"resident allocation after prior stage");close(fd);(void)data;
 #elif defined(STAGINGNEW_REFUSE)
 int fd=stage(ALLOC);ck(!ftruncate(fd,708),"no-op truncate succeeds");
 ck(fchmod(fd,0600)<0&&errno==EOPNOTSUPP,"unsupported permission modification refused");
 ck(open("/mnt/sandbox/private.txt",O_CREAT|O_EXCL|O_RDWR,0600)<0&&errno==EOPNOTSUPP,"unsupported narrow create refused before journal");
 ck(unlink(ALLOC)<0&&errno==EBUSY,"open nonresident unlink refused before drain");
 #elif defined(STAGINGNEW_GROW_FAIL)
 int fd=stage(ALLOC);ck(pwrite(fd,"MORE",4,900)<0&&errno==EIO,"prior pending target write EIO blocks grow");
 struct stat st;ck(!fstat(fd,&st)&&st.st_size==708,"live inode size unchanged after failed drain");ck(fsync(fd)<0&&errno==EIO,"fsync reports latched prior drain failure");
 #elif defined(STAGINGNEW_GROW)
 int fd=stage(ALLOC);ck(pwrite(fd,"MORE",4,900)==4,"same inode grow after prior stage");
 #elif defined(STAGINGNEW_FREE)
 int fd=stage(ALLOC);ck(!ftruncate(fd,0),"same inode free after prior stage");
 #elif defined(STAGINGNEW_MOVE)
 int fd=stage(MOVE);ck(!rename(OLD,NEW),"cross-parent move after prior stage");(void)fd;
 #elif defined(STAGINGNEW_MOVE_DATA)
 int fd=stage(MOVE);ck(!rename(MOVE,MOVED),"same staged nonresident inode MOVE");(void)fd;
 #elif defined(STAGINGNEW_INDEX_CREATE)
 int fd=stage(IDX),child=open(ENTRY,O_CREAT|O_EXCL|O_RDWR,0644);ck(child>=0,"indexed create after stage");close(child);(void)fd;
 #elif defined(STAGINGNEW_INDEX_RESIZE)
 int fd=stage(IDX),child=open(ENTRY,O_RDWR);ck(child>=0&&pwrite(child,"NEWDATA!",8,12)==8,"indexed resize after stage");close(child);(void)fd;
 #elif defined(STAGINGNEW_INDEX_RENAME)
 int fd=stage(IDX);ck(!rename(ENTRY,RENAMED),"indexed rename after stage");(void)fd;
 #elif defined(STAGINGNEW_INDEX_UNLINK)
 int fd=stage(IDX);ck(!unlink(ENTRY),"indexed closed unlink after stage");(void)fd;
 #else
 #error staging operation required
 #endif
 cut();
#endif
 stop(1);
}

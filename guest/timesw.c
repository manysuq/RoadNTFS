/* SPDX-License-Identifier: GPL-2.0-only */
/* Actual explicit timestamp transactions, disposable guest PID1 only. */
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
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>
#define PATH "/mnt/sandbox/alloc.txt"
#define NEW "/mnt/sandbox/timed.txt"
#define DIR "/mnt/sandbox"
static const struct timespec old_at={1700000000,123456700},old_mt={1700000001,234567800};
static const struct timespec new_at={1720000000,987654300},new_mt={1720000001,876543200};
static void stop(int good){printf("TIMESW_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *p){int fd=open(p,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void unload(const char *p){ck(!syscall(SYS_delete_module,p,0),"unload");}
static void journal(void){ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"journal mount");}
static int eq(struct timespec a,struct timespec b){return a.tv_sec==b.tv_sec&&a.tv_nsec==b.tv_nsec;}
static struct stat snapshot(int fd){struct stat s;ck(!fstat(fd,&s),"fstat");return s;}
static void times_eq(int fd,struct timespec at,struct timespec mt){struct stat s=snapshot(fd);ck(eq(s.st_atim,at)&&eq(s.st_mtim,mt),"explicit atime/mtime exact");}
static void set_times(int fd,struct timespec at,struct timespec mt){struct timespec ts[2]={at,mt};ck(!futimens(fd,ts),"futimens");times_eq(fd,at,mt);}
static void __attribute__((unused)) old_or_new(int after){int fd=open(PATH,O_RDONLY);ck(fd>=0,"open target");times_eq(fd,after?new_at:old_at,after?new_mt:old_mt);char data[8];ck(pread(fd,data,sizeof(data),0)==4&&!memcmp(data,"base",4),"DATA unchanged");close(fd);}
static void __attribute__((unused)) native(int after){unload("rust_ntfs");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"native read-only reopen");old_or_new(after);ck(!umount("/mnt"),"native unmount");unload("ntfs3");}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) smoke(void){
    int fd=open(PATH,O_RDWR);ck(fd>=0,"resident file");(void)snapshot(fd);
    struct timespec before_epoch[2]={{-11644473601LL,0},old_mt};
    ck(!futimens(fd,before_epoch),"VFS clamp below supported 1601 epoch");
    times_eq(fd,(struct timespec){-11644473600LL,0},old_mt);
    struct stat s;
    struct timespec requested[2]={{-631152000,123456789},{-1,987654321}};
    ck(!futimens(fd,requested),"pre-1970 time and nanosecond quantization");
    struct timespec past_at={-631152000,123456700},past_mt={-1,987654300};times_eq(fd,past_at,past_mt);
    char b[16];ck(pread(fd,b,sizeof(b),0)==4&&!memcmp(b,"base",4),"resident data exact");times_eq(fd,past_at,past_mt);
    struct timespec omit[2]={{0,UTIME_OMIT},old_mt};ck(!futimens(fd,omit),"omit atime");times_eq(fd,past_at,old_mt);
    s=snapshot(fd);struct timespec both_omit[2]={{0,UTIME_OMIT},{0,UTIME_OMIT}};
    ck(!futimens(fd,both_omit),"both omit");struct stat omit_s=snapshot(fd);ck(eq(s.st_ctim,omit_s.st_ctim)&&eq(s.st_atim,omit_s.st_atim)&&eq(s.st_mtim,omit_s.st_mtim),"both omitted no effect");
    ck(!futimens(fd,NULL),"UTIME_NOW both by null");s=snapshot(fd);ck(eq(s.st_atim,s.st_mtim)&&eq(s.st_mtim,s.st_ctim),"UTIME_NOW same precise tick");
    set_times(fd,old_at,old_mt);
    pid_t pid=fork();ck(pid>=0,"nonowner check fork");
    if(!pid){struct timespec ts[2]={new_at,new_mt};if(setgid(1000)||setuid(1000))_exit(9);int r=utimensat(AT_FDCWD,PATH,ts,0);_exit(r<0&&(errno==EPERM||errno==EACCES)?0:8);}
    int status;ck(waitpid(pid,&status,0)==pid&&WIFEXITED(status)&&WEXITSTATUS(status)==0,"nonowner explicit times refused");times_eq(fd,old_at,old_mt);
    ck(pwrite(fd,"MORE",4,700)==4,"resident promotion");
    struct stat promoted=snapshot(fd);ck(promoted.st_size==704&&promoted.st_blocks==8&&eq(promoted.st_mtim,promoted.st_ctim)&&!eq(promoted.st_mtim,old_mt),"live resize timestamps changed together");
    set_times(fd,new_at,new_mt);
    struct timespec dts[2]={old_at,new_mt};ck(!utimensat(AT_FDCWD,DIR,dts,0),"directory explicit SI times");
    int dirfd=open(DIR,O_RDONLY|O_DIRECTORY);ck(dirfd>=0,"directory fd");times_eq(dirfd,old_at,new_mt);close(dirfd);
    struct stat before_rename=snapshot(fd);
    usleep(1000);ck(!rename(PATH,NEW),"rename allocated file (preserve FD)");
    struct stat renamed=snapshot(fd);ck(eq(renamed.st_mtim,before_rename.st_mtim)&&eq(renamed.st_atim,before_rename.st_atim)&&!eq(renamed.st_ctim,before_rename.st_ctim),"rename ctime only cache update");
    ck(pread(fd,b,4,700)==4&&!memcmp(b,"MORE",4),"nonresident data exact");times_eq(fd,new_at,new_mt);
    close(fd);ck(!umount("/mnt"),"clean unmount");
    journal();fd=open(NEW,O_RDONLY);ck(fd>=0,"Rust reopen renamed file");times_eq(fd,new_at,new_mt);s=snapshot(fd);ck(eq(s.st_ctim,renamed.st_ctim),"live ctime exact after reopen");close(fd);
    dirfd=open(DIR,O_RDONLY|O_DIRECTORY);ck(dirfd>=0,"directory reopen");times_eq(dirfd,old_at,new_mt);close(dirfd);ck(!umount("/mnt"),"Rust unmount");
    unload("rust_ntfs");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"native reopen");
    fd=open(NEW,O_RDONLY);ck(fd>=0,"native renamed fileread");times_eq(fd,new_at,new_mt);s=snapshot(fd);ck(eq(s.st_ctim,renamed.st_ctim),"native ctime exact");ck(pread(fd,b,4,700)==4&&!memcmp(b,"MORE",4),"native nonresident bytes");close(fd);
    dirfd=open(DIR,O_RDONLY|O_DIRECTORY);ck(dirfd>=0,"native directory reopen");times_eq(dirfd,old_at,new_mt);close(dirfd);ck(!umount("/mnt"),"native unmount");unload("ntfs3");
}
int main(void){
    setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
    mkdir("/dev",0755);mkdir("/mnt",0755);
    ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#if defined(TIMESW_INIT)
    journal();int fd=open(PATH,O_RDWR);ck(fd>=0,"baseline file");set_times(fd,old_at,old_mt);close(fd);
    ck(!umount("/mnt"),"baseline unmount");native(0);stop(1);
#elif defined(TIMESW_SMOKE)
    journal();smoke();stop(1);
#elif defined(TIMESW_FAIL)
    journal();old_or_new(0);int fd=open(PATH,O_RDWR);ck(fd>=0,"fault target");
    struct timespec ts[2]={new_at,new_mt};
    if(!futimens(fd,ts)){times_eq(fd,new_at,new_mt);close(fd);ck(!umount("/mnt"),"completed unmount");native(1);puts("METADATA_FAULT_SWEEP_COMPLETE");stop(1);}
    ck(errno==EIO,"injected SI transaction EIO");ck(futimens(fd,ts)<0,"latched write refusal");cut();
#elif defined(TIMESW_RECOVERY_FAIL)
    ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"injected/corrupt recovery refused");cut();
#elif defined(TIMESW_RECOVER_OLD) || defined(TIMESW_RECOVER_NEW)
    int after=0;
#ifdef TIMESW_RECOVER_NEW
    after=1;
#endif
    journal();old_or_new(after);ck(!umount("/mnt"),"recovered unmount");native(after);stop(1);
#else
#error test mode required
#endif
}

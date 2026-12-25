/* SPDX-License-Identifier: GPL-2.0-only */
/* Actual disjoint BIO error in one subspan of a locked large pagecache folio. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <signal.h>
#include <stdio.h>
#include <sys/klog.h>
#include <sys/mman.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>
#define PAGEBYTES 4096
#define START (1024*PAGEBYTES)
#define FAULT_OFF (START+3*PAGEBYTES)
static unsigned char b[128*1024];
static void stop(int good){printf("READSPAN_FAULT_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void bytes(size_t off,size_t n){for(size_t i=0;i<n;i++)if(b[i]!=(unsigned char)(((off+i)*37+((off+i)>>9)+13)%251))ck(0,"data byte mismatch");}
int main(void){
    if(getpid()!=1)return 125;
    setvbuf(stdout,NULL,_IONBF,0);
    mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
    ck(klogctl(8,NULL,8)>=0,"enable guest diagnostic console");
    int md=open("/rust_ntfs.ko",O_RDONLY);ck(md>=0&&!syscall(SYS_finit_module,md,"dyndbg=+p",0),"module debug only in this test");close(md);
    mkdir("/proc",0755);ck(!mount("proc","/proc","proc",0,NULL),"guest proc");
    int debug=open("/proc/dynamic_debug/control",O_WRONLY);
    const char command[]="module rust_ntfs +p";
    ck(debug>=0&&write(debug,command,sizeof(command)-1)==sizeof(command)-1,"enable actual module dynamic debug");close(debug);
    ck(!mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,NULL),"RO mount");
    int fd=open("/mnt/heavy.bin",O_RDONLY);ck(fd>=0,"mapped file open");
    for(size_t off=0;off<START;off+=sizeof(b)){
        ck(pread(fd,b,sizeof(b),off)==sizeof(b),"train sequential read large folios");bytes(off,sizeof(b));
    }
    ck(!readahead(fd,START,sizeof(b)),"queue middle multi-span readahead");
    errno=0;ssize_t n=pread(fd,b,sizeof(b),START);
#ifdef RNTFS_MULTI_ONCE
    if(n!=(ssize_t)sizeof(b)){
        ck(n>=0||errno==EIO,"one-shot error can short read or EIO");if(n>0)bytes(START,n);
        posix_fadvise(fd,START,sizeof(b),POSIX_FADV_DONTNEED);
    }
    ck(pread(fd,b,sizeof(b),START)==sizeof(b),"one-shot retry full data");bytes(START,sizeof(b));
#else
    ck((n<0&&errno==EIO)||(n>=0&&n<=FAULT_OFF-START),"persistent errored subspan not visible as successful data");if(n>0)bytes(START,n);
    errno=0;ck(pread(fd,b,PAGEBYTES,FAULT_OFF)<0&&errno==EIO,"persistent failed subspan demanded returns EIO");
    unsigned char *p=mmap(NULL,128*1024,PROT_READ,MAP_PRIVATE,fd,START);ck(p!=MAP_FAILED,"mmap fault fixture");
    pid_t pid=fork();ck(pid>=0,"fault child");if(!pid){volatile unsigned char x=p[FAULT_OFF-START];(void)x;_exit(9);}
    int st;ck(waitpid(pid,&st,0)==pid&&WIFSIGNALED(st)&&WTERMSIG(st)==SIGBUS,"failed subspan mmap SIGBUS");munmap(p,128*1024);
#endif
    ck(pread(fd,b,sizeof(b),START+512*1024)==sizeof(b),"separate unaffected region exact");bytes(START+512*1024,sizeof(b));
    close(fd);ck(!umount("/mnt"),"unmount and drain callbacks");ck(!umount("/proc"),"guest proc unmount");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload");stop(1);
}

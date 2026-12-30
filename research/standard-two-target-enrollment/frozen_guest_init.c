#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <grp.h>
#include <linux/fs.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/types.h>
#include <sys/wait.h>
#include <unistd.h>
#include "fixture_pins.h"
static void fail(const char *where){
    int e=errno;printf("FROZEN_RO_GUEST_FAILED %s errno=%d %s\n",where,e,strerror(e));fflush(stdout);
    reboot(RB_POWER_OFF);_exit(1);
}
static void check(int ok,const char *where){if(!ok)fail(where);}
static void same_payload(const char *path,int mul,int add,int mod,off_t size){
    unsigned char b[4096];int fd=open(path,O_RDONLY|O_CLOEXEC);
    check(fd>=0,"native-open");
    struct stat s;check(fstat(fd,&s)==0&&s.st_size==size,"native-size");
    for(int k=0;k<2;k++){
        off_t off=k?size-(off_t)sizeof(b):0;
        check(pread(fd,b,sizeof(b),off)==(ssize_t)sizeof(b),"native-read");
        for(size_t i=0;i<sizeof(b);i++)check(b[i]==(i*mul+add)%mod,"native-payload");
    }
    check(close(fd)==0,"native-close");
}
int main(void){
    if(mount("devtmpfs","/dev","devtmpfs",0,"")<0&&errno!=EBUSY)fail("devtmpfs");
    int con=open("/dev/console",O_RDWR);
    if(con>=0){dup2(con,1);dup2(con,2);if(con>2)close(con);}
    check(mount("proc","/proc","proc",0,"")==0,"proc");
    check(mount("sysfs","/sys","sysfs",0,"")==0,"sys");
    for(int i=0;i<100&&access("/dev/vda",F_OK)!=0;i++)usleep(100000);
    int fd=open("/dev/vda",O_RDONLY|O_CLOEXEC),ro=0,logical=0,physical=0;
    unsigned long long bytes=0;
    check(fd>=0&&ioctl(fd,BLKROGET,&ro)==0&&ro==1,"actual-vda-ro");
    check(ioctl(fd,BLKGETSIZE64,&bytes)==0&&bytes==128ULL*1024*1024&&
        ioctl(fd,BLKSSZGET,&logical)==0&&logical==512&&ioctl(fd,BLKPBSZGET,&physical)==0&&physical==4096,"geometry");
    check(close(fd)==0&&chmod("/dev/vda",0444)==0,"read-only-device-node");
    printf("FROZEN_RO_GUEST_BEGIN ro=%d bytes=%llu logical=%d physical=%d\n",ro,bytes,logical,physical);fflush(stdout);
    pid_t pid=fork();check(pid>=0,"fork");
    if(pid==0){
        check(setgroups(0,NULL)==0&&setgid(65534)==0&&setuid(65534)==0,"drop-privileges");
        execl("/frozen-ro","frozen-ro","/dev/vda","/seed",
            FIXTURE_SEED_SHA,FIXTURE_ENROLLMENT_SHA,(char*)NULL);
        fail("exec");
    }
    int status=0;check(waitpid(pid,&status,0)==pid&&WIFEXITED(status)&&WEXITSTATUS(status)==0,"verifier-result");
    printf("FROZEN_RO_GUEST_VERIFIER_OK\n");fflush(stdout);
    // Independent stock driver clean read-only reopen, not journal recovery.
    fd=open("/ntfs3.ko",O_RDONLY|O_CLOEXEC);
    check(fd>=0&&syscall(SYS_finit_module,fd,"",0)==0&&close(fd)==0,"stock-ntfs3");
    check(mount("/dev/vda","/mnt","ntfs3",MS_RDONLY|MS_NOSUID|MS_NODEV,"")==0,"stock-ro-mount");
    same_payload("/mnt/cohort-A/zz-target-A.bin",37,3,251,16*1024*1024);
    same_payload("/mnt/cohort-B/zz-target-B.bin",19,5,253,16*1024*1024);
    same_payload("/mnt/lab-reserved.bin",13,1,247,8*1024*1024);
    check(umount("/mnt")==0,"stock-unmount");
    fd=open("/dev/vda",O_RDONLY|O_CLOEXEC);
    check(fd>=0&&ioctl(fd,BLKROGET,&ro)==0&&ro==1&&close(fd)==0,"final-ro");
    printf("FROZEN_RO_GUEST_STOCK_REOPEN_OK ro=%d files=3 payload_bytes=24576\n",ro);fflush(stdout);
    reboot(RB_POWER_OFF);return 0;
}


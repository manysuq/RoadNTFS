/* SPDX-License-Identifier: GPL-2.0-only */
/* Disposable QEMU guest PID 1; never run on the host. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/wait.h>
#include <unistd.h>
#include <linux/reboot.h>
static void shutdown_guest(int status) {
    printf("RNTFS_GUEST_RESULT=%s\n", status ? "FAIL" : "PASS");
    fflush(stdout); sync(); reboot(LINUX_REBOOT_CMD_POWER_OFF);
    for (;;) pause();
}
static void fail(const char *msg) { perror(msg); shutdown_guest(1); }
static void check(int ok,const char *label) {
    if(!ok){fprintf(stderr,"FAILED: %s\n",label);shutdown_guest(1);} printf("PASS: %s\n",label);
}
static void command(char *const argv[]) {
    pid_t p=fork();
    if(p<0) fail("fork");
    if(!p) {execv(argv[0],argv); perror(argv[0]); _exit(127);}
    int status=0;
    if(waitpid(p,&status,0)<0) fail("waitpid");
    check(WIFEXITED(status)&&WEXITSTATUS(status)==0,argv[0]);
}
int main(void) {
    setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);
    puts("RNTFS: disposable guest PID 1");
    if(getpid()!=1) return 125;
    mkdir("/dev",0755);mkdir("/proc",0755);mkdir("/sys",0755);mkdir("/mnt",0755);mkdir("/bad",0755);
    if(mount("devtmpfs","/dev","devtmpfs",0,NULL)&&errno!=EBUSY)fail("devtmpfs");
    if(mount("proc","/proc","proc",0,NULL))fail("proc");
    int fd=open("/rust_ntfs.ko",O_RDONLY|O_CLOEXEC);
    if(fd<0)fail("open module");
    if(syscall(SYS_finit_module,fd,"",0)<0)fail("finit_module");
    close(fd); puts("RNTFS: module loaded");
    for(int i=0;i<50 && access("/dev/vde",F_OK);i++)usleep(100000);
    check(access("/dev/vda",F_OK)==0&&access("/dev/vde",F_OK)==0,"all disposable virtio devices present");
    check(mount("/dev/vda","/mnt","rustntfs",0,NULL)<0,"RW mount refused");
    if(mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,NULL))fail("mount good NTFS");
    puts("PASS: real read-only mount");
    char *ls[]={"/usr/bin/ls","-la","--quoting-style=literal","--show-control-chars","/mnt",NULL};
    command(ls);
    char *cat[]={"/usr/bin/cat","/mnt/hello.txt","/mnt/Привет.txt",NULL};
    command(cat);
    char *sha[]={"/usr/bin/sha256sum","/mnt/hello.txt","/mnt/large.bin","/mnt/Привет.txt",NULL};
    command(sha);
    fd=open("/mnt/LARGE.BIN",O_RDONLY);if(fd<0)fail("open large");
    unsigned char buf[257];
    ssize_t n=pread(fd,buf,sizeof(buf),4093);check(n==(ssize_t)sizeof(buf),"cross-cluster pread length");
    for(size_t i=0;i<sizeof(buf);i++){size_t off=i+4093;if(buf[i]!=(off*37+(off>>9)+13)%251)fail("cross-cluster data");}
    check(pread(fd,buf,sizeof(buf),255123)==0,"EOF");
    close(fd);
    fd=open("/mnt/ПРИВЕТ.TXT",O_RDONLY);check(fd>=0,"Unicode UpCase lookup");close(fd);
    fd=open("/mnt/hello.txt",O_WRONLY);check(fd<0,"write existing refused");
    fd=open("/mnt/created.txt",O_WRONLY|O_CREAT,0600);check(fd<0,"create refused");
    check(mount(NULL,"/mnt",NULL,MS_REMOUNT,NULL)<0,"RW remount refused");
    if(umount("/mnt"))fail("clean umount");
    puts("PASS: clean unmount");
    const char *bad[]={"/dev/vdb","/dev/vdc","/dev/vdd","/dev/vde"};
    const char *label[]={"bad boot signature refused","bad MFT USA refused","bad MFT runlist refused","dirty volume refused"};
    for(size_t i=0;i<4;i++) {
        int r=mount(bad[i],"/bad","rustntfs",MS_RDONLY,NULL);
        printf("Malformed mount %s: rc=%d errno=%d\n",bad[i],r,errno);
        if(!r){umount("/bad");check(0,label[i]);}
        check(errno==EINVAL || errno==EIO || errno==EOPNOTSUPP || errno==EUCLEAN,label[i]);
    }
    if(syscall(SYS_delete_module,"rust_ntfs",0)<0)fail("delete_module");
    puts("PASS: module unloaded");
    shutdown_guest(0);
}

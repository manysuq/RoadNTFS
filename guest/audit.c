/* SPDX-License-Identifier: GPL-2.0-only */
/* Ownership checks of intentionally malformed regular images in guest only. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <stdio.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
static void stop(int good) {
    printf("AUDIT_GUEST=%s\n", good ? "PASS" : "FAIL"); fflush(stdout);
    sync(); reboot(LINUX_REBOOT_CMD_POWER_OFF); for (;;) pause();
}
static void ck(int x, const char *why) {
    if (!x) { fprintf(stderr,"FAIL: %s errno=%d\n",why,errno); stop(0); }
    printf("PASS: %s\n",why);
}
int main(void) {
    setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);
    if (getpid()!=1) return 125;
    mkdir("/dev",0755);mkdir("/mnt",0755);
    ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
    int fd=open("/rust_ntfs.ko",O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),"module load");close(fd);
#if defined(AUDIT_INIT_REFUSE) || defined(AUDIT_CLEAN_REFUSE) || defined(AUDIT_RECOVERY_REFUSE)
#ifdef AUDIT_INIT_REFUSE
    const char *opt="experimental_journal_init";
#else
    const char *opt="experimental_journal";
#endif
    errno=0;
    int rc=mount("/dev/vda","/mnt","rustntfs",0,opt);
    ck(rc<0&&(errno==EUCLEAN||errno==EIO||errno==EOPNOTSUPP),"unsafe metadata ownership refused before expose/replay");
#elif defined(AUDIT_CUT_CREATE)
    ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"valid journal clean mount");
    errno=0;fd=open("/mnt/sandbox/audit.txt",O_CREAT|O_EXCL|O_WRONLY,0644);
    ck(fd<0&&errno==EIO,"injected generic create fault");
    puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for (;;) pause();
#elif defined(AUDIT_RECOVER_OLD)
    ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"valid old-overlay recovery");
    ck(access("/mnt/sandbox/audit.txt",F_OK)<0&&errno==ENOENT,"not visible after rollback");
    ck(!umount("/mnt"),"unmount recovered volume");
#else
#error missing audit mode
#endif
    ck(!syscall(SYS_delete_module,"rust_ntfs",0),"module unload");stop(1);
}

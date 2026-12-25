/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <stdlib.h>
#include <stdio.h>
#include <unistd.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <linux/reboot.h>
#include <sys/syscall.h>
#include <sys/stat.h>
#include <sys/vfs.h>
#include <fcntl.h>
#include <errno.h>
#include <string.h>
static void stop(int ok) { printf("STATFS_GUEST=%s\n",ok?"PASS":"FAIL"); fflush(stdout); sync(); reboot(LINUX_REBOOT_CMD_POWER_OFF); for(;;)pause(); }
static void check(int ok,const char*what){if(!ok){fprintf(stderr,"FAIL: %s (%m)\n",what);stop(0);}printf("PASS: %s\n",what);}
static void module(const char*p){int fd=open(p,O_RDONLY);check(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static struct statfs report(const char*fs,const char*dev,const char*phase){struct statfs s;
 check(!statfs("/mnt",&s),"statfs success");
 printf("STATFS driver=%s dev=%s phase=%s bsize=%ld frsize=%ld blocks=%llu free=%llu avail=%llu files=%llu ffree=%llu namelen=%ld fsidlo=%u fsidhi=%u\n",fs,dev,phase,(long)s.f_bsize,(long)s.f_frsize,(unsigned long long)s.f_blocks,(unsigned long long)s.f_bfree,(unsigned long long)s.f_bavail,(unsigned long long)s.f_files,(unsigned long long)s.f_ffree,(long)s.f_namelen,(unsigned)s.f_fsid.__val[0],(unsigned)s.f_fsid.__val[1]);
 return s;
}
static void __attribute__((unused)) verify(const char*fs,const char*dev){
 check(!mount(dev,"/mnt",fs,MS_RDONLY,NULL),"RO mount");
 struct statfs s=report(fs,dev,"first"),again=report(fs,dev,"repeat");
 check(s.f_blocks==again.f_blocks&&s.f_bfree==again.f_bfree&&s.f_files==again.f_files&&s.f_ffree==again.f_ffree,"stable repeated statfs");
 check(!umount("/mnt"),"unmount");
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);
 check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#ifdef STATFS_RW
 check(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal_init"),"explicit journal mount");
 struct statfs before=report("rustntfs","/dev/vda","before-create");
 int fd=open("/mnt/sandbox/stats.txt",O_CREAT|O_EXCL|O_WRONLY,0644);check(fd>=0,"create resident file");close(fd);
 struct statfs created=report("rustntfs","/dev/vda","after-create");
 check(created.f_files==before.f_files&&created.f_ffree+1==before.f_ffree&&created.f_bfree==before.f_bfree,"live MFT free count decrements");
 check(!unlink("/mnt/sandbox/stats.txt"),"unlink resident file");
 struct statfs removed=report("rustntfs","/dev/vda","after-unlink");
 check(removed.f_files==before.f_files&&removed.f_ffree==before.f_ffree&&removed.f_bfree==before.f_bfree,"live MFT free count restores");check(!umount("/mnt"),"journal unmount");
 check(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"journal reopen");
 report("rustntfs","/dev/vda","after-reopen");check(!umount("/mnt"),"journal reopen unmount");
#else
#ifdef STATFS_GEOMETRY
 verify("rustntfs","/dev/vda");
#else
 verify("rustntfs","/dev/vda");verify("rustntfs","/dev/vdb");verify("rustntfs","/dev/vdc");
 for(char c='d';c<='f';c++){char dev[]="/dev/vda";dev[7]=c;check(!mount(dev,"/mnt","rustntfs",MS_RDONLY,NULL),"unsupported bitmap fixture mount");
  int fd=open("/mnt/hello.txt",O_RDONLY);check(fd>=0,"ordinary read unaffected");close(fd);
  struct statfs s;errno=0;check(statfs("/mnt",&s)<0&&errno==(c=='f'?EOPNOTSUPP:EIO),"malformed/unsupported statfs explicitly fails");check(!umount("/mnt"),"bad unmount");}
#endif
#endif
 check(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");
 verify("ntfs3","/dev/vda");
#if !defined(STATFS_GEOMETRY) && !defined(STATFS_RW)
 verify("ntfs3","/dev/vdb");verify("ntfs3","/dev/vdc");
#endif
 stop(1);
}

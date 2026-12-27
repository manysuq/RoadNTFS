/* SPDX-License-Identifier: GPL-2.0-only
 * Native stock ntfs3 dirty-volume admission probe on the caller's
 * disposable copy only. No force option, no host devices. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/syscall.h>
#include <unistd.h>
static void stop(int ok) {
  printf("SWAP_GUEST=%s\n",ok?"PASS":"FAIL");
  fflush(NULL);reboot(RB_POWER_OFF);for (;;) pause();
}
static void check(int ok,const char *label) {
  if(!ok){printf("failure: %s (%d %s)\n",label,errno,strerror(errno));stop(0);}
}
static void module(const char *file) {
  int fd=open(file,O_RDONLY);check(fd>=0,file);
  check(syscall(SYS_finit_module,fd,"",0)==0,file);close(fd);
}
int main(void) {
  if(getpid()!=1)return 125;
  setbuf(stdout,NULL);
  check(mount("devtmpfs","/dev","devtmpfs",0,NULL)==0||errno==EBUSY,"devtmpfs");
  module("/nls_utf8.ko");module("/ntfs3.ko");
  int rc=mount("/dev/vda","/mnt","ntfs3",MS_NOSUID|MS_NODEV,"iocharset=utf8");
  if(rc==0){printf("TYPED_NATIVE_RW_ADMITTED_DIRTY=YES\n");umount("/mnt");stop(0);}
  printf("TYPED_NATIVE_RW_REFUSED errno=%d\n",errno);
  stop(1);
}

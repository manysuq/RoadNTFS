/* SPDX-License-Identifier: GPL-2.0-only
 * Isolated PID1 reader only: no user paths and no writable disk. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
static void stop(int ok) {
  printf("SWAP_NTFS3_READONLY=%s\n",ok ? "PASS" : "FAIL");
  fflush(NULL);reboot(RB_POWER_OFF);for (;;) pause();
}
static void check(int ok,const char *label) {
  if(!ok){printf("failure: %s (%d %s)\n",label,errno,strerror(errno));stop(0);}
}
static void module(const char *file) {
  int fd=open(file,O_RDONLY);check(fd>=0,file);
  check(syscall(SYS_finit_module,fd,"",0)==0,file);close(fd);
}
static void same(const char *native,const char *oracle) {
  static unsigned char a[65536],b[65536];struct stat st,ref;
  int fd=open(native,O_RDONLY),g=open(oracle,O_RDONLY);check(fd>=0&&g>=0,"open exact pair");
  check(!fstat(fd,&st)&&!fstat(g,&ref)&&st.st_size==16777216&&st.st_size==ref.st_size,"exact lengths");
  for(int j=0;j<256;j++){
    check(read(fd,a,sizeof(a))==(ssize_t)sizeof(a),"read native");
    check(read(g,b,sizeof(b))==(ssize_t)sizeof(b),"read oracle");
    check(!memcmp(a,b,sizeof(a)),"byte-for-byte native equality");
  }
  check(read(fd,a,1)==0&&read(g,b,1)==0,"exact EOF");close(fd);close(g);
}
int main(void) {
  if(getpid()!=1)return 125;
  setbuf(stdout,NULL);
  check(mount("devtmpfs","/dev","devtmpfs",0,NULL)==0||errno==EBUSY,"devtmpfs");
  module("/nls_utf8.ko");module("/ntfs3.ko");
  check(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY|MS_NOSUID|MS_NODEV,"iocharset=utf8"),"native readonly mount");
  same("/mnt/stream.bin","/target-expected");same("/mnt/lab-reserved.bin","/scratch-expected");
  check(!umount("/mnt"),"native readonly unmount");stop(1);
}

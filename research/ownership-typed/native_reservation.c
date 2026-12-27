/* SPDX-License-Identifier: GPL-2.0-only
 * Isolated stock Linux ntfs3 policy probe on synthetic regular-image
 * fixture. Never use as a Windows ACL or cross-mount privacy guarantee. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <stdint.h>
#include <stdlib.h>
#include <grp.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/xattr.h>
#include <sys/wait.h>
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
static const char *reserve="/mnt/private/reserve.bin",*control="/mnt/private/control.bin",*dir="/mnt/private";
static unsigned char sd[100];
static const unsigned char system_sid[12]={1,1,0,0,0,0,0,5,18,0,0,0};
static const unsigned char admin_sid[16]={1,2,0,0,0,0,0,5,32,0,0,0,0x20,0x02,0,0};
static void p16(unsigned char *p,uint16_t n){p[0]=n&255;p[1]=n>>8;}
static void p32(unsigned char *p,uint32_t n){p[0]=n&255;p[1]=(n>>8)&255;p[2]=(n>>16)&255;p[3]=n>>24;}
static void build_sd(void) {
  /* Self-relative protected DACL, no Everyone/Users/Authenticated Users
   * ACE: only LocalSystem and BUILTIN Administrators have FILE_ALL_ACCESS.
   * We test persistence, not Windows' authorization stack. */
  memset(sd,0,sizeof(sd));sd[0]=1;p16(sd+2,0x9004);p32(sd+4,20);p32(sd+8,32);p32(sd+16,48);
  memcpy(sd+20,system_sid,sizeof(system_sid));memcpy(sd+32,admin_sid,sizeof(admin_sid));
  sd[48]=2;p16(sd+50,52);p16(sd+52,2);
  sd[56]=0;p16(sd+58,20);p32(sd+60,0x001f01ff);memcpy(sd+64,system_sid,12);
  sd[76]=0;p16(sd+78,24);p32(sd+80,0x001f01ff);memcpy(sd+84,admin_sid,16);
}
static int read_byte(const char *path) {
  unsigned char c;
  int fd=open(path,O_RDONLY);
  if(fd<0)return -errno;
  int ok=read(fd,&c,1)==1;close(fd);return ok?1:-EIO;
}
static void probe(const char *name,int expect_acl) {
  pid_t p=fork();check(p>=0,"fork unprivileged");
  if(!p){
    check(!setgroups(0,NULL)&&!setgid(65534)&&!setuid(65534),"drop privileges");
    int t=read_byte("/mnt/target.bin"),r=read_byte(reserve),c=read_byte(control);
    printf("TYPED_NATIVE_ACCESS policy=%s target=%d reserved=%d control=%d\n",name,t,r,c);
    /* Native policy is an empirical result, not a pass by definition.
     * target must remain readable for a meaningful test. */
    if(t!=1)_exit(2);
    if(expect_acl&&r<0&&c<0)_exit(0);
    if(!expect_acl)_exit(0);
    _exit(1);
  }
  int st;check(waitpid(p,&st,0)==p&&WIFEXITED(st),"unprivileged status");
  printf("TYPED_NATIVE_POLICY policy=%s exit=%d\n",name,WEXITSTATUS(st));
  check(WEXITSTATUS(st)!=2,"native target must remain readable");
}
static int inspect_sd(const char *path) {
  unsigned char got[4096];ssize_t n=getxattr(path,"system.ntfs_security",got,sizeof(got));
  return n==(ssize_t)sizeof(sd)&&!memcmp(sd,got,sizeof(sd));
}
int main(void) {
  if(getpid()!=1)return 125;
  setbuf(stdout,NULL);
  check(mount("devtmpfs","/dev","devtmpfs",0,NULL)==0||errno==EBUSY,"devtmpfs");
  module("/nls_utf8.ko");module("/ntfs3.ko");
  check(!mount("/dev/vda","/mnt","ntfs3",MS_NOSUID|MS_NODEV,"iocharset=utf8,acl,uid=0,gid=0,umask=0000"),"native seed acl mount");
  check(!mkdir(dir,0700),"native private directory");
  /* Native-created NTFS 3.1 files carry extended STANDARD_INFORMATION
   * including security id. Old ntfscp-created 48B SI files can reject
   * system.ntfs_security even with a valid descriptor. */
  for(int i=0;i<2;i++){
    const char *path=i?control:reserve;
    int fd=open(path,O_CREAT|O_EXCL|O_WRONLY,0600);check(fd>=0,"native reserve create");
    unsigned char pattern[4096];memset(pattern,i+2,sizeof(pattern));
    check(write(fd,pattern,sizeof(pattern))==(ssize_t)sizeof(pattern)&&!fsync(fd),"native reserve init");
    close(fd);
  }
  check(!chmod("/mnt/target.bin",0644)&&!chmod(dir,0700)&&!chmod(reserve,0600)&&!chmod(control,0600),"native chmod");
  build_sd();
  int d=setxattr(dir,"system.ntfs_security",sd,sizeof(sd),0),ed=d?errno:0;
  int r=setxattr(reserve,"system.ntfs_security",sd,sizeof(sd),0),er=r?errno:0;
  int c=setxattr(control,"system.ntfs_security",sd,sizeof(sd),0),ec=c?errno:0;
  printf("TYPED_NATIVE_SD_SET reserve=%d/%d control=%d/%d dir=%d/%d\n",r,er,c,ec,d,ed);
  if(!r&&!c&&!d)printf("TYPED_NATIVE_SD_LIVE reserve=%d control=%d dir=%d\n",inspect_sd(reserve),inspect_sd(control),inspect_sd(dir));
  check(!umount("/mnt"),"native prep unmount");
  check(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY|MS_NOSUID|MS_NODEV,"iocharset=utf8,acl,uid=0,gid=0,umask=0000"),"native protected RO remount");
  struct stat st;check(!stat(dir,&st),"directory stat");
  printf("TYPED_NATIVE_DIR_MODE=%o uid=%u gid=%u\n",st.st_mode&0777,st.st_uid,st.st_gid);
  printf("TYPED_NATIVE_SD_REMOUNT reserve=%d control=%d dir=%d\n",inspect_sd(reserve),inspect_sd(control),inspect_sd(dir));
  probe("acl",1);
  check(!umount("/mnt"),"ACL unmount");
  check(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY|MS_NOSUID|MS_NODEV,"iocharset=utf8,uid=0,gid=0,umask=0000"),"native default-policy RO remount");
  probe("default",0);
  check(!umount("/mnt"),"default-policy unmount");
  stop(1);
}

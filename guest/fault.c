/* SPDX-License-Identifier: GPL-2.0-only */
/* Deterministic QEMU blkdebug failure injection, guest PID 1 only. */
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
#include <unistd.h>
static void stop(int good){printf("FAULT_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);
 if(getpid()!=1)return 125;
 mkdir("/dev",0755);mkdir("/mnt",0755);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
 int fd=open("/rust_ntfs.ko",O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),"load module");close(fd);
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_overwrite"),"experimental mount");
 fd=open("/mnt/bench.bin",O_RDWR|O_DSYNC);ck(fd>=0,"open existing file");
 unsigned char old[8192],b[8192],new[8192];
 ck(pread(fd,old,sizeof(old),0)==sizeof(old),"original data");
 memset(new,0xee,sizeof(new));
#ifdef RNTFS_FAULT_PARTIAL
 ck(pwrite(fd,new,sizeof(new),0)==4096,"mid-request failure returned durable 4KiB prefix");
#else
 ck(pwrite(fd,new,4096,0)<0&&errno==EIO,"injected real device write failure propagated");
#endif
 ck(fsync(fd)<0&&errno==EIO,"fsync failure latch");
 ck(pwrite(fd,new,4096,8192)<0&&errno==EIO,"subsequent write refused on failed mount");
 ck(pread(fd,b,sizeof(b),0)==sizeof(b),"read after failure");
#ifdef RNTFS_FAULT_PARTIAL
 ck(!memcmp(b,new,4096)&&!memcmp(b+4096,old+4096,4096),"durable prefix/failed suffix exact");
#else
 ck(!memcmp(b,old,sizeof(b)),"failed immediate write not served from cache");
#endif
 close(fd);ck(!umount("/mnt"),"unmount failed device");
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload");
 stop(1);
}

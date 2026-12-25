/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <stdio.h>
#include <unistd.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <linux/reboot.h>
#include <sys/syscall.h>
#include <sys/stat.h>
#include <sys/xattr.h>
#include <fcntl.h>
#include <errno.h>
#include <string.h>
static void p32(unsigned char*p,unsigned v){for(int i=0;i<4;i++)p[i]=(unsigned char)(v>>(i*8));}
static void stop(int ok){printf("METADATA_PREP=%s\n",ok?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void check(int ok,const char*what){if(!ok){fprintf(stderr,"FAIL %s (%m)\n",what);stop(0);}}
int main(void){if(getpid()!=1)return 125;setvbuf(stdout,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");int fd=open("/ntfs3.ko",O_RDONLY);check(fd>=0&&!syscall(SYS_finit_module,fd,"",0),"stock module");close(fd);
 check(!mount("/dev/vda","/mnt","ntfs3",0,NULL),"stock mount");check(!mkdir("/mnt/modern-dir",0755),"modern dir");fd=open("/mnt/modern.txt",O_WRONLY|O_CREAT|O_EXCL,0644);check(fd>=0&&write(fd,"modern data",11)==11&&!fsync(fd)&&!close(fd),"modern file");
 unsigned char attrib[4]={0x27,0,0,0};check(!setxattr("/mnt/modern.txt","system.ntfs_attrib",attrib,4,0),"set DOS attrib in native");
 /* Native stock-created file has a self-relative default descriptor. Use
  * its complete SID/ACE bytes to form a second, valid descriptor with large
  * allocated ACL space so the mirror reader crosses 4KiB. */
 unsigned char base[128],expanded[4148]={0};
 check(getxattr("/mnt/modern.txt","system.ntfs_security",base,sizeof(base))==80,"native default SD");
 check(base[4]==48&&base[8]==64&&base[16]==20&&base[22]==28,"native SD shape");
 memcpy(expanded,base,48);p32(expanded+4,4116);p32(expanded+8,4132);expanded[22]=0;expanded[23]=16;
 memcpy(expanded+4116,base+48,32);
 check(!setxattr("/mnt/modern-dir","system.ntfs_security",expanded,sizeof(expanded),0),"modern large native SD");
 check(getxattr("/mnt/modern-dir","system.ntfs_security",NULL,0)==sizeof(expanded),"native large SD length");
 sync();check(!umount("/mnt"),"unmount");stop(1);}

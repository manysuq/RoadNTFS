/* SPDX-License-Identifier: GPL-2.0-only */
/* Stock native preparation of diverse and long-shared-prefix directory fixtures. */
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
static void stop(int good){printf("PREFIXMIX_PREP=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL %s errno=%d\n",label,errno);stop(0);}}
static void write_file(const char *p,unsigned n,int longprefix){int fd=open(p,O_WRONLY|O_CREAT|O_EXCL|O_CLOEXEC,0644);ck(fd>=0,p);char b[80];int len=snprintf(b,sizeof(b),"prefix-fixture=%d entry=%04u data\n",longprefix,n);ck(write(fd,b,len)==len&&!close(fd),"write fixture");}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");int fd=open("/ntfs3.ko",O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),"native module");close(fd);ck(!mount("/dev/vda","/mnt","ntfs3",0,"iocharset=utf8"),"native synthetic mount");ck(!mkdir("/mnt/varied",0755)&&!mkdir("/mnt/longprefix",0755),"create directories");
 char path[160],prefix[41];memset(prefix,'p',40);prefix[40]=0;
 for(unsigned i=0;i<1200;i++){snprintf(path,sizeof(path),"/mnt/varied/%c-%04u-%08x.txt",'a'+(i%26),i,i*2654435761u);write_file(path,i,0);}
 for(unsigned i=0;i<200;i++){snprintf(path,sizeof(path),"/mnt/longprefix/%s-item-%04u.txt",prefix,i);write_file(path,i,1);}
 sync();ck(!umount("/mnt"),"native unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");stop(1);
}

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
#include <fcntl.h>
#include <errno.h>
static void stop(int ok) { printf("BLOCKS_REVIEW=%s\n",ok?"PASS":"FAIL"); fflush(stdout); sync(); reboot(LINUX_REBOOT_CMD_POWER_OFF); for(;;)pause(); }
static void check(int ok,const char*what){if(!ok){fprintf(stderr,"FAIL: %s (%m)\n",what);stop(0);}}
static void module(const char*p){int fd=open(p,O_RDONLY);check(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void files(const char*fs,const char*dev,const char**names,size_t n){check(!mount(dev,"/mnt",fs,MS_RDONLY,NULL),"RO mount");
 for(size_t i=0;i<n;i++){struct stat st;check(!stat(names[i],&st),"stat");printf("BLOCKS fs=%s dev=%s path=%s size=%lld blocks=%llu\n",fs,dev,names[i],(long long)st.st_size,(unsigned long long)st.st_blocks);}
 check(!umount("/mnt"),"unmount");}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);
 check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");module("/ntfs3.ko");
 const char *plain[]={"/mnt/hello.txt","/mnt/large.bin"};const char *frag[]={"/mnt/fragment.bin","/mnt/bench.bin"};const char*sparse[]={"/mnt/sparse.bin"};const char*comp[]={"/mnt/compressed.bin","/mnt/tiny.txt"};const char*listed[]={"/mnt/large.bin"};
 const char*drivers[]={"rustntfs","ntfs3"};for(size_t i=0;i<2;i++){files(drivers[i],"/dev/vda",plain,2);files(drivers[i],"/dev/vdb",frag,2);files(drivers[i],"/dev/vdc",sparse,1);files(drivers[i],"/dev/vdd",comp,2);files(drivers[i],"/dev/vde",listed,1);}
 stop(1);
}

/* SPDX-License-Identifier: GPL-2.0-only
 * Isolated PID1 probe, owned freshly formatted private QEMU device only. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/mount.h>
#include <sys/syscall.h>
#include <unistd.h>
static void ck(int x,const char *s){if(!x){perror(s);printf("NATIVE_LEASE_FAIL %s\n",s);_exit(1);}}
static void mod(const char *p){int fd=open(p,O_RDONLY);ck(fd>=0,p);ck(syscall(SYS_finit_module,fd,"",0)==0,p);close(fd);}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");mod("/nls_utf8.ko");mod("/ntfs3.ko");
 int fd=open("/mode",O_RDONLY);char mode=0;ck(fd>=0&&read(fd,&mode,1)==1,"mode");close(fd);
 int r=mount("/dev/vda","/mnt","ntfs3",MS_NOSUID|MS_NODEV,"iocharset=utf8");int e=errno;
 if(r<0)printf("NATIVE_LEASE_NORMAL_LOCATION_REFUSED=%d\n",e);
 else {
   printf("NATIVE_LEASE_NORMAL_RW_ADMITTED=1\n");
   if(mode=='w'){unsigned char b[4096];for(int i=0;i<4096;i++)b[i]=(unsigned char)(13+i*11);
    fd=open("/mnt/foreign.bin",O_RDWR);ck(fd>=0,"native file");
    ck(pwrite(fd,b,4096,0)==4096&&!fsync(fd),"normal stock ntfs3 file write");
    close(fd);printf("NATIVE_LEASE_FILE_FSYNC_ACK=1\n");}
 }
 printf("OWNERSHIP_CUT=77\n");for(;;)pause();
}

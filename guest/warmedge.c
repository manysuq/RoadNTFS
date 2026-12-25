/* SPDX-License-Identifier: GPL-2.0-only */
/* Ordinary path/inline read checks at word boundaries on a private volume. */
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
static void stop(int good){printf("WARMEDGE_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL %s errno=%d\n",label,errno);stop(0);}}
static unsigned char expected[8192],actual[8192];
static ino_t one(const char *path,size_t n){int fd=open(path,O_RDONLY);ck(fd>=0,path);struct stat s;ck(!fstat(fd,&s)&&S_ISREG(s.st_mode)&&s.st_size==(off_t)n,"exact stat size");memset(actual,0xa5,sizeof(actual));size_t done=0;while(done<n){ssize_t r=read(fd,actual+done,n-done);ck(r>0,"read actual data");done+=(size_t)r;}ck(!memcmp(actual,expected,n),"exact payload");ck(read(fd,actual+n,1)==0,"EOF exact");ck(actual[n]==0xa5,"buffer past EOF unchanged");close(fd);return s.st_ino;}
static void pair(const char *name,const char *alias,size_t n){char a[320],b[320];int al=snprintf(a,sizeof(a),"/mnt/%s",name),bl=snprintf(b,sizeof(b),"/mnt/%s",alias);ck(al>0&&al<(int)sizeof(a)&&bl>0&&bl<(int)sizeof(b),"component lengths");ino_t id=one(b,n);for(int repeat=0;repeat<3;repeat++){ck(one(a,n)==id&&one(b,n)==id,"warm exact and case-folded dentry same inode");}printf("PASS: name bytes=%zu alias bytes=%zu content=%zu\n",strlen(name),strlen(alias),n);}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");int fd=open("/rust_ntfs.ko",O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),"load Rust");close(fd);ck(!mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,NULL),"immutable read-only mount");
 for(unsigned n=0;n<16;n++){char name[80],alias[80];memset(name,'a',n);memset(alias,'A',n);name[n]='b';alias[n]='B';name[n+1]=alias[n+1]=0;size_t len=(size_t)snprintf((char*)expected,sizeof(expected),"ascii-%02u",n);pair(name,alias,len);
  snprintf(name+n,sizeof(name)-n,"Привет-%02u.txt",n);snprintf(alias+n,sizeof(alias)-n,"ПРИВЕТ-%02u.TXT",n);len=(size_t)snprintf((char*)expected,sizeof(expected),"mixed-%02u",n);pair(name,alias,len);
 }
 char longname[256],longalias[256];memset(longname,'l',251);memset(longalias,'L',251);memcpy(longname+251,".txt",5);memcpy(longalias+251,".TXT",5);memcpy(expected,"maximum",7);pair(longname,longalias,7);
 pair("empty.txt","EMPTY.TXT",0);expected[0]='Z';pair("one.txt","ONE.TXT",1);
 for(size_t i=0;i<4097;i++)expected[i]=(i*37+13)%251;
 pair("resident400.bin","RESIDENT400.BIN",400);pair("mapped4097.bin","MAPPED4097.BIN",4097);
#ifdef WARM_LONG_S
 memcpy(expected,"long-s",6);pair("SLongS","ſLongſ",6);
#endif
#ifdef WARM_CROSS_LEN
 memcpy(expected,"cross-len",9);pair("abcdefghɐ-end.txt","ABCDEFGHⱯ-END.TXT",9);
#endif
 ck(open("/mnt/aaaaaaaa\xff.txt",O_RDONLY)<0,"invalid UTF-8 rejected after complete ASCII words");ck(open("/mnt/aaaaaaaaX",O_RDONLY)<0&&errno==ENOENT,"negative ASCII lookup");
 ck(!umount("/mnt"),"clean unmount");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload");stop(1);
}

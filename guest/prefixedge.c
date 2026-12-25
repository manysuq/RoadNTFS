/* SPDX-License-Identifier: GPL-2.0-only */
/* Ordinary native-created prefix controls: Unicode cross-length, one name,
 * no common prefix and empty directory. Guest only. */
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
static void stop(int good){printf("PREFIXEDGE_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL %s errno=%d\n",label,errno);stop(0);}}
static const char lower[]="ɐɐɐɐɐɐɐɐ-";
static const char __attribute__((unused)) upper[]="ⱯⱯⱯⱯⱯⱯⱯⱯ-";
static void __attribute__((unused)) create(const char *p,const char *data){int fd=open(p,O_WRONLY|O_CREAT|O_EXCL,0644);ck(fd>=0,p);size_t n=strlen(data);ck(write(fd,data,n)==(ssize_t)n&&!close(fd),"write ordinary fixture");}
static ino_t __attribute__((unused)) check(const char *p,const char *data){int fd=open(p,O_RDONLY);ck(fd>=0,p);struct stat s;char b[80];size_t n=strlen(data);ck(!fstat(fd,&s)&&s.st_size==(off_t)n,"exact stat");ck(read(fd,b,sizeof(b))==(ssize_t)n&&!memcmp(b,data,n)&&read(fd,b,1)==0,"exact bytes and EOF");close(fd);return s.st_ino;}
static void __attribute__((unused)) absent(const char *p){ck(open(p,O_RDONLY)<0&&errno==ENOENT,"negative lookup with prefix");}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#ifdef PREFIXEDGE_PREP
 int fd=open("/ntfs3.ko",O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),"native module");close(fd);ck(!mount("/dev/vda","/mnt","ntfs3",0,"iocharset=utf8"),"native synthetic mount");
 ck(!mkdir("/mnt/shared",0755)&&!mkdir("/mnt/single",0755)&&!mkdir("/mnt/varied",0755)&&!mkdir("/mnt/empty",0755),"create directories");
 char path[160],data[16],prefix[41];memset(prefix,'p',40);prefix[40]=0;
 for(int i=0;i<3;i++){snprintf(path,sizeof(path),"/mnt/shared/%sitem-%d.txt",lower,i);snprintf(data,sizeof(data),"data%d",i);create(path,data);}
 snprintf(path,sizeof(path),"/mnt/single/%s-only.txt",prefix);create(path,"single");create("/mnt/varied/alpha.txt","a");create("/mnt/varied/zeta.txt","z");sync();
#else
 int fd=open("/rust_ntfs.ko",O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),"Rust module");close(fd);ck(!mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,NULL),"immutable read-only mount");
 char path[160],alias[160],data[16],prefix[41],uppercase[41];memset(prefix,'p',40);prefix[40]=0;memset(uppercase,'P',40);uppercase[40]=0;
 for(int i=0;i<3;i++){snprintf(path,sizeof(path),"/mnt/shared/%sitem-%d.txt",lower,i);snprintf(alias,sizeof(alias),"/mnt/SHARED/%sITEM-%d.TXT",upper,i);snprintf(data,sizeof(data),"data%d",i);ino_t id=check(alias,data);ck(check(path,data)==id&&check(alias,data)==id,"same folded Unicode prefix even if UTF8 length differs");}
 snprintf(path,sizeof(path),"/mnt/shared/%sitem-9.txt",upper);absent(path);absent("/mnt/shared/other.txt");
 snprintf(path,sizeof(path),"/mnt/single/%s-only.txt",prefix);snprintf(alias,sizeof(alias),"/mnt/SINGLE/%s-ONLY.TXT",uppercase);ck(check(path,"single")==check(alias,"single"),"single long prefix cap");absent("/mnt/single/p.txt");snprintf(path,sizeof(path),"/mnt/single/%s-missing.txt",prefix);absent(path);
 check("/mnt/varied/ALPHA.TXT","a");check("/mnt/varied/ZETA.TXT","z");absent("/mnt/varied/middle.txt");absent("/mnt/empty/no-file.txt");
 puts("PASS: Unicode common prefix, capped long prefix, diverse and empty names, missing before/within prefix");
#endif
 ck(!umount("/mnt"),"clean unmount");ck(!syscall(SYS_delete_module,
#ifdef PREFIXEDGE_PREP
 "ntfs3",
#else
 "rust_ntfs",
#endif
 0),"unload");stop(1);
}

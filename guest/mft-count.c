/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <stdio.h>
#include <unistd.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <linux/reboot.h>
#include <sys/syscall.h>
#include <sys/stat.h>
#include <sys/statfs.h>
#include <fcntl.h>
#include <errno.h>
#include <string.h>
#include <dirent.h>
static void stop(int ok){printf("MFT_COUNT_GUEST=%s\n",ok?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void check(int ok,const char*what){if(!ok){fprintf(stderr,"FAIL %s (%m)\n",what);stop(0);}}
static void module(const char*p){int fd=open(p,O_RDONLY);check(fd>=0&&!syscall(SYS_finit_module,fd,"",0),p);close(fd);}
static void marker(unsigned group,const char*fs,int print){char path[128],expected[64],actual[64];struct stat st;
 snprintf(path,sizeof(path),"/mnt/bulk-%03u/item-999.dat",group);int n=snprintf(expected,sizeof(expected),"Real NTFS MFT fixture group=%03u\n",group);
 check(!stat(path,&st)&&S_ISREG(st.st_mode)&&st.st_size==n,"marker stat");int fd=open(path,O_RDONLY);check(fd>=0&&read(fd,actual,sizeof(actual))==n&&!memcmp(expected,actual,n),"marker read");close(fd);
 if(print)printf("MFT_MARKER fs=%s group=%u ino=%llu size=%lld\n",fs,group,(unsigned long long)st.st_ino,(long long)st.st_size);
 if(group>=66)check(st.st_ino>65535,"high inode beyond previous bound");}
static void __attribute__((unused)) verify(const char*fs){
 check(!mount("/dev/vda","/mnt",fs,MS_RDONLY,NULL),"large MFT RO mount");struct statfs stats;check(!statfs("/mnt",&stats),"large MFT statfs");printf("MFT_STATFS fs=%s blocks=%llu free=%llu files=%llu ffree=%llu\n",fs,(unsigned long long)stats.f_blocks,(unsigned long long)stats.f_bfree,(unsigned long long)stats.f_files,(unsigned long long)stats.f_ffree);
 unsigned total=0;
 for(unsigned group=0;group<70;group++){char path[64];snprintf(path,sizeof(path),"/mnt/bulk-%03u",group);DIR*d=opendir(path);check(d!=NULL,"open bulk directory");unsigned char seen[1000]={0};unsigned count=0;struct dirent*e;
  errno=0;while((e=readdir(d))){if(!strcmp(e->d_name,".")||!strcmp(e->d_name,".."))continue;unsigned i=9999;int consumed=0;check(sscanf(e->d_name,"item-%3u.dat%n",&i,&consumed)==1&&consumed==(int)strlen(e->d_name)&&i<1000&&!seen[i],"unique native file name");seen[i]=1;count++;}
  check(!errno&&count==1000,"complete directory enumeration");closedir(d);total+=count;marker(group,fs,group==0||group==64||group==65||group==66||group==69);
 }
 printf("MFT_ENUM fs=%s count=%u markers=70\n",fs,total);check(total==70000,"all native entries");errno=0;check(access("/mnt/bulk-069/absent.dat",F_OK)<0&&errno==ENOENT,"negative high lookup");check(!umount("/mnt"),"unmount");
}
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);mkdir("/dev",0755);mkdir("/mnt",0755);check(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#ifdef MFT_COUNT_OLD
 errno=0;check(mount("/dev/vda","/mnt","rustntfs",MS_RDONLY,NULL)<0&&errno==EOPNOTSUPP,"previous 65536 initialized MFT slots cap");printf("MFT_COUNT_OLD_REFUSED\n");stop(1);
#elif defined(MFT_COUNT_RW)
 errno=0;check(mount("/dev/vda","/mnt","rustntfs",0,"experimental_overwrite")<0&&errno==EOPNOTSUPP,"large initialized MFT explicitly forbids RW");printf("MFT_COUNT_RW_REFUSED\n");stop(1);
#else
 verify("rustntfs");
 for(char c='b';c<='c';c++){char dev[]="/dev/vda";dev[7]=c;errno=0;check(mount(dev,"/mnt","rustntfs",MS_RDONLY,NULL)<0&&(errno==EIO||errno==EOPNOTSUPP),"corrupt MFT mapping/size mount refused");printf("MFT_COUNT_CORRUPT_REFUSED %s\n",dev);}
 check(!mount("/dev/vdd","/mnt","rustntfs",MS_RDONLY,NULL),"short MFT bitmap mount");struct statfs s;errno=0;check(statfs("/mnt",&s)<0&&errno==EIO,"short MFT bitmap statfs refused");marker(69,"rustntfs",0);check(!umount("/mnt"),"unmount");
 for(char c='e';c<='f';c++){char dev[]="/dev/vda";dev[7]=c;check(!mount(dev,"/mnt","rustntfs",MS_RDONLY,NULL),"corrupt high record mount");errno=0;check(open("/mnt/bulk-069/item-999.dat",O_RDONLY)<0&&(errno==EIO||errno==EOPNOTSUPP),"stale high MFT reference or USA refused");marker(68,"rustntfs",0);check(!umount("/mnt"),"unmount");printf("MFT_COUNT_CORRUPT_REFUSED %s\n",dev);}
 check(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");verify("ntfs3");stop(1);
#endif
}

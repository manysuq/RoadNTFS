/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <dirent.h>
#include <errno.h>
#include <fcntl.h>
#include <inttypes.h>
#include <linux/reboot.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>
#define ROOT "/mnt/sandbox/"
static void stop(int good){printf("MFTGROUP_BENCH=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static uint64_t now(void){struct timespec t;ck(!clock_gettime(CLOCK_MONOTONIC,&t),"clock");return (uint64_t)t.tv_sec*1000000000ull+t.tv_nsec;}
static void metric(const char *driver,const char *phase,unsigned n,uint64_t start){printf("BENCH %s %s %u %" PRIu64 "\n",driver,phase,n,now()-start);}
static void sync_dir(int d){ck(!syncfs(d),"syncfs directory fd");}
static void fsync_path(const char *p,int d){int fd=open(p,O_RDONLY);ck(fd>=0,"open renamed file");ck(!fsync(fd),"fsync renamed file");ck(!close(fd),"close renamed file");sync_dir(d);}
static void rename_pair(const char *a,const char *b,int d){ck(!rename(a,b),"rename forward");fsync_path(b,d);ck(!rename(b,a),"rename backward");fsync_path(a,d);}
static void verify(void){
 DIR *dir=opendir(ROOT);ck(dir!=NULL,"verify directory");unsigned seen[170]={0},count=0;struct dirent *e;
 while((e=readdir(dir))){if(!strcmp(e->d_name,".")||!strcmp(e->d_name,".."))continue;
 unsigned i;int end=0;char exp[32];ck(sscanf(e->d_name,"item-%u.txt%n",&i,&end)==1&&end&&e->d_name[end]==0&&i<170&&!(i>=2&&i<=11),"expected final numeric name");
 snprintf(exp,sizeof(exp),"item-%03u.txt",i);ck(!strcmp(exp,e->d_name)&&!seen[i]++,"unique exact name");count++;}
 closedir(dir);ck(count==160,"160 surviving names");
 for(unsigned i=0;i<170;i++){char p[64];struct stat st;snprintf(p,sizeof(p),ROOT "item-%03u.txt",i);if(i>=2&&i<=11){ck(access(p,F_OK)<0&&errno==ENOENT,"deleted absent");continue;}ck(!stat(p,&st)&&S_ISREG(st.st_mode)&&st.st_size==0,"survivor empty regular file");}
}
static void run_driver(int variant){
 int rust=variant!=2; const char *driver=variant==0?"grouped":variant==1?"baseline":"ntfs3"; const char *dev=variant==0?"/dev/vda":variant==1?"/dev/vdb":"/dev/vdc";
 module(variant==0?"/rust_ntfs.ko":variant==1?"/rust_ntfs_old.ko":"/ntfs3.ko");
 uint64_t mounted=now();
 ck(!mount(dev,"/mnt",rust?"rustntfs":"ntfs3",0,rust?"experimental_journal_init":"iocharset=utf8"),"benchmark rw mount");
 metric(driver,"mount_init",1,mounted);
 int d=open(ROOT,O_RDONLY|O_DIRECTORY);ck(d>=0,"open parent dir");
 uint64_t start=now();
 for(unsigned i=0;i<30;i++){char p[64];snprintf(p,sizeof(p),ROOT "temp-%02u",i);ck(!mkdir(p,0755),"mkdir");sync_dir(d);ck(!rmdir(p),"rmdir");sync_dir(d);}
 metric(driver,"mkdir_rmdir_syncfs",60,start);
 start=now();
 for(unsigned i=0;i<170;i++){char p[64];snprintf(p,sizeof(p),ROOT "item-%03u.txt",i);int fd=open(p,O_CREAT|O_EXCL|O_RDWR,0644);if(fd<0)fprintf(stderr,"create %u\n",i);ck(fd>=0,"create numeric");ck(!fsync(fd),"fsync created file");ck(!close(fd),"close created file");sync_dir(d);}
 metric(driver,"create_fsync_syncfs",170,start);
 start=now();
 for(unsigned i=0;i<30;i++)rename_pair(ROOT "item-001.txt",ROOT "item-001-alt.txt",d);
 metric(driver,"same_leaf_rename",60,start);
 start=now();
 for(unsigned i=0;i<30;i++)rename_pair(ROOT "item-001.txt",ROOT "item-169-alt.txt",d);
 metric(driver,"cross_leaf_rename",60,start);
 start=now();
 int fd=open(ROOT "item-001.txt",O_RDWR);ck(fd>=0,"open leaf file");
 for(unsigned i=0;i<30;i++){ck(pwrite(fd,"0123456789ABCDEF",16,8)==16,"grow leaf");ck(!fsync(fd),"fsync grow");sync_dir(d);ck(!ftruncate(fd,0),"truncate leaf");ck(!fsync(fd),"fsync truncate");sync_dir(d);}
 ck(!close(fd),"close leaf");metric(driver,"leaf_resize",60,start);
 start=now();
 for(unsigned i=2;i<=11;i++){char p[64];snprintf(p,sizeof(p),ROOT "item-%03u.txt",i);ck(!unlink(p),"unlink selected leaf file");sync_dir(d);}
 metric(driver,"unlink_syncfs",10,start);
 verify();ck(!close(d),"close parent");ck(!umount("/mnt"),"clean benchmark unmount");ck(!syscall(SYS_delete_module,rust?"rust_ntfs":"ntfs3",0),"unload benchmark module");
 // Independent stock read-only remount of BOTH resulting images. Outside
 // the timed phases, never native-mount a pending custom journal.
 module("/ntfs3.ko");ck(!mount(dev,"/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"native verify mount");verify();ck(!umount("/mnt"),"native verify unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"native unload");
 printf("VERIFY %s PASS\n",driver);
}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 umask(022);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#if BENCH_ROTATION==0
 run_driver(0);run_driver(1);run_driver(2);
#elif BENCH_ROTATION==1
 run_driver(1);run_driver(2);run_driver(0);
#else
 run_driver(2);run_driver(0);run_driver(1);
#endif
 stop(1);
}

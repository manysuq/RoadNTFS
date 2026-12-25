/* SPDX-License-Identifier: GPL-2.0-only */
#define _GNU_SOURCE
#include <dirent.h>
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
#define ROOT "/mnt/sandbox/"
#define OWN ROOT "item-017.txt"
#define NEW ROOT "item-017-extra.txt"
static const char grown[20]={'b','a','s','e',0,0,0,0,0,0,0,0,'N','E','W','D','A','T','A','!'};
static void stop(int good){printf("INDEX_ALLOCATED_SEPARATOR_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) journal(void){ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"journal mount");}
static void checkfd(int fd,const char *want,size_t n){char b[32];struct stat st;ck(!fstat(fd,&st)&&st.st_size==(off_t)n&&pread(fd,b,sizeof(b),0)==(ssize_t)n&&!memcmp(b,want,n),"exact separator inode data");}
static void verify(int moved,int grow){
 DIR *d=opendir(ROOT);ck(d!=NULL,"open indexed parent");unsigned seen[90]={0},count=0,own=0,new=0;struct dirent *e;
 while((e=readdir(d))){if(!strcmp(e->d_name,".")||!strcmp(e->d_name,".."))continue;
 if(!strcmp(e->d_name,"item-017.txt")){own++;continue;}
 if(!strcmp(e->d_name,"item-017-extra.txt")){new++;continue;}
 unsigned n;int end=0;char expect[32];if(sscanf(e->d_name,"item-%u.txt%n",&n,&end)!=1||!end||n>=90||n==17||e->d_name[end])stop(0);
 snprintf(expect,sizeof(expect),"item-%03u.txt",n);if(strcmp(expect,e->d_name)||seen[n]++)stop(0);count++;
 }
 closedir(d);ck(count==89&&own==(unsigned)!moved&&new==(unsigned)moved,"exact 90 file membership");
 for(unsigned i=0;i<90;i++)if(i!=17){char path[64];struct stat st;snprintf(path,sizeof(path),ROOT "item-%03u.txt",i);if(stat(path,&st)||st.st_size!=0||!S_ISREG(st.st_mode))stop(0);}
 int fd=open(moved?NEW:OWN,O_RDONLY);ck(fd>=0,"separator file open");checkfd(fd,grow?grown:"base",grow?20:4);close(fd);
 ck(access(moved?OWN:NEW,F_OK)<0&&errno==ENOENT,"other separator name absent");
}
static void __attribute__((unused)) native(int moved,int grow){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 remount");verify(moved,grow);ck(!umount("/mnt"),"stock unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"stock unload");}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 umask(022);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#if defined(IAS_BASE)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal_init"),"initialize journal");
 for(unsigned i=0;i<90;i++){char path[64];snprintf(path,sizeof(path),ROOT "item-%03u.txt",i);int fd=open(path,O_CREAT|O_EXCL|O_RDWR,0644);ck(fd>=0,"create indexed fixture");if(i==17)ck(write(fd,"base",4)==4,"resident data before median promotion");close(fd);}
 verify(0,0);ck(!umount("/mnt"),"clean separator baseline");stop(1);
#elif defined(IAS_SUCCESS)
 journal();verify(0,0);struct stat before,after;int fd=open(OWN,O_RDWR);ck(fd>=0&&!fstat(fd,&before),"open median inode");
 ck(pwrite(fd,"NEWDATA!",8,12)==8&&!fsync(fd),"actual separator grow and zero gap");checkfd(fd,grown,20);verify(0,1);
 ck(!ftruncate(fd,2),"separator shrink");checkfd(fd,"ba",2);
 ck(!ftruncate(fd,6),"separator zero extension");checkfd(fd,"ba\0\0\0\0",6);
 int trunc=open(OWN,O_WRONLY|O_TRUNC);ck(trunc>=0&&!close(trunc),"separator O_TRUNC");checkfd(fd,"",0);
 ck(pwrite(fd,"base",4,0)==4,"separator restore data");
 ck(!rename(OWN,NEW),"longer in-bound separator rename");ck(!stat(NEW,&after)&&after.st_ino==before.st_ino,"same separator inode");checkfd(fd,"base",4);verify(1,0);
 ck(rename(NEW,ROOT "item-000-new.txt")<0,"rename below left subtree refused");
 ck(rename(NEW,ROOT "item-099-new.txt")<0,"rename above right subtree refused");
 ck(rename(NEW,ROOT "item-016.txt")<0,"replacement refused");
 ck(unlink(NEW)<0&&errno==EBUSY,"open separator deletion refused");
 ck(!rename(NEW,OWN),"shorter in-bound separator rename");checkfd(fd,"base",4);
 ck(!rename(OWN,NEW),"final longer separator rename");close(fd);verify(1,0);
 ck(!umount("/mnt"),"clean separator edit");journal();verify(1,0);ck(!umount("/mnt"),"clean reopen");native(1,0);stop(1);
#elif defined(IAS_RESIZE_FAIL) || defined(IAS_RENAME_FAIL)
 journal();verify(0,0);
 #ifdef IAS_RESIZE_FAIL
 int fd=open(OWN,O_RDWR);ck(fd>=0,"open separator for injected resize");ck(pwrite(fd,"NEWDATA!",8,12)<0&&errno==EIO,"injected separator resize EIO");
 #else
 ck(rename(OWN,NEW)<0&&errno==EIO,"injected separator rename EIO");
 #endif
 ck(open(ROOT "item-000.txt",O_RDONLY)<0&&errno==EIO,"failed transaction latch");cut();
#elif defined(IAS_RECOVERY_REFUSE)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"forged separator target recovery refused");stop(1);
#elif defined(IAS_RECOVERY_FAIL)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"interrupted separator recovery refused");cut();
#elif defined(IAS_OLD) || defined(IAS_GROWN) || defined(IAS_RENAMED)
 int moved=0,grow=0;
 #ifdef IAS_GROWN
 grow=1;
 #elif defined(IAS_RENAMED)
 moved=1;
 #endif
 journal();verify(moved,grow);ck(!umount("/mnt"),"recovered clean");native(moved,grow);stop(1);
#elif defined(IAS_BOUNDARY_REFUSE)
 journal();verify(0,0);
 ck(rename(OWN,ROOT "item-000-new.txt")<0,"below predecessor refused");
 ck(rename(OWN,ROOT "item-099-new.txt")<0,"above successor refused");
 int hold=open(OWN,O_RDONLY);ck(hold>=0,"open separator");ck(unlink(OWN)<0&&errno==EBUSY,"open separator deletion refused");close(hold);verify(0,0);ck(!umount("/mnt"),"clean no-op");stop(1);
#elif defined(IAS_KEY_REFUSE)
 journal();verify(0,0);int fd=open(OWN,O_RDWR);ck(fd>=0,"open independently live file");
 ck(pwrite(fd,"NEWDATA!",8,12)<0,"duplicate separator FILE_NAME mismatch refuses resize");checkfd(fd,"base",4);close(fd);
 ck(rename(OWN,NEW)<0,"duplicate mismatch refuses rename");verify(0,0);ck(!umount("/mnt"),"clean no-op");stop(1);
#else
#error variant required
#endif
}

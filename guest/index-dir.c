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
#define ROOT "/mnt/wideindex/"
#define OWN ROOT "entry-015-dir"
#define NEW ROOT "entry-015-dir-renamed"
static void stop(int good){printf("INDEX_DIR_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL: %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("JOURNAL_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) journal(void){ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal"),"journal mount");}
static void __attribute__((unused)) verify(int state){
 DIR *d=opendir(ROOT);ck(d!=NULL,"open indexed parent");unsigned seen[80]={0},count=0,own=0,renamed=0;struct dirent *e;
 while((e=readdir(d))){if(!strcmp(e->d_name,".")||!strcmp(e->d_name,".."))continue;
 if(!strcmp(e->d_name,"entry-015-dir")){if(e->d_type!=DT_DIR)stop(0);own++;continue;}
 if(!strcmp(e->d_name,"entry-015-dir-renamed")){if(e->d_type!=DT_DIR)stop(0);renamed++;continue;}
 unsigned n;int end=0;char expect[32];if(sscanf(e->d_name,"entry-%u%n",&n,&end)!=1||n>=80||e->d_name[end])stop(0);
 snprintf(expect,sizeof(expect),"entry-%03u",n);if(strcmp(expect,e->d_name)||seen[n]++)stop(0);count++;
 }
 closedir(d);ck(count==80&&own==(unsigned)(state==1)&&renamed==(unsigned)(state==2),"exact 80 original files plus expected directory");
 for(unsigned i=0;i<80;i++){char path[64];struct stat st;snprintf(path,sizeof(path),ROOT "entry-%03u",i);if(stat(path,&st)||st.st_size!=0||!S_ISREG(st.st_mode))stop(0);}
 if(state){const char *name=state==1?OWN:NEW;struct stat st;ck(!stat(name,&st)&&S_ISDIR(st.st_mode),"directory stat type");d=opendir(name);ck(d!=NULL,"open empty directory");unsigned n=0;while((e=readdir(d)))if(strcmp(e->d_name,".")&&strcmp(e->d_name,".."))n++;closedir(d);ck(n==0,"empty directory contents");}
 ck(access(state==1?NEW:OWN,F_OK)<0&&errno==ENOENT,"other directory name absent");
}
static void __attribute__((unused)) native(int state){ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock ntfs3 remount");verify(state);ck(!umount("/mnt"),"stock unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"stock unload");}
int main(void){
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);if(getpid()!=1)return 125;
 umask(022);mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");module("/rust_ntfs.ko");
#if defined(ID_GROW)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal_init"),"initialize journal");
 struct stat before,st;ck(!stat("/mnt/sandbox",&before),"empty sandbox");
 for(unsigned i=0;i<39;i++){char path[64];snprintf(path,sizeof(path),"/mnt/sandbox/item-%02u.txt",i);ck(!mkdir(path,0755),"mkdir across resident promotion and allocated leaf split");}
 ck(!stat("/mnt/sandbox",&st)&&st.st_nlink==before.st_nlink+39,"parent link count all directories");
 ck(!rmdir("/mnt/sandbox/item-00.txt"),"remove empty directory after split");
 ck(!stat("/mnt/sandbox",&st)&&st.st_nlink==before.st_nlink+38,"parent link count after rmdir");
 ck(!umount("/mnt"),"clean grown directory tree");ck(!syscall(SYS_delete_module,"rust_ntfs",0),"unload Rust");module("/ntfs3.ko");
 ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"stock remount of directory promotion/split");
 for(unsigned i=1;i<39;i++){char path[64];snprintf(path,sizeof(path),"/mnt/sandbox/item-%02u.txt",i);if(stat(path,&st)||!S_ISDIR(st.st_mode))stop(0);DIR *d=opendir(path);if(!d)stop(0);struct dirent *e;while((e=readdir(d)))if(strcmp(e->d_name,".")&&strcmp(e->d_name,".."))stop(0);closedir(d);}
 ck(access("/mnt/sandbox/item-00.txt",F_OK)<0&&errno==ENOENT,"removed directory absent");
 ck(!umount("/mnt"),"stock unmount");ck(!syscall(SYS_delete_module,"ntfs3",0),"stock unload");stop(1);
#elif defined(ID_BASE)
 ck(!mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal_init"),"initialize journal");verify(0);ck(!umount("/mnt"),"clean baseline");stop(1);
#elif defined(ID_MKDIR_ONLY)
 journal();verify(0);ck(!mkdir(OWN,0755),"mkdir in allocated parent leaf");verify(1);ck(!umount("/mnt"),"clean mkdir");native(1);stop(1);
#elif defined(ID_SUCCESS)
 journal();verify(0);struct stat pst,st,before;
 ck(!stat(ROOT,&pst),"parent nlink baseline");
 ck(!mkdir(OWN,0755),"actual allocated-parent mkdir");
 ck(!stat(ROOT,&st)&&st.st_nlink==pst.st_nlink+1,"parent nlink increment");
 ck(!stat(OWN,&before)&&S_ISDIR(before.st_mode),"directory identity");
 int fd=open(OWN "/child",O_CREAT|O_EXCL|O_RDWR,0644);ck(fd>=0&&write(fd,"DATA",4)==4&&!close(fd),"child file in new directory");
 ck(rmdir(OWN)<0&&errno==ENOTEMPTY,"nonempty rmdir refused");
 ck(!rename(OWN,NEW),"same-parent same-leaf rename nonempty resident directory");
 ck(!stat(NEW,&st)&&st.st_ino==before.st_ino,"renamed directory same inode");
 fd=open(NEW "/child",O_RDONLY);char data[4];ck(fd>=0&&read(fd,data,4)==4&&!memcmp(data,"DATA",4)&&!close(fd),"nested child preserved");
 ck(!unlink(NEW "/child"),"remove nested child");
 verify(2);DIR *d=opendir(NEW);ck(d!=NULL,"open directory handle");ck(rmdir(NEW)<0&&errno==EBUSY,"open directory rmdir refused");closedir(d);
 ck(!rename(NEW,OWN),"shorter directory rename");verify(1);
 ck(!rmdir(OWN),"empty indexed rmdir");verify(0);
 ck(!stat(ROOT,&st)&&st.st_nlink==pst.st_nlink,"parent nlink restored");
 ck(!mkdir(OWN,0755),"mkdir after removal");ck(!stat(OWN,&st)&&st.st_ino!=before.st_ino,"retired directory inode not reused");
 verify(1);ck(!umount("/mnt"),"clean directory edits");journal();verify(1);ck(!umount("/mnt"),"clean reopen");native(1);stop(1);
#elif defined(ID_MKDIR_FAIL) || defined(ID_RENAME_FAIL) || defined(ID_RMDIR_FAIL)
 journal();
 #if defined(ID_MKDIR_FAIL)
 verify(0);ck(mkdir(OWN,0755)<0&&errno==EIO,"injected indexed mkdir EIO");
 #elif defined(ID_RENAME_FAIL)
 verify(1);ck(rename(OWN,NEW)<0&&errno==EIO,"injected indexed directory rename EIO");
 #else
 verify(1);ck(rmdir(OWN)<0&&errno==EIO,"injected indexed rmdir EIO");
 #endif
 ck(open(ROOT "entry-000",O_RDONLY)<0&&errno==EIO,"failed transaction latch");cut();
#elif defined(ID_NONEMPTY_PREP)
 journal();verify(1);int fd=open(OWN "/child",O_CREAT|O_EXCL|O_RDWR,0644);ck(fd>=0&&!close(fd),"nonempty child fixture");ck(!umount("/mnt"),"clean nonempty fixture");stop(1);
#elif defined(ID_NONEMPTY_REFUSE)
 journal();ck(!access(OWN "/child",F_OK),"existing child");ck(rmdir(OWN)<0&&errno==ENOTEMPTY,"nonempty indexed directory rejected");ck(!access(OWN "/child",F_OK),"child unchanged");ck(!umount("/mnt"),"clean no-op");stop(1);
#elif defined(ID_RECOVERY_REFUSE)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"forged kind/type recovery refused");stop(1);
#elif defined(ID_RECOVERY_FAIL)
 ck(mount("/dev/vda","/mnt","rustntfs",0,"experimental_journal")<0,"interrupted directory recovery refused");cut();
#elif defined(ID_EMPTY) || defined(ID_PRESENT) || defined(ID_RENAMED)
 int state=0;
 #ifdef ID_PRESENT
 state=1;
 #elif defined(ID_RENAMED)
 state=2;
 #endif
 journal();verify(state);ck(!umount("/mnt"),"recovered clean");native(state);stop(1);
#else
#error variant required
#endif
}

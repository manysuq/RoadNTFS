/* SPDX-License-Identifier: GPL-2.0-only */
/* Stage data, then mutate namespace/resident metadata without explicit sync.
 * Cut immediately; independent raw oracle must show both operations durable. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <linux/reboot.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>
#define BLK 4096
#define BENCH "/mnt/bench.bin"
#define DIR "/mnt/sandbox/"
static void stop(int good){printf("DEFERMETA_GUEST=%s\n",good?"PASS":"FAIL");fflush(stdout);sync();reboot(LINUX_REBOOT_CMD_POWER_OFF);for(;;)pause();}
static void ck(int x,const char *label){if(!x){fprintf(stderr,"FAIL %s errno=%d\n",label,errno);stop(0);}printf("PASS: %s\n",label);}
static void module(const char *path){int fd=open(path,O_RDONLY);ck(fd>=0&&!syscall(SYS_finit_module,fd,"",0),path);close(fd);}
static void __attribute__((unused)) cut(void){puts("DEFERMETA_POWER_CUT_READY");fflush(stdout);for(;;)pause();}
static void __attribute__((unused)) mountj(const char *opt){ck(!mount("/dev/vda","/mnt","rustntfs",0,opt),"journal mount");}
static void __attribute__((unused)) make_file(const char *pa,const char *v){
 int fd=open(pa,O_CREAT|O_EXCL|O_RDWR,0644);ck(fd>=0,"setup create");
 ck(write(fd,v,strlen(v))==(ssize_t)strlen(v),"setup write");close(fd);
}
static void __attribute__((unused)) pat(unsigned char *dst,int phase,size_t off,size_t size){
 for(size_t j=0;j<size;j++)dst[off+j]=(j*19+phase*37+73)%251;
}
static void __attribute__((unused)) stage(int fd){
 unsigned char b[8192];
 pat(b,0,0,8192);ck(pwrite(fd,b,8192,17)==8192,"buffered write1");
 pat(b,1,0,5000);ck(pwrite(fd,b,5000,BLK+123)==5000,"buffered write2");
 pat(b,2,0,BLK);ck(pwrite(fd,b,BLK,3*BLK)==BLK,"buffered write3");
}
static void __attribute__((unused)) verify_data(void){
 unsigned char actual[4*BLK],expected[4*BLK];
 for(size_t j=0;j<sizeof(expected);j++)expected[j]=(j*37)%251;
 pat(expected,0,17,8192);pat(expected,1,BLK+123,5000);pat(expected,2,3*BLK,BLK);
 int fd=open(BENCH,O_RDONLY);ck(fd>=0,"native bench");
 ck(pread(fd,actual,sizeof(actual),0)==sizeof(actual)&&!memcmp(actual,expected,sizeof(actual)),"native staged bytes");close(fd);
}
static void __attribute__((unused)) verify_file(const char *p,const void *v,size_t n){
 unsigned char b[128];struct stat st;int fd=open(p,O_RDONLY);ck(fd>=0,"native file");
 ck(!fstat(fd,&st)&&st.st_size==(off_t)n,"native size");
 ck(read(fd,b,sizeof(b))==(ssize_t)n&&!memcmp(b,v,n),"native resident payload");close(fd);
}
static void __attribute__((unused)) absent(const char *p){struct stat st;ck(stat(p,&st)<0&&errno==ENOENT,"name absent");}
static void __attribute__((unused)) directory(const char *p){struct stat st;ck(!stat(p,&st)&&S_ISDIR(st.st_mode),"native directory");}
#ifdef DEFERMETA_STRESS
#define STRESS_BLOCKS 128
static pthread_barrier_t race;
static void stress_block(unsigned char *b,int block,int changed){
 for(int j=0;j<BLK;j++){
  size_t off=(size_t)block*BLK+j;
  b[j]=changed?(block*13+j*7+19)%251:((off/65536)*11+(off%65536)*37)%251;
 }
}
static void *writer(void *arg){
 (void)arg;unsigned char b[BLK];int fd=open(BENCH,O_RDWR);ck(fd>=0,"race writer open");
 pthread_barrier_wait(&race);
 for(int i=0;i<STRESS_BLOCKS;i++){stress_block(b,i,1);ck(pwrite(fd,b,BLK,(off_t)i*BLK)==BLK,"race buffered write");}
 ck(!fsync(fd),"race writer fsync");close(fd);return NULL;
}
static void *reader(void *arg){
 (void)arg;unsigned char b[BLK],old[BLK],new[BLK];int fd=open(BENCH,O_RDONLY);ck(fd>=0,"race reader open");
 pthread_barrier_wait(&race);
 for(int k=0;k<64;k++){int i=(k*37)%STRESS_BLOCKS;stress_block(old,i,0);stress_block(new,i,1);
   ck(pread(fd,b,BLK,(off_t)i*BLK)==BLK&&(!memcmp(b,old,BLK)||!memcmp(b,new,BLK)),"race whole-block read visibility");}
 close(fd);return NULL;
}
static void *mutator(void *arg){
 (void)arg;int fd=open(DIR "resize.txt",O_RDWR);ck(fd>=0,"race metadata open");
 pthread_barrier_wait(&race);
 for(int i=0;i<12;i++){
  ck(!ftruncate(fd,16),"race resize grow");ck(pwrite(fd,"DONE",4,0)==4,"race resident overwrite");
  ck(!ftruncate(fd,4),"race resize shrink");
  int tmp=open(DIR "temp.txt",O_CREAT|O_EXCL|O_RDWR,0644);ck(tmp>=0,"race create");close(tmp);
  ck(!rename(DIR "temp.txt",DIR "other.txt"),"race rename");
  ck(!unlink(DIR "other.txt"),"race unlink");
 }
 close(fd);return NULL;
}
static void check_stress(void){
 int fd=open(BENCH,O_RDONLY);ck(fd>=0,"stress reopen");unsigned char b[BLK],want[BLK];
 for(int i=0;i<STRESS_BLOCKS;i++){stress_block(want,i,1);ck(pread(fd,b,BLK,(off_t)i*BLK)==BLK&&!memcmp(b,want,BLK),"stress final data");}
 close(fd);verify_file(DIR "resize.txt","DONE",4);absent(DIR "temp.txt");absent(DIR "other.txt");
}
#endif
int main(void){
 if(getpid()!=1)return 125;
 setvbuf(stdout,NULL,_IONBF,0);setvbuf(stderr,NULL,_IONBF,0);
 mkdir("/dev",0755);mkdir("/mnt",0755);ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"devtmpfs");
#if defined(DEFERMETA_VERIFY_CREATE)||defined(DEFERMETA_VERIFY_RESIDENT)||defined(DEFERMETA_VERIFY_EXTEND)||defined(DEFERMETA_VERIFY_TRUNCATE)||defined(DEFERMETA_VERIFY_RENAME)||defined(DEFERMETA_VERIFY_UNLINK)||defined(DEFERMETA_VERIFY_MKDIR)||defined(DEFERMETA_VERIFY_RMDIR)
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"native read-only");
 verify_data();
 #if defined(DEFERMETA_VERIFY_CREATE)
 verify_file(DIR "gamma.txt","",0);
 #elif defined(DEFERMETA_VERIFY_RESIDENT)
 verify_file(DIR "resize.txt","TEST",4);
 #elif defined(DEFERMETA_VERIFY_EXTEND)
 {const char expected[20]={'b','a','s','e',0,0,0,0,0,0,0,0,'N','E','W','D','A','T','A','!'};verify_file(DIR "resize.txt",expected,20);}
 #elif defined(DEFERMETA_VERIFY_TRUNCATE)
 verify_file(DIR "resize.txt","ba",2);
 #elif defined(DEFERMETA_VERIFY_RENAME)
 absent(DIR "victim.txt");verify_file(DIR "long-renamed-victim.txt","keepme",6);
 #elif defined(DEFERMETA_VERIFY_UNLINK)
 absent(DIR "victim.txt");
 #elif defined(DEFERMETA_VERIFY_MKDIR)
 directory(DIR "new-dir");
 #elif defined(DEFERMETA_VERIFY_RMDIR)
 absent(DIR "victim-dir");
 #endif
 ck(!umount("/mnt"),"native unmount");
#else
 module("/rust_ntfs.ko");
 #ifdef DEFERMETA_STRESS
 mountj("experimental_journal,experimental_deferred_data");
 pthread_t a,b,c;ck(!pthread_barrier_init(&race,NULL,3),"race barrier");
 ck(!pthread_create(&a,NULL,writer,NULL)&&!pthread_create(&b,NULL,reader,NULL)&&!pthread_create(&c,NULL,mutator,NULL),"race threads");
 ck(!pthread_join(a,NULL)&&!pthread_join(b,NULL)&&!pthread_join(c,NULL),"race join");
 pthread_barrier_destroy(&race);
 int syncfd=open(BENCH,O_RDONLY);ck(syncfd>=0&&!syncfs(syncfd),"race syncfs");close(syncfd);
 check_stress();ck(!umount("/mnt"),"race unmount");
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"race unload Rust");
 module("/ntfs3.ko");ck(!mount("/dev/vda","/mnt","ntfs3",MS_RDONLY,"iocharset=utf8"),"race native reopen");
 check_stress();ck(!umount("/mnt"),"race native unmount");
 ck(!syscall(SYS_delete_module,"ntfs3",0),"race native unload");stop(1);
 #endif
 #if defined(DEFERMETA_SETUP_EMPTY)||defined(DEFERMETA_SETUP_RESIZE)||defined(DEFERMETA_SETUP_VICTIM)||defined(DEFERMETA_SETUP_DIR)
 mountj("experimental_journal_init");
  #if defined(DEFERMETA_SETUP_RESIZE)
 make_file(DIR "resize.txt","base");
  #elif defined(DEFERMETA_SETUP_VICTIM)
 make_file(DIR "victim.txt","keepme");
  #elif defined(DEFERMETA_SETUP_DIR)
 ck(!mkdir(DIR "victim-dir",0755),"setup directory");
  #endif
 ck(!umount("/mnt"),"setup clean unmount");
 ck(!syscall(SYS_delete_module,"rust_ntfs",0),"setup unload");
 #elif !defined(DEFERMETA_STRESS)
 mountj("experimental_journal,experimental_deferred_data");
 int fd=open(BENCH,O_RDWR);ck(fd>=0,"open buffered bench");stage(fd);
  #if defined(DEFERMETA_CREATE)
 int child=open(DIR "gamma.txt",O_CREAT|O_EXCL|O_RDWR,0644);ck(child>=0,"create after staging");close(child);
  #elif defined(DEFERMETA_RESIDENT)
 int child=open(DIR "resize.txt",O_RDWR);ck(child>=0&&pwrite(child,"TEST",4,0)==4,"resident overwrite after staging");close(child);
  #elif defined(DEFERMETA_EXTEND)
 int child=open(DIR "resize.txt",O_RDWR);ck(child>=0&&pwrite(child,"NEWDATA!",8,12)==8,"resident extend after staging");close(child);
  #elif defined(DEFERMETA_TRUNCATE)
 int child=open(DIR "resize.txt",O_RDWR);ck(child>=0&&!ftruncate(child,2),"resident truncate after staging");close(child);
  #elif defined(DEFERMETA_RENAME)
 ck(!rename(DIR "victim.txt",DIR "long-renamed-victim.txt"),"rename after staging");
  #elif defined(DEFERMETA_UNLINK)
 ck(!unlink(DIR "victim.txt"),"unlink after staging");
  #elif defined(DEFERMETA_MKDIR)
 ck(!mkdir(DIR "new-dir",0755),"mkdir after staging");
  #elif defined(DEFERMETA_RMDIR)
 ck(!rmdir(DIR "victim-dir"),"rmdir after staging");
  #else
 #error deferred metadata mode required
  #endif
 cut();
 #endif
#endif
 stop(1);
}

/* SPDX-License-Identifier: GPL-2.0-only
 * Isolated PID1 actual VFS read/write, no external paths. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <stdint.h>
#include <stdlib.h>
#include <stdatomic.h>
#include <pthread.h>
#include <dirent.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <sys/mman.h>
#include <unistd.h>
#define N (16U<<20)
static unsigned char expected[3][N];
static atomic_int running,reads;
static void stop(int ok) {
  printf("SWAP_GUEST=%s\n",ok?"PASS":"FAIL");
  fflush(NULL);reboot(RB_POWER_OFF);for (;;) pause();
}
static void check(int ok,const char *label) {
  if(!ok){printf("failure: %s (%d %s)\n",label,errno,strerror(errno));stop(0);}
}
static void exact_fd(int fd,void *buf,size_t n) {
  check(pread(fd,buf,n,0)==(ssize_t)n,"one syscall whole logical file");
  unsigned char x;check(pread(fd,&x,1,n)==0,"exact EOF");
}
/* Linux block-device accounting is in 512-byte sectors regardless of
 * virtual physical block size. This is I/O accounting, not throughput. */
static unsigned long long written_sectors(void) {
  FILE *f=fopen("/proc/diskstats","r");check(f!=NULL,"guest diskstats open");
  char line[512],name[32];unsigned ma,mi;unsigned long long r,rm,rs,rt,w,wm,ws,wt;
  while(fgets(line,sizeof(line),f))
    if(sscanf(line,"%u %u %31s %llu %llu %llu %llu %llu %llu %llu %llu",&ma,&mi,name,&r,&rm,&rs,&rt,&w,&wm,&ws,&wt)==11&&!strcmp(name,"vda")){
      fclose(f);return ws;
    }
  fclose(f);check(0,"guest vda diskstats");return 0;
}
static unsigned char *readerbuf;
static void *reader(void *unused) {
  (void)unused;
  int fd=open("/mnt/stream.bin",O_RDONLY);check(fd>=0,"reader FD");
  do {
    exact_fd(fd,readerbuf,N);
    check(!memcmp(readerbuf,expected[0],N)||!memcmp(readerbuf,expected[1],N)||!memcmp(readerbuf,expected[2],N),"mixed/stale-generation concurrent read");
    atomic_fetch_add(&reads,1);
  } while(atomic_load(&running));
  close(fd);return NULL;
}
static void same(int fd,int expected_index,unsigned char *buf) {
  exact_fd(fd,buf,N);check(!memcmp(buf,expected[expected_index],N),"retained reader generation");
}
static void hidden(void) {
  check(open("/mnt/lab-reserved.bin",O_RDONLY)<0&&errno==ENOENT,"hidden scratch lookup");
  check(open("/mnt/lab-control.bin",O_RDONLY)<0&&errno==ENOENT,"hidden control lookup");
  DIR *d=opendir("/mnt");struct dirent *en;check(d!=NULL,"open root");
  while((en=readdir(d)))check(strcmp(en->d_name,"lab-reserved.bin")&&strcmp(en->d_name,"lab-control.bin"),"hidden getdents");
  closedir(d);
}
int main(void) {
  if(getpid()!=1)return 125;
  setbuf(stdout,NULL);
  char conf[32]={};int fd=open("/mode",O_RDONLY);check(fd>=0,"mode");
  int mode=0,cut=0,first=0;check(read(fd,conf,sizeof(conf)-1)>0&&sscanf(conf,"%d %d %d",&mode,&cut,&first)==3,"mode args");close(fd);
  check(mount("devtmpfs","/dev","devtmpfs",0,NULL)==0||errno==EBUSY,"devtmpfs");
  check(!mount("proc","/proc","proc",0,NULL),"guest proc mount");
  fd=open("/rust_ntfs.ko",O_RDONLY);check(fd>=0,"module FD");
  char arg[40];snprintf(arg,sizeof(arg),"ownership_cut=%d",cut);
  check(syscall(SYS_finit_module,fd,arg,0)==0,"load fixture kernel module");close(fd);
  if(mode==2) {
    check(mount("/dev/vda","/mnt","rustntfs",MS_NOSUID|MS_NODEV,"experimental_overwrite")<0,"damaged selected evidence mounted");
    printf("SWAP_GUEST_REFUSAL=PASS\n");stop(1);
  }
  check(!mount("/dev/vda","/mnt","rustntfs",MS_NOSUID|MS_NODEV,"experimental_overwrite"),"RoadNTFS lab mount");
  hidden();
  if(mode==4) {
    /* Real block-device pagecache prepopulation within this disposable
     * guest, serial and CLOSED before any writable FD/epoch starts. */
    unsigned char *warm=malloc(1U<<20);int vr=open("/dev/vda",O_RDONLY);
    check(warm&&vr>=0,"warm checked scratch volume");
    for(int w=0;w<128;w++)check(pread(vr,warm,1U<<20,(off_t)w<<20)==1<<20,"warm all physical folios");
    check(!close(vr),"close prewarm FD");free(warm);
  }
  for(int j=0;j<3;j++){char p[32];snprintf(p,sizeof(p),"/expected-%d",j);fd=open(p,O_RDONLY);check(fd>=0,"oracle open");exact_fd(fd,expected[j],N);close(fd);}
  int r=open("/mnt/stream.bin",O_RDONLY),w=open("/mnt/stream.bin",O_RDWR);
  unsigned char *buf=malloc(N);check(r>=0&&w>=0&&buf,"retained file FDs");
  same(r,first,buf);
  if(mode==3) {
    errno=0;ssize_t amt=pwrite(w,expected[1],N,0);int err=errno;
    check(amt==-1&&err==EIO,"injected real DATA request error reported by pwrite");
    printf("SWAP_DATA_EIO amount=%zd errno=%d no-ACK\n",amt,err);
    /* Power off without explicit remount or additional user write. */
    stop(1);
  }
  if(mode==1){close(r);close(w);free(buf);check(!umount("/mnt"),"recovery clean umount");stop(1);}
  check(mmap(NULL,4096,PROT_READ,MAP_PRIVATE,r,0)==MAP_FAILED,"mmap forbidden");
  int pfd[2];check(!pipe(pfd),"pipe");check(splice(r,NULL,pfd[1],NULL,4096,0)<0,"splice forbidden");close(pfd[0]);close(pfd[1]);
  check(open("/mnt/new-file",O_CREAT|O_WRONLY,0600)<0,"namespace writes forbidden");
  check(pwrite(w,expected[1],4096,0)<0,"only whole aligned synthetic overwrite");
  readerbuf=malloc(N);check(readerbuf!=NULL,"reader buffer");pthread_t t;atomic_store(&running,1);
  check(!pthread_create(&t,NULL,reader,NULL),"concurrent reader");
  while(!atomic_load(&reads))usleep(1000);
  for(int i=1;i<3;i++) {
    hidden();
    unsigned long long before=written_sectors();
    check(pwrite(w,expected[i],N,0)==N,"actual VFS pwrite complete");
    check(!fsync(w),"actual VFS fsync");
    unsigned long long after=written_sectors();
    check(after>=before,"diskstats monotonic");
    printf("OWNERSHIP_SECTORS epoch=%d sectors=%llu\n",i,after-before);
    same(r,i,buf); /* same inode, previously warm folios */
    check(!posix_fadvise(r,0,0,POSIX_FADV_DONTNEED),"evict clean file folios");
    same(r,i,buf); /* reload from newly published parser mapping */
    printf("SWAP_GUEST_ACK=%d\n",i);
    if(cut==6){printf("OWNERSHIP_CUT=6\n");for(;;)pause();}
  }
  atomic_store(&running,0);check(!pthread_join(t,NULL),"reader join");
  hidden();close(r);close(w);free(buf);free(readerbuf);
  printf("SWAP_GUEST_CONCURRENT_READS=%d\n",atomic_load(&reads));
  check(!umount("/mnt"),"clean umount");stop(1);
}

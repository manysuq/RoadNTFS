/* SPDX-License-Identifier: GPL-2.0-only */
#include <pthread.h>
#include <sys/stat.h>
static pthread_barrier_t launch;
struct call{int fd,ok;};
static void *syncer(void *z){struct call *c=z;int n=pthread_barrier_wait(&launch);c->ok=(!n||n==PTHREAD_BARRIER_SERIAL_THREAD)&&!fsync(c->fd);return NULL;}
static uint64_t ticks(struct timespec t){return ((uint64_t)t.tv_sec+11644473600ULL)*10000000ULL+t.tv_nsec/100;}
int main(void){
 if(getpid()!=1)return 125;setbuf(stdout,NULL);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/kernel/printk","7\n");ctl("/proc/sys/vm/dirty_bytes","134217728\n");ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 uint64_t start=ns();struct io before=used();
 unsigned prep=access("/prepare",F_OK)==0,more=access("/more",F_OK)==0;
 module("/rust_ntfs.ko","cohort_ms=20 wal_pipeline=1");ck(!mount("/dev/vda","/mnt","rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,prep?"experimental_redo_async_init,GEN_FLAGS":"experimental_redo_async,GEN_FLAGS,experimental_redo_buffered_full_page"),"mount");
 if(prep){ck(!umount("/mnt"),"prepared");stop(1);}
 const unsigned route[][2]={{0,1},{2,3},{4,5},{0,4},{1,3},{2,5},{1,4},{2,3}};
 int fd[6];char path[80];uint64_t stamp[6]={};for(unsigned k=0;k<6;k++){snprintf(path,sizeof(path),"/mnt/lane%u.bin",k);fd[k]=open(path,O_RDWR);ck(fd[k]>=0,"open native");}
 ck(!pthread_barrier_init(&launch,NULL,2),"barrier");
 for(unsigned e=0;e<8;e++){
    struct call c[2];pthread_t th[2];unsigned char b[16384],y[16384];unsigned round=e+(more?8:0);
    for(unsigned i=0;i<2;i++){
       unsigned k=route[e][i];c[i].fd=fd[k];c[i].ok=0;off_t off=(4+(round%4)*2+k)*4096;
       struct timespec w={.tv_sec=1900000000-600*(time_t)round-17*(time_t)k,.tv_nsec=0};ck(!clock_settime(CLOCK_REALTIME,&w),"clock");
       for(unsigned j=0;j<sizeof(b);j++)b[j]=(unsigned char)(k*71+round*33+j*7);
       ck(pwrite(fd[k],b,sizeof(b),off)==sizeof(b),"pwrite");struct stat st;ck(!fstat(fd[k],&st),"fstat");stamp[k]=ticks(st.st_mtim);
       ck(stamp[k]==ticks(st.st_ctim)&&stamp[k]>=ticks(w)&&stamp[k]<ticks(w)+30000000ULL,"actual live");
    }
    for(unsigned i=0;i<2;i++)ck(!pthread_create(&th[i],NULL,syncer,c+i),"thread");
    for(unsigned i=0;i<2;i++)ck(!pthread_join(th[i],NULL)&&c[i].ok,"independent fsync");
    for(unsigned i=0;i<2;i++){unsigned k=route[e][i];off_t off=(4+(round%4)*2+k)*4096;
      ck(!posix_fadvise(fd[k],off,sizeof(y),POSIX_FADV_DONTNEED)&&pread(fd[k],y,sizeof(y),off)==sizeof(y),"readback");
      for(unsigned j=0;j<sizeof(y);j++)ck(y[j]==(unsigned char)(k*71+round*33+j*7),"CONTENT");
      printf("ROTATE_ACK round=%u k=%u ticks=%llu\n",round,k,(unsigned long long)stamp[k]);}
 }
 for(unsigned i=0;i<6;i++)ck(!close(fd[i]),"close");ck(!umount("/mnt"),"drain");struct io end=used();printf("ROTATE_IO elapsed=%llu wr=%llu flush=%llu\n",(unsigned long long)(ns()-start),end.wr-before.wr,end.fl-before.fl);stop(1);return 0;
}

/* SPDX-License-Identifier: GPL-2.0-only
 * One loaded module, aligned and non-aligned ordinary native EOFs. */
#include <sys/stat.h>
struct job {unsigned off,n;};
static const size_t visible[2]={LENGTHS};
static const struct job groups[2][6][2]=JOBS;
static void mount_pair(unsigned o){
 ck(!mount(o?"/dev/vdb":"/dev/vda",o?"/b":"/a","rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,"experimental_overwrite"),"mount local");
}
static unsigned char pattern(unsigned rank,unsigned j){return (unsigned char)(rank*57+(j/B)*29+(j%B)*5);}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");
 ck(!mount("proc","/proc","proc",0,NULL),"proc");
 ctl("/proc/sys/vm/dirty_bytes","134217728\n");
 ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
 unsigned char *expect[2]={malloc(visible[0]),malloc(visible[1])};
 unsigned char *actual=malloc((visible[0]>visible[1]?visible[0]:visible[1])+1);
 int fd[2],rank[2]={0,0};struct timespec final[2]={{0},{0}};
 ck(expect[0]&&expect[1]&&actual,"allocation");
 for(unsigned o=0;o<2;o++){
  int f=open(o?"/expected-1":"/expected-0",O_RDONLY);
  ck(f>=0&&read(f,expect[o],visible[o])==(ssize_t)visible[o]&&!close(f),"seed");
 }
 module("/rust_ntfs.ko","typed_delay_ms=60000 s_window_pages=2048 extent_submit=1 borrow_folios=1");
 for(unsigned m=0;m<4;m++){
  unsigned first=m&1;mount_pair(first);mount_pair(first^1);
  for(unsigned o=0;o<2;o++){
   struct stat st;fd[o]=open(o?"/b/stream.bin":"/a/stream.bin",O_RDWR);
   ck(fd[o]>=0&&!fstat(fd[o],&st)&&st.st_size==(off_t)visible[o],"exact EOF");
   ck(pread(fd[o],actual,visible[o]+1,0)==(ssize_t)visible[o]&&!memcmp(actual,expect[o],visible[o]),"independent data");
   ck(pread(fd[o],actual,1,visible[o])==0,"EOF");
   ck(access(o?"/b/lab-reserved.bin":"/a/lab-reserved.bin",F_OK)<0&&errno==ENOENT,"private reserve");
   if(rank[o])ck(st.st_mtim.tv_sec==final[o].tv_sec&&st.st_mtim.tv_nsec==final[o].tv_nsec&&st.st_ctim.tv_sec==final[o].tv_sec&&st.st_ctim.tv_nsec==final[o].tv_nsec,"native clock");
  }
  if(m==0||m==2)for(unsigned g=m?3:0;g<(m?6:3);g++)for(unsigned inner=0;inner<2;inner++){
   unsigned o=((g&1)^inner);struct stat st;
   for(unsigned j=0;j<2&&groups[o][g][j].n;j++){
    struct job w=groups[o][g][j];rank[o]++;
    struct timespec now={2000000000L-rank[o]*7200L-o*3600L,765432100};
    ck(!clock_settime(CLOCK_REALTIME,&now),"test clock");
    for(unsigned i=0;i<w.n;i++)expect[o][w.off+i]=pattern(rank[o],i);
    ck(pwrite(fd[o],expect[o]+w.off,w.n,w.off)==w.n,"ordinary overwrite");
    ck(!fstat(fd[o],&st)&&st.st_size==(off_t)visible[o]&&st.st_mtim.tv_sec==now.tv_sec&&st.st_ctim.tv_sec==now.tv_sec&&st.st_mtim.tv_nsec==st.st_ctim.tv_nsec,"live SI");final[o]=st.st_mtim;
    printf("MIXED_MARK %u %d %lld %lu\n",o,rank[o],(long long)final[o].tv_sec,(unsigned long)final[o].tv_nsec);
   }
   ck(!fsync(fd[o]),"independent fsync");printf("MIXED_ACK %u %u\n",o,g);
  }
  for(unsigned o=0;o<2;o++){
   unsigned char end=0x5a;ck(pwrite(fd[o],&end,1,visible[o])<0&&errno==EOPNOTSUPP,"fixed EOF refusal");
  }
  ck(!close(fd[first])&&!umount(first?"/b":"/a"),"close one");
  unsigned other=first^1;
  ck(pread(fd[other],actual,visible[other]+1,0)==(ssize_t)visible[other]&&!memcmp(actual,expect[other],visible[other]),"peer survives");
  ck(!close(fd[other])&&!umount(other?"/b":"/a"),"close peer");
 }
 ck(rank[0]==8&&rank[1]==8,"calls");
 puts("MIXED_DUAL_PASS SWAP_GUEST=PASS");stop(1);return 0;
}

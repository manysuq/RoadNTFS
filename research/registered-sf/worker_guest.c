/* SPDX-License-Identifier: GPL-2.0-only
 * Normal timer drain test. One acknowledged F at a time; wait for its
 * real worker checkpoint before submitting the following ordinary write. */
#include <sys/klog.h>
#include <sys/stat.h>
static char msgs[1<<20];
struct job {unsigned off,n;};
static const struct job jobs[]=JOBS;
static void wait_worker(unsigned e){
    char wanted[80];snprintf(wanted,sizeof(wanted),"TYPED_DRAIN actor=worker epoch=%u\n",e);
    for(unsigned i=0;i<500;i++){
        int n=klogctl(3,msgs,sizeof(msgs)-1);ck(n>0,"read kernel messages");msgs[n]=0;
        if(strstr(msgs,wanted)){printf("WORKER_DRAIN %u\n",e);return;}
        usleep(10000);
    }
    ck(0,"scheduled checkpoint did not run");
}
int main(void){
    if(getpid()!=1)return 125;
    setbuf(stdout,NULL);
    ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");
    ck(!mount("proc","/proc","proc",0,NULL),"proc");
    ctl("/proc/sys/kernel/printk","3\n");
    ctl("/proc/sys/vm/dirty_bytes","134217728\n");
    ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
    unsigned char *expect=malloc(VISIBLE),*actual=malloc(VISIBLE+1);
    ck(expect&&actual,"buffer");
    int f=open("/expected",O_RDONLY);ck(f>=0&&read(f,expect,VISIBLE)==VISIBLE&&!close(f),"seed");
    module("/rust_ntfs.ko","typed_delay_ms=20 s_window_pages=2048 joint_policy=2 joint_fixed_pages=4 joint_fixed_wave=1 joint_fixed_pipeline=1 PACK_OPTION extent_submit=1 borrow_folios=1");
    ck(!mount("/dev/vda","/mnt","rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,"experimental_overwrite"),"mount");
    f=open("/mnt/stream.bin",O_RDWR);ck(f>=0,"target");
    struct stat st;ck(!fstat(f,&st)&&st.st_size==VISIBLE,"logical size");
    for(unsigned e=0;e<sizeof(jobs)/sizeof(jobs[0]);e++){
        struct timespec w={2000000000L-(long)(e+1)*3600,765432100};ck(!clock_settime(CLOCK_REALTIME,&w),"controlled clock");
        for(unsigned j=0;j<jobs[e].n;j++)expect[jobs[e].off+j]=(unsigned char)((e+1)*57+(j/B)*29+(j%B)*5);
        ck(pwrite(f,expect+jobs[e].off,jobs[e].n,jobs[e].off)==jobs[e].n,"ordinary write");
        ck(!fstat(f,&st)&&st.st_size==VISIBLE,"live size and stat");
        printf("WORKER_CLOCK %u requested=%lld.%09ld actual=%lld.%09ld change=%lld.%09ld\n",
               e+1,(long long)w.tv_sec,w.tv_nsec,(long long)st.st_mtim.tv_sec,st.st_mtim.tv_nsec,
               (long long)st.st_ctim.tv_sec,st.st_ctim.tv_nsec);
        /* A timer tick between clock_settime and the pwrite can advance
         * the real nanoseconds. Compare actual accepted native ticks,
         * not an expectation that elapsed guest time never advances. */
        ck(st.st_mtim.tv_sec==w.tv_sec&&st.st_ctim.tv_sec==w.tv_sec&&
           st.st_mtim.tv_nsec==st.st_ctim.tv_nsec&&st.st_mtim.tv_nsec%100==0,"live SI");
        printf("WORKER_TIME %u %llu\n",e+1,((unsigned long long)st.st_mtim.tv_sec+11644473600ULL)*10000000ULL+st.st_mtim.tv_nsec/100);
        ck(!fsync(f),"ordinary fsync");wait_worker(e+1);
        ck(!posix_fadvise(f,0,0,POSIX_FADV_DONTNEED),"drop clean cache pages");
        ck(pread(f,actual,VISIBLE+1,0)==VISIBLE&&!memcmp(actual,expect,VISIBLE),"native logical bytes");
    }
    ck(!close(f)&&!umount("/mnt"),"ordinary close");
    puts("WORKER_ORDINARY=PASS");stop(1);return 0;
}

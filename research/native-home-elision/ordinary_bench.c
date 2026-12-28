/* SPDX-License-Identifier: GPL-2.0-only */
#include <sys/stat.h>
static uint64_t ticks(struct timespec t)
{
    return ((uint64_t)t.tv_sec+11644473600ULL)*10000000ULL+t.tv_nsec/100;
}
static size_t operation(unsigned profile,unsigned e,off_t *pos)
{
    unsigned v = profile==0 ? 61+4*e : profile==1 ? 61+2*(e%2) : 61;
    *pos=(off_t)v*B;
    if(profile==3) {
        *pos=(off_t)e*32*B;
        return 32*B;
    }
    if(profile==4) {
        *pos=(off_t)(61+2*(e%2))*B+133;
        return 3*B+217;
    }
    return 4*B;
}
int main(void)
{
    if(getpid()!=1)return 125;
    setbuf(stdout,NULL);
    ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");
    ck(!mount("proc","/proc","proc",0,NULL),"proc");
    ctl("/proc/sys/kernel/printk","7\n");
    ctl("/proc/sys/vm/dirty_bytes","134217728\n");
    ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
    unsigned prep=access("/prepare",F_OK)==0,elide=access("/elide",F_OK)==0,native=access("/ntfs3.ko",F_OK)==0;
    unsigned profile=0;
    for(unsigned i=1;i<=4;i++){char p[8];snprintf(p,sizeof(p),"/p%u",i);if(!access(p,F_OK))profile=i;}
    if(native){module("/nls_utf8.ko","");module("/ntfs3.ko","");}
    else module("/rust_ntfs.ko",elide?"wal_pipeline=1 wal_elide_home=1":"wal_pipeline=1 wal_elide_home=0");
    ck(!mount("/dev/vda","/mnt",native?"ntfs3":"rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,
        native?"iocharset=utf8":prep?"experimental_redo_async_init,GEN_FLAGS":"experimental_redo_async,GEN_FLAGS,experimental_redo_buffered_full_page"),"mount");
    if(prep){ck(!umount("/mnt"),"prepared");stop(1);}
    int fd=open("/mnt/stream.bin",O_RDWR);
    ck(fd>=0,"target"); unsigned steps=profile==3?128:64;
    static unsigned char payload[32*B];
    uint64_t last=0,sync=0,lat[128]={0},sum=0;struct io before=used();uint64_t start=ns();
    for(unsigned e=0;e<steps;e++){
        off_t pos;size_t len=operation(profile,e,&pos);sum+=len;
        for(size_t j=0;j<len;j++)payload[j]=(unsigned char)(e*61+j*11+(j/B)*17);
        uint64_t a=ns();
        ck(pwrite(fd,payload,len,pos)==(ssize_t)len,"pwrite");
        if(profile!=3)ck(!fsync(fd),"fsync");
        lat[e]=ns()-a;
    }
    if(profile==3)ck(!fsync(fd),"stream fsync");
    sync=ns();struct io mid=used();struct stat st;ck(!fstat(fd,&st),"content clocks");
    ck(!close(fd),"close");ck(!umount("/mnt"),"final drain");
    last=ns();struct io end=used();
    printf("HOME_TIME profile=%u calls=%u user_bytes=%llu sync_ns=%llu total_ns=%llu wr=%llu flush=%llu pre_wr=%llu pre_flush=%llu mt=%llu ct=%llu\n",
           profile,steps,(unsigned long long)sum,(unsigned long long)(sync-start),(unsigned long long)(last-start),
           end.wr-before.wr,end.fl-before.fl,mid.wr-before.wr,mid.fl-before.fl,
           (unsigned long long)ticks(st.st_mtim),(unsigned long long)ticks(st.st_ctim));
    printf("HOME_LAT ns=");for(unsigned i=0;i<steps;i++)printf("%s%llu",i?",":"",(unsigned long long)lat[i]);printf("\n");
    stop(1);return 0;
}

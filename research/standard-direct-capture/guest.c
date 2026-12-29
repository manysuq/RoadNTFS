/* SPDX-License-Identifier: GPL-2.0-only */
static void readback(void)
{
    static unsigned char a[65536],b[65536];
    int f=open("/mnt/stream.bin",O_RDONLY),g=open("/expected",O_RDONLY);
    ck(f>=0&&g>=0,"native target and expected");
    for(size_t p=0;p<(16u<<20);p+=sizeof(a)){
        ck(read(f,a,sizeof(a))==(ssize_t)sizeof(a),"cohort native read");
        ck(read(g,b,sizeof(b))==(ssize_t)sizeof(b),"expected read");
        ck(!memcmp(a,b,sizeof(a)),"all target bytes");
    }
    ck(read(f,a,1)==0&&read(g,b,1)==0,"exact EOF");
    ck(!close(f)&&!close(g),"close read");
    f=open("/mnt/stream.bin",O_RDWR);
    ck(f<0&&(errno==EROFS||errno==EACCES),"write open forbidden");
}
int main(void)
{
    if(getpid()!=1)return 125;
    setbuf(stdout,NULL);
    ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");
    ck(!mount("proc","/proc","proc",0,NULL),"proc");
    module("/rust_ntfs.ko","standard_native_audit=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 standard_grouped=1 standard_log_batch=1");
    for(unsigned i=0;i<2;i++){
        struct io p=used();uint64_t t=ns();
        ck(!mount("/dev/vda","/mnt","rntfscohort",MS_RDONLY|MS_NOSUID|MS_NODEV|MS_NOATIME,"standard_native_audit"),"cohort mount");
        uint64_t dt=ns()-t;
        readback();
        ck(!umount("/mnt"),"ordinary read-only unmount");
        struct io z=used();
        printf("DIRECT_RO_CYCLE index=%u mount_ns=%llu read_sectors=%llu written_sectors=%llu flushes=%llu\n",
            i,(unsigned long long)dt,z.rd-p.rd,z.wr-p.wr,z.fl-p.fl);
        ck(z.wr==p.wr&&z.fl==p.fl,"no write or flush");
    }
    stop(1);return 0;
}


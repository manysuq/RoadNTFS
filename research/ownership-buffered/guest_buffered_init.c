/* SPDX-License-Identifier: GPL-2.0-only
 * PID1 VFS only: verify buffered acceptance, ACK, pinned refault, reuse,
 * async HOME drain and unmount-only writeback. All input is synthetic. */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
#include <dirent.h>
#include <sys/mount.h>
#include <sys/reboot.h>
#include <sys/syscall.h>
#include <sys/mman.h>
#include <unistd.h>
#define N (16U<<20)
#define B 4096
static unsigned char expected[3][N];
static void stop(int good){printf("SWAP_GUEST=%s\n",good?"PASS":"FAIL");fflush(NULL);reboot(RB_POWER_OFF);for(;;)pause();}
static void ck(int good,const char *label){if(!good){printf("failure: %s (%d %s)\n",label,errno,strerror(errno));stop(0);}}
static void exact(int fd,void *buf){unsigned char x;ck(pread(fd,buf,N,0)==N,"whole-file read");ck(pread(fd,&x,1,N)==0,"EOF");}
static void same(int fd,int e,unsigned char *buf){exact(fd,buf);ck(!memcmp(buf,expected[e],N),"logical target exact");}
static void ctl(const char *p,const char *v){int fd=open(p,O_WRONLY);ck(fd>=0,"proc sysctl open");ck(write(fd,v,strlen(v))==(ssize_t)strlen(v),"proc sysctl write");close(fd);}
static void hidden(void){
    ck(open("/mnt/lab-reserved.bin",O_RDONLY)<0&&errno==ENOENT,"hidden reserve lookup");
    ck(open("/mnt/lab-control.bin",O_RDONLY)<0&&errno==ENOENT,"hidden control lookup");
    DIR *d=opendir("/mnt");struct dirent *en;ck(d!=NULL,"open root");
    while((en=readdir(d)))ck(strcmp(en->d_name,"lab-reserved.bin")&&strcmp(en->d_name,"lab-control.bin"),"hidden getdents");
    closedir(d);
}
static unsigned long long written(void){
    FILE *f=fopen("/proc/diskstats","r");char l[512],nm[32];unsigned ma,mi;unsigned long long r,rm,rs,rt,w,wm,ws,wt;
    ck(f!=NULL,"diskstats open");
    while(fgets(l,sizeof(l),f))if(sscanf(l,"%u %u %31s %llu %llu %llu %llu %llu %llu %llu %llu",&ma,&mi,nm,&r,&rm,&rs,&rt,&w,&wm,&ws,&wt)==11&&!strcmp(nm,"vda")){fclose(f);return ws;}
    fclose(f);ck(0,"vda stats");return 0;
}
int main(void){
    if(getpid()!=1)return 125;
    setbuf(stdout,NULL);
    char conf[32]={},arg[96];int mode=0,cut=0,first=0;
    int fd=open("/mode",O_RDONLY);ck(fd>=0,"mode open");
    ck(read(fd,conf,sizeof(conf)-1)>0&&sscanf(conf,"%d %d %d",&mode,&cut,&first)==3,"mode args");close(fd);
    ck(mount("devtmpfs","/dev","devtmpfs",0,NULL)==0||errno==EBUSY,"devtmpfs");
    ck(!mount("proc","/proc","proc",0,NULL),"proc mount");
    /* Keep a single 16MiB user acceptance below VM WB thresholds.
     * Explicit fsync controls capture. No global sync before cut/refault. */
    ctl("/proc/sys/vm/dirty_bytes","134217728\n");
    ctl("/proc/sys/vm/dirty_background_bytes","67108864\n");
    ctl("/proc/sys/vm/dirty_expire_centisecs","60000\n");
    fd=open("/rust_ntfs.ko",O_RDONLY);ck(fd>=0,"module open");
    snprintf(arg,sizeof(arg),"ownership_cut=%d typed_delay_ms=%u",cut,mode==5?1000:(cut==5||cut==8||cut==9||cut==10)?5000:30000);
    ck(syscall(SYS_finit_module,fd,arg,0)==0,"load buffered typed module");close(fd);
    if(mode==2){ck(mount("/dev/vda","/mnt","rustntfs",MS_NOSUID|MS_NODEV,"experimental_overwrite")<0,"refused mount");printf("SWAP_GUEST_REFUSAL=PASS\n");stop(1);}
    ck(!mount("/dev/vda","/mnt","rustntfs",MS_NOSUID|MS_NODEV,"experimental_overwrite"),"buffered mount");hidden();
    for(int i=0;i<3;i++){char p[32];snprintf(p,sizeof(p),"/expected-%d",i);fd=open(p,O_RDONLY);ck(fd>=0,"expected open");exact(fd,expected[i]);close(fd);}
    int r=open("/mnt/stream.bin",O_RDONLY),w=open("/mnt/stream.bin",O_RDWR);
    unsigned char *buf=malloc(N);ck(r>=0&&w>=0&&buf,"file handles");same(r,first,buf);
    if(mode==1){close(r);close(w);free(buf);ck(!umount("/mnt"),"recovery umount");stop(1);}
    ck(mmap(NULL,B,PROT_READ,MAP_PRIVATE,r,0)==MAP_FAILED,"mmap forbidden");
    int pfd[2];ck(!pipe(pfd),"pipe");ck(splice(r,NULL,pfd[1],NULL,B,0)<0,"splice forbidden");close(pfd[0]);close(pfd[1]);
    ck(open("/mnt/new-file",O_CREAT|O_WRONLY,0600)<0,"namespace forbidden");
    fd=open("/mnt/alias-probe.bin",O_RDWR);ck(fd>=0,"bystander open");ck(pwrite(fd,buf,B,0)<0,"bystander writes refused");close(fd);
    ck(pwrite(w,buf,1,N)<0,"extension forbidden");
    unsigned long long before=written();
    ck(pwrite(w,expected[1],N,0)==N,"full buffered acceptance");
    ck(written()==before,"ordinary pwrite is not durable commit");
    printf("TYPED_GUEST_VOLATILE_ACCEPT=1\n");
    same(r,1,buf); /* warm logical pagecache before fsync */
    if(cut==15){printf("OWNERSHIP_CUT=15\n");for(;;)pause();}
    if(mode==3){close(w);close(r);free(buf);ck(!umount("/mnt"),"dirty unmount");stop(1);}
    if(mode==4){
        ck(fsync(w)<0&&errno==EIO,"DATA error before durable ACK");
        ck(fsync(w)<0&&errno==EIO,"later fsync cannot succeed");
        ck(pread(r,buf,1,0)<0&&errno==EIO,"failed mount future reads refused");
        ck(pwrite(w,buf,1,0)<0&&errno==EIO,"failed mount future writes refused");
        printf("TYPED_GUEST_DATA_EIO=PASS\n");close(r);close(w);free(buf);ck(!umount("/mnt"),"failed unmount detached");stop(1);
    }
    ck(!fsync(w),"fsync durable ACTIVE");
    printf("TYPED_GUEST_ACK=1\n");
    if(mode==5){
        sleep(5);
        ck(fsync(w)<0&&errno==EIO,"worker EIO reported by next fsync");
        ck(pread(r,buf,1,0)<0&&errno==EIO,"failed worker future reads refused");
        ck(pwrite(w,buf,1,0)<0&&errno==EIO,"failed worker future writes refused");
        printf("TYPED_GUEST_WORKER_EIO=PASS\n");close(r);close(w);free(buf);ck(!umount("/mnt"),"failed unmount detached");stop(1);
    }
    if(cut==5||cut==8||cut==9||cut==10)for(;;)pause();
    same(r,1,buf);
    ck(!posix_fadvise(r,0,0,POSIX_FADV_DONTNEED),"evict clean file pages");
    close(w);close(r);
    /* No open reference or retained dentry is required for the pinned
     * generation. Under unfinished HOME, a new parser from MFT is stale. */
    printf("TYPED_GUEST_RECLAIM_START\n");
    ctl("/proc/sys/vm/drop_caches","3\n");
    r=open("/mnt/stream.bin",O_RDONLY);w=open("/mnt/stream.bin",O_RDWR);
    ck(r>=0&&w>=0,"reopen after reclaim");same(r,1,buf);hidden();
    printf("TYPED_GUEST_REFAULT=1\n");
    if(cut==6){printf("SWAP_GUEST_ACK=1\nOWNERSHIP_CUT=6\n");for(;;)pause();}
    /* Two disjoint partial pages. Missing 4094 pages must derive from
     * committed generation1; old scratch must not be reused while active. */
    ck(pwrite(w,expected[2],B,0)==B,"partial first page");
    ck(pwrite(w,expected[2]+N-B,B,N-B)==B,"partial last page");
    same(r,2,buf);
    if(mode==6){
        ck(fsync(w)<0&&errno==EIO,"prior HOME EIO blocks partial reuse");
        ck(fsync(w)<0&&errno==EIO,"later fsync refused after reuse error");
        ck(pread(r,buf,1,0)<0&&errno==EIO,"failed reuse read refused");
        ck(pwrite(w,buf,1,0)<0&&errno==EIO,"failed reuse write refused");
        printf("TYPED_GUEST_REUSE_EIO=PASS\n");close(r);close(w);free(buf);ck(!umount("/mnt"),"failed unmount detached");stop(1);
    }
    ck(!fsync(w),"partial epoch fsync");
    printf("TYPED_GUEST_ACK=2\n");
    ck(!posix_fadvise(r,0,0,POSIX_FADV_DONTNEED),"evict generation2 pages");same(r,2,buf);
    close(r);close(w);free(buf);
    if(cut==14){printf("OWNERSHIP_CUT=14\n");for(;;)pause();}
    /* The delayed worker, not a second user fsync, must write HOME. */
    sleep(32);
    r=open("/mnt/stream.bin",O_RDONLY);buf=malloc(N);ck(r>=0&&buf,"worker read");same(r,2,buf);free(buf);close(r);
    ck(!umount("/mnt"),"clean worker drain unmount");stop(1);
}

/* SPDX-License-Identifier: GPL-2.0-only */
/* Synthetic PID1, exact random 4K read set with 1/2/4 ordinary pread workers.
 * Persistent workers created before timed cold/warm barriers. No writes. */
#include <pthread.h>
#include <sys/klog.h>
#include <sys/stat.h>
#define FULL (16*1024*1024)
#define CALLS 256
static unsigned char expected[FULL],result[2][CALLS][B];
static uint64_t times[2][CALLS];
static char msgs[1<<20];
static pthread_barrier_t startbar,endbar;
struct worker{unsigned id,n;int fd,errors[2];uint64_t cpu[2];};
static uint64_t cputime(clockid_t id){struct timespec t;ck(!clock_gettime(id,&t),"cpu clock");return(uint64_t)t.tv_sec*1000000000+t.tv_nsec;}
static void syncbar(pthread_barrier_t *b){int x=pthread_barrier_wait(b);ck(x==0||x==PTHREAD_BARRIER_SERIAL_THREAD,"barrier");}
static size_t off_at(unsigned i){return(size_t)((17u+31u*i)%4096u)*B;}
static void *worker_main(void *arg){
 struct worker *w=arg;
 for(unsigned phase=0;phase<2;phase++){
  syncbar(&startbar);uint64_t c=cputime(CLOCK_THREAD_CPUTIME_ID);
  for(unsigned i=w->id;i<CALLS;i+=w->n){uint64_t a=ns();ssize_t n=pread(w->fd,result[phase][i],B,(off_t)off_at(i));times[phase][i]=ns()-a;if(n!=B)w->errors[phase]++;}
  w->cpu[phase]=cputime(CLOCK_THREAD_CPUTIME_ID)-c;syncbar(&endbar);
 }
 return NULL;
}
int main(void){
 if(getpid()!=1)return 125;
 setbuf(stdout,NULL);
 int stock=access("/nls_utf8.ko",F_OK)==0,parallel=access("/parallel",F_OK)==0;unsigned workers=access("/workers4",F_OK)==0?4:access("/workers2",F_OK)==0?2:1;
 int oracle=open("/expected",O_RDONLY);ck(oracle>=0,"host expected");size_t n=0;
 while(n<FULL){ssize_t x=read(oracle,expected+n,FULL-n);ck(x>0,"old bytes");n+=x;}ck(!close(oracle),"oracle close");memset(result,0,sizeof(result));
 ck(!mount("devtmpfs","/dev","devtmpfs",0,NULL)||errno==EBUSY,"dev");ck(!mount("proc","/proc","proc",0,NULL),"proc");ctl("/proc/sys/kernel/printk","3\n");
 if(stock){module("/nls_utf8.ko","");module("/ntfs3.ko","");}
 else {char opts[1024];ck(snprintf(opts,sizeof(opts),"standard_data_only=1 joint_s_layout=2 extent_submit=1 borrow_folios=1 census_mode=2 s_window_pages=2048 standard_log_batch=1 standard_control_grouped=1 standard_normal_contract_fast=1 standard_cold_wave=1 standard_direct_folio=1 standard_large_folio_pages=16 standard_large_grouped_read=1 standard_large_single_read=2 standard_parallel_single_read=%d",parallel)>0,"module args");module("/rust_ntfs.ko",opts);}
 struct io boot=used();uint64_t begin=ns();
 ck(!mount("/dev/vda","/mnt",stock?"ntfs3":"rntfsstdlab",MS_NOSUID|MS_NODEV|MS_NOATIME,stock?"iocharset=utf8":"standard_data_only,standard_normal_contract_fast_no_raw_metadata_writers"),"mount");
 struct worker w[4]={0};pthread_t th[4];struct stat st;
 for(unsigned i=0;i<workers;i++){
  w[i].fd=open("/mnt/stream.bin",O_RDONLY);w[i].id=i;w[i].n=workers;ck(w[i].fd>=0&&!fstat(w[i].fd,&st)&&st.st_size==FULL,"open target");ck(!posix_fadvise(w[i].fd,0,0,POSIX_FADV_RANDOM),"same random fd advice");
 }
 uint64_t open_done=ns();struct io open_io=used();printf("CONCURRENT_OPEN ns=%llu read_sectors=%llu write_sectors=%llu flushes=%llu\n",(unsigned long long)(open_done-begin),open_io.rd-boot.rd,open_io.wr-boot.wr,open_io.fl-boot.fl);
 ck(!pthread_barrier_init(&startbar,NULL,workers+1)&&!pthread_barrier_init(&endbar,NULL,workers+1),"init barriers");
 for(unsigned i=0;i<workers;i++)ck(!pthread_create(&th[i],NULL,worker_main,&w[i]),"create worker");
 for(unsigned phase=0;phase<2;phase++){
  struct io pre=used();uint64_t c=cputime(CLOCK_PROCESS_CPUTIME_ID),t=ns();syncbar(&startbar);syncbar(&endbar);uint64_t end=ns(),ce=cputime(CLOCK_PROCESS_CPUTIME_ID);struct io post=used();uint64_t wc=0;
  for(unsigned i=0;i<workers;i++){ck(!w[i].errors[phase],"worker read result");wc+=w[i].cpu[phase];}
  for(unsigned i=0;i<CALLS;i++)ck(!memcmp(result[phase][i],expected+off_at(i),B),"exact per-page result");
  printf("CONCURRENT_PHASE phase=%u calls=%u bytes=%u workers=%u ns=%llu cpu_ns=%llu worker_cpu_ns=%llu read_sectors=%llu write_sectors=%llu flushes=%llu\n",phase,CALLS,CALLS*B,workers,(unsigned long long)(end-t),(unsigned long long)(ce-c),(unsigned long long)wc,post.rd-pre.rd,post.wr-pre.wr,post.fl-pre.fl);
  for(unsigned i=0;i<CALLS;i++)printf("CONCURRENT_CALL %u %u %llu\n",phase,i,(unsigned long long)times[phase][i]);
 }
 for(unsigned i=0;i<workers;i++){ck(!pthread_join(th[i],NULL),"join");ck(!close(w[i].fd),"close target");}
 ck(!pthread_barrier_destroy(&startbar)&&!pthread_barrier_destroy(&endbar),"destroy barriers");ck(!umount("/mnt"),"ordinary close");
 if(!stock){int nlog=klogctl(3,msgs,sizeof(msgs)-1);ck(nlog>0,"trace");msgs[nlog]=0;
  const char *tags[]={"STANDARD_SUMMARY ","STANDARD_FAST_SUMMARY ","STANDARD_LARGE_SINGLE_READ ","STANDARD_LARGE_READ_WAVE "};
  for(unsigned k=0;k<sizeof(tags)/sizeof(tags[0]);k++){char *p=strstr(msgs,tags[k]);ck(p!=NULL,"summary");char *e=strchr(p,'\n');ck(e!=NULL,"summary end");printf("%.*s\n",(int)(e-p),p);}
  char *p=strstr(msgs,"STANDARD_PARALLEL_READ ");ck(!!p==parallel,"parallel summary presence");if(p){char *e=strchr(p,'\n');ck(e!=NULL,"gate summary end");printf("%.*s\n",(int)(e-p),p);}
 }
 puts("CONCURRENT_READ_EXACT=PASS");stop(1);return 0;
}

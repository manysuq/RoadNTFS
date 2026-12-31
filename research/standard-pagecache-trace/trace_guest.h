/* SPDX-License-Identifier: GPL-2.0-only */
/* Isolated synthetic PID1 function-graph diagnostic only. */
static const char *graph_want[]={"__filemap_get_folio_mpol","filemap_alloc_folio_noprof","filemap_alloc_folio",
 "folio_alloc_noprof","folio_alloc","__alloc_pages_noprof","__alloc_pages","get_page_from_freelist",
 "post_alloc_hook","prep_new_page","kernel_init_pages","filemap_add_folio","__filemap_add_folio",
 "filemap_get_entry","__folio_lock","workingset_refault","clear_highpages_kasan_tagged","prep_compound_page","__prep_compound_page","clear_page"};
static int graph_found[sizeof(graph_want)/sizeof(graph_want[0])];
static void graph_setup(void){
 ck(getpid()==1,"isolated trace PID1");
 ck(!mkdir("/trace",0700)||errno==EEXIST,"trace dir");
 ck(!mount("tracefs","/trace","tracefs",0,NULL),"isolated tracefs");
 ctl("/trace/tracing_on","0\n");ctl("/trace/current_tracer","nop\n");
 ctl("/trace/buffer_size_kb","4096\n");
 FILE *af=fopen("/trace/available_filter_functions","r");ck(af!=NULL,"available trace functions");
 char line[256],sym[128],list[1024]={0};size_t n=0;
 while(fgets(line,sizeof(line),af)){
  if(sscanf(line,"%127s",sym)!=1)continue;
  for(unsigned i=0;i<sizeof(graph_want)/sizeof(graph_want[0]);i++)if(!strcmp(sym,graph_want[i]))graph_found[i]=1;
 }
 ck(!fclose(af),"close available");
 printf("GRAPH_FILTERS");
 for(unsigned i=0;i<sizeof(graph_want)/sizeof(graph_want[0]);i++)if(graph_found[i]){
  int m=snprintf(list+n,sizeof(list)-n,"%s\n",graph_want[i]);ck(m>0&&(size_t)m<sizeof(list)-n,"filter size");n+=m;
  printf(" %s",graph_want[i]);
 }
 puts("");
 ck(graph_found[0]&&(graph_found[1]||graph_found[2]||graph_found[3]||graph_found[4]||graph_found[5]||graph_found[6]||graph_found[7])&&(graph_found[11]||graph_found[12]),"root allocation insertion trace functions");
 /* One token per write and documented append semantics. Verify actual
  * installed filter before tracing. A partial write is not a match. */
 int first=1;
 for(unsigned i=0;i<sizeof(graph_want)/sizeof(graph_want[0]);i++)if(graph_found[i]){
  int fd=open("/trace/set_ftrace_filter",O_WRONLY|(first?O_TRUNC:O_APPEND));ck(fd>=0,"open exact filter");
  int m=snprintf(line,sizeof(line),"%s\n",graph_want[i]);ck(m>0&&(size_t)m<sizeof(line),"filter token");
  errno=0;ssize_t w=write(fd,line,m);if(w!=m)printf("GRAPH_FILTER_ERROR name=%s requested=%d written=%zd errno=%d\n",graph_want[i],m,w,errno);
  ck(w==m&&!close(fd),"write exact filter token");first=0;
 }
 FILE *rf=fopen("/trace/set_ftrace_filter","r");ck(rf!=NULL,"readback exact filter");
 unsigned seen[sizeof(graph_want)/sizeof(graph_want[0])]={0};
 while(fgets(line,sizeof(line),rf)){
  if(sscanf(line,"%127s",sym)!=1)continue;
  int ok=0;for(unsigned i=0;i<sizeof(graph_want)/sizeof(graph_want[0]);i++)if(graph_found[i]&&!strcmp(sym,graph_want[i])){seen[i]++;ok=1;break;}
  ck(ok,"unexpected filter readback");
 }
 ck(!fclose(rf),"close filter readback");
 for(unsigned i=0;i<sizeof(graph_want)/sizeof(graph_want[0]);i++)ck(seen[i]==(unsigned)graph_found[i],"exact filter readback");
 ctl("/trace/set_graph_function","__filemap_get_folio_mpol\n");
 ctl("/trace/set_ftrace_pid","1\n");
 /* Tracer-specific options only exist after this tracer is selected.
  * Filters/PID are already verified and tracing remains off. */
 ctl("/trace/current_tracer","function_graph\n");
 ctl("/trace/options/funcgraph-tail","1\n");
 ctl("/trace/options/funcgraph-duration","1\n");
 ctl("/trace/options/funcgraph-irqs","0\n");
 ctl("/trace/tracing_on","0\n");
 int fd=open("/trace/trace",O_WRONLY|O_TRUNC);ck(fd>=0&&!close(fd),"clear trace");
}
static void graph_dump_piece(const char *p){
 char b[8192];int f=open(p,O_RDONLY);ck(f>=0,p);ssize_t n;
 while((n=read(f,b,sizeof(b)))>0)ck(fwrite(b,1,n,stdout)==(size_t)n,"trace print");
 ck(n==0&&!close(f),"trace read close");
}
static void graph_dump(void){
 ctl("/trace/tracing_on","0\n");
 for(unsigned i=0;i<2;i++){char p[96];ck(snprintf(p,sizeof(p),"/trace/per_cpu/cpu%u/stats",i)>0,"stats path");printf("GRAPH_CPU_STATS %u BEGIN\n",i);graph_dump_piece(p);puts("GRAPH_CPU_STATS END");}
 puts("GRAPH_RAW_BEGIN");graph_dump_piece("/trace/trace");puts("GRAPH_RAW_END");
 ctl("/trace/current_tracer","nop\n");ck(!umount("/trace"),"tracefs close");
}

/* Diagnostic PID1 only: aggregate in-guest function profile. This is not a
 * timing benchmark. Nested and inc/traced CPU durations MUST NOT be added. */
#include <sys/stat.h>
static void prof_on(void){
 ck(!mkdir("/trace",0700),"private guest trace mountpoint");ck(!mount("tracefs","/trace","tracefs",0,NULL),"synthetic guest tracefs");
 const char *names[]={"rntfs_write_disk_run","rntfs_write_disk_batch","rntfs_verify_overwrite","rntfs_swap_build_groups",
 "swap_write","swap_groups","swap_fence","swap_home","swap_select","rntfs_read_disk","rntfs_write_disk_raw","rntfs_cache_file_checked_record","rntfs_map_direct_span",
 "filemap_write_and_wait","invalidate_inode_pages2","blkdev_issue_flush","copy_from_iter","crc32_le_base","crc32_le_arch"};
 FILE *av=fopen("/trace/available_filter_functions","r"),*fl=fopen("/trace/set_ftrace_filter","w");char row[512],fn[256];unsigned used=0;
 ck(av&&fl,"guest available trace functions");
 while(fgets(row,sizeof(row),av)) {
  if(sscanf(row,"%255s",fn)!=1)continue;
  for(size_t i=0;i<sizeof(names)/sizeof(names[0]);i++){
   size_t n=strlen(names[i]);if(strncmp(fn,names[i],n)||(fn[n]&&fn[n]!='.'))continue;
   ck(fprintf(fl,"%s\n",fn)>0,"function filter");used++;printf("SWAP_TRACE_FILTER %s\n",fn);break;
  }
 }
 ck(!fclose(av)&&!fclose(fl)&&used>=3,"known function filters");FILE *en=fopen("/trace/function_profile_enabled","w");ck(en&&fputs("1",en)>0&&!fclose(en),"enable guest function profiling");
}
static void prof_off(void){
 FILE *en=fopen("/trace/function_profile_enabled","w");ck(en&&fputs("0",en)>0&&!fclose(en),"disable guest function profiling");
 for(int cpu=0;cpu<2;cpu++){char p[90],line[512];snprintf(p,sizeof(p),"/trace/trace_stat/function%d",cpu);FILE *s=fopen(p,"r");ck(s!=NULL,"trace stats");
 while(fgets(line,sizeof(line),s))printf("SWAP_TRACE_CPU%d %s",cpu,line);
 ck(!fclose(s),"stats close");}
 ck(!umount("/trace"),"tracefs umount");
}

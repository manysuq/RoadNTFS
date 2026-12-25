/* SPDX-License-Identifier: GPL-2.0-only */
/* Native ntfs-3g library creates DOS aliases on an explicitly private regular
 * fixture; ntfs_mount here opens an image in a process, not a Linux mount. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>
#include <errno.h>
#include <time.h>
#include <ntfs-3g/volume.h>
#include <ntfs-3g/dir.h>
#include <ntfs-3g/inode.h>
static int alias(ntfs_volume *v,const char *path,const char *parent,const char *shortname){
 ntfs_inode *file=ntfs_pathname_to_inode(v,NULL,path),*dir=ntfs_pathname_to_inode(v,NULL,parent);
 if(!file||!dir){if(file)ntfs_inode_close(file);if(dir)ntfs_inode_close(dir);return -1;}
 /* API consumes the two inode references (close_in_dir + close). */
 return ntfs_set_ntfs_dos_name(file,dir,shortname,strlen(shortname),0);
}
int main(int argc,char**argv){struct stat st;
 int wide=argc==3&&!strcmp(argv[2],"wide");
 if((argc!=2&&!wide)||getuid()==0||lstat(argv[1],&st)||!S_ISREG(st.st_mode)||st.st_nlink!=1){fputs("private non-root regular image required\n",stderr);return 2;}
 char *resolved=realpath(argv[1],NULL);
 if(!resolved||!strstr(resolved,wide?"/tmp/dos-lookup-":"/tmp/hardlinks-")||strcmp(strrchr(resolved,'/'),"/volume.img")){free(resolved);fputs("fixture path required\n",stderr);return 2;}
 ntfs_volume *v=ntfs_mount(resolved,NTFS_MNT_EXCLUSIVE);free(resolved);if(!v){perror("ntfs volume open");return 1;}
 int rc;
 if(wide){
  rc=alias(v,"/wide/entry-000-long-name.txt","/wide","E000~1.TXT");
  if(!rc)rc=alias(v,"/wide/entry-090-long-name.txt","/wide","E090~1.TXT");
  if(!rc)rc=alias(v,"/wide/entry-179-long-name.txt","/wide","E179~1.TXT");
  if(!rc)rc=alias(v,"/wide","/","WIDE~1");
 }else{
  rc=alias(v,"/links/OnlyLongName.txt","/links","ONLYLO~1.TXT");
  if(!rc)rc=alias(v,"/links/SHORT.TXT","/links","SHORT.TXT");
 }
 if(rc){fprintf(stderr,"DOS alias rc=%d errno=%d\n",rc,errno);ntfs_umount(v,0);return 1;}
 return ntfs_umount(v,0)!=0;
}

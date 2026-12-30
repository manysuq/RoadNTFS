/* Native Win32 SI-only candidate generator for a generated lab volume.
 * No disk formatting, raw write, private path, code injection or data changes
 * in passive/flush arms. Output MUST go to the separate guest OS disk.
 * API-level mutation is a candidate: offline native trace determines whether
 * SI-only or whether Windows included FN/USN/index etc.
 */
#define UNICODE 1
#define _UNICODE 1
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include <winioctl.h>
#include <stdio.h>
#include <stdint.h>
#include <wchar.h>
#include <string.h>
#include <stdlib.h>

#define SIZE_BYTES (16u*1024u*1024u)
#define CHUNK 65536u
#define LABEL L"ROADNTFS_SI"

struct extended_volume {
    DWORD byte_count;
    WORD major, minor;
    DWORD physical_sector;
    WORD lfs_major, lfs_minor;
    DWORD device_trim_extents, device_trim_bytes;
    DWORD volume_trim_extents, volume_trim_bytes;
};
struct volume_buf {NTFS_VOLUME_DATA_BUFFER basic;struct extended_volume ext;};

static void die(const char *msg){
    fprintf(stderr,"FAIL %s win32=%lu\n",msg,(unsigned long)GetLastError());exit(1);
}
static void mark(const char *phase){
    FILETIME ft;ULARGE_INTEGER t;LARGE_INTEGER q;
    GetSystemTimePreciseAsFileTime(&ft);t.LowPart=ft.dwLowDateTime;t.HighPart=ft.dwHighDateTime;
    QueryPerformanceCounter(&q);
    printf("MARK %s utc_filetime=%llu qpc=%lld\n",phase,(unsigned long long)t.QuadPart,(long long)q.QuadPart);fflush(stdout);
}
static void guard_drive(wchar_t drive){
    wchar_t root[4]={drive,L':',L'\\',0},win[MAX_PATH],label[128],fs[32];
    ULARGE_INTEGER available,total,freebytes;
    if(!GetWindowsDirectoryW(win,MAX_PATH))die("GetWindowsDirectory");
    if((win[0]|32)==(drive|32))die("reject OS drive");
    if(GetDriveTypeW(root)!=DRIVE_FIXED)die("reject non-fixed volume");
    if(!GetVolumeInformationW(root,label,128,NULL,NULL,NULL,fs,32))die("GetVolumeInformation");
    if(wcscmp(label,LABEL)||wcscmp(fs,L"NTFS"))die("lab label/FS mismatch");
    if(!GetDiskFreeSpaceExW(root,&available,&total,&freebytes))die("GetDiskFreeSpaceEx");
    if(total.QuadPart<128ull*1024*1024 || total.QuadPart>1024ull*1024*1024)die("reject wrong-size volume");
}
static void geometry(wchar_t drive){
    wchar_t volume[]=L"\\\\.\\R:";volume[4]=drive;
    struct volume_buf b;DWORD n=0;
    memset(&b,0,sizeof b);
    HANDLE h=CreateFileW(volume,GENERIC_READ,FILE_SHARE_READ|FILE_SHARE_WRITE|FILE_SHARE_DELETE,NULL,OPEN_EXISTING,0,NULL);
    if(h==INVALID_HANDLE_VALUE)die("open volume read-only for FSCTL");
    if(!DeviceIoControl(h,FSCTL_GET_NTFS_VOLUME_DATA,NULL,0,&b,sizeof b,&n,NULL))die("FSCTL_GET_NTFS_VOLUME_DATA");
    if(!CloseHandle(h))die("close geometry handle");
    if(n<sizeof b.basic)die("short volume data");
    printf("GEOMETRY bytes=%lu sector=%lu cluster=%lu file=%lu mft_lcn=%lld mft_mirror_lcn=%lld mft_size=%lld\n",
       (unsigned long)n,(unsigned long)b.basic.BytesPerSector,(unsigned long)b.basic.BytesPerCluster,
       (unsigned long)b.basic.BytesPerFileRecordSegment,(long long)b.basic.MftStartLcn.QuadPart,
       (long long)b.basic.Mft2StartLcn.QuadPart,(long long)b.basic.MftValidDataLength.QuadPart);
    if(n>=sizeof b.basic+16 && b.ext.byte_count>=16)
        printf("EXT_GEOMETRY bytes=%lu ntfs=%u.%u physical_sector=%lu lfs=%u.%u\n",
            (unsigned long)b.ext.byte_count,b.ext.major,b.ext.minor,(unsigned long)b.ext.physical_sector,b.ext.lfs_major,b.ext.lfs_minor);
    else printf("EXT_GEOMETRY active_lfs_unknown: short native query\n");
    if(b.basic.BytesPerCluster!=4096 || b.basic.BytesPerFileRecordSegment!=1024)die("target geometry mismatch");
    fflush(stdout);
}
static void info(HANDLE h,const char *phase,FILE_BASIC_INFO *basic,int strict){
    FILE_ID_INFO id;FILE_STANDARD_INFO si;
    if(!GetFileInformationByHandleEx(h,FileBasicInfo,basic,sizeof *basic))die("FileBasicInfo");
    if(!GetFileInformationByHandleEx(h,FileIdInfo,&id,sizeof id))die("FileIdInfo");
    if(!GetFileInformationByHandleEx(h,FileStandardInfo,&si,sizeof si))die("FileStandardInfo");
    if(basic->FileAttributes&(FILE_ATTRIBUTE_REPARSE_POINT|FILE_ATTRIBUTE_DIRECTORY|FILE_ATTRIBUTE_SPARSE_FILE|FILE_ATTRIBUTE_COMPRESSED|FILE_ATTRIBUTE_ENCRYPTED))
        die("unexpected target attributes");
    if(strict && (si.EndOfFile.QuadPart!=SIZE_BYTES || si.AllocationSize.QuadPart!=SIZE_BYTES || si.NumberOfLinks!=1 || si.DeletePending || si.Directory))
        die("unexpected size/links");
    printf("FILE %s creation=%lld access=%lld lastwrite=%lld change=%lld attr=%lx size=%lld alloc=%lld links=%lu id=",
      phase,(long long)basic->CreationTime.QuadPart,(long long)basic->LastAccessTime.QuadPart,
      (long long)basic->LastWriteTime.QuadPart,(long long)basic->ChangeTime.QuadPart,(unsigned long)basic->FileAttributes,
      (long long)si.EndOfFile.QuadPart,(long long)si.AllocationSize.QuadPart,(unsigned long)si.NumberOfLinks);
    for(unsigned i=0;i<16;++i)printf("%02x",id.FileId.Identifier[i]);
    printf("\n");fflush(stdout);
}
int wmain(int argc,wchar_t **argv){
    if(argc!=3 || wcslen(argv[2])!=1 || argv[2][0]<L'A' || argv[2][0]>L'Z' ||
        (wcscmp(argv[1],L"geometry")&&wcscmp(argv[1],L"init")&&wcscmp(argv[1],L"passive")&&wcscmp(argv[1],L"flush"))){
        fprintf(stderr,"Usage: si_probe.exe geometry|init|passive|flush DRIVE-LETTER\n");return 2;
    }
    wchar_t drive=argv[2][0];
    guard_drive(drive);
    if(!wcscmp(argv[1],L"geometry")){geometry(drive);return 0;}
    wchar_t path[]=L"R:\\probe.bin";path[0]=drive;
    FILE_BASIC_INFO before,after;
    if(!wcscmp(argv[1],L"init")){
        mark("init_begin");
        HANDLE h=CreateFileW(path,GENERIC_WRITE|FILE_READ_ATTRIBUTES,0,NULL,CREATE_NEW,
                            FILE_ATTRIBUTE_NORMAL|FILE_FLAG_OPEN_REPARSE_POINT,NULL);
        if(h==INVALID_HANDLE_VALUE)die("create new probe");
        unsigned char buf[CHUNK];DWORD n;
        for(uint64_t off=0;off<SIZE_BYTES;off+=CHUNK){
            for(uint64_t i=0;i<CHUNK;++i)buf[i]=(unsigned char)((((off+i)*37u)+3u)%251u);
            if(!WriteFile(h,buf,CHUNK,&n,NULL)||n!=CHUNK)die("initialize deterministic data");
        }
        if(!FlushFileBuffers(h))die("init flush");
        mark("init_flush_return");
        info(h,"initialized",&after,1);
        if(!CloseHandle(h))die("init close");
        mark("init_closed");return 0;
    }
    const int explicit_flush=!wcscmp(argv[1],L"flush");
    HANDLE h=CreateFileW(path,FILE_READ_ATTRIBUTES|FILE_WRITE_ATTRIBUTES|GENERIC_WRITE,
         FILE_SHARE_READ,NULL,OPEN_EXISTING,FILE_FLAG_OPEN_REPARSE_POINT,NULL);
    if(h==INVALID_HANDLE_VALUE)die("open existing probe");
    info(h,"before",&before,1);
    FILE_BASIC_INFO update;memset(&update,0,sizeof update);
    if(before.LastWriteTime.QuadPart<=0||before.ChangeTime.QuadPart<=0||
       before.LastWriteTime.QuadPart>INT64_MAX-1200000000ll||before.ChangeTime.QuadPart>INT64_MAX-1200000000ll)
       die("invalid old timestamps");
    update.LastWriteTime.QuadPart=before.LastWriteTime.QuadPart+1200000000ll;
    update.ChangeTime.QuadPart=before.ChangeTime.QuadPart+1200000000ll;
    mark("setbasic_begin");
    if(!SetFileInformationByHandle(h,FileBasicInfo,&update,sizeof update))die("SetFileInformationByHandle");
    mark("setbasic_success");
    info(h,"after",&after,1);
    if(after.LastWriteTime.QuadPart!=update.LastWriteTime.QuadPart||after.ChangeTime.QuadPart!=update.ChangeTime.QuadPart)
        die("logical timestamp mismatch: keep trace but reject pure candidate");
    if(explicit_flush){
        mark("flush_begin");if(!FlushFileBuffers(h))die("trial flush");mark("flush_return");
    }else{
        mark("passive_wait_begin");Sleep(90000);mark("passive_wait_end");
    }
    if(!CloseHandle(h))die("trial close");
    mark("close_return");Sleep(30000);mark("postclose_wait_end");
    return 0;
}

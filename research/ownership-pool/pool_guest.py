#!/usr/bin/env python3
"""Read-only kernel admission test on a fresh synthetic limited-reserve image."""
import os,subprocess as sp,shutil
from pathlib import Path
import range_gate as rg
HERE=Path(__file__).resolve().parent
def run(t,img,users,ids,base,slots,records,loc,runs,ready_lock=None):
    k=Path(os.environ['RK_SWAP_MODULES']).resolve();d=t/'pool-ro-module';d.mkdir()
    for p in (src for pattern in ('*.rs','Makefile','vfs.c') for src in HERE.parent.parent.glob(pattern)):shutil.copyfile(p,d/p.name)
    for f in ('pool.rs','pool_probe.rs','pool_record.rs'):shutil.copyfile(HERE/f,d/f)
    v=d/'vfs.c';s=v.read_text();at='static int rntfs_fill_super(struct super_block *sb, struct fs_context *fc)\n{'
    s=rg.replace1(s,at,'extern int rntfs_pool_readonly_probe(void *sb,const void *state,u8 *work,size_t bytes);\n'+at)
    insert='''    if (!sb_rdonly(sb)) { rc=-EROFS; goto fail; }
    {
        u8 *pw=kvzalloc(5120,GFP_KERNEL);if(!pw){rc=-ENOMEM;goto fail;}
        rc=rntfs_pool_readonly_probe(sb,state,pw,5120);kvfree(pw);if(rc)goto fail;
        pr_info("ROAD_POOL_NATIVE_RECORD_PLAN=PASS\\n");
    }
'''
    v.write_text(rg.replace1(s,'\tset_default_d_op(sb, &rntfs_dops);',insert+'\tset_default_d_op(sb, &rntfs_dops);'))
    p=d/'parser.rs';p.write_text(p.read_text()+'\nmod pool_record;\nmod pool_probe;\n')
    # Reference implementation of the next slot exchange, independent of Rust.
    edit=[500,501,2048];after=list(slots);free=iter(i for i,v in enumerate(slots) if v==65535)
    for vcn in edit:
        if vcn in slots:after[slots.index(vcn)]=65535
        else:after[next(free)]=vcn
    for j in range(2):(d/f'pool_post_{j}.bin').write_bytes(rg.pairs.new_record(records[j],runs(loc(after,j)),[4096,64][j]))
    large=list(range(40,4000,90))
    (d/'pool_fixture.rs').write_text(f'const IDS:[(u64,u16);2]=[{ids[0]!r},{ids[1]!r}];\nconst BASE:[u64;2]={base!r};\nconst SLOTS:[u16;64]={slots!r};\nconst EXPECT_SLOTS:[u16;64]={after!r};\nconst EDITS:[u16;3]={edit!r};\nconst LARGE:[u16;{len(large)}]={large!r};\n')
    ko=rg.base.build(d,k)
    src=(HERE.parent/'ownership-swap'/'guest_native_init.c').read_text()
    src=src.replace('st.st_size==16777216&&st.st_size==ref.st_size','st.st_size==(!strcmp(native,"/mnt/stream.bin")?16777216:262144)&&st.st_size==ref.st_size')
    src=src.replace('for(int j=0;j<256;j++)','for(off_t j=0;j<st.st_size;j+=sizeof(a))').replace('module("/nls_utf8.ko");module("/ntfs3.ko");','module("/rust_ntfs.ko");')
    src=src.replace('"/mnt","ntfs3"','"/mnt","rustntfs"').replace('"iocharset=utf8"','NULL').replace('SWAP_NTFS3_READONLY=','SWAP_GUEST=')
    c=t/'pool-reader.c';exe=t/'pool-reader';c.write_text(src);sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror',c,'-o',exe],check=True)
    rd=t/'pool-read.cpio';rd.write_bytes(rg.base.newc([('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0),('rust_ntfs.ko',0o100400,ko,0,0),('target-expected',0o100400,users[0],0,0),('scratch-expected',0o100400,users[1],0,0)]))
    # Let project jobs compile concurrently. Boot outside a peer's measured window.
    if ready_lock:
        import fcntl
        with open(ready_lock,'a') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX);log=rg.base.runvm(k,img,rd,readonly=True)
    else:log=rg.base.runvm(k,img,rd,readonly=True)
    assert 'ROAD_POOL_NATIVE_RECORD_PLAN=PASS' in log
    print('POOL_KERNEL_READONLY_PREFLIGHT_PASS',flush=True)

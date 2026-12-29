#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Window native READ submissions; keep the exact live copy/validation protocol."""
import argparse, hashlib, importlib.util, json
from pathlib import Path
HERE=Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('cold',HERE/'stage.py')
base=importlib.util.module_from_spec(spec);spec.loader.exec_module(base)

def stage(out):
    origin=base.stage(out)
    def sub(name, old, new):
        p=out/name; s=p.read_text()
        assert s.count(old)==1,(name,old[:90],s.count(old))
        p.write_text(s.replace(old,new))
    sub('standard_kernel.h','module_param(ordinary_cold_policy,uint,0400);',
        '''module_param(ordinary_cold_policy,uint,0400);
static bool ordinary_capture_window;
module_param(ordinary_capture_window,bool,0400);''')
    sub('standard_kernel.h','if(ordinary_cold_policy>2||(ordinary_cold_policy&&!ordinary_scatter_epochs))',
        'if(ordinary_cold_policy>2||((ordinary_cold_policy||ordinary_capture_window)&&!ordinary_scatter_epochs))')
    sub('vfs.c','    u64 log_ns,log_pages,log_batches;',
        '    u64 log_ns,log_pages,log_batches;\n    u64 capture_windows,capture_pages;')
    f='direct_capture_kernel.h'
    # Extract the existing authoritative folio -> bh locked copy unchanged.
    path=out/f;s=path.read_text()
    start=s.index('        f=bh->b_folio;');stop=s.index('        if(rc)return rc;',start)
    core=s[start:stop]
    assert core.count('brelse(bh);')==2
    core=core.replace('brelse(bh);','')
    sub(f,'        struct buffer_head *bh=sb_bread(sb,index);struct folio *f;int rc=-EUCLEAN;\n        if(!bh)return -EIO;\n'+s[start:stop],
        '''        struct buffer_head *bh;int rc;
        if(ordinary_capture_window&&!inner&&count>=4*4096){
            unsigned int pages=min_t(size_t,32,count/4096);
            rc=direct_capture_read_pages(sb,index,pages,out);
            if(rc)return rc;
            n=(size_t)pages*4096;
        }else{
            bh=sb_bread(sb,index);if(!bh)return -EIO;
            rc=direct_capture_copy(sb,mapping,bh,index,inner,n,out);brelse(bh);
        }
''')
    defn='int rntfs_direct_locked_read(void *ctx,u64 off,u8 *out,size_t count)\n{'
    sub(f,defn,'''static int direct_capture_copy(struct super_block *sb,struct address_space *mapping,
    struct buffer_head *bh,pgoff_t index,size_t inner,size_t n,u8 *out)
{
    struct folio *f;int rc=-EUCLEAN;
'''+core+'''    return rc;
}
/* Only a wholly validated contiguous slice of one existing stream-read
 * request is windowed. No guessed extent, cross-stream readahead, writes
 * or persistent BH references. A failed submitted read is returned; the
 * scalar branch is NOT used to mask its error. */
static int direct_capture_read_pages(struct super_block *sb,pgoff_t first,unsigned int pages,u8 *out)
{
    struct rntfs_sb *mnt=sb->s_fs_info;struct buffer_head *bhs[32];
    unsigned int nr=0,i;int rc=0;
    if(pages<4||pages>ARRAY_SIZE(bhs))return -EUCLEAN;
    for(i=0;i<pages;i++){
        struct buffer_head *bh=sb_getblk(sb,first+i);
        if(!bh){rc=-ENOMEM;goto release;}
        bhs[nr++]=bh;
        if(bh->b_bdev!=sb->s_bdev||bh->b_blocknr!=first+i||bh->b_size!=4096||
           !buffer_mapped(bh)||buffer_dirty(bh)||buffer_write_io_error(bh)){rc=-EUCLEAN;goto release;}
    }
    bh_read_batch(pages,bhs);
    /* Observe completion of every submitted buffer even on failure. */
    for(i=0;i<pages;i++){
        wait_on_buffer(bhs[i]);
        if(!buffer_uptodate(bhs[i])||buffer_write_io_error(bhs[i]))rc=-EIO;
    }
    if(rc)goto release;
    for(i=0;i<pages;i++){
        rc=direct_capture_copy(sb,sb->s_bdev->bd_mapping,bhs[i],first+i,0,4096,out+(size_t)i*4096);
        if(rc)goto release;
    }
    mnt->capture_windows++;mnt->capture_pages+=pages;
release:
    while(nr)brelse(bhs[--nr]);
    return rc;
}
'''+defn)
    h='direct_writer_kernel.h'
    sub(h,'cold_match=%llu current_sha=', 'cold_match=%llu windows=%llu window_pages=%llu current_sha=')
    sub(h,'ordinary_cold_policy,report[12],32,digest);','ordinary_cold_policy,report[12],mnt->capture_windows,mnt->capture_pages,32,digest);')
    return {'baseline':origin,'staged':{str(p.relative_to(out)):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(out.rglob('*')) if p.is_file()}}

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',required=True,type=Path)
    print(json.dumps(stage(p.parse_args().out.absolute()),indent=2))

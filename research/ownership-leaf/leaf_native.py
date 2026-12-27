#!/usr/bin/env python3
"""Normal immutable native reader on a new private image only; no writable
index or crash testing. It never accepts a block device or external image."""
from pathlib import Path
import tempfile,sys,struct,os,subprocess as sp,random,re,shutil,hashlib
import leaf_index as li
Q=Path(__file__).resolve().parent
sys.path.insert(0,str(Q.parent/'ownership-range'))
import range_gate as rg
def main():
    k=Path(os.environ['RK_SWAP_MODULES']).resolve();rng=random.Random(631)
    with tempfile.TemporaryDirectory(prefix='rntfs-private-leaf-ro-') as name:
        t=Path(name);img=t/'fresh.img';d=t/'src';d.mkdir()
        with img.open('xb') as f:f.truncate(128<<20)
        nt=rg.nt;nt.cli('mkntfs','-F','-q','-Q','-s','512','-c','4096','-L','ROADLEAF',str(img))
        pages=[rng.randbytes(li.B) for _ in range(li.N)];ix=li.Index([li.crc(z) for z in pages])
        for i in range(96):
            ch={}
            for v in rng.sample(range(li.N),2):pages[v]=rng.randbytes(li.B);ch[v]=li.crc(pages[v])
            ix.publish(ch)
        s=ix.current;blob=s.encode();header=bytearray(li.B);header[:len(blob)]=blob
        header[-4:]=struct.pack('<I',li.crc(header[:-4]))
        control=bytes(header)+b''.join(ix.storage.get((j,b),bytes(li.B)) for j in range(4) for b in range(2))
        target=b''.join(pages)
        def add(fname,val):
            p=t/fname;p.write_bytes(val);nt.cli('ntfscp','-q',str(img),str(p),'/'+fname)
            return int(re.search(rb'Dumping Inode (\d+)',nt.cli('ntfsinfo','-F','/'+fname,str(img)))[1])
        a=add('stream.bin',target);b=add('leaf-index.bin',control);assert a!=b
        raw=img.read_bytes();m0=nt.get(raw,48,'Q')*li.B;mr=nt.data(nt.rec_decode(raw[m0:m0+1024],512))[3]
        def seq(i):
            p=nt.mapstart(mr,i*1024,1024,li.B);return nt.get(nt.rec_decode(raw[p:p+1024],512),16,'H')
        assert nt.cli('ntfscat',str(img),'/stream.bin')==target and nt.cli('ntfscat',str(img),'/leaf-index.bin')==control
        for p in (src for mask in ('*.rs','Makefile','vfs.c') for src in Q.parent.parent.glob(mask)):shutil.copyfile(p,d/p.name)
        shutil.copyfile(Q/'leaf_reader.h',d/'leaf_reader.h')
        (d/'leaf_fixture.h').write_text(f'#define LF_TARGET_INO {a}ULL\n#define LF_TARGET_SEQ {seq(a)}u\n#define LF_META_INO {b}ULL\n#define LF_META_SEQ {seq(b)}u\n#define LF_EPOCH {s.epoch}ULL\n')
        p=d/'vfs.c';code=p.read_text();code=rg.replace1(code,'#define RNTFS_NAME "rustntfs"','#include "leaf_fixture.h"\n#define RNTFS_NAME "rustntfs"')
        code=rg.replace1(code,'struct rntfs_sb {','struct rntfs_sb {\n    __le32 *lf_table;atomic64_t lf_checked;')
        anchor='static ssize_t rntfs_read_iter(struct kiocb *iocb, struct iov_iter *to)\n{'
        code=rg.replace1(code,anchor,'#include "leaf_reader.h"\n'+anchor+'\n    if(file_inode(iocb->ki_filp)->i_ino==LF_TARGET_INO)return lf_read(iocb,to);')
        # No read method can silently bypass the checksum contract for target.
        code=rg.replace1(code,'\t.splice_read = rntfs_splice_read,','\t.splice_read = NULL,')
        code=rg.replace1(code,'\t.mmap_prepare = rntfs_mmap_prepare,','\t.mmap_prepare = NULL,')
        code=rg.replace1(code,'\tset_default_d_op(sb, &rntfs_dops);','\trc=lf_load(sb);if(rc)goto fail;\n\tset_default_d_op(sb, &rntfs_dops);')
        assert code.count('kfree(mount);')==2
        code=code.replace('kfree(mount);','if(mount){if(mount->lf_table)pr_info("LEAF_END verified_pages=%lld\\n",atomic64_read(&mount->lf_checked));kvfree(mount->lf_table);}\n\tkfree(mount);')
        p.write_text(code);ko=rg.base.build(d,k)
        src=(Q.parent/'ownership-swap'/'guest_native_init.c').read_text()
        src=src.replace('module("/nls_utf8.ko");module("/ntfs3.ko");','module("/rust_ntfs.ko");').replace('"/mnt","ntfs3"','"/mnt","rustntfs"').replace('"iocharset=utf8"','NULL').replace('SWAP_NTFS3_READONLY=','SWAP_GUEST=')
        src=src.replace('same("/mnt/lab-reserved.bin","/scratch-expected");','''{
          unsigned char a[6000],b[6000];int f=open("/mnt/stream.bin",O_RDONLY),g=open("/target-expected",O_RDONLY);
          check(f>=0&&g>=0,"offset open");
          check(pread(f,a,sizeof(a),4090)==sizeof(a)&&pread(g,b,sizeof(b),4090)==sizeof(b)&&!memcmp(a,b,sizeof(a)),"unaligned three-page verified read");
          check(pread(f,a,20,16777210)==6&&pread(g,b,20,16777210)==6&&!memcmp(a,b,6),"verified final short read");
          check(pread(f,a,20,16777216)==0,"exact EOF");close(f);close(g);
        }''')
        bsrc=(rg.HERE/'range_bench_init.c').read_text()
        io=bsrc[bsrc.index('struct io{'):bsrc.index('int main(',bsrc.index('struct io{'))]
        # Only stats reader: avoid guest-specific benchmark helpers.
        io=io[:io.index('static void ctl(')].replace('ck(','check(')
        src=src.replace('int main(void) {',io+'\nint main(void) {')
        src=src.replace('  module("/rust_ntfs.ko");','  check(!mount("proc","/proc","proc",0,NULL),"proc");module("/rust_ntfs.ko");struct io pre=used();')
        src=src.replace('  same("/mnt/stream.bin","/target-expected");','  struct io mounted=used();\n  same("/mnt/stream.bin","/target-expected");')
        src=src.replace('  check(!umount("/mnt"),','  struct io final=used();printf("LEAF_BLOCKS mount_rd=%llu actual_reads_rd=%llu mount_wr=%llu\\n",mounted.rd-pre.rd,final.rd-mounted.rd,mounted.wr-pre.wr);\n  check(!umount("/mnt"),')
        def run_one(only_partial):
            exe=t/'reader';c=t/'reader.c'
            # One entirely new guest performs ONLY the four selected page
            # checks; another verifies the full native target as well.
            code=src.replace('same("/mnt/stream.bin","/target-expected");','' if only_partial else 'same("/mnt/stream.bin","/target-expected");')
            c.write_text(code);sp.run(['cc','-static','-O2','-Wall','-Wextra','-Werror','-Wno-unused-function',c,'-o',exe],check=True)
            ent=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('rust_ntfs.ko',0o100400,ko,0,0),('init',0o100755,exe.read_bytes(),0,0),('target-expected',0o100400,target,0,0)]
            rd=t/'init.cpio';rd.write_bytes(rg.base.newc(ent));log=rg.base.runvm(k,img,rd,readonly=True)
            assert f'LEAF_COLD index_bytes=20480 target_data_bytes=0 overlay={len(s.overlay)} epoch=96' in log
            assert f'LEAF_END verified_pages={4 if only_partial else 4100}\r' in log and img.read_bytes()==raw
            print('LEAF_READ_MODE', 'partial-only' if only_partial else 'full-and-partial', flush=True)
        if path:=os.getenv('LEAF_TIMING_LOCK'):
            import fcntl
            with open(path,'a') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX);run_one(True);run_one(False)
        else:run_one(True);run_one(False)
        print('LEAF_RO_GUEST_PASS: independent cold partial/full readers; verified 4 and 4100 pages; no writable-profile claim')
if __name__=='__main__':main()

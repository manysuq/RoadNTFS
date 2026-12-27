#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Ordinary fixed-home compatibility test, using RoadNTFS's *existing generic*
redo ring on a disposable CLONE of the frozen authorized synthetic NTFS fixture.
Not v6 selector interoperability: never layer two active journals or assume a
synthetic offline exchange history contains a durable current-generation tag.
No host devices or mounts. Retains the complete frozen fixture untouched."""
from pathlib import Path
import hashlib,os,re,sys,json,shutil,stat,subprocess as sp,tempfile
import compact_native_probe as cv
P=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(P/'research/ownership-typed'));import ledger_gate as t
g=t.base
B=4096
def main(image,mf):
    m=json.loads(mf.read_text());assert m['sha256']=='92218ebf678e429723a601e9257415bee335e7d3abf568a5777ba37a7b6883f3' and os.geteuid()!=0 and __debug__
    witness=cv.inspect(image,mf); assert witness['actual_slot_map'][1]==3000
    k=Path(os.environ['RK_SWAP_MODULES']).resolve()
    with tempfile.TemporaryDirectory(prefix='rntfs-generic-pool-') as name:
        d=Path(name);img=d/'copy.img';shutil.copyfile(image,img)
        assert img.stat().st_nlink==1 and img.is_file() and not img.is_symlink() and img.stat().st_size==128<<20
        journal=d/'private-journal';journal.write_bytes(bytes((2+18+4096)*B))
        nt=cv.nt;nt.cli('ntfscp','-q',str(img),str(journal),'/.rustntfs-journal')
        # Snapshot AFTER the independent tooling has allocated the ordinary
        # empty 16-MiB DATA arena. Every later changed sector must lie either in the
        # validated journal or within one of the expressly written target pages.
        before=img.read_bytes();misc=nt.cli('ntfscat',str(img),'/$Bitmap')
        mft_base=nt.get(before,48,'Q')*B; mft=nt.data(nt.rec_decode(before[mft_base:mft_base+1024],512))[3]
        ji=int(re.search(rb'Dumping Inode (\d+)',nt.cli('ntfsinfo','-F','/.rustntfs-journal',str(img)))[1])
        jo=nt.mapstart(mft,ji*1024,1024,B);jr=nt.data(nt.rec_decode(before[jo:jo+1024],512))[3]
        assert len(jr)==1 and jr[0][2]*B==journal.stat().st_size
        orig=nt.cli('ntfscat',str(img),'/stream.bin');res=nt.cli('ntfscat',str(img),'/lab-reserved.bin')
        assert hashlib.sha256(orig).hexdigest()==m['target_sha256'] and hashlib.sha256(res).hexdigest()==m['reserve_sha256']
        # Includes three crossings to/from a live compact slot and a repeated
        # page. The fallback never writes complement contents or native FILE.
        edits=[(16,3),(499,3),(2999,4),(4000,2),(17,1)]
        target=bytearray(orig);flat={v+i:l+i for v,l,n in m['target_runs'] for i in range(n)}
        allowed=set()
        for tag,(v,n) in enumerate(edits,1):
            for page in range(v,v+n):
                allowed.add(flat[page]);target[page*B:(page+1)*B]=bytes((j*23+page*19+tag*7)&255 for j in range(B))
        src=d/'src';src.mkdir()
        for f in P.iterdir():
            if f.is_file() and (f.suffix in ('.rs','.h','.c') or f.name=='Makefile'):shutil.copyfile(f,src/f.name)
        ko=g.build(src,k)
        s=(P/'research/ownership-swap/guest_native_init.c').read_text().replace('st.st_size==16777216&&','st.st_size>0&&st.st_size%65536==0&&').replace('for(int j=0;j<256;j++)','for(int j=0;j<st.st_size/65536;j++)')
        c=d/'stock.c';c.write_text(s);native=d/'native';sp.run(['cc','-static','-O2','-Wall','-Werror',c,'-o',native],check=True)
        s=s[:s.index('  module("/nls_utf8.ko");')]+r'''  module("/rust_ntfs.ko");
  int writer=access("/write",F_OK)==0;
  check(!mount("/dev/vda","/mnt","rustntfs",MS_NOSUID|MS_NODEV|MS_NOATIME,writer?"experimental_redo_async_init,experimental_redo_epoch,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_packed,experimental_redo_buffered,experimental_redo_buffered_arena":"experimental_redo_async,experimental_redo_epoch,experimental_redo_commit_fence,experimental_redo_batch_payload,experimental_redo_packed,experimental_redo_buffered,experimental_redo_buffered_arena"),"generic redo mount");
  if(writer){
    int fd=open("/mnt/stream.bin",O_RDWR);check(fd>=0,"target fd");
    const unsigned edits[][2]={{16,3},{499,3},{2999,4},{4000,2},{17,1}};unsigned char z[4*4096];
    for(unsigned q=0;q<5;q++){unsigned v=edits[q][0],n=edits[q][1];for(unsigned j=0;j<n*4096;j++)z[j]=(unsigned char)((j%4096)*23+(v+j/4096)*19+(q+1)*7);
      check(pwrite(fd,z,n*4096,(off_t)v*4096)==(ssize_t)(n*4096),"generic mapped pwrite");check(!fsync(fd),"durable generic sync");}
    check(!syncfs(fd),"generic clean handoff");close(fd);
  }
  same("/mnt/stream.bin","/target-expected");same("/mnt/lab-reserved.bin","/scratch-expected");
  check(!umount("/mnt"),"ordinary generic unmount");printf("GENERIC_POOL mode=%s pass\\n",writer?"write":"cold");stop(1);
}
'''
        srcfile=d/'guest.c';srcfile.write_text(s);exe=d/'guest';sp.run(['cc','-static','-O2','-Wall','-Werror',srcfile,'-o',exe],check=True)
        ents=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('init',0o100755,exe.read_bytes(),0,0),('rust_ntfs.ko',0o100400,ko,0,0),('target-expected',0o100400,bytes(target),0,0),('scratch-expected',0o100400,res,0,0)]
        rd=d/'generic.gz';rd.write_bytes(t.newc(ents+[('write',0o100400,b'1',0,0)]));g.runvm(k,img,rd)
        raw=img.read_bytes();jpages=set(range(jr[0][1],jr[0][1]+jr[0][2]));changed={i//B for i in range(0,len(raw),B) if before[i:i+B]!=raw[i:i+B]}
        assert allowed <= changed <= allowed|jpages
        assert nt.cli('ntfscat',str(img),'/$Bitmap')==misc and nt.cli('ntfscat',str(img),'/stream.bin')==target and nt.cli('ntfscat',str(img),'/lab-reserved.bin')==res
        rd.write_bytes(t.newc(ents));g.runvm(k,img,rd);assert img.read_bytes()==raw
        native_rd=t.native_init(d,k,native.read_bytes(),[bytes(target),res]);g.runvm(k,img,native_rd,readonly=True)
        assert img.read_bytes()==raw and hashlib.sha256(image.read_bytes()).hexdigest()==m['sha256']
        print('GENERIC_COMPACT_RESULT',json.dumps(dict(writes=len(edits),target_pages=len(allowed),changed_wal_pages=len(changed-allowed),native_target_sha256=hashlib.sha256(target).hexdigest(),native_reserve_sha256=hashlib.sha256(res).hexdigest(),stock_read_only=True,cold_unchanged=True,existing_generic_wal_only=True,standalone_journal_bytes=journal.stat().st_size)),flush=True)
if __name__=='__main__':main(Path(sys.argv[1]),Path(sys.argv[2]))

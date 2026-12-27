#!/usr/bin/env python3
"""Positive clean-root enrollment lookup; no volume path input or automount."""
from pathlib import Path
import tempfile,sys,hashlib,os,struct
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D.parent/'ownership-origin-enrollment'))
import enroll as e
R=e.R;rg=e.rg;nt=rg.nt;B=e.B
def setup(dst):
 e.setup(dst)
 p=dst/'guest_swap_kernel.h';s=p.read_text()
 # The preexisting seed header is included by name; replace the profile parser
 # in that header leaving the original bounds/owner/geometry checks intact.
 files=[z for z in dst.glob('*.h') if 'static int __init en_load(void)' in z.read_text()];assert len(files)==1
 ep=files[0];b=ep.read_text().replace('static struct {','struct en_state {',1).replace('} en __ro_after_init;','};\nstatic struct en_state en;')
 a=b.index('static int __init en_load(void)');i=b.index('    if(memcmp(p,"RNFGEN01",8)',a);j=b.index('out:kvfree(p);',i)
 parse=b[i:j].replace('en.','dst->');prefix=b[:a]
 ep.write_text(prefix+'''static int en_parse(struct en_state *dst,const u8 *p)
{
 struct {u64 off,len;} ranges[8];unsigned int i,j,nr=0;int rc=-EINVAL;
'''+parse+'out:return rc;\n}\n')
 p=dst/'vfs.c';s=p.read_text();z=s.index('static int rntfs_fill_super(');s=s[:z]+(D/'discovery.h').read_text()+'\n'+s[z:];s=R(s,'\trc = rntfs_setup_journal(sb, mount, fc->fs_private);','    rc=en_native_bind(sb,&root_info);if(rc)goto fail;\n\trc = rntfs_setup_journal(sb, mount, fc->fs_private);');p.write_text(s)
def prepare(t,split,v,res,shape):
 f=e.fg.generate(t,split,v,res,fragment_profile=shape);p=e.profile(f)
 assert len(p)<6*B
 img=f['image'];before=nt.cli('ntfscat',str(img),'/lab-control.bin')
 off=16*B;assert len(before)==22*B and before[off:off+len(p)]==bytes(len(p))
 with img.open('r+b')as fp:
  fp.seek(f['ranges'][2]+off);fp.write(p);fp.flush();os.fsync(fp.fileno())
 assert nt.cli('ntfscat',str(img),'/lab-control.bin')==before[:off]+p+before[off+len(p):]
 return f
def main():
 k=Path(os.environ['RK_SWAP_MODULES']);hsh=[]
 with tempfile.TemporaryDirectory(prefix='rntfs-private-root-discovery-')as tmp:
  dst=Path(tmp)/'src';setup(dst);ko=rg.base.build(dst,k);digest=hashlib.sha256(ko).hexdigest()
  def init(t,f,compiled,exe,original):
   assert compiled is ko;p=e.profile(f);pin=hashlib.sha256(p).digest();hsh.append(pin.hex())
   entries=[('dev',0o40755,b'',0,0),('dev/console',0o20600,b'',5,1),('mnt',0o40755,b'',0,0),('proc',0o40755,b'',0,0),('init',0o100755,exe,0,0),('rust_ntfs.ko',0o100400,ko,0,0),('roadntfs-test-pin',0o100400,pin,0,0),('expected-0',0o100400,original,0,0)]
   rd=t/'root-on-volume.gz';rd.write_bytes(rg.typed.newc(entries));return rd
  for split,shape in [(False,0),(True,1)]:e.normal.main(split,module=ko,init=init,fragment_profile=shape,prepare=prepare,lookup=True)
  assert len(set(hsh))==2;print('CLEAN_NATIVE_DISCOVERY_PASS',digest,*hsh,flush=True)
if __name__=='__main__':main()

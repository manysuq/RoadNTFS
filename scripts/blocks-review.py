#!/usr/bin/env python3
import pathlib,tempfile,re,struct,importlib.util,argparse
import run as vm
spec=importlib.util.spec_from_file_location('at',pathlib.Path(__file__).with_name('attrlist-test.py'));at=importlib.util.module_from_spec(spec);spec.loader.exec_module(at)
def oracle(p,path):
    with p.open('rb') as f:boot=f.read(512)
    cluster=struct.unpack_from('<H',boot,11)[0]*boot[13];text=vm.run('ntfscluster','-F',path,p,capture_output=True,text=True).stdout
    chunks=re.findall(r'0x80 - non-resident[^\n]*\n([\s\S]*?)(?=\n\s*0x[0-9a-f]+ -|\Z)',text)
    if not chunks:
        assert '0x80 - resident' in text;return 0
    pairs=[tuple(map(int,m)) for chunk in chunks for m in re.findall(r'^\s*(\d+)\s+(-?\d+)\s+(\d+)\s*$',chunk,re.M)]
    assert pairs;return sum(n for v,l,n in pairs if l>=0)*cluster//512

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--historical-resident-roundup',action='store_true');args=ap.parse_args()
    vm.os.chdir(vm.ROOT);vm.TMP.mkdir(exist_ok=True);vm.IMAGES.mkdir(exist_ok=True);vm.simple();vm.complex_images();vm.run('make','-j2')
    with tempfile.TemporaryDirectory(prefix='blocks-review-',dir=vm.TMP) as path:
        d=pathlib.Path(path);p=d/'compressed.img';vm.exclusive(p,size=64*1024**2);vm.run('mkntfs','-F','-Q','-C','-s','512','-c','4096',p)
        x=0x12345678;r=bytearray()
        for _ in range(65536):x=(x^(x<<13))&0xffffffff;x^=x>>17;x=(x^(x<<5))&0xffffffff;r.append(x&255)
        payload=d/'payload';vm.exclusive(payload,data=b'A'*65536+bytes(range(256))*256+bytes(65536)+r);vm.run('ntfscp','-f',p,payload,'/compressed.bin');vm.run('ntfscp','-f',p,vm.IMAGES/'hello.txt','/tiny.txt')
        seed=d/'listed-seed.img';vm.exclusive(seed,size=64*1024**2);vm.run('mkntfs','-F','-Q','-C','-s','512','-c','4096',seed);vm.run('ntfscp','-f',seed,vm.IMAGES/'large.bin','/large.bin');listed=d/'listed.img';at.build(seed,listed,'compressed')
        paths=[vm.IMAGES/'good.img',vm.IMAGES/'complex.img',vm.IMAGES/'sparse-real.img',p,listed];names=[['/hello.txt','/large.bin'],['/fragment.bin','/bench.bin'],['/sparse.bin'],['/compressed.bin','/tiny.txt'],['/large.bin']]
        expected={(f'/dev/vd{chr(97+i)}','/mnt'+name):oracle(img,name) for i,(img,files) in enumerate(zip(paths,names)) for name in files};print('RAW_BLOCK_ORACLE',expected)
        before=[vm.sha(p) for p in paths];log=d/'guest.log';vm.qemu(vm.initramfs('blocks-review',d),paths,log);assert 'BLOCKS_REVIEW=PASS' in log.read_text() and [vm.sha(p) for p in paths]==before
        for line in log.read_text().splitlines():
            if not line.startswith('BLOCKS '):continue
            v=dict(x.split('=',1) for x in line.split()[1:]);want=expected[(v['dev'],v['path'])];got=int(v['blocks']);print('ORACLE_COMPARE',v['fs'],v['dev'],v['path'],got,want)
            if v['fs']=='rustntfs' and want==0 and args.historical_resident_roundup:assert got==(int(v['size'])+511)//512
            else:assert got==want,(v,want)
        vm.persist(log,'blocks-review')
if __name__=='__main__':main()

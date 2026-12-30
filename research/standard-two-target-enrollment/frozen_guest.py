#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Only a stock kernel and an unprivileged report-only userspace verifier.
No experimental module, mount option, writer, block device on the host,
or recovery of a dirty image. Caller supplies already verified stock
kernel, module, QEMU, native fixture directory and compiler.
"""
import argparse,gzip,hashlib,json,os,re,shutil,stat,subprocess
from pathlib import Path
import stage

H=Path(__file__).resolve().parent
def sha(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def regular(p):
    s=p.lstat()
    if not stat.S_ISREG(s.st_mode) or s.st_nlink!=1:raise ValueError('single regular fixture required')
    return s
def main():
    a=argparse.ArgumentParser()
    for n in ('out','fixture','kernel','ntfs3','rustc','qemu','qemu-data','bios','busybox','cpio'):
        a.add_argument('--'+n,type=Path,required=True)
    a.add_argument('--qemu-libs',type=Path)
    p=a.parse_args();out=p.out.absolute();out.mkdir(mode=0o700,parents=False,exist_ok=False)
    d=p.fixture.absolute();image=d/'fixture.ntfs';seed=d/'seed';manifest=json.loads((d/'expected.json').read_text())
    assert regular(image).st_size==128*1024*1024 and 0<regular(seed).st_size<=32*1024*1024
    for k in ('image_sha','seed_sha','enrollment_sha'):assert re.fullmatch('[0-9a-f]{64}',manifest[k])
    before=sha(image);assert before==manifest['image_sha'] and sha(seed)==manifest['seed_sha']
    tree=out/'stage';stage.stage(tree)
    source=tree/'parser.rs';source.write_text(source.read_text()+'\n'+(H/'frozen_ro.rs').read_text())
    root=out/'root'
    for name in ('dev','proc','sys','mnt','bin','usr/bin'):(root/name).mkdir(parents=True,exist_ok=True)
    frozen=root/'frozen-ro'
    subprocess.run([p.rustc.resolve(),'-Awarnings','--edition','2021','-O','-C','target-feature=+crt-static',
        '--cfg','st2_snapshot','--cfg','st2_qemu_guest',source,'-o',frozen],check=True)
    symbols={line.split()[-1] for line in subprocess.check_output(['nm','--defined-only',frozen],text=True).splitlines() if line.split()}
    assert 'rntfs_st2_verify_ro' in symbols and not any('rntfs_st2_'+n in symbols for n in ('init','release','prepare','map','borrow','offer'))
    header=out/'fixture_pins.h'
    header.write_text('#define FIXTURE_SEED_SHA "'+manifest['seed_sha']+'"\n#define FIXTURE_ENROLLMENT_SHA "'+manifest['enrollment_sha']+'"\n')
    subprocess.run(['cc','-O2','-Wall','-Wextra','-Werror','-static','-I'+str(out),str(H/'frozen_guest_init.c'),'-o',str(root/'init')],check=True)
    shutil.copyfile(seed,root/'seed');(root/'seed').chmod(0o444)
    shutil.copy2(p.busybox,root/'bin/busybox');(root/'usr/bin/sha256sum').symlink_to('/bin/busybox')
    if p.ntfs3.name.endswith('.ko.zst'):
        with (root/'ntfs3.ko').open('xb') as f:subprocess.run(['zstd','-dc',p.ntfs3],stdout=f,check=True)
    else:shutil.copyfile(p.ntfs3,root/'ntfs3.ko')
    env=os.environ.copy()
    if p.qemu_libs:env['LD_LIBRARY_PATH']=str(p.qemu_libs.resolve())
    names=subprocess.check_output(['find','.','-print0'],cwd=root)
    with gzip.open(out/'guest.cpio.gz','wb',compresslevel=1) as zipped:
        result=subprocess.run([p.cpio.resolve(),'--null','-o','-H','newc','--owner=0:0'],cwd=root,input=names,stdout=subprocess.PIPE,check=True,env=env)
        zipped.write(result.stdout)
    # Regular image only, never raw host /dev; QEMU presents a physically
    # read-only synthetic virtio device with the specified sector geometry.
    q=[str(p.qemu.resolve()),'-L',str(p.qemu_data.resolve()),'-bios',str(p.bios.resolve()),'-machine','q35,accel=tcg',
       '-cpu','max','-smp','2','-m','768','-nic','none','-vga','none','-nographic','-no-reboot',
       '-kernel',str(p.kernel.resolve()),'-initrd',str(out/'guest.cpio.gz'),
       '-append','console=ttyS0 rdinit=/init panic=-1 roadntfs_frozen_ro=1',
       '-drive',f'file={image},format=raw,if=none,id=ntfs,readonly=on',
       '-device','virtio-blk-pci,drive=ntfs,logical_block_size=512,physical_block_size=4096']
    assert ',' not in str(image) and regular(image).st_size==134217728
    log=out/'guest.serial'
    try:
        with log.open('xb') as f:subprocess.run(q,stdout=f,stderr=subprocess.STDOUT,env=env,timeout=120,check=True)
    finally:
        after=sha(image);assert after==before,'synthetic image changed'
    text=log.read_text(errors='replace')
    assert 'FROZEN_RO_GUEST_BEGIN ro=1 ' in text and 'FROZEN_RO_GUEST_VERIFIER_OK' in text
    assert 'FROZEN_RO_GUEST_STOCK_REOPEN_OK ro=1 files=3 payload_bytes=24576' in text
    reports=[json.loads(line)for line in text.splitlines() if line.startswith('{"groups":')]
    assert len(reports)==1;report=reports[0]
    assert all(report[k]==v for k,v in manifest['report'].items())
    assert report['captured_bytes']==report['groups']*4096 and report['verified_groups']==report['groups']
    assert not any(report[k]for k in ('out_of_set','forbidden_callback','hash_unknown'))
    print(json.dumps(dict(report=report,image_sha_before=before,image_sha_after=after,
        stock_ro_reopen=True,experimental_module_loaded=False),sort_keys=True,indent=2))
if __name__=='__main__':main()


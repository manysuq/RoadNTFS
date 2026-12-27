#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Export a standalone, hash-checked external kernel-module source tree.
No image, mount, device, generator-chain import, package install or network."""
from pathlib import Path
import argparse,hashlib,os,re,shutil,subprocess,tempfile
D=Path(__file__).resolve().parent;ROOT=D.parent.parent
KBUILD='obj-m := rust_ntfs.o\nrust_ntfs-y := vfs.o parser.o\n'
def as_hash(b):return hashlib.sha256(b).hexdigest()
M=dict()
for line in (D/'source.sha256').read_text().splitlines():
 m=re.fullmatch(r'([a-f0-9]{64})  ([a-z0-9_]+\.(?:rs|c|h))',line)
 if not m or m[2]in M:raise SystemExit('invalid source manifest')
 M[m[2]]=m[1]
def check(out):
 if out.is_symlink()or not out.is_dir():raise SystemExit('not an ordinary stage directory')
 for n,h in M.items():
  p=out/n
  if p.is_symlink()or not p.is_file()or as_hash(p.read_bytes())!=h:raise SystemExit('missing or changed staged source: '+n)
 if (out/'Kbuild').is_symlink()or (out/'Kbuild').read_text()!=KBUILD:raise SystemExit('Kbuild differs')
 for p in out.iterdir():
  if p.suffix in('.rs','.c','.h') and not p.name.endswith('.mod.c')and p.name not in M:raise SystemExit('unexpected source: '+p.name)
def main():
 a=argparse.ArgumentParser(description=__doc__);a.add_argument('--out',required=True,type=Path);a.add_argument('--verify-only',action='store_true');args=a.parse_args();out=args.out.absolute()
 if out.exists()or out.is_symlink()or args.verify_only:check(out);print('verified existing source tree:',out);return
 out.parent.mkdir(parents=True,exist_ok=True)
 with tempfile.TemporaryDirectory(prefix='.roadntfs-v4-',dir=out.parent)as tmp:
  stage=Path(tmp)/'src';stage.mkdir()
  for n in M:
   old=ROOT/n
   if old.is_file()and not old.is_symlink():shutil.copyfile(old,stage/n)
  subprocess.run(['patch','--batch','--forward','--fuzz=0','-s','-p1','-i',str(D/'native-v4.patch')],cwd=stage,check=True)
  (stage/'Kbuild').write_text(KBUILD);check(stage)
  # Never replace an unrelated file or existing directory.
  out.mkdir(mode=0o700);os.rename(stage,out)
 print('staged',len(M),'verified source units:',out)
if __name__=='__main__':main()

import concurrent.futures as cf, hashlib,json,os,pathlib,subprocess,sys,datetime
H=pathlib.Path.cwd(); C=H/'cache'; C.mkdir(exist_ok=True)
manifest=json.loads((H/'source/research/standard-session-fast/browser-verified-full.json').read_text())
pinned=json.loads((H/'source/research/standard-data-bitmap-plan/toolchain-verified.json').read_text())
name_by_file={info['FILENAME']:name for name,info in pinned['packages'].items()}
name_by_file.update({f:'linux-headers' if f.startswith('linux-headers-') else 'linux' for f in pinned['kernel_packages']})
key=manifest['keyring']; name_by_file[key['package']]='archlinux-keyring'
packages=manifest['packages']; assert len(packages)==151 and sum(x['bytes'] for x in packages)==630305412
assert set(name_by_file)=={x['filename'] for x in packages}|{key['package']}
def sha(p):
    with open(p,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def get(f,expected=None,size=None):
    pkg=f[:-4] if f.endswith('.sig') else f
    n=name_by_file[pkg]; u=f'https://archive.archlinux.org/packages/{n[0]}/{n}/{f}'
    dest=C/f
    if not dest.exists():
        t=C/(f+'.part')
        subprocess.run(['curl','-fsSL','--connect-timeout','20','--max-time','360','--retry','2','--retry-delay','2','--output',str(t),u],check=True)
        if expected:assert sha(t)==expected,(f,'SHA mismatch')
        if size:assert t.stat().st_size==size,(f,'size mismatch')
        t.rename(dest)
    if expected:assert sha(dest)==expected,(f,'SHA mismatch')
    if size:assert dest.stat().st_size==size,(f,'size mismatch')
    return dest
keyfile=get(key['package'],key['sha256']);keysig=get(key['package']+'.sig')
gpg=H/'gpg';gpg.mkdir(mode=0o700,exist_ok=True)
armored=H/'pinned-archlinux.asc';kr=H/'pinned-archlinux-binary.gpg'
with open(armored,'wb')as f: subprocess.run(['tar','--zstd','-xOf',keyfile,'usr/share/pacman/keyrings/archlinux.gpg'],stdout=f,check=True)
with open(kr,'wb')as f: subprocess.run(['gpg','--no-options','--batch','--dearmor','--output','-',str(armored)],stdout=f,check=True)
def verify(pkg,sig,expected_subkey,expected_primary):
    p=subprocess.run(['gpg','--no-options','--batch','--homedir',str(gpg),'--no-default-keyring','--keyring',str(kr),'--status-fd=1','--verify',str(sig),str(pkg)],capture_output=True,text=True)
    val=[l.split()[2:]for l in p.stdout.splitlines() if l.startswith('[GNUPG:] VALIDSIG ')]
    assert p.returncode==0 and len(val)==1 and val[0][0]==expected_subkey and val[0][-1]==expected_primary,(pkg.name,p.returncode,p.stdout[-1000:],p.stderr[-1000:])
    return val[0]
verify(keyfile,keysig,key['signing_subkey'],key['primary_key'])
def download(entry):
    f=entry['filename']; pkg=get(f,entry['sha256'],entry['bytes']);sig=get(f+'.sig')
    val=verify(pkg,sig,entry['validsig'][0],entry['validsig'][-1])
    print('SIGNED',f,entry['bytes'],flush=True)
    return dict(filename=f,sha256=entry['sha256'],bytes=entry['bytes'],validsig=val)
verified=[]
with cf.ThreadPoolExecutor(max_workers=8)as ex:
    for done in cf.as_completed([ex.submit(download,x) for x in packages]):verified.append(done.result())
assert len(verified)==151
out=dict(verified_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),keyring=key,packages=sorted(verified,key=lambda x:x['filename']),count=len(verified),total_bytes=sum(x['bytes']for x in verified))
(H/'verified.json').write_text(json.dumps(out,indent=2)+'\n')
root=H/'archroot';root.mkdir(exist_ok=True)
# Extract all verified signed packages; never execute install/lifecycle scripts.
for entry in sorted(verified,key=lambda x:x['filename']):
    subprocess.run(['tar','--zstd','-xf',str(C/entry['filename']),'--no-same-owner','--no-overwrite-dir','--exclude=.PKGINFO','--exclude=.BUILDINFO','--exclude=.MTREE','--exclude=.INSTALL','--exclude=.CHANGELOG','-C',str(root)],check=True)
print('SIGNED_LAB_PASS',len(verified),out['total_bytes'],flush=True)

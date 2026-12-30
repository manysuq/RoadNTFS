#!/usr/bin/env python3
"""Single-session, local-only NBD capture for a generated SI-only regular file.

Scope: public NBD fixed-newstyle protocol, simple replies; no real device,
multi-conn, discard, write-zeroes, server network listener or fault injection.
Unknown/malformed request taints the run. Only data-file FLUSH/FUA calls fdatasync.
"""
from __future__ import annotations
import argparse, errno, fcntl, hashlib, json, os, socket, stat, struct, time
from pathlib import Path

MAGIC=0x4e42444d41474943
IHAVEOPT=0x49484156454f5054
REP_MAGIC=0x3e889045565a9
REQUEST=0x25609513
REPLY=0x67446698
FLAGS=1|4|8   # HAS_FLAGS | SEND_FLUSH | SEND_FUA
READ, WRITE, DISC, FLUSH=0,1,2,3
OPT_EXPORT_NAME, OPT_ABORT, OPT_LIST, OPT_INFO, OPT_GO=1,2,3,6,7
REP_ACK, REP_SERVER, REP_INFO, ERR_UNSUP, ERR_INVALID, ERR_UNKNOWN=1,2,3,0x80000001,0x80000003,0x80000006
NAME=b'roadntfs-si'
MAX_REQUEST=32*1024*1024
MIN_BLOCK=512
GIB=1024**3

def canonical(x): return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=True).encode()
def digest(b): return hashlib.sha256(b).hexdigest()
def exact(s,n):
    chunks=[]
    while n:
        x=s.recv(min(n,1024*1024))
        if not x: raise EOFError("short NBD stream")
        n-=len(x); chunks.append(x)
    return b''.join(chunks)
def write_all(fd,data):
    view=memoryview(data)
    while view:
        n=os.write(fd,view)
        if n<=0: raise OSError("short trace write")
        view=view[n:]
def pwrite_all(fd,data,off):
    view=memoryview(data)
    while view:
        n=os.pwrite(fd,view,off)
        if n<=0: raise OSError("short backing write")
        off+=n;view=view[n:]
def pread_all(fd,n,off):
    out=[]
    while n:
        b=os.pread(fd,min(n,4*1024*1024),off)
        if not b: raise OSError("short backing read")
        off+=len(b);n-=len(b);out.append(b)
    return b''.join(out)
def fd_digest(fd,size):
    h=hashlib.sha256()
    for off in range(0,size,4*1024*1024):
        h.update(pread_all(fd,min(4*1024*1024,size-off),off))
    return h.hexdigest()
def nofollow_regular(path,flags,size=None):
    try:
        before=os.lstat(path)
    except FileNotFoundError:
        if not (flags & os.O_CREAT and flags & os.O_EXCL):raise
        before=None
    if before is not None and (not stat.S_ISREG(before.st_mode) or before.st_uid!=os.getuid() or before.st_nlink!=1):
        raise ValueError(f"refusing path before open: {path}")
    f=os.open(path,flags|os.O_NOFOLLOW|os.O_CLOEXEC,0o600)
    st=os.fstat(f)
    if before is not None and (before.st_dev,before.st_ino)!=(st.st_dev,st.st_ino):
        os.close(f);raise ValueError("backing changed across open")
    if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_nlink!=1 or (size is not None and st.st_size!=size):
        os.close(f); raise ValueError(f"refusing non-owned/non-regular/hard-linked/wrong-capacity path: {path}")
    return f

class Trace:
    def __init__(self,dirpath,limit,minimum_free):
        self.dir=dirpath; self.payload_limit=limit;self.minimum_free=minimum_free
        self.j=nofollow_regular(dirpath/'events.jsonl',os.O_WRONLY|os.O_CREAT|os.O_EXCL)
        self.p=nofollow_regular(dirpath/'payload.bin',os.O_WRONLY|os.O_CREAT|os.O_EXCL)
        self.prev='0'*64;self.index=0;self.total=0;self.tainted=False
    def add(self,event):
        e={'event_index':self.index,'previous_sha256':self.prev,'mono_ns':time.monotonic_ns(),'wall_ns':time.time_ns(),**event}
        h=digest(canonical(e));full={**e,'event_sha256':h}
        write_all(self.j,canonical(full)+b'\n')
        self.prev=h;self.index+=1
    def reserve(self,length):
        fs=os.statvfs(self.dir)
        # Input cap includes payload; also bound event count (metadata trace space).
        if self.total+length>self.payload_limit or self.index>500000 or fs.f_bavail*fs.f_frsize < self.minimum_free+2*length+64*1024*1024:
            raise OSError(errno.ENOSPC,"capture cap / host reserve")
    def put(self,b):
        off=self.total;write_all(self.p,b);self.total+=len(b)
        return off
    def close(self):
        # Trace itself is synced only after the NBD session ends; this is NOT
        # a backing-disk persistence boundary and may not be interpreted as one.
        for f in (self.p,self.j):
            try:os.fdatasync(f)
            finally:os.close(f)

def option_reply(s,opt,typ,payload=b''):
    s.sendall(struct.pack('!QIII',REP_MAGIC,opt,typ,len(payload))+payload)

def negotiate(s,size):
    s.sendall(struct.pack('!QQH',MAGIC,IHAVEOPT,3))
    flags,=struct.unpack('!I',exact(s,4))
    if flags&~3 or not (flags&1): raise ValueError('unsupported client handshake flags')
    while True:
        magic,opt,n=struct.unpack('!QII',exact(s,16))
        if magic!=IHAVEOPT or n>65536: raise ValueError('malformed option')
        data=exact(s,n)
        if opt==OPT_ABORT:
            option_reply(s,opt,REP_ACK);return False
        if opt==OPT_LIST:
            if data:option_reply(s,opt,ERR_INVALID);continue
            option_reply(s,opt,REP_SERVER,struct.pack('!I',len(NAME))+NAME)
            option_reply(s,opt,REP_ACK)
        elif opt==OPT_EXPORT_NAME:
            if data not in (b'',NAME): raise ValueError('unknown export')
            s.sendall(struct.pack('!QH',size,FLAGS)+(b'' if flags&2 else bytes(124)))
            return True
        elif opt in (OPT_INFO,OPT_GO):
            if len(data)<6:option_reply(s,opt,ERR_INVALID);continue
            name_len,=struct.unpack_from('!I',data)
            j=4+name_len
            if j+2>len(data):option_reply(s,opt,ERR_INVALID);continue
            count,=struct.unpack_from('!H',data,j)
            if j+2+2*count!=len(data):option_reply(s,opt,ERR_INVALID);continue
            if data[4:j] not in (b'',NAME):option_reply(s,opt,ERR_UNKNOWN);continue
            asked=struct.unpack_from('!'+'H'*count,data,j+2) if count else ()
            option_reply(s,opt,REP_INFO,struct.pack('!HQH',0,size,FLAGS))
            if 1 in asked: option_reply(s,opt,REP_INFO,struct.pack('!H',1)+NAME)
            if 2 in asked: option_reply(s,opt,REP_INFO,struct.pack('!H',2)+b'Synthetic isolated metadata target')
            # GO/INFO clients are told the precise block-size constraints.
            option_reply(s,opt,REP_INFO,struct.pack('!HIII',3,MIN_BLOCK,4096,MAX_REQUEST))
            option_reply(s,opt,REP_ACK)
            if opt==OPT_GO:return True
        else:
            option_reply(s,opt,ERR_UNSUP)

def serve(s,fd,size,tr):
    if not negotiate(s,size):raise ValueError('no transmission session')
    seq=0
    while True:
        magic,flags,cmd,cookie,off,n=struct.unpack('!IHHQQI',exact(s,28))
        start=time.monotonic_ns()
        item={'kind':'request','seq':seq,'cmd':cmd,'flags':flags,'cookie':f'{cookie:016x}','offset':off,'length':n,'start_ns':start}
        payload=None;out=b'';err=0;synced=False
        try:
            if magic!=REQUEST:raise ValueError('bad request magic')
            if cmd not in (READ,WRITE,DISC,FLUSH):raise ValueError('unsupported data-affecting opcode')
            if cmd in (DISC,FLUSH):
                if off or n or flags:raise ValueError('invalid DISC/FLUSH')
            else:
                if n==0 or n>MAX_REQUEST or off%MIN_BLOCK or n%MIN_BLOCK or off>size or n>size-off:
                    raise ValueError('out-of-range/unaligned/oversize request')
                if flags & ~(1 if cmd==WRITE else 0):raise ValueError('unexpected command flags')
            if cmd==DISC:
                tr.add({**item,'errno':0,'disk_completed_ns':time.monotonic_ns(),'backing_fdatasync':False})
                return
            tr.reserve(n if cmd==WRITE else 0)
            if cmd==WRITE:
                payload=exact(s,n)
                item['payload_offset']=tr.put(payload);item['payload_sha256']=digest(payload)
                pwrite_all(fd,payload,off)
                if flags&1:os.fdatasync(fd);synced=True
            elif cmd==FLUSH:
                os.fdatasync(fd);synced=True
            else:
                out=pread_all(fd,n,off);item['read_sha256']=digest(out)
        except (ValueError,EOFError,OSError) as exc:
            tr.tainted=True;err=exc.errno if isinstance(exc,OSError) and exc.errno else (errno.EINVAL if isinstance(exc,ValueError) else errno.EIO)
            if not isinstance(err,int) or err<1:err=errno.EIO
            tr.add({**item,'errno':err,'error':str(exc),'disk_completed_ns':time.monotonic_ns(),'backing_fdatasync':synced})
            # For malformed frames and partial writes do not try to continue.
            try:s.sendall(struct.pack('!IIQ',REPLY,err,cookie));tr.add({'kind':'reply-sent','seq':seq,'errno':err})
            except OSError:pass
            raise RuntimeError(f'rejected request {seq}: {exc}') from exc
        tr.add({**item,'errno':0,'disk_completed_ns':time.monotonic_ns(),'backing_fdatasync':synced})
        s.sendall(struct.pack('!IIQ',REPLY,0,cookie)+out)
        tr.add({'kind':'reply-sent','seq':seq,'errno':0})
        seq+=1

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--root',type=Path,required=True,help='private lab directory containing only approved si-only.raw target')
    p.add_argument('--run',required=True,help='new simple run-name under root/capture')
    p.add_argument('--size',type=int,default=GIB,choices=[GIB,1024*1024])
    p.add_argument('--payload-cap',type=int,default=GIB)
    p.add_argument('--reserve-gib',type=int,default=34)
    a=p.parse_args()
    if not a.run or a.run in ('.','..') or not all(c.isalnum() or c in '-_' for c in a.run):p.error('invalid run name')
    root=a.root.resolve(strict=True)
    st=root.stat()
    if st.st_uid!=os.getuid() or not stat.S_ISDIR(st.st_mode) or st.st_mode&0o077: p.error('root must be an owned mode-0700 directory')
    if a.size==GIB and root!=Path.home()/'RoadNTFS-windows-lab':p.error('real-size run requires exact approved lab directory name')
    if a.size!=GIB and not root.name.startswith('selftest-'):p.error('small runs restricted to selftest directories')
    if not 0<a.payload_cap<=2*GIB or a.reserve_gib<33:p.error('unsafe capture cap or reserve')
    f=nofollow_regular(root/'si-only.raw',os.O_RDWR,a.size)
    fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
    parent=root/'capture';parent.mkdir(mode=0o700,exist_ok=True)
    if parent.is_symlink() or parent.stat().st_uid!=os.getuid() or parent.stat().st_mode&0o077:p.error('invalid trace parent')
    run=parent/a.run;run.mkdir(mode=0o700)
    tr=Trace(run,a.payload_cap,a.reserve_gib*GIB)
    sockpath=run/'nbd.sock'
    good=False;error=None
    try:
        tr.reserve(0)
        tr.add({'kind':'start','capacity':a.size,'initial_sha256':fd_digest(f,a.size),'block_size':MIN_BLOCK,'payload_cap':a.payload_cap,'reserve_gib':a.reserve_gib})
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as listener:
            listener.bind(str(sockpath));os.chmod(sockpath,0o600);listener.listen(1)
            with listener.accept()[0] as s:
                # The single connection is processed synchronously throughout.
                serve(s,f,a.size,tr)
        good=not tr.tainted
    except Exception as e:
        error=repr(e);tr.tainted=True
    finally:
        try:tr.add({'kind':'end','clean_disconnect':good,'tainted':tr.tainted,'error':error,'payload_total':tr.total,'final_observed_sha256':fd_digest(f,a.size)})
        finally:
            os.close(f);tr.close()
            try:sockpath.unlink()
            except FileNotFoundError:pass
    if not good:raise SystemExit(error or 'tainted capture')
if __name__=='__main__':main()

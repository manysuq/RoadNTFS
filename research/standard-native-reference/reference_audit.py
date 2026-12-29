#!/usr/bin/env python3
"""Read-only native LFS v1.1 wire audit for one pinned public synthetic sample.

No disk device input, no image extraction, no writes, no mount or replay. The
external parser is pinned separately and run with recovery disabled. Tail
selection below describes this sample's static reachability, not an LFS replay
implementation or a rule for arbitrary media.
"""
import argparse
import collections
import hashlib
import io
import json
from pathlib import Path
import stat
import struct
import zipfile

ARCHIVE = 'b39098444d6114610f414d6a5318c850bb30b98d56de2673f427377352cd1ac7'
LOG = '127220793c680337d17a8538387f486f9dfefb570562ac9d4dbebfe3c3c7a543'
PARTITION = 'cf7a3993f2a0c20536c00c7635fefd0c0698f460f375f4ed5265cca31f565eb2'
DFIR = 'e3bb9d488c5fed46c28fc44c486a45df100808b0d09cce9d3ab78b9bdf347b5e'
PAGE, SECTOR = 4096, 512


def check(ok, what):
    if not ok:
        raise ValueError(what)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pinned(path, expected, max_size):
    p = Path(path)
    st = p.lstat()
    check(stat.S_ISREG(st.st_mode) and not p.is_symlink() and
          0 < st.st_size <= max_size, 'not a bounded regular input file')
    b = p.read_bytes()
    check(digest(b) == expected, 'public reference input digest mismatch')
    return b


def unpack(data, off, fmt):
    return struct.unpack_from('<' + fmt, data, off)


def u(data, off, fmt):
    return unpack(data, off, fmt)[0]


def usa(raw, magic):
    check(raw[:4] == magic and len(raw) % SECTOR == 0, 'signature/size')
    b = bytearray(raw)
    off, count = unpack(b, 4, 'HH')
    check(off >= 8 and off + 2 * count <= SECTOR - 2 and
          count == len(b) // SECTOR + 1, 'USA geometry')
    for i in range(1, count):
        n = i * SECTOR - 2
        check(b[n:n+2] == b[off:off+2], 'USA mismatch')
        b[n:n+2] = b[off+2*i:off+2*i+2]
    return bytes(b)


def attrs(b):
    pos, used = u(b, 20, 'H'), u(b, 24, 'I')
    check(48 <= pos < used <= len(b), 'FILE attribute bounds')
    while pos + 8 <= used and u(b, pos, 'I') != 0xffffffff:
        ty, n = unpack(b, pos, 'II')
        check(n >= 24 and n % 8 == 0 and pos+n <= used, 'attribute length')
        yield ty, pos, n
        pos += n


def runs(b):
    aa = list(attrs(b))
    check(not any(t == 0x20 for t, _, _ in aa), 'unsupported attr list')
    a = [(p,n) for t,p,n in aa if t == 0x80 and b[p+9] == 0]
    check(len(a) == 1, 'unnamed DATA count')
    p, n = a[0]
    check(n >= 64 and b[p+8] == 1 and u(b,p+12,'H') == 0 and
          u(b,p+16,'Q') == 0 and u(b,p+34,'H') == 0, 'nonregular DATA')
    j = p + u(b,p+32,'H')
    check(p+64 <= j < p+n, 'mapping offset')
    vcn = lcn = 0
    out = []
    while j < p+n and b[j]:
        nn, dd = b[j] & 15, b[j] >> 4
        j += 1
        check(1 <= nn <= 8 and 1 <= dd <= 8 and j+nn+dd < p+n,
              'mapping pair')
        length = int.from_bytes(b[j:j+nn], 'little')
        j += nn
        lcn += int.from_bytes(b[j:j+dd], 'little', signed=True)
        j += dd
        check(length > 0 and lcn > 0, 'nonregular extent')
        out.append((vcn,lcn,length))
        vcn += length
    check(j < p+n and b[j] == 0 and vcn == u(b,p+24,'Q')+1,
          'mapping termination')
    return out, u(b,p+48,'Q'), u(b,p+56,'Q')


class SampleVolume:
    def __init__(self, part, log):
        self.part = part
        check(part[3:11] == b'NTFS    ' and u(part,11,'H') == SECTOR,
              'boot geometry')
        self.cluster = SECTOR * part[13]
        rs = u(part,64,'b')
        self.record = 2 ** (-rs) if rs < 0 else rs*self.cluster
        check((self.cluster,self.record) == (512,1024), 'sample geometry')
        start = u(part,48,'Q')*self.cluster
        self.mft, length, initialized = runs(usa(part[start:start+self.record],b'FILE'))
        check(length == initialized == 262144, 'MFT length')
        log_runs, length, initialized = runs(self.file(2))
        check(length == initialized == len(log), 'native log length')
        native = b''.join(part[l*self.cluster:(l+n)*self.cluster]
                          for _,l,n in log_runs)
        check(native == log, 'native $LogFile differs from standalone')
        vi = [(p,n) for t,p,n in attrs(self.file(3)) if t == 0x70]
        check(len(vi) == 1, 'volume info')
        vol = self.file(3)
        p,n = vi[0]
        vo = u(vol,p+20,'H')
        check(vol[p+8] == 0 and vo+12 <= n, 'volume info bounds')
        self.volume_flags = u(vol,p+vo+10,'H')

    def lcn(self,vcn):
        for v,l,n in self.mft:
            if v <= vcn < v+n:
                return l+vcn-v
        raise ValueError('MFT VCN unmapped')

    def file(self,n):
        check(0 <= n < 256, 'sample FILE range')
        vcn = n*self.record//self.cluster
        raw = b''.join(self.part[l*self.cluster:(l+1)*self.cluster]
                       for l in (self.lcn(vcn),self.lcn(vcn+1)))
        b = usa(raw,b'FILE')
        check(u(b,44,'I') == n, 'FILE identity')
        return b


class Reference:
    def __init__(self, log, d):
        self.log = log
        self.d = d
        self.stream = io.BytesIO(log)
        self.parser = d.LogFileParser(self.stream)
        self.pages = {}
        self.rstr = []
        check(self.parser.log_version == (1,1), 'LFS version')
        check(self.parser.log_page_size == PAGE, 'LFS page size')
        for i, independent in enumerate((self.parser.restart_page_1,
                                          self.parser.restart_page_2)):
            b = usa(self.raw(i),b'RSTR')
            system,page,off,minor,major = unpack(b,16,'IIHHH')
            check((system,page,off,minor,major) == (PAGE,PAGE,48,1,1),
                  'RSTR geometry')
            fields = unpack(b,off,'QHHHHIHHQIHHI')
            current,clients,free,inuse,flags,bits,ra_len,cl_off,size,last_len,hdr,dat,rev = fields
            ar = independent.get_restart_area()
            check(fields == (ar.get_current_lsn(),ar.get_log_clients(),
                             ar.get_client_free_list(),ar.get_client_in_use_list(),
                             ar.get_flags(),ar.get_sequence_number_bits(),
                             ar.get_restart_area_length(),ar.get_client_array_offset(),
                             ar.get_file_size(),ar.get_last_lsn_data_length(),
                             ar.get_record_header_length(),ar.get_log_page_data_offset(),
                             ar.get_revision_number()), 'independent RSTR comparison')
            check((clients,free,inuse,flags,bits,ra_len,cl_off,size,last_len,hdr,dat)
                  == (1,65535,0,0,67-len(log).bit_length(),224,64,len(log),112,48,64),
                  'sample active LFS geometry')
            c = off+cl_off
            oldest, restart, prev, nxt, seq = unpack(b,c,'QQHHH')
            name_len = u(b,c+28,'I')
            check((prev,nxt,seq,name_len,b[c+32:c+40]) ==
                  (65535,65535,0,8,'NTFS'.encode('utf-16le')), 'active client')
            cl = list(ar.clients())[0]
            check((oldest,restart,prev,nxt,seq,'NTFS') ==
                  (cl.get_oldest_lsn(),cl.get_client_restart_lsn(),cl.get_prev_client(),
                   cl.get_next_client(),cl.get_sequence_number(),cl.get_client_name()),
                  'independent client comparison')
            check(oldest <= restart == current, 'active LSN order')
            self.rstr.append(dict(page=i,current=current,oldest=oldest,
                                  restart=restart,bits=bits,client_seq=seq,
                                  flags=flags,restart_area_len=ra_len,
                                  record_header_len=hdr,data_off=dat,revision=rev))
        self.bits = self.rstr[0]['bits']
        self.hdr = self.rstr[0]['record_header_len']
        self.dat = self.rstr[0]['data_off']
        self.counts = collections.Counter()
        for i in range(len(log)//PAGE):
            b = self.raw(i)
            if b == b'\xff'*PAGE:
                self.counts['FF'] += 1
            elif b[:4] == b'RSTR':
                check(i < 2,'unexpected RSTR')
                self.counts['RSTR'] += 1
            else:
                q = usa(b,b'RCRD')
                last,flags,count,pos,nxt = unpack(q,8,'QIHHH')
                end = u(q,32,'Q')
                g = self.parser.get_log_record_page_by_number(i)
                check((last,flags,count,pos,nxt,end) ==
                      (g.get_last_lsn(),g.get_flags(),g.get_page_count(),
                       g.get_page_position(),g.get_next_record_offset(),
                       g.get_last_end_lsn()) and q == g.buf, 'independent RCRD comparison')
                check(0 < pos <= count and self.dat <= nxt <= PAGE,
                      'RCRD bounds')
                self.pages[i] = (q,last,flags,count,pos,nxt,end)
                self.counts['RCRD'] += 1
        self.tails = []
        for i in (2,3):
            _,dest,flags,count,pos,nxt,end = self.pages[i]
            check(dest % PAGE == 0 and 4*PAGE <= dest < len(log)
                  and flags & 1 and count == pos == 1,'tail geometry')
            self.tails.append(dict(source=i,destination=dest//PAGE,end_lsn=end,
                                   next_record_off=nxt))
        check(self.tails[0]['destination'] == self.tails[1]['destination'] == 47 and
              self.raw(47) == b'\xff'*PAGE,'sample missing circular destination')
        self.latest_tail = max(self.tails,key=lambda t:t['end_lsn'])['source']
        # The old checkpoint must be present in both actual tail snapshots.
        logical,off = self.parser.lsn_to_offset(self.rstr[1]['restart'])
        end = off+self.hdr+112
        check(logical == 47 and end <= min(self.pages[2][5],self.pages[3][5]) and
              self.pages[2][0][off:end] == self.pages[3][0][off:end],
              'previous checkpoint exact equality in both tail copies')

    def raw(self,i):
        check(0 <= i < len(self.log)//PAGE,'page range')
        return self.log[i*PAGE:(i+1)*PAGE]

    def source(self,logical):
        return self.latest_tail if logical == 47 else logical

    def lookup(self,lsn):
        absolute = (lsn & ((1 << (64-self.bits))-1))*8
        logical,off = divmod(absolute,PAGE)
        check((logical,off) == self.parser.lsn_to_offset(lsn) and
              4 <= logical < len(self.log)//PAGE and
              self.dat <= off <= PAGE-self.hdr and off % 8 == 0,'LSN mapping')
        src = self.source(logical)
        b,last,flags,count,pos,nxt,end = self.pages[src]
        h = unpack(b,off,'QQQIIIIH')
        this,prev,undo,size,client,ty,tx,fl = h
        independent = self.parser.get_log_record_page_by_number(src).get_log_record_at_offset(off,self.hdr)
        check(h == (independent.get_this_lsn(),independent.get_client_previous_lsn(),
                    independent.get_client_undo_next_lsn(),independent.get_client_data_length(),
                    independent.get_client_id(),independent.get_record_type(),
                    independent.get_transaction_id(),independent.get_flags()),
              'independent LFS header comparison')
        check(this == lsn and client == 0 and ty in (1,2) and
              0 < size <= PAGE*2,'record header')
        here = b[off+self.hdr:off+self.hdr+size]
        used = [src]
        left = size-len(here)
        while left:
            check(fl & 1 and len(used) < 3 and logical+1 < len(self.log)//PAGE,
                  'unsupported multipage record')
            logical += 1
            nsrc = self.source(logical)
            b2,last2,flags2,count2,pos2,nxt2,end2 = self.pages[nsrc]
            n = min(left,PAGE-self.dat)
            here += b2[self.dat:self.dat+n]
            left -= n
            used.append(nsrc)
        check(len(here) == size,'client payload length')
        return dict(lsn=this,prev=prev,undo_next=undo,client=client,type=ty,
                    tx=tx,flags=fl,source_pages=used),here

    def op(self,lsn):
        h,b = self.lookup(lsn)
        check(h['type'] == 1 and len(b) >= 32,'NTFS action length')
        f = unpack(b,0,'12Hq')
        redo,undo,ro,rl,uo,ul,attr,nlcn,rec,ao,co,blocks,vcn = f
        check(32+8*nlcn <= len(b),'LCN bounds')
        lcns = list(unpack(b,32,str(nlcn)+'q'))
        for offset,n in ((ro,rl),(uo,ul)):
            check(not n or (offset >= 32+8*nlcn and offset % 8 == 0 and
                            offset+n <= len(b)),'redo/undo bounds')
        r = self.d.NTFSLogRecord(b,lsn,h['tx'],512)
        check(f == (r.get_redo_operation(),r.get_undo_operation(),r.get_redo_offset(),
                    r.get_redo_length(),r.get_undo_offset(),r.get_undo_length(),
                    r.get_target_attribute(),r.get_lcns_to_follow(),r.get_record_offset(),
                    r.get_attribute_offset(),r.get_cluster_block_offset(),
                    r.get_target_block_size(),r.get_target_vcn()) and
              lcns == r.get_lcns_for_page(),'independent NTFS record comparison')
        return h,r,b[ro:ro+rl],b[uo:uo+ul]

    @staticmethod
    def table(data):
        size,capacity,allocated = unpack(data,0,'HHH')
        check(size >= 4 and len(data) == 24+size*capacity and allocated <= capacity,
              'restart table extent')
        first,last = unpack(data,16,'II')
        loc = {24+i*size for i in range(capacity)}
        allocated_offsets = {i for i in loc if u(data,i,'I') == 0xffffffff}
        check(len(allocated_offsets) == allocated,'restart table allocation count')
        free = loc-allocated_offsets
        visited = []
        next_off = first
        while next_off:
            check(next_off in free and next_off not in visited,'restart table free chain')
            visited.append(next_off)
            next_off = u(data,next_off,'I')
        check(set(visited) == free and (visited[-1] if visited else 0) == last,
              'restart table free coverage')
        return dict(entry_size=size,capacity=capacity,allocated=allocated),allocated_offsets

    def checkpoints(self):
        out = []
        for rr in self.rstr:
            h,b = self.lookup(rr['restart'])
            check(h['type'] == 2 and h['tx'] == h['prev'] == h['undo_next'] == 0 and
                  len(b) == 112,'NTFS checkpoint record')
            a = self.d.NTFSRestartArea(b,rr['restart'])
            fields = unpack(b,0,'II5Q4I')
            major,minor,start,*ref = fields
            lsns,lens = ref[:4],ref[4:]
            check(fields == (a.get_major_version(),a.get_minor_version(),
                             a.get_start_of_checkpoint_lsn(),
                             a.get_open_attribute_table_lsn(),a.get_attribute_names_lsn(),
                             a.get_dirty_page_table_lsn(),a.get_transaction_table_lsn(),
                             a.get_open_attribute_table_length(),a.get_attribute_names_length(),
                             a.get_dirty_page_table_length(),a.get_transaction_table_length()),
                  'independent NTFS checkpoint comparison')
            check((major,minor,a.get_bytes_per_cluster(),a.get_oldest_lsn()) ==
                  (1,0,512,rr['oldest']) and start < rr['restart'],'checkpoint geometry')
            c = dict(rstr=rr['page'],restart_lsn=rr['restart'],checkpoint_start=start,
                     physical_record_pages=h['source_pages'],client_version=[major,minor])
            for i,(name,lsn,n) in enumerate(zip(('open_attributes','names','dirty_pages',
                                                  'transactions'),lsns,lens)):
                check((lsn == 0) == (n == 0),'checkpoint null reference mismatch')
                if not n:
                    c[name] = None
                    continue
                check(start <= lsn < rr['restart'],'checkpoint reference order')
                hh,r,red,und = self.op(lsn)
                check(r.get_redo_operation() == 29+i and r.get_undo_operation() == 0 and
                      len(red) == n and not und,'checkpoint table-dump operation')
                result = dict(lsn=lsn,bytes=n,physical_record_pages=hh['source_pages'])
                if i == 1:
                    names = self.d.AttributeNamesDumpParser(red)
                    check(names.find_name_by_index(24) is None,
                          'MFT DATA open attribute unexpectedly named')
                    result['mft_data_unnamed'] = True
                else:
                    summary,entries = self.table(red)
                    result.update(summary)
                    if i == 0:
                        check(24 in entries and u(red,24+8,'I') == 0x80 and
                              u(red,24+16,'Q') == 1<<48,'OAT slot 24 native $MFT:$DATA')
                        result['mft_data_slot'] = 24
                    if i == 2:
                        check(all(u(red,j+4,'I') in set(range(24,304,40)) for j in entries),
                              'dirty page target slots')
                c[name] = result
            out.append(c)
        check(out[0]['checkpoint_start'] == out[1]['restart_lsn'] and
              out[0]['physical_record_pages'] == out[1]['physical_record_pages'] == [2] and
              out[0]['dirty_pages'] is None and
              out[1]['dirty_pages']['physical_record_pages'] == [46,2],
              'observed tail/checkpoint topology')
        return out

    def timestamp_updates(self,volume):
        records = list(self.parser.parse_ntfs_records(False))
        actions = [r for r in records if isinstance(r,self.d.NTFSLogRecord)]
        by_lsn = {r.lsn:r for r in actions}
        updates = []
        short_updates = []
        for r in actions:
            if (r.get_redo_operation() == r.get_undo_operation() == 7 and
                    r.get_redo_length() == r.get_undo_length() == 40 and
                    r.get_record_offset() == 56 and r.get_attribute_offset() == 32 and
                    r.get_target_block_size() == 2):
                h,t,red,und = self.op(r.lsn)
                n = r.calculate_mft_target_number()
                m = volume.file(n)
                si = [(p,l) for ty,p,l in attrs(m) if ty == 0x10]
                check(n == 5 and len(si) == 1 and si[0][0] == 56 and
                      u(m,si[0][0]+16,'I') == 48,'short native SI geometry')
                diff = [i for i,(x,y) in enumerate(zip(red,und)) if x != y]
                check(red == r.get_redo_data() and und == r.get_undo_data() and
                      diff and max(diff) >= 16,'short native SI distinct effects')
                short_updates.append(dict(lsn=r.lsn,file_record=n,logged_bytes=40,
                                          changed_first=min(diff),changed_last=max(diff)))
            if not (r.get_redo_operation() == r.get_undo_operation() == 7 and
                    r.get_redo_length() == r.get_undo_length() == 64 and
                    r.get_record_offset() == 56 and r.get_attribute_offset() == 32 and
                    r.get_target_block_size() == 2):
                continue
            h,s,red,und = self.op(r.lsn)
            check(red == r.get_redo_data() and und == r.get_undo_data() and
                  h['tx'] == r.transaction_id,'selected raw parser comparison')
            n = r.calculate_mft_target_number()
            check(16 <= n < 256 and r.get_target_vcn() == n*2 and
                  r.get_cluster_block_offset() == 0 and r.get_target_attribute() == 24 and
                  r.get_lcns_for_page() == [volume.lcn(n*2),volume.lcn(n*2+1)],
                  'selected native MFT physical mapping')
            m = volume.file(n)
            si = [(p,l) for t,p,l in attrs(m) if t == 0x10]
            check(len(si) == 1,'selected native SI attribute')
            p,l = si[0]
            check(p == 56 and m[p+8] == 0 and
                  u(m,p+16,'I') == 72 and u(m,p+20,'H') == 24 and l >= 96,
                  'selected native SI suffix geometry')
            diff = [i for i,(x,y) in enumerate(zip(red,und)) if x != y]
            check(diff and max(diff) < 16,'SI changes outside mtime/ctime')
            # Exactly the next record, including LFS header, aligned client data.
            logical,offset = self.parser.lsn_to_offset(r.lsn)
            next_off = offset+self.hdr+((len(r.buf)+7)//8)*8
            check(next_off < PAGE,'sample successor expected on same logical page')
            nxt = self.parser.offset_to_lsn(logical,next_off,
                                            self.parser.lsn_to_seqnum(r.lsn))
            hh,t,_,_ = self.op(nxt)
            check(nxt in by_lsn and hh['tx'] == h['tx'] and hh['prev'] == r.lsn
                  and t.get_redo_operation() == 27 and t.get_undo_operation() == 1,
                  'native transaction successor observation')
            updates.append(dict(lsn=r.lsn,file_record=n,logged_bytes=64,
                                changed_bytes=len(diff),changed_first=min(diff),
                                changed_last=max(diff),target_lcns=r.get_lcns_for_page(),
                                transaction=h['tx'],prior=h['prev'],undo_next=h['undo_next'],
                                successor_lsn=nxt,successor_undo_next=hh['undo_next'],
                                successor_redo=27,successor_undo=1))
        check(len(updates) == 10 and len(short_updates) == 9,
              'native timestamp/short suffix observations')
        return dict(raw_records=len(records),raw_actions=len(actions),
                    explicit_commit_actions=sum(r.get_redo_operation()==26 for r in actions),
                    raw_forget_actions=sum(r.get_redo_operation()==27 for r in actions),
                    timestamp_suffix_updates=updates,
                    other_short_si_updates=short_updates)


def main():
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument('--archive',required=True)
    arg.add_argument('--dfir',required=True,help='pinned external LogFile.py')
    a = arg.parse_args()
    archive = pinned(a.archive,ARCHIVE,8*1024*1024)
    dbytes = pinned(a.dfir,DFIR,200000)
    # Execute only the exact separately pinned public parser source, not a local
    # package or cached bytecode. Its imports are Python standard library only.
    import types
    d = types.ModuleType('pinned_dfir_logfile')
    exec(compile(dbytes,'pinned public dfir_ntfs/LogFile.py','exec'),d.__dict__)
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        def entry(name,n,sha):
            key = 'SampleTinyNtfsVolume/'+name
            check(z.getinfo(key).file_size == n,'archive member extent')
            b = z.read(key)
            check(len(b) == n and digest(b) == sha,'archive member digest')
            return b
        log = entry('$LogFile',2097152,LOG)
        part = entry('partition.dd',7340032,PARTITION)
    vol = SampleVolume(part,log)
    r = Reference(log,d)
    cp = r.checkpoints()
    si = r.timestamp_updates(vol)
    check(not r.parser.writable and r.stream.getvalue() == log and
          digest(log) == LOG and digest(part) == PARTITION,'reference bytes changed')
    print(json.dumps(dict(scope='static exact public synthetic sample; no replay, no writer, no crash proof',
                          archive_sha256=ARCHIVE,log_sha256=LOG,
                          partition_sha256=PARTITION,dfir_sha256=DFIR,
                          ntfs=dict(cluster=vol.cluster,file_record=vol.record,
                                    mft_runs=vol.mft,volume_flags=vol.volume_flags),
                          lfs=dict(pages=dict(r.counts),restart=r.rstr,
                                   tails=r.tails,latest_tail_source=r.latest_tail,
                                   circular_destination_all_ff=True,
                                   previous_checkpoint_equal_both_tails=True),
                          checkpoints=cp,observations=si,
                          native_log_bytes_equal=True,reference_unchanged=True),indent=2))


if __name__ == '__main__':
    main()


#!/usr/bin/env python3
"""Actual AF_UNIX NBD requests + regular-file pwrite/fsync; synthetic fixture only."""
import argparse
import concurrent.futures
import itertools
import queue
import errno
import hashlib
import json
import os
import platform
import socket
import struct
import tempfile
import threading
import time
from contextlib import contextmanager

from backend import (A, B, PAGE, PART, SIZE, SECTOR, PAYLOADS, MAX_REQUEST,
                     NBD_MAGIC, IHAVEOPT, OPT_REPLY, REQUEST_MAGIC, REPLY_MAGIC,
                     OP_GO, OP_INFO, OP_EXPORT_NAME, ERR_UNKNOWN, REP_INFO,
                     REP_ACK, READ, WRITE, FLUSH, DISC, Backend, Server, oracle,
                     recv_exact)

RESULTS = []
MEMORY = False

def require(condition, label):
    if not condition:
        raise AssertionError(label)

class Client:
    def __init__(self, path, name, legacy=False, info_first=False):
        if isinstance(path, str):
            self.socket = socket.socket(socket.AF_UNIX)
            self.socket.settimeout(12)
            self.socket.connect(path)
        else:
            self.socket = path.connect()
        self.cookie = 0
        try:
            require(struct.unpack(">QQH", recv_exact(self.socket, 18))
                    == (NBD_MAGIC, IHAVEOPT, 3), "handshake")
            self.socket.sendall(struct.pack(">I", 3))
            if legacy:
                self.socket.sendall(struct.pack(">QII", IHAVEOPT, OP_EXPORT_NAME, len(name))+name)
                size, flags = struct.unpack(">QH", recv_exact(self.socket, 10))
                require(size == SIZE and flags == 5, "legacy export")
            else:
                data = struct.pack(">I", len(name)) + name + struct.pack(">HH", 1, 3)
                for option in ([OP_INFO, OP_GO] if info_first else [OP_GO]):
                    self.socket.sendall(struct.pack(">QII", IHAVEOPT, option, len(data))+data)
                    infos = []
                    while True:
                        magic, echoed, reply, length = struct.unpack(">QIII", recv_exact(self.socket, 20))
                        require((magic, echoed) == (OPT_REPLY, option), "option reply")
                        payload = recv_exact(self.socket, length)
                        if reply == ERR_UNKNOWN:
                            raise PermissionError("unknown or busy export")
                        if reply == REP_ACK:
                            require(not payload, "ack payload")
                            break
                        require(reply == REP_INFO, "info reply")
                        infos.append(payload)
                    require(struct.pack(">HQH", 0, SIZE, 5) in infos, "export parameters")
                    require(struct.pack(">HIII", 3, SECTOR, PAGE, MAX_REQUEST) in infos, "blocksize")
        except Exception:
            self.socket.close()
            raise

    def request(self, kind, offset=0, length=0, data=b"", flags=0):
        self.cookie += 1
        self.socket.sendall(struct.pack(">IHHQQI", REQUEST_MAGIC, flags, kind,
                                        self.cookie, offset, length) + data)
        if kind == DISC:
            return 0
        magic, err, echoed = struct.unpack(">IIQ", recv_exact(self.socket, 16))
        require((magic, echoed) == (REPLY_MAGIC, self.cookie), "request reply correlation")
        return (err, recv_exact(self.socket, length) if not err else b"") if kind == READ else err

    def read(self, offset, length):
        return self.request(READ, offset, length)

    def write(self, offset, data, flags=0):
        return self.request(WRITE, offset, len(data), data, flags)

    def flush(self):
        return self.request(FLUSH)

    def close(self):
        try:
            self.request(DISC)
        except (OSError, EOFError):
            pass
        self.socket.close()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


class MemoryEndpoint:
    """Test-only byte stream. No sockets, no kernel/NBD-device claim."""
    def __init__(self, inbound, outbound):
        self.inbound, self.outbound = inbound, outbound
        self.buffer = b""
        self.closed = False
        self.eof = False

    def sendall(self, data):
        if self.closed:
            raise ConnectionError
        self.outbound.put(bytes(data))

    def recv(self, count):
        if not self.buffer and not self.eof:
            try:
                entry = self.inbound.get(timeout=12)
            except queue.Empty as exc:
                raise TimeoutError from exc
            if entry is None:
                self.eof = True
            else:
                self.buffer = entry
        data,self.buffer = self.buffer[:count],self.buffer[count:]
        return data

    def close(self):
        if not self.closed:
            self.closed = True
            self.outbound.put(None)


class MemoryServer(Server):
    """Same wire parser and admission backend as AF_UNIX, memory byte transport."""
    def __init__(self, backend):
        self.backend = backend
        self.path = self
        self.clients = []
        self.threads = []
        self.ids = itertools.count(1)
        self.errors=[]
        self.external_write_received=threading.Event()

    def __enter__(self):
        return self

    def __exit__(self, *_):
        for client in self.clients:
            client.close()
        for worker in self.threads:
            worker.join(13)
            if worker.is_alive():
                self.errors.append("memory worker did not terminate")
        if self.errors:
            raise AssertionError(self.errors)

    def connect(self):
        q1,q2=queue.Queue(),queue.Queue()
        client,server=MemoryEndpoint(q1,q2), MemoryEndpoint(q2,q1)
        self.clients.append(client)
        worker = threading.Thread(target=self._serve, args=(server,next(self.ids)),daemon=True)
        self.threads.append(worker)
        worker.start()
        return client


@contextmanager
def lab(name, fault=None):
    with tempfile.TemporaryDirectory(prefix="roadntfs-nbd-") as directory:
        backend = Backend(directory, fault=fault)
        try:
            with (MemoryServer(backend) if MEMORY else Server(backend, os.path.join(directory, "nbd.sock"))) as server:
                yield backend, server
            RESULTS.append(dict(case=name, fault=fault, acks=backend.acks,
                                sha256=backend.digest(), events=backend.events))
        finally:
            backend.close()

def owner(b, s, **kwargs):
    require(b.qualify(), "qualifies")
    lease = b.begin()
    return lease, Client(s.path, lease.name, **kwargs)

def expected(b, changes):
    require(b.snapshot() == oracle(b.initial, changes), "full-image oracle")

def denied_export(path, name):
    try:
        c = Client(path, name)
    except PermissionError:
        return
    c.close()
    raise AssertionError("export unexpectedly admitted")

def until(predicate, label):
    deadline = time.monotonic()+3
    while not predicate():
        if time.monotonic() > deadline:
            raise AssertionError(label)
        time.sleep(.001)

def test_success():
    with lab("success_and_exclusion") as (b,s):
        l, c = owner(b,s,info_first=True)
        with c, Client(s.path,b"external",legacy=True) as external:
            denied_export(s.path,l.name)  # second socket cannot become owner
            require(c.read(0,SECTOR) == (0,b.initial[:SECTOR]),"read fixture")
            require(external.write(PART,b"!"*SECTOR) == errno.EPERM,"external before submit")
            require(c.flush() == 0 and not b.finish(l),"empty flush not commit")
            require(c.write(A,PAYLOADS[A]) == 0,"owner A")
            require(not b.finish(l),"not yet complete")
            require(external.write(PART,b"!"*SECTOR) == errno.EPERM,"external between")
            require(c.write(B,PAYLOADS[B]) == 0,"owner B")
            require(not b.finish(l),"not yet fenced")
            require(c.flush() == 0,"actual fsync")
            require(b.acks == 0,"wire completion not publication")
            require(external.write(PART,b"!"*SECTOR) == errno.EPERM,"after fence before ACK")
            require(b.finish(l) and not b.finish(l),"one publication")
            expected(b,PAYLOADS)
            require(c.write(A,PAYLOADS[A]) == errno.EPERM,"stale capability")
            denied_export(s.path,l.name)
            generation = b.generation
            require(external.write(PART,b"!"*SECTOR) == 0,"idle external")
            require(b.generation == generation+1 and not b.qualify(),"invalidated exact protected change")
            expected(b,{**PAYLOADS,PART:b"!"*SECTOR})
            kinds = [ev["kind"] for ev in b.events]
            require(kinds.index("invalidate") < kinds.index("external_pwrite"),"invalidation ordering")
            require(b.acks == 1,"one ack")

def test_flush_race():
    with lab("external_submission_blocked_during_real_fsync") as (b,s):
        l,c = owner(b,s)
        with c, Client(s.path,b"external") as e, concurrent.futures.ThreadPoolExecutor(2) as pool:
            require(c.write(A,PAYLOADS[A]) == c.write(B,PAYLOADS[B]) == 0,"pair writes")
            enter, release = threading.Event(),threading.Event()
            b.flush_barrier = (enter,release)
            f = pool.submit(c.flush)
            try:
                require(enter.wait(3),"fsync barrier")
                ext = pool.submit(e.write,PART,b"!"*SECTOR)
                require(s.external_write_received.wait(3),"external request parsed by second worker")
                require(not ext.done(),"blocked before actual mutation")
            finally:
                release.set()
            require(f.result(timeout=3)==0 and ext.result(timeout=3)==errno.EPERM,"wire responses")
            require(b.finish(l),"checked ack")
            expected(b,PAYLOADS)
            ev = [x["kind"] for x in b.events]
            require(ev.index("owner_fsync_enter") < ev.index("owner_fsync_complete")
                    < ev.index("external_reject") < ev.index("publication_ack"),"race order")

def test_requalification_race():
    with lab("pending_unknown_write_blocks_requalification") as (b,s):
        require(b.qualify(),"initial qualification")
        with Client(s.path,b"external") as e, concurrent.futures.ThreadPoolExecutor(2) as pool:
            enter,release = threading.Event(),threading.Event()
            b.external_barrier=(enter,release)
            f=pool.submit(e.write,PART,b"!"*SECTOR)
            try:
                require(enter.wait(3),"mutation barrier after invalidation")
                require(b.cert_generation is None,"invalid before pwrite")
                started=threading.Event()
                def qualify():
                    started.set()
                    return b.qualify()
                check=pool.submit(qualify)
                require(started.wait(3) and not check.done(),"qualification waits")
            finally:
                release.set()
            require(f.result(timeout=3)==0 and not check.result(timeout=3),"reject modified metadata")
            expected(b,{PART:b"!"*SECTOR})
            require(b.acks==0,"no ack")

def test_requalification_data():
    with lab("idle_data_write_needs_new_certificate") as (b,s):
        require(b.qualify(),"initial qualification")
        with Client(s.path,b"external") as e:
            require(e.write(A,b"x"*PAGE)==0,"external data")
        try:
            b.begin()
        except RuntimeError:
            pass
        else:
            raise AssertionError("old qualification reused")
        l,c=owner(b,s,legacy=True)
        with c:
            require(c.write(A,PAYLOADS[A])==0,"new A")
            require(c.write(B,PAYLOADS[B])==0,"new B")
            require(c.flush()==0 and b.finish(l),"new fence")
            expected(b,PAYLOADS)

def invalid_case(name,action,prior=None,expected_changes=None,code=errno.EPERM):
    with lab(name) as (b,s):
        l,c=owner(b,s)
        with c:
            if prior:
                require(prior(c)==0,"prior request")
            require(action(c)==code,"expected invalid request")
            require(not b.finish(l) and c.flush()==errno.EPERM,"no false ack or retry")
            expected(b,expected_changes or {})
            require(b.acks==0,"no ack")

def fault_case(fault,changes):
    with lab(fault,fault) as (b,s):
        l,c=owner(b,s)
        with c:
            if fault=="flush_eio":
                require(c.write(A,PAYLOADS[A])==c.write(B,PAYLOADS[B])==0,"pair writes")
                require(c.flush()==errno.EIO,"actual error path")
            else:
                require(c.write(A,PAYLOADS[A])==errno.EIO,"actual error path")
            require(not b.finish(l) and c.flush()==errno.EPERM and
                    c.write(B,PAYLOADS[B])==errno.EPERM,"no false ack on EIO")
            expected(b,changes)
            require(b.acks==0,"no ack")

def disconnect_case(fenced):
    with lab("disconnect_"+("after_fence" if fenced else "partial")) as (b,s):
        l,c=owner(b,s)
        require(c.write(A,PAYLOADS[A])==0,"A")
        if fenced:
            require(c.write(B,PAYLOADS[B])==0 and c.flush()==0,"fenced")
        c.close()
        until(lambda: b.lease is None,"disconnect revocation")
        require(not b.finish(l),"lost session not publishable")
        denied_export(s.path,l.name)
        expected(b,PAYLOADS if fenced else {A:PAYLOADS[A]})
        require(b.acks==0 and b.cert_generation is None,"no reusable cert")

def test_fragmented_reordered():
    with lab("fragmented_reordered_owner_requests") as (b,s):
        l,c=owner(b,s)
        with c:
            # Arbitrary grouping/order of non-overlapping exact sectors.
            require(c.write(B+PAGE//2,PAYLOADS[B][PAGE//2:])==0,"B tail")
            require(c.write(A,PAYLOADS[A][:SECTOR])==0,"A first sector")
            require(c.write(B,PAYLOADS[B][:PAGE//2])==0,"B front")
            require(c.write(A+SECTOR,PAYLOADS[A][SECTOR:])==0,"A remainder")
            require(c.flush()==0 and b.finish(l),"checked ack")
            expected(b,PAYLOADS)


def test_same_session_counterexample():
    with lab("counterexample_shared_session_source_identity") as (b,s):
        l,c=owner(b,s)
        # Standard NBD has no per-request filesystem-owner field. Both imagined
        # aliases of the SAME connection can emit identical physical wire bytes.
        # This demonstrates indistinguishability, NOT actual Linux alias testing.
        partition_relative=A-PART
        whole_absolute=B
        with c:
            require(c.write(PART+partition_relative,PAYLOADS[A])==0,
                    "same-session alias effects cannot establish provenance")
            require(c.write(whole_absolute,PAYLOADS[B])==0,"same effect")
            require(c.flush()==0 and b.finish(l),"effect proof only")
            expected(b,PAYLOADS)
            b.event("counterexample", conclusion="source identity absent from shared stream")


def test_stale_session_new_lease():
    with lab("stale_session_cannot_use_new_lease") as (b,s):
        l,c=owner(b,s)
        with c:
            require(c.write(A,PAYLOADS[A])==0 and c.write(B,PAYLOADS[B])==0
                    and c.flush()==0 and b.finish(l),"first publication")
            new=b.begin()
            with Client(s.path,new.name) as n:
                require(c.write(A,PAYLOADS[A])==errno.EPERM and c.flush()==errno.EPERM,
                        "stale session cannot submit into new lease")
                denied_export(s.path,l.name)
                require(not b.finish(l),"stale finish rejected")
                require(n.write(A,PAYLOADS[A])==0 and n.write(B,PAYLOADS[B])==0
                        and n.flush()==0 and b.finish(new),"current publication")
                expected(b,PAYLOADS)
                require(b.acks==2,"two disjoint lease publications")


def main():
    global MEMORY
    parser=argparse.ArgumentParser()
    parser.add_argument('--memory',action='store_true',help='wire parser with in-process byte transport; no socket claim')
    MEMORY=parser.parse_args().memory
    test_success()
    test_flush_race()
    test_requalification_race()
    test_requalification_data()
    invalid_case("wrong_payload",lambda c:c.write(A,b"x"*PAGE))
    invalid_case("protected_write",lambda c:c.write(PART,b"x"*SECTOR))
    invalid_case("valid_prefix_protected_suffix",lambda c:c.write(A,PAYLOADS[A]+b"x"*SECTOR))
    invalid_case("duplicate_sector",lambda c:c.write(A,PAYLOADS[A][:SECTOR]),
                 prior=lambda c:c.write(A,PAYLOADS[A]),expected_changes={A:PAYLOADS[A]})
    invalid_case("unaligned_write",lambda c:c.write(A+1,PAYLOADS[A]),code=errno.EINVAL)
    invalid_case("out_of_bounds",lambda c:c.write(SIZE,PAYLOADS[A]),code=errno.EINVAL)
    invalid_case("unadvertised_FUA",lambda c:c.write(A,PAYLOADS[A],flags=1),code=errno.EINVAL)
    invalid_case("unadvertised_discard",lambda c:c.request(4,A,PAGE),code=errno.EINVAL)
    invalid_case("unadvertised_write_zeroes",lambda c:c.request(6,A,PAGE),code=errno.EINVAL)
    invalid_case("incomplete_flush",lambda c:c.flush(),
                 prior=lambda c:c.write(A,PAYLOADS[A]),expected_changes={A:PAYLOADS[A]},code=errno.EIO)
    fault_case("write_eio",{})
    fault_case("short_write",{A:PAYLOADS[A][:SECTOR]})
    fault_case("flush_eio",PAYLOADS)
    disconnect_case(False)
    disconnect_case(True)
    test_fragmented_reordered()
    test_same_session_counterexample()
    test_stale_session_new_lease()
    print(json.dumps({"environment":{"system":platform.system(),"release":platform.release(),
                                    "machine":platform.machine(),"python":platform.python_version()},
                      "transport":"in-process wire bytes" if MEMORY else "AF_UNIX socket",
                      "test_cases":len(RESULTS),"checked_effect_publications":sum(x["acks"] for x in RESULTS),
                      "source_identity_counterexamples":sum(x["case"].startswith("counterexample_") for x in RESULTS),
                      "result":"PASS","cases":RESULTS},indent=2))

if __name__=="__main__":
    main()

#!/usr/bin/env python3
"""Lab-only, single-owner NBD subset. Never accepts a backing path or block device."""
import errno
import hashlib
import itertools
import os
import secrets
import socket
import stat
import struct
import tempfile
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

SECTOR = 512
PAGE = 4096
SIZE = 8 * 1024 * 1024
PART = 1024 * 1024
PART_SIZE = 4 * 1024 * 1024
A, B = PART + 4 * PAGE, PART + 8 * PAGE
MAX_REQUEST = 1024 * 1024
PAYLOADS = {A: bytes([0x5a]) * PAGE, B: bytes([0xa7]) * PAGE}
NBD_MAGIC = 0x4e42444d41474943
IHAVEOPT = 0x49484156454f5054
OPT_REPLY = 0x3e889045565a9
REQUEST_MAGIC = 0x25609513
REPLY_MAGIC = 0x67446698
TRANSMISSION_FLAGS = 1 | 4  # HAS_FLAGS | SEND_FLUSH, no FUA/discard/multi-conn
OP_EXPORT_NAME, OP_ABORT, OP_INFO, OP_GO = 1, 2, 6, 7
REP_ACK, REP_INFO = 1, 3
ERR_UNSUP, ERR_INVALID, ERR_UNKNOWN = 0x80000001, 0x80000003, 0x80000006
READ, WRITE, DISC, FLUSH = 0, 1, 2, 3


def fixture():
    # MBR with one ordinary data partition; not an NTFS filesystem.
    image = bytearray(SIZE)
    image[0:16] = b'ROADNTFS-POC-v1!'
    entry = struct.pack('<B3sB3sII', 0, b'\0'*3, 0x07, b'\0'*3,
                        PART // SECTOR, PART_SIZE // SECTOR)
    image[446:462] = entry
    image[510:512] = b'\x55\xaa'
    image[PART:PART+PAGE] = b'M' * PAGE  # protected marker
    image[PART+12*PAGE:PART+13*PAGE] = b'G' * PAGE
    return bytes(image)


def oracle(initial, changes):
    # Independent byte-slice reference, not the admission plan or pwrite routine.
    expected = bytearray(initial)
    for offset, payload in changes.items():
        expected[offset:offset+len(payload)] = payload
    return bytes(expected)


@dataclass
class Lease:
    incarnation: str
    generation: int
    name: bytes
    plan: Mapping[int, bytes]
    connection: int | None = None
    completed: set = field(default_factory=set)
    fenced: bool = False


class Backend:
    def __init__(self, directory, *, fault=None):
        self.initial = fixture()
        self._file = tempfile.TemporaryFile(dir=directory)
        self._fd = self._file.fileno()
        info = os.fstat(self._fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 0 or os.get_inheritable(self._fd):
            self._file.close()
            raise RuntimeError("backing must be a non-inherited unlinked regular file")
        if os.pwrite(self._fd, self.initial, 0) != SIZE:
            raise OSError(errno.EIO, "short fixture write")
        os.fsync(self._fd)
        self.lock = threading.RLock()
        self.incarnation = secrets.token_hex(16)
        self.generation = 0
        self.cert_generation = None
        self.lease = None
        self.events = []
        self.acks = 0
        self.fault = fault
        # deterministic test-only barriers, both wait while holding the gate
        self.flush_barrier = None
        self.external_barrier = None
        self._protected = ((0, A), (A+PAGE, B), (B+PAGE, SIZE))

    def close(self):
        self._file.close()

    def event(self, kind, **detail):
        self.events.append(dict(seq=len(self.events), kind=kind,
                                generation=self.generation, **detail))

    def snapshot(self):
        with self.lock:
            data = os.pread(self._fd, SIZE, 0)
            if len(data) != SIZE:
                raise OSError(errno.EIO, "short snapshot")
            return data

    def digest(self):
        return hashlib.sha256(self.snapshot()).hexdigest()

    def _invalidate(self, reason):
        self.generation += 1
        self.cert_generation = None
        self.lease = None
        self.event("invalidate", reason=reason)

    def qualify(self):
        with self.lock:
            if self.lease is not None:
                raise RuntimeError("lease active")
            self.cert_generation = None
            try:
                for start, end in self._protected:
                    if os.pread(self._fd, end-start, start) != self.initial[start:end]:
                        self.event("qualify_reject")
                        return False
            except OSError:
                self.event("qualify_io_error")
                return False
            self.cert_generation = self.generation
            self.event("qualify")
            return True

    def begin(self):
        with self.lock:
            if self.lease is not None or self.cert_generation != self.generation:
                raise RuntimeError("no current certificate or lease already active")
            plan = {}
            for offset, payload in PAYLOADS.items():
                for i in range(0, len(payload), SECTOR):
                    key = offset+i
                    if key in plan:
                        raise AssertionError("overlapping declaration")
                    plan[key] = payload[i:i+SECTOR]
            lease = Lease(self.incarnation, self.generation,
                          b"owner-" + secrets.token_hex(16).encode(), MappingProxyType(plan))
            self.lease = lease
            self.event("begin", sectors=len(plan))
            return lease

    def _owner(self, name, conn):
        lease = self.lease
        if (lease is not None and name == lease.name and conn == lease.connection
                and lease.incarnation == self.incarnation
                and lease.generation == self.generation == self.cert_generation):
            return lease
        return None

    def export(self, name, conn, bind):
        with self.lock:
            if name == b"external":
                return True
            lease = self.lease
            if (lease is None or name != lease.name or lease.connection is not None
                    or self.cert_generation != self.generation):
                return False
            if bind:
                lease.connection = conn
                self.event("bind")
            return True

    @staticmethod
    def _valid_range(offset, length):
        return (0 < length <= MAX_REQUEST and offset >= 0
                and offset % SECTOR == length % SECTOR == 0
                and offset + length <= SIZE)

    @staticmethod
    def _barrier(pair):
        if pair is not None:
            entered, release = pair
            entered.set()
            if not release.wait(10):
                raise OSError(errno.EIO, "test barrier timed out")

    def read(self, name, conn, offset, length, flags):
        with self.lock:
            if name != b"external" and self._owner(name, conn) is None:
                return errno.EPERM, b""
            if flags or not self._valid_range(offset, length):
                return errno.EINVAL, b""
            try:
                data = os.pread(self._fd, length, offset)
                return (0, data) if len(data) == length else (errno.EIO, b"")
            except OSError:
                return errno.EIO, b""

    def write(self, name, conn, offset, payload, flags):
        with self.lock:
            if name == b"external":
                if self.lease is not None:
                    self.event("external_reject", offset=offset)
                    return errno.EPERM
                if flags or not self._valid_range(offset, len(payload)):
                    return errno.EINVAL
                self._invalidate("external_before_pwrite")
                try:
                    self._barrier(self.external_barrier)
                    if os.pwrite(self._fd, payload, offset) != len(payload):
                        return errno.EIO
                    self.event("external_pwrite", offset=offset, length=len(payload))
                    return 0
                except OSError:
                    self.event("external_error")
                    return errno.EIO
            lease = self._owner(name, conn)
            if lease is None:
                self.event("stale_write_reject")
                return errno.EPERM
            if (flags or lease.fenced or not self._valid_range(offset, len(payload))):
                self._invalidate("invalid_owner_write")
                return errno.EINVAL
            # All pieces validated before even one byte is written. No partial
            # admissions if an otherwise valid prefix crosses into protected data.
            for i in range(0, len(payload), SECTOR):
                key = offset+i
                if (key in lease.completed or lease.plan.get(key) != payload[i:i+SECTOR]):
                    self._invalidate("owner_plan_mismatch_or_overlap")
                    return errno.EPERM
            try:
                if self.fault == "write_eio":
                    raise OSError(errno.EIO, "injected before pwrite")
                if self.fault == "short_write":
                    count = os.pwrite(self._fd, payload[:SECTOR], offset)
                else:
                    count = os.pwrite(self._fd, payload, offset)
                if count != len(payload):
                    raise OSError(errno.EIO, "short pwrite")
            except OSError:
                self._invalidate("owner_pwrite_error")
                return errno.EIO
            lease.completed.update(range(offset, offset+len(payload), SECTOR))
            self.event("owner_pwrite", offset=offset, length=len(payload))
            return 0

    def flush(self, name, conn, offset, length, flags):
        with self.lock:
            if flags or offset or length:
                if self._owner(name, conn) is not None:
                    self._invalidate("invalid_owner_flush")
                return errno.EINVAL
            if name == b"external":
                # Cannot be used as evidence for owner publication.
                if self.lease is not None:
                    return errno.EPERM
                try:
                    os.fsync(self._fd)
                    self.event("external_fsync")
                    return 0
                except OSError:
                    return errno.EIO
            lease = self._owner(name, conn)
            if lease is None:
                return errno.EPERM
            complete = len(lease.completed) == len(lease.plan)
            if lease.completed and not complete:
                self._invalidate("incomplete_owner_flush")
                return errno.EIO
            try:
                if complete:
                    self.event("owner_fsync_enter")
                    self._barrier(self.flush_barrier)
                    if self.fault == "flush_eio":
                        raise OSError(errno.EIO, "injected before fsync")
                os.fsync(self._fd)
            except OSError:
                self._invalidate("owner_fsync_error")
                return errno.EIO
            if complete:
                lease.fenced = True
                self.event("owner_fsync_complete")
            else:
                self.event("empty_fsync_no_publication")
            return 0

    def finish(self, lease):
        with self.lock:
            if (self.lease is not lease or lease.connection is None
                    or self._owner(lease.name, lease.connection) is not lease
                    or not lease.fenced or len(lease.completed) != len(lease.plan)):
                self.event("publication_reject")
                return False
            self.acks += 1
            self.event("publication_ack")
            self.lease = None
            return True

    def disconnect(self, name, conn):
        with self.lock:
            if self._owner(name, conn) is not None:
                self._invalidate("owner_disconnected")

    def unsupported(self, name, conn):
        with self.lock:
            if self._owner(name, conn) is not None:
                self._invalidate("unsupported_owner_command")


def recv_exact(sock, n):
    data = bytearray()
    while len(data) < n:
        chunk = sock.recv(n-len(data))
        if not chunk:
            raise EOFError
        data.extend(chunk)
    return bytes(data)


def option_reply(sock, option, answer, payload=b""):
    sock.sendall(struct.pack(">QIII", OPT_REPLY, option, answer, len(payload)) + payload)


class Server:
    def __init__(self, backend, path):
        self.backend = backend
        self.path = path
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.bind(path)
        os.chmod(path, 0o600)
        self.sock.listen(8)
        self.sock.settimeout(.1)
        self.stop = threading.Event()
        self.clients = []
        self.threads = []
        self.ids = itertools.count(1)
        self.errors = []
        self.external_write_received = threading.Event()

    def __enter__(self):
        self.acceptor = threading.Thread(target=self._accept, daemon=True)
        self.acceptor.start()
        return self

    def __exit__(self, *_):
        self.stop.set()
        self.acceptor.join(2)
        self.sock.close()
        for client in self.clients:
            try:
                client.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        for worker in self.threads:
            worker.join(11)
            if worker.is_alive():
                self.errors.append("worker did not terminate")
        os.unlink(self.path)
        if self.errors:
            raise AssertionError(self.errors)

    def _accept(self):
        while not self.stop.is_set():
            try:
                client, _ = self.sock.accept()
            except TimeoutError:
                continue
            client.settimeout(15)
            self.clients.append(client)
            worker = threading.Thread(target=self._serve, args=(client, next(self.ids)),
                                      daemon=True)
            self.threads.append(worker)
            worker.start()

    def _negotiate(self, sock, conn):
        sock.sendall(struct.pack(">QQH", NBD_MAGIC, IHAVEOPT, 3))
        flags, = struct.unpack(">I", recv_exact(sock, 4))
        if flags & ~3 or not flags & 1:
            return None
        while True:
            magic, option, length = struct.unpack(">QII", recv_exact(sock, 16))
            if magic != IHAVEOPT or length > 4096:
                return None
            data = recv_exact(sock, length)
            if option == OP_ABORT:
                option_reply(sock, option, REP_ACK)
                return None
            if option == OP_EXPORT_NAME:
                if not self.backend.export(data, conn, bind=True):
                    return None  # legacy EXPORT_NAME cannot send an option error
                reply = struct.pack(">QH", SIZE, TRANSMISSION_FLAGS)
                sock.sendall(reply + (b"" if flags & 2 else b"\0"*124))
                return data
            if option not in (OP_GO, OP_INFO):
                option_reply(sock, option, ERR_UNSUP)
                continue
            if length < 6:
                option_reply(sock, option, ERR_INVALID)
                continue
            name_len, = struct.unpack_from(">I", data)
            if name_len + 6 > length:
                option_reply(sock, option, ERR_INVALID)
                continue
            count, = struct.unpack_from(">H", data, name_len+4)
            if name_len+6+2*count != length:
                option_reply(sock, option, ERR_INVALID)
                continue
            name = data[4:4+name_len]
            if not self.backend.export(name, conn, bind=(option == OP_GO)):
                option_reply(sock, option, ERR_UNKNOWN)
                continue
            option_reply(sock, option, REP_INFO,
                         struct.pack(">HQH", 0, SIZE, TRANSMISSION_FLAGS))
            option_reply(sock, option, REP_INFO,
                         struct.pack(">HIII", 3, SECTOR, PAGE, MAX_REQUEST))
            option_reply(sock, option, REP_ACK)
            if option == OP_GO:
                return name

    def _serve(self, sock, conn):
        name = None
        try:
            name = self._negotiate(sock, conn)
            if name is None:
                return
            while True:
                magic, flags, kind, cookie, offset, length = struct.unpack(">IHHQQI",
                                                                          recv_exact(sock, 28))
                if magic != REQUEST_MAGIC or length > MAX_REQUEST:
                    return
                if kind == DISC:
                    return
                data = b""
                if kind == READ:
                    err, data = self.backend.read(name, conn, offset, length, flags)
                elif kind == WRITE:
                    payload = recv_exact(sock, length)
                    if name == b"external":
                        self.external_write_received.set()
                    err = self.backend.write(name, conn, offset, payload, flags)
                elif kind == FLUSH:
                    err = self.backend.flush(name, conn, offset, length, flags)
                else:
                    self.backend.unsupported(name, conn)
                    err = errno.EINVAL
                sock.sendall(struct.pack(">IIQ", REPLY_MAGIC, err, cookie) + data)
        except (EOFError, ConnectionError, TimeoutError):
            pass
        except Exception as exc:
            self.errors.append(repr(exc))
        finally:
            # Also releases a bind if an option response failed before _negotiate returned.
            with self.backend.lock:
                lease = self.backend.lease
                if lease is not None and lease.connection == conn:
                    self.backend.disconnect(lease.name, conn)
            sock.close()

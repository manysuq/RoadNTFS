#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Run the generated mixed selector on four in-memory pages. No guest required."""
import ctypes
from functools import lru_cache
from itertools import combinations, product
from pathlib import Path
import subprocess
import tempfile
import unittest

import mixed_gate as gate

# Keep marker decoding, canonical re-encoding, comparison and selection in C.
SHIM = r"""
#include <endian.h>
#include <errno.h>
#include <stdbool.h>
#include <stdint.h>
#include <string.h>
#include <zlib.h>
typedef uint8_t u8;
typedef uint32_t u32;
typedef uint64_t u64;
#define SWAP_CTL 0
static const u8 swap_cookie[32] = {0};
struct super_block { const u8 *pages[4]; };
static int rntfs_read_disk(struct super_block *sb,u64 pos,u8 *dst,size_t bytes)
{
    if (pos%4096 || pos/4096>=4 || bytes!=4096) return -EIO;
    memcpy(dst,sb->pages[pos/4096],bytes);
    return 0;
}
static u32 typed_crc(const u8 *p,size_t n) { return crc32(0,p,n); }
static u32 get_unaligned_le32(const u8 *p) { u32 v; memcpy(&v,p,4); return le32toh(v); }
static u64 get_unaligned_le64(const u8 *p) { u64 v; memcpy(&v,p,8); return le64toh(v); }
static void put_unaligned_le32(u32 v,u8 *p) { v=htole32(v); memcpy(p,&v,4); }
static void put_unaligned_le64(u64 v,u8 *p) { v=htole64(v); memcpy(p,&v,8); }
"""
ENTRY = r"""
int choose(const u8 *a,const u8 *b,const u8 *c,const u8 *d)
{
    struct super_block sb={{a,b,c,d}};
    struct typed_work work;
    struct typed_choice latest={};
    int rc=select_marker(&sb,&work,&latest);
    return rc ? rc : (int)latest.seq;
}
"""


def compile_selector(tmp):
    source = gate.mixed_kernel((gate.t.HERE / 'typed_kernel.h').read_text())
    def section(start, end):
        return source[source.index(start):source.index(end)]
    code = (SHIM + section('#define B ', 'static int ownership_cut') +
            section('struct typed_choice {', 'static u32 typed_crc(') +
            section('static u64 current_epoch(', 'static int pair(') + ENTRY)
    lib = Path(tmp) / 'selector.so'
    subprocess.run(['cc', '-shared', '-fPIC', '-O2', '-Wall', '-Wextra', '-Werror',
                    '-x', 'c', '-', '-lz', '-o', lib], input=code, text=True, check=True)
    choose = ctypes.CDLL(str(lib)).choose
    choose.argtypes = [ctypes.c_char_p] * 4
    return choose


# Each tuple gives the exact on-disk phases for one possible attempt.
# Only a committed exchange advances the mapping epoch.
PATHS = ((1, 2, 4), (1, 3), (5, 6, 7), (5, 8))
INIT = (0, 0, 0, 0, 0)
EMPTY = bytes(gate.B)


def histories(count):
    for steps in product(product(PATHS, (0, 99)), repeat=count):
        log = [INIT]
        epoch = 0
        for attempt, (states, digest) in enumerate(steps, 1):
            for state in states:
                log.append((state, len(log), attempt, epoch, digest))
            epoch += states[-1] == 4
        yield log


@lru_cache(None)
def page(record):
    return gate.mkmarker(bytes(32), *record)


def slots(*records):
    banks = [[], []]
    for record in records:
        banks[record[1] % 2].append(page(record))
    return [p for bank in banks for p in (bank + [EMPTY] * (2 - len(bank)))]


class History(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            cls.choose = staticmethod(compile_selector(tmp))

    def test_missing_middle(self):
        # FIX_ACTIVE after S1 can follow CLEAN_NEW via FIX_GUARD.
        active = (6, 5, 2, 1, 99)
        self.assertEqual(self.choose(*slots((4, 3, 1, 0, 0), active)), 5)
        self.assertLess(self.choose(*slots((7, 3, 1, 0, 0), active)), 0)

    def test_singletons(self):
        valid = {rec for log in histories(4) for rec in log}
        for rec in product(range(10), range(14), range(5), range(5), (0, 99)):
            self.assertEqual(self.choose(*slots(rec)) >= 0, rec in valid, rec)

    def test_pairs(self):
        valid = set()
        records = set()
        for log in histories(4):
            records.update(log)
            for i, rec in enumerate(log):
                for nxt in log[i+1:i+3]:
                    valid.add((rec, nxt))
        for a, b in combinations(sorted(records, key=lambda x: x[1]), 2):
            result = self.choose(*slots(a, b))
            if (a, b) in valid:
                self.assertEqual(result, b[1], (a, b))
            else:
                self.assertLess(result, 0, (a, b))

    def test_interrupted_publication(self):
        for log in histories(3):
            for i in range(2, len(log)):
                old, previous, new = log[i-2:i+1]
                for pair in ((old, new), (new, old)):
                    pages = slots(*pair, previous, previous)
                    self.assertEqual(self.choose(*pages), new[1])
                    damaged = bytearray(page(new))
                    damaged[0] ^= 1
                    pages[pages.index(page(new))] = bytes(damaged)
                    self.assertEqual(self.choose(*pages), previous[1])

    def test_limit_and_bank(self):
        limit = 1_000_000
        last = (4, 3*limit, limit, limit-1, 99)
        self.assertEqual(self.choose(*slots(last)), 3*limit)
        self.assertLess(self.choose(EMPTY, EMPTY, page(last), EMPTY), 0)
        self.assertLess(self.choose(*slots((5, 2*limit+1, limit+1, 0, 0))), 0)
        self.assertLess(self.choose(*slots()), 0)


if __name__ == '__main__':
    unittest.main()

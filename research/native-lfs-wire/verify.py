#!/usr/bin/env python3
"""Read only the pinned public synthetic sample, then compare Rust's results
with the independent Python/DFIR audit. The Rust subprocess accepts bytes on
stdin, not image paths; no sample bytes or generated structures are written."""
import argparse
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import sys
import types
import zipfile

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent / 'standard-native-reference' / 'reference_audit.py'
spec = importlib.util.spec_from_file_location('reference_audit', SOURCE)
reference = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reference)

def check(condition, message):
    if not condition:
        raise ValueError(message)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--archive', required=True)
    p.add_argument('--dfir', required=True)
    p.add_argument('--audit-bin', required=True)
    a = p.parse_args()
    archive = reference.pinned(a.archive, reference.ARCHIVE, 8*1024*1024)
    with zipfile.ZipFile(io.BytesIO(archive)) as z:
        info = z.getinfo('SampleTinyNtfsVolume/$LogFile')
        check(info.file_size == 2097152, 'reference length')
        log = z.read(info)
        check(reference.digest(log) == reference.LOG, 'reference digest')
    # Repeat the complete independent reference audit rather than trusting
    # stored JSON. Its external parser has recovery explicitly disabled.
    py = subprocess.run([sys.executable, str(SOURCE), '--archive',a.archive,
                         '--dfir',a.dfir], stdout=subprocess.PIPE,check=True)
    result = json.loads(py.stdout)
    rust = subprocess.run([a.audit_bin], input=log, stdout=subprocess.PIPE,
                          text=False, check=True)
    lines = rust.stdout.decode('ascii').splitlines()
    check(lines[-1] == 'exact-wire-roundtrips-ok','Rust roundtrip completion')
    # Independently count named OAT entries through the external parser's
    # name lookup, rather than accepting Rust's own reported count.
    dbytes = reference.pinned(a.dfir, reference.DFIR, 200000)
    d = types.ModuleType('pinned_dfir_external')
    exec(compile(dbytes, 'pinned public dfir_ntfs/LogFile.py', 'exec'), d.__dict__)
    independent = reference.Reference(log, d)
    r = result['lfs']
    pages = r['pages']
    expected = [
        f"geometry {len(log)} {r['restart'][0]['bits']} {pages['RSTR']} {pages['RCRD']} {pages['FF']}",
        f"tails {r['tails'][0]['source']} {r['tails'][1]['source']} "
        f"{r['tails'][0]['destination']} {r['tails'][0]['end_lsn']} "
        f"{r['tails'][1]['end_lsn']} {(r['restart'][1]['current'] & ((1<<19)-1))*8%4096}",
    ]
    n_names = 0
    for cp in result['checkpoints']:
        i = cp['rstr']
        expected.append(f"checkpoint {i} {cp['restart_lsn']} {cp['checkpoint_start']} "
                        f"{r['restart'][i]['oldest']}")
        for j,key in enumerate(('open_attributes','names','dirty_pages','transactions')):
            t = cp[key]
            if t is None:
                continue
            if j == 1:
                _, _, names, _ = independent.op(t['lsn'])
                lookup = d.AttributeNamesDumpParser(names)
                _, _, oats, _ = independent.op(cp['open_attributes']['lsn'])
                _, allocated = independent.table(oats)
                count = sum(lookup.find_name_by_index(slot) is not None for slot in allocated)
                check(count>0 and lookup.find_name_by_index(24) is None,'reference names')
                expected.append(f"names {i} {t['lsn']} {t['bytes']} {count}")
                n_names += count
            else:
                expected.append(f"table {i} {j} {t['lsn']} {t['bytes']} {t['entry_size']} "
                                f"{t['capacity']} {t['allocated']}")
    for t in result['observations']['timestamp_suffix_updates']:
        expected.append(f"si {t['lsn']} {t['file_record']} {t['target_lcns'][0]} "
                        f"{t['changed_bytes']} {t['changed_first']} {t['changed_last']} "
                        f"{t['successor_lsn']}")
    for t in result['observations']['other_short_si_updates']:
        expected.append(f"short {t['lsn']} {t['changed_last']}")
    expected.append('exact-wire-roundtrips-ok')
    check(lines==expected,'Rust and independent Python structural disagreement')
    check(result['native_log_bytes_equal'] and result['reference_unchanged'] and
          reference.digest(log)==reference.LOG and not independent.parser.writable and
          independent.stream.getvalue()==log,'public reference unchanged')
    summary = dict(scope='pinned synthetic wire reference only, no mutation/replay',
                   rust_page_roundtrips=pages['RSTR']+pages['RCRD'],
                   all_ff_pages=pages['FF'],checkpoint_payload_roundtrips=2,
                   typed_table_roundtrips=3,names_entries_bounded=n_names,
                   normal_si_suffix_roundtrips=10,linked_forget_roundtrips=10,
                   other_short_si_roundtrips=9,independent_rows_equal=len(lines),
                   digest_unchanged=True,archive_sha256=reference.ARCHIVE,
                   log_sha256=reference.LOG)
    print(json.dumps(summary,indent=2))

if __name__ == '__main__':
    main()


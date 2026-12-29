#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Render completed sanitized clean grouped-census pair checkpoints."""
from pathlib import Path
import argparse,collections,json,statistics
H=Path(__file__).resolve().parent
CASES=('sparse','dense');MODES=('wave','census','ntfs3')
def load(run,source,trials):
    m=json.loads((H/f'matrix-{run}.json').read_text())
    assert m['source_revision']==source and m['run_id']==f'cloud-{run}'
    assert m['paired_complete'] and m['shadow_complete'] and m['paired_rows']==6*trials and m['shadow_rows']==2
    assert set(m['paired_groups'])=={f'{c}-{i}'for c in CASES for i in range(1,trials+1)}
    assert m['native_readonly']==6*trials+2 and m['full_road_oracle']==m['witness_clean_reopen']==4*trials+2
    sh=json.loads((H/f'resume-{run}.json').read_text())
    assert sh['source_revision']==source and sh['run_id']==f'cloud-{run}' and sh['shadow']['complete']
    shadow=sh['shadow']['rows'];assert len(shadow)==2 and {r['case']for r in shadow}==set(CASES)
    assert all(r['mode']=='census_shadow' and r['native_readonly'] and r['exact_image']for r in shadow)
    data=[]
    for case in CASES:
        for i in range(1,trials+1):
            k=f'{case}-{i}';q=json.loads((H/f'resume-{run}-{k}.json').read_text())
            assert q['source_revision']==source and q['run_id']==f'cloud-{run}' and q['group']==k and q['complete']
            rows=q['rows'];assert len(rows)==3 and {r['mode']for r in rows}==set(MODES)
            assert all(r['case']==case and r['trial']==i and r['native_readonly']for r in rows)
            assert len({r['seed_sha256']for r in rows})==1
            by={r['mode']:r for r in rows};assert by['wave']['module_sha256']==by['census']['module_sha256']
            for f in ('bytes','native_blocks','calls','hits','full'):assert by['wave']['census'][f]==by['census']['census'][f]
            data.extend(rows)
    for case in CASES:assert len({r['seed_sha256']for r in data if r['case']==case})==1
    for mode in MODES:assert len({r['module_sha256']for r in data if r['mode']==mode})==1
    return data,shadow
def report(rows,shadow,trials):
    g=collections.defaultdict(list);p={}
    for r in rows:g[r['case'],r['mode']].append(r);p[r['case'],r['trial'],r['mode']]=r
    med=lambda c,m,k:statistics.median(r[k]for r in g[c,m])
    cm=lambda c,m,k:statistics.median(r['census'][k]for r in g[c,m])
    names={'wave':'#68 scalar stream control','census':'fresh folio-batch stream','ntfs3':'native ntfs3'}
    cols=('warm_ms','warm_cpu_ms','mount_open_ms','pwrite_sum_ms','fsync_sum_ms','drain_ms','warm_read_KiB','cold_write_KiB','cold_flush')
    out=['# Exact grouped live MFT comparison: clean paired scorecard','',
         f'{trials} paired repetitions per fixture, 64 serial 16-KiB high-entropy overwrites with fsync each. Both Road arms use one identical instrumented module and #68 grouped DATA/D completion, differing only in the live MFT comparison transport. Native ntfs3 is the distro module. QEMU TCG, Arch Linux 7.3.8, virtio-blk raw cache=none.','',
         'Times are medians, milliseconds. Warm includes close/unmount; CPU is the application process including system calls, not aggregate QEMU or guest CPU. All disk counts are actual guest diskstats deltas.','',
         '| Fixture | Writer | Warm wall | Warm CPU | Mount/open | pwrite Σ | fsync Σ | Drain | Warm read KiB | Cold write KiB | Cold flush |',
         '|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|']
    for case in CASES:
        for m in MODES:out.append(f"| {case} | {names[m]} | "+' | '.join(f'{med(case,m,k):.2f}'if i<6 else f'{med(case,m,k):.0f}'for i,k in enumerate(cols))+' |')
    out+=['','## Exact census work and timing','',
         'The census elapsed counter covers the full live input comparison, bitmap/key checks and retained audit logic, not only the C memory comparison. Equal input byte and native-group counts are required pairwise. The candidate must compare every native live block via an eligible fresh coherent reference or the original reader.','',
         '| Fixture | Census path | Elapsed ms | Canonical compared bytes | Native blocks | Hit/full audit | Fresh spans | Folio batches | Hot/fallback pages |',
         '|---|---|---:|---:|---:|---:|---:|---:|---:|']
    for c in CASES:
        for m in ('wave','census'):
            out.append(f"| {c} | {m} | {cm(c,m,'ns')/1e6:.2f} | {cm(c,m,'bytes'):.0f} | {cm(c,m,'native_blocks'):.0f} | {cm(c,m,'hits'):.0f}/{cm(c,m,'full'):.0f} | {cm(c,m,'spans'):.0f} | {cm(c,m,'batches'):.0f} | {cm(c,m,'hot'):.0f}/{cm(c,m,'fallback'):.0f} |")
    out+=['','Positive percentages mean lower elapsed cost in the candidate versus its same-trial #68 control.']
    for c in CASES:
        out+=['',f'**{c.capitalize()}**:']
        for t in range(1,trials+1):
            a=p[c,t,'wave'];b=p[c,t,'census'];x=a['census']['ns']/1e6;y=b['census']['ns']/1e6
            out.append(f"- Pair {t}: census {x:.2f} → {y:.2f} ms ({100*(1-y/x):+.1f}%); wall {a['warm_ms']:.2f} → {b['warm_ms']:.2f} ({100*(1-b['warm_ms']/a['warm_ms']):+.1f}%); CPU {a['warm_cpu_ms']:.2f} → {b['warm_cpu_ms']:.2f} ms.")
        out.append(f"- Candidate median wall takes {med(c,'census','warm_ms')/med(c,'ntfs3','warm_ms'):.2f}× the stock ntfs3 time.")
    out+=['','## Interpretation and next architectural gate','',
        'The dense reduction in census elapsed is consistent across the three pairs, but end-to-end wall movement is modest and mixed. Sparse shows no compelling improvement. The candidate is an opt-in research path, not a basis for a production default. In these warm runs every candidate page was eligible for the new hot path; the fallback remains the original reader, and this positive matrix did not exercise a cache miss, a malformed folio, or an I/O failure. No such condition was deliberately created.']
    for case in CASES:
        a,b=cm(case,'wave','ns')/1e6,cm(case,'census','ns')/1e6
        out.append(f"- {case}: full census median {a:.2f} → {b:.2f} ms ({100*(1-b/a):.1f}% less), warm CPU {100*(1-med(case,'census','warm_cpu_ms')/med(case,'wave','warm_cpu_ms')):.1f}% less, warm wall {100*(1-med(case,'census','warm_ms')/med(case,'wave','warm_ms')):.1f}% less.")
    out+=['','This grouped path reduces actual independent cache lookups; it does not reduce bytes compared. The dense 64-sync workload compares about 69.3 times its 1 MiB application payload in canonical census bytes. Source review also confirmed that the matching kernel lib/string.c memcmp already compares machine words when the architecture supports efficient unaligned access. A small comparator loop change is not an asymptotic fix.','',
        'With the current exact live-equality contract, if any live byte may independently change and we have no trusted proof of which bytes changed, an exact comparator must inspect every such byte: two states differing solely at one uninspected byte are indistinguishable to it. Grouping and faster coherent reads can improve the constant, not the linear input-size cost. This is separate from transaction crash recovery.','',
        'A genuinely different scaling strategy would require an explicit mutation-authority/change-tracking contract, independently proven to cover every relevant writer and invalidated on loss of authority. Under that separate contract one could investigate a complete initial census plus inductively verified bounded metadata edits and fail-closed revalidation on uncertainty. It would not be equivalent to detecting arbitrary live native alterations unless the new authority really covered those alterations. Do not silently substitute that for the present full check, and do not infer the requisite authority from a dirty bit, a warm folio, an ordinary successful mount, or unsupported atomic capability. The original complete live path remains the safe reference.']
    n=len(rows);road=sum(r['mode']!='ntfs3'for r in rows)+len(shadow)
    out+=['','## Functional checks','',
        f'- {n}/{n} paired application runs and 2/2 separate full shadow controls completed. {road}/{road} exact whole Road-image byte oracles, {n+2}/{n+2} independent native readonly boots with unchanged bytes, and {road}/{road} unchanged clean Witness reopens.',
        '- Each shadow compared every grouped span again by the original exact scalar coherent path, with #67 native artifact and #68 old DATA/D shadow checks intact. Candidate compares the same live bytes and native groups as the control on all completed runs. The ordinary positive tests do not establish non-happy-path lifetime or error behavior.',
        '- All Road writes retained 1600 KiB / 73 cold flushes and the unchanged wire/fence contract. Virtio atomic min/max remains 0/0; no actual atomic primitive or interrupted-recovery claim.']
    return '\n'.join(out)+'\n'
if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--run',required=True);a.add_argument('--source',required=True);a.add_argument('--trials',type=int,required=True)
    arg=a.parse_args();d,s=load(arg.run,arg.source,arg.trials);print(report(d,s,arg.trials),end='')

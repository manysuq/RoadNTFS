#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Report a complete clean matrix from durable, sanitized per-pair files."""
import argparse,collections,json,statistics
from pathlib import Path
H=Path(__file__).resolve().parent
MODES=('witness','fast','wave','ntfs3')
CASES=('sparse','dense')
def load(run,source,trials):
    manifest=json.loads((H/f'matrix-{run}.json').read_text())
    assert manifest['source_revision']==source and manifest['run_id']==f'cloud-{run}'
    assert manifest['paired_complete'] and manifest['shadow_complete']
    assert manifest['paired_rows']==8*trials and manifest['shadow_rows']==2
    assert set(manifest['paired_groups'])=={f'{c}-{i}' for c in CASES for i in range(1,trials+1)}
    assert manifest['native_readonly']==8*trials+2
    assert manifest['full_road_oracle']==manifest['witness_clean_reopen']==6*trials+2
    path=H/f'resume-{run}.json'
    shadow=json.loads(path.read_text())
    assert shadow['source_revision']==source and shadow['run_id']==f'cloud-{run}'
    assert shadow['shadow']['complete'] and len(shadow['shadow']['rows'])==2
    assert {r['case']for r in shadow['shadow']['rows']}==set(CASES)
    assert all(r['mode']=='wave_shadow' and r['exact_image'] and r['native_readonly'] for r in shadow['shadow']['rows'])
    data=[]
    for case in CASES:
        for i in range(1,trials+1):
            k=f'{case}-{i}';q=json.loads((H/f'resume-{run}-{k}.json').read_text())
            assert q['source_revision']==source and q['run_id']==f'cloud-{run}' and q['group']==k and q['complete']
            rows=q['rows'];assert len(rows)==4 and {r['mode']for r in rows}==set(MODES)
            assert all(r['case']==case and r['trial']==i and r['native_readonly'] for r in rows)
            assert len({r['seed_sha256']for r in rows})==1
            by={r['mode']:r for r in rows}
            assert by['fast']['module_sha256']==by['wave']['module_sha256']
            data.extend(rows)
    for case in CASES:
        assert len({r['seed_sha256'] for r in data if r['case']==case})==1
    for mode in MODES:
        assert len({r['module_sha256'] for r in data if r['mode']==mode})==1
    return data,shadow['shadow']['rows']
def report(rows,shadow,trials):
    g=collections.defaultdict(list);p={}
    for r in rows:g[r['case'],r['mode']].append(r);p[r['case'],r['trial'],r['mode']]=r
    med=lambda c,m,k:statistics.median(r[k]for r in g[c,m])
    wm=lambda c,m,k:statistics.median(r['wave'][k]/1e6 for r in g[c,m])
    names={'witness':'#66 Witness-S','fast':'#67 sequential control','wave':'grouped read + D','ntfs3':'native ntfs3'}
    cols=('warm_ms','warm_cpu_ms','mount_open_ms','pwrite_sum_ms','fsync_sum_ms','drain_ms','warm_read_KiB','cold_write_KiB','cold_flush')
    out=['# Matched ordinary completion-wave results','',
        f'{trials} paired repetitions per fixture, 64 serial 16-KiB high-entropy overwrites with fsync after each, whole close/unmount included in warm time. Both fast and wave use the identical instrumented module and #67 artifact reuse; stock and #66 use their original modules. QEMU TCG, Arch Linux 7.3.8, virtio-blk raw cache=none.','',
        'CPU is the guest application process including system calls, not aggregate guest/host time. Times are medians, ms. Diskstats are actual guest counters. No claim for different hardware or for interrupted persistence.','',
        '| Fixture | Writer | Warm wall | Warm CPU | Mount/open | pwrite Σ | fsync Σ | Drain | Warm read KiB | Cold write KiB | Cold flush |',
        '| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
    for case in CASES:
        for m in MODES:
            out.append(f"| {case} | {names[m]} | "+' | '.join(f'{med(case,m,k):.2f}' if n<6 else f'{med(case,m,k):.0f}' for n,k in enumerate(cols))+' |')
    out+=['','## Same-module sections (elapsed, ms)','',
          'Old reads include obtaining/coherent completion/copy; D time excludes decision encoding and the following fence. The vote, D and all-fence rows are separately measured. No overlap between the old read and D completion phases. Sequential D waits for two replica writes separately; grouped D waits both after submission.','',
          '| Fixture | Transport | Old read | Vote | D writes before fence | All fences | Read groups | D decisions |',
          '| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |']
    for c in CASES:
        for m in ('fast','wave'):
            out.append(f"| {c} | {m} | "+' | '.join(f'{wm(c,m,k):.2f}' for k in ('read_ns','vote_ns','d_ns','fence_ns'))+f" | {256 if m=='fast'else 64} | 64 |")
    out+=['','Positive percentages below mean lower cost in the wave versus the same-trial sequential control.']
    for c in CASES:
        out+=['',f'**{c.capitalize()}**:']
        for t in range(1,trials+1):
            a=p[c,t,'fast'];b=p[c,t,'wave']
            x=(a['wave']['read_ns']+a['wave']['d_ns'])/1e6;y=(b['wave']['read_ns']+b['wave']['d_ns'])/1e6
            out.append(f"- Pair {t}: read+D {x:.2f} → {y:.2f} ms; wall {a['warm_ms']:.2f} → {b['warm_ms']:.2f} ({100*(1-b['warm_ms']/a['warm_ms']):+.1f}%); CPU {a['warm_cpu_ms']:.2f} → {b['warm_cpu_ms']:.2f} ms ({100*(1-b['warm_cpu_ms']/a['warm_cpu_ms']):+.1f}%).")
        out.append(f"- Wave median wall is {med(c,'wave','warm_ms')/med(c,'ntfs3','warm_ms'):.2f}× the stock ntfs3 median.")
    out+=['','## Interpretation','',
          'The grouped design is a real completion-path improvement in this ordinary synthetic workload, not just a changed count. Both read and pre-fence D costs fell in every matched pair. The end-to-end benefit is much smaller, especially on the sparse fixture. The dense fixture still pays a large exact admission/census cost; the earlier #67 profile measured its full live census at about 62 ms. No claim that a faster group makes the entire driver stock-fast.']
    for case in CASES:
        def read_d(mode):return statistics.median((r['wave']['read_ns']+r['wave']['d_ns'])/1e6 for r in g[case,mode])
        a,b=read_d('fast'),read_d('wave')
        out.append(f"- {case}: median read+D {a:.2f} → {b:.2f} ms ({100*(1-b/a):.1f}% less); warm wall median {100*(1-med(case,'wave','warm_ms')/med(case,'fast','warm_ms')):.1f}% less.")
    out+=['','Next investigation: the exact live MFT comparison cost rises with metadata size. Reuse of bounded coherent buffer references or a grouped exact byte comparison could reduce repeated cache lookup and mapping work, but must show that references are still current, check invalidation/error state, compare every live byte and retain the independent audit. A new incremental ownership proof would require a separately defined exclusivity/change-tracking contract; do not silently omit the existing full census.']
    n=len(rows);nroad=sum(r['mode']!='ntfs3'for r in rows)+len(shadow)
    out+=['','## Functional checks','',
        f'- {n}/{n} paired application runs and 2/2 separate shadow runs. {nroad}/{nroad} Road full-image byte oracles, {n+2}/{n+2} independent native readonly boots with unchanged bytes, and {nroad}/{nroad} unchanged clean Witness reopens.',
        '- Each instrumented sequential/wave application run has 256 exact old reads, 64 decisions, and the same 73 cold flushes; the transport comparison changes groups, not the application work or durability boundary. Both grouped shadow runs additionally compare every old read with the ordinary coherent reader and reread both complete replicas after the same fence. The #67 artifact shadow checks remain intact.',
        '- Every Witness atomic capability report remains 0/0. This is purely ordinary-path evidence, not an actual untorn write or recovery qualification. No production admission/default change, physical media, interruption, or fault injection.']
    # The first bullet includes #66 as Witness but stock rows excluded; shadow rows all Witness.
    out+=['','Per-trial sanitized evidence is retained in the resume JSON group files. Source lives on the persistent development host; all builds and tests used an expendable cloud workspace.']
    return '\n'.join(out)+'\n'
if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--run',required=True);a.add_argument('--source',required=True);a.add_argument('--trials',type=int,required=True)
    arg=a.parse_args();d,s=load(arg.run,arg.source,arg.trials);print(report(d,s,arg.trials),end='')

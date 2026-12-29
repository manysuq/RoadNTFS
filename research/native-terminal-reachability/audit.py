#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-only
"""Read-only pinned LFS terminal-record / checkpoint reachability audit."""
import argparse,collections,hashlib,io,json,runpy,struct,subprocess,types,zipfile
from pathlib import Path
HERE=Path(__file__).resolve().parent
R=runpy.run_path(str(HERE.parent/'standard-native-reference'/'reference_audit.py'))
LIFE=runpy.run_path(str(HERE.parent/'native-lfs-lifecycle'/'verify.py'))
F=R['unpack'];U=R['u'];check=R['check']
LINUX='45676171f914fe06f4c1deabb2f190beddbcb88e188c9118310736afc2baee0b'
THREEG='fb334fd173dc8050ce65916aebc875aa0e71e58c299fc8afc68bcc0f10abaaa7'
OPS={7:'SI_or_resident_update',19:'prepare',26:'commit',27:'forget'}
def hist(items):
    return {str(k):v for k,v in sorted(collections.Counter(items).items())}
def source_audit(linux,threeg):
    a=R['pinned'](linux,LINUX,2*1024*1024).decode()
    b=R['pinned'](threeg,THREEG,2*1024*1024).decode()
    # Digest-pinned source assertions. These establish source-level reader
    # behavior, not an actual mount/replay or normative native producer.
    def anchored(s,needle,start=0):
        i=s.index(needle,start);return s.count('\n',0,i)+1
    replay=a.index('int log_replay(')
    analyze=a.index('next_log_record_analyze:',replay)
    redo=a.index('do_redo_1:',analyze)
    undo=a.index('do_undo_action:',redo)
    facts={
      'linux_analysis_next_after_checkpoint':anchored(a,'err = read_next_log_rec(log, lcb, &rec_lsn);',analyze),
      'linux_new_slot_active':anchored(a,'tr->transact_state = TransactionActive;',analyze),
      'linux_clr_undo_next':anchored(a,'tr->undo_next_lsn = frh->client_undo_next_lsn;',analyze),
      'linux_prepared':anchored(a,'tr->transact_state = TransactionPrepared;',analyze),
      'linux_committed':anchored(a,'tr->transact_state = TransactionCommitted;',analyze),
      'linux_forget_frees_slot':anchored(a,'case ForgetTransaction:\n\t\tfree_rsttbl_idx(trtbl, transact_id);',analyze),
      'linux_redo_dirty_floor':anchored(a,'if (rec_lsn < le64_to_cpu(dp->oldest_lsn))',redo),
      'linux_redo_calls_action_with_lsn':anchored(a,'do_action(log, oe, lrh, t16, data, dlen, rec_len, &rec_lsn);',redo),
      'linux_only_active_undo':anchored(a,'if (TransactionActive != tr->transact_state || !tr->undo_next_lsn)',undo),
      'linux_undo_without_redo_lsn':anchored(a,'do_action(log, oe, lrh, t16, data, dlen, rec_len, NULL);',undo),
      'linux_home_current_lsn_check':anchored(a,'if (*rlsn > lsn)'),
      'linux_home_sets_update_lsn':anchored(a,'rec->rhdr.lsn = t64;'),
      'linux_native_transaction_slot_check':anchored(a,'(tr - sizeof(struct RESTART_TABLE)) %'),
      'linux_root_range':anchored(a,'lsn >= le64_to_cpu(client->oldest_lsn)'),
      'linux_client_identity_selection':anchored(a,'memcmp(&hdr->client, &lcb->client,'),
      'linux_scan_tail_current':anchored(a,'log->ra->current_lsn = tail_page->record_hdr.last_end_lsn;'),
      'linux_reader_tail_promotion':anchored(a,'page->rhdr.lsn = page->record_hdr.last_end_lsn;'),
      '3g_forget_scan':anchored(b,'== const_cpu_to_le16(ForgetTransaction))',b.index('static void mark_transactions(')),
      '3g_initial_cutoff':anchored(b,'committed_lsn = sle64_to_cpu(rcli->client_restart_lsn);'),
      '3g_tail_cutoff':anchored(b,'committed_lsn = sle64_to_cpu(rph->last_end_lsn);'),
    }
    check(redo>analyze and undo>redo,'source analysis/redo/undo layout')
    return facts

def interval_rows(r,rr,cp):
    # #78 independent, exact physical fragment coverage and dependency
    # qualification first. Reuse its bounded sample-only reader, not
    # a general restart-selection rule.
    facts,deps=LIFE['interval'](r,rr,cp)
    rows=[];lsn=rr['oldest'];seen=set()
    while True:
        check(lsn not in seen and rr['oldest']<=lsn<=rr['current'],'interval')
        seen.add(lsn);h,b=r.lookup(lsn);rows.append(h)
        if lsn==rr['current']:break
        logical,off=r.parser.lsn_to_offset(lsn);off+=48+((len(b)+7)//8)*8
        while off>4096:logical+=1;off=64+off-4096
        if off>4048:logical+=1;off=64
        lsn=r.parser.offset_to_lsn(logical,off,r.parser.lsn_to_seqnum(lsn))
    check(len(rows)==facts['records'] and cp['checkpoint_start'] in seen,'interval coverage')
    return rows,facts,deps

def root_facts(r,rr,cp,si):
    rows,facts,deps=interval_rows(r,rr,cp);lsns={x['lsn'] for x in rows}
    actions={h['lsn']:r.op(h['lsn'])[1] for h in rows if h['type']==1}
    after={k:v for k,v in actions.items() if k>cp['checkpoint_start']}
    dpt=[]
    if cp['dirty_pages']:
        _,_,red,_=r.op(cp['dirty_pages']['lsn']);table,entries=r.table(red)
        for off in sorted(entries):
            flags,attr,n,lc,base,floor=F(red,off,'4I2Q')
            check(flags==0xffffffff and lc*8+32<=table['entry_size'],'DPT entry')
            dpt.append(dict(target=attr,transfer=n,lcns=list(F(red,off+32,str(lc)+'Q')),base_vcn=base,oldest=floor))
    retained=[];eligible=[]
    for x in si:
        if x['update_lsn'] not in lsns:continue
        check(x['forget_lsn'] in lsns,'retained SI without terminal in observed root')
        retained.append(x['update_lsn'])
        for dp in dpt:
            v=x['target_vcn'];at=v-dp['base_vcn']
            if dp['target']==24 and 0<=at<len(dp['lcns']) and x['update_lsn']>=dp['oldest']:
                check(at+2<=len(dp['lcns']) and dp['lcns'][at:at+2]==x['target_lcns'],'DPT exact physical membership')
                eligible.append(x['update_lsn'])
    return dict(rstr=rr['page'],current=rr['current'],oldest=rr['oldest'],
        checkpoint_start=cp['checkpoint_start'],record_incidences=len(rows),
        action_hist=hist(o.get_redo_operation() for o in actions.values()),
        analysis_after_checkpoint_action_hist=hist(o.get_redo_operation() for o in after.values()),
        transaction_table=cp['transactions'],dirty_dependencies=sorted(deps),dirty_entries=dpt,
        fragment_coverage={k:facts[k] for k in ('fragments','circular','tail2','tail3','unique2','unique3')},
        si_retained=retained,si_before_checkpoint=[k for k in retained if k<cp['checkpoint_start']],
        si_after_checkpoint=[k for k in retained if k>cp['checkpoint_start']],
        si_matching_checkpoint_dpt=eligible)

def audit(archive,dfir,linux,threeg,roundtrip):
    src=source_audit(linux,threeg)
    zipped=R['pinned'](archive,R['ARCHIVE'],8*1024*1024)
    code=R['pinned'](dfir,R['DFIR'],200000)
    d=types.ModuleType('pinned_dfir_external')
    exec(compile(code,'pinned public dfir LogFile.py','exec'),d.__dict__)
    with zipfile.ZipFile(io.BytesIO(zipped)) as z:
        def entry(name,n,sha):
            key='SampleTinyNtfsVolume/'+name
            check(z.getinfo(key).file_size==n,'bounded member')
            raw=z.read(key);check(len(raw)==n and R['digest'](raw)==sha,'member digest')
            return raw
        log=entry('$LogFile',2097152,R['LOG'])
        part=entry('partition.dd',7340032,R['PARTITION'])
    volume=R['SampleVolume'](part,log);r=R['Reference'](log,d);cp=r.checkpoints()
    selected=r.timestamp_updates(volume)
    raw=list(r.parser.parse_ntfs_records(False))
    actions=[x for x in raw if isinstance(x,d.NTFSLogRecord)]
    by={x.lsn:x for x in actions};check(len(by)==len(actions)==779 and len(raw)==791,'raw count')
    terminal=[x for x in actions if x.get_redo_operation() in (19,26,27)]
    check(hist(x.get_redo_operation() for x in terminal)=={'19':7,'27':104},'terminal counts')
    frames=bytearray();shape=collections.Counter();forget_shapes=collections.Counter()
    opaque=set();zero_opaque=0;forget_slots=collections.Counter()
    chains={};chainlen=collections.Counter();previous_ops=collections.Counter()
    for x in terminal:
        h,act,rd,ud=r.op(x.lsn);_,payload=r.lookup(x.lsn)
        check(payload==x.buf and rd==x.get_redo_data() and ud==x.get_undo_data(),'complete terminal parser agreement')
        logical,off=r.parser.lsn_to_offset(x.lsn)
        check(off+48+len(payload)<=4096 and len(h['source_pages'])==1,'single page terminal')
        header=r.pages[r.source(logical)][0][off:off+48]
        frame=header+payload;frames.extend(struct.pack('<I',len(frame))+frame)
        key=(act.get_redo_operation(),act.get_undo_operation(),len(payload),act.get_redo_length(),
             act.get_undo_length(),act.get_target_attribute(),act.get_lcns_to_follow())
        shape[key]+=1
        if key[0]!=27:continue
        f=F(payload,0,'12Hq')
        forget_shapes[f]+=1;opaque.add(payload[32:]);zero_opaque+=payload[32:]==b'\0'*8
        forget_slots[h['tx']]+=1
        check(h['tx']==24 and h['client']==0 and h['undo_next']==0 and h['prev']!=0 and h['flags']==0,'forget header')
        cursor=h['prev'];count=0;prior=h['lsn']
        previous_ops[by[cursor].get_redo_operation()]+=1
        while cursor:
            check(cursor in by and cursor<prior and cursor not in chains,'distinct complete backward chains')
            hh,_=r.lookup(cursor)
            check(hh['type']==1 and hh['tx']==h['tx'] and hh['client']==h['client'],'same client/slot chain')
            chains[cursor]=h['lsn'];count+=1;prior=cursor;cursor=hh['prev']
        chainlen[count]+=1
    # Roundtrip only the actual observed records as a binary PIPE. Never
    # save opaque bytes, native sample files or candidate output in repo.
    got=subprocess.check_output([str(Path(roundtrip).resolve())],input=bytes(frames))
    check(got==frames,'all native terminal bytes exact Rust/Python agreement')
    check(len(chains)==639 and sum(chainlen.values())==104 and len(opaque)==26 and zero_opaque==20,'chain and opaque counts')
    si=[]
    for x in selected['timestamp_suffix_updates']:
        h,a,redo,undo=r.op(x['lsn']);hh,t,rr,uu=r.op(x['successor_lsn'])
        check(h['prev']==h['undo_next']==hh['undo_next']==0 and hh['prev']==h['lsn']
              and chains[h['lsn']]==hh['lsn'] and not rr and not uu,'one-action SI episode')
        file=volume.file(x['file_record']);home=U(file,8,'Q')
        current=file[88:152]
        si.append(dict(update_lsn=h['lsn'],forget_lsn=hh['lsn'],slot=h['tx'],
            file_record=x['file_record'],target_vcn=a.get_target_vcn(),target_lcns=a.get_lcns_for_page(),
            update_prev=h['prev'],update_undo_next=h['undo_next'],forget_undo_next=hh['undo_next'],
            current_file_lsn=home,home_matches_redo=current==redo,home_matches_undo=current==undo))
    roots=[root_facts(r,rr,c,si) for rr,c in zip(r.rstr,cp)]
    check([x['record_incidences'] for x in roots]==[4,80],'root intervals')
    check([len(x['si_retained']) for x in roots]==[0,4],'SI retention')
    check(all(x['transaction_table'] is None and not x['si_after_checkpoint'] for x in roots),'not live SI analysis')
    check(roots[1]['si_matching_checkpoint_dpt']==roots[1]['si_retained'] and roots[1]['si_before_checkpoint']==roots[1]['si_retained'],'previous dirty-table SI coverage')
    check(all(x['home_matches_redo'] and x['current_file_lsn']==x['update_lsn']
            for x in si if x['update_lsn'] in roots[1]['si_retained']),'sample newer home matches retained action')
    check(sum(x['home_matches_redo'] and x['current_file_lsn']==x['update_lsn'] for x in si)==8 and not any(x['home_matches_undo'] for x in si),'home observation')
    check(r.stream.getvalue()==log and R['digest'](log)==R['LOG'] and R['digest'](part)==R['PARTITION'],'sample unchanged')
    return dict(scope='pinned static 512B-cluster sample and reader source; no mount/replay or new producer',
        digests={'archive':R['ARCHIVE'],'log':R['LOG'],'partition':R['PARTITION'],'dfir':R['DFIR'],'linux_fslog':LINUX,'3g_recover':THREEG},
        raw_records=len(raw),raw_actions=len(actions),raw_redo_hist=hist(x.get_redo_operation() for x in actions),
        terminal_exact_roundtrips=len(terminal),terminal_record_bytes_excluding_framing=len(frames)-4*len(terminal),
        terminal_shapes=[{'fields':list(k),'count':v} for k,v in sorted(shape.items())],
        forget_wire_fields=[{'fields':list(k),'count':v} for k,v in sorted(forget_shapes.items())],
        forget_opaque_tail_distinct_patterns=len(opaque),forget_zero_opaque_tail_cases=zero_opaque,
        forget_slot_hist={str(k):v for k,v in sorted(forget_slots.items())},forget_closed_backward_chains=len(terminal)-7,
        forget_chain_predecessor_actions=len(chains),forget_chain_lengths={str(k):v for k,v in sorted(chainlen.items())},
        forget_immediate_previous_redo_hist={str(k):v for k,v in sorted(previous_ops.items())},
        si_pairs=si,roots=roots,reader_source_anchors=src,
        exact_input_unchanged=True,native_replay_executed=False,native_commit_records_observed=0,
        qualified_producer_decision=False,reason='missing target-profile ordered native producer states and durable reachability/recovery proof')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    for a in ('archive','dfir','linux','threeg','roundtrip'):p.add_argument('--'+a,required=True)
    a=p.parse_args()
    print(json.dumps(audit(a.archive,a.dfir,a.linux,a.threeg,a.roundtrip),indent=2))

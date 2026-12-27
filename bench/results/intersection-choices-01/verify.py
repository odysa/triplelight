"""Offline proof checks. Run from the packet root with python3 -IB verify.py."""
import sys,json,re,gzip,importlib.util,base64
from collections import Counter,defaultdict
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from fixture import HERE,COUNT,INV,GRAPH,INDEX,JARS,JDK,answers,actual,check,digest,dump,graph,loads,members,parse_query,read,schedule,sha,wires

def wire(v):return (json.dumps(v,sort_keys=True,separators=(',',':'),allow_nan=False)+'\n').encode()
BLOBS=read(HERE/'bindings.json')
USED=set()
OBSERVED={}

def payload(h):
    check(re.fullmatch('[a-f0-9]{64}',h),'binding key')
    USED.add(h)
    data=gzip.decompress(base64.b64decode(BLOBS[h],validate=True))
    check(sha(data)==h,'body digest')
    return data

def oracle(f,path):
    spec=importlib.util.spec_from_file_location('oracle_'+f,path)
    mod=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=mod
    spec.loader.exec_module(mod)
    return mod

def profile_harness():
    log=HERE/'profiles/harness.txt'
    check(digest(log)=='7ef3ac18382f012c42f6381f50e4b2facb6fa4bb6bfbdb8a5c26cced7fb03797','harness receipt')
    lines=log.read_text().splitlines()
    check(lines[-1]=='PASS 160 before/after cases, 30 byte-equivalent repr-1 records, 6 configured interruption comparisons, serial fallback checked','harness totals')
    observed=[]
    for line in lines:
        if ' profiles ' not in line:continue
        label,stream,left,right,retained_before,retained_after,records=re.fullmatch(
            r'(\S+) (logger|silent) profiles (\d+) (\d+) retained counts (\d+) (\d+) legacy records (\d+)',line).groups()
        modes=label in ('cursor','packed','auto')
        rows=[2,2,2,2,2,3,65,2,1,2]
        q=[n if modes and (stream=='logger' or (label=='auto' and 2<=n<=8)) else 0 for n in rows]
        expect=(sum(rows) if modes else 0,sum(q),sum(rows[:-1]) if modes else 0,sum(q[:-1]),10 if modes and stream=='logger' else 0)
        check(tuple(map(int,[left,right,retained_before,retained_after,records]))==expect,line)
        observed.append((label,stream))
    check(len(set(observed))==16,'harness coverage')
    return {'case_pairs':160,'byte_identical_logs':30,'interruption_comparisons':6}

def logical(case,env,admission):
    # One decision per selected synthetic star. Two-input short and missing
    # predicate paths are independently checked by the physical oracle.
    policy=env.get('TL_REPR_INTERSECT')
    if not admission or policy not in ('cursor','packed','auto'):return 0,0
    k=len(case.arms)
    need='TL_REPR_LOG' in env or (policy=='auto' and 2<=k<=8)
    return k,k if need else 0

def verify(f):
    folder=HERE/f
    plan,jobs=schedule(f)
    check(digest(folder/'INDEX')==INDEX[f],'native index')
    index=read(folder/'INDEX')
    rec=read(folder/'receipt.json')
    report=read(folder/'admission.json')
    check(report['index']==INDEX[f] and report['passed']==report['expected']==len(plan['calls']) and not report['errors'],'slot census')
    check(plan['revision']=='b034a321791328c1872c5d1307038f3c7e1ab5b2','base')
    check(plan['overlay']==sha(gzip.decompress((HERE/'profiles/repr136.patch.gz').read_bytes())),'overlay')
    check(index['plan.json']==digest(folder/'plan.json') and index['graph.nt']==sha(graph(f)),'inputs')
    check(index['final.json']==sha(wire(plan['binaries'])),'build identity')
    # The registered Python files ended with a second newline. The source
    # tree stores one. Restore that byte only for the four known files
    # when reconstructing the historical attestations.
    check(set(plan['kit']) == {'admit.py', 'oracle.py', 'source.json'}, 'kit files')
    for name, expected in plan['kit'].items():
        raw = (folder / name).read_bytes()
        if name in ('admit.py', 'oracle.py'):
            raw += b'\n'
        check(sha(raw) == expected, 'registered scoring kit')
    ref=oracle(f,folder/'oracle.py')
    check(ref.graph()==graph(f),'independent graph reproduction')
    pos=bytes.fromhex((folder/'pos.hex').read_text())
    check(sha(pos)==index['image/pos'],'POS digest')
    layout=ref.decode(pos)
    cases={c.name:c for c in ref.CASES}
    check(len(cases)==report['cases']==report['paired'] and set(cases)==set(report['verified']),'configurations')
    check(set(rec['jena'])==set(jobs),'ARQ query census')
    check(rec['arq']['mode']=='jdk=21.0.1+12-29 triples=11748 strict=true optimizerOff=true valueExtensions=false','ARQ settings')
    check(rec['arq']['status']=={n:'ok' for n in jobs},'ARQ completion')
    ledger=rec['arq']['ledger']
    check(ledger['java']==JDK and ledger['jars']==digest(HERE/'jars.json')==JARS,'Java pin')
    runner=(folder if f=='original' else HERE)/'ReprJena.java'
    check(digest(runner)==ledger['ReprJena.java'],'ARQ harness identity')
    check(ledger['inputs']=={'queries.tsv':sha(wires(jobs)),'graph.nt':GRAPH[f]},'ARQ input pins')
    arq={}
    for q,w in jobs.items():
        out=actual(payload(rec['jena'][q]),w)
        check(out==answers(f,w),('ARQ/independent mismatch',f,q))
        arq[q]=out
    mapping={w:q for q,w in jobs.items()}
    requested=[w for q,w in jobs.items() if q.startswith('q') and w!=INV]
    distinct_ids=set()
    for w in requested:
        kind,arms=parse_query(w)
        alt='SELECT '+(COUNT if kind=='ids' else '?s')+' WHERE '+w.split(' WHERE ',1)[1]
        a,b=(arq[mapping[w]],arq[mapping[alt]])
        ids,count=(a,b) if kind=='ids' else (b,a)
        check(int(count[1][0][0][2])==len(ids[1]),'ARQ count/member disagreement')
        distinct_ids.add(ids[1])
    total=Counter()
    assigned=set()
    roles=defaultdict(Counter)
    loggroups=defaultdict(set)
    profile_rows=[]
    axes=Counter()
    states=Counter()
    summaries=[]
    for n,c in cases.items():
        desc=report['verified'][n]
        strategy,details,log,access=ref.expected(c,layout)
        check(desc==dict(strategy=strategy.split()[1],physical=details,logged=log is not None,
                         matches=len(c.keys),direct_frames=[a[1] for a in access]),(n,'EXPLAIN fields'))
        terms=arq[mapping[c.sparql]][1]
        if c.output=='count':check(int(terms[0][0][2])==len(c.keys),(n,'registered count'))
        else:check([row[0][2] for row in terms]==[f'urn:s:{s:05}' for s in c.keys],(n,'registered members'))
        state=re.search(r'reader=(\w+)',details[0])[1] if details else 'no_decision'
        states[state]+=1
        if len(details)>1:states['completed_count_fallback']+=1
        summaries.append([f,n,mapping[c.sparql],','.join(map(str,c.arms)),c.output,str(len(c.keys)),state,str(len(details)>1)])
    for c in plan['calls']:
        slot=f"{c['slot']:03}"
        role=c['role']
        kind=c['kind']
        req=dict(slot=c['slot'],binary=plan['binaries'][role],role=role,argv=c['argv'],env=c['env'])
        check(index[slot+'/status']==sha(b'0\n') and index[slot+'/request']==sha(wire(req)),(slot,'native request'))
        if c['case']:
            n=c['case']['name']
            spec=cases[n]
            check(spec.sparql==c['argv'][2],(slot,'registered query text'))
            roles[n][role,kind]+=1
            receipt=rec['logged'].get(slot)
            expected=ref.expected(spec,layout)[2] if 'TL_REPR_LOG' in c['env'] else None
            check((receipt is not None)==(expected is not None) and receipt==index.get(slot+'/repr'),(slot,'log presence'))
            if receipt:
                check(wire(loads(payload(receipt)))==wire(expected),(slot,'log mismatch'))
                loggroups[n].add(receipt)
            if role=='candidate':
                decision=report['verified'][n]['physical']
                before,after=logical(spec,c['env'],decision)
                profile_rows.append([f,kind,n,str(len(spec.arms)),str('TL_REPR_LOG' in c['env']),str(before),str(after)])
                axes[kind,'cases']+=1
                axes[kind,'before']+=before
                axes[kind,'after']+=after
        if c['argv'][0]!='query':continue
        record=rec['native'][slot]
        h=record['body']
        w=c['argv'][2]
        check(h==index[slot+'/out'] and record['query']==mapping[w],(slot,'body binding'))
        data=actual(payload(h),w)
        check(data==arq[mapping[w]],(slot,'native differs from ARQ'))
        assigned.add(slot)
        total[role]+=len(data[1])
    check(assigned==set(rec['native']) and len(assigned)==(118 if f=='original' else 24),'answer coverage')
    check(all(len(v)==1 for v in loggroups.values()),'logger identity across native arms')
    check(len(rec['logged'])==4*len(loggroups),'untouched sidecars')
    for n in cases:
        expected=Counter((r,k) for r in ('base','candidate') for k in (['query','explain','plain'] if n in ref.PLAIN else ['query','explain']))
        check(roles[n]==expected,(n,'role census'))
    groups={k:{field:axes[k,field] for field in ('cases','before','after')} for k in ('query','explain','plain')}
    status={'registered_texts':len(requested),'configurations':len(cases),'predicate_sets':len({frozenset(parse_query(w)[1]) for w in requested}),
            'membership_sets':len(distinct_ids),'jena_including_inventory_and_complements':len(jobs),
            'native_outputs':len(assigned),'native_slots':len(plan['calls']),'rows_including_repeated_inventory':dict(total),
            'identical_logger_groups':len(loggroups),'reader_states_and_fallbacks':dict(states),'structural_profile_requests':groups}
    OBSERVED[f]=(jobs,arq,summaries)
    return status,summaries,profile_rows

def contrast():
    def members_for(f,w):
        q,a,_=OBSERVED[f]
        ids='SELECT ?s WHERE '+w.split(' WHERE ',1)[1]
        key=next(k for k,v in q.items() if v==ids)
        return {int(r[0][2].rsplit(':',1)[-1]) for r in a[key][1]}
    def labels(f,w):
        jobs=OBSERVED[f][0]
        return next(k for k,v in jobs.items() if v==w)
    jobs,_,rows=OBSERVED['inverted']
    result=[['case','original','inverted','output','original_size','inverted_size','removed_ids','added_ids']]
    for _,name,q,_,kind,*_ in rows:
        w=jobs[q]
        original=members_for('original',w)
        inverted=members_for('inverted',w)
        fmt=lambda s:','.join(map(str,sorted(s))) or '-'
        result.append([name,labels('original',w),q,kind,str(len(original)),str(len(inverted)),fmt(original-inverted),fmt(inverted-original)])
    changes={r[0]:r[-2:] for r in result[1:]}
    check(changes=={'small31':['-','-'],'small32':['-','159'],'small':['159','-'],
        'short64':['-','-'],'general65':['159','193'],'general65-ids':['159','193'],
        'stride2':['160','159'],'ids':['160','159']},'observed membership contrasts')
    return result

def main():
    summary={}
    case_rows=[['fixture','case','query_id','predicates','output','matches','reader_state','count_fallback']]
    logic_rows=[['fixture','mode','case','arms','logger_requested','base_model','candidate_model']]
    for f in GRAPH:
        summary[f],cases,logic=verify(f)
        case_rows.extend(cases)
        logic_rows.extend(logic)
    summary['standalone_harness']=profile_harness()
    check(USED==set(BLOBS),'payload census')
    changes=contrast()
    if len(sys.argv)>1:
        dest=Path(sys.argv[1])
        dest.mkdir()
        for filename,rows in [('cases.tsv',case_rows),('logical.tsv',logic_rows),('contrasts.tsv',changes)]:
            (dest/filename).write_text(''.join('\t'.join(r)+'\n' for r in rows))
    print(dump(summary),end='')

if __name__=='__main__':main()

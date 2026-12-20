#!/usr/bin/env python3
"""Cross-read every small gated fixture and check input-derived typed SPARQL bags."""
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
import argparse
import json
import sys


def broad(lines, case, pattern):
    rows = set()
    for line in lines:
        match = pattern.fullmatch(line.strip())
        if not match:
            raise ValueError("unexpected non-IRI triple")
        rows.add(match.groups())
    for col in range(3):
        pairs = defaultdict(list)
        singles = defaultdict(int)
        for row in rows:
            key = tuple(v if i != col else None for i, v in enumerate(row))
            pairs[key].append(row[col])
            singles[row[col]] += 1
        key = min(pairs, key=lambda k: (-len(pairs[k]), k))
        bound = " ".join(f"<{v}>" if v else "?s" for v in key)
        yield case("two-bound", f"SELECT ?s WHERE {{ {bound} }}", tuple(pairs[key]))
        value = min(singles, key=lambda k: (-singles[k], k))
        fields = ["?x", "?y", "?z"]
        fields[col] = f"<{value}>"
        counted = fields[(col+1)%3]
        yield case("count", f"SELECT (COUNT({counted}) AS ?n) WHERE {{ {' '.join(fields)} }}", (str(singles[value]),))


def run(args):
    sys.path.insert(0, str(args.harness))
    sys.path.insert(0, str(args.harness/'wdbench'))
    from layout_trials import controls, store_files
    from worker import session
    sys.path.insert(0, str(args.oracle))
    from pos_queries import Case, TRIPLE, workload, typed_bag, digest, sha, file_hash
    builds = list(map(json.loads, (args.stores/'rebuilds.jsonl').read_text().splitlines()))
    workers = {"http":args.release/'triplelight', "ids":args.release/'wdbench-ids'}
    hashes = {key:file_hash(path) for key, path in workers.items() if key=="http" or key in args.modes}
    if len(builds)!=44 or any(b["status"]!="ok" or b["binary_sha256"]!=hashes["http"] for b in builds):
        raise ValueError("wrong prepared stores or binary")
    escaped=0
    with (args.output/'cases.jsonl').open('x') as cases_file,(args.output/'queries.jsonl').open('x') as outputs:
        for label in ("bsbm","grid","lubm","single"):
            source=args.inputs/f"{label}.nt"
            source_sha256=file_hash(source)
            lines=source.read_text().splitlines()
            cases=[*workload(lines,12),*broad(lines,Case,TRIPLE)]
            expected=[]
            for index,c in enumerate(cases):
                row=dict(label=label,index=index,kind=c.kind,query=c.text,sha256=sha(c.text.encode()),source=source_sha256,
                         expected=digest(c.answers),count=len(c.answers))
                print(json.dumps(row,separators=(',',':')),file=cases_file)
                expected.append(row)
            cases_file.flush()
            for b in builds:
                if b['suite']!=label:continue
                arm=b['variant']+('-fast' if b['fast_v5'] else '')
                folder=args.stores/label/arm
                db=folder/'db'
                if b['files']!=store_files(db,4) or b['source_sha256']!=expected[0]['source']:
                    raise ValueError("store or input drift")
                for enabled in (0,1):
                    for mode,exe in workers.items():
                        if mode not in args.modes:continue
                        config=SimpleNamespace(store=db, cache_mb=64, timeout=10, memory_mb=128, max_rows=100000,
                                               max_bytes=16<<20, grace=2, startup_timeout=15, expected_triples=65537)
                        with controls("off","off",folder,{"TL_FAST_V5":str(enabled)}), session(mode,exe,config) as worker:
                            for i,c in enumerate(cases):
                                for repeat in (0,1):
                                    receipt=dict(label=label,index=i,arm=arm,fast_v5=enabled,mode=mode,repeat=repeat,
                                                 binary=hashes[mode],pos=b['files']['pos']['sha256'])
                                    try:
                                        record,body=worker.ask(c.text.encode())
                                        receipt.update(record)
                                        if record['status']=='ok':
                                            values=typed_bag(c.kind,body)
                                            got=digest(values)
                                            receipt.update(actual=got,count=len(values))
                                            if got!=expected[i]['expected'] or len(values)!=expected[i]['count'] or record.get("id_rows",len(values))!=len(values):
                                                receipt['status']='wrong_answer'
                                    except Exception as ex:
                                        receipt.update(status="error",error=repr(ex))
                                    print(json.dumps(receipt,separators=(',',':')),file=outputs)
                                    escaped += int(receipt['status']!='ok')
                            outputs.flush()
                print(label,arm,'failures',escaped,flush=True)
    return bool(escaped)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ('harness','oracle','inputs','release','stores','output'):
        parser.add_argument(name,type=Path)
    parser.add_argument("--modes",nargs="+",choices=["http","ids"],default=["http","ids"])
    args=parser.parse_args()
    args.output.mkdir()
    sys.exit(run(args))

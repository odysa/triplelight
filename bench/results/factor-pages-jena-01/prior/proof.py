"""Finite independent stream, crossover and exact term checks for two page templates."""
from collections import defaultdict
from hashlib import sha256
from pathlib import Path
import json
import struct

HERE = Path(__file__).resolve().parent
Q = "http://www.wikidata.org/entity/Q"
P = "http://www.wikidata.org/prop/direct/P"
VARS = ["x1", "x2", "x3"]
PAGES = "52c1315bac2e1d923e3838b2a53eba557ae19ce1f1739b8633b0875d2de5ac00"
TOTAL = {155: 3798059560441, 158: 368869491}


def need(test, reason):
    if not test:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def compact(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False).encode() + b"\n"


def unique(pairs):
    obj = dict(pairs)
    need(len(obj) == len(pairs), "duplicate member")
    return obj


def expected_body(rows):
    bindings = [{v: {"type": "uri", "value": value} for v, value in zip(VARS, row, strict=True)} for row in rows]
    return compact({"head": {"vars": VARS}, "results": {"bindings": bindings}})[:-1]


def validate(body, rows):
    obj = json.loads(body, object_pairs_hook=unique)
    need(set(obj) == {"head", "results"} and obj["head"] == {"vars": VARS}, "projection")
    need(set(obj["results"]) == {"bindings"}, "shape")
    bindings = obj["results"]["bindings"]
    need(type(bindings) is list and len(bindings) == len(rows), "row count")
    for item, row in zip(bindings, rows, strict=True):
        need(type(item) is dict and set(item) == set(VARS), "columns")
        for key, value in zip(VARS, row, strict=True):
            need(item[key] == {"type": "uri", "value": value}, "IRI expected")


def graph():
    edges = {}
    terms = set()
    for line in (HERE/"edges.tsv").read_text().splitlines():
        pred, key, values = line.split("\t")
        pair = int(pred), int(key)
        subjects = list(map(int, values.split(",")))
        need(pair not in edges and pair[0] in (106, 279), "predicate")
        need(subjects == sorted(set(subjects), key=lambda v: str(v)+">"), "posting order")
        terms.update(subjects)
        terms.add(pair[1])
        edges[pair] = subjects
    vocabulary = sorted(terms, key=lambda v: str(v)+">")
    need(len(vocabulary) == 1539 and min(terms) > 0, "term domain")
    nt = "".join(f"<{Q}{s}> <{P}{p}> <{Q}{o}> .\n" for (p,o),ss in edges.items() for s in ss)
    need(nt.count("\n") == 1531, "edge count")
    return nt.encode(), edges, vocabulary


def enumerate_slice(edges, vocab, q, side, starts):
    # Merge complete postings in physical order without retaining their Cartesian products.
    keys = {v: i for i,v in enumerate(vocab)}
    a, b = (106, 106 if q == 155 else 279)
    if side:
        a,b = b,a
    outer = sorted((keys[x], keys[y]) for (p,y),ss in edges.items() if p == a for x in ss)
    count, fingerprint = 0, sha256()
    answer = {i: [] for i in starts}
    for x,y in outer:
        tail = edges.get((b, vocab[y]), [])
        stop = count + len(tail)
        prefix = (x << 40) | (y << 20)
        fingerprint.update(b"".join(struct.pack(">Q", prefix | keys[z]) for z in tail))
        for i, first in starts.items():
            if stop <= first or count >= first+127:
                continue
            for z in tail[max(0, first-count):first+127-count]:
                row = [Q+str(vocab[x]), Q+str(vocab[y]), Q+str(z)]
                answer[i].append(row[::-1] if side else row)
        count = stop
    need(all(0 <= start <= count for start in starts.values()), "translated offset")
    need(count == {155:269734, 158:28481}[q], "witness join cardinality")
    return answer, f"join\t{q}\t{side}\t{count}\t{fingerprint.hexdigest()}"


def coordinates():
    result = defaultdict(list)
    for line in (HERE/"runs.tsv").read_text().splitlines():
        i,side,outer,start,degree,rank,n = map(int,line.split())
        need(n>0 and 0<=rank<rank+n<=degree and min(start,outer)>=0, "ordinal range")
        result[i,side].extend([[outer,start,degree,j] for j in range(rank,rank+n)])
    return result


def check_transcript(hdt, pages, positions):
    """Bind the decoded physical ranks and all lexical rows to the archived direct HDT scan."""
    data = sha256()

    def add(*fields):
        data.update(("\t".join(map(str,fields))+"\n").encode())

    add("domain", *hdt["domain"])
    for pred, relation in hdt["relations"].items():
        add("input", pred, relation["predicate"], relation["rows"], relation["so_sha256"])
    add("terms", *(hdt["terms"][k] for k in ("distinct","blanks","changed_rank","repaired_iris","shared_checked")))
    for r in hdt["relations"].values():
        add("stats", r["centers"], r["max_degree"], r["non_iri_edges"])
    add("common", hdt["shared_centers"])
    checked = 0
    for name,total in hdt["counts"].items():
        add("case", name, total, *hdt["boundaries"][name])
        for page,pos in zip(pages, positions, strict=True):
            if page["id"] != name:
                continue
            for side in (0,1):
                rows = page["pages"][side]["rows"]
                coords = pos["pages"][side]["witness"]
                add("page", side, page["offset"], len(rows))
                for row, address in zip(rows,coords,strict=True):
                    add("row", *address, *row)
                    checked += 3
    add("done", checked)
    need(data.hexdigest()==hdt["files"]["source.tsv"] and checked==7062, "HDT transcript")


def prepare():
    hdt = json.loads((HERE/"hdt.json").read_bytes())
    tables = json.loads((HERE/"table.json").read_bytes())
    pins = hdt["files"]
    need(hdt["source"] == "HDT-only" and tables["source"] == "pinned-so+HDT-dictionary", "rank inputs")
    need({str(q):n for q,n in TOTAL.items()} == hdt["counts"] == tables["counts"], "mass")
    for name in ["pages.json","positions.json","source.tsv","expanded.json"]:
        need(pins[name] == tables["files"][name], name)
    nt, edges, vocab = graph()
    schedule = [tuple(map(int,line.split())) for line in (HERE/"schedule.tsv").read_text().splitlines()]
    cases = [dict(id=str(q), offset=offset, limit=127) for q,offset,_,_ in schedule]
    need(len(cases)==13 and digest(compact(cases)) == pins["expanded.json"], "13 registered cases")
    rows, files = {}, {"witness.nt": nt, "schedule.tsv": (HERE/"schedule.tsv").read_bytes()}
    expected = ["arq\t5.4.0\tstrict", f"witness\t1531\t1539\t{digest(nt)}"]
    for q in [155,158]:
        for side in (0,1):
            starts = {i:c[2+side] for i,c in enumerate(schedule) if c[0] == q}
            result, commitment = enumerate_slice(edges, vocab, q, side, starts)
            expected.append(commitment)
            rows.update({(i,side): triples for i,triples in result.items()})
    positions = coordinates()
    pages, numeric = [], []
    for i,(q,offset,_,_) in enumerate(schedule):
        info = dict(cases[i], total=TOTAL[q])
        groups, witnesses = [], []
        for side in (0,1):
            triples = rows[i,side]
            coords = positions.pop((i,side), [])
            need(len(triples)==len(coords)==min(127,max(0,TOTAL[q]-offset)), "page mass")
            groups.append(dict(page_first=side,rows=triples))
            witnesses.append(dict(page_first=side,witness=coords))
            body = expected_body(triples)
            validate(body, triples)
            files[f"{i}-{side}.srj"] = body
            lex = "".join("\t".join(t)+"\n" for t in triples).encode()
            expected.append(f"page\t{i}\t{side}\t{len(triples)}\t{digest(body)}\t{digest(lex)}")
        pages.append(dict(info,pages=groups))
        numeric.append(dict(info,pages=witnesses))
    need(not positions and digest(compact(numeric)) == pins["positions.json"], "physical coordinates")
    need(digest(compact(pages)) == PAGES == pins["pages.json"], "HDT and V5 answer commitment")
    check_transcript(hdt, pages, numeric)
    expected.append("controls\t8")
    return pages, files, ("\n".join(expected)+"\n").encode()

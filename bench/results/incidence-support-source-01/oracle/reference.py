"""Join prior V5 six-way, SEG census, and direct V1 degree evidence, never graph data."""
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import sys


def require(ok, message):
    if not ok:
        raise ValueError(message)


def pinned(path, sha):
    data = path.read_bytes()
    require(hashlib.sha256(data).hexdigest() == sha, f"unrecognized receipt {path}")
    return data


def table(data, sep='\t'):
    return csv.reader(io.StringIO(data.decode('ascii')), delimiter=sep)


def index(data):
    rows = list(csv.DictReader(io.StringIO(data.decode('ascii'))))
    require(len(rows) == 6, "order coverage")
    return {item['order']: item for item in rows}


def dimensions(folder, ballot, frames, graph, orders):
    receipt = json.loads(pinned(folder / 'receipts.json',
        '26b160a7b5d6d8ef0a17ba350ef0dc6e93a45cdd94960e76add782b7d00dfe40'))
    scope = receipt['scopes']['whole']
    require(receipt['same_identity'] is True and scope['exit'] == 0
            and scope['image'] == graph, "census source identity")
    require(dict(scope['matched']) == {k: orders[k] for k in ('PSO', 'POS')},
            "predicate-first projections")
    rows = table(gzip.decompress(pinned(folder / 'whole.csv.gz',
        '6a12cb6faa267e3e8a1a090869578a75161a62f5d18859cb5562bb6caed1a214')), ',')
    summary = table(pinned(ballot / 'answers.tsv',
        '92c1a7f688d23f292903eb5a7860261bde53dda05f4644a33a8033d4ead5ab58'))
    degrees = table(pinned(ballot / 'audit.tsv',
        '8012902923883ba85ce43f93417cea773c0718fb2e8ee3a22ab4324fce5c4e15'))
    file_rows = table(pinned(frames,
        '52cf29fabaceb4ab5ab8af5aa69041796a2d10f90f96cbc09a497e96814e11ef'))
    require(next(rows)[2:10] == 'rows pso_rows pos_rows observed_rows subjects objects max_subject max_object'.split()
            and next(summary) == 'predicate n g answer'.split()
            and next(degrees)[:6] == 'predicate subjects single_in single_out max_in max_out'.split()
            and next(file_rows)[:5] == 'i p n g original'.split(), "schema")
    last, n, s, o, offset, count, max_s, max_o = -1, 0, 0, 0, 0, 0, 0, 0
    for row, vals, audit, frame in zip(rows, summary, degrees, file_rows, strict=True):
        p, m, g, _ = map(int, vals)
        p2, h, _, _, max_in, max_out = map(int, audit[:6])
        length = int(row[-1])
        require(p == p2 and last < p and int(row[0]) == count + 1
                and list(map(int, frame[:5])) == [count, p, m, g, length]
                and list(map(int, row[2:10])) == [m, m, m, m, h, g, max_out, max_in]
                and int(row[-2]) == offset, f"predicate mismatch at ordinal {count+1}")
        n += m
        s += h
        o += g
        offset += length
        count += 1
        max_s, max_o = max(max_s, max_out), max(max_o, max_in)
        last = p
    require((count, n) == (scope['predicates'], scope['rows'])
            and graph['bytes'] == offset + 32 * (count+1), "graph totals")
    return count, n, {'s': s, 'o': o}, {'s': max_s, 'o': max_o}


def history(results, ballot, anchors, frames):
    six = results / 'incidence-six-01' / 'data'
    old = json.loads(pinned(anchors,
        '00eb9c403712df38e7b061c012cd86541b866ac1333eb3001cf7b35208b5418e'))['whole']
    original = old['source']['graph.seg']
    graph = {'bytes': original['size'], 'sha256': original['sha256']}
    orders = {k.upper(): v for k, v in old['raw'].items()}
    streams = index(pinned(six / 'streams.csv',
        '4e644ce2cf4f34ba87ed9e923ae0c52d714b48d4f56c88068463b061d46068dd'))
    reader = index(pinned(six / 'reader.csv',
        '48d08f2c90fabd538c2eb107da449c8e99968fa19cc027414c8ff955cc051b23'))
    receipt = json.loads(pinned(six / 'receipts.json',
        '372a0cd8d90faf48610a8bf9698d611b36c415788f88fa44946a17710ff18a47'))
    docs = receipt['documents']
    summary = docs['summary.json']
    k, n, pairs, maxima = dimensions(results / 'incidence-billion-01' / 'data',
                                    ballot, frames, graph, orders)
    require(receipt['prior_identity'] is True and summary['input_sha'] == graph['sha256']
            and old['rows'] == n == summary['rows'], "six-way source identity")
    require(orders.keys() == streams.keys() == reader.keys()
            == set("SPO SOP OSP OPS PSO POS".split()), "six-order set")
    for name, digest in orders.items():
        record = streams[name]
        v = docs[f'verify-{name}.verification']
        require(record['sha256'] == digest and int(record['rows']) == n
                and int(record['checked_bytes']) == 24*n
                and v['match'] == {'sha256': digest, 'bytes': 24*n}
                and v['order'] == name and v['input_order'] == record['source_order']
                and record['source_sha256'] == orders[v['input_order']], f"raw {name}")
    roles = {}
    for side, reordered, direct, tailed in [('s', 'SOP', 'SPO', 'SOP'), ('o', 'OPS', 'OPS', 'OSP')]:
        transformer = docs[f'verify-{reordered}-1.err']
        require(transformer['ok'] is True and transformer['order'] == reordered
                and transformer['rows'] == n, f"{side} V5 group counts")
        p = pairs[side]
        for name in (direct, tailed):
            reader_pos = 2 if name == reordered else 1
            r = docs[f'verify-{name}-{reader_pos}.err']
            require(r['ok'] is True and r['predicates'] == k and r['rows'] == n
                    and r['order'] == name and r['pushes'] == int(reader[name]['queue_pushes'])
                    and r['bypass'] == int(reader[name]['bypass']), f"role counters for {name}")
            visits = r['pushes'] + r['bypass']
            if name == direct:
                require(visits == p, f"pair count for {side}")
            else:
                shared = int(reader[name]['shared_tail_rows'])
                require(visits == p + shared and 0 <= shared <= n, f"tail count for {side}")
        roles[side] = {'keys': transformer['groups'], 'pairs': p, 'bytes': 16*p,
                       'shared_triples': shared, 'max_local_degree': maxima[side],
                       'max_total_degree': transformer['max_degree']}
    # A role with fewer anchor keys cannot cover all anchor keys of the other.
    # Every uncovered key contributes at least one new (key,predicate) pair.
    s, o = roles['s'], roles['o']
    floor = max(s['pairs'] + max(0, o['keys'] - s['keys']),
                o['pairs'] + max(0, s['keys'] - o['keys']))
    return {'seg': graph, 'predicates': k, 'triples': n, 'verified_orders': sorted(orders),
            'roles': roles, 'dual_records_bounds': [floor, sum(pairs.values())]}


if __name__ == '__main__':
    if len(sys.argv) != 5:
        sys.exit("usage: reference.py BENCH_RESULTS SEG_ORACLE_01 ANCHORS_JSON FRAMES_TSV")
    result = history(*(Path(p) for p in sys.argv[1:]))
    print(json.dumps(result, sort_keys=True, indent=2))

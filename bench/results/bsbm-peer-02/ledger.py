"""Strict reader for the two closed Explore schedules. Uses only the standard library."""
from hashlib import sha256
import json
from pathlib import Path
import re
from typing import NamedTuple
import zlib

HERE = Path(__file__).resolve().parent
TRIALS = ('full', 'omitted')
ARMS = 'FPO'
ORDERS = ('FPO', 'POF', 'OFP', 'FOP', 'OPF', 'PFO')
PAIR = ('q010', 'q013')
QUERIES = tuple(f'q{i:03}' for i in (*range(1, 17), 19, 22, 23, 24))
ORDERED = {f'q{i:03}' for i in (1, 4, 7, 10, 13, 16, 19, 22, 23)}
PREP = ('version', 'build', 'verify', 'load', 'optimize')
GATES = tuple('gate-' + a for a in ARMS)
WORK = tuple(f'b{i}-{a}' for i, order in enumerate(ORDERS, 1) for a in order)
ROSTER = PREP + GATES + WORK
TRIPLES = 10_102_032
REFERENCE_SHA = '8ba9ead55bdd48238af3e593a211b6982be2f65106d1ca9348a6c8f77e2f5ebc'
ORACLE_SHA = '147b8f017e1fa1c8dc30b02cf1ad89f5ac48cf6a31a45130d8b31d3a19a76562'


def require(test, reason):
    if not test:
        raise ValueError(reason)


def labels(trial):
    require(trial in TRIALS, 'trial')
    return tuple(q for q in QUERIES if trial == 'full' or q not in PAIR)


def table(raw, header):
    text = raw.decode('ascii')
    columns = header.split()
    rows = text.split('\n')
    require(rows.pop() == '' and rows.pop(0).split('\t') == columns, 'TSV header or newline')
    for row in rows:
        cells = row.split('\t')
        require(len(cells) == len(columns) and all(cells), 'TSV row width')
        yield cells


def integer(text):
    require(re.fullmatch(r'0|[1-9][0-9]{0,15}', text), 'integer expected')
    return int(text)


def reference(raw, oracle=None):
    require(sha256(raw).hexdigest() == REFERENCE_SHA, 'reference ledger changed')
    records = {}
    for values, key in zip(table(raw, 'label ordered rows typed_sha256'), ('gate', *QUERIES), strict=True):
        label, order, count, digest = values
        require(key == label and integer(order) == (label in ORDERED), 'ordering policy')
        records[label] = (integer(count), digest)
    require(sum(records[q][0] for q in QUERIES) == 170, 'fixture size')
    term = dict(type='literal', datatype='http://www.w3.org/2001/XMLSchema#integer', value=str(TRIPLES))
    frame = json.dumps([term], sort_keys=True, separators=(',', ':')).encode('ascii')
    require(records['gate'] == (1, sha256(b'["n"]\n' + frame).hexdigest()), 'COUNT reference')
    if oracle is not None:
        require(sha256(oracle).hexdigest() == ORACLE_SHA, 'unexpected oracle snapshot')
        targets = [r for r in table(oracle, 'suite key query_sha256 rows typed_sha256 wire_sha256')
                   if r[0] == 'bsbm-pc28500']
        for q, item in zip(QUERIES, targets, strict=True):
            require(item[1] == q and (integer(item[3]), item[4]) == records[q], 'oracle disagreement')
    return records


class Call(NamedTuple):
    label: str
    ordinal: int
    ns: int
    drop: int
    rows: int


class Job(NamedTuple):
    wall: int
    opening: int
    rss_kib: int
    peak_bytes: int
    calls: tuple[Call, ...]


def calls_for(key, trial):
    if key in GATES:
        yield 'gate', 1
        yield 'gate', 2
    if key in WORK:
        for start in (1, 4):
            for q in labels(trial):
                for n in range(start, start + 3):
                    yield q, n


def read_calls(body, truth):
    decoder = zlib.decompressobj(31)
    raw = decoder.decompress(body, 1 << 20)
    require(decoder.eof and not decoder.unused_data and not decoder.unconsumed_tail, 'gzip boundary')
    rows = table(raw, 'trial job label ordinal native_ns drop_ns rows typed_sha256')
    for trial in TRIALS:
        for job in GATES + WORK:
            for label, n in calls_for(job, trial):
                row = next(rows, None)
                require(row and row[:4] == [trial, job, label, str(n)], 'call missing or out of order')
                ns, drop, count = map(integer, row[4:7])
                require((count, row[7]) == truth[label], 'strict grade ' + label)
                require(ns > 0, 'nonpositive clock')
                yield Call(label, n, ns, drop, count)
    require(next(rows, None) is None, 'unassigned calls')


def decode(processes, body, truth):
    header = ('trial job status exit wall_ns open_ns user_us system_us rss_kib cgroup_peak_bytes '
              'current_bytes anon_bytes file_bytes major_faults read_bytes max_events oom oom_kill')
    clocks = iter(table(processes, header))
    observed = read_calls(body, truth)
    trials = {}
    for trial in TRIALS:
        jobs = trials[trial] = {}
        for key in ROSTER:
            fields = next(clocks, None)
            require(fields and fields[:4] == [trial, key, 'complete', '0'], 'process status or order')
            wall = integer(fields[4])
            require(0 < wall <= (600 if key in GATES else 1800) * 10**9, 'process budget')
            require((fields[5] == '-') == (key in PREP), 'opening coverage')
            opening = 0 if key in PREP else integer(fields[5])
            require(key in PREP or opening > 0, 'nonpositive opening')
            _, _, rss, peak, current, *_ = map(integer, fields[6:14])
            require(0 < rss and 0 <= current <= peak <= 12 << 30, 'memory envelope')
            require(fields[14:] == ['-', '0', '0', '0'], 'read availability, limit or OOM drift')
            calls = tuple(next(observed) for _ in calls_for(key, trial))
            require(sum(x.ns + x.drop for x in calls) + opening <= wall, 'clocks outside worker')
            jobs[key] = Job(wall, opening, rss, peak, calls)
    require(next(observed, None) is None and next(clocks, None) is None, 'surplus records')
    return trials


def read(oracle=None):
    truth = reference((HERE / 'reference.tsv').read_bytes(), oracle)
    return decode((HERE / 'processes.tsv').read_bytes(), (HERE / 'calls.tsv.gz').read_bytes(), truth)

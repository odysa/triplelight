"""End-to-end in-memory sorted distinct comparison. Run from repo root."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import statistics
import subprocess
import tempfile
import time
import urllib.request

passes = 24
warmup = 4
sizes = [65537, 1048579, 4194307]
queries = {}
for size in sizes:
    for key, expected in [('s', (size + 6) // 7), ('o', 7)]:
        queries[f'{size}-{key}'] = (
            f'SELECT (COUNT(DISTINCT ?{key}) AS ?n) WHERE {{ ?s <urn:p{size}> ?o }}',
            expected,
        )


def check(body, expected):
    bindings = json.loads(body)['results']['bindings']
    if bindings != [{'n': {'type': 'literal', 'datatype': 'http://www.w3.org/2001/XMLSchema#integer',
                           'value': str(expected)}}]:
        raise RuntimeError((bindings, expected))


def embedded(release, data, env, trace):
    cmd = [release / 'examples/distinct_bench', data, str(passes),
           *(q for q, _ in queries.values())]
    lines = subprocess.check_output(cmd, env=env, stderr=trace, timeout=360, text=True).splitlines()
    if len(lines) != passes * len(queries):
        raise RuntimeError(lines[:3])
    for line, (name, (_, expected)) in zip(lines, list(queries.items()) * passes):
        nanos, answer = line.split('\t', 1)
        check(answer, expected)
        yield name, int(nanos) / 1e6


def http(release, data, env, trace):
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
    cmd = [release / 'triplelight', 'serve', data, str(port)]
    proc = subprocess.Popen(cmd, env=env, stderr=trace)
    try:
        for _ in range(1200):
            if proc.poll() is not None:
                raise RuntimeError('server terminated')
            try:
                socket.create_connection(('127.0.0.1', port), timeout=1).close()
                break
            except OSError:
                time.sleep(0.1)
        else:
            raise TimeoutError('server startup')
        for _ in range(600):
            if b'statistics ready' in os.pread(trace.fileno(), 65536, 0):
                break
            time.sleep(0.05)
        else:
            raise TimeoutError('statistics')
        for _ in range(passes):
            for name, (query, expected) in queries.items():
                req = urllib.request.Request(f'http://127.0.0.1:{port}/sparql', query.encode(),
                    {'Accept': 'application/sparql-results+json', 'Content-Type': 'application/sparql-query'})
                start = time.perf_counter_ns()
                with urllib.request.urlopen(req, timeout=30) as response:
                    body = response.read()
                elapsed = time.perf_counter_ns() - start
                check(body, expected)
                yield name, elapsed / 1e6
    finally:
        proc.terminate()
        proc.wait(timeout=10)


def run(release, data, api):
    env = dict(os.environ, RAYON_NUM_THREADS='4', TRIPLELIGHT_HOST='127.0.0.1')
    samples = {name: [] for name in queries}
    with tempfile.TemporaryFile(mode='w+') as trace:
        try:
            for name, ms in api(release, data, env, trace):
                samples[name].append(ms)
        except Exception:
            trace.seek(0)
            print(trace.read()[-1500:])
            raise
    if any(len(s) != passes for s in samples.values()):
        raise RuntimeError('incomplete run')
    print(api.__name__, release, [round(statistics.median(s[warmup:]), 4)
                                 for s in samples.values()], flush=True)
    return samples


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('baseline', type=Path)
    parser.add_argument('candidate', type=Path)
    parser.add_argument('output', type=Path)
    args = parser.parse_args()
    builds = {'A': args.baseline, 'B': args.candidate}
    digests = {
        tag: {name: hashlib.sha256((path / name).read_bytes()).hexdigest()
              for name in ('triplelight', 'examples/distinct_bench')}
        for tag, path in builds.items()
    }
    report = dict(warmup=warmup, queries=queries, binaries=digests, samples_ms=[])
    with tempfile.TemporaryDirectory() as tmp:
        data = Path(tmp) / 'input.nt'
        with data.open('w') as file:
            for size in sizes:
                for i in range(size):
                    file.write(f'<urn:s{i//7}> <urn:p{size}> <urn:o{i%7}> .\n')
        for api in [embedded, http]:
            for tag in 'ABBABAAB':
                samples = run(builds[tag], data, api)
                report['samples_ms'].append(dict(api=api.__name__, build=tag, times=samples))
                args.output.write_text(json.dumps(report, indent=2) + '\n')

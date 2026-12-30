"""The control roster, launch contract and immutable input gates."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import re

ORACLE = "3f407eabf46913994dee6df688cc58bd2cf29538c390392af5645f3f94a33ccd"
HOST = "127.0.0.1"
MODES = ("ids", "http")
TRIPLES = 191
COUNT = b"SELECT (COUNT(*) AS ?answer) WHERE { ?s ?p ?o }"
STORE = {"MANIFEST", "dictionary.unified", "spo", "pso", "pos", "osp"}
LIMITS = dict(cache_mib=64, query_mib=128, query_s=12, grace_s=2, startup_s=30, setup_s=60,
              rows=128, bytes=65536, stderr_bytes=16 << 20, process_cpu_s=90, worker_s=180)
N = 159


def need(ok, label):
    if not ok:
        raise ValueError(label)


def natural(value):
    return type(value) is int and 0 <= value < 2**64


def sha(data):
    return sha256(data).hexdigest()


def pin(value):
    need(isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value), "SHA-256")
    return value


def pack(x):
    return (json.dumps(x, sort_keys=True, allow_nan=False, separators=(",", ":"))+"\n").encode()


def read(path, limit=16 << 20):
    need(path.is_file() and not path.is_symlink() and path.stat().st_size <= limit, "file envelope")
    buf = path.read_bytes()
    need(len(buf) <= limit, "file grew")
    return buf


def emit(path, data):
    with path.open("xb") as f:
        f.write(data)


def manifest(files):
    return "".join(f"{sha(files[k])}  {k}\n" for k in sorted(files)).encode()


def load(path):
    raw = read(path)
    x = json.loads(raw)
    need(pack(x) == raw, "noncanonical metadata")
    return x


def cases(source):
    from fixtures import produce
    generated = produce()
    for name, raw in generated.items():
        need(read(source/name) == raw, "oracle reconstruction "+name)
    def records(name):
        return list(csv.DictReader(generated[name+".tsv"].decode().splitlines(), delimiter="\t"))
    rows = []
    for position, (query, grade) in enumerate(zip(records("queries"), records("answers"), strict=True), 1):
        text = query["sparql"].encode()
        need(query["key"] == grade["key"] and query["sha256"] == sha(text)
             and len(text) < 4096 and b"\r" not in text and b"\n" not in text, "control identity")
        rows.append(dict(position=position, key=query["key"], scope=query["scope"], text=text,
                         query=sha(text), expected=int(grade["answer"])))
    need(len(rows) == len({r["key"] for r in rows}) == N, "scope")
    return rows


def enrollment(rows):
    return [{k: v for k, v in row.items() if k != "text"} for row in rows]


def command(name, binary, root, port):
    work = root/"work"
    store = str(work/"store")
    env = dict(PATH="/bin:/usr/bin", LANG="C", LC_ALL="C", TZ="UTC", RAYON_NUM_THREADS="1",
               TRIPLELIGHT_HOST=HOST, TMPDIR=str(work/"scratch"),
               TRIPLELIGHT_SCRATCH_DIR=str(work/"scratch"))
    if name in MODES:
        env["TRIPLELIGHT_TRACE_PLAN"] = "1"
    limits = LIMITS
    cache, timeout, memory = (limits[k] for k in ("cache_mib", "query_s", "query_mib"))
    args = {
        "build": ["build-disk", str(work/"tiny.nt"), store, "--parallel-load=1", "--orders=4"],
        "inspect": ["verify", store, f"--cache-mb={cache}"],
        "ids": [store, *map(str, (cache, timeout, memory, limits["rows"], limits["bytes"]))],
        "http": ["serve", store, str(port), "--disk", "--no-stats", f"--cache-mb={cache}",
                 f"--query-memory-mb={memory}", f"--query-timeout={timeout}"],
    }
    return dict(argv=[binary, *args[name]], env=env, cwd=str(work/"scratch"))


def registration(kit, rows, binaries, build_pin, root, port, input_sha):
    need(type(port) is int and 1024 <= port <= 65535, "ephemeral port")
    need(set(binaries) == set(MODES) and len({x["sha256"] for x in binaries.values()}) == 2,
         "distinct executables")
    for item in binaries.values():
        need(set(item) == {"path", "sha256", "bytes"} and Path(item["path"]).is_absolute()
             and pin(item["sha256"]) and natural(item["bytes"]) and item["bytes"] > 0, "binary identity")
    if build_pin is not None:
        pin(build_pin)
    commands = {name: command(name, binaries["ids" if name == "ids" else "http"]["path"], root, port)
                for name in ("build", "inspect", *MODES)}
    return dict(protocol="jointapi1312-v1", driver=pin(kit), source=ORACLE, root=str(root),
                binaries=binaries, build_pin=build_pin, tiny_sha256=input_sha, triples=TRIPLES,
                host=HOST, port=port, limits=LIMITS, commands=commands, order=list(MODES),
                cases=enrollment(rows))


def listener(port):
    return f"serving SPARQL at http://{HOST}:{port}/sparql\n".encode()


def request(mode, port, body):
    if mode == "ids":
        return b"" if body is None else body+b"\n"
    need(mode == "http", "mode")
    if body is None:
        body = COUNT
    return (f"POST /sparql HTTP/1.1\r\nHost: {HOST}:{port}\r\n"
            "Content-Type: application/sparql-query\r\nAccept: application/sparql-results+json\r\n"
            f"Connection: close\r\nContent-Length: {len(body)}\r\n\r\n").encode("ascii") + body


def setup_ok(name, step, output):
    if step["error"] or step["exit"] != 0 or step["shutdown"] != "natural" or not step["snapshot"]:
        return False
    if name == "build":
        return True
    expected = "snapshot verified\n"+"".join(
        f"{k} {step['snapshot'][k]['bytes']} bytes\n" for k in sorted(STORE))
    return output == expected.encode()

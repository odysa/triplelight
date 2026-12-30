"""Registration, query assignment and independent typed-answer checks."""
import hashlib
import json
from pathlib import Path
import re
import runpy

HERE = Path(__file__).resolve().parent
PROGRAMS = {"ids": "wdbench-ids", "http": "triplelight", "owned": "wdbench-owned"}
ARMS = ("stock", "off", "on", "rank", "adaptive")
FLAGS = {"on": "1", "rank": "rank", "adaptive": "adaptive"}
PAGE_MODES = {"on":"scan", "rank":"rank", "adaptive":"adaptive"}

# Each projection has its own three-treatment cyclic rotation. Paired
# reversals give every pair equal precedence, even in a reduced roster.
ORDERS = (
    ("stock", "rank", "off", "on", "adaptive"),
    ("off", "adaptive", "rank", "on", "stock"),
    ("on", "stock", "adaptive", "off", "rank"),
)
BASE_ENV = dict(PATH="/usr/bin:/bin", LC_ALL="C", LANG="C", TZ="UTC", RAYON_NUM_THREADS="1")
V = "two-edge-five-arms-01"


def need(test, message):
    if not test:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def sha(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def unique(pairs):
    obj = dict(pairs)
    need(len(pairs) == len(obj), "duplicate field")
    return obj


def bad_number(_):
    raise ValueError("nonfinite value")


def parse(raw):
    return json.loads(raw.decode("utf8"), object_pairs_hook=unique, parse_constant=bad_number)


def wire(obj):
    return (json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)+"\n").encode()


def save(path, obj):
    raw = wire(obj)
    with path.open("xb") as f:
        f.write(raw)
    return digest(raw)


def read(path, pin=None):
    raw = path.read_bytes()
    need(pin is None or digest(raw) == pin, "digest mismatch "+path.name)
    data = parse(raw)
    need(wire(data) == raw, "noncanonical receipt")
    return data


def proof(kit):
    path = HERE/"SHA256SUMS"
    need(sha(path) == kit, "wrong kit digest")
    files = sorted(x for x in HERE.rglob("*") if x != path and not x.is_dir())
    need(all(not x.is_symlink() for x in files), "kit contains link")
    current = "".join(f"{sha(x)}  {x.relative_to(HERE)}\n" for x in files)
    need(current.encode() == path.read_bytes(), "kit drift, including caches or extra files")


def params(n, timeout, memory):
    need(all(type(x) is int and x > 0 for x in (n, timeout, memory))
         and timeout <= 120 and memory <= 4096, "invalid limits")
    return dict(timeout=timeout, memory_mb=memory, expected_triples=n, cache_mb=256,
                startup_timeout=30, grace=3, max_rows=128, max_bytes=65536)


def roster(queries, scope, subset):
    table = {}
    need(type(queries) is list, "queries must be a list")
    for row in queries:
        key = row["id"]
        need(re.fullmatch(r"[A-Za-z0-9/_.-]{1,128}", key) and key not in table, "duplicate or bad case")
        raw = row["text"].encode("utf8")
        need(0 < len(raw) <= 8192 and b"\n" not in raw and b"\r" not in raw and b"\0" not in raw,
             "query must fit one line")
        fields = row["variables"]
        need(type(fields) is list and fields and all(isinstance(k, str) and k for k in fields)
             and len(fields) == len(set(fields)), "bad projected variables")
        need(type(row["eligibility"]) is bool and row["oracle"] in ("exact", "bag", "membership"),
             "invalid eligibility or oracle")
        n, start, size = (row[k] for k in ("total", "offset", "limit"))
        need(all(type(v) is int and v >= 0 for v in (n, start, size)), "bad bounds")
        need(type(row["expected"]) is list and
             len(row["expected"]) == min(max(n-start, 0), size) <= 128, "page cardinality")
        for values in row["expected"]:
            need(type(values) is list and len(values) == len(fields)
                 and all(x is None or (type(x) is str and x) for x in values), "bad expected row")
        table[key] = row
    need(len(set(subset)) == len(subset), "duplicate filter")
    chosen = {k: v for k, v in table.items() if scope in ("all", v["scope"])
              and (not subset or k in subset)}
    need(chosen and all(k in chosen for k in subset), "empty selection or excluded filter")
    return chosen


def checker(path, pin, queries):
    if path is None and pin is None and not any(c["oracle"] == "membership" for c in queries.values()):
        return None
    need(path is not None and pin and sha(path) == pin, "supply trusted oracle with the registered digest")
    module = runpy.run_path(str(path))
    check = module["check"]
    check.rank = module.get("rank_witness")
    check.joint = module.get("joint_witness")
    for case in queries.values():
        need(check(case, case["expected"]) is None, "bad sample or checker")
    return check


def decode_rows(case, body):
    """Preserve all row positions, unbound columns, and multiplicities."""
    doc = parse(body)
    fields = case["variables"]
    need(type(doc) is dict and doc.keys() == {"head", "results"}
         and doc["head"] == {"vars": fields}, "head or variable order")
    result = doc["results"]
    need(type(result) is dict and result.keys() == {"bindings"}
         and type(result["bindings"]) is list, "result shape")
    rows = []
    for solution in result["bindings"]:
        need(type(solution) is dict and solution.keys() <= set(fields), "undeclared variable")
        row = []
        for name in fields:
            if name not in solution:
                row.append(None)
            else:
                term = solution[name]
                need(type(term) is dict and term.keys() == {"value", "type"} and term["type"] == "uri"
                     and type(term["value"]) is str and term["value"], "not a bound IRI")
                row.append(term["value"])
        rows.append(row)
    return rows


def commitments(rows):
    return dict(rows=len(rows), order=digest(wire(rows)), bag=digest(b"".join(sorted(map(wire, rows)))))


def answer(case, rows, check):
    expected = case["expected"]
    need(len(rows) == len(expected), "page length")
    if check is not None:
        need(check(case, rows) is None, "checker declined")
    if case["oracle"] == "membership":
        need(check is not None, "missing membership oracle")
    else:
        need(sorted(map(wire, rows)) == sorted(map(wire, expected)), "projected bag")
        if case["oracle"] == "exact":
            need(rows == expected, "page sequence")


def schedule(cases, modes, blocks):
    """Reverse every other block. The old three-arm order is a subsequence."""
    need(type(blocks) is int and blocks in (2, 4, 6, 12), "unsupported block count")
    need(modes and set(modes) <= PROGRAMS.keys() and len(set(modes)) == len(modes), "API roster")
    cells = [(name, mode) for name in sorted(cases) for mode in modes]
    jobs = []
    for block in range(-1, blocks):
        pair = max(block, 0)//2
        chunk = []
        for i in range(len(cells)):
            j = (i + pair) % len(cells)
            name, mode = cells[j]
            for arm in ORDERS[(j + pair) % len(ORDERS)]:
                chunk.append(dict(mode=mode, case=name, arm=arm))
        if block >= 0 and block % 2:
            chunk.reverse()
        for pos, job in enumerate(chunk):
            jobs.append(dict(slot=len(jobs), block=block, position=pos, **job))
    return jobs


def executable(reg, job):
    build = "stock" if job["arm"] == "stock" else "candidate"
    return reg["builds"][build]["executables"][job["mode"]]


def env(job, scratch):
    e = dict(BASE_ENV, TMPDIR=scratch)
    if job["block"] < 0:
        e["TRIPLELIGHT_TRACE_PLAN"] = "1"
    if job["arm"] in FLAGS:
        e["TL_FACTOR_PAGE"] = FLAGS[job["arm"]]
    return e


def expected_launch(reg, job, scratch, port):
    """Independent expansion for the actual Popen audit event and offline audit."""
    lim, store = reg["limits"], reg["store"]
    argv = [executable(reg, job)["path"]]
    if job["mode"] == "http":
        need(type(port) is int and 0 < port < 65536, "bad port")
        argv += ["serve", store, str(port), "--disk", "--no-stats", f'--cache-mb={lim["cache_mb"]}',
                 f'--query-memory-mb={lim["memory_mb"]}', f'--query-timeout={lim["timeout"]}']
    else:
        need(port is None, "unexpected port")
        if job["mode"] == "owned":
            argv.append("owned-v1")
        argv += [store, *(str(lim[k]) for k in ("cache_mb", "timeout", "memory_mb", "max_rows", "max_bytes"))]
    child = dict(env(job, scratch), TRIPLELIGHT_HOST="127.0.0.1", TRIPLELIGHT_SCRATCH_DIR=scratch)
    return dict(argv=argv, env=child, port=port)


def trace(case, job, raw):
    """Capture actual page traces, separate from timing data."""
    lines = raw.decode("utf8").splitlines()
    hits = [x for x in lines if x.startswith("plan_trace strategy=factor-page ")]
    if job["block"] >= 0:
        need(not raw, "unexpected stderr on timing path")
        return {}
    expect = case["eligibility"] and job["arm"] in FLAGS
    need(len(hits) == int(expect), "activation mismatch")
    if not expect:
        return {"active": False}
    fields = unique([part.split("=", 1) for part in hits[0].split(" | ")[0].split()[1:]])
    need(fields["fused"] == "slice-project-bgp" and fields["cardinality"] == "page"
         and fields["patterns"] == "2" and fields["in"] == "1"
         and int(fields["out"]) == len(case["expected"]), "page trace shape")
    need(fields["page_mode"] == PAGE_MODES[job["arm"]], "different page reader")
    if case["limit"]:
        need(int(fields["page_skipped"]) == min(case["total"], case["offset"])
             and fields["page_first"] in ("0", "1"), "wrong skipped count or order")
        for k in ("page_runs", "page_inner_ranges", "page_allocations", "page_rank_reads", "page_rank_ids"):
            need(re.fullmatch("[0-9]+", fields[k]), "invalid page work")
        reads, visited = int(fields["page_rank_reads"]), int(fields["page_rank_ids"])
        need((reads == 0) == (visited == 0) and 0 <= reads <= visited <= int(fields["out"]), "rank counters")
        if job["arm"] == "on":
            need(reads == 0, "scan used rank access")
        if job["arm"] == "adaptive":
            for name in ("page_merge_runs", "page_merge_rows"):
                need(re.fullmatch("[0-9]+", fields[name]), "invalid merge counter")
            need(fields["page_merge_retired"] in ("0","1"), "merge retirement")
    return dict(active=True, **fields)


def prior_jobs(jobs):
    """Project a fresh plan onto the previous three arms, renumbering slots."""
    result = []
    positions = {}
    for j in jobs:
        if j["arm"] not in ARMS[:3]:
            continue
        b = j["block"]
        result.append(dict(j, slot=len(result), position=positions.get(b, 0)))
        positions[b] = positions.get(b, 0)+1
    return result

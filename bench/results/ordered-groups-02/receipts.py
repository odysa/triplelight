"""Validate the compact receipts and reconstruct assigned blocks. All input is local."""

import gzip
import hashlib
from dataclasses import dataclass
from pathlib import Path

HERE = Path(__file__).resolve().parent
APIS = ("ids", "http")
ARMS = "AWFM"
PROJECTS = ("uv", "deno", "rust", "rg")
FORMS = "tirs"
BLOCKS = range(16)
ROSTERS = range(8)
ACTIONS = tuple(
    f"review-{project}-{change:02d}-{event}"
    for project in PROJECTS
    for change in range(1, 6)
    for event in ("drop", "add")
)
KEYS = tuple(f"{form}-{q}" for q in ACTIONS for form in FORMS)
PILOT = {
    "review-uv-01-drop",
    "review-deno-03-add",
    "review-rust-04-drop",
    "review-rust-03-add",
    "review-rg-03-drop",
}

ARQ = "34c4c66235145391a1dcd4c95181c93b7b451e8fd936718df8e72a7d7ca4dd1b"
WIRE = "d1ae7ee14c04c794963272612cf85dde7f5ecbee8bbe02fd6c6ce5a46e852dd5"
CALLS = "3a1cf54b1fee232a4723a796d883c5df80ebddf99dae9bf3f4988ace56e08764"
WORKERS = "05f6dc5bd1cdc898c778ecdd0359c9a4f705d9fb058dc2d055a3b0d97c1f4798"
SOURCE = {
    "work.nt": "43d6bc928e136917a74c47ce17a670d1c0085786afa57a259a48562671f439d4",
    "requests.tsv": "f84633bb32a59461d749bca3b94025de07a606723efa872fecc998cc913ee0fa",
    "checks.tsv": "fd52ba5b6e0d6a04d7423c18ce90dcbc5245ea451e5fc479ce6092c98ba861d4",
}
CALL_FIELDS = (
    "run pass index key status route rows typed_id bytes wire_id native_rows "
    "http_status ns drop_ns offset_ns bridge_counts sort_counts group_counts"
)
WORKER_FIELDS = (
    "run stage api arm block position rayon cache_mib bridge ordered group bridge_trace "
    "order_trace calls errors child_exit bytes launch_offset_ns wall_ns query_ns drop_ns peak_bytes"
)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def tsv(fields, values):
    def line(row):
        return "\t".join(map(str, row)) + "\n"

    return (line(fields.split()) + "".join(map(line, values))).encode("ascii")


def parse(raw, fields):
    header, *rows = raw.decode("ascii").split("\n")
    columns = fields.split()
    require(header.split("\t") == columns and rows and rows.pop() == "", "header or final newline")
    for row in rows:
        cells = row.split("\t")
        require(len(cells) == len(columns), "column count")
        yield cells


def number(value, minimum=0):
    n = int(value)
    require(str(n) == value and minimum <= n < 2**63, "integer range or spelling")
    return n


def references(raw, source):
    rows = list(parse(raw, "action rows sha256 body_bytes body_sha256"))
    require([x[0] for x in rows] == list(ACTIONS), "action order")
    require(all(len({x[i] for x in rows}) == 40 for i in (2, 4)), "answer code collision")
    terms = [(f"{form}-{q}", n, h) for q, n, h, _, _ in rows for form in FORMS]
    arq = tsv("name status rows sha256", ((q, "ok", n, h) for q, n, h in terms))
    wire = tsv(
        "action case rows rows_sha256 body_bytes body_sha256", ((i, *x) for i, x in enumerate(rows))
    )
    checks = tsv("name rows sha256", terms)
    require(
        digest(arq) == ARQ and digest(wire) == WIRE and digest(checks) == SOURCE["checks.tsv"],
        "ordered terms or serialized response commitment",
    )
    if source is not None:
        folder = source / "inputs"
        for name, pin in SOURCE.items():
            require(digest((folder / name).read_bytes()) == pin, f"wrong generated {name}")
        require((folder / "checks.tsv").read_bytes() == checks, "generated reference rows")
        text = (folder / "requests.tsv").read_bytes().decode("ascii")
        require(
            {p.name for p in (folder / "q").iterdir()} == {k + ".rq" for k in KEYS},
            "query inventory",
        )
        for key, row in zip(KEYS, text.splitlines(), strict=True):
            name, query = row.split("\t")
            require(
                name == key
                and (folder / "q" / (name + ".rq")).read_bytes() == (query + "\n").encode(),
                "query identity",
            )
    return {q: (i, number(n, 1), number(size, 1)) for i, (q, n, _, size, _) in enumerate(rows)}


def schedule():
    for stage in ("pilot", "full"):
        for arm in ARMS:
            for api in APIS:
                yield stage, api, arm, "-", "-"
    # Both blocks use one request roster and the same leading API.
    # Reverse each within-API Williams row on the second block.
    rows = ("AWMF", "WFAM", "FMWA", "MAFW", "WFAM", "AWMF", "MAFW", "FMWA")
    for b in BLOCKS:
        j, reverse = divmod(b, 2)
        line = rows[j][:: (-1) ** reverse]
        for api in APIS[:: (-1) ** j]:
            for pos, arm in enumerate(line if api == "ids" else line[::-1]):
                yield "timed", api, arm, b, pos


def request_order(stage, b):
    if stage == "pilot":
        return sorted(KEYS, key=lambda k: k[2:] not in PILOT)
    if stage == "full":
        return list(KEYS)
    order = sorted(ACTIONS, key=lambda q: digest(f"query190|{q}".encode("ascii")))
    require(stage == "timed" and b in BLOCKS, "unknown assignment")
    b //= 2
    rotation = min(b, 7 - b)
    keys = []
    for off in range(40):
        i = (off + 10 * rotation) % 40
        line = ("tisr", "irts", "rsit", "stri")[(i + rotation) % 4]
        keys.extend(form + "-" + order[i] for form in line)
    return keys if b < 4 else keys[::-1]


class Evidence:
    """Check that each diagnostic invocation exposes the registered physical work."""

    def __init__(self):
        self.visits = {}
        self.sort = {}
        self.encoding = {}
        self.inner = {}

    def check(self, arm, key, n, traces):
        bridge, sort, group = traces
        form, q = key[0], key[2:]
        inv, blocks, slots, a, b, pairs, flip, cells, rows, steps, setup, chunks = map(
            number, bridge.split(" ")
        )
        require(
            (inv, blocks, flip, rows, setup, chunks) == (int(form in "ir"), 1, int(a > b), n, 0, 1),
            "producer shape",
        )
        require(
            a != b
            and 0 < min(a, b) <= 128
            and pairs == a * b
            and 0 < cells <= min(n, pairs) <= slots <= 2**19
            and n <= slots
            and pairs <= slots
            and 0 < steps <= 2**25,
            "producer bounds",
        )
        left, right = (a, b) if form in "tr" else (b, a)
        work = (slots, left, right, cells, n, steps)
        require(self.visits.setdefault(q, work) == work, "different producer work")
        if arm in "WF":
            size, runs, cols, distinct, varying, passes = map(number, sort.split(" "))
            require(
                (size, runs, cols) == (n, n, 4)
                and 0 < distinct <= 65536
                and 0 <= passes <= varying <= 3,
                "packed sort",
            )
            require(
                self.sort.setdefault(q, (distinct, varying, passes)) == (distinct, varying, passes),
                "scatter counts differ from recorded agreement",
            )
        else:
            require(sort == "-", "unexpected packed sort")
        if arm in "FM":
            how, *fields = group.split(" ")
            size, matches, encoded, *rest = map(number, fields)
            require((size, matches) == (n, cells) and 0 < encoded <= 2 * n, "group geometry")
            require(self.encoding.setdefault(q, encoded) == encoded, "different encoding count")
            if arm == "F":
                require(how == "packed" and not rest, "packed grouping")
            else:
                inner, runs = rest
                require(
                    how == "mask" and runs == n and 0 < inner <= left and 0 < encoded - inner <= n,
                    "ordered mask",
                )
                require(self.inner.setdefault(q, inner) == inner, "different inner count")
        else:
            require(group == "-", "unexpected grouping")

    def summary(self):
        table = []
        for q in ACTIONS:
            slots, x, y, cells, n, steps = self.visits[q]
            distinct, varying, passes = self.sort[q]
            coded = self.encoding[q]
            inner = self.inner[q]
            table.append(
                (q, slots, x * y, cells, n, steps, distinct, varying, passes, coded, inner, x, y)
            )
        # Each action contributes four equivalent spellings to every worker pass.
        totals = tuple(4 * sum(r[k] for r in table) for k in (1, 2, 3, 4, 5, 9, 10))
        require(
            totals == (4808212, 1769228, 530508, 2349092, 713440, 80776, 8344), "diagnostic totals"
        )
        return tsv(
            "action slots pairs cells rows edge_visits distinct varying passes encoded inner x_keys y_keys",
            table,
        )


@dataclass
class Trial:
    clocks: dict
    workers: dict
    diagnostics: bytes


def check_session(index, job, worker, calls, refs, evidence, clocks, workers, last_end):
    stage, api, arm, block, pos = job
    timed = stage == "timed"
    ordered = arm != "A"
    prefix = (
        index,
        stage,
        api,
        arm,
        block,
        pos,
        1,
        128,
        "bits-few",
        1 if ordered else "-",
        {"F": "1", "M": "mask"}.get(arm, "-"),
        "-" if timed else 1,
        1 if ordered and not timed else "-",
        320,
        0,
        0 if api == "ids" else -15,
        925564328,
    )
    require(worker[: len(prefix)] == list(map(str, prefix)), "worker settings, outcome or sequence")
    stats = worker[len(prefix) :]
    if timed:
        start, wall, ns, drop, rss = map(number, stats)
        require(
            start >= last_end
            and (index != 16 or start == 0)
            and 0 < wall <= 1800 * 10**9
            and rss > 0,
            "worker overlap or size",
        )
        workers[api, arm, block] = (wall, rss)
        last_end = start + wall
    else:
        require(stats == ["-"] * 5, "diagnostic in timing data")
    order = request_order(stage, block)
    seen = set()
    accounted = dropped = end = answer_rows = body_bytes = 0
    for j, key in enumerate(order * 2):
        sample, slot = divmod(j, 160)
        action = key[2:]
        code, rows, size = refs[action]
        route = "repeat" if action in seen else "pinned" if timed else "literal"
        seen.add(action)
        identity = (
            index,
            sample,
            slot,
            key,
            "ok",
            route,
            rows,
            code,
            size,
            code,
            rows if api == "ids" else "-",
            200 if api == "http" else "-",
        )
        row = next(calls, None)
        require(
            row is not None and row[:12] == list(map(str, identity)),
            f"response at run {index}, slot {j}",
        )
        answer_rows += rows
        body_bytes += size
        if timed:
            require(row[15:] == ["-"] * 3, "trace in timed call")
            duration, cleanup, at = map(number, row[12:15])
            require(
                0 < duration <= 150 * 10**9 and at >= end and (api == "ids" or cleanup == 0),
                "invalid call clock",
            )
            end = at + duration + cleanup
            accounted += duration
            dropped += cleanup
            clocks.setdefault((api, sample, arm, block), {})[key] = duration
        else:
            require(row[12:15] == ["-"] * 3, "diagnostic clock")
            evidence.check(arm, key, rows, row[15:])
    require((len(seen), answer_rows, body_bytes) == (40, 4698184, 925564328), "worker totals")
    if timed:
        require(end <= wall and accounted == ns and dropped == drop, "worker clock budget")
    return last_end


def load():
    with gzip.open(HERE / "responses.tsv.gz", "rb") as f:
        raw = f.read(4414911)
    require(len(raw) == 4414910 and digest(raw) == CALLS, "response packet")
    worker = (HERE / "workers.tsv").read_bytes()
    require(digest(worker) == WORKERS, "worker packet")
    return (HERE / "answers.tsv").read_bytes(), worker, raw


def validate(answers, worker, raw, source=None):
    refs = references(answers, source)
    evidence = Evidence()
    clocks = {}
    workers = {}
    previous = 0
    calls = parse(raw, CALL_FIELDS)
    for run, (job, row) in enumerate(zip(schedule(), parse(worker, WORKER_FIELDS), strict=True)):
        previous = check_session(run, job, row, calls, refs, evidence, clocks, workers, previous)
    require(
        next(calls, None) is None
        and len(workers) == 128
        and len(clocks) == 256
        and all(set(group) == set(KEYS) for group in clocks.values()),
        "assignment coverage",
    )
    return Trial(clocks, workers, evidence.summary())


def assignments():
    """Expand the planned order independently of the response packet."""
    rows = (
        (i, stage, api, arm, block, pos, s, k, q)
        for i, (stage, api, arm, block, pos) in enumerate(schedule())
        for s in range(2)
        for k, q in enumerate(request_order(stage, block))
    )
    return tsv("run stage api arm block position pass index key", rows)

"""Full-stream equality checks and independent bounds from the segmented census."""

import csv
import gzip
import hashlib
import io
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
PRIOR = ROOT.parent / "incidence-billion-01"
ORDERS = ("SPO", "OSP", "SOP", "OPS", "PSO", "POS")
REORDER = {"SOP": "SPO", "OPS": "OSP"}
FOLDED = ("PSO", "POS")
N = 1_253_567_798
P = 8_604
EMITTED = N * 24
CONTAINER = 8_004_449_712
IMAGE = "4ccfd450416cd6efd4e2cea88ca3b6543b767cf95cb418e487071a1eea30fca8"
DRIVER = "ed66efe251e2e939a8f682d8c899177ec2eef2e8735c5ff199d61af99f901261"
BUILD = "682344a494f0197e56616cbb4736e53acbf3f7322faa5c250b5d1342077a069d"
CAPTURE = "dcac12e54ec74747fb44dadc2ba51778a32ae6f2218f699d532513c4dcea0d52"
OBSERVATIONS = "a706adfcc64345cfd1578615dfbdad92169b0697dd87d54fbf5be3273bd3026f"
ARCHIVE = "c2f88f80cea78dda9337e0b94160dab3cdfc5f6332017b11d81f71bade2a4cf7"
LIMITS = ["--limits", "300000000", "3221225472", "300000000"]
AS = 12 << 30
PAIRS = 1 << 25
TIMEOUT = 3450
DEPENDENCIES = {
    "pins.json": "0adc33d67cc4dd6a7e860e064513cf41a2a92078f41349557b0245bb23ddb2f5",
    "data/receipts.json": "26b160a7b5d6d8ef0a17ba350ef0dc6e93a45cdd94960e76add782b7d00dfe40",
    "data/whole.csv.gz": "6a12cb6faa267e3e8a1a090869578a75161a62f5d18859cb5562bb6caed1a214",
    "feed/graph.json": "4caa878aa210b6646ea15f329fc5373fa186128f57670386b5ba360ac2236bca",
    "feed/verify.py": "d051026f96f94e7c876a455c97fe4aef2f13c12d1a239b331edfb7ae47453a68",
    "calibration.json": "93ad867ab8c6bd014b4ede72889789e9d2de0bf3f8fa9211381cf09896cd8be3",
}


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def hash_value(s):
    need(type(s) is str and re.fullmatch("[a-f0-9]{64}", s), "invalid SHA-256")
    return s


def unique(items):
    values = dict(items)
    need(len(values) == len(items), "duplicate key")
    return values


def invalid_constant(_):
    raise ValueError("nonfinite JSON")


def read(path):
    return json.loads(path.read_bytes(), object_pairs_hook=unique, parse_constant=invalid_constant)


def wire(data, *, sort=False):
    return (json.dumps(data, allow_nan=False, separators=(",", ":"), sort_keys=sort) + "\n").encode()


def same(left, right, why):
    need(wire(left, sort=True) == wire(right, sort=True), why)


def shape(obj, keys):
    need(type(obj) is dict and obj.keys() == set(keys), "unexpected fields")


def integer(n, lo=0, hi=(1 << 64) - 1):
    need(type(n) is int and lo <= n <= hi, "integer out of range")
    return n


def dimensions(items, role):
    groups = role + "s"
    degree = "max_" + role
    return dict(anchors=sum(x[groups] for x in items),
                min_groups=max(x[groups] for x in items),
                min_degree=max(x[degree] for x in items),
                max_degree=sum(x[degree] for x in items))


def mass_bound(items, k):
    # k global objects touch at most k distinct object groups per predicate.
    return sum(min(x["rows"] - max(x["objects"] - k, 0), k * x["max_object"]) for x in items)


class Baseline:
    """Reconcile historical V5 references and derive per-order invariants."""

    def __init__(self, path):
        for name, expected in DEPENDENCIES.items():
            need(digest(path / name) == expected, "upstream digest " + name)
        need(digest(ROOT / "capture.py") == DRIVER, "measurement driver")
        pins = read(path / "pins.json")
        self.provenance = pins["evidence"]
        graph = read(path / "feed/graph.json")
        self.files = graph["files"]
        whole = pins["whole"]
        self.previous = whole["capture"]
        self.streams = whole["streams"]
        same([whole[k] for k in ("rows", "predicates", "bytes", "image")],
             [N, P, CONTAINER, IMAGE], "wrong upstream image")
        need(graph["triples"] == N, "graph count")
        scope = read(path / "data/receipts.json")["scopes"]["whole"]
        same(scope["matched"], [[o, self.streams[o]] for o in FOLDED], "prior order digests")
        need(scope["image"]["sha256"] == IMAGE and scope["exit"] == 0, "previous run")
        stages = scope["stages"]
        self.canonical = {k: stages["encode"]["feed"][k] for k in ("sum64", "xor64")}
        self.prior_peaks = {}
        for order in FOLDED:
            stage = stages["compare-" + order]
            self.prior_peaks[order] = integer(stage["meter"]["processes"][-1]["rss"], 1)
            same(stage["meter"]["match"], dict(bytes=EMITTED, sha256=self.streams[order]),
                 "earlier comparator")
            for k, v in dict(self.canonical, order=order, sha256=self.streams[order]).items():
                need(stage["feed"][k] == v, "earlier feed")
        calibration = read(path / "calibration.json")["relations"]
        self.selected = {name: dict(id=str(c["predicate"]), rows=c["edges"])
                         for name, c in zip(("P106", "P279"), calibration, strict=True)}
        fields = ("rows", "subjects", "objects", "max_subject", "max_object")
        with gzip.open(path / "data/whole.csv.gz", "rt", encoding="ascii") as f:
            items = [{key: int(x[key]) for key in fields} for x in csv.DictReader(f)]
        need(len(items) == P and sum(x["rows"] for x in items) == N, "predicate counts")
        self.bounds = {s.upper(): dimensions(items, s) for s in ("subject", "object")}
        self.spill = [mass_bound(items, k) for k in range(1 + N // (PAIRS + 1))]

    def cache(self, order):
        sizes = {"graph.seg": CONTAINER}
        if order not in FOLDED:
            sizes.update((name, x["size"]) for name, x in sorted(self.files.items()))
        return dict(state="cold", verified=True, pages=[
            dict(file=name, pages=(size + 4095) // 4096, resident=0)
            for name, size in sizes.items()
        ])

    def feed(self, doc, order, wall):
        expected = dict(ok=True, version="v5-fullfeed-01", order=order, scope="full",
                        manifest_sha256=self.files["MANIFEST"]["sha256"], graph_rows=N,
                        cache_mib=64, rows=N, bytes=EMITTED, scanned_rows=N, checksum_rows=N,
                        sha256=hash_value(doc["sha256"]), predicate_count=0, predicates={},
                        predicate_checksum_rows=0, largest_predicate=None,
                        batches=integer(doc["batches"], 1, N),
                        elapsed_ns=integer(doc["elapsed_ns"], 1, wall),
                        **self.canonical, **self.selected)
        same(doc, expected, "V5 receipt")
        return expected["sha256"]

    def transform(self, doc, order, wall):
        bounds = self.bounds["SUBJECT" if order == "SOP" else "OBJECT"]
        count = integer(doc["groups"], bounds["min_groups"], bounds["anchors"])
        degree = integer(doc["max_degree"], bounds["min_degree"], bounds["max_degree"])
        need(N <= count * degree and degree <= N - count + 1, "leading term distribution")
        # Vector doubles from 64 and stops at 2^25 pairs. A spill writes all
        # pairs for a leading key only if its degree strictly exceeds that cap.
        capacity = min(PAIRS, 1 << (max(64, degree) - 1).bit_length())
        spills = integer(doc["spilled_groups"], 0, min(count, N // (PAIRS + 1)))
        need(bool(spills) == (degree > PAIRS), "spill count")
        nbytes = integer(doc["spill_bytes"])
        lower = degree + (spills - 1) * (PAIRS + 1) if spills else 0
        upper = min(spills * degree, self.spill[spills], N - count + spills)
        need(16 * lower <= nbytes <= 16 * upper and nbytes % 16 == 0, "spill payload")
        same(doc, dict(ok=True, version="reorder-01", source_order=REORDER[order],
                       order=order, rows=N, bytes=EMITTED, groups=count, max_degree=degree,
                       ordered_groups=integer(doc["ordered_groups"], 0, count),
                       peak_buffer_bytes=capacity * 16, spilled_groups=spills, spill_bytes=nbytes,
                       peak_spill_bytes=degree * 16 if spills else 0, checksum_rows=N,
                       elapsed_ns=integer(doc["elapsed_ns"], 1, wall), **self.canonical),
             "tail permutation receipt")

    def reader(self, doc, order, wall):
        leading_object = order.replace("P", "")[0] == "O"
        bounds = self.bounds["OBJECT" if leading_object else "SUBJECT"]
        anchors = bounds["anchors"]
        fixed = order[0] == "P"
        last = order[-1] == "P"
        required = 1 if leading_object else bounds["min_degree"]
        runs = anchors if leading_object else N
        peak = integer(doc["peak_unresolved"], required, P if leading_object else 300_000_000)
        need(last or peak == required, "unresolved run count")
        pushes = integer(doc["pushes"], 0 if fixed else P)
        moves = integer(doc["moves"], 0, 13 * pushes)
        bypass = integer(doc["bypass"])
        extra = pushes + bypass - (0 if fixed else anchors)
        need(0 <= extra <= (N if last else 0), "radix queue accounting")
        opened = integer(doc["open_ns"], 1, wall)
        scanned = integer(doc["scan_ns"], 1, wall - opened)
        same(doc, dict(ok=True, command="all", mode="winner", order=order, rows=N, predicates=P,
                       bytes=EMITTED, container_bytes=CONTAINER, open_ns=opened, scan_ns=scanned,
                       elapsed_ns=opened + scanned,
                       work_bytes=integer(doc["work_bytes"], CONTAINER, 10 << 30),
                       peak_unresolved=peak, peak_cursors=1 if fixed else P, runs=runs,
                       pushes=pushes, moves=moves, bypass=bypass, aligned=True), "reader receipt")

    def shared(self, stages, tail):
        reader = stages[tail]["reader"]
        obj = tail == "OSP"
        ref = stages["OPS" if obj else "SOP"]["transform"]
        anchors = self.bounds["OBJECT" if obj else "SUBJECT"]["anchors"]
        groups = ref["groups"]
        degree = ref["max_degree"]
        peak = reader["peak_unresolved"]
        if obj:
            need(anchors <= groups * peak and peak <= degree, "shared predicates per object")
        else:
            need(peak == degree, "largest shared subject")
        # A - G excess anchors require at least ceil((A-G)/(P-1))
        # shared keys. At least max(0,2G-A) keys are unique to one predicate.
        excess = anchors - groups
        shared_rows = reader["pushes"] + reader["bypass"] - anchors
        need(excess + (excess + P - 2) // (P - 1) <= shared_rows <= N - max(0, groups - excess),
             "secondary merge accounting")


def roles(order):
    if order in FOLDED:
        return ("reader",)
    if order in REORDER:
        return ("feed", "transform", "reader")
    return ("feed", "reader")


def filenames():
    sealed = {"capture.py", "exp.err", "exp.log", "exp.rc", "plan.json", "summary.json"}
    for order in ORDERS:
        label = "verify-" + order
        sealed.update(label + ext for ext in (".plan", ".usage", ".verification"))
        sealed.update(f"{label}-{i}.err" for i in range(len(roles(order))))
    return sealed


def manifest(files):
    need(type(files) is dict and files.keys() <= filenames(), "invalid capture inventory")
    return "".join(f"{hash_value(v)}  ./{k}\n" for k, v in sorted(files.items())).encode("ascii")


def inventory(record, files, build):
    """Recover the private 86-member manifest from published digests alone."""
    need(sha(record) == BUILD and sha(manifest(files)) == CAPTURE, "wrong acquisition")
    book = {}
    for line in record.decode("ascii").splitlines():
        h, name = line.split("  ")
        need(name not in book, "duplicate build commitment")
        book[name] = hash_value(h)
    programs = {"all", "reorder", "reader", "stream", "fused"}
    executables = programs | {p + "-tests" for p in programs}
    receipts = {p + "-" + phase + "." + suffix for p in programs
                for phase in ("build", "suite", "test") for suffix in ("log", "err", "rc")}
    shape(book, receipts | executables | {"build-env"})
    need(build["reader"] == book["all"] and build["transform"] == book["reorder"],
         "different reader or reference executable")
    for name in receipts:
        if name.endswith(".rc"):
            need(book[name] == sha(b"0\n"), "build status")
        elif not name.endswith("-test.log"):
            need(book[name] == sha(b""), "unexpected build output")
    # Binaries stayed on the machine. Their commitments remain in RECORD.
    content = {"check655/RECORD": BUILD, "check655/six01-CAPTURE": CAPTURE}
    content.update(("check655/" + k, v) for k, v in book.items() if k not in executables)
    content.update(("check655/six01/" + k, v) for k, v in files.items())
    ordered = sorted(content)
    paths = sha("".join(k + "\0" for k in ordered).encode("ascii"))
    names = {"r655-OBS": OBSERVATIONS, "r655-paths0": paths}
    names.update((k, content[k]) for k in ordered)
    obs = "".join(f"{names[k]}  {k}\n" for k in [*ordered, "r655-paths0"])
    need(len(names) == 86 and sha(obs.encode("ascii")) == OBSERVATIONS, "observation seal")
    return names


def meter(doc, order):
    shape(doc, ("arm", "elapsed_ns", "match", "processes", "samples", "scratch_sampled",
                "scratch_end"))
    need(doc["arm"] == "verify-" + order, "wrong arm")
    elapsed = integer(doc["elapsed_ns"], 1, TIMEOUT * 10**9)
    integer(doc["samples"], 1)
    integer(doc["scratch_sampled"])
    integer(doc["scratch_end"], 0, 0)
    same(doc["match"], dict(bytes=EMITTED, sha256=hash_value(doc["match"]["sha256"])),
         "truncated stream")
    workers = doc["processes"]
    need(type(workers) is list, "missing workers")
    for i, (role, proc) in enumerate(zip(roles(order), workers, strict=True)):
        shape(proc, ("arm", "returncode", "rss", "user", "sys", "maj", "min", "inblk", "outblk"))
        integer(proc["arm"], i, i)
        integer(proc["returncode"], 0, 0)
        need(integer(proc["rss"], 1, 2 << 30 if role == "transform" else AS) % 1024 == 0,
             "Linux wait4 RSS units")
        for name in ("user", "sys"):
            x = proc[name]
            need(type(x) in (int, float) and 0 <= x <= TIMEOUT * 10, "invalid user/system time")
        for name in ("maj", "min", "inblk", "outblk"):
            integer(proc[name])
    return elapsed


def stage(base, docs, order):
    label = "verify-" + order
    raw = docs[label + ".usage"]
    wall = meter(raw, order)
    result = {name: docs[f"{label}-{i}.err"] for i, name in enumerate(roles(order))}
    base.reader(result["reader"], order, wall)
    source = REORDER.get(order, order)
    if order in FOLDED:
        source_sha = base.streams[order]
        method = "hash of verified V5 stream"
    else:
        source_sha = base.feed(result["feed"], source, wall)
        method = "bytewise"
    if order in REORDER:
        base.transform(result["transform"], order, wall)
    else:
        need(raw["match"]["sha256"] == source_sha, "reference mismatch")
    witness = dict(order=order, match=raw["match"], input_order=source, reference=method,
                   duration_ns=wall)
    same(docs[label + ".verification"], witness, "verification record")
    return dict(result, witness=witness, source_sha=source_sha, meter=raw)


def tables(base, stages):
    streams = [["order", "reference", "source_order", "rows", "checked_bytes", "sha256",
                "source_sha256"]]
    costs = [["order", "role", "maxrss_bytes", "minor_faults", "major_faults", "input_blocks",
              "output_blocks", "group_count", "largest_group", "pair_capacity_bytes",
              "spilled_groups", "spill_write_bytes", "peak_spill_bytes"]]
    reader = [["order", "reader_peak_rss_bytes", "previous_predicate_peak_rss_bytes",
               "work_model_bytes", "peak_cursors", "peak_unresolved", "queue_pushes",
               "radix_moves", "bypass", "shared_tail_rows", "input_pages_verified_cold",
               "scratch_samples", "visible_scratch_peak_bytes", "visible_scratch_end_bytes"]]
    for order, st in stages.items():
        w = st["witness"]
        method = ("previous-v5-sha256" if order in FOLDED else
                  "bytewise-v5-tail-sort" if order in REORDER else "bytewise-v5")
        streams.append([order, method, w["input_order"], N, EMITTED,
                        w["match"]["sha256"], st["source_sha"]])
        for role, child in zip(roles(order), st["meter"]["processes"], strict=True):
            extra = [st[role].get(k, "") for k in ("groups", "max_degree", "peak_buffer_bytes",
                                                   "spilled_groups", "spill_bytes",
                                                   "peak_spill_bytes")]
            costs.append([order, role, child["rss"], child["min"], child["maj"], child["inblk"],
                          child["outblk"], *extra])
        r, usage = st["reader"], st["meter"]
        shared = ""
        if order.endswith("P"):
            key = "SUBJECT" if order == "SOP" else "OBJECT"
            shared = r["pushes"] + r["bypass"] - base.bounds[key]["anchors"]
        pages = sum(x["pages"] for x in base.cache(order)["pages"])
        reader.append([order, usage["processes"][-1]["rss"], base.prior_peaks.get(order, ""),
                       r["work_bytes"], r["peak_cursors"], r["peak_unresolved"], r["pushes"],
                       r["moves"], r["bypass"], shared, pages, usage["samples"],
                       usage["scratch_sampled"], usage["scratch_end"]])
    out = {}
    for name, rows in (("streams", streams), ("resources", costs), ("reader", reader)):
        buf = io.StringIO()
        csv.writer(buf, lineterminator="\n").writerows(rows)
        out[name + ".csv"] = buf.getvalue().encode("ascii")
    return out


def review(base, packet, pins):
    shape(packet, ["capture", "documents", "cache", "build", "prior_identity"])
    shape(pins, ["record", "capture", "build", "packet"])
    for pin in pins.values():
        hash_value(pin)
    need(sha(wire(packet)) == pins["packet"], "changed public document")
    build = packet["build"]
    same(build, dict(record=pins["record"], reader=hash_value(build["reader"]),
                     transform=hash_value(build["transform"]), feed=base.provenance["feed_binary"],
                     tests=dict(reader=64, transform=5)), "build record")
    need(sha(wire(build)) == pins["build"] and packet["prior_identity"] is True,
         "changed build or input projection")
    files = packet["capture"]
    need(sha(manifest(files)) == pins["capture"] and files.keys() == filenames(),
         "sealed inventory")
    need(files["capture.py"] == DRIVER and files["exp.err"] == sha(b"")
         and files["exp.rc"] == sha(b"0\n"), "driver result")
    same(packet["cache"], {order: base.cache(order) for order in ORDERS},
         "input page residency")
    docs = packet["documents"]
    # Reconstruct exact original Rust and Python single-line JSON bytes.
    shape(docs, {name for name in files if name.startswith("verify-") and
                 not name.endswith(".plan")} | {"summary.json"})
    for name, doc in docs.items():
        need(sha(wire(doc)) == files[name], "raw receipt digest " + name)
    return tables(base, checks(base, docs))


def checks(base, docs):
    stages = {o: stage(base, docs, o) for o in ORDERS}
    for derived, source in REORDER.items():
        need(stages[derived]["source_sha"] == stages[source]["source_sha"],
             "different V5 feed in derived order")
    for order in ("SOP", "OSP"):
        base.shared(stages, order)
    need(len({st["reader"]["work_bytes"] for st in stages.values()}) == 1,
         "different image admission model")
    summary = [s["witness"] for s in stages.values()]
    need(len({v["match"]["sha256"] for v in summary}) == len(ORDERS), "aliased order streams")
    same(docs["summary.json"], dict(input_sha=IMAGE, rows=N, streams=summary),
         "final image or six-order sequence")
    return stages


def verify(base, directory, *, historical=True):
    pins = read(directory / "pins.json")
    packet = read(directory / "receipts.json")
    if historical:
        need(pins["record"] == BUILD and pins["capture"] == CAPTURE, "foreign release")
        inventory((directory / "build-record.txt").read_bytes(), packet["capture"], packet["build"])
    for name, value in review(base, packet, pins).items():
        need((directory / name).read_bytes() == value, "table mismatch " + name)
    return packet["documents"]["summary.json"]


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--prior", type=Path, default=PRIOR)
    parser.add_argument("--data", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    verify(Baseline(args.prior), args.data)
    print(f"Verified six receipts for {N:,} rows. Four live comparisons, two historical digests.")

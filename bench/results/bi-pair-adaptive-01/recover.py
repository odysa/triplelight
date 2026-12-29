"""Rebuild the acquisition driver, Rust deltas and deterministic reply witnesses."""
from hashlib import sha256
from itertools import islice
from pathlib import Path
import gzip
import json
import re

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "source"
PIN = "fb88ef86fb1dc5026847336f0a1d97f7248daef167c0c3bbbb886072a0f13c70"
DELTA = "89f222b46375d0a86518838106b1fa7a7c7b3e13a0782d16ac5aee671ad7d71a"


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(data):
    return sha256(data).hexdigest()


def checked(data, expected):
    need(sha(data) == expected, f"hash mismatch, expected {expected}")
    return data


def commitments():
    return json.loads(checked((ROOT / "evidence/commitments.json").read_bytes(), PIN))


def inventory(root):
    files = {}
    for f in root.rglob("*"):
        need(not f.is_symlink(), "symbolic link")
        if f.is_file() and f != root / "SHA256SUMS":
            files[f.relative_to(root).as_posix()] = sha(f.read_bytes())
    return "".join(f"{h}  {key}\n" for key, h in sorted(files.items())).encode()


def revisions(data, edits):
    """Line intervals against an immutable preimage, zero-based and half open."""
    lines = data.decode().splitlines(True)
    out, end = [], 0
    for lo, hi, repl in edits:
        need(type(lo) is type(hi) is int and end <= lo <= hi <= len(lines), "delta interval")
        need(type(repl) is list and all(type(s) is str for s in repl), "delta replacement")
        out.extend(lines[end:lo])
        out.extend(repl)
        end = hi
    return "".join(out + lines[end:]).encode()


def patch_relation(prior, trial, delta):
    """Check that prior plus delta produces trial on any matching base.

    Equal unchanged regions are represented by distinct line numbers. The
    changed regions use exact bytes from either cumulative diff's preimage.
    """
    def sections(data):
        parts = [part.split(b"\n", 1) for part in data.split(b"diff --git ")[1:]]
        need(len(dict(parts)) == len(parts), "duplicate file diff")
        return dict(parts)

    def changes(part):
        for chunk in part.split(b"\n@@ -")[1:]:
            header, *lines = chunk.splitlines()
            m = re.match(rb"(\d+),(\d+) \+(\d+),(\d+) @@", header)
            need(m and all(x[:1] in (b"+", b"-", b" ") for x in lines), "hunk syntax")
            a, n, b, k = map(int, m.groups())
            old = [x[1:] for x in lines if not x.startswith(b"+")]
            new = [x[1:] for x in lines if not x.startswith(b"-")]
            need((len(old), len(new)) == (n, k), "hunk lengths")
            yield max(a - 1, 0), old, max(b - 1, 0), new

    def apply(src, hunks):
        out, at = [], 0
        for i, old, j, new in hunks:
            need(at <= i and src[i:i+len(old)] == old, "incompatible patch context")
            out.extend(src[at:i])
            need(len(out) == j, "hunk target drift")
            out.extend(new)
            at = i + len(old)
        return out + src[at:]

    a, b, step = map(sections, (prior, trial, delta))
    need(a.keys() == b.keys() and len(step) == 2 and
         {f for f in a if a[f] != b[f]} == step.keys(), "delta file set")
    for name in step:
        old, new, change = [list(changes(d[name])) for d in (a, b, step)]
        src = list(range(max(i + len(lines) for i, lines, *_ in old + new)))
        for i, lines, *_ in old + new:
            src[i:i+len(lines)] = lines
        need(apply(apply(src, old), change) == apply(src, new), "delta disagrees with trial")


def patches(previous, dest, pins):
    src = previous / "source"
    prior = checked(gzip.decompress((src / "pair.patch.gz").read_bytes()), pins["previous_patch"])
    upgrade, rejected = json.loads(gzip.decompress((SOURCE / "intakes.json.gz").read_bytes()))
    full = checked(revisions(prior, upgrade), pins["candidate"]["patch_sha"])
    failed = checked(revisions(full, rejected), pins["rejected"])
    delta = checked(gzip.decompress((SOURCE / "adaptive.patch.gz").read_bytes()), DELTA)
    stock = checked(gzip.decompress((src / "stock.patch.gz").read_bytes()), pins["stock_patch"])
    patch_relation(prior, full, delta)
    # Keep a separately applicable two-file patch and two exact cumulative intakes.
    for name, data in (("adaptive.patch", delta), ("trial.patch", full),
                       ("rejected.patch", failed), ("stock.patch", stock)):
        (dest / name).write_bytes(data)


def unpack(previous, dest, pins):
    dest.mkdir()
    patches(previous, dest, pins)
    kit = dest / "driver"
    kit.mkdir()
    prior = previous / "source"
    fixtures = json.loads((prior / "fixtures-text.json").read_bytes())
    old = checked((SOURCE / "registered.sha256").read_bytes(), pins["kit"])
    for line in old.decode().splitlines():
        digest, name = line.split("  ")
        if name in ("README.md", "pilot.sh"):
            continue
        if name in fixtures:
            need(re.fullmatch(r"(queries/\w+\.rq|jena/(bsbm|bi11)/\w+\.json)", name), "fixture name")
            data = fixtures[name].encode()
        else:
            need(re.fullmatch(r"[\w-]+\.(py|json)", name), "driver file")
            local = SOURCE / "driver" / name
            data = (local if local.exists() else prior / "driver" / name).read_bytes()
            # This version shares collect.py with the original driver.
            if name in ("audit.py", "collect.py", "protocol.py", "study.py", "tests.py"):
                data += b"\n"
        path = kit / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as f:
            f.write(checked(data, digest))
    (kit / "SHA256SUMS").write_bytes(inventory(kit))
    return kit


def bind_local_stock(kit, api_paths, release):
    """Only an explicitly requested new acquisition uses new executable hashes."""
    path = kit / "protocol.py"
    text = path.read_text()
    start = text.index("STOCK = ")
    end = text.index("VERSION =", start)
    hashes = {}
    for api, name in api_paths.items():
        with (release / name).open("rb") as f:
            h = sha256()
            while chunk := f.read(1 << 20):
                h.update(chunk)
            hashes[api] = h.hexdigest()
    need(len(set(hashes.values())) == 2, "stock products must differ")
    path.write_text(text[:start] + "STOCK = " + repr(hashes) + "\n" + text[end:])
    (kit / "SHA256SUMS").write_bytes(inventory(kit))


def decimals(n, order):
    """Walk successive integers in spelling order, independently of the registered trie."""
    if order == "descending":
        x = min(9,n-1)
        while x:
            while 10 * x < n:
                x = min(10*x + 9, n-1)
            yield x
            while x and x % 10 == 0:
                x //= 10
                yield x
            x -= 1
        yield 0
        return
    yield 0
    x = 1
    while x and x < n:
        if order == "dictionary":
            while 10*x < n:
                x *= 10
            yield x
            while x and (x % 10 == 9 or x + 1 >= n):
                x //= 10
                if x:
                    yield x
        else:
            yield x
            if 10*x < n:
                x *= 10
                continue
            while x and (x % 10 == 9 or x + 1 >= n):
                x //= 10
        if x:
            x += 1


def products(n, key):
    if key in ("tie_limit", "error_limit"):
        if n == 80_000:
            seen = set()
            for review in decimals(20*n, "dictionary"):
                product = review % n
                if product not in seen:
                    seen.add(product)
                    yield product
        else:
            yield from decimals(n, "dictionary")
    else:
        yield from decimals(n, "descending" if key == "key_desc" else "ascending")


def guard_rows(p, n, key):
    # The generator emits 20 review rounds. Products with the same residue
    # mod 12 have identical counts. An overlapping month contributes twice.
    width = 4 if key == "overlap" else 2
    classes = {}
    for x in range(12):
        dates = [(review + 5*t) % 12 + 1 for t, review in enumerate(range(x,20*n,n))]
        a = sum(4 <= d < 4 + width for d in dates)
        b = sum(2 <= d < 2 + width for d in dates)
        if a and b:
            classes[x] = (a,b)
    if key == "overlap":
        peak = max(a/b for a,b in classes.values())
        need(peak in (1.5, 2.0), "overlap maximum must be exactly representable")
        classes = {r:v for r,v in classes.items() if v[0] / v[1] == peak}

    def integer(x):
        return dict(type="literal", value=str(x), datatype=p.o.XSD + "integer")

    offset = 3 if key == "key_asc" else 0
    eligible = (v for v in products(n,key) if v % 12 in classes)
    for x in islice(eligible, offset, offset + 10):
        a, b = classes[x % 12]
        row = dict(product=dict(type="uri", value=f"http://bsbm.org/Product{x}"))
        if key == "overlap":
            row["ratio"] = dict(type="literal", value=str(a/b), datatype=p.o.XSD + "float")
        else:
            row.update(monthCount=integer(a), monthBeforeCount=integer(b))
            if key not in ("missing", "error_limit"):
                row["score"] = integer(0)
        yield row


def body(p, suite, key):
    """Serialize a witness. BI11 Q4 deliberately uses the archived incorrect response."""
    scale = p.o.DATA[suite]["scale"]
    if key in p.o.KEYS:
        names = list(reversed(p.o.ORDER[key]))
        raw = p.o.jena(suite, key)
        if suite == "bi11" and key == p.Q4:
            raw = (p.HERE / "prior-q4.json").read_bytes()
        _, rows = p.o.decode(raw)
    else:
        names = ["product", "ratio"] if key == "overlap" else ["product", "monthCount", "monthBeforeCount", "score"]
        rows = list(guard_rows(p, scale * 80_000, key))

    def term(value):
        return {k:value[k] for k in ("type", "value", "datatype") if k in value}

    bindings = [{k:term(row[k]) for k in names if k in row} for row in rows]
    return json.dumps(dict(head=dict(vars=names), results=dict(bindings=bindings)),
                      separators=(",", ":"), allow_nan=False).encode()


def witnesses(p, design, dest):
    dest.mkdir()
    index = {}
    for job in design["schedule"]:
        for _, _, key in p.calls(job):
            suite = job["suite"]
            if (suite, key) in index:
                continue
            data = body(p, suite, key)
            info = p.o.inspect(data)
            expected = design["references"][suite][key]
            failure = suite == "bi11" and key == p.Q4
            need(p.o.compare(info, expected) == ("terms_or_multiplicity" if failure else "exact"),
                 "independent witness mismatch")
            if failure:
                need(info["typed_sha256"] == p.DATABASES[suite]["prior_q4"], "historical Q4")
            (dest / info["wire_sha256"]).write_bytes(data)
            index[suite, key] = dict(**info, target=expected["typed_sha256"],
                                     reference_bag=expected["bag_sha256"])
    need(len(index) == 18, "answer class count")
    return index

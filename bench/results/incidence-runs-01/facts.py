"""Small immutable evidence and checks for four WDBench SELECT bags."""
from hashlib import sha256
import json
from pathlib import Path

DATA = Path(__file__).resolve().parent / "evidence"
PIN = "847c928da3022437fb5e63b69c187875bc466d5637ce13b70a65d1e64dd2ef1f"
CASES = ("185", "186", "187", "373")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def pairs(items):
    out = dict(items)
    require(len(out) == len(items), "duplicate JSON key")
    return out


def small(path):
    limit = 1 << 19
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= limit,
            "expected a small regular file")
    with path.open("rb") as file:
        raw = file.read(limit + 1)
    require(len(raw) <= limit, "receipt too large")
    return raw


def decode(raw):
    return json.loads(raw, object_pairs_hook=pairs)


def load(path):
    return decode(small(path))


# The first atom is mandatory. Each subsequent tuple of properties forms
# one OPTIONAL BGP. Except for the fixed Q5 test the next variable advances
# after every occurrence, even when an earlier predicate repeats.
SHAPES = {
    "185": (17, (17, 3761), (3793,)),
    "186": (17, (17,), (1549,), (1549,)),
    "187": (17, (3761,), (3793,)),
    "373": (31, (106, 1449, 646)),
}


def identity(shape):
    first, *groups = shape
    leaves = iter(range(2, 6))

    def atom(p):
        obj = "<http://www.wikidata.org/entity/Q5>" if p == 31 else f"?x{next(leaves)}"
        return f"?x1 <http://www.wikidata.org/prop/direct/P{p}> {obj} ."

    parts = [atom(first)]
    for group in groups:
        parts.append("OPTIONAL { " + " ".join(map(atom, group)) + " }")
    # The source body ends in a space. The wrapper adds a second one.
    return sha256(("SELECT * WHERE { " + " ".join(parts) + "  }").encode()).hexdigest()


def evidence():
    manifest = small(DATA / "refs.sha256")
    require(sha256(manifest).hexdigest() == PIN, "unknown source receipt")
    pins = {file: digest for digest, file in map(str.split, manifest.decode().splitlines())}

    def read(name):
        local = "query-digests.txt" if name == "prepare.log" else name
        raw = small(DATA / local)
        require(sha256(raw).hexdigest() == pins[name], f"changed {name}")
        return raw.decode()

    info = json.loads(read("codes.json"))
    require(info["variant"] == "derived-55-v1" and info["duplicate_codes"] == 0,
            "the identity and count arguments use this injective map")
    query = {p[1][5:]: p[2] for line in read("prepare.log").splitlines()
             if (p := line.split())[0] == "case"}
    require(tuple(query) == CASES and query == {k: identity(v) for k, v in SHAPES.items()},
            "query body or group mapping")
    edges, translated, masks, roots = {}, {}, {}, {}
    for line in read("derive.tsv").splitlines():
        p = line.split()
        if p[0] == "predicate":
            edges[int(p[1])], translated[int(p[1])] = int(p[3]), int(p[5])
        if p[0] == "human_mask":
            masks[int(p[1])] = int(p[3])
        if p[0] == "family":
            roots[int(p[1])] = int(p[3])
            require(80 + 8 * int(p[3]) + 4 * int(p[5]) == int(p[7]), "family size")
    truth, reports = {}, {}
    for line in read("stats.tsv").splitlines():
        key, status, mode, *entries = line.split()
        fields = dict(s.split("=") for s in entries)
        code = fields.pop("codes_sha256")
        require((status, mode, code) == ("derived", "mode=stats", info["codes_sha256"]),
                "bad reference")
        n = key[5:]
        truth[n] = {k: int(v) for k, v in fields.items()}
        reports[n] = line
        require(truth[n]["roots"] == roots[31 if n == "373" else 17], "root count")
    require(tuple(truth) == CASES, "case list")
    return dict(pins=pins, query=query, info=info, edges=edges, sums=translated,
                masks=masks, roots=roots, truth=truth, reports=reports)


def columns(k):
    return 5 if k in ("185", "186") else 4


def bytes_in_frame(k, n):
    cols = columns(k)
    names = "\t".join(f"x{i+1}" for i in range(cols))
    header = f"TLFULL1\topts/{k}\t{n}\t{cols}\n{names}\n"
    return len(header) + 8 * cols * n


def summary(f):
    table = {}
    for k, d in f["truth"].items():
        n, cols = d["rows"], columns(k)
        nulls = [d[f"x{i}_null"] for i in range(1, cols + 1)]
        absent = d["rows_with_null"]
        require(d["columns"] == cols and d["cells"] == n * cols, "width or size")
        require(d["roots"] <= n <= d["roots"] * d["max_block"], "root bound")
        require(max(nulls) <= absent <= min(n, sum(nulls)) and nulls[0] == 0, "null union")
        if k in ("185", "187"):
            require(not nulls[1] and (k != "185" or nulls[2] == nulls[3]), "joint miss")
            b, c = nulls[2], nulls[-1]
            groups = [b+c-absent, absent-b, absent-c, n-absent]
        else:
            wanted = 3 if k == "186" else 1
            require(nulls == [0]*wanted + [absent]*(cols-wanted), "joint missing fields")
            groups = [absent, n-absent]
        require(min(groups) >= 0 and sum(groups) == n, "group accounting")
        table[k] = dict(roots=d["roots"], rows=n, cells=d["cells"], unbound=sum(nulls),
                        complete=n-absent, rows_by_arm_mask=groups, max_block=d["max_block"],
                        coverage_bytes=8*((d["max_block"]+63)//64), frame=bytes_in_frame(k,n))
    total = {field: sum(row[field] for row in table.values())
             for field in ("rows", "cells", "unbound", "complete", "frame")}
    a, b = (table[k]["rows_by_arm_mask"] for k in ("185", "187"))
    extra = [x-y for x, y in zip(a, b, strict=True)]
    require(extra[0] == extra[2] == 0 and min(extra) >= 0, "optional alias identity")
    m = f["masks"]
    require(sum(m.values()) == table["373"]["roots"] and
            sum(m[i] for i in range(7)) == table["373"]["rows_by_arm_mask"][0],
            "human mask agreement")
    lost = [sum(m[j] for j in range(7) if j & bit) for bit in (1,2,4)]
    words = f["sums"]
    require(words[646] == m[7], "one P646 value per complete human")
    cross = table["373"]["complete"] - words[106] - words[1449] + m[7]
    require(cross >= 0, "negative complete interaction")
    # At least this many roots have exactly one P17 choice and no optional
    # B,C,D. Varying their P17 choices by a permutation preserves all the
    # aggregate shapes. Sum floor(log2(i)) for i=1..simple exactly.
    simple = max(0, 2 * f["roots"][17] - sum(words[p] for p in (17, 3761, 3793, 1549)))
    ell = max(0, simple.bit_length() - 1)
    bits = ell * (simple + 1) - (2 << ell) + 2
    return dict(reference=PIN, cases=table, totals=total, present_but_unbound_roots_373=lost,
                singleton_roots_at_least=simple, generic_equality_summary_bits_at_least=bits,
                complete_106_1449_excess_product=cross,
                unequal_bound_x2_x3_by_mask_185=extra, equal_bound_x2_x3_185=b[1]+b[3])


if __name__ == "__main__":
    print(json.dumps(summary(evidence()), sort_keys=True, indent=2))

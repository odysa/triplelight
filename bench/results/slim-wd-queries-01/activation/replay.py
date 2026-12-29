"""Replay the published activation census. This script needs only this directory."""

from hashlib import sha256
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIZES = {"mini": 36, "counts": 280}
ROWS = {"mini": 17258, "counts": 280}
ARMS = ("offsets", "reuse")
APIS = ("embedded", "http")
PHASES = ("fresh", "repeat")
COUNTERS = (
    "Pair Eligible ColdFirst ColdNext Hit HitEof HitRows ReadCalls ReadBytes ReadError Retry Clear OffsetError"
).split()

WORKERS = [(s, "0", m, a) for s in SIZES for m in ARMS for a in APIS]
VECTORS = [(*k, p) for k in WORKERS for p in ("startup", *PHASES)]
PAIRS = [(s, "0", a, p) for s in SIZES for a in APIS for p in PHASES]
SCHEMA = {
    "workers.tsv": (
        WORKERS,
        "suite block arm api",
        "requested enabled start_pages service_exit worker_exit sigterm worker_ok timeout errors events",
    ),
    "vectors.tsv": (
        VECTORS,
        "suite block arm api phase",
        "planned ok other verified rows " + " ".join(COUNTERS),
    ),
    "outcomes.tsv": (
        PAIRS,
        "suite block api phase",
        "pairs with_pair with_eligible with_hit shape_changes "
        "hit_less hit_same hit_more nohit_less nohit_same nohit_more "
        "hits_less hits_same hits_more calls_less calls_same calls_more "
        "decrease_B increase_B decrease_calls increase_calls",
    ),
}
PINS = {
    "workers.tsv": "42c9baca188ee1d0207f7d0863ce29334b24ccbb5d3d4f5250d72770cf12ca63",
    "vectors.tsv": "0d6bd03d18138861f7953f66242e14efd385984d02108e33755bddfe04cd2a4f",
    "outcomes.tsv": "866309ad409a48831b067e326188b73681d4ffcae883b5b31895af8041dca33b",
}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def encode(name, data):
    keys, labels, fields = SCHEMA[name]
    require(data.keys() == set(keys), "missing or extra section")
    lines = [(labels + " " + fields).split()]
    for key in keys:
        row = data[key]
        require(set(row) == set(fields.split()), "unexpected field")
        require(all(type(v) is int for v in row.values()), "noninteger field")
        lines.append([*key, *(str(row[f]) for f in fields.split())])
    return "".join("\t".join(line) + "\n" for line in lines).encode("ascii")


def decode(name, raw):
    keys, _, fields = SCHEMA[name]
    lines = raw.decode("ascii").splitlines()
    data = {}
    for key, line in zip(keys, lines[1:], strict=True):
        numbers = map(int, line.split("\t")[len(key) :])
        data[key] = dict(zip(fields.split(), numbers, strict=True))
    require(encode(name, data) == raw, "noncanonical header, key, order or numbers")
    return data


def check_vector(d, enabled):
    require(all(type(x) is int and x >= 0 for x in d.values()), "negative or noninteger observation")
    require(d["Pair"] >= d["Eligible"] >= d["Hit"] >= d["HitEof"], "probe hierarchy")
    require(
        d["ColdFirst"] + d["ColdNext"] + d["Hit"] == (d["Eligible"] if enabled else 0),
        "missing or unexpected decisions",
    )
    require(d["HitRows"] >= 2 * d["Hit"] and bool(d["HitRows"]) == bool(d["Hit"]), "invalid rank span")
    require(
        d["ReadBytes"] >= d["ReadCalls"] and bool(d["ReadBytes"]) == bool(d["ReadCalls"]),
        "read accounting",
    )
    # These zeroes are results of this capture, not requirements for activation in general.
    require(
        not any(d[f] for f in ("HitEof", "ReadError", "Retry", "Clear", "OffsetError")),
        "unexpected EOF hit, clear, retry or error",
    )


def check_pair(n, d, off, on):
    require(all(type(x) is int and x >= 0 for x in d.values()), "invalid outcome count")
    require(d["pairs"] == n >= d["with_pair"] >= d["with_eligible"] >= d["with_hit"], "request census")
    require(
        d["shape_changes"] == 0 and all(off[k] == on[k] for k in ("Pair", "Eligible")), "probe drift"
    )
    for field in ("Pair", "Eligible", "Hit"):
        requests = d["with_" + field.lower()]
        require(requests <= on[field] and bool(requests) == bool(on[field]), "probe and request totals")
    require(d["with_eligible"] - d["with_hit"] <= on["Eligible"] - on["Hit"], "unexplained misses")
    for prefix, total in (
        ("hit", d["with_hit"]),
        ("nohit", n - d["with_hit"]),
        ("hits", on["Hit"]),
        ("calls", n),
    ):
        require(sum(d[prefix + "_" + v] for v in ("less", "same", "more")) == total, "outcome partition")
    for side, gross, arm in (("less", "decrease", off), ("more", "increase", on)):
        require(d["nohit_" + side] == 0, "byte exception in a request without hits")
        for requests, amount, measure in (
            ("hit_", "_B", "ReadBytes"),
            ("calls_", "_calls", "ReadCalls"),
        ):
            k, x = d[requests + side], d[gross + amount]
            require(k <= x <= arm[measure] and bool(k) == bool(x), "impossible gross movement")
    for v in ("less", "same", "more"):
        k, x = d["hit_" + v], d["hits_" + v]
        require(k <= x and bool(k) == bool(x), "hit distribution")
    require(off["ReadBytes"] - on["ReadBytes"] == d["decrease_B"] - d["increase_B"], "net byte mismatch")
    require(
        off["ReadCalls"] - on["ReadCalls"] == d["decrease_calls"] - d["increase_calls"],
        "net call mismatch",
    )


def replay(tables):
    workers, vectors, outcomes = (tables[name] for name in SCHEMA)
    answers = 0
    for key in WORKERS:
        suite, _, arm, api = key
        n, enabled, http = SIZES[suite], int(arm == "reuse"), int(api == "http")
        require(
            workers[key]
            == dict(
                requested=enabled,
                enabled=enabled,
                start_pages=0,
                service_exit=0,
                worker_exit=-15 * http,
                sigterm=http,
                worker_ok=1,
                timeout=0,
                errors=0,
                events=2 * n,
            ),
            "incomplete worker, wrong scope or setting",
        )
        require(not any(vectors[*key, "startup"].values()), "nonzero startup")
        for phase in PHASES:
            row = vectors[*key, phase]
            check_vector(row, enabled)
            require(
                row["planned"] == row["ok"] == row["verified"] == n
                and row["other"] == 0
                and row["rows"] == ROWS[suite],
                "status or answer mismatch",
            )
            answers += row["verified"]
    report = [
        "suite block api phase requests with_eligible with_hit probes eligible hits activated hits_per_eligible hits_per_pair "
        "off_B on_B net_B off_calls on_calls net_calls hit_less hit_same hit_more hits_without_decrease"
    ]
    for key in PAIRS:
        suite, block, api, phase = key
        d = outcomes[key]
        off, on = (vectors[suite, block, arm, api, phase] for arm in ARMS)
        check_pair(SIZES[suite], d, off, on)
        fields = [
            *key,
            d["pairs"],
            d["with_eligible"],
            d["with_hit"],
            on["Pair"],
            on["Eligible"],
            on["Hit"],
            int(on["Hit"] > 0),
        ]
        fields.extend(f"{on['Hit']}/{on[k]}" if on[k] else "NA" for k in ("Eligible", "Pair"))
        for measure in ("ReadBytes", "ReadCalls"):
            fields.extend((off[measure], on[measure], off[measure] - on[measure]))
        fields.extend((d["hit_less"], d["hit_same"], d["hit_more"], d["hits_same"] + d["hits_more"]))
        report.append(" ".join(map(str, fields)))
    pairs = sum(d["pairs"] for d in outcomes.values())
    require(answers == 2 * pairs == 2528, "coverage")
    report.append(f"Recorded {answers} verified answers in {pairs} pairs from {len(workers)} workers.")
    return "\n".join(report)


def verify(raw):
    require(raw.keys() == SCHEMA.keys(), "wrong files")
    tables = {name: decode(name, data) for name, data in raw.items()}
    report = replay(tables)
    require(
        {name: sha256(data).hexdigest() for name, data in raw.items()} == PINS,
        "published digest mismatch",
    )
    return report


if __name__ == "__main__":
    print(verify({name: (HERE / name).read_bytes() for name in SCHEMA}))

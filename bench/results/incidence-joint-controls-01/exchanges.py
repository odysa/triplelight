"""Typed scalar checks and trace coverage on the synthetic experiment only."""
from collections import Counter, defaultdict
from itertools import permutations
import json

from fixtures import controls
import judge
from records import digest, integer, pin, require, scan, table

MODES = ("ids", "http")
COLUMNS = ("mode position key scope query_sha256 expected status carrier grade lexical bytes "
           "body_sha256 encoding receipt strategies bgp_out_sum invalid_lines").split()
KNOWN = ("count-single", "count-binary-greedy", "count-binary-planner", "count-empty",
         "count-leapfrog", "planner", "greedy", "leapfrog", "ground", "empty")
STRATEGIES = (*KNOWN, "other")
TERM_ORDERS = tuple(permutations(("type", "value", "datatype")))


def body(lexical, code):
    order, fields, spacing, end = code
    require(order in "hr" and fields in "012345" and spacing in "cs" and end in "nl",
            "scalar encoding")
    info = dict(type="literal", value=lexical, datatype=judge.XSD_INTEGER)
    term = {k: info[k] for k in TERM_ORDERS[int(fields)]}
    head = dict(vars=["answer"])
    results = dict(bindings=[dict(answer=term)])
    doc = dict(head=head, results=results) if order == "h" else dict(results=results, head=head)
    return json.dumps(doc, separators=(",", ":") if spacing == "c" else None).encode() + (
        b"\n" if end == "l" else b"")


def project_body(raw, expected):
    require(judge.evaluate(raw, expected) == ("match", expected), "bad private grade")
    doc = json.loads(raw)
    term = doc["results"]["bindings"][0]["answer"]
    lexical = term["value"]
    fields = str(TERM_ORDERS.index(tuple(term)))
    prefix = ("h" if next(iter(doc)) == "head" else "r")+fields
    for suffix in ("cn", "cl", "sn", "sl"):
        if body(lexical, prefix+suffix) == raw:
            return lexical, prefix+suffix
    # Preserve only a digest and the checked integer lexical form for an unfamiliar serializer.
    return lexical, "unmodeled"


def strategies(raw, private=False):
    counts = Counter()
    if raw != "-":
        seen = set()
        for pair in raw.split(","):
            kind, number = pair.split("=")
            require(kind not in seen and (private or kind in STRATEGIES), "strategy")
            seen.add(kind)
            require(integer(number) > 0, "zero trace count")
            counts[kind if kind in KNOWN else "other"] += int(number)
    normalized = ",".join(f"{k}={counts[k]}" for k in sorted(counts)) or "-"
    if not private:
        require(normalized == raw, "noncanonical strategy histogram")
    return normalized, counts


def project(records, responses):
    output = []
    for r in records:
        mode = r["mode"]
        carrier = r["rows"] if mode == "ids" else r["http_code"]
        require(r["attempted"] == r["sent"] == "1" and r["reason"] == "-"
                and r["grade"] == "match" and r["value"] == r["expected"], "unexpected outcome")
        raw = responses[mode][r["key"]+".srj"]
        require(integer(r["bytes"]) == len(raw) and digest(raw) == r["body_sha256"], "wire identity")
        lexical, fmt = project_body(raw, integer(r["expected"]))
        output.append((mode, r["position"], r["key"], r["scope"], r["query"], r["expected"],
                       r["status"], carrier, r["grade"], lexical, r["bytes"], r["body_sha256"], fmt,
                       r["receipt"], strategies(r["strategies"], private=True)[0],
                       r["bgp_out_sum"], r["invalid_lines"]))
    return table(COLUMNS, output)


def checks(raw):
    panel = list(controls())
    require(len(panel) == 159, "frozen request count")
    events = list(scan(raw, COLUMNS))
    require(len(events) == 318, "exchange census")
    seen = set()
    groups = defaultdict(Counter)
    for slot, r in enumerate(events):
        mode, i = MODES[slot // 159], slot % 159
        key, scope, text, number = panel[i]
        require((r["mode"], integer(r["position"]), r["key"], r["scope"]) == (mode, i+1, key, scope)
                and r["query_sha256"] == digest(text.encode()) and integer(r["expected"]) == number
                and r["status"] == "ok" and integer(r["carrier"]) == (1 if mode == "ids" else 200)
                and r["grade"] == "match", "request or scalar drift")
        require(pin(r["receipt"]) not in seen, "duplicate exchange commitment")
        seen.add(r["receipt"])
        fmt, mark, n = r["encoding"], pin(r["body_sha256"]), integer(r["bytes"], 65536)
        require(n > 0, "empty scalar result")
        result = body(r["lexical"], "h0cn" if fmt == "unmodeled" else fmt)
        require(judge.evaluate(result, number) == ("match", number), "typed answer")
        if fmt != "unmodeled":
            require(len(result) == n and digest(result) == mark, "original scalar byte digest")
        _, observed = strategies(r["strategies"])
        metric = key.rsplit(".", 1)[1]
        for label in ("all", metric):
            group = groups[mode, label]
            group.update(observed)
            group["positions"] += 1
            group["zero"] += int(number == 0)
            group["missing_predicate"] += int(key.startswith("missing."))
            group["exact_bytes"] += int(fmt != "unmodeled")
            group["with_trace"] += int(bool(observed))
            group["out_sum"] += integer(r["bgp_out_sum"])
            group["invalid_lines"] += integer(r["invalid_lines"])
    comparisons = []
    for a, b in zip(events[:159], events[159:], strict=True):
        comparisons.append((a["key"], a["scope"], a["expected"], a["lexical"], b["lexical"],
                            int(a["body_sha256"] == b["body_sha256"]),
                            int(a["strategies"] == b["strategies"])))
    fields = ["positions", "zero", "missing_predicate", "exact_bytes", "with_trace", "out_sum",
              "invalid_lines", *STRATEGIES]
    return {
        "agreement.tsv": table("key scope expected ids_lexical http_lexical same_bytes same_counts".split(),
                               comparisons),
        "mechanisms.tsv": table(["mode", "group", *fields],
                                ((mode, key, *(g[k] for k in fields))
                                 for (mode, key), g in sorted(groups.items()))),
    }

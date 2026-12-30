"""Check canonical receipts without reading an engine, graph or Coarse file."""
import csv
import hashlib
import io
import json
import sys
from collections import Counter
from pathlib import Path

CENSUS = "52cf29fabaceb4ab5ab8af5aa69041796a2d10f90f96cbc09a497e96814e11ef"
TRUTH = b"predicate\tn\tg\tanswer\n"
AUDIT = b"predicate\tsubjects\tsingle_in\tsingle_out\tmax_in\tmax_out\tsum_in_sq\tsum_out_sq\tstripes\n"
STRIPE = 24 << 20


def check(test, reason):
    if not test:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def parse(raw, head):
    width = len(head.split(b"\t"))
    check(raw.startswith(head) and raw.endswith(b"\n"), "wrong header or line termination")
    for line in raw[len(head):].splitlines(keepends=True):
        words = line[:-1].split(b"\t")
        check(len(words) == width and line.endswith(b"\n"), "columns")
        check(all(0 < len(w) <= 39 and w.isdigit() and (w[:1] != b"0" or w == b"0")
                  for w in words), "noncanonical decimal")
        yield tuple(map(int, words))


def squares(n, k, ones, maximum, second, opposite):
    check(1 <= k <= n and 1 <= maximum <= opposite and 0 <= ones <= k, "degree ranges")
    check((second-n) % 2 == 0, "square parity")
    if ones == k:
        check(n == k == second and maximum == 1, "singleton support")
        return
    check(maximum >= 2, "nontrivial degree")
    # Remove all degree-one endpoints and one witnessed maximum.
    count, subtotal = k-ones-1, n-ones-maximum
    residual = second-ones-maximum**2
    check(2*count <= subtotal <= maximum*count, "constrained degree mass")
    if not count or maximum == 2:
        check(residual == 4*count, "fixed square sum")
        return
    floor, rem = divmod(subtotal, count)
    least = count*floor**2 + rem*(2*floor+1)
    full, extra = divmod(subtotal - 2*count, maximum-2)
    most = full*maximum**2 + 4*(count-full) + extra*(4+extra)
    check(least <= residual <= most, "convex square bounds")


def inspect(truth, audit, expected):
    facts = Counter()
    previous = -1
    for answer, detail, record in zip(parse(truth, TRUTH), parse(audit, AUDIT),
                                      expected, strict=True):
        p, n, g, c = answer
        pid, s, i, o, imax, omax, ii, oo, stripes = detail
        check((p, n, g) == record and previous < p == pid, "predicate identity")
        previous = p
        check(stripes == 1+(g-1)//STRIPE, "stripe count")
        squares(n, g, i, imax, ii, s)
        squares(n, s, o, omax, oo, g)
        # Zero at either singleton. At least n-i-o edges are non-singleton at both ends.
        excess = c-ii-oo+n
        check(max(0, n-i-o) <= excess <= min((imax-1)*(oo-n), (omax-1)*(ii-n)),
              "double non-singleton correction")
        check(n <= c <= n*n and (c == n*n) == (g*s == n), "RDF rectangle")
        facts.update(predicates=1, triples=n, bindings=c, subjects=s, objects=g,
                     single_in=i, single_out=o, in_sq=ii, out_sq=oo, excess=excess,
                     rectangular=int(c == n*n), multi_stripe=int(stripes > 1),
                     stripe_rows=n*stripes, full_stripes=stripes,
                     zero_excess=int(not excess), zero_excess_rows=n if not excess else 0)
    return dict(facts, truth_sha256=sha(truth), audit_sha256=sha(audit))


def complete(truth, audit, roster):
    ledger = roster.read_bytes()
    check(sha(ledger) == CENSUS, "wrong census file")
    expected = [(int(r["p"]), int(r["n"]), int(r["g"])) for r in
                csv.DictReader(io.StringIO(ledger.decode("ascii")), delimiter="\t")]
    facts = inspect(truth.read_bytes(), audit.read_bytes(), expected)
    check(facts["predicates"] == 8604 and facts["triples"] == 1253567798, "scope")
    return dict(facts, census_sha256=sha(ledger))


def selftest():
    # This is purely offline. No native binary is started.
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import fixtures
    _, truth, audit_fn, _ = fixtures.vectors()
    audit = audit_fn(STRIPE)
    expected = [row[:3] for row in parse(truth, TRUTH)]
    facts = inspect(truth, audit, expected)
    attempts = [
        (truth+truth[-12:], audit),
        (truth[:-1], audit),
        (truth, audit[:-1]),
        (truth.replace(b"\n1\t", b"\n01\t", 1), audit),
        (truth, audit.replace(b"\t1\n", b"\t2\n", 1)),
        (truth.replace(b"\t1\n", b"\t0\n", 1), audit),
        (truth, audit.replace(b"\n1\t1\t1", b"\n1\t1\t0", 1)),
        (truth.replace(b"\t1\n", b"\t2\n", 1), audit),
        (truth, audit.replace(b"\t1\t1\n", b"\t3\t1\n", 1)),
    ]
    for first, second in attempts:
        try:
            inspect(first, second, expected)
        except ValueError:
            continue
        raise ValueError("accepted malformed receipt")
    return dict(facts, rejected=len(attempts))


if __name__ == "__main__":
    if sys.argv[1:] == ["offline"]:
        result = selftest()
    elif len(sys.argv) == 4:
        result = complete(*(Path(p) for p in sys.argv[1:]))
    else:
        raise ValueError("usage: verify.py offline | ANSWERS.tsv AUDIT.tsv CENSUS/frames.tsv")
    print(json.dumps(result, sort_keys=True))

"""Independent construction for the five capacity diagnostics. No transitive closure."""

from hashlib import sha256
from io import BytesIO

from predict import predict
from sparse import MAX_SLOTS, SLOT, capacity, fixed, hierarchy, sufficient
from truth import iri, need, wire

FULL = (65536, 179616, 40960, 64)
MINI = (16, 39, 8, 4)
ARMS = {
    "cap65535": ("core", "bridge", "stop"),
    "cap65536": ("core", "bridge", "join"),
    "wide64": ("core", "wide", "short"),
    "wide40960": ("core", "wide", "long"),
    "star64": ("out", "back"),
}


def term(i):
    return iri("x%06d" % i)


def expected(shape=FULL):
    a, n, d, b = shape
    need(2 <= b < d < a < n < 10**6 and a % b == d % b == 0, "stripe shape")
    cases, results, witnesses = {}, {}, {}
    depths = [a - 1, a, b, d, 2]
    sizes = [a, a, n, n, b]
    for key, depth, count in zip(ARMS, depths, sizes, strict=True):
        labels = ARMS[key]
        expr = "(" + "|".join(iri(x) for x in labels) + ")+"
        star = key == "star64"
        hits = [term(i) for i in range(b)] if star else [term(a-1)]
        results[key] = hits
        cases[key] = dict(query="SELECT ?x WHERE { ?x " + expr + " ?x . } ORDER BY ?x",
                          expected=hits, order=True, policy="on" if star else "pressure",
                          group=None, depth=depth, stats=dict(arms=len(labels), candidates=count, rows=len(hits)))
        # The selected ranks are consecutive in the external term dictionary.
        blocks = (count+128)//129
        directory = 40 << (blocks-1).bit_length()
        ids = dict(id_bytes=directory, id_peak_bytes=directory + (directory//2 if blocks>1 else 0))
        active = b if star else depth
        peaks = dict(active_peak=active, depth_peak=depth, bucket_peak=b if star else 0, stack_full=0)
        sufficient_slots = sufficient(count, depth, len(hits))
        need(sufficient_slots == active, "tight sufficient bound")
        witnesses[key] = dict(depth=depth, candidate_count=count, peaks=peaks, column=ids,
                              structure="star" if star else "chains")
    # The star has only these two active predicates. Candidate ranks are consecutive.
    star = predict(range(1<<60, (1<<60)+b),
                   [[(0,i) for i in range(1,b)], [(i,0) for i in range(1,b)]], set(range(b)))
    need(star["counters"]["K"]["edge_seeks"] == 5*b-6, "star seek identity")
    witnesses["star64"]["counters"] = star["counters"]
    return cases, results, witnesses


def arcs(shape):
    """Emit sorted rows stripe by stripe. Every vertex in a stripe has a predecessor and successor."""
    a, n, d, b = shape
    sink, other = iri("zsink"), iri("zextra")
    source = iri("ysource")
    incoming = []
    for role, lo, hi in (("core", 0, a-1), ("wide", a, n)):
        for first in range(lo, hi, b):
            incoming.append((source, iri(role), term(first)))
            stop = min(first + b, hi)
            for i in range(first, stop):
                outgoing = [(role, term(i+1) if i+1 < stop else sink)]
                if role == "core" and i+1 == stop:
                    if stop == a-1:
                        outgoing.extend([("join", term(a-1)), ("stop", other)])
                    else:
                        outgoing.append(("bridge", term(stop)))
                        if stop < d:
                            outgoing.extend([("long", term(stop)), ("short", other)])
                if i == 0:
                    outgoing.extend(("out", term(j)) for j in range(1, b))
                elif i < b:
                    outgoing.append(("back", term(0)))
                for name, obj in sorted(outgoing):
                    yield term(i), iri(name), obj
        if role == "core":
            yield term(a-1), iri(role), term(a-1)
    yield from incoming


def authenticate(profile, raw=None, supplied=None, shape=FULL):
    """Bind the registered graph byte for byte without trusting the producer's shape certificate."""
    cases, answers, witnesses = expected(shape)
    if supplied is not None:
        need(wire(cases) == wire(supplied), "challenge requests")
    need(sha256(wire(cases)).hexdigest() == profile["cases_sha256"] and
         len(cases) == profile["cases"], "challenge panel")
    digest, count = sha256(), 0
    stream = BytesIO(raw) if raw is not None else None
    for s, label, o in arcs(shape):
        line = f"{s} {label} {o} .\n".encode("ascii")
        if stream is not None:
            need(stream.readline(len(line)+1) == line, "challenge arc mismatch")
        digest.update(line)
        count += 1
    need(stream is None or not stream.read(1), "extra challenge triple")
    need(count == profile["triples"], "challenge triple count")
    observed = digest.hexdigest()
    need(profile["graph_sha256"] in ("registration", observed), "challenge graph")
    profile["graph_sha256"] = observed
    return cases, answers, set(cases), witnesses


def budget():
    _, _, witnesses = expected()
    rows = []
    for key, w in witnesses.items():
        n = w["candidate_count"]
        ids = w["column"]["id_bytes"]
        required = w["peaks"]["active_peak"]
        peak = ids + fixed(n) + SLOT*required
        # Direct membership retains 4 bytes per candidate, a single hierarchy,
        # and separate u32 active ranks and 12-byte DFS frames.
        direct_min = 4*n + hierarchy(n) + 4*required + 12*w["depth"]
        direct_ids = {"I": 8*n, "T": ids, "V": ids}
        floor = {arm: direct_min + size for arm, size in direct_ids.items()}
        ceiling = capacity(n, ids, 1 << 20)
        ideal = w["peaks"]
        capped = (ideal if required <= ceiling else
                  dict(active_peak=ceiling, depth_peak=ceiling, bucket_peak=0, stack_full=1))
        rows.append(dict(case=key, n=n, ids=ids, stack_needed=required, depth_needed=ideal["depth_peak"],
                         fixed=fixed(n), slot_limit=MAX_SLOTS, max_slots_before_external=ceiling,
                         stack_representable=required <= MAX_SLOTS,
                         search_slack_before_external=(1 << 20)-peak if required <= MAX_SLOTS else None,
                         direct_floor=floor, at_max_slots=capped))
    return rows

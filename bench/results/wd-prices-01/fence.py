"""Post hoc checks on a fixed twelve-block Williams square. No engine calls."""
from collections import Counter
from decimal import Decimal, localcontext
from fractions import Fraction
from itertools import combinations, product
from math import prod

ARMS = ("calibrated0-meeting", "calibrated-meeting")
MODES = ("ids", "http")
CACHES = ("cold", "repeat")
BLOCKS = tuple(range(12))
WINDOWS = ("last_session", "prior_pair", "same_api", "history")
MASKS = ("neither", "unit", "calibrated", "both")


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def timeout(session):
    return any(x["status"] in ("timeout", "client_timeout") for x in session["samples"])


def context(panel, x):
    """A position counts sessions. A policy/API pair has a cold and a repeat session."""
    i = x["position"]
    j = i - i % 2
    b = x["block"]
    previous = panel[48*b:48*b + i]
    pairs = (previous[j-2:j], previous[j-4:j-2] if j >= 4 else [])
    prior, same = pairs
    require(j >= 2 and len(prior) == 2 and prior[0]["mode"] != x["mode"], "primary predecessor")
    require(not same or same[0]["mode"] == x["mode"], "API history")

    def signature(seq):
        hits = sorted({y["mode"] for y in seq if y["policy"] == "stock" and timeout(y)})
        return "+".join(hits) or "none"

    def key(seq):
        return seq[0]["policy"] + "-" + seq[0]["mode"] if seq else "boundary"

    return dict(block=b, lead=panel[48*b]["mode"], position=i, slot=x["slot"],
                predecessor=key(prior), same_predecessor=key(same),
                last_session=signature(previous[-1:]), prior_pair=signature(prior),
                same_api=signature(same), history=signature(previous))


def contexts(panel, mode, cache):
    lookup = {(x["block"], x["policy"]): x for x in panel if x["mode"] == mode and x["cache"] == cache}
    groups = [[lookup[b, p] for p in ARMS] for b in BLOCKS]
    return groups, [[context(panel, x) for x in pair] for pair in groups]


def imbalance(meta, blocks, *features):
    """Number of unmatched exposures after exact marginal cancellation."""
    def counts(side):
        return Counter(tuple(meta[b][side][k] for k in features) for b in blocks)
    return sum((counts(0) - counts(1)).values())


def design(meta):
    """Check every nonempty subset independently of its clocks or observed outcomes."""
    both = []
    positions = predecessors = joint = 0
    for n in range(1, 13):
        for ids in combinations(BLOCKS, n):
            position = not imbalance(meta, ids, "position")
            prior = not imbalance(meta, ids, "predecessor")
            positions += position
            predecessors += prior
            if position and prior:
                both.append(ids)
                joint += not imbalance(meta, ids, "position", "predecessor")
    return positions, predecessors, both, joint


def root(x, n):
    with localcontext() as ctx:
        ctx.prec = 80
        return format((Decimal(x.numerator) / Decimal(x.denominator)) ** (Decimal(1) / n), ".9f")


def score(meta, pairs, blocks, cases):
    """All sign decisions use exact products. Zero operands leave the mean unavailable."""
    sides = [[sum(values[q] for q in cases) for values in pairs[b]] for b in blocks]
    k = imbalance(meta, blocks, "predecessor")
    stats = dict(blocks=",".join(map(str, blocks)) or "-", n=len(blocks), queries=len(cases),
                 position_k=imbalance(meta, blocks, "position"), prior_k=k,
                 joint_k=imbalance(meta, blocks, "position", "predecessor"),
                 history_k=imbalance(meta, blocks, "history"),
                 wins=sum(a > b for a, b in sides) if cases else None,
                 losses=sum(a < b for a, b in sides) if cases else None,
                 geomean=None, sign=None, prior_break_even=None)
    if sides and all(a and b for a, b in sides):
        r = prod(Fraction(a, b) for a, b in sides)
        stats.update(geomean=root(r, len(blocks)), sign="+" if r > 1 else "-" if r < 1 else "=",
                     prior_break_even=root(max(r, 1/r), k) if k else None)
    return stats, sides


def strata(meta):
    yield "all", "all", BLOCKS
    for b in BLOCKS:
        yield "omit_block", str(b), tuple(i for i in BLOCKS if i != b)
    for mode in MODES:
        lead = tuple(i for i in BLOCKS if meta[i][0]["lead"] == mode)
        yield "leading_api", mode, lead
        for policy in ("unit", "calibrated"):
            indices = tuple(i for i in BLOCKS if (meta[i][0]["position"] < meta[i][1]["position"]) ==
                            (policy == "unit"))
            if mode == MODES[0]:
                yield "first_policy", policy, indices
            yield "lead_and_first", mode + "." + policy, tuple(i for i in lead if i in indices)
    for window in WINDOWS:
        masks = [MASKS[(a[window] != "none") + 2 * (b[window] != "none")] for a, b in meta]
        for mask in MASKS:
            yield window, mask, tuple(i for i, value in enumerate(masks) if value == mask)


def diagnose(panel, registered):
    """The common query support must stay frozen through all deletions."""
    effects, checks, provenance = [], [], []
    for mode, cache in product(MODES, CACHES):
        tag = mode + "." + cache
        groups, meta = contexts(panel, mode, cache)
        if cache == "cold":
            p, k, both, joint = design(meta)
            leaders = tuple(i for i in BLOCKS if meta[i][0]["lead"] == mode)
            require((p, k, both, joint) == (15, 3, [leaders], 0), "balance enumeration")
        raw = [x for x in panel if x["mode"] == mode and x["cache"] == cache]
        common = [row["case"] for i, row in enumerate(raw[0]["samples"])
                  if all(session["samples"][i]["reference"] == "match" for session in raw)]
        ref = registered["strata"][tag]
        require(common == ref["common_cases"], "primary support")
        expected = ref["contrasts"][registered["primary"]]["common"]
        pairs = [[{r["case"]: r[mode + "_ns"] for r in s["samples"] if r["case"] in common}
                  for s in group] for group in groups]
        for b in BLOCKS:
            for name, ctx in zip(ARMS, meta[b], strict=True):
                provenance.append(dict(cell=tag, arm=name, **ctx))
        slices = list(strata(meta)) + [("omit_query", q, BLOCKS) for q in common]
        for axis, value, blocks in slices:
            remaining = [q for q in common if axis != "omit_query" or q != value]
            e, totals = score(meta, pairs, blocks, remaining)
            if axis == "all":
                require((expected is None) == (not common), "missing decision")
                if expected is not None:
                    require(totals == [list(x) for x in expected["sums_ns"]] and
                            e["geomean"] == expected.get("geometric_mean") and
                            (e["wins"], e["losses"]) == (expected["wins"], expected["losses"]),
                            "registered primary")
            if axis == "omit_block" and expected and "leave_out_geomeans" in expected:
                require(e["geomean"] == expected["leave_out_geomeans"]["values"][int(value)],
                        "registered row deletion")
            effects.append(dict(cell=tag, axis=axis, value=value, **e))
        checks.append(dict(cell=tag, common=",".join(common) or "-", matches=ref["arms"][ARMS[0]]["verified"],
                           calibrated_matches=ref["arms"][ARMS[1]]["verified"]))
    return effects, checks, provenance


def main():
    """Replay next to the frozen study helpers. Write aggregate, post hoc rows only."""
    from argparse import ArgumentParser
    from pathlib import Path
    import sys
    home = Path(__file__).resolve().parent
    cli = ArgumentParser(description=__doc__)
    cli.add_argument("--sessions", type=Path, default=home / "sessions.jsonl")
    cli.add_argument("--helpers", type=Path, default=home)
    cli.add_argument("--positions", action="store_true",
                     help="list each primary arm with its physical and same-API predecessors")
    opt = cli.parse_args()
    sys.path.insert(0, str(opt.helpers))
    import bid_schema as s
    import bid_report
    raw = opt.sessions.read_bytes()
    require(s.digest(raw) == "aaf89f22fdda49dc29d61a20d62c5846bb0545c0036201f24d6618224bd7e3f5",
            "session digest")
    panel = [s.decode(line) for line in raw.splitlines()]
    result = bid_report.summarize(panel)
    require(s.digest(s.encoded(result)) == "ba0461cfee6badacbee7cf729d16f5fed57417ff2ee6a42d8228c532daf1a5d6",
            "report digest")
    effects, _, exposure = diagnose(panel, result)
    rows = exposure if opt.positions else effects
    print("\t".join(rows[0]))
    for row in rows:
        print("\t".join("NA" if x is None else str(x) for x in row.values()))


if __name__ == "__main__":
    main()

"""Predictions for the diagnostic two-pass OPTIONAL projector."""
from facts import require


def predict(f, case, mode, bins=None):
    require(mode in ("share", "direct", "gap", "alias"), "unrecognized projector arm")
    shared = mode in ("share", "alias")
    gap = mode in ("share", "gap")
    R = f["truth"][case]["roots"]
    fixed = case == "373"
    # Each listed item is a distinct optional physical probe after aliasing.
    if case == "373":
        roles, other = 4, [106, 1449, 646]
    elif case == "186":
        roles = 4
        other = [1549] if shared else [17, 1549, 1549]
    elif case == "185":
        roles = 4
        other = [3761, 3793] if shared else [17, 3761, 3793]
    else:
        require(case == "187", "case")
        roles, other = 3, [3761, 3793]
    fields = dict(roles=roles, sources=1+len(other), roots=2*R, qualified=2*R,
                  rows=f["truth"][case]["rows"])
    if not gap:
        fields.update(seeks=2*(R+1), counts=1+2*R*(len(other)+int(not fixed)), gaps=0)

    # The fixed Q5 guard produces no answer digit. Failed simultaneous
    # arms supply no leaves, including the postings of present siblings.
    total = f["sums"]
    if fixed:
        hits = {p: sum(n for j, n in f["masks"].items() if j & bit)
                for bit, p in zip((1, 2, 4), other, strict=True)}
        fields.update(visits=3*f["masks"][7], leaves=sum(total[p] for p in other))
    else:
        if case != "185" or shared or bins:
            repeated = bins["a_at_3761"] if case == "185" and not shared else total[17]
            fields["leaves"] = total[17] + sum(repeated if p == 17 else total[p] for p in other)
        if not bins:
            return fields, None
        hits = {p: bins[f"roots_with_{p}"] for p in (1549, 3761, 3793)}
        hits[17] = R
        # The second P17 is present on every 185 root but materializes
        # only on a hit of its grouped P3761 sibling.
        fields["visits"] = R + sum(hits[3761] if case == "185" and p == 17 else hits[p]
                                   for p in other)
    if not gap:
        return fields, None

    # In a pass each non-driver source either seeks or reuses a successor
    # at every root. A successful seek returns a strictly new subject.
    fields["counts"] = 1 + 2 * (R * int(not fixed) + sum(hits[p] for p in other))
    lo = hi = R + 1
    for p in other:
        lo += max(1, hits[p])
        selected = total[p] + hits[p] - f["masks"][7] if fixed else total[p]
        hi += min(R, hits[p] + f["edges"][p] - selected + 1)
    return fields, [2*lo, 2*hi]


def check_trace(trace, f, case, mode, bins=None):
    expected, interval = predict(f, case, mode, bins)
    require(trace["status"] == "ok" and trace["mode"] == mode, "no matching activation")
    for name, value in expected.items():
        require(type(trace[name]) is int and trace[name] == value, f"trace {name} for {case}")
    # Nonempty projected postings and one driver contribution per
    # mandatory root. Even without the degree census, require feasible
    # accounting for unshared repeated arms.
    r = expected["roots"] // 2
    visits, leaves = trace["visits"], trace["leaves"]
    require((0 if case == "373" else r) <= visits <= leaves and
            visits <= r * expected["sources"], "leaf count")
    if "leaves" not in expected:
        t = f["sums"]
        base = t[17] + t[3761] + t[3793]
        require(base < leaves <= base + f["truth"]["187"]["rows"] -
                f["truth"]["187"]["x3_null"], "grouped P17 visit")
    if mode in ("gap", "share"):
        require(1+2*visits <= trace["counts"] <= 1+2*r*expected["sources"]
                and trace["counts"] % 2 == 1, "degree count")
        require(trace["seeks"] >= 2*(r+expected["sources"]), "initial seeks")
        if case in ("186", "187") or (case == "185" and mode == "share"):
            require(trace["counts"] == 1 + 2*visits, "no suppressed physical posting")
        if case == "185" and mode == "gap":
            require(trace["counts"] > 1 + 2*visits, "grouped hit suppression")
        s, g = trace["seeks"], trace["gaps"]
        require(all(type(x) is int and x >= 0 and x % 2 == 0 for x in (s, g)),
                "seek/gap parity")
        require(s + g == expected["sources"] * expected["roots"] + 2, "seek/gap total")
        if interval:
            require(interval[0] <= s <= interval[1], "impossible seek count")


def paired(invariants, f):
    """Cross-mode identities derive the effect of an unshared grouped alias."""
    for left, right in (("direct", "gap"), ("alias", "share")):
        a, b = (invariants.get(("185", m)) for m in (left, right))
        if a and b:
            require((a["leaves"], a["visits"]) == (b["leaves"], b["visits"]),
                    "gap changed leaf visits")
    R = f["roots"][17]
    for left, right in (("direct", "alias"), ("gap", "share")):
        a, b = (invariants.get(("185", m)) for m in (left, right))
        if a and b:
            h = a["visits"] - b["visits"]
            u = a["leaves"] - b["leaves"]
            require(0 < h <= f["sums"][3761] and h <= u <= h + f["sums"][17] - R,
                    "grouped repeated role")
            require(a["counts"] == b["counts"] + 2*R and a["gaps"] == b["gaps"]
                    and a["seeks"] == b["seeks"] + 2*R*int(left == "gap"),
                    "aliased P17 lookup")
            require(0 < b["visits"] - R - h <= f["sums"][3793], "P3793 hit count")
    active = [invariants.get((k, "share")) for k in ("185", "187")]
    if all(active):
        require(active[0] == (active[1] | {"roles": 4}), "different shared P17 work")

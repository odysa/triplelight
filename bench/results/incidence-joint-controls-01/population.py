"""Recompute disjoint scopes and overlapping counts from the two sanitized ledgers."""
from collections import Counter, defaultdict

from census import FILES, REVISION, STATUSES, TIERS
from shapes import MOTIFS
from records import canonical, digest, integer, pin, require, scan, table

CASE = "case original_sha256 original_answers eligible_count_scope atoms middle i j predicate_sha256 count_sha256".split()
CENTERS = "case middle predicate_sha256".split()
TOTAL = dict(full_joint=0, full_edge=64, full_star=2, reduced_joint_only=1, unsupported=1728, other_plain=863)


def roster():
    for suite, (size, _) in FILES.items():
        for i in range(1, size+1):
            yield suite, f"{suite}/{i}"


def counts(row):
    return Counter({k: integer(row[k]) for k in MOTIFS})


def scan_center(row, case, k, n):
    require(row["case"] == case and integer(row["middle"]) == k, "center order")
    h = counts(row)
    a, b = (h[x] for x in MOTIFS[:2])
    require(max(a, b) <= n-1 and sum(h[x] for x in MOTIFS[2:]) <= (n-1)*(n-2)
            and h["fresh_same"] + h["fresh_same_shared_leaf"] <= a*b, "window bounds")
    return pin(row["predicate_sha256"]), h


def candidate(row, centers, totals):
    kind = row["eligible_count_scope"]
    if not kind.startswith("count_"):
        require(all(row[k] == "-" for k in CASE[5:]), "unauthorized projection")
        if kind == "blocked_mixed":
            require(len({p for p, _ in centers}) > 1, "single-predicate exclusion")
        if totals["fresh_same"] or totals["fresh_same_shared_leaf"]:
            return "reduced_joint_only"
        return "other_plain" if centers else "unsupported"
    n = len(centers)
    k, i, j = (integer(row[key], 64) for key in ("middle", "i", "j"))
    require(1 <= k <= n and i+j == n-1 and pin(row["count_sha256"])
            and {p for p, _ in centers} == {pin(row["predicate_sha256"])}, "count shape")
    center = centers[k-1][1]
    require(center["left_only_pair"] == i and center["right_only_pair"] == j
            and center["fresh_same"] == i*j and totals["fresh_same"] == i*j
            and totals["left_only_pair"] == i*(i+1) and totals["right_only_pair"] == j*(j+1)
            and not any(totals[m] for m in MOTIFS[3:]), "full star or joint")
    scope = "joint" if i*j else "star" if i+j else "edge"
    require(kind == "count_"+scope and (scope == "joint" or k == 1), "whole-body scope")
    return "full_"+scope


def census_tables(data):
    centers = iter(scan(data["centers.tsv"], [*CENTERS, *MOTIFS]))
    statuses, tiers, motifs = (defaultdict(Counter) for _ in range(3))
    seen_at, derivatives = {}, defaultdict(Counter)
    projections, frontier = [], []
    ledger = scan(data["cases.tsv"], [*CASE, *MOTIFS])
    for row, (suite, key) in zip(ledger, roster(), strict=True):
        kind = row["eligible_count_scope"]
        require(kind in STATUSES and row["case"] == key and row["original_answers"] == "0"
                and pin(row["original_sha256"]), "original identity")
        n = 0 if row["atoms"] == "-" else integer(row["atoms"], 64)
        require((not n) == kind.startswith("unsupported_")
                and (n > 0 or row["atoms"] == "-"), "grammar coverage")
        details, total, used = [], Counter(), set()
        for k in range(1, n+1):
            p, values = scan_center(next(centers, None) or {}, key, k, n)
            details.append((p, values))
            total.update(values)
            if any(values[m] for m in MOTIFS[2:]):
                seen_at.setdefault(p, (key, k))
                derivatives[p].update(values)
                used.add(p)
        for p in used:
            derivatives[p]["cases"] += 1
        require(total == counts(row), "case window totals")
        tier = candidate(row, details, total)
        if kind.startswith("count_"):
            projections.append((key, row["original_sha256"], kind, row["i"], row["j"], row["count_sha256"]))
        if kind.startswith("count_") or tier == "reduced_joint_only":
            frontier.append((key, tier, n, row["i"], row["j"], total["fresh_same"],
                             total["fresh_same_shared_leaf"]))
        for group in (suite, "all"):
            statuses[group][kind] += 1
            tiers[group][tier] += 1
            for m in MOTIFS:
                motifs[group][m] += int(total[m] > 0)
    require(next(centers, None) is None, "unassigned center")
    require(table("case original_sha256 scope i j count_sha256".split(), projections)
            == data["count_candidates.tsv"], "count candidate commitment")
    columns = ["predicate_sha256", "first_case", "middle", "cases", "new_q11_sha256", *MOTIFS[2:]]
    for row, p in zip(scan(data["new_workloads.tsv"], columns), sorted(derivatives), strict=True):
        meta, first = derivatives[p], seen_at[p]
        require(row["predicate_sha256"] == p and row["first_case"] == first[0]
                and integer(row["middle"]) == first[1] and pin(row["new_q11_sha256"])
                and all(integer(row[k]) == meta[k] for k in ("cases", *MOTIFS[2:])),
                "standalone derivative scope")
    def full(book, columns):
        return {g: {k: book[g][k] for k in columns} for g in (*FILES, "all")}
    report = dict(queries=2658, original_answers=0, disjoint_statuses=full(statuses, STATUSES),
                  disjoint_scope=full(tiers, TIERS), overlapping_case_totals=full(motifs, MOTIFS),
                  body_count_candidates=len(projections), derived_new_q11_predicates=len(derivatives),
                  revision=REVISION, files=FILES,
                  artifacts={k: digest(v) for k, v in data.items() if k != "summary.json"})
    require(report["disjoint_scope"]["all"] == TOTAL and len(projections) == 66
            and len(frontier) == 67, "scope drift")
    require(canonical(report) == data["summary.json"], "census summary")
    groups = (*FILES, "all")
    return {
        "population.tsv": table(["suite", "queries", "original_answers", *TIERS],
                                ((g, sum(tiers[g].values()), 0, *(tiers[g][m] for m in TIERS))
                                 for g in groups)),
        "overlap.tsv": table(["suite", *MOTIFS], ((g, *(motifs[g][m] for m in MOTIFS)) for g in groups)),
        "frontier.tsv": table("case tier atoms i j fresh_same fresh_same_shared_leaf".split(), frontier),
    }

# Intersecting supports for an exact OPTIONAL count

`TL_OPTIONAL_MASS=intersect` is opt-in on the
[proven private-star domain](optional_mass.md). A component takes
the new route when its mandatory side has one posting and exactly
one resolved OPTIONAL spoke can multiply solutions at a root.
The other OPTIONAL atoms can be unary guards or missing postings.
A missing constant cannot produce an additional witness. The
[existing race](factor_race.md) handles the other OPTIONAL stars,
and islands without OPTIONAL run once. All earlier settings retain
their behavior.

## Execution before and after

```mermaid
flowchart LR
    subgraph Before
        A[Mandatory total] --> B[Direct accumulator and cursor]
        A --> C[Exception accumulator and cursor]
        B --> D[First complete answer]
        C --> D
    end
    subgraph After
        E[Mandatory total] --> F[One accumulator]
        L[Mandatory root cursor] --> G[Alternate ordered seeks]
        R[Optional root cursor] --> G
        G -->|skip a gap| G
        G -->|meeting or final candidate| H[Count degree and apply guards]
        H -->|add excess copies| F
    end
```

Let a(k) be the mandatory degree and M(k) the product of padded
OPTIONAL group degrees for key k. The aggregate has the exact form

```text
sum_k a(k) + sum_k a(k) (M(k) − 1).
```

The first sum is a posting count. Every nonzero correction requires
both a mandatory root and a root in the sole potentially repeating
OPTIONAL posting. Its degree must exceed one. Unary guards in the
same group can eliminate the extra copies. A failed group contributes
one retained left binding per mandatory witness. Reusing the same
leaf term across independent variables does not merge their copies.

Start with the mandatory cursor and alternate seek-at-least calls,
including after a meeting. A cursor that returns a larger key proves
that its skipped interval contains no correction. Hold the new key as
the next target on the opposite stream. Equality with a held key
certifies membership on both streams. Evaluate one correction with
the same checked arithmetic as the forced evaluator, then start
past this key without a held candidate. No key is corrected twice.
Exhausting either stream proves the remaining suffix contributes zero.

A key equal to the largest representable identifier needs care.
After a meeting there is no suffix. If the optional cursor instead
reaches this key without a meeting, it can apply the ordinary
single-key exception rule immediately. It reads the optional degree
first and checks the mandatory degree only if the first exceeds one.
A failed count or seek aborts the result. Both cursors are released
on cancellation. The route shares the same charged descriptor array
and keeps two backend cursors with constant-size control state.
Backend caches remain separate.

## A tight comparison in logical probes

Count one unit per seek or count at the snapshot or cursor boundary
on a fixed immutable graph, including terminal seeks and cache hits.
Cursor creation, term lookup and internal work within each call are
outside this model. Compare successful complete direct and exception
evaluations, denoted D and E, using the same spoke order. The claim
concerns these two comparators. It gives no bound on bytes or time.

An empty mandatory posting is answered by the common setup. For
positive mandatory mass, let d and e count distinct mandatory and
optional roots. Let t and s indicate their respective terminal seeks
in the forced schedules. A posting ending in the maximum key needs
no terminal seek. Let b be one for a binary mandatory posting and
zero for a unary posting. Let g count other resolved unary OPTIONAL
spokes, Z count optional roots of degree above one and z count those
also present on the mandatory side. Then

```text
D = 1 + (2 + b + g)d + t
E = 1 + 2e + s + Z + gz.
```

Each direct root pays for a seek, an optional degree, g unary
lookups and a mandatory degree if binary. Each forced exception root
pays a seek and a degree. A repeated root also pays for a mandatory
count and, on a hit, the g guards. The implementation evaluates the
same unary guards even when a conjunction has already failed.

Write W for the intersection cost and S for its seeks. Each
successful seek on a side advances to a distinct root. Strict
alternation starts on the mandatory side. Thus S ≤ 2(d + t).
On the optional side a terminal seek gives S ≤ 2(e + 1).
If s is zero, finding that stream's last key ends the search on
the optional turn. If the last key has not been found, there have
been at most e − 1 optional seeks. Either way S ≤ 2(e + s).

Optional degrees checked at meetings and on a final candidate
number at most e and also at most d, since each has its own
preceding successful mandatory seek. Every further membership and
guard call is a subset of the Z + gz calls of the forced exception
route. This gives

```text
W ≤ 1 + 2(e + s) + e + Z + gz ≤ 3E/2.
```

For comparison with direct, each checked candidate incurs at most
b + g additional calls, except possibly one unary membership check
at the last unmatched optional key. Denote that extra call by δ.
If δ is one, the run ends on a successful optional seek. It uses
at most 2d seeks. If t is zero in this case, the mandatory cursor
has yet to visit its maximum key, so at most 2(d − 1) seeks occurred.
Thus S + δ ≤ 2(d + t), including the ordinary case δ = 0. It follows
that

```text
W ≤ 1 + 2(d + t) + (1 + b + g)d ≤ 3D/2
W ≤ 3 min(D,E)/2.
```

The last inequalities use t and s at most one. They add across
independent components when all use this rule or a common route.
Mixed queries retain the race bound component by component for the
remaining stars. All schedules stop after the same first zero.

Four unary mandatory roots and three unit-degree OPTIONAL roots on
the first three keys attain equality with D = 10, E = 8 and W = 12.
The final-key rule is necessary for this implementation. Take two
mandatory roots, one low and one maximum, and a unit-degree optional
root only at the maximum. Ordinary alternation spends five probes
against E = 3. Checking the final degree immediately uses four.

The ordered intersection technique itself is familiar. The narrower
claim is the comparison for this particular correction computation,
including terminal costs and physical call accounting.

## Verification and scope

The [degree-vector checker](factor_intersection.py) enumerates
62,856 assignments on four ordered key positions. Mandatory unary
degrees range from zero to one, binary degrees from zero to two and
optional degrees from zero to two. Cross these with zero, one, two
or fourteen satisfied guards and both choices of maximum key.
All counts and inequalities passed. Work was lower than both forced
routes on 12,841 assignments, equal to the cheaper on 10,896 and
higher on 39,119. The upper bound was tight on 4,012. Omitting the
last-key rule produced 860 violations, all retained in the
[aggregate record](../../results/optional-intersection/reference.json).

The executor tests separately build 15,714 four-key graphs with
variable guard widths, failed guards, forward and inverse postings
and high keys. They compare explicit witness counts with each route,
and verify the operator ledger at the backend boundary. The tests
also interrupt every seek, inject storage failure at each call of a
nonempty example and check both live and later-annulled overflow.

The pinned source and earlier receipts identify 115 COUNT mirrors
with this static shape among 459 eligible rewrites. These comprise
74 unary anchors, nine other OPTIONAL stars and 32 optional products.
Earlier SELECT lengths are known for 77. The other 38 had resource
failures. Only eight occur in the earlier selected twenty. This
census establishes syntax only. Empty inputs, unresolved constants
and component order can affect activation.

The archived Jena runs on the derived graph returned complete bags
for 22 of the 115. All 22 lengths matched, covering 13,844 rows.
Jena also confirms four of the earlier screen's twenty lengths
covering 114,376 rows. Only one of the eight overlapping cases
has a complete Jena result and its bag is empty. The receipt keeps
all oversized and blank-node statuses. No public graph was read
for this calculation. Reproduce the static check with a verified
WDBench source folder containing its Queries directory.

```sh
B=bench/vldb/wdbench
P=bench/results/optional-intersection
python3 -B "$B/factor_intersection.py" --pinned "$QUERIES" > "$OUT/reference.json"
cmp "$P/reference.json" "$OUT/reference.json"
```

## Synthetic comparison fixed before capture

Reuse the [race protocol](factor_race.md), both graph sizes, all
12 cases, the same four-order loader and the same application cache.
Rotate direct, exceptions, race and intersect in that order. Use
four repetitions, paired plain and traced workers, initial and
repeat requests, one low-priority worker at a time. Preserve all
1,536 requests. Check both complete stores against the earlier
file digests and all three control probe totals against the earlier
archive. The original panel remains immutable.

Seven cases per size have a single eligible correction component.
Check the 3/2 inequality and compare plain process CPU, worker
elapsed and traced index bytes against the cheaper forced value per
metric. Retain lower medians of four per phase, report ties and
zero denominators separately and include the five fallback controls.
Compare separately with the paired ordinary race. Process counters
are scoped to the measured exchange. No cold-cache claim follows
from a fresh application process.

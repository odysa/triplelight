# What branch witnesses add to the WDBench delivery limit

The [injection audit](../injection/README.md) found 122 targets
whose answer must exceed 100,000 rows. Some already had an
independent length or a diagonal witness. The
[joint ledger](../../../bench/results/wd-output-limits/injection.json)
compares assignment keys across the frozen evidence sources.
It preserves the original answer scores and attempt logs.

## Before and after

```mermaid
flowchart LR
    subgraph Before
        P[Archive and weighted diagonals] --> A[852 independent exclusions]
        A --> B[998 including native snapshot arithmetic]
        C[Injection witnesses] --> D[122 over the row cap]
    end
    subgraph After
        P --> E[Align all 2658 assignments]
        D --> E
        E --> F[20 already independent]
        E --> G[36 previously conditional]
        E --> H[66 previously unresolved]
        F --> I[954 independent exclusions]
        G --> I
        H --> I
        I --> J[1064 including snapshot arithmetic]
    end
```

The 122 include all 17 [weighted diagonal targets](identity.md).
Of these 122, twenty had prior independent evidence, 36 had
a native index proof and 66 were unresolved. Only 102 increase
the independent total and only 66 increase the combined total.
Each proof must fit any exact length for the same target, even
when that length already exceeds the cap. Only the union of the
over-limit assignments matters. No per-query bounds are added.

| Evidence | Exceeds the row cap | Remaining for delivery | Remaining for ordinary comparison |
|---|---:|---:|---:|
| Independent | 954 | 1,704 | 1,675 |
| Including native snapshot arithmetic | 1,064 | 1,594 | 1,565 |

Both comparison columns remove 29 additional blank-node outcomes.
The ceilings leave every other constraint open, including JSON
size, memory and time. A witness that excludes a delivery cannot
identify which limit a given execution reaches first.

For **each** archived meeting run the 752 memory refusals split
into 419 independently over the row cap, 108 additional snapshot
proofs, 217 unresolved, seven with ordinary under-cap lengths and
one with an under-cap blank term. Thus 527 exceed the row cap
with both sources. The same assignments occur in both runs.
The [earlier assessment](archived.md) retains the later successful
controls for small bags. These recovery observations are separate
from the 752 derived scalar attempts in the OPTIONAL replay.

## Reproduction

Use the pinned private query checkout with the archived
[initial witnesses](../../../bench/results/wd-injection-bounds/initial.json).
The replay checks the source hashes and full assignment digests,
recomputes the lower bounds, and checks each of the four original
run archives before combining outcomes. No native query is run.
Two Python hash seeds produced the same joint SHA-256
`b56a00f44af09cc778460e65c235d2bb5fa91696e5869893450da43c5d075fee`.

```sh
python3 -B -m docs.vldb.output_limits.injection_report "$CHECKOUT" "$OUT/injection.json"
cmp "$OUT/injection.json" bench/results/wd-output-limits/injection.json
python3 -B -m unittest docs.vldb.output_limits.test_injection_report
```

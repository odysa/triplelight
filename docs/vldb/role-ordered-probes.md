# Searching unregistered owners in sorted order

This pre-run specification applies only to the weighted role worker
at [3ad7a3c4](https://github.com/odysa/triplelight/tree/3ad7a3c4e2afe9f5f319abc4fc7a40206a80608a/bench/vldb/unified).
It keeps the [rank mask and leader control](role-chronology.md), the
positive literal cut, the choice of payer and its schedule. Two arms
change how to look up that first certificate. Use the frozen
[comparison](https://github.com/odysa/triplelight/blob/9ae3fa1c7f9b3ba4e9888e72f3ddf1b834a81e4d/docs/vldb/role-threshold.md)
and [setup](https://github.com/odysa/triplelight/blob/76c2d88b249706d156a9225622665401fae421bb/docs/vldb/role-lineup.md)
forecasts. Only Dynamic and Finger run here.

```mermaid
flowchart LR
    subgraph Before
      A[Leader] --> B[Hash lookup] --> C[First registration in encounter order]
    end
    subgraph After
      D[All positive arrivals] --> E[Advance the literal cut]
      E --> F[Leader only]
      F --> G[Bracket unseen sorted ranks]
      P[Optional list lower bound] --> G
      G --> H[Resolve boundary, gap or interior]
      H --> I[First registration in sorted order]
      H --> P
      I --> J[Map back for suffix payments]
    end
```

## Invariant and cost

Leave both endpoint bags in encounter order. On each axis insert the
present encounter ordinals by binary lower bound into a sorted byte
permutation, then store its inverse. Both bytes sit alongside the ID
and presence bit in the original 16-byte slot on the measured build.
All IDs, including zero and the maximum, remain available. An absent
class counts toward the 128-slot limit but has no searchable key.
Byte 128 denotes no key or the past-the-end position. With `n` present
entries charge `2n + inversions` byte writes, excluding sentinel
initialization, and count comparisons separately. If either axis is
too wide retain the combined hash path on both. Report the fallback.

Test a minimum against the unseen bits, least then greatest. A hit
sets its bit. Outside or between just two remaining keys a miss is
decided immediately. Otherwise binary search the **original** open
interval between the bounds. A matched interior key may already have
a certificate. It issues nothing then. Count one rejection for each
tested minimum without a new registration. The earlier Leaders
counter records absence from the original demand.

Dynamic recomputes the interval on each arrival. Finger additionally
drops all positions below an ordinal held in the cursor. At the start
of each list that ordinal is zero. After a probe every unseen key at
or below the tested ID is impossible during the rest of this strictly
increasing list. The successor of an exact match, the insertion point
of a miss or the end of the ordered keys gives a safe lower bound,
skipping any additional inactive keys. The empty and two-key cases
follow by the same exclusion. The next probe intersects that suffix
with the still-unseen bits. Reset **only** the ordinal at list end.
The rank bits retain the same two-generation transition in both arms.
This induction depends on monotonicity within each list, with no
ordering assumption across lists. Leader suppression still advances
the literal cut. The inverse maps preserve direct tests, held aliases
and the suffix accounting of distinct owners.

## Locked comparison

Replay all 46 frozen image and packet pairs by row count then name,
star before plus, Dynamic before Finger. Each invocation runs Forward,
Reverse, Paired and Meeting on Marks, Stream, Cells, Coalesced, Group
and Raw. Use the existing default overlap order. The 4,416 attempts
split into 1,248 ordinary and 960 additional slots per arm. Expect
16 wide fallbacks per arm. Retain process failures, memory refusals,
timeouts, unknown answers, wider controls and discrepancies per slot.
Verify mass independently and compare directions, billing, order,
closures and first registrations to Leaders. Distinguish changes in
hash iteration probes from changes in paid work.

For each admitted job match empty, exterior, boundary, two-key gap
and interior probes, boundary comparisons, interior comparisons,
interior equalities, new issues and both setup charges to the frozen
prices. Expect the following sums of ID comparisons, including setup.

| Cohort | Dynamic | Finger | Setup writes per arm |
|---|---:|---:|---:|
| Ordinary | 2,732,456,578 | 732,348,112 | 97,584 |
| Additional admitted | 9,839,088 | 6,281,652 | 54,264 |

Also split by policy and retain increases and ties. Skewed schedules
dominate the ordinary comparison count. Report the sensitivity to
removing them separately. The forecast includes graphs on which moving
an endpoint increases the number of comparisons. These charges omit
mask arithmetic, indirect loads, hashing and allocation. This shared
host experiment supports no elapsed-time ranking.

Use the commands in the earlier registration with `guard=dynamic` or
`guard=finger`, all four policies, and no chronological option. On the
measurement host the SHA-256 digests are as follows.

| Component | SHA-256 |
|---|---|
| Worker | `2ef833bda7a99963194a7ac892e449f5eaa3e3e2948e479adb107d552b25fcf8` |
| Role driver | `f9dc4574f87c77581fb6e92d7ea0b6db2c8f5a9fcf6fe421a8d8070f8e0a33fc` |
| Schedule | `3203e7f7f9694d3581a38f3abe06c4cb765ec15184afc89a9997829a66a0936a` |

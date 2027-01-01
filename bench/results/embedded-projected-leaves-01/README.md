# Full projected answers on two original WDBench chains

## What this tests

The two original SELECT * requests multiple_bgps/151 and /435 have
an outgoing bridge, a fixed guard at its start and a free outgoing
edge at the other end. Their predicate pairs match the two precomputed
chains from the [guarded support study](../embedded-bridge-support-01/).
This is a deliberately selected subset of 2,658. Neither query was
converted to a count, limited or sampled. The embedded API is
query_star_factors. The consumer explicitly reads all three columns and
enumerates every result, including multiplicity.

### Correctness against the original graph

| WDBench ID | Complete rows | Independent reference | Full engine output |
|---|---:|---|---|
| 151 | 15,860,639 | [SHA-256](151.ref.sha) | [SHA-256](151.out.sha) |
| 435 | 2,828,922 | [SHA-256](435.ref.sha) | [SHA-256](435.out.sha) |

The [independent reference](oracle.cpp) reads the original HDT SPO
arrays. It marks subjects matching the guard, saves bridge endpoints
in the shared subject/object dictionary and collects right adjacency
pairs. Only shared IDs can occur at both positions of a join. For
each admitted edge it enumerates the equal-subject range in the sorted
right adjacency. The reference uses no TripleLight query or index code.

The audit ran the four-value option with 1,024 slots. For both readers
write x1, x2 and x3 separated by tabs, then newline. Use raw IRI text,
blank node labels including the prefix and RDF literal syntax including
the datatype. These encodings agree for **this pinned graph and these
columns**. Labels are preserved by this build. The comparator does not
solve general blank-node isomorphism. Sort complete rows under LC_ALL=C
without deduplicating. Both counts and sorted file digests matched.
[Audit counters](audit.tsv) are for verification only, with other local
work running. The audit also recorded an ordered ID digest over all
three little-endian u64 values per row. Timed runs compare that digest
under the same graph identity. Exact row order is a diagnostic for this
operator, not a SPARQL ordering requirement.

Two audit attempts failed before producing a complete answer.
The first [assumed sequential dictionary callbacks](failures/failed-callback-order.err).
The corrected consumer scatters terms to their supplied positions before
serialization. The second [omitted blank nodes](failures/failed-blank.err)
in the third column of 435. All RDF term kinds in these results now reach
the comparator. An earlier build also failed when the digest type did
not implement hexadecimal formatting. Formatting now uses individual
bytes. No partial file entered the reference or the timings.

## Physical operator

~~~text
Prior   left intersection -> bridge rank -> right probe -> borrowed product
                                  |                 ^
                                  +-- memo: empty or one value

Trial   left intersection -> bridge rank -> keyed slot
                                            | complete -> replay ranks
                                            | otherwise -> right probe
                                                           -> capture read ranks
                       borrowed product <- both paths
~~~

The cache belongs to one query, immutable snapshot and fixed right arm.
Only a single free right arm qualifies. Each slot holds an exact endpoint
ID, one or four full term IDs and a reservation size. A hash collision
replaces a slot, never a key comparison. Only a completed empty probe
can cache a miss. For a nonempty list, record ranks as requested and
admit it only on normal completion with every rank present. Lists
longer than four, unrequested ranks, interruption, cancellation and
declines cannot produce a partial cache hit. A hit repeats the complete
ordered list for **each** incoming edge. No borrowed callback escapes.
Replay reserves the recorded reader workspace to keep page growth from
consuming the next probe's budget. Failure to reserve falls back to
reading the actual list. The table targets at most one eighth of the
available query budget and charges allocated capacity. The option
TL_LINK_LEAVES=4 is experimental. It requires TL_LINK_MEMO to be set.

See the [experiment plan](plan.md) and [reproduction guide](replay.md).

## Three rotated passes

[18 complete requests](complete.tsv) with a 120 s deadline. Each
mode ran each query three times and occupied each position once per
query. Both tables use a shared build. Latencies are medians in
seconds. The throughput denominator sums all six request durations
per mode, excluding startup. Peak query bytes are reported separately
from the process high-water mark.

| Slots and maximum cached width | 151 s | 435 s | Total s | q/s | Query peak B | Process peak B |
|---|---:|---:|---:|---:|---:|---:|
| 1,024 × 1 | 39.492 | 21.389 | 181.302 | 0.0331 | 32,544 | 242,499,584 |
| 1,024 × 4 | 12.072 | 21.162 | 100.148 | 0.0599 | 57,120 | 239,419,392 |
| 4,096 × 1 | 37.682 | 17.691 | 165.742 | 0.0362 | 106,272 | 239,419,392 |

The four-value table cut the median for 151 by 69.4% against the
same slot count. For 435 the difference was 1.1%, with the larger
single-value table ahead in all three passes. Extra slots alone did
not reproduce the gain on 151. Table capacity doubles when changing
the width at 1,024 slots. The experiment cannot attribute the timing
difference solely to the number of avoided lookups. No process memory
improvement is inferred from these high-water marks.

### Two-second failures

All [18 short-deadline executions](tight.tsv) timed out. Completion was
0/6 for each configuration, so achieved throughput was zero. Median
partial row counts describe progress only.

| Slots and maximum cached width | 151 rows before timeout | 435 rows before timeout |
|---|---:|---:|
| 1,024 × 1 | 809,007 | 292,979 |
| 1,024 × 4 | 2,010,081 | 297,684 |
| 4,096 × 1 | 820,137 | 310,336 |

The tracked query ledger reported zero spill for both panels. Neither
experiment changes the default. A more useful follow-up is to compare
layouts at equal allocated bytes and remove per-probe setup overhead.

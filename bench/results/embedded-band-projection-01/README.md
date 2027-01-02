# Projecting compressed degree bands into a query-local dictionary

A stored edge already identifies its destination by degree band and rank within
that band. The [physical-axis reader](../embedded-open-axis-01/) can spend
several select operations converting that pair to an ordinal and then a term
for each result. For a complete open projection, enumerate the destination
support once in increasing ordinal order. Write its compact keys in band order.
Then each edge needs a lookup at the band base plus the encoded rank.

## Results on original embedded WDBench requests

Two alternating passes per comparison, including failures. Each pair below
uses one release binary and the same physical orientation. Each timing is a
sum of request seconds, excluding process initialization. No cache reset.

| 2 s deadline | Control complete | Treatment complete | Control seconds | Treatment seconds |
|---|---:|---:|---:|---:|
| 39 queries, eager | 35 + 35 | 39 + 39 | 50.614 | 26.286 |
| 39 queries, deferred | 35 + 36 | 39 + 39 | 51.869 | 27.020 |
| 10 larger queries, eager | 2 + 2 | 6 + 6 | 39.207 | 33.175 |
| 10 larger queries, deferred | 2 + 2 | 5 + 6 | 39.143 | 32.731 |

The deferred reader's 78 successful attempts took 27.020 seconds, about
2.89 completions/s versus 1.37 for its control. The ten larger requests
were outside the development window. /104, /106, /94 and /71 still timed
out on both deferred passes. /82 crossed the deadline once. At 12 seconds
all ten finished in both arms, 33.263 vs 22.055 seconds. These selected
requests do not measure all 2,658 queries or a public-main speedup.

### What changed inside the reader?

| Query | Physical axis ms | Direct ms | Eager ms | Control selects | Eager selects |
|---|---:|---:|---:|---:|---:|
| /74 | 2,098 | 3,465 | 960 | 8,243,073 | 202,255 |
| /122 | 2,215 | 3,476 | 1,328 | 4,623,242 | 913,899 |
| /103 | 1,866 | 3,922 | 1,365 | 714,810 | 296,382 |

These separate 12 s diagnostics include counter instrumentation. Direct
traverses the physical spans in blocks of up to 64 pairs without a dictionary.
It lost on all three. The mapping trades additional rank work for fewer
selects. On /74, rank operations rose from 17.02M to 17.57M and the reader
page count changed only from 3,559 to 3,377. No cold I/O claim follows.
A reuse threshold of two edges per target declined /103, missing a benefit
even though it has 1,310,542 targets for 1,323,072 edges.

### Startup and memory regressions

Eager construction delayed the first batch. On the 39-query cohort its
two medians were 13.224 and 14.293 ms. Deferred construction reads up to
32 initial pairs directly and resumes the same cursor, even within a row.
Its medians were 0.939 and 0.845 ms vs paired controls 0.898 and 0.920 ms.
These are separate campaigns. Startup still varies by query and cache state.

Both versions reserve capacity before delivery. The measured workspace is
1,704 fixed bytes plus four bytes per distinct destination and band, separate
from the output page. Maximum tracked reservation rose from 20,368 bytes
to 5,260,320 under 16 MiB and to 14,748,596 under 64 MiB. On the extended
ten-query run, process peak RSS rose from 243,482,624 to 277,315,584 bytes.
No persistent index was added. A reservation is not an RSS bound.

## Scope and correctness

The stable partition maps each target ordinal bijectively to a band and a
rank within it. Prefix sums of band populations give disjoint table ranges
covering exactly the target support. The build checks population, rank bounds
and duplicate slots. Each edge reads the original target key at that slot,
expands it in the correct role, and restores logical subject/object order.
The executor also restores projected column order. The prefix and mapped
suffix use one cursor, so no position can be repeated by the switch.

Only a fully projected, open, independent edge with a fixed predicate and
no order requirement uses this experimental path. A denied reservation
declines before delivery. The visitor runs outside the graph lease. The
measured policy remains opt-in. Follow up with a smaller dictionary for the
remaining timeouts and a full-roster regression run before any default change.

See the [plan](plan.md), [replay report](report.txt) and
[reproduction notes](reproduce.md) for scope, raw data and validation.

### Why the first independent comparison failed

The original HDT formatter copied plain literals directly. On /122, 35 of
1,836,329 rows differed. They contained 60 embedded double quotes. Escaping
only those interior quotes in the reference resolved all 35 differences
against the untouched first dump. The [formatter change](lexical/escape.diff),
[first hashes](lexical/first.sha256), first ID result and redacted diagnostics
are retained. No engine behavior changed to address the failed comparison.

After that correction a fresh independent HDT replay matched all 4,497,002
bindings across /74, /122 and /103 byte for byte after sorting with duplicates.
Their ordered ID digests match the timed successes. [Lexical receipts](lexical/bags.sha256)
are retained without publishing raw terms. CI checks the recorded digests
and ID linkage. Repeating the byte comparison itself requires the graph.
Other requests have independent counts and differential ID checks only.

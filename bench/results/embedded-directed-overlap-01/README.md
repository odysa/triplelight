# Choosing a bridge direction from subject overlap

A bridge predicate may occur millions of times and almost never
share a subject with another predicate. For P570 and P495 the smaller
edge count is 1,272,843. Only **145** P495 edges have a subject with
a P570 value. On the new country query, starting with the country
guard instead causes 860,035 logical point requests. Using this
asymmetry turned all three timeouts into completions, even compared
with the [edge-count policy](../embedded-bridge-volume-01/).

## A small table for an exact logical count

For the template A(x,v), B(x,c), type(c,T), R(c,w), define

    M[A,B] = sum over subjects x with at least one A value of degree_B(x).

Driving from the A side visits each such subject once and probes
the guard once per outgoing B edge. Multiple A values multiply the
result downstream. They do not multiply this count. In the other
direction the probe count D is the sum of incoming B degrees over
guarded keys with a nonempty R posting. The directed policy sums
posting widths only until it can tell whether D exceeds M[A,B].
It reverses exactly on strict excess for eligible cases. Parity
uses the smaller global edge count in place of M. Normal keeps the
guard as driver. All three perform the join, even for a zero cell.

The prototype retains the previous shape, guard and budget checks.
Only incoming bridges with an outgoing opposite branch use this
lookup. Missing statistics or unsupported orientations retain the
original direction. Each reader remaps predicate names to local
IDs. Its file checks catch a mismatched graph pin, duplicate IDs,
truncation and trailing data. A matching header cannot authenticate
the cells. They influence scheduling only.

## Embedded binding delivery on 1,253,567,798 Wikidata triples

Three rotations of three persistent readers per panel, two seconds
per request, 16 MiB tracked query budget, 128 MiB graph cache,
1,024 bindings per batch. All arms load the same table and executable.
The table shows completions per arm followed by completed queries
per second of request time including timeouts.

| Panel | Normal | Parity | Directed |
| --- | ---: | ---: | ---: |
| Prior grid 1 | 33/48 · 0.624 | 39/48 · 0.791 | 39/48 · 0.796 |
| Original WDBench multiple_bgps/168 | 0/3 · 0 | 3/3 · 0.570 | 3/3 · 0.563 |
| Prior grid 2 | 12/24 · 0.499 | 12/24 · 0.499 | 21/24 · 1.367 |
| New combinations | 12/24 · 0.499 | 18/24 · 1.209 | 21/24 · 2.122 |

The first two grids informed the design. We froze the executable and
table before testing A in {P570,P2048}, B in {P27,P495}, T in
{Q6256,Q35657}, R=P30. This is a nearby transfer on the same graph
and template. Only 168 is an original WDBench query. Caches were
uncontrolled. Repeated observations of one query are dependent.

**Costs and misses.** No paired timed completion was lost against
either control, but directed still missed 15 of 99 deadlines. For
P570/P27/Q6256/P30 all three policies missed every deadline. The
single relaxed run delivered 1,361,001 rows in 11.49, 6.83 and 6.72 s
respectively. Fewer requests cannot bound output work or elapsed time.
The new panel median increased from 3.657 ms for normal to 4.749 ms
for directed. Its p95 remained censored around two seconds.

| Mean tracked request peak in bytes | Normal | Parity | Directed |
| --- | ---: | ---: | ---: |
| Grid 1 | 46,464 | 93,121 | 93,121 |
| 168 | 50,752 | 391,580 | 391,580 |
| Grid 2 | 34,752 | 34,837 | 73,143 |
| New combinations | 30,656 | 34,275 | 34,940 |

These include partial attempts. Each reader additionally reports
266,240 heap bytes for the table. See [report](report.txt) for
process RSS, peak maxima, tails and paired outcomes. No spill was
reported. This experiment does not establish lower memory use.

## Construction cost and verification

Rank predicates by distinct subjects with HDT ID breaking ties.
For each subject collect its selected predicates and degrees from
list boundaries. For every selected a and b at that subject add
the degree of b to cell (a,b). This costs quadratic work in the
selected width at each subject, here 7,944,363,503 updates across
92,498,623 subjects. Each cell is bounded by total graph edges,
so 32 bits suffice for this input. Larger graphs need a fresh bound.
No object values are required for this table.

The top 128 cover 10 of 12 tested pairs and the top 256 cover all
12. The packed file occupies 273,575 bytes (0.000218 bytes/triple).
Across three interleaved runs the median second sweep rose from
8.775 to 12.235 seconds with accumulation. Both arms also spent
about 1.94 s ranking. These are standalone scans, excluding full
ingestion, packing and reader startup. The three matrices were
byte-identical. A separate HDT traversal reading object values
confirmed the 12 tested cells.

All 24 relaxed transfer runs completed. Independent HDT counts cover
all 33 queries. We compare bag digests across successful executions
and ordered digests within expected directions, including prior
controls. These checks cannot independently certify every binding
or distinguish plans emitting identical sequences. Timeouts retain
partial counts and digests. See [reproduction](reproduce.md) for
sources, raw logs and replay. This archive changes no engine defaults.

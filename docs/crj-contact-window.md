# Keeping proofs when the physical representation changes

This experiment isolates two decisions in a weighted reachability count.
When a linked scan buys a rank index, which early labels still own
columns? When a completed row goes away, which state must survive to
resume each future row? Both decisions use the same positive-length
semantics as the [delayed index experiment](crj-contact-rent.md).

All controls require `TL_CRJ=meeting`. Each is selected explicitly by
`TL_CRJ_FACTOR`, with `TL_CRJ_SWEEP=row` or `column` for the directed
weighted producer. A missing, unsupported or nullable path follows the
existing fallback. No new control is selected by the default planner.

## Before and after

The common opening buys one event on both roles of each matching edge.
An extra row either gets paid by reverse evidence or probes once and
settles its reservation against an anchor. Arbitrary positive masses
on the two shores multiply only on credited pairs.

```mermaid
flowchart LR
  subgraph Before
    A[Checked weighted keys] --> B[Hash directory on each axis]
    B --> C[Opening with both role tables]
    C --> D[Linked scan with all rows resident]
    D --> E[Rank live columns from current prefixes]
  end
  subgraph Alternatives
    F[Checked weighted keys] --> G[Sorted key arrays]
    G --> H[Same matching and reservations]
    H --> I[One resumable first hit per future row]
    I --> J[Linked scan with one active row]
    H --> K[Linked scan collecting first nominations]
    J --> K
    K --> L[Recover promotion order and dense support]
    L --> M[Ranked suffix with original owner choices]
  end
```

Each lower branch can run independently. Retired column tapes stay
available in both. The integrated control collects nominations while
keeping only one active row, then continues that same row policy after
restoring the index.

## Deferred ownership

A column receives a permanent owner when its reverse tape first
contains any promoted witness. A positive cell can nominate a witness
only when neither tape reaches the opposite endpoint and neither tape
contains the opposite first arrival. An eligible unowned column
nominates the smallest shared vertex ID. This uses one pass over that
column's retained reverse arrivals.

| Control | Admission | Eligible nomination |
|---|---|---|
| `contact-switch` | Immediate | All visited eligible cells |
| `contact-rent` | Delayed | Start fresh after conversion |
| `contact-paid` | Immediate | Visit bought one or more events |
| `contact-replay` | Delayed | Restore the paid policy |
| `contact-full` | Immediate | Include all eligible cached cells |
| `contact-restore` | Delayed | Restore the full policy |
| `contact-recover` | Delayed | Full policy with sorted factors and one active row |

The full control may find a dense or universal proof that would skip
unowned columns. It caps such a jump at the next unowned ordinal. An
extra presence bit at each internal node of the packed rank tree answers
this successor query. Overflows above rank 31 and an absent owner are
different states here. Ordinary direct or first-hit skips preclude a
nomination. A rank skip has already assigned the column. Consequently
the linked scan can log the first eligible visit of every column without
running an eager rank index in parallel.

**The reconstruction lemma.** Let `c` be the number of distinct reverse
arrivals across all column roles when a visit ends. Assign each reverse
arrival its global one-based ordinal `a`. Store one chronological record
`(column, witness, c)` per column at its first eligible visit, including
any column that later retires. For the paid policy include only positive
eligible visits that bought an event.

1. Process records in visit order. Ignore the record if its column
   already contained a previously promoted label by ordinal `c`.
   Otherwise append its witness to the promotion order and retain its
   watermark. This is an in-place compaction.
2. For each surviving column examine all promoted labels actually in
   its retained discoveries. Its owner minimizes
   $(\max(a,c),\operatorname{rank})$ lexicographically. Here $c$ belongs
   to the label's own promotion. An empty candidate list means unowned.
3. Count every original live column for dense and universal support.
   Closed columns contribute support without waiting posts. A threshold
   crossed entirely by retired hits can still occupy the first dense
   lock on a future row.

The first record is decisive. If a column was owned at that visit,
monotonicity excludes all its later nominations. Otherwise the eager
policy promotes the same minimum witness. Induction therefore preserves
every rank, including ranks whose first sponsoring columns have retired.
An incidence first exists once both its discovery and its promotion
exist. For coincident watermarks an earlier rank already observing the
last arrival precedes a new nomination. This proves the second step.
The third step preserves the original support denominator and the
chronological choice of dense locks. Removing retired support or
shrinking the denominator can change that choice.

The ledger allocates one 16-byte nomination and a four-byte state per
column. It has at most $n$ records. Each of capture, validation,
assignment and support rebuilding scans a given reverse arrival at
most once per pass. This gives expected $O(m+n+E)$ bookkeeping under
constant expected lookup costs, excluding the underlying cell probes
and rank index work. The overlap charge includes the entire ledger
until owner assignment and support restoration finish. The promotion
array reserves the opening width, even if only a few columns survive.
The row ledger remains live through the transfer and continues to own
every pending reverse credit.

Exact restoration is conditional on funding. History pressure may yield
the ledger and keep the linked plan. A denied rank roster also keeps
the links. If later directory growth fails, only proven skips remain
usable. The rank tree can be evicted before any subsequent paid round.
A mandatory allocation failure discards the attempt. These cases appear
as distinct receipts. No memory threshold implies better wall time.

## One active row

The following four controls have the same linked traversal schedule.
The endpoint producer and its reservation live until the query retires.

| Control | Factor lookup | Open row tapes |
|---|---|---|
| `contact-retire` | Hash | All |
| `contact-sorted` | Binary search | All |
| `contact-window` | Hash | First arrivals and one active row |
| `contact-compact` | Binary search | First arrivals and one active row |

**State reduction lemma.** At the end of the opening each row has either
no cursor, a paid empty end, or exactly one paid neighbor. One matching
step suffices on each matched row. Only its anchor can advance more than
once on an unmatched probe. Hence, for a nonempty first arrival $x$,
the row cursor has root $s$, current node $s$, posting position $x$,
one event of work, and a singleton queue and membership set containing
$x$. A nonempty return to the root remains a real discovery. The normal
queue rule suppresses repeat expansion of the root.

Before the freeze, the linked worker accounts for positive pairs on
all unopened rows using reverse arrivals. It copies one ID per row and
checks the one-event precondition before reclaiming the row directories.
A zero marker represents either an unopened row or a paid empty end.
An unopened row has already been settled. An empty row cannot receive
a future positive credit under a positive-length path. Those cases may
therefore share a marker, including during later column retirement.

On entry to a nonempty row restore the singleton through the ordinary
discovery queue operation. Do not issue a seek, count an event or replay
the first hit. A finished row is never consulted again. Column tapes,
reservation ownership, the row ledger, and order of visits are unchanged.
Induct on the rows. Each restored row starts with precisely its logical
cursor and all previous credits. Every explicit probe sees the same
column prefix, delivers the same events and either contributes the same
cell or replaces the same whole row. This also covers an inverse path
or a physical sweep reversal. It preserves decisions, edges, paid ends
and the answer, conditional on a completed attempt.

For $m$ rows, $n$ columns and $u_i$ actual distinct arrivals in row $i$,
the row directory contribution falls from $O(m+\sum_i u_i)$ to
$O(m+\max_i u_i)$. This includes an $8m$ byte overlap for the frozen
opening. It leaves the column contribution unchanged. A single huge
row, a large reverse frontier, producer reservations or repeated
allocation growth can still dominate the peak.

Sorted modes accept only strictly increasing nonzero IDs with positive
masses and checked totals. Raw occurrence bags cannot enter that path.
The regular factor reservation for unstriped contact controls is
$2560+256(m+n)$ bytes. Sorted controls charge $2560+32(m+n)+128n$,
where $n$ is the smaller shore. This covers both eight-byte axis
arrays, the unmatched reservation vector and the smaller-shore
histogram, links and first labels. It excludes the independently charged
producer and traversal allocations. Binary search can cost more than
a hash probe, especially during high-degree closure. Reservation peaks
are software charges and should be interpreted separately from RSS.

## Composition

`contact-recover` combines sorted factors, reclamation and exact
restoration. The nomination ledger holds graph IDs, column ordinals
and arrival watermarks on the column side only. Rebuilding a row
cursor cannot change any of them. Pending credits are indexed by
factor position. Row activation reads the current first arrival in
both physical phases, and the ranked suffix begins at the first row
the linked phase has not consumed. No earlier row cursor is
dereferenced. Thus the two preceding inductions compose. With the
same order and funded index, `contact-recover` has the same paid
events, explicit cells, promotions and surviving owners as
`contact-restore`. A decline can change admission and invalidates that
equivalence. Ordinary SPARQL fallback remains available.

The order of physical reads is a separate question. The proof treats
a posting as a monotone iterator over IDs. A frame cache can retain
one posting across many paid steps. A complete run checks seeks and
frame advances as well as the logical trace. We compare raw control
and projected paths only within their own storage settings.

## Workload and controls

The order panel uses three sizes in each of four constructed families,
plus seven controls from earlier studies. At $n=32766$ a square
demand has 1,073,610,756 cells. This is a candidate cardinality.
The graph itself has linear size. Each family uses distinct source
and target terms ordered by ID. The path predicate is `urn:edge`.
The extra `urn:contains` triples force dictionary order before the
registration of the two endpoint classes and their unit weights.
They are never part of a path. We retain these triples in each
rebuild. Dataset digests therefore include the marker rows.

| Family | Mechanism isolated | Exact meeting price |
|---|---|---:|
| Decoy | A distinct first sponsor just after the switch point | $7n+n/3$ |
| Cached | Positive interiors that require no new purchase | $4n-2+5n/3$ |
| Threshold | Retired reverse supports determine which lock activates | $47n/6$ |
| Evict | The first sponsoring column subsequently closes | $7n+5$ |

The private-prefix price counts edge discoveries and end markers
including exhaustion. It permits any common arrival. It excludes
bookkeeping, physical sharing and delay. We do not use it as a time
or byte bound. All four formulas assume the registered order and sizes.
Changing dictionary order warrants a fresh proof.

The eight synthetic plans run in both sweep orders through embedded
Rust and HTTP, with two consecutive calls to each worker. The
`billion-cell` input receives a second pass with projected reads of
shared POS/OSP and adaptive gaps. The order panel does not claim a
compressed-data gain from the weight or owner changes.

The compact YAGO screen uses the 92 questions of the preceding
experiment, including refusals and existing fallback cases. The
additional eight degree products are a separate diagnostic panel.
The two-by-two design compares hash and sorted keys with retained
and recycled rows. A fifth plan adds delayed restoration to recycled
rows with sorted keys. An independently timed pass covers all 81
previously eligible active labels. This timing pass does not replace
the diagnostics. We retain every warmup and timeout in its own panel.

All clocks are local observations from a shared workstation with
uncontrolled filesystem and process caches. A worker's first and
second requests retain their order. The first request is not a
controlled cold-cache trial. The same-boot GCP study and large real
graph measurements require separate registrations. Every plan is
experimental.

## What changed

The [generated tables and archive checksums](../bench/results/crj-contact/window/report.md)
retain every registered attempt. The same workers ran both panels.
A preliminary run on the four size-192 families completed all 256
requests. Its first audit crashed by indexing the selected label list
with a name. We preserved those rows in `validation.json.gz`, fixed the
lookup to use the common manifest, and checked that an omitted label
now fails the full audit. Pilot timings do not enter the matrix.

**Adversarial evidence.** The main synthetic panel completed 1,236 of
1,280 requests under a two-second query budget. Retire timed out 32
times. Rent, Paid and Replay each timed out four times. At width
32,766 in row order, the decoy case exhausted the Rent deadline
on every call. Restore and Recover each visited 371,329 cells and
bought 415,030 events, compared with 109,217 explicit cells for Full.
The cached case instead defeated both paid-only policies. Full visited
76,453 cells and Restore and Recover each visited 262,115. Exact
history fixes a change in ownership. It still pays for explicit
visits before conversion. On the threshold case the delay cost
371,333 visits versus 65,531 for Full. On the eviction case a
nomination from a retired column was needed to reconstruct 32,765
surviving assignments.

The compressed `billion-cell` contrast made 64 successful requests
with projected reads. Each bought 196,604 events, with 126 gap
projections and 126 shared projections. The control layout kept
logical event counts. This demonstrates a working composition on the
registered representation. It does not imply that the sparse
ownership cases share these projection rates.

**The memory ablation.** Of 3,680 YAGO diagnostic attempts, all 40
failures were memory refusals on the unsupported `zone-01-star`
path. On the 72 original active labels with a row sweep, sorted
keys plus a single active row reduced the path charge on every
label. The median linked-to-Compact ratio was 2.151 and the
smallest was 1.401. Window alone raised the charge on 15 labels.
The eight independent degree products were more discriminating.
Of 64 attempts per plan at 128 MiB, Retire and Sorted each
completed 48, Window 56, Compact 64 and Recover 64. All 40 failures
were budget refusals.

| Row sweep | Candidate pairs | Correct COUNT | Paid events | Retire at 256 MiB, bytes | Compact at 128 MiB, bytes |
|---|---:|---:|---:|---:|---:|
| `subClassOf-out-out` | 17,656,297,129 | 2,760,331 | 7,103,362 | 196,446,000 | 99,417,144 |
| `subClassOf-out-in` | 5,412,080,210 | 148,806,264 | 7,394,258 | 172,864,328 | 76,292,976 |

These peaks use the first embedded attempt. The larger-budget Retire
column is historical, drawn from the [prior retry](crj-contact-rent.md).
Retire failed both products in the new 128 MiB panel. For every
completed active diagnostic and degree request we matched the
published Retire digest of ordered demands, events and verdicts,
along with seeks, edges, frame advances and future credits. The
candidate pairs come from two class endpoint sets in the small graph.
A large product alone says nothing about feasibility on a graph with
billions of triples.

**Timing sensitivity.** All 19,440 warm requests including warmups
returned the expected count. For the 72 original labels over HTTP in
row order, Compact raised p95 from 5.295 to 10.644 ms. The two blocks
gave 1.002 and 0.555 for the geometric mean of the Retire-to-Compact
ratio. In the same sweep embedded p99 fell from 25.371 to 24.190 ms,
while throughput fell from 657.8 to 591.3 correct answers per second.

We added a separate adjacent paired measurement after observing this
block variation. Two processes remained resident on byte-identical
private copies of the store. Requests ran serially, with two warmups
per label across the pair and four adjacent timed calls in ABBA or
BAAB order. The second block reversed labels, treatment order and the
assignment of the two stores. This follow-up completed 15,552 of
15,552 attempts. On the original row sweep, HTTP p95 was 3.774 ms
for Retire and 3.477 for Compact. The block ratios were 0.997 and
1.012. Compact still lost on 71 of 144 label-blocks and on 19
labels in both blocks. Embedded p99 was 19.040 versus 17.509 ms
with 63 losses across 144 label-blocks. The variation between the
two local protocols precludes a production speed claim. All policies
remain opt-in.

## Reproduction

Run the offline audit from the repository root with Python 3.11 or
newer. It needs no graph downloads.

```sh
c=bench/vldb/crj
p=bench/results/crj-contact/window
python3 -B -m unittest discover -s "$c" -p 'test_contact*.py'
python3 -B "$c/contact_window_report.py" "$p" | cmp - "$p/report.md"
```

For a fresh measurement use the [compact YAGO build procedure](crj-contact-yago.md#reproduction)
through the input and worker preparation steps. Set `SRC` to a clean
checkout of `d139e50295e7171e05a5462268c35a119cd2ab31`,
held at `codex/vldb-contact-recover-measured`. Preserve the release
worker hashes, toolchain version and input manifests. Do not replace the
prior 128 and 256 MiB receipts in the [delayed index study](crj-contact-rent.md).
They are independent reference streams for the active degree and
class queries. The compact source derives from
[YAGO 4.5](https://yago-knowledge.org/downloads/yago-4-5), by the YAGO
team at Télécom Paris, under
[CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).
See [Suchanek et al., SIGIR 2024](https://doi.org/10.1145/3626772.3657876).

Use fresh private paths and run the following commands serially from
the evidence tree, with `WORK` absolute and no TripleLight overrides.

```sh
release="$WORK/release"
for stage in capture degrees time; do
    python3 -B "$c/contact_window.py" "$stage" "$WORK/real" --release "$release" --inputs "$WORK/inputs"
done
python3 -B "$c/contact_window.py" verify "$WORK/real"
python3 -B "$c/contact_admission.py" capture "$release" "$WORK/validation" \
    --cases order-decoy-192 order-cached-192 order-threshold-192 order-evict-192
python3 -B "$c/contact_admission.py" capture "$release" "$WORK/grid"
python3 -B "$c/contact_admission.py" pack "$WORK/grid" "$WORK/grid.json.gz"
python3 -B "$c/contact_admission.py" verify "$WORK/grid.json.gz"
python3 -B "$c/contact_interleave.py" "$WORK/real" --capture "$release" "$WORK/inputs"
python3 -B "$c/contact_interleave.py" "$WORK/real"
```

The diagnostic pass uses two consecutive requests per question. The
warm layout rotates plan order and mirrors it in the second half of
each block. Requests are timed after worker readiness. For paired
percentiles we keep questions completed
by every arm. Throughput counts correct answers and includes time spent
on failed requests. The report pins the original archives. A fresh
measurement keeps its own clocks and any new failures separately.

# Checked tail intersections over V5

## Scope

The experiment intersects two through eight exact two-key prefixes in a
sorted, immutable RDF index. Each prefix contains a set of distinct final IDs.
A projected row is a singleton variable binding. Filtering these bindings is
set intersection, including when two atoms denote the same list. Other joins
still preserve SPARQL multiplicity. The storage API can either count selected
IDs or emit them in ascending order.

All new execution choices default to off. No new persisted bytes are required.
[Progressive filtering](packed_progressive.md) adds optional in-memory rank coverage. V5 frames with two constant leading lanes and
a canonical 8–32 bit final offset lane can supply masks directly. CRC, prefix,
offset order, positive IDs and both fences are checked before a completed
posting is published. When a shared POS index has external references, the entire
index uses the ordinary checked decoder. So do V6 frames, older versions,
boundary frames and nonminimal V5 widths. Failed, interrupted and declined
plans cannot publish a partial posting. An overlay that changes a queried
triple prefix declines this path.

## Structure

Before this experiment, the flat-row evaluator chose join order and performed
the join steps inside the main BGP module. Disk probes reached a decoded row
cache. The dotted dependency appears only on a store with shared POS.

```mermaid
flowchart LR
  Flat --> BGP["BGP order and single steps"]
  BGP --> Anchor["Constrained suffix"]
  BGP --> Probe --> Cache["Decoded blocks"] --> Reader
  Reader -.-> OSP
```

The nested-loop module now owns fixed and greedy consumption order, the first
pair and the constrained suffix. The disk snapshot routes physical and derived
permutations. Only the index reader can read and validate frame bytes.

```mermaid
flowchart LR
  Flat --> Nested["Nested-loop execution"]
  Nested --> Seed["Unary seed"]
  Nested --> Anchor["Constrained suffix"]
  Single["One-variable intersection"] --> API["Snapshot tail intersection"]
  Seed --> API
  API --> Plan["Posting or shrinking masks"]
  Plan --> Fences["Existing upper fences"]
  Plan --> Reader["Checked frame reader"]
  Reader --> Masks["Direct offsets or checked rows"]
  Reader -.-> OSP
  Masks --> Count["Popcount or ordered bindings"]
```

### Version and allocation checks

The V5 reader and [adjacency probe](../../docs/crj-frames.md) use one
format test. A retained triple index must have a rotated V5 codec,
CRC-32C block checks and no external OSP references. V4 also allows
tag rotation and V6 also supports CRC-32C, so testing either feature
alone can admit the wrong format. A V6 dictionary-mode writer can
legitimately choose exactly the same bytes as V5 for an individual
frame. The format still selects the decoder.

For a full interior block let P be its preceding fence and H its final
ID. Its minimum is at least P+1, so a canonical offset lane needs at
most bits(H−P−1) bits per ID. A valid but over-wide V5 lane can exceed
this bound. Copying such a body could exhaust a sparse reservation.
Direct projection now requires a zero first offset and the exact bit
width of H minus the encoded minimum. All other valid encodings pass
through the ordinary decoder and are repacked within the bound.
The [regression test](../../crates/triplelight-storage/src/disk_index/packed/tests.rs)
rewrites six 8-bit bodies as valid 32-bit bodies, checks every original
row, then checks the complete intersection.

## A bound on logical frame visits

Let the shortest input have N distinct IDs. Pack each ID x into word
floor(x/64) at bit x mod 64. A batch has room for 1,024 nonempty words.
A source frame contributes at most 256 words. Flush after a checked frame
whenever the current batch exceeds 768 words. Each nonfinal batch accounts
for at least 769 source IDs. Thus the number of nonempty batches is at most
ceil(N/769). A boundary can split a word, with disjoint masks on each side.

Fix a target j. Let B be the number of its logical 256-row blocks, including
prefix-clipped endpoints. Let R count batches reaching this target with live
candidates, and D count the nonempty candidate words at those visits. Count
a split word separately on each side of the split. For fence filtering and
each nonresident target in the multi-list method, the number of logical
target block visits V satisfies

    V = 0                              if R = 0
    V ≤ min(B + R − 1, 2D)             otherwise

**Coverage.** For ID x, let b(x) be the first index of an upper fence at
least the tuple (prefix, x), with a sentinel after the last fence. Because
the order is strict, only this block can contain x. The map b is monotone.
For each live word, use its lowest and highest live IDs l and h. Read the
interval from b(l) to b(h), inclusive, clipped to the available blocks. Merge
overlapping or adjacent intervals. Every possible match is covered. Filter
the exact low bits against the target masks before reporting a match.

**Two blocks per word.** If this interval contained three or more blocks,
a strictly interior block would be full and exclusively within the target
prefix. Its previous upper fence is at least (prefix, l) and its own upper
fence is below (prefix, h). It would need 256 distinct IDs strictly between
l and h, impossible because h − l ≤ 63. Therefore each word costs at most
two blocks. Merging adjacent windows adds no blocks. This proves V ≤ 2D.

**Across batches.** The maximum live ID of an earlier batch is smaller than
the minimum of any later batch. Filtering and feedback cannot create new IDs
or change that ordering. Monotonicity of b means that, after the first
nonempty window, only its final block can be revisited by the next batch
that reads this target. Repeated visits to the same block therefore cost at
most one extra block per subsequent batch. This proves V ≤ B + R − 1.
The sweep variant fills gaps between windows within a batch and retains only
this second bound.

**Scope of the bound.** The source is streamed once after exact prefix
discovery. Sum the bound over target occurrences to account for the filter.
A target already pinned as a complete posting needs no new target block
visits for that occurrence. This model excludes prefix discovery and plan
probes, directory searches, extra OSP reads, syscall coalescing, checksums,
and cache effects. It gives no wall-time guarantee or comparison to an
optimal join order. Memory admission can decline and fall back to a
different algorithm.

Run `python3 bench/vldb/packed_bound.py` for a separate finite check over
seven positive IDs, two-ID words and two-row frames. It enumerates every
nonempty target, all left offsets, both possible final fences when clipped,
and 1,094 ordered partitions of arbitrary surviving IDs. The 416,814 cases
include 42 simultaneous equalities with multiple batches. A Rust test
exercises the actual 256-row frame routine at every alignment near both
ends of the ID domain. It drops intermediate batches, splits words and
checks the coverage of each true match.

## Independent controls

| Variable | Values | Purpose |
| --- | --- | --- |
| TL_PACKED_TAIL | off, decoded, stream, reuse, full | Baseline, checked decoded projection, direct projection, posting reuse, posting reuse with resident probes |
| TL_PACKED_LAYOUT | dense, sparse, adaptive | Select dense words, frame-local sparse offsets, or try dense first and fall back on a sparse span |
| TL_PACKED_MULTI | off, window, feedback, carry, adaptive, progressive | Ordinary postings, bounded masks, feedback, boundary reuse, resident postings or checked rank coverage |
| TL_PACKED_BORROW | 0, 1, split | Owner only, then a single peer, or also [split free balances](../../docs/packed-split.md) |
| TL_PACKED_SCRATCH | fixed, roles, single | Keep the fixed debit, [bound the active readers and masks](../../docs/packed-roles.md), or [delay one bounded batch](../../docs/packed-one-batch-evaluation.md) |
| TL_PACKED_GUARD | off, owners | On missing PSO capacity, optionally check [every requested physical owner](../../docs/packed-payload-protocol.md) |
| TL_PACKED_TARGET_LIMIT | off, span | Clip ordinary filtered readers to [their enclosing encoded extent](../../docs/packed-payload-protocol.md), including role prepayment |
| TL_PACKED_BOUNDARY | off, partial, edges | Use [partial memoized blocks](../../docs/packed-boundaries.md) or [resident complete and clipped edges](../../docs/packed-payload-protocol.md) |
| TL_PACKED_OVERLAP | off, empty, mask, source, all, words, coverage | Use [common tail bounds](../../docs/packed-overlap-evaluation.md) to limit frames and credit, or [combine word bounds with progressive targets](../../docs/packed-clipped-evaluation.md) |
| TL_PACKED_FILTER | off, sweep, fence, carry, target, adaptive, hybrid, progressive | Two-input strategy including a checked fallback when target admission fails |
| TL_PACKED_BGP | off, plain, packed, adaptive | Disable a seed, use ordinary probes, require compressed admission, or retry the seed with ordinary probes |
| TL_PACKED_ORDER | off, guarded, pair | Keep the existing start, guard a provably oversized intermediate, or also prioritize a same-variable pair |

The multi-list planner handles three to eight lists. It requires a smallest
list of at least 32 IDs and a largest of at least 512. If the smallest has
at least 512 IDs the largest must exceed sixteen times its size. The window
variant orders targets by cardinality. Feedback compares cumulative IDs
eliminated per logical frame, adding one to numerator and denominator, after
each completed batch. Reordering only affects later batches in the same
query. Sparse residents use monotone lower bounds. Adaptive and feedback
can coincide if no target posting is resident. Record actual dispatch,
frame visits, changes of first target and resident counts independently.

Each index reserves whole groups from its decoded cache, up to one sixteenth
of its capacity and at most 32 MiB. Scratch defaults to a 1 MiB reservation.
When the owner has insufficient free capacity, `TL_PACKED_BORROW=1`
permits one whole loan from a peer in the same immutable snapshot.
`TL_PACKED_BORROW=split` also permits partial loans after every whole
attempt fails. No posting is moved or evicted to grant scratch. At most
one lock is held, and each charge returns to its original pool on
success, error or unwinding. Record local, borrowed, split and declined
reservations separately. The original `--borrow` studies below measure
only whole loans. Their results supply no evidence about split loans.

## Reproduction

Use the candidate's harness with both builds. Build each release with
`cargo build --release --locked --bin triplelight --example embedded_bench --features server`.
The shell variables A and B below denote release directories for the
unchanged primary and candidate. Use a new working directory for OUT.

```sh
export RAYON_NUM_THREADS=2
h=bench/vldb/packed_tail.py
python3 "$h" prepare "$OUT/input" --items 262144 --needles
"$A/triplelight" build-disk "$OUT/input/input.nt" "$OUT/base" --build-external
for m in off window feedback adaptive
do
  python3 "$h" bench "$OUT/input" "$OUT/base" "$OUT/$m.json" \
    --release "$B" --baseline "$A" --multi "$m" --layouts adaptive \
    --arms off decoded stream full --modes http owned ids \
    --runs 7 --passes 2 --diagnostics
  for ref in main off
  do
    python3 bench/vldb/packed_report.py "$OUT/$m.json" \
      "$OUT/$m.vs-$ref.json" --control "$ref"
  done
done
```

The eleven multi-list queries use arithmetic cardinality oracles and one
typed bag check. The main and off arms separately expose build drift
and opt-in effects. Add `--prime` to a separate suite to test resident reuse. This prepends
the same seven ordinary queries in every arm, including main and off.
The prologue has its own arithmetic checks and its costs stay visible.
Compare `--multi feedback` against `--multi adaptive` with the same
prologue and inspect `resident` counters before attributing a benefit.
Keep prologue and target latencies separate. The fresh-process variant
uses `--isolated` and excludes the shared-process prologue. Operating
system page residency remains uncontrolled. HTTP traces run in a separate
untimed pass. Use `wdbench/packed_dispatch.py --cohort pairs` for the
timing-free real-query ledger. Cross `--multi off` and `--multi adaptive` with
a separate `--borrow` switch and hold the query budget and answer caps fixed.
Preserve all errors, memory limits, capped results and missing references.

## Paired WDBench diagnostic

Run each session on the same WDBench base and private corpus with both
the HTTP server and `wdbench-ids`. Use the candidate Python harness for all
arms. The variable `JENA` denotes the full validated Jena pack. The leading
controls disable every experimental flag, including when comparing two
different executables.

```sh
v=bench/vldb/wdbench
run_case() {
  label=$1
  release=$2
  shift 2
  path="$OUT/wd-$label"
  python3 "$v/packed_dispatch.py" "$SOURCE" "$STORE" "$path" \
    --http "$release/triplelight" --ids "$release/wdbench-ids" \
    --cohort pairs --order pair --filter hybrid "$@"
  python3 "$v/packed_compare.py" "$SOURCE" "$path" "$JENA" \
    "$path/checked.json" --export "$path/public.json"
}
run_case main "$A" --arms off
for m in off adaptive
do
  run_case "$m-local" "$B" --multi "$m" --arms off plain stream full adaptive
  run_case "$m-loan" "$B" --multi "$m" --borrow --arms off stream full adaptive
done
python3 "$v/packed_matrix.py" "$OUT" "$OUT/matrix.json"
```

The matrix checks all 184 frozen pair-eligible case identities, both
interfaces, fixed budgets and byte-identical candidate executables. It
separates call counts, activated queries and typed completions. An
oversized response after a memory failure remains a failure. A primary
completion lost by any arm or a mismatched digest causes a nonzero exit
after the report has been written. Any matched Jena rows are accounted
for by `packed_compare.py` using the published graph-mapping scope.

## Independent check on the built graph

The optional Python verifier interprets the entire frozen 184-case cohort
from the pinned query corpus, including all failures. It reads the V5
predicate–object–subject and predicate–subject–object permutations directly.
A separate Python reader checks both directory hashes, every frame checksum
and row ordering for accessed data. The dictionary reader validates the
selected term blocks and decodes their front coding and literal compression.
The verifier uses no engine query operator. This checks answers against the
built graph. A source conversion error common to both stored permutations
still requires an external reference.

```sh
python3 "$v/packed_reference.py" "$SOURCE" "$STORE" \
  "$OUT/wd-main/public.json" "$OUT/reference.json" --all
python3 "$v/packed_matrix.py" "$OUT" "$OUT/independent.json" \
  --reference "$OUT/reference.json"
```

Use Python 3.14 or later for the standard library Zstandard decoder. With
`--all`, the primary receipt fixes the roster and supplies comparison data
only after independent enumeration. Without that option the verifier checks
only cases completed by at least one arm of the supplied receipt.

The interpreter intersects unary prefixes with a monotone lower-bound
search and binds one variable at a time. A binary relation can introduce
two previously unseen variables. A repeated variable requires matching IDs
on both positions of an edge. Ground atoms must exist. Every extension is
an actual triple, and every satisfying full assignment has one path through
this enumeration because the graph contains unique triples. The verifier
retains SPARQL bag semantics by normalizing and hashing the complete typed
bindings, including isolated blank-node labels.

Let C be the 100,000-row cap. For independent components, after proving a
positive product lower bound P, enumerate the next component only up to
floor(C/P) + 1. A threshold hit makes the product exceed C unless a later
factor is zero. Therefore continue checking later components even after
saturation. A positive result at or below C implies every factor was
counted exactly. In this case the verifier also enumerates the full bindings
and checks the product against their number. A zero factor proves an empty
answer and permits stopping. A connected query stops after the first C + 1
rows. A lower bound is never a completed answer or an exact cardinality.
The matrix replays the factor arithmetic and distinguishes typed matches,
failures above the row cap and failures within it.

## Integration and evidence boundaries

The [local ledger](../results/vldb-packed-v5/README.md) captures the
earlier V5 workers. All 2,764 completed attempts out of 6,992 matched
independent typed answers. The extra completion on the 184-query cohort
also occurred with an ordinary seed. The compressed variants retained
the same completion ceiling. The ledger supports conclusions about this
cohort, the stated caps and those measured workers. It supplies no
post-integration speed estimate. The release additionally checks the
version, noncanonical encodings and output growth at the query limit.

The [disk SPARQL regression](../../tests/query/count_pushdown.rs) compares typed
answers against an in-memory store with duplicate witnesses, a hidden
variable, DISTINCT, an ORDER BY slice, mixed directions, repeated
patterns and count pushdown. The disabled case runs in the workspace
suite. CI repeats it with packed execution on. The storage tests
exercise every width from 8 through 32, V2 through V6, corruption,
fallback on tiny pools and cancellation before publication.

Posting charges come from the cache pool. Query-side candidate growth
uses the executor's flat ID budget. These are logical budgets. Allocator
metadata, transient copies during vector reallocation, public API result
conversion and file cache pages can change process memory independently.

## Bounded reuse across batch boundaries

The separate experimental `carry` policy retains only the final checked
frame's masks for each target. The record belongs to one target occurrence
in the current join. It is never put in the posting cache. Even a 256-row
fallback frame emits at most 256 mask fragments. Seven targets therefore
retain at most 28 KiB of mask payload inside the existing 1 MiB scratch
reservation. The source needs no such record. A failed replacement drops
the previous rank before processing any potentially invalid bits.

The overlap argument above gives a stronger bound with this policy. If
the next nonempty window begins on the last rank already read, reapply
the saved masks and remove that rank from the window. If it begins later,
no visited rank can recur. A batch fully served by replay leaves the same
record available, and a batch that skips this target cannot change it.
When a new rank is read, all subsequent candidates are bounded below by
the rank of the last such read. This proves by induction that every
target block is fetched at most once, even under feedback reordering.
For the target's new reads the bound becomes

    V ≤ min(B, 2D)

The entire frame is retained because a later batch may set different
bits in a word split across the boundary. Filtering each source bit against
the same target occurrence preserves the original result without emitting
duplicates. The same limitations on prefix discovery and physical I/O
apply. The finite checker also removes exactly these boundary overlaps
and verifies that no target rank is then read twice.

Use `--filter carry` with the same two-list cases as `--filter fence`.
Use `--multi carry` with the same larger cases as `--multi feedback`.
These set `TL_PACKED_FILTER` and `TL_PACKED_MULTI`, respectively.
The multi-list feedback score uses reads plus replays to preserve the
logical request counts that determine future target order. It never uses
the lower physical-read count to give a target a better score.

Run both arms with `--diagnostics`, then invoke
`python3 bench/vldb/packed_carry.py CONTROL.json CARRY.json CHECK.json`.
The checker compares the source and target populations, feedback counters
and answer checks. It verifies that each saved logical read has one replay
and that the new reads never exceed the available target blocks. These
are counters from a separate HTTP pass. They cannot establish a speedup,
a cold page cache or an embedded-mode dispatch count.

## Search work in the existing directory

Use `--search restart|resume|gallop` for a separate ablation of
`TL_PACKED_SEARCH`. No storage format, admission threshold or candidate
order changes. The control restarts binary search at each batch boundary.
The second policy retains the cursor across batches and applies the same
binary search. The third policy retains the cursor and first brackets each
lower fence using exponential search, a standard technique. The bound here
accounts for how this search interacts with clipped frames, split words and
a changing order among targets. It does not claim exponential search as a
new algorithm.

For one target the cursor points to the last upper-fence rank reached, or
to the first rank before any search. After searching a word ending at h it
never exceeds b(h). The next low ID is greater than h even across split
words and skipped batches. Monotonicity permits discarding every earlier
rank permanently. If the cursor is exhausted, no later word can contribute.
Reordering carries each cursor with its own target occurrence.

Count D actual low-end searches on nonempty suffixes, including searches
which return the sentinel. Count B available target ranks across these
occurrences. Let δ be the movement to the next low rank from the current
cursor position, capped by the suffix length. The galloping policy tests
the last element of consecutive spans of lengths 1, 2, 4, and so on. Each
fully skipped span doubles the next span. With k such skips, 2^k − 1 ≤ δ.
The next span takes at most one endpoint comparison followed by binary
search on fewer than 2^k elements. On the pinned Rust toolchain this takes
at most k + 1 more comparisons. A short final suffix has the same bound.
Thus the low endpoint needs at most 2 floor(log₂(δ + 1)) + 2 comparisons.
The two-block argument above bounds the high endpoint by two comparisons
even for a final prefix-clipped frame.

Summing over all words and targets, the nonnegative low-end movements sum
to at most B because the cursors never retreat. Concavity of log gives an
upper bound on the number C of upper-fence tuple comparisons in this search.

    C = 0                                  if D = 0
    C ≤ 4D + 2D log₂(1 + B / D)            otherwise

This metric excludes prefix discovery, planner probes, frame decoding and
cache lookups. Each occurrence uses a single cursor regardless of target
size. A long first jump may make galloping worse than binary search.

Run three matched `packed_tail.py bench` invocations with `--diagnostics`.
Use one search policy per invocation. Keep the release, input, filter and
multi-list controls unchanged. Compare the raw ledgers with

```sh
python3 bench/vldb/packed_search.py restart.json resume.json gallop.json check.json
```

The checker verifies the schedule, arithmetic reference answers, dispatch
counters, low-end word counts and the galloping bound. It records per-query
regressions and gains in comparison counts. Dispatch traces are from a
separate HTTP pass. For WDBench use the corresponding `packed_dispatch.py`
sessions with `--cohort single`, export each `public.json` using
`packed_compare.py`, and add `--reference reference.json` to the checker.
This uses the pinned independent V5 proof and includes both live interfaces.
Any incomplete three-way comparison is kept outside the comparison totals.

## Grouping disjoint physical reads under a byte cap

The target filter emits disjoint windows. An ordinary reader may allocate
one scratch buffer and issue a positional read for every singleton. The
opt-in grouping experiment minimizes a weighted combination of bytes and
read calls subject to a 256 KiB limit per call. Each group reuses one
bounded read buffer. A group can cover holes between requested frames.
Only requested frames enter the existing checksum, order, prefix and
projection checks. Bytes fetched across a hole are ignored. This has the
same corruption scope as reading the requested frames separately. Full
store verification remains necessary to detect damage in skipped frames.

For each target batch consider n requested, disjoint frames in ascending
physical order, with offset interval [sᵢ, eᵢ). Groups partition this order
without splitting frames. Each group is one exact positional read of the
span from its first offset through its last byte. Define P as the sum of
the requested lengths and T as the read count for ordinary adjacent reads
without holes. The grouping method and comparator use the same maximum
read size M. Use multiplier K ∈ {1, 2, 4} and a per-read price λ in bytes.

    λ = 0                                        if T = 1
    λ = min(4096, floor((K − 1) P / (T − 1)))    otherwise

Let F(i) be the minimum weighted cost of serving the first i frames, with
F(0) = 0. Every last group starts at some j no later than i. Conversely
every legal last group can follow an optimal partition ending at j − 1.

    F(i) = eᵢ + λ + min { F(j − 1) − sⱼ | 1 ≤ j ≤ i, eᵢ − sⱼ ≤ M }

The minimum breaks ties toward fewer calls. A new left endpoint dominates
any earlier candidate with a greater or equal pair of adjusted cost and
call count. It expires no earlier since its offset is larger. A monotone
deque removes dominated candidates from the back and expired candidates
from the front. Each candidate enters and leaves at most once. Parent
links recover an optimal partition in O(n) time and space. This is a
standard sliding minimum applied to one batch of a compressed join.

If the selected plan reads W bytes with C calls, the exact contiguous
partition is a feasible comparator. Since W ≥ P,

    W + λ C ≤ P + λ T
    C ≤ T
    W − P ≤ λ (T − C) ≤ (K − 1) P

The second inequality follows from the first when λ is positive. At
zero price it follows from the tie rule. The last bound uses C ≥ 1.
As K increases, the chosen price cannot decrease for the same requests.
Writing the optimality inequality at both prices and adding shows that
the call count cannot increase, and then the bytes cannot decrease. This
is optimality for a fixed weighted objective. It does not guarantee
minimum call count among all partitions satisfying the byte cap. Actual
performance depends on device, cache state and read sizes.

Only multi-window requests with at most 2,048 frames and monotone offsets
are eligible. This covers the worst-case two-frame windows from 1,024
candidate words. Shared OSP projections and legacy checksum formats use
the ordinary path. The plan and deque occupy at most 144 KiB of payload
and the deque is dropped before allocating the target read buffer. They
fit inside the same existing per-filter 1 MiB scratch charge. A refusal
before planning still uses the normal fallback. Once a read or callback
starts, an error aborts the operation without retry or re-emission.

```mermaid
flowchart LR
    F["Checked target intervals"] --> R["Index reader"]
    R --> A["Ordinary adjacent reads"]
    R --> G["Partition by physical offsets"]
    G --> B["One bounded buffer"]
    B --> V["Requested slices only"]
    A --> V
    V --> C["CRC, fences and exact masks"]
```

Use `--fetch off|exact|twice|quad` to control `TL_PACKED_FETCH`.
The off arm keeps ordinary reads. Exact runs the optimizer at K = 1.
The other arms allow K = 2 or K = 4. Keep the search, filter, multi-list
policy and binary fixed in all four trials. For synthetic data run
`packed_tail.py bench` with `--diagnostics`. For the single-variable
WDBench cohort use the same public dispatch ledgers as above.

```sh
python3 bench/vldb/packed_fetch.py off.json exact.json twice.json quad.json check.json
python3 bench/vldb/packed_fetch.py off/public.json exact/public.json \
  twice/public.json quad/public.json checks.json --reference reference.json
```

The checker retains byte amplification alongside read-call reductions,
checks the price and byte certificate for each trace on ingestion, and
compares logical demand and typed answers across methods. Only eligible
target groups contribute to these read-call and byte counters. They count
bounded read requests to the positional reader. They exclude the source,
prefix discovery, metadata probes, operating-system read-ahead, partial
read retries and unrelated store work. They do not count device I/O.

# Checked tail intersections over V5

## Scope

The experiment intersects two through eight exact two-key prefixes in a
sorted, immutable RDF index. Each prefix contains a set of distinct final IDs.
A projected row is a singleton variable binding. Filtering these bindings is
set intersection, including when two atoms denote the same list. Other joins
still preserve SPARQL multiplicity. The storage API can either count selected
IDs or emit them in ascending order.

All new execution choices default to off. No new persisted bytes or secondary
frame directories are required. V5 frames with two constant leading lanes and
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
| TL_PACKED_MULTI | off, window, feedback, adaptive | Ordinary posting path, bounded masks, reorder from completed batches, also pin available postings |
| TL_PACKED_BORROW | 0, 1 | Restrict scratch to the owner or allow the first uncommitted sibling quota |
| TL_PACKED_FILTER | off, sweep, fence, target, adaptive, hybrid | Two-input strategy including a checked fallback when target admission fails |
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
of its capacity and at most 32 MiB. Scratch costs a 1 MiB reservation. A
loan debits another permutation in the same immutable snapshot only when
the owner has insufficient uncommitted capacity. No posting is moved or
evicted to grant scratch. At most one lock is held, and the charge returns
to its original pool on success, error or unwinding. Record local, borrowed
and declined reservations separately. No loan benefit can be inferred from
a trial with zero borrowed reservations.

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

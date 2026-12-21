# Reusing the storage of settled reachability searches

A row-major positive-length weighted COUNT can pay for every logical
search event while storing only a fraction of the arrivals at once.
Three optional changes address different sources of residency. A
streamed opening keeps a single row cursor during matching. A stable
collector removes column arrivals that can no longer be consulted.
A saturation test proves that some live columns have already answered
every future question. The [preceding window study](crj-contact-window.md)
kept the full opening and all column tapes.

These controls require `TL_CRJ=meeting` and the weighted producer.
Sweep choice and path inversion apply before the larger endpoint
set becomes the row shore. Let $m$ and $n$ be the numbers of distinct
positive-mass roles with $m\ge n$. The proof assumes full positive
length, deterministic neighbor order and unique sorted role keys.
Existing rejection of nullable paths, dependent factors, an unsupported
aggregate or an overflowing total stays in force. None of the controls
changes a default.

| `TL_CRJ_FACTOR` | Row opening | Collect closed columns | Test live suffix |
|---|---|---|---|
| `contact-compact` | Full | No | No |
| `contact-reclaim` | Full | Yes | No |
| `contact-stream` | Streamed | No | No |
| `contact-trim` | Streamed | Yes | No |
| `contact-saturate` | Streamed | Yes | Yes |

All five use sorted factor lookup, grouped exceptions and one active
row during linked evaluation. Compact, Reclaim, Stream and Trim form
a two-by-two ablation. The last comparison, Trim versus Saturate,
isolates the new certificate.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    A[Weighted factors] --> B[Match with both directories]
    B --> C[Freeze first row hits]
    C --> D[Row scan with all column arrivals]
    D --> E[Credit future rows on exhaustion]
  end
  subgraph Options
    F[Weighted factors] --> G[Match with one reusable row cursor]
    G --> H[First hits and outstanding reservations]
    H --> I[Linked residual visits]
    I --> J{Exhausted or entire remaining suffix reached}
    J -->|Yes| K[Credit future rows and unlink]
    K --> L[Mark retired column records]
    L --> M[Stable in-place collection]
    J -->|No| N[Keep column resumable]
  end
```

**Streamed opening.** After an extra probe settles its anchor obligation
or leaves a reservation, its row can no longer move before the linked
scan. The same holds for a matched row immediately after its two
matching events. An opened row has bought either its first neighbor
or one empty-list end. Copy its first neighbor into an eight-byte slot
and recycle the cursor. A zero records an absence of a first hit.
When there are extra rows there is a third case, a role whose first
event is never needed. An unspent reservation uses a real column index
below $n$. The value $n$ in the existing extra-row reservation array
therefore safely identifies a skipped row. The ordinary cleared value
denotes a paid probe without a pending reservation. With no live
anchors the array need not exist and all extra rows are skipped.

The status distinction matters when the grouped index cannot be
admitted. The fallback visits every cell in order. It restores a paid
empty role as exhausted and an unprobed role as fresh. Nonempty roles
resume their first hit without a new read. For the normal indexed path
all unopened rows are counted from reverse arrivals before the scan,
as in Compact. Every outstanding reservation names a factor position
and column. No reusable cursor ordinal is needed. The extra marker
consumes no bytes and the retained opening is $8m$ bytes. If that
charge fails, the ordinary role directories remain available.

**Collection.** A closed column first pays all its future positive
credits. Unstarted rows were already counted during opening. Existing
credits for a later row are discarded if that row exhausts and supplies
its exact total. After unlinking a column, future scans cannot consult
its discoveries. The collector applies only to this linked execution.
No external posting ordinal, promoted owner, proof cache or positional
watermark from a deferred index survives a collection point.

A discovery record stores the role and value and links to the next
discovery for that role. Its cursor stores the first, next-to-expand
and last ordinals. Mark a retired tape by clearing its cursor length.
When at least a quarter of the allocated record capacity $C$ is dead,
scan in increasing old ordinal order and pack live records into the
already scanned prefix. The retained record at old position $i$ moves
to $j\le i$. Its old ordinal cannot be confused with any previously
remapped pointer when scanning a later old position. The first retained
record of a role establishes its new head. Each later one rewrites the
previous retained tail's link. A matching next-to-expand pointer is
translated once. The cursor tail itself supplies the temporary relocation
map. Stable filtering preserves the sorted prefix order. Rebuild only
the hash tail in its existing slot array.

Thus the collector needs no second record array, per-record movement
table or pass over the full root directory. A sweep removing $D$ dead
records reads at most $C\le4D$ records. At the previous hash growth the
retained hash tail had filled three quarters of its slots. Doubling
therefore leaves at most $8C/3$ slots, including the initial eight slots
for capacity at least four. Their total clearing cost per sweep is at
most $32D/3$. Distinct sweeps pay with disjoint dead records. This is
a linear bound on total record reads and slot clears. Hash probes add
their usual expected cost. All buffers keep their allocation until the
normal release point. Collection can avoid future growth without
lowering a previously charged peak. In particular a late collapse of
the live set can leave considerable unused space.

**Saturation.** Number rows from zero. Keep a length $b_t=m$ for each
column $t$. After visiting $(i,t)$, if $t$ remains unexhausted and
$i+1<m$, test whether its reverse discoveries contain row $b_t-1$
while $b_t>i+1$. Decrement on a hit and stop on the first miss. When
$b_t\le i+1$ unlink the column with the ordinary future-credit rule.
Every future row is then a distinct reverse arrival. Each corresponding
demand could have been answered directly without advancing either
cursor. The remaining positions for that column need no further
search or membership checks.

To see that no credit is duplicated, partition the remaining requests
into unopened rows, whole-row replacements and the other active rows.
The first set is already settled. Replacement uses the exact row
arrival set and supersedes any provisional credits. For all others,
a column is charged once to the ledger and removed from the original
first-hit groups and direct singleton case. A subsequent demand cannot
spend its prepaid partner either, since the removed column will never
advance. A contact that would already have been decided through a
different proof is simply subsumed by the same credit.

Each decrement injects into a distinct positive (row, column)
discovery. At most one failed lookup occurs per explicit visit.
With $E$ paid events and $V$ visits the extra work is at most $E+V$
membership tests and $4n$ bytes. Ordered-prefix lookup may itself
cost logarithmic time. Failure to reserve the suffix vector keeps the
Trim rules. A later mandatory allocation failure still refuses the
attempt.

**Event invariance.** Induct over the remaining original scan order.
A remapped queue preserves its discovery order, first-hit status,
posting position and cursor work number. Each omitted future demand
has an independent reverse proof, so neither role could have bought
an event at that position. All remaining payments and ordered partner
redemptions therefore agree with Compact, conditional on successful
completion and the same linked scan. Scheduled calls, physical lookups
and the chosen justification can differ. The original private-event
competitive bound carries over under its original assumptions. The
argument gives no space-competitive ratio or latency bound.

## Tight diagnostic families

**Disjoint chains.** Give every source a private outgoing chain of
depth $d$ and every target a separate incoming chain of the same depth.
All answers are false. Each diagonal visit exhausts both endpoints
simultaneously after $2d+1$ events per role, counting list ends. This
removes one column and finishes one row. There are $n$ explicit visits
and $2n(2d+1)$ events. A whole shore must be exhausted offline, so
the optimum is $n(2d+1)$. The collector can discard all $nd$ reverse
discoveries over the run. With only one current row and its opposite
column advancing beyond the first events, at most $O(n+d)$ arrivals
are needed live. A capacity doubling after collection has fewer than
one quarter dead records at that trigger. The retained allocation is
therefore also $O(n+d)$ on this family.

**Delayed clique.** Give $n$ sources the lowest IDs, followed by an
$n$-vertex clique $D$ including all self-loops, then $n$ sinks. Source
zero reaches all of $D$ in one step. The last member of $D$ and each
ordinary source have direct edges to every sink. All pairs are true.

In a row sweep, reverse search at each sink first reaches all $n-1$
ordinary sources, then the last clique vertex. The first source
reaches that vertex at event $n$, then stays inside clique postings for
the rest of the row. Every column therefore reaches depth $n$ during
row zero. The paid total is exactly $2n^2$. Every later position on a
column already has a direct proof. Compact still visits
$n+(n-1)(n-2)$ cells, since one later source is the common reverse
first hit and one singleton is already covered on each other row.
Saturate visits $n$ cells and can retire $n^2$ arrivals as it goes.
The private reverse representation falls from quadratic to linear
peak records, although the graph and event count remain quadratic.

The exact meeting optimum is $n^2+n$. Each ordinary direct demand
needs a distinct direct event, for $n(n-1)$ tokens. Each column
additionally needs the last clique member in reverse or a direct sink
hit by the first source. If the first source reaches the last member,
charge its first $n$ events separately. Otherwise every reverse
search must go beyond the last clique member to meet an earlier
neighbor or reach source zero, paying another $n$ distinct tokens.
The first source at depth $n$ and all reverse roles at depth $n$
attain this cost.

**Mixed directions.** We also run the transpose of the clique and
overlapping weighted factors on seven interleaved strongly connected
components. Chords, self returns, duplicates, positive replacements
and partially advanced queues exercise the remapping invariant.
These controls make no claim of the same closed-form schedule as the
forward clique.

## Verification protocol

The diagnostic frame-order log retains the original demand digest
and adds a second SHA-256 digest covering paid events only. Each paid
record is little-endian `<BBBQQQQQ>` with tag 3, reverse bit,
exhaustion bit, both role IDs in sweep order, round, event number
within the advancing role and neighbor ID or zero for an end.
Both hashes are computed only with order verification, active frame
policy and logging. The extra hash adds work to diagnostic timings.

The standalone Python verifier generates the chain and forward clique
streams from formulas. A second replay uses sorted adjacency, fresh
private BFS queues and grouped demand order. For each incomplete
chain run the replay stops at its observed payment boundary. It checks
the exact interrupted prefix, without predicting whether the allocator
would deny that request. A second full-order replay checks the
streamed opening with one paid empty extra and one unprobed extra.
When the grouped index is denied that fallback considers all 1,520
cells instead of one active exception, with the same 82 paid events.

The first fixture for the latter test used an intermediate node with
many subsequent reverse arrivals. Its smallest observed working limit,
18,568 bytes, still admitted the index and failed the test's intended
decline assertion. Both counts were correct. The original records
remain in `opening-pilot.json`. The revised test isolates a single
exception and actually reaches the denied-index path. A local trace
alignment script initially treated the new policy name as an ordinary
Cartesian enumeration. We retained those captures and replaced the
policy list with the direct invariant that explicit pairs equal
scanned cells. All subsequent acceptance checks use that invariant.

For weighted SPARQL the [independent Compact replay](https://github.com/odysa/triplelight/tree/b2f3e2401ad5318c78a604e0b42acd0964bf21df/bench/vldb/crj/rectangle_proof)
reconstructs the factor bags, expected reachability, private meeting
optimum, exact payments and decisions. On these fixtures all four
other policies produced byte-identical full trace, factor and scalar
files. That equality is fixture-specific. A separate audit reconciles
each plan's applied credit policy and the six extra early retirements.
A total of 140 weighted traces and 240 native unit attempts are retained
as normalized receipts and digests.

## Results on the compact YAGO graph

This is a local, small-graph experiment. It tests large implicit
products in a specific positive-length weighted COUNT operator.
The worker has two separate interfaces, embedded Rust and HTTP.
The [complete table](../bench/results/crj-contact/memory/report.md)
retains each limit, sweep, plan and product. Source, store, cache
budget, question order and worker binaries were fixed across plans.

On the 92-label panel 3,640 of 3,680 requests returned verified typed
answers. All 40 memory failures were the same `zone-01-star` case,
which goes through the ordinary nullable-path fallback. In both
sweeps 81 distinct labels exercised the weighted operator. Relative
to Compact, Reclaim had a median peak-reservation ratio of 1.0000,
Stream 1.3468 and Trim 1.5382. No matched label needed more charged
bytes with Trim. Saturate increased the charge on nine labels per
sweep, with worst Compact/Saturate ratio 0.9984. Only `sibling-11`
closed a column early, saving three of 510 explicit visits per sweep.

All 320 degree-product requests at 128 MiB succeeded. Of the 320 at
64 MiB, 280 succeeded and 40 returned a memory limit. There were no
timeouts. Each plan accounted for 64 attempts per limit. The 64 MiB
completion counts were 48 for Compact, 56 for Reclaim, 48 for Stream,
64 for Trim and 64 for Saturate. All completed weighted controls agree
on the entire ordered digest of paid events per product and sweep.
The two pressure cases explain the interaction.

* `subClassOf-out-out` has 17,656,297,129 potential keys and a
  weighted count of 2,760,331. At 64 MiB, Compact and Reclaim both
  stopped after 262,144 events in the opening phase. No column could
  be reclaimed yet. In a row sweep Stream passed the opening, then
  stopped after 2,423,981 events. Combining the two in Trim finished
  with 7,103,362 events and 165,228 explicit calls. At 128 MiB, the
  row-sweep peak charge was 99,417,144 bytes for Compact and Stream,
  63,530,384 for Reclaim and 47,816,504 for Trim.
* `subClassOf-out-in` has 5,412,080,210 potential keys and a count
  of 148,806,264. Reclaim alone sufficed at 64 MiB. At 128 MiB,
  Compact and Stream needed 76,292,976 bytes, Reclaim 39,873,968
  and Trim 24,912,752 for the row sweep. Saturate saved 39 of
  294,535 explicit calls at the cost of 162,920 more bytes. It made
  253,766 failed suffix checks to secure this single early closure.

At 128 MiB the embedded row-sweep worker high-water mark across the
16 requests fell from 318,898,176 bytes for Compact to 64,356,352 for
Trim. The corresponding HTTP workers used 323,371,008 and 76,742,656
bytes. The 64 MiB run had different successful request sets, so its
RSS readings are less directly comparable. Worker RSS includes memory
outside the charged budget. A refusal can also occur before the last
admitted allocation reaches the limit.

Timings remain exploratory. For example, the 128 MiB HTTP column
median rose from 16.288 to 17.033 ms with Trim, while its maximum fell
from 2,053.672 to 1,593.055 ms. With only 16 values the reported p95
and p99 are both the maximum. The plans ran sequentially with shared
caches. The 64 MiB schedule used two consecutive halves and the
128 MiB schedule ran in one pass. The acquisition order, small
samples, instrumentation and unreserved CPU preclude a general
latency conclusion. None of these runs establishes billion-triple
behaviour or the proportion of eligible WDBench queries.


## Reproduction

The [request tables and checksums](../bench/results/crj-contact/memory/report.md)
include diagnostic clocks and all attempts. The CI replay uses Python
3.11 or newer and downloads nothing.

```sh
c=bench/vldb/crj
p=bench/results/crj-contact/memory
python3 -B -m unittest discover -s "$c" -p 'test_contact_memory.py'
python3 -B "$c/contact_memory_report.py" "$p" | cmp - "$p/report.md"
```

For fresh captures use a clean native checkout `SRC` at
`f2f824bd10980184544131a195ef94947328e865`, preserved on
`codex/vldb-contact-reclaim-measured`. Use a different checkout
`ORACLE` at `b2f3e2401ad5318c78a604e0b42acd0964bf21df` or extract
both `bench/vldb/crj/oracle` and `bench/vldb/crj/rectangle_proof`
from it. Set `WORK` to a fresh absolute directory and `TOOLS` to
the absolute `bench/vldb/crj` directory on the evidence checkout.
Build the ordinary test executables with the locked toolchain.

```sh
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0
export CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0
(
    cd "$SRC"
    for layout in control ordered limited; do
        if [ "$layout" = control ]; then
            unset TL_CRJ_FRONTIER
            export TL_CRJ_FRAME=control
        else
            export TL_CRJ_FRONTIER="$layout" TL_CRJ_FRAME=carry
        fi
        TL_CRJ_FRAME_ORDER=1 cargo +1.100.0 test --locked -p triplelight-exec --lib -- \
            path::crj::rectangle::tests::contact::reclaim:: --test-threads 1 --nocapture \
            > "$WORK/$layout.log" 2>&1
    done
    unset TL_CRJ_FRAME TL_CRJ_FRONTIER
    cargo +1.100.0 test --locked --features server,async --test query paths::weighted::
)
python3 -B "$TOOLS/contact_memory_units.py" "$WORK/units.json.gz" --capture \
    "$WORK/control.log" "$WORK/ordered.log" "$WORK/limited.log"
```

For the weighted replay set `QUERY` to the query test executable in
the final Cargo line, `PROFILE` to its debug profile root containing
`deps` and `LIBRARY` to the matching native library. All three paths
must be absolute. Use the oracle's capture function directly so each
new policy is supplied to the test.

```sh
export SRC WORK QUERY PROFILE LIBRARY
(
    cd "$ORACLE"
    python3 -B - <<'PY'
import os
from pathlib import Path
from bench.vldb.crj.rectangle_proof.capture_weighted import capture
src, work, query, profile, library = (
    Path(os.environ[k]) for k in ("SRC","WORK","QUERY","PROFILE","LIBRARY")
)
for mode in ("compact","reclaim","stream","trim","saturate"):
    capture(src, work/mode, query, profile, library, "contact-"+mode)
PY
    python3 -B -m bench.vldb.crj.rectangle_proof.contact_traces "$WORK/compact" \
        --policy compact > "$WORK/oracle.json"
)
python3 -B "$TOOLS/contact_memory_weighted.py" "$WORK/weighted.json.gz" --capture \
    "$WORK/oracle.json" "$WORK/compact" "$WORK/reclaim" "$WORK/stream" \
    "$WORK/trim" "$WORK/saturate"
```

For the real graph follow the [compact YAGO build procedure](crj-contact-yago.md#reproduction)
through the input and worker preparation steps using the new `SRC`.
Retain the original 299,694-triple store, the byte-identical input
manifests and a private store copy. Keep the downloaded data and all
raw preparation files private. The source is [YAGO 4.5](https://yago-knowledge.org/downloads/yago-4-5)
by the YAGO team at Télécom Paris, under
[CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).
See [Suchanek et al., SIGIR 2024](https://doi.org/10.1145/3626772.3657876).

```sh
mkdir "$WORK/residency"
for stage in classes 64 128; do
    if [ "$stage" = classes ]; then
        set -- classes "$WORK/residency"
    else
        set -- capture "$WORK/residency" --cap "$stage"
    fi
    python3 -B "$TOOLS/contact_memory.py" "$@" \
        --release "$WORK/release" --inputs "$WORK/inputs"
done
python3 -B "$TOOLS/contact_memory.py" verify "$WORK/residency"
```

Each real-graph degree arm runs in a new Python interpreter and
launches only the native worker. We read `RUSAGE_CHILDREN` after
that worker and any replacements exit. Linux returns KiB and Darwin
bytes. The receipt stores both the raw value and bytes. This is
a per-worker high-water mark across the 16 requests, with the
database, runtime and startup included. The path charge measures
governed data structures only. Its scope excludes worker startup,
cache contents, trace formatting, allocator overhead and stack space.
The two measurements must stay separate. The scripts preserve the
first and second call per label. No CPU reservation or filesystem
cache eviction was performed, so these are diagnostic timings.

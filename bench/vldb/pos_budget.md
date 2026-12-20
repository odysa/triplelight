# Assigning shared POS frames under a donor read budget

A POS cache miss always fetches its local payload. An inline frame
requires no additional reads. A reference, partial donor or coalesced
subject interval adds one. Two separate nonempty subject intervals add
two. An empty interval needs no read. Here a read denotes one application
request, independent of OS page residency or physical disk transfers.

## Verified menu

[The export test](../../crates/triplelight-storage/src/disk_index/price_bench.rs)
replays the stratified POS sample. Set `TL_POS_REPLAY_DIR` to a new path
to export both compact OSP files, their original block ranks and all POS
candidate payloads. The production price pruning is bypassed. The test
checks each representation with and without combining adjacent reads.
The [independent reader](pos_options.py) decodes the original V5 POS and
OSP rows, checks the two compact OSP copies, verifies the applicable
choices using original endpoints, and reconstructs the result and
request costs of each candidate. These are sampled frames. No complete
alternative WDBench index is built by this experiment.

```sh
TL_FRAME_DIR="$WD" TL_POS_REPLAY_DIR="$WORK/wd" \
  cargo test --release --locked -p triplelight-storage --lib \
  disk_index::price_bench::projected_pos_prices -- --exact --ignored --nocapture
python3 bench/vldb/pos_options.py "$WD" "$WORK/wd" --label wd \
  --receipt "$WORK/wd.json" > "$WORK/wd.csv"
```

Repeat for `lubm` and `bsbm` and concatenate the three CSV files with
a single header. Alternatively use the already verified public cost table.
The next command checks all historical choices and recomputes both
the price and hard-cap results in a fresh output directory.

```sh
D=docs/adaptive-frames-v1
python3 bench/vldb/pos_pareto.py "$D/pos-options.csv.gz" "$WORK/results" \
  --history "$D/price-sample.csv.gz" "$D/sliced-prices.csv.gz"
```

## Price and objective

For stored POS bytes `s`, extra OSP bytes `b`, extra calls `c`,
expected POS cache misses per thousand frames `r` and byte-equivalent
price per call `p`, the scaled objective is

```text
1000 s + r (s + b + p c).
```

The price experiment compares the original layout without coalescing,
that fixed layout with a coalescing limit equal to the price, a newly
priced layout without coalescing, and joint layout and coalescing choice.
For two nonempty intervals separated by a gap of g bytes, coalescing
saves one call at the cost of g additional requested bytes. A strictly
positive read rate makes this cheaper precisely when g < p. At equality
the joint plan prefers fewer requested bytes. The runtime threshold
accepts equality. Neither setting has been calibrated to device latency.

The hard-cap experiment fixes p at zero and limits the sum of calls across
one miss per sampled frame to K. This model permits different call counts
per frame. It ignores cache reuse between frames, query frequency skew,
page faults, CPU costs, concurrency and the build cost of extra candidates.
The cap constrains a complete logical scan from an empty decoded cache.
It cannot bound arbitrary repeated or partial query traces.

## Exact offline reference

For frame i let f(i,j) be its lowest cost using at most j calls. The local
frame is always feasible. Its two nonnegative incremental benefits are
a = f(i,0) − f(i,1) and b = f(i,1) − f(i,2). A frame receiving an unused
slot can still choose a cheaper plan using fewer calls. This padding
turns a cap K into exactly K assigned slots.

For a ≥ b, sort the individual increments by decreasing value. Stable
ties keep each frame's prerequisite first. The optimal benefit D(d) for
d slots in these frames is their prefix sum, hence concave.

For a < b, an optimum cannot assign just one slot each to two such frames.
If the first has the larger a, its b exceeds the other's a. Moving the
other slot to complete the first improves the benefit. Sort these frames
by decreasing a+b, with S(k) the sum for the first k. Their best benefit
E(2k) is S(k). For 2k+1 slots, choose exactly one partial frame.
Either it lies outside the first k or a frame among the first k+1 is
downgraded. Therefore

```text
E(2k+1) = max(S(k) + max_{i>k} a_i, S(k+1) − min_{i≤k+1} b_i).
```

Suffix maxima and prefix minima give all values and witnesses in linear
time after sorting. To combine the groups maximize D(K−j)+E(j) over
feasible j. For j' > j the difference D(K−j')−D(K−j) is nondecreasing
in K by concavity, so the smallest maximizing j is nondecreasing.
[The reference implementation](pos_budget.py) searches at the middle
capacity, then recurses on the two ranges with the optimizer as an
endpoint. Each recursion depth examines O(n) candidates. The total
cost is O(n log n) time and O(n) space for every cap and O(n) time to
materialize a selected plan. [The second implementation](pos_pareto.py)
uses ordinary quadratic multiple-choice dynamic programming directly on
the uncompressed list of candidate costs.

## Scalar prices and integer gaps

For each a < b replace the two gains by two copies of their mean. The
top K relaxed increments give an upper bound on achievable gain. Order
ties to keep equal copies adjacent. At most one pair is split. When
there is a split, selecting that frame's actual first gain instead loses
(b−a)/2. The gap to the exact optimum is therefore between zero and
max(0, max_i (b_i−a_i)/2). The relaxation is the concave envelope.
Between consecutive complete selections any split lies on the segment
joining its two integer neighbors at K−1 and K+1. A strict gap means
the exact value at K cannot be supported by a single linear charge per
call. This does not imply a large practical loss.

This is a small-weight multiple-choice knapsack instance. Linear
relaxations have a long history, including [Dyer's 1984 algorithm](https://doi.org/10.1007/BF02591729)
and [Zemel's 1984 algorithm](https://doi.org/10.1016/0020-0190%2884%2990014-0).
Concave convolution and more general knapsack optimizations are established
techniques. See [Axiotis and Tzamos, ICALP 2019](https://drops.dagstuhl.de/entities/document/10.4230/LIPIcs.ICALP.2019.19).
Here the application is the bounded request structure of actual shared
permutation encodings. We make no priority claim for general allocation
or convolution algorithms.

## Exact selection for one cap during ingestion

`TL_SHARED_POS=cap` enables an experimental writer with a fixed request
plan. `TL_POS_READS_PER_K` is r above, an unsigned 32-bit integer.
`TL_POS_CALLS_PER_K` is an integer from 0 through 2,000. Each setting
defaults to 1,000 when omitted in this mode. The writer sets
K = floor(n × calls_per_k / 1,000) for n POS frames. The cap counts extra
OSP requests. Reading the n POS payloads is common to every layout.
Version RDFPOS09 uses V5 lanes and RDFPOS10 uses adaptive lanes. The
existing transposition memory guard can decline the projection and build
an ordinary POS index. Always check the actual index magic.

```sh
TL_SHARED_POS=cap TL_ADAPTIVE=all TL_POS_READS_PER_K=1000 TL_POS_CALLS_PER_K=500 \
  target/release/triplelight build-disk "$INPUT" "$STORE" --build-external \
  --parallel-load=1 --build-memory-mb=64
target/release/triplelight verify "$STORE"
python3 bench/vldb/verify_frames.py "$V5" "$STORE"
python3 bench/vldb/pos_cap_check.py "$STORE" --rate 1000 --calls-per-k 500 \
  --probe target/release/examples/pos_projection_probe
```

The last command checks the predicted cold-frame request count and byte
cost under three runtime gap settings. Each process scans twice. The second
pass is warm only to the extent that the decoded cache holds the data.
OS pages are uncontrolled. With at most 1,024 frames, also supply
`--label NAME --options FILE.csv` using the export above for the full
quadratic optimality check. The descriptor audit alone cannot certify the
correct rows. Keep the native verify and independent decode in the protocol.

### Architecture

```mermaid
flowchart TD
  subgraph Before
    O1[OSP scan] --> S1[Scatter using PSO boundaries]
    S1 --> P1[Select one frame at its local byte price]
    P1 --> F1[Write POS and 36-byte directory entries]
    F1 --> R1[Runtime may combine two reads]
  end
  subgraph Capped
    O2[First OSP scan] --> S2[Same scatter]
    S2 --> P2[Price all legal frame and request options]
    P2 --> D2[Store gains and choices in future directory]
    D2 --> H[Four radix passes and exact boundary repair]
    O3[Second OSP scan] --> S3[Replay scatter in completion order]
    S3 --> C[Recreate chosen frame]
    H --> C
    C --> F2[Write POS and replace each record with its directory entry]
    F2 --> R2[Read the persisted ranges]
  end
```

The immutable OSP stream, predicate boundaries and within-frame offsets
determine the exact completion order. The second scan checks the stored
logical frame number before reusing each directory slot. A mandatory
merged subject request has marker 252. It requires two nonempty,
nonoverlapping ranges whose covering interval fits within two maximum
OSP frames. Marker 253 keeps separate requests. The capped reader ignores
`TL_POS_COALESCE_BYTES` for both markers. Each consumed range retains its
individual checksum. Intervening padding is never decoded. Full store
verification still checks the source frames independently.

### Optimality of the boundary repair

The [writer's allocator](../../crates/triplelight-storage/src/disk_index/balance/calls.rs)
selects one K without sorting. Let a decreasing frame have a ≥ b and an
increasing frame have a < b. As above, replace increasing pairs by two
copies of their mean and take the K largest relaxed gains, keeping both
copies adjacent on ties. Decreasing frames retain their prerequisite
order. When no increasing pair is split, the chosen solution attains the
relaxed upper bound.

Suppose the cut splits increasing pair j. Write p = (a_j + b_j)/2.
Remove that one slot to obtain a reference solution with d decreasing
slots and t complete increasing pairs, so d + 2t = K − 1. Selected units
have relaxed value at least p and unused units have value at most p.
Pair j can supply the next complete pair of value 2p. All bounds include
ties. We distinguish the two possible forms of an optimum.

* **No partial increasing pair.** For a fixed count k of complete pairs,
  the top k pair sums and the top K − 2k decreasing slots are optimal.
  If k < t, exchange two extra decreasing slots of value at most p each
  for the next pair of value at least 2p. If k > t + 1, exchange the
  least valuable extra pair of value at most 2p for the next two
  decreasing slots of value at least p each. Repeating these exchanges
  leaves only k = t or k = t + 1. The best gain over the reference is
  the next decreasing slot or 2p minus the last selected decreasing slot.
* **One partial increasing pair h.** Two partial increasing pairs cannot
  be optimal by the earlier transfer argument. If h was unused in the
  reference, reserving it for one slot keeps the reference feasible and
  optimal for the other K − 1 slots. This yields the best unused a_h,
  including a_j. If h was among the t selected pairs, replace it with j.
  That restores the relaxed optimum for the remaining K − 1 slots because
  j supplies two units at p and every other available unit is worth at
  most p. The gain is 2p − b_h. Minimize b_h among the t selected pairs.

Ignore unavailable exchanges and take the largest gain. The result differs
from the initial rounded plan in at most two frame allowances. This proves
exact optimality for this action menu and objective, including zero gains
and equivalent plans that consume fewer physical requests than assigned.
The argument uses the two-slot limit. For example, it supplies no bound for
a family of three-source descriptors or a shared cache across frames.

### Resource accounting

Double each slope to avoid fractions. One local frame is at most 6,171
bytes, so even 2 × (1,000 + 2³² − 1) × 6,171 fits in 46 bits. Four 12-bit
radix digits suffice. At each digit, count values with the winning prefix
in a reusable 4,096-bin histogram, scan bins descending, and carry the
remaining rank inside the selected bin. Finally use completion order to
break ties, tracking the four repair extrema and one split. The selector
takes O(n) time and 32,768 histogram bytes plus constant state. K = 0 and
K = 2n bypass the histogram.

This bound applies to extra selection workspace. The standard 36n-byte
directory remains live throughout, with a restart rank per predicate in
the routing table. The first scan constructs temporary candidate payloads
for one frame at a time and discards them. There is no candidate spool.
The second OSP scan repeats the transposition and encodes the selected
payload. This CPU and I/O cost can outweigh the request savings.

### Independent replay and memory control

Build the release library test executable and pass its path to
[pos_allocator.py](pos_allocator.py). The first command reports the
executable path. The script reconstructs marginal gains and independently
checks the complete optimum curve from the original action menu with
quadratic dynamic programming. It compares every Rust assignment against
that curve. The memory panel repeats the WDBench adaptive sample in the
given order to fill a directory, then compares a process that only
initializes the directory against one that also selects K = n. The last
size uses the frame count of a 1,253,567,798-triple index. Repetition
isolates workspace scaling. It cannot estimate the gain distribution or
latency of a complete WDBench ingestion.

```sh
cargo test --release --locked -p triplelight-storage --lib --no-run
python3 bench/vldb/pos_allocator.py "$TEST_EXECUTABLE" \
  docs/adaptive-frames-v1/pos-options.csv.gz > "$WORK/allocations.jsonl"
```

## Pricing without packing the candidates

In the capped writer only, set `TL_POS_PROFILE=measure` for an experimental
first pass. The existing `full` profile remains the default. Both paths
use the same allocator and the same second-pass emitter. The measured
profile avoids generating unselected payload bytes and checksums.

```mermaid
flowchart TD
  subgraph Full
    F[Frame and OSP endpoints] --> L[Encode local and donor alternatives]
    L --> E[Pack slice, bitmap and CRCs]
    E --> V[Read prices from generated payloads]
  end
  subgraph Measure
    M[Frame and OSP endpoints] --> S[Price local lanes and whole reference]
    S --> B[Count source intervals, restarts and object bytes]
    B --> P[Reject dominated endpoint choices]
    P --> C[Measure remaining residual lanes]
  end
  V --> G[Same two gains and three action tags]
  C --> G
  G --> H[Exact selection and OSP replay]
```

**Local size.** A constant-predicate POS frame has zero bits in its first
lane. The other two lanes use the same adaptive decisions, including
dictionary capacity, restart widths, rounded body lengths and the V5
tie rule, with packing disabled at compile time. A sorted constant
lane needs no body. With V5, when the high tag bits agree, rotation only
shifts a span left and cannot improve the width. Otherwise both widths
are computed explicitly. Mixed-predicate references take the full path.
For a single feasible inline representation the gain vector is identically
zero, so even its absolute price is unnecessary.

**Slice size.** The source interval is fixed by the first OSP rank and
span. Its descriptors and the materializing writer share the exact
packed ranges and restart subranges. Each range excludes a restart at
its first row, whose value is represented by the descriptor base. A
second descriptor adds 24 bytes. Each interior reset adds nine, and an
interrupted selection adds ceil(span / 8) mask bytes. A nonconstant object
adds its eight-byte base and its packed lane. A dictionary object would
require a separate representation and is rejected by both paths. Count
nonempty packed extents for the separate request alternative. For a
merged read count one request and include every byte from the first
nonempty start to the second end.

**Dominance.** A borrowed prefix or suffix uses exactly one request.
Its residual costs at least 27 bytes of header plus 17 bytes of trailer.
For m > 1 distinct residual tuples, the object and subject bodies together
require at least ceil(m / 8) bytes. Any positive-width lane supplies that
bound. If both widths vanish, the tuple can change only at restarts, which
need at least 9(m − 1) bytes. The predicate is constant and the input keys
are sorted and unique. This lower bound would need revisiting for future
codecs with different zero-width semantics.

Price the lower bound with the donor's exact request size. If it cannot
improve the one-call optimum, it cannot improve the more permissive
two-call optimum. For equal prices use the original source byte and
action-order tie breakers, keeping comparisons identical when the
slice is examined before an endpoint. The two-call ordinary slice
dominates its merged alternative at allowance two, since it includes
no gap bytes and wins ties. Thus a merged action only needs evaluation
for allowance one, when both ranges are nonempty.

### Price replay

For each source store from the earlier sample panel, set
`TL_POS_PROFILE_REPLAY` to a fresh output file. This compares both
36-byte records directly at all six ordinary rates and the maximum
u32 rate. The four adjacent head-to-head comparisons use ABBA then BAAB
order with the same decoded input. The clock starts after preparing
the endpoints. These timings isolate the choice computation and exclude
the second OSP scan, disk and query costs.

```sh
TL_FRAME_DIR="$WD" TL_POS_PROFILE_REPLAY="$WORK/wd.csv" \
  cargo test --release --locked -p triplelight-storage --lib \
  disk_index::price_bench::projected_pos_prices -- --exact --ignored --nocapture
```

Repeat with the LUBM and BSBM stores. Prepend a `suite` field of `wd`,
`lubm` or `bsbm` and keep a single header in the combined CSV. The
[checker](pos_profile_check.py) reconstructs both gains and all three
winning action tags directly from the independent menu tables. It
checks their packed CRC against each measured record and validates
coverage. The Rust comparison separately tests full byte equality.

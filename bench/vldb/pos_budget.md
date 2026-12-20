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

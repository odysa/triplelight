# A sign index in spent multiplicity words

During [signed replay](crj-sign-prefix.md), the first scan chooses which
occurrence chains to mark. The second scan reads every verdict again.
Can replay make a complete decision while reading each verdict just once?
Two experiments reuse the dead multiplicities in a borrowed endpoint
column. Both are opt-in. The default path is unchanged.

## Representation and invariants

```text
Before
    immutable proof directory ----> sign scan over k labels
             |                          |
             +----> scan D verdicts <----+
                             |
                      mark occurrences -> compact

After
    immutable proof directory ----> scan k and reuse dead weights
             |                         /                       |
             |              selected labels only               |
             +----> unchecked suffix and any list overlap <----+
                             |
                      mark occurrences -> compact

    target high words in the bitmap experiment

    [ k div 32 complete sign chunks ][ unused ][ ceil(N/32) row masks ]
    [         low words remain occurrence heads throughout marking    ]
```

The [borrowed row](../crates/triplelight-exec/src/path/crj/rows/slot.rs)
holds the ordinal and previous occurrence in the source cell. The low
word of the target at row `d` is the one-based head of label `d`.
The high word initially holds its multiplicity. Each inspected label
is checked against the immutable proof directory. Its multiplicity
can then be overwritten. This does not change traversal, proof order,
or the rows the query must retain.

* **Lists** replace each consumed count with a backwards link to the
  preceding inspected label of the same sign. Two local heads allow
  either sign to be enumerated after inspection. No link may occupy a
  row-mask word. Any overlapping label is checked again in the suffix.
* **Bitmap** accumulates one verdict per bit. Every group of 32 writes
  its word to the front of the target column. A partial final word
  stays in a register-sized scalar. Enumeration visits the selected
  bits in increasing label order. Inverting a chunk masks out padding.

Let `N` be the row count, `D` the number of labels, `C=ceil(N/32)`
and `k≤D` the number inspected. A full bitmap word `j` is stored only
after inspecting label `32j+31`, so it cannot replace an unread weight.
There are `W=floor(k/32)` such words. Since
`W+C≤floor(N/32)+ceil(N/32)≤N`, clearing the tail for row masks cannot
destroy any of them. The case `N=1` uses only the partial scalar. The
lists index the first `H=min(k,N−C)` labels. Bitmap coverage is `H=k`.
No extra tape is allocated.

The suffix loop covers exactly `[H,D)`. Every verdict in `[0,H)` was
already checked while constructing the index. Hence every verdict is
validated even if no row needs marking. A missing proof refuses the
batch before any move. The loan restores both original endpoints using
the source ordinal and stable proof directory. Neither index is needed
for rollback. Cancellation before commit and cancellation while
discarding a rejected suffix have the same behavior as linked replay.

## Bounds and costs

Let `M` be the smaller of the accepted and rejected masses. All indexed
arms mark exactly `M` occurrences, using positive ties. A selected
label has the sign being marked. Write `J` for the total number of such
labels and `L` for the number in the indexed region. For nonempty input

```text
J ≤ min(D−1,M)
L ≤ min(H,k−1,M)
verdict lookups = k + D − H
```

Each selected label owns at least one occurrence. Some label among
the first `k` must have the opposite sign, since a full or exact-prefix
decision requires a witness to the heavier sign, or to the negative
side in a tie. These bounds are tight. For `m` positive singletons
followed by one label of weight `−m`, `k=m+1` and `J=L=M=m` whenever
all selected labels fit in the index. For a list the number of repeated
verdict checks `k−H` is at most `C`. The bitmap performs exactly `D`
lookups. Within the immutable-verdict model, returning the exact bag
requires inspecting all `D` independent signs at least once. Changing
an unread sign would change at least one output multiplicity.

For the same sign rule, let `R` be the number of multiplicity reads.
The full control reads just the positive weights. Exact prefix reads
each of the `k` weights. Count each source or target cell read and write
separately, even when a compiler could combine them. Count a verdict
lookup as one. The post-proof model through marking is

```text
common = R + J + 3M + 2C
scan   = common + D + k
list   = common + D + k − H + 2H
bitmap = common + D + 3 floor(k/32)
```

Each selected label needs one head load. Each marked row reads its
previous occurrence and updates one mask with a read and a write.
Clearing a mask preserves its low word. Each index write likewise
preserves a low word. Lists obtain the next link from the selected
head load. Each complete bitmap word needs one further read.
Consequently the bitmap saves `k−3 floor(k/32)≥29k/32` logical accesses
against its matching scan. The list saves `H` verdicts and adds `H`
net accesses. This is a count of source-level operands. It excludes
arithmetic, branches, row headers, cache effects, grouping, proof,
compaction and dropping rows. It does not imply lower elapsed time.

The [model](../bench/vldb/crj/postings/sign_index.py) verifies both
comparisons on all 59,048 nonempty signed compositions through ten
rows. The list has a larger count in 59,046 of them, with two ties for
single-row inputs. This range only exercises a partial bitmap. Tests
for shapes from 31 to 4,097 rows cover full words, positive ties,
coincident mask and occurrence heads, missing proofs and cancellation.
The 32-row alternating example costs 146 logical accesses for the
full scan, 177 for lists and 117 for the bitmap.

## Factorial diagnostic

The panel uses the same [nine planted bags](crj-sign-prefix.md) as the
prefix study and width four throughout. The matching controls are
`minority4` and `minority-exact4`. Each has `-list` and `-bitmap`
variants, for example `minority-bitmap-exact4`. `linked4` always marks
the positive side. An order audit precedes seven cyclic arm orders
and their mirrors. Each arm starts a new worker per block. The
projection checks every typed bag, ordered response, traversal count,
reservation peak, side, label and occurrence count, and audit digest.

The [audit](../bench/results/crj-posting-oracle/sign-index/report.json)
verifies **945 of 945** [attempts](../bench/results/crj-posting-oracle/sign-index/runs.jsonl)
including 63 order audits. Each case has identical ordered responses,
traversal counts and reservation peaks across arms. Counting each case
once gives the following totals. The projected marked-label, occurrence,
index coverage and word counts are checked against the independent model.
Verdict lookups and logical totals are derived from that model.

| Policy | Verdict lookups | Marked labels | Marked rows | Index words written | Logical total |
|---|---:|---:|---:|---:|---:|
| Linked | 19,465 | 9,220 | 18,773 | 0 | 87,308 |
| Full | 38,930 | 7,170 | 10,581 | 0 | 89,367 |
| Full list | 19,977 | 7,170 | 10,581 | 18,953 | 108,320 |
| Full bitmap | 19,465 | 7,170 | 10,581 | 608 | 71,726 |
| Exact prefix | 32,787 | 7,170 | 10,581 | 0 | 87,326 |
| Exact list | 19,721 | 7,170 | 10,581 | 13,066 | 100,392 |
| Exact bitmap | 19,465 | 7,170 | 10,581 | 416 | 75,252 |

The exact-prefix bitmap writes fewer words but consumes 13,322 weights,
against 9,220 for the full bitmap. On this mix the full bitmap has the
lowest logical total. Lists reduce repeated verdict checks at the cost
of many more updates. These equally weighted cases say nothing about
their prevalence in user queries.

### Shared-host clocks

Each cell contains the median replay / median retention in nanoseconds,
over 14 diagnostic blocks. Retention starts after selection and marking.
It includes restoring kept cells, stable movement and dropping rejected
row buffers. The artifact also preserves every group, sign, marking,
filter and embedded ID clock. Cache state and other machine activity
were uncontrolled. These observations do not establish a throughput
gain or a decision rule for enabling a policy.

| Case | Linked | Full | Full list | Full bitmap | Exact prefix | Exact list | Exact bitmap |
|---|---:|---:|---:|---:|---:|---:|---:|
| alternating | 14104.5 / 27063 | 19583 / 26874.5 | 23729 / 26958.5 | 16374.5 / 27250 | 20791.5 / 27062 | 26208.5 / 26812.5 | 18083.5 / 27146 |
| clustered | 12874.5 / 25375 | 18270.5 / 25500.5 | 23125 / 25291 | 15396 / 25687.5 | 20562.5 / 25270.5 | 25437.5 / 25229.5 | 17208 / 25562.5 |
| yes-first | 16770.5 / 18770.5 | 7146 / 19374.5 | 8604.5 / 19145.5 | 6000 / 19250 | 6249.5 / 19125 | 6354 / 19167 | 6375 / 19396 |
| late | 16312.5 / 19083 | 6896 / 19250 | 8333.5 / 19604.5 | 5875 / 19437 | 8062.5 / 19479.5 | 9750 / 19729.5 | 6479.5 / 19708.5 |
| no-first | 6083.5 / 30395.5 | 7208 / 30520.5 | 9271 / 30458 | 6229 / 30395.5 | 6062.5 / 30313 | 6209 / 30417 | 6187.5 / 30208.5 |
| all | 21187 / 14583.5 | 10854.5 / 14895.5 | 11729.5 / 15000 | 10645.5 / 14938 | 8646.5 / 14875 | 9104 / 15166 | 8250 / 14854.5 |
| none | 4479.5 / 36291.5 | 7209 / 36229 | 8750 / 36208 | 7000 / 36354.5 | 9229.5 / 36229.5 | 9083.5 / 36042 | 8458.5 / 35999.5 |
| tie | 10812.5 / 24187.5 | 11104.5 / 24166.5 | 11228.5 / 24187.5 | 11479.5 / 24333.5 | 11166.5 / 24209 | 11437.5 / 24145.5 | 11229.5 / 24271 |
| tight | 7521 / 28062.5 | 7666.5 / 28104 | 7979.5 / 28250 | 7979 / 28041.5 | 7812.5 / 28166.5 | 7750.5 / 28000 | 7729.5 / 28208.5 |

Full bitmap replay has a lower median than full scanning in seven
cases. It loses on `tie` and `tight`, each with only three labels.
Full list replay loses in all nine cases. On `none`, positive-only
marking avoids both sign selection and occurrence visits. Retention's
median exceeds replay's in 61 of 63 cells. This makes the cost of
restoring and releasing rows a separate problem even if lookup work
were eliminated.

## Locality evidence and limits

The first hardware probe failed. The process-only `xctrace` CPU
Counters template on this host reported bottleneck categories without
a usable cache-miss counter. It ended at its 20-second time limit with
exit code 54. Of 32 announced answers, 26 had three extra line feeds,
five were framed correctly in isolation, and the last was truncated.
Resynchronizing after the fact recovers 31 expected bags. The entire
[pilot](../bench/results/crj-posting-oracle/sign-index/counter-pilot.json)
is excluded. No hardware miss rate is reported.

The [manual experiment](../crates/triplelight-exec/src/path/crj/rows/slot/locality.rs)
keeps the same grouped rows, allocation addresses and immutable verdicts
for every arm. A 4,096-row alternating case and a clustered case have
one label per row. A third case interleaves a repeated positive with
negative singletons. Each uses both four- and 64-column rows. After
every measured selection and marking, the worker checks every mask
bit against the planted signs. At the end it checks both restored
endpoints. The clocks exclude grouping, proof, compaction and output.

The prewalk treatment touches each row's two endpoints and every
verdict immediately before timing. The stream treatment follows the
same prewalk with a line-stride read through 16 MiB of unrelated data.
This perturbs locality without certifying eviction. The two treatments
alternate order. Only the equality classes of occupied 128-byte virtual
lines leave the process. The [simulator](../bench/vldb/crj/postings/index_locality.py)
models both boundary lines of each row header, then the referenced cell,
in source order. It counts logical operands independently and checks
them against the formula. It simulates fully associative LRU on the
resulting references from an empty state and then repeats the trace
with the resident set intact. The two LRU passes are independent of
the two timed treatments. Compiler load reuse, physical aliasing, cache
associativity, prefetch, hardware contention and operating system
effects are outside this model.

All 1,176 [mask checks and clock samples](../bench/results/crj-posting-oracle/sign-index/locality.json)
passed. The [projection](../bench/results/crj-posting-oracle/sign-index/locality-report.json)
retains all seven arms and three modeled capacities. The table
compares full and full bitmap. The LRU columns show first / second
pass misses at 128 KiB. The clocks show prewalk / stream medians in
nanoseconds. They are shared-host diagnostics.

| Shape | Columns | Full LRU | Bitmap LRU | Full clocks | Bitmap clocks |
|---|---:|---:|---:|---:|---:|
| Alternating | 4 | 5,135 / 5,135 | 4,386 / 4,356 | 14,271 / 15,750 | 13,063 / 13,729 |
| Alternating | 64 | 9,391 / 9,391 | 8,854 / 8,838 | 15,083 / 24,917 | 13,750 / 25,000 |
| Clustered | 4 | 3,389 / 3,389 | 2,608 / 2,358 | 14,583 / 15,187.5 | 12,687 / 13,062.5 |
| Clustered | 64 | 8,661 / 8,661 | 8,065 / 7,974 | 16,500.5 / 25,938 | 14,479 / 25,896 |
| Interleaved | 4 | 2,360 / 2,134 | 2,234 / 2,073 | 5,666.5 / 6,666.5 | 4,854 / 6,125 |
| Interleaved | 64 | 3,518 / 3,412 | 3,388 / 3,325 | 6,250 / 16,020.5 | 5,208 / 12,500 |

On alternating four-column rows the list model predicts only 3,712
first-pass misses, yet the list prewalk median is 21,438 ns. It touches
36,480 modeled line references against 24,624 for bitmap, and each
link depends on the preceding head. On wide alternating rows bitmap
has fewer modeled misses and a slightly higher stream median than full.
At 512 KiB all the four-column traces have zero second-pass misses.
So the predicted result depends on capacity, placement and access
order. None of these counts measures a processor cache miss.

### Test harness boundary

The first structural gate found three leaks in the measured test
controller. It reached into the loan's mode, rows and table. The
published diagnostic retains the original measured revision. The
follow-up narrows the test interface and leaves production execution
unchanged. The controller supplies the trial order, initial verdicts,
expected answers and a read-only prewalk. The loan restores each
trial's weights, changes its private mode, times the actual phases and
checks each result bit before returning counters.

```text
Before    locality controller -> mode, rows and table of the loan
After     locality controller -> seed and rehearse on the loan
                                      |
                                      +-> read-only placement and prewalk
                                      +-> checked mask and counters
```

## Reproduction

Start in a checkout containing the verification scripts. Inherit no
`TL_` or `TRIPLELIGHT_` settings. Use a new private output directory.
The query limit is 128 MiB with spilling, the decoded cache is 1 GiB
and Rayon uses two threads. For a separate controlled Linux diagnostic
the worker accepts `--host gcp-diagnostic` and checks a boot-ID digest.

```sh
revision=d12dae844b80015eb5248bd69be804daba025efb
tmp="$(mktemp -d)"
git worktree add --detach "$tmp/src" "$revision"
export CARGO_TARGET_DIR="$tmp/target" CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
export CARGO_BUILD_JOBS=1 RAYON_NUM_THREADS=2 RUST_TEST_THREADS=2
cargo +1.100.0 build --locked --features server,async --bin triplelight \
    --manifest-path "$tmp/src/Cargo.toml"
cargo +1.100.0 build --release --locked --features runtime-probe --bin wdbench-ids \
    --manifest-path "$tmp/src/bench/vldb/wdbench/Cargo.toml"
python3 -B -m bench.vldb.crj.postings.index_capture \
    "$tmp/target/debug/triplelight" "$tmp/target/release/wdbench-ids" \
    "$tmp/private" --host shared-host --revision "$revision"
python3 -B -m bench.vldb.crj.postings.index_report "$tmp/private/runs.jsonl"
cargo +1.100.0 test --release --locked --manifest-path "$tmp/src/Cargo.toml" \
    -p triplelight-exec --lib \
    path::crj::rows::slot::locality::compare_sign_indexes_on_the_same_allocations \
    -- --exact --ignored --nocapture > "$tmp/local.log"
python3 -B -m bench.vldb.crj.postings.index_locality --project "$tmp/local.log" > "$tmp/map.json"
python3 -B -m bench.vldb.crj.postings.index_locality --input "$tmp/map.json"
```

Replay the published measurements without launching the workers or a
profiler. The [failed pilot projection](../bench/vldb/crj/postings/index_counter.py)
keeps the input hash, binary hash, exit status and all 32 frame sizes.
Raw trace data remain private. That attempt used the earlier prefix
worker, `minority4`, 32 alternating requests and the process-only
CPU Counters template with `--no-prompt --time-limit 20s`.

```sh
python3 -B -m unittest bench.vldb.crj.postings.test_sign_index \
    bench.vldb.crj.postings.test_index_report
python3 -B -m bench.vldb.crj.postings.index_counter
python3 -B -m bench.vldb.crj.postings.sign_index \
    | cmp - bench/results/crj-posting-oracle/sign-index/model.json
python3 -B -m bench.vldb.crj.postings.index_report \
    | cmp - bench/results/crj-posting-oracle/sign-index/report.json
python3 -B -m bench.vldb.crj.postings.index_locality \
    | cmp - bench/results/crj-posting-oracle/sign-index/locality-report.json
```

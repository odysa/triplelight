# The cost of replaying repeated reachability demands

On ten WDBench queries, 27,227,058 rows requested 416,443 distinct
endpoint pairs. The same Boolean answer applies to every occurrence of
a pair, including witnesses with different values in other columns. The
executor must preserve the input order and multiplicity of retained rows.

A dense 32-bit ordinal per row removed the second endpoint lookup.
Splitting ordinals across byte planes cut that storage from 108,908,232 to
63,297,703 bytes across the ten queries. **Both variants raised the tracked
peak on every query** relative to the existing per-row bitmap and second
hash lookup. All 90 worker attempts matched the independent typed answers.
One separate order observer timed out after it reported its counts.

## Execution

The [staged operator](../crates/triplelight-exec/src/path/crj.rs) gives each
first-occurring pair a permanent ordinal in insertion order. The proof
scheduler may decide a later ordinal first. The replay strategy only
changes how the executor remembers which answer each row needs.

```mermaid
flowchart LR
  subgraph Before
    I[Input bag] --> D[Distinct demands]
    D --> S[Staged proofs]
    S --> H[Look up every row by pair]
    H --> B[One bit per row]
    B --> O[Stable retention]
  end
  subgraph After
    A[Input bag] --> T[Distinct demands]
    T --> P[Same staged proofs]
    A --> R[Record ordinal per row]
    P --> V[One bit per demand]
    V --> K[Stable retention]
    R --> K
  end
```

* `plain1` and `plain4` correspond to `solo1` and `solo4` with dense
  `u32` ordinals. Each query reserves the whole tape before grouping.
* `suffix1` and `suffix4` allocate one byte per row initially. At the first
  ordinal requiring another byte, the new plane allocates only the suffix
  beginning at this row. All subsequent ordinals write to every active
  plane, including when reusing a small ordinal.
* The integrated parser also accepts `plain-` or `suffix-` before a
  staged `sink`, `bid` or `cycle` schedule, such as `suffix-bid4-4`.
  The continuation aliases above keep their original short names.
  These controls affect the row filter and require explicit selection
  through `TL_CRJ`. Streaming path producers have different replay rules.

The row at zero-based position \(i\) has distance \(N-i\) from the end.
In a plane of length \(L\), a distance exceeding \(L\) supplies zero.
Otherwise the byte is at position \(L-(N-i)\). Each first occurrence and
every repeated binding is therefore decoded without a per-row offset.
The demand acceptance bitmap costs \(8\lceil D/64\rceil\) bytes for
\(D\) pairs. Constructing it also verifies that every pair has a verdict
before retention can mutate any row. An allocation failure during
grouping, search or bitmap construction abandons the attempt with
the original input intact.

The order of demand registration and the scheduler's inputs are unchanged.
Consequently this transformation leaves the work of a completed deterministic
schedule unchanged. The conclusion does not cover a new memory refusal
or a producer that bypasses the row filter.

[Abadi et al.](https://www.cs.umd.edu/~abadi/papers/abadiicde2007.pdf)
discuss reconstruction from position lists and bitmaps.
[ByteSlice](https://15721.courses.cs.cmu.edu/spring2017/papers/22-vectorization2/p31-feng.pdf)
uses byte-oriented columns for efficient scans and lookups.
[ByteStore](https://arxiv.org/abs/2209.00220) includes a variable byte-slice
layout exploiting skew. These ideas precede this experiment. Here the
quantity controlling allocation is the first row reaching each dense
ordinal boundary in an ephemeral join result.

## An exact range over all orders of a fixed multiset

Let \(N\) count rows and let \(m_1 \ge \cdots \ge m_D > 0\) denote the
pair multiplicities in decreasing order. Write
\(B=(256,65536,16777216)\). For \(b\) in \(B\), let \(t_b\) denote the
zero-based position of the first row introducing the \((b+1)\)-st pair,
or \(N\) when there is no such row. The suffix tape uses exactly

\[
  T=N+\sum_{b \in B}(N-t_b).
\]

For \(b<D\), let \(M_b=\sum_{j=1}^b m_j\). The minimum and maximum
possible tape lengths are

\[
  T_{\min}=N+\sum_{b<D}(N-M_b), \qquad
  T_{\max}=N+\sum_{b<D}(N-b),
\]

where both sums are over active boundaries in \(B\). **Every integer
between these endpoints is attainable.**

**Proof.** Reaching a boundary requires at least \(b\) earlier rows.
Those rows contain exactly \(b\) distinct pairs, so there are at most
\(M_b\) of them. Introducing every pair before repeating any of them
gives \(t_b=b\) simultaneously. Emitting each pair in a contiguous run
in decreasing multiplicity order gives \(t_b=M_b\) simultaneously.

For the intermediate sizes, put \(z_b=t_b-b\), the number of repeated
rows already seen. The active \(z_b\) are nondecreasing and lie between
zero and \(M_b-b\). Conversely, for any vector satisfying those conditions,
introduce pairs in decreasing multiplicity order. Right before introducing
pair \(b+1\), consume previously introduced copies until exactly \(z_b\)
repetitions have been seen. The available supply is \(M_b-b\) and earlier
steps cannot have consumed too many. Complete the stream arbitrarily
after the last crossing. The upper bounds \(M_b-b\) are nondecreasing.
For any target sum of delays from zero to their sum, fill the coordinates
from the last backwards up to their respective bounds. This yields a
nondecreasing feasible vector of the desired sum. Finally
\(T=T_{\max}-\sum_b z_b\). ∎

This is a sensitivity analysis. The measured executor keeps the actual
row order. A physical permutation could affect the first-demand order,
the search schedule, and observable SPARQL behavior. The
[exhaustive check](../bench/vldb/crj/postings/test_ordinal_dispatch.py)
enumerates 5,295 first-occurrence streams through eight rows for miniature
boundaries 1, 2 and 4. Each fixed multiplicity multiset attains exactly
its predicted integer interval.

## Independent measurement

The `observe-order` worker sorts only row indices using the ordinary
observer's \(4N\)-byte reservation. It groups equal pairs, replaces each
index by its group's minimum original index and sorts these minimum
indices. Each new run now supplies one first-occurrence position. The
worker compacts run lengths over the consumed input, sorts the lengths
in decreasing order, and reads three prefix sums from the same allocation.
It publishes only aggregate counts. Its forecast has no dependency on
the tested tape, hash table or scheduler. The observer then returns to
ordinary query execution. On `c2rpqs/143` that execution reached its
60-second limit. The order statistics had already been emitted.
The remaining nine observer answers matched the independent typed bags.

The [observer](../bench/results/crj-posting-oracle/ordinals/observer.json)
found crossings at positions 324 and 653,259 on query 143. With
15,207,731 rows and 413,014 pairs this predicts 44,969,610 bytes.
The feasible range for the same multiplicities is 22,416,721 through
45,557,401 bytes. Across all ten inputs the sums of the respective
extrema are 34,438,486 and 69,526,588 bytes.

| Width-four continuation | Tape total B | Sum of scratch peaks B | Largest tracked peak B | Events | Edges |
| --- | ---: | ---: | ---: | ---: | ---: |
| `solo4` | 0 | 37,732,620 | 765,538,400 | 541,288 | 323,292 |
| `plain4` | 108,908,232 | 143,237,412 | 824,468,356 | 541,288 | 323,292 |
| `suffix4` | 63,297,703 | 97,626,883 | 808,607,042 | 541,288 | 323,292 |

The first two numeric columns add the charges of independent queries.
The third counts the single largest reservation including input storage.
These are internal accounting figures. They exclude allocator overhead
and cannot establish a change in process RSS.

For all 40 indexed measurements, the tracked peak equalled the corresponding
`solo` peak plus \(T-8\lceil N/64\rceil\), with \(T=4N\) for plain replay.
This equality is empirical. The separate demand bitmap is allocated after
scheduling. A different query could peak when that bitmap is allocated.

The [redacted rows](../bench/results/crj-posting-oracle/ordinals/runs.jsonl)
cover nine policies and the same ten WDBench queries on the
1,253,567,798-triple derived graph. Each policy returned 732,075 answer
rows. The [verifier](../bench/vldb/crj/postings/ordinal_dispatch.py)
checks them against the [HDT signatures](../bench/results/crj-reference/independent-v1.json)
and checks the work counters against the [independent scheduling
model](../bench/vldb/crj/postings/sink_dispatch.py). It tests every
allocation against the sorted forecast. Typed bag hashes preserve
multiplicity. Stable order is checked separately by Rust differential
tests, including all directed three-node graphs in both orientations,
nullable and positive closure, duplicate rows and extra payloads.
Local receipts support no latency comparison. The replay timer stops
before retention, which includes ordinal decoding, so isolated replay
times are also unsuitable for that comparison.

## Reproduction

```sh
o=bench.vldb.crj.postings.ordinal_dispatch
r=bench/results/crj-posting-oracle/ordinals
python3 -B -m "$o" report | cmp - "$r/report.json"
python3 -B -m unittest bench.vldb.crj.postings.test_ordinal_dispatch
cargo test --locked -p triplelight-exec --lib path::crj
```

For private recapture, use independent worktrees to build `wdbench-ids`
from `bench/vldb/wdbench/Cargo.toml` with `--locked --release`. Set
`pilot` to the binary from `2ff6a69ced890b21d3d1c9f1f6e54c3b01ab2b25`
and `observer` to the one from `a717702cf6939c4981499698a1f40297b2b86e82`.
Use the [pinned query checkout and store](../bench/vldb/wdbench/README.md)
for `source` and `store` and a fresh private `work` directory. The
capture script checks both hashes. Each policy runs a fresh embedded
worker with two threads, 1,024 MiB each for cache and query memory,
a 60-second limit, and answer caps of 1,000,000 rows and 512 MiB.

```sh
umask 077
python3 -B -m "$o" capture "$source" "$store" "$observer" "$work/order" --observe
python3 -B -m "$o" observe "$observer" "$work/order/probe-observe-order.jsonl" > "$work/order.json"
python3 -B -m "$o" capture "$source" "$store" "$pilot" "$work/bags"
python3 -B -m "$o" project "$pilot" "$work/bags/probe" "$work/order.json" > "$work/bags.jsonl"
```

Input and binary digests identify each capture. Recompilation, logging
times and timeouts may change them. The published verifier checks
counter identities and complete answers independently of elapsed time.

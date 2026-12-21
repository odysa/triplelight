# Selecting bound path keys before a join

## Operator contract

The opt-in setting `TL_CRJ_SELECT=bound` applies a unary membership
test to a bound column of a basic graph pattern (BGP). Read the setting
once per process. Missing and unrecognized settings retain the original
execution. The switch is independent of the path scheduler.

```mermaid
flowchart LR
  subgraph Before
    F[Bind path key] --> G[Expand or test remaining patterns]
    G --> L[Reserve final buffer and test each row]
    L --> R[Emit surviving rows]
  end
  subgraph After
    B[Bind path key] --> Q{Suffix order fixed}
    Q -->|No| W[Continue normal greedy choices]
    W --> Q
    Q -->|Yes| T{Can reserve prefix capacity}
    T -->|No| D[Keep original selection]
    T -->|Yes| C[Stable compaction with path proof]
    C --> E[Release proof and expand survivors]
    E --> O[Emit surviving rows]
    D --> O
  end
```

A prefix row binds its path key in every extension, so all its extensions
share one Boolean result. Preserve each occurrence of a successful row.
For a fixed suffix, the ordered result is a concatenation of extension
lists in prefix order. Filtering such a list by an unchanged prefix column
either retains the whole list or removes it. Stable prefix compaction
therefore gives the same sequence, including duplicate projected
witnesses. A test may now run on a prefix that would have had no
extensions. The proof concerns deterministic graph membership only.

A planned order is fixed before the first join.
The greedy executor waits until the current choice leaves at most one
more pattern. Earlier filtering could change the first binding used
by the next choice. Keep existing streaming selections, in-place member
merges, filter and DISTINCT consumers, range access, wide tables and
leapfrog at their original consumption points.

Charge input vector capacity throughout the test, including unused slots.
If that initial reservation is refused, leave every row and the predicate
untouched. A successful pass discards its proof before expanding. Ordinary
join checks count the live input length, so keep the unused capacity
reserved through expansion. A storage failure, interruption or later
budget error aborts the query. No partial compaction is retried.

## Training protocol fixed before running the candidate

Use `599025cb7bf2f44daa7a565228f719d166716606` as the unmodified
control. Four prior memory diagnostics on the 1,253,567,798-triple
`derived-55-v1` graph identified late path filtering. A baseline-only
replay confirmed the four relevant plans and independent typed bags.
The cases are `c2rpqs/123`, `c2rpqs/124`, `c2rpqs/126` and
`c2rpqs/127`. The first two end with two expansions. The latter
two end with membership filters. Also check three cases where earlier
diagnostics found membership during production, `paths/213`,
`paths/510` and `c2rpqs/272`. Their existing selection should be
unchanged. These seven cases form a diagnostic training panel. They
cannot characterize the full corpus or a held-out population.

Each cell starts fresh embedded ID workers, in baseline, candidate
unset, candidate enabled order and then in reverse order with the case
list reversed. Use the disk reader with a 1,024 MiB cache, two Rayon
threads, a 60 second query timeout, a 75 second supervisor timeout,
a one million row cap and a 512 MiB serialization cap. The initial
query memory budget is 1,024 MiB. Repeat the four late cases at 128
and 96 MiB. Separately repeat them at 1,024 MiB with
`TL_CRJ=meeting` on all three arms. The switch changes the timing
of predicate calls only inside the BGP. The separate scheduler handles
later two-variable reachability. Keep all failures and measure no
latency from traced runs. The local OS page cache is uncontrolled.

Require agreement of typed bag digests with the
[independent HDT reference](../../results/crj-reference/independent-v1.json)
for the four primary cases. The three controls use the
[Jena results](../../results/vldb-wave75/derived.json) for the same
logical graph and verified source manifest. Compare complete serialized
reply digests across successful arms to detect any order change.
Record strategy, join order, step row counts, selection position and
budget reports. Omit raw query text, plan lines, terms and elapsed times
from public evidence.

The hypothesis is that filtering at a fixed suffix reduces intermediate
join rows. A larger early vector, a costly lookup on a doomed prefix or
a more selective suffix can instead increase peak reservations or
cause a new memory failure. Peak reserved bytes exclude uncharged
working buffers, allocation overhead, shared caches and the OS page
cache. A smaller reservation peak cannot establish a reduction in RSS.

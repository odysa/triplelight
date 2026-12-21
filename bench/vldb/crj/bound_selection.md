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

## Streaming with the original greedy choices

The first matched training blocks at `6e646526` showed fewer join rows
but a higher reservation peak in all four late cases. For example, the
first buffer for case 123 has room for 167,772,160 bytes. Reserving it
during compaction takes more memory than the original final selection.
Keep that revision as the compaction-only arm.

The next revision keeps the same opt-in setting and fixed diagnostic
schedule. It tries to stream the first producer of the path key. A
successful decision must reproduce the exact greedy choices from the
unfiltered input. The first implementation remains its fallback.

```mermaid
flowchart LR
  subgraph Before
    B[Materialize key producer] --> G[Choose suffix from original prefix]
    G --> C[Charge and compact prefix]
    C --> E[Expand survivors]
  end
  subgraph After
    P[Choose key producer] --> W[Find first unfiltered prefix witnesses]
    W --> A{All suffix choices fixed}
    A -->|No| V[Original greedy selection and compaction]
    A -->|Yes| S[Stream accepted keys in original order]
    S --> R[Execute witnessed order on survivors]
  end
```

### Conditions and proof

Require one initially empty mapping, a deterministic unary test, no
filters, range pushdown, distinct consumer, leaf preference or competing
sample-based reordering. The chosen fixed-predicate pattern must introduce
the tested endpoint, with the other endpoint bound or constant. A constant
neighbor requires one input row. Consider two through eight pending
patterns and at most 64 slots. Pending predicates must be fixed and the
two endpoint slots of each pattern must differ. A witness step can test
a fully bound pattern or bind one endpoint. Decline if it needs two
new endpoints. Existing wide and multiway operators are unaffected.

Visit the unfiltered input in encounter order. At each depth visit
extensions in increasing ID order through a two-key PSO or POS seek,
or test the one fully bound triple. These are exactly the ordinary
nested-loop extensions for the admitted shapes. A zero-row branch
backtracks. No successful branch eliminates a duplicate input row.

Induct on the number of choices already proved. The current producer
was selected by the original greedy planner. Given an agreed order
prefix, depth-first traversal visits rows at its final depth in the
same order as successive nested-loop extensions. Its first complete
row therefore agrees with the unfiltered planner's sample. Pass that
row, its bound set and the unchanged remaining pattern order to
`greedy_pick`. That routine uses the same exact index counts and
disconnected penalty as before. Moving only the chosen element to
the front preserves tie order. Commit this decision even if the
branch later dies. A later branch can change which binding supplies
the next sample, but can never change an earlier sample. When a single
pattern remains there is no further choice. Only then replace the
pending order and stream matching keys. Stable selection commutes
with the fixed suffix by the earlier argument.

Charge the original input capacity and a 4 KiB planning estimate.
The workspace holds a fixed row of 64 IDs, an eight-index order,
a bounded set of slots and recursion depth at most eight. Release the
planning estimate before streaming, and retain the input slack while
the existing producer charges its live input and growing output.
Stop after at most 256 witness lookups. The existing greedy scorer
also makes at most $8+7+\cdots+2=35$ exact estimates during this
preview. Incomplete previews leave the original input, test and
order untouched. The extra storage reads can be costly, including
on a decline. Never retry storage failures or cancellation. In a
diagnostic trace `path_selection=lookahead` records success,
`selection_probes` gives the witness lookup count, and
`selection_choices` counts proved choices excluding the final
forced pattern. These counters exclude the scorer's own counts.

### Conditional lower-memory diagnostic

Before observing any streaming-worker result, fix a follow-up condition.
If all four primaries match their independent bags in both passes of
the enabled streaming arm at 96 MiB, run the same default-scheduler
mirrored design at 64, 32, 16, 8, 4, 2 and 1 MiB. Keep all three arms,
for 168 fresh workers in a separate ledger. Do not stop at the first
failure or assume completion is monotone in budget. Record the lowest
tested cap with two correct replies for each primary. Compare the sum
of step output counts with each primary removed in turn to expose
dependence on one case. Report the largest reservation and its fraction
of the four separate peaks. A sum of per-query peaks does not measure
concurrent or process memory.

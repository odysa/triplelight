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

## Training evidence

The two diagnostic panels use the same baseline worker at
`599025cb7bf2f44daa7a565228f719d166716606`. The
[compaction ledger](../../results/vldb-bound-selection/compaction.jsonl)
uses `6e6465260efedd37a2885f2a1f2a1d8843ec243c`. The
[preview ledger](../../results/vldb-bound-selection/preview.jsonl)
uses `e9b40e014037f33e36c71f8eff04278861b25b82`. The conditional
[memory ladder](../../results/vldb-bound-selection/ladder.jsonl)
uses the same preview binary. The threshold schedule was committed at
`7584e667fc4477bec7b04341d29c09819d27aa3f` before launching that binary.

### Join work and reservations

Each entry below is one execution with a 1,024 MiB query budget.
Both mirrored passes and both scheduler configurations agree on the
primary counts. The baseline and both revisions
with the setting absent give the same counts. Join rows are the sum of
the BGP step outputs. These counts include survivors emitted from an
in-place filter, so they are neither unique rows nor bytes allocated.

| Case | Baseline rows | Compact rows | Preview rows | Baseline peak B | Compact peak B | Preview peak B |
|---|---:|---:|---:|---:|---:|---:|
| 123 | 8,896,948 | 3,010,285 | 65,463 | 128,803,032 | 177,822,016 | 11,360,616 |
| 124 | 8,896,948 | 2,971,868 | 8,005 | 119,966,808 | 168,974,464 | 1,366,184 |
| 126 | 15,137,031 | 9,307,597 | 122,899 | 102,924,000 | 108,884,544 | 11,042,112 |
| 127 | 18,040,701 | 12,275,654 | 144,051 | 102,923,648 | 105,006,592 | 11,043,008 |

Compaction reduced step output from 50,971,628 to 27,565,404 rows,
but increased peak reserved bytes on every primary. Streaming reduced
the output to 340,418 rows. Case 127 contributes 35.39% of baseline
rows and 42.32% of preview rows. Leaving out any one case gives a
99.21% through 99.40% reduction in the three remaining cases. Case
123 has the largest reservation in each arm. It contributes 28.33%
of the four baseline peaks and 32.63% of the preview peaks.
Excluding each case in turn, the sum of the three remaining peaks
falls by 90.01% through 93.24%.

### Extra predicate work

The matched plans permit a separate inference. Late filtering invokes
the path test on every final unfiltered row. Compaction tests each row
of the traced prefix. Streaming invokes the test for every candidate
at the key producer. There is one such producer, followed by the
traced number of choices and a final forced step. Its prefix agrees
with the baseline through the producer input, so use that baseline
step's output count for the number of candidate keys. These counts
include repeats. They do not measure visits to graph edges or misses
in the membership cache.

| Case | Late tests | Compact tests | Preview tests | Witness probes | Choices fixed |
|---|---:|---:|---:|---:|---:|
| 123 | 2,969,127 | 2,966,527 | 2,966,527 | 1 | 1 |
| 124 | 2,969,127 | 2,966,527 | 2,966,527 | 1 | 1 |
| 126 | 2,903,781 | 3,090,456 | 3,082,480 | 3 | 3 |
| 127 | 2,903,770 | 2,969,006 | 3,082,480 | 4 | 4 |

The inferred total rises from 11,745,805 tests to 11,992,516 with
compaction and 12,098,014 with preview, a 3.00% increase for preview.
A later join would have removed some of these keys. The measured reduction concerns
intermediate results only. This experiment provides no latency,
process memory or corpus-wide estimate.

### Unchanged controls

The three pre-existing streaming selections keep their step counts and
reservations on every completion.

| Case | Join rows | Peak reserved B |
|---|---:|---:|
| paths/213 | 21,102,267 | 507,985,944 |
| paths/510 | 7,431 | 56,320,464 |
| c2rpqs/272 | 254,654 | 57,901,136 |

In the complete seven-case default panel at 1,024 MiB, step output
falls from 72,335,980 to 21,704,770 rows. The largest case,
`paths/213`, contributes 29.17% of baseline rows and 97.22% of preview
rows. Its share of the seven separate reservation peaks rises from
47.17% to 77.32%. The largest reservation across all seven cases is
unchanged. Excluding this one case leaves 51,233,713 baseline and
602,503 preview step rows.

### Outcomes under constrained memory

Both 114-worker panels contain 66 attempts at 1,024 MiB and 24
attempts at each of 128 and 96 MiB. Compaction produced 64 correct
replies, 48 memory limits and two timeouts. The timeouts occurred
on the first baseline and unset attempts at `paths/213`. The
preview panel produced 82 correct replies and 32 memory limits.
It had no timeouts. At each reduced budget the baseline, unset
and compaction arms hit the memory limit on every primary.
The enabled preview answered all eight attempts at each budget,
meeting the criterion for the additional sweep.

The ledger distinguishes an attempted reservation from a direct
size guard. The first two compaction cases had a 167,772,160 B
reservation refused on both passes at 128 MiB. The operator fell
back and the queries hit the memory limit. The disabled-arm primary
failures at 128 and 96 MiB have zero reservation refusals and a
zero reservation peak. Existing join size guards can compare live
input and proposed output bytes to the budget without making a
reservation. Consequently a reservation peak alone cannot predict
the minimum successful query budget.

The 168-worker sweep produced 30 correct replies and 138 memory
limits. Every baseline and unset attempt hit the memory limit.
Enabled completions are shown below out of two attempts in each
cell. Each of the 26 enabled failures reports one refusal of an
additional 192 bytes and unwound bytes equal to its reservation
peak. That increment agrees with the membership state charge.

| Case | 64 MiB | 32 MiB | 16 MiB | 8 MiB | 4 MiB | 2 MiB | 1 MiB | Lowest tested success |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 123 | 2 | 2 | 2 | 0 | 0 | 0 | 0 | 16 MiB |
| 124 | 2 | 2 | 2 | 2 | 2 | 2 | 0 | 2 MiB |
| 126 | 2 | 2 | 2 | 0 | 0 | 0 | 0 | 16 MiB |
| 127 | 2 | 2 | 2 | 0 | 0 | 0 | 0 | 16 MiB |

Across 396 attempts there are 176 correct replies, 218 memory
limits and two timeouts. Every completed reply matches its
independent typed bag, the serialized digest and the observed
pattern order for its case. No spill bytes, cleanup failures,
live reservations or scratch leftovers were reported. The limits
apply to the query budget only. The 1,024 MiB index cache remained
separate in every run.

### Reproduction

Use separate checkouts of the baseline, compaction and preview
revisions. Build the embedded worker once in each checkout with
the locked benchmark manifest. The ledgers include SHA-256 hashes
for the workers, query texts, reference answers and disk manifest.

```sh
CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 cargo +1.100.0 build --release --locked \
  --manifest-path bench/vldb/wdbench/Cargo.toml --features runtime-probe \
  --bin wdbench-ids --target-dir "$PWD/target"
```

Set `BASE`, `COMPACT` and `PREVIEW` to the corresponding absolute
`target/release/wdbench-ids` paths. Use the upstream WDBench checkout
as `SOURCE` and the matching derived graph store as `STORE`.
Use three distinct, fresh private directories at `A`, `B` and `C`.
Clear inherited `TL_*` and `TRIPLELIGHT_*` settings. Run from the
checkout containing this document. Keep raw plans and budget logs
private.

```sh
tool=bench.vldb.crj.bound_selection
compact=6e6465260efedd37a2885f2a1f2a1d8843ec243c
preview=e9b40e014037f33e36c71f8eff04278861b25b82
python3 -B -m "$tool" capture "$SOURCE" "$STORE" "$BASE" "$COMPACT" "$A" --revision "$compact"
python3 -B -m "$tool" capture "$SOURCE" "$STORE" "$BASE" "$PREVIEW" "$B" --revision "$preview"
python3 -B -m "$tool" verify "$A/runs.jsonl"
python3 -B -m "$tool" verify "$B/runs.jsonl"
```

If the eight enabled 96 MiB primary attempts gave eight correct
replies, continue with the conditional follow-up.

```sh
python3 -B -m "$tool" capture "$SOURCE" "$STORE" "$BASE" "$PREVIEW" "$C" --revision "$preview" --ladder
python3 -B -m "$tool" compare "$A/runs.jsonl" "$B/runs.jsonl" "$C/runs.jsonl"
```

To check the published records without the store, run the following
from the repository root. Verification checks the reference graph
and answers, schedule, worker consistency, plan order, serialized
reply digests, budget equations and cleanup. The comparison also
checks the common unfiltered producer prefixes used in the call
inference. The initial protocol imposes no control over OS caches
or competing workloads.

```sh
D=bench/results/vldb-bound-selection
python3 -B -m bench.vldb.crj.bound_selection compare \
  "$D/compaction.jsonl" "$D/preview.jsonl" "$D/ladder.jsonl"
```

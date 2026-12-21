# Choosing terminal views under two budgets

The [earlier request guard](pos-terminal-results.md) increased views
on every original placement. Adding a view budget and comparing
two grant layouts cuts views from **8,111 to 7,827** and staging
from **20,321,102 to 20,089,790 bytes** at the original 1,084 calls.
Fourteen of 21 cases save bytes. Seven tie. Two candidate layouts
are infeasible even after selecting all view reductions.

These are offline forecasts. The 1.14% aggregate staging reduction
on the original cases may be too small to pay for the extra planning.
The storage engine and default behavior are unchanged.

## An exact choice on fixed layouts

```mermaid
flowchart LR
    subgraph Before
      B[One fixed set of grants] --> G[Limit requests on each span]
      G --> V[Possible growth in total views]
    end
    subgraph After
      P[Same output partitions] --> F[Preserve grant lifetimes]
      P --> E[Release at the final arrival]
      F --> Q[Price each span against the baseline]
      E --> Q
      Q --> A[Accept all nonincreasing view counts]
      A --> R[Admit largest remaining suffixes under both limits]
      R --> W[Choose a feasible layout with the least staging]
    end
```

A grant layout specifies the page labels and their lifetimes for each
span. Even when a terminal bypasses a copy, preserve all planned
grants. Let v be the number of views for the earlier prefix, w the
count after staging its final bytes and $d=v+1$ the direct count.
The layout fixes them independently of all other choices. Because
appending cannot decrease the view count, $w\ge v$.

1. Take every choice with $d\le w$. It cannot increase requests or
   views and saves the whole terminal copy. Reject the layout if either
   remaining budget is negative. The original grants always remain
   feasible.
2. Every remaining choice has $d=w+1$. It needs **one** extra view.
   It also needs one extra request exactly when w is a multiple of 64.
   These two sets are nested. If M views and L calls remain, admit at
   most M choices overall and at most L from the request-increasing
   subset.
3. Process suffixes in descending saved bytes. For ties, prefer those
   that cost no extra call, then earlier occurrences in the replay.
   Return the feasible layout with the least copied bytes, breaking
   ties as in the [protocol](pos-quota-protocol.md).

**Proof.** Among choices that add a request, replacing a chosen one by
a more valuable unchosen one preserves both costs. Thus discard all
but the L largest of these first. The remaining choices obey the call
quota automatically, and selecting the M largest savings is optimal.
This is ordinary weighted selection under nested constraints, a
special case of a [laminar matroid](https://www.math.lsu.edu/~oxley/LaminarMatroids_revised.pdf).
The contribution here is the reduction from fixed physical extents
to those constraints. The result applies to the two predetermined
layouts. Reassigning pages adaptively as a consequence of these
choices would change the available extents and invalidate the proof.

The [counting implementation](../bench/vldb/packed_study/terminal_quota.py)
uses two arrays of 6,172 unsigned 32-bit frequencies, totaling
49,376 bytes. A positive-cost choice requires a nonsingleton, so
two spans per run give at most n such choices on n ranks. A 32-bit
rank ceiling is sufficient. Each class needs a cutoff value and a
tie count to replay decisions. Selection takes linear time in the
number of choices plus the width bound, after the extents are known.
Planning also needs the endpoint bitmap from the earlier experiment
and a metadata simulation of both grant lifetimes. The Python
verifier materializes diagnostic plans. The frequency-array count
excludes that verifier, bitmap, allocator metadata and page arena.

## Registered comparisons

Cells show requests / views / staging bytes. The early layout alone
declined two original cases, so its total on the 19 admitted cases
is separated below. The guard limits requests per span. Natural and
strict permit no view increase on an individual eligible span.
Fixed and both use the two quotas.

| Policy | 21 original | Two fresh transfers |
|---|---:|---:|
| Baseline | 1,084 / 8,111 / 20,321,102 | 2,830 / 7,171 / 7,884,966 |
| Earlier guard | 1,084 / 8,841 / 20,038,562 | 2,830 / 9,084 / 6,325,146 |
| Natural | 1,084 / 8,111 / 20,274,536 | 2,830 / 7,112 / 6,959,208 |
| Strict | 1,084 / 8,101 / 20,227,267 | 2,830 / 7,070 / 6,882,559 |
| Fixed | 1,084 / 8,111 / 20,217,248 | 2,830 / 7,171 / 6,760,628 |
| Both | 1,084 / 7,827 / 20,089,790 | 2,830 / 6,667 / 6,742,268 |

Early alone takes 936 / 7,205 / 18,370,857 on its 19 accepted
original placements. The two-layout policy chooses it on twelve.
Across all 53 cases there are six early refusals, each caused by
excess views. Both layouts tie on the earlier 64-view adversary.
The new transfer traces give a 14.49% staging reduction in aggregate,
with no extra calls. Their favorable terminal sizes are synthetic.

| Group | Cases | Baseline requests → both | Baseline views → both | Baseline staging → both |
|---|---:|---:|---:|---:|
| Extra proposals | 12 | 628 → 628 | 5,159 → 5,024 | 12,213,737 → 12,087,755 |
| Vetoes | 9 | 400 → 400 | 2,189 → 2,088 | 6,045,089 → 5,980,845 |
| Admission traces | 4 | 4,368 → 4,358 | 31,565 → 21,925 | 24,539,373 → 23,180,056 |
| Terminal traces | 4 | 9,338 → 9,336 | 21,360 → 19,984 | 19,605,016 → 18,074,829 |
| Earlier adversary | 1 | 38 → 38 | 104 → 104 | 234,544 → 234,544 |
| Fresh delayed pairs | 1 | 2,260 → 2,260 | 2,625 → 2,625 | 2,087,287 → 1,132,740 |
| Fresh alternating | 1 | 570 → 570 | 4,546 → 4,042 | 5,797,679 → 5,609,528 |

## Is the call quota needed?

Removing the call limit after the registered experiment changes
**none of its 53 winning triples**. A separate, retrospective
[814-record diagnostic](../bench/vldb/packed_study/quota_ablation.py)
shows the limits can differ. It connects the earlier stalled prefix
to another blocked run. A 6,171-byte suffix frees two views.
The first long run can then use a 512-byte terminal as a 65th view.
This saves 384 more bytes than a 128-byte replacement but requires
an extra submission. Both budgets force two 128-byte choices.

| Additional diagnostic | Calls | Views | Staging bytes |
|---|---:|---:|---:|
| Baseline | 50 | 127 | 443,283 |
| Views only | 51 | 127 | 436,472 |
| Both quotas | 50 | 127 | 436,856 |

## Replay

The [protocol](pos-quota-protocol.md) and fresh traces were pinned at
`76fe3cdcc93d9181e1b42d13086cd15c0c360e1c`. The implementation and
independent checker were pinned at
`639d1776eb5a3db981088d48ffcc22609012ef60`. The
[archive](../bench/results/vldb-pos-quotas-v1/) separates the 53-case
experiment and the additional ablation. The verifier reconstructs
physical byte ranges, compares a stable sorted selector with the
histogram thresholds, and checks the emitted spans using tagged bytes.
Tiny tests enumerate every subset for 504 budget and value combinations.

```sh
p=bench/vldb/packed_study
e=bench/results/vldb-pos-quotas-v1
python3 -B "$p/check_quota.py" --verify "$e/choices.json.gz"
python3 -B "$p/quota_ablation.py" --verify "$e/ablation.json"
python3 -B -m unittest discover -s "$p" -p '*quota*.py'
```

The shared Darwin arm64 host used Python 3.14.5. No store writes
or timing comparisons are involved. A real implementation must also
handle partial writes, retries, source lifetimes and metadata costs.

# Terminal views trade copying for fragmentation

The [registered guard](pos-terminal-protocol.md) preserved the request
count and reduced logical staging bytes on all 51 inputs. The reduction
was **1.39%** across the 21 earlier physical placements and **12.71%**
across four new synthetic traces. The tradeoff matters. On every
original placement, the guard increased the number of vector views.
Aggregate growth reached 9.00% on those placements and 29.64% on the
new traces. The result supports neither a speed claim nor a change
to the production writer.

The [raw schedules](../bench/results/vldb-pos-terminal-v1/certificate.json.gz)
are forecasts. The control counts come from the previous
[admission study](pos-admission-results.md). All new policies were
replayed in memory with synthetic tagged bytes. No files were emitted.

## What the guard ensures

```mermaid
flowchart TB
    subgraph Before
      A[Grant pages to an extending run] --> B[Copy body and directory]
      B --> C[Submit both spans at retirement]
      C --> E[Release pages]
    end
    subgraph After
      L[Plan one end bit per rank] --> G[Grant the same pages]
      G --> F{Last rank in its run?}
      F -->|No| P[Copy both]
      F -->|Yes| V[Compare each span with its staged submission count]
      V --> T[Submit eligible sources as views and copy exceptions]
      T --> K[Keep grants until the planned retirement]
      P --> K
      K --> R[Release once]
    end
```

Consider one payload or directory span. Let v count physically
contiguous views before the last append and w count them after the
ordinary append. A final view of the source needs $v+1$ views. Under
the 64-view limit, the policy accepts it only when

$$
\left\lceil (v+1)/64 \right\rceil \le \left\lceil w/64 \right\rceil.
$$

The control still grants the same page labels, including any needed
only for the staged alternative. The chosen policy never copies more
than the staged span. Any accepted source may disappear as soon as the
synchronous write returns. If this would be earlier than the original
eviction, the writer must keep the grants until then, suppressing
duplicate output on eviction.

**Pointwise guarantee.** Given the same cuts, grants and release
times, every span takes at most its original number of nominal
submissions. A terminal can add at most one view, since appending
cannot remove an existing physical discontinuity. A refused terminal
must have a positive multiple of 64 previous views and fit entirely
within the previous view count. The unchanged headers, footers and
singletons preserve the summed bound. Each run writes disjoint logical
ranges, so earlier completion of its final pair preserves destination
bytes. The argument assumes full submissions. Short writes, errors
and operating-system behavior can change the observed call count.

The natural variant checks only ends known immediately from the next
logical rank. The planned variant needs one end bit per rank from a
metadata pass. The logical bitmap is 7,989 bytes summed over the 21
original traces. At 4,896,750 ranks it would take 612,094 bytes before
alignment. The simulator does not model a physical slot encoding,
extra lookup time, allocation behavior or instruction count.

## Independent ablations

Each cell is requests / views / staging bytes. Counts include direct
singletons in the view totals and add two file-end writes to requests.
The controls labeled early change the retirement order. Any newly
immediate singleton goes straight to output.

| Mode | 21 original placements | Four earlier synthetic traces | Four new traces |
|---|---:|---:|---:|
| Baseline | 1,084 / 8,111 / 20,321,102 | 4,368 / 31,565 / 24,539,373 | 9,338 / 21,360 / 19,605,016 |
| Natural ends | 1,084 / 8,620 / 20,110,847 | 4,368 / 31,909 / 24,449,327 | 9,338 / 28,235 / 18,284,306 |
| Unguarded | 1,084 / 8,841 / 20,038,562 | 4,369 / 33,756 / 23,064,806 | 9,338 / 27,691 / 17,113,174 |
| Guarded | 1,084 / 8,841 / 20,038,562 | 4,368 / 33,755 / 23,065,190 | 9,338 / 27,691 / 17,113,174 |
| Early staged | 1,084 / 7,292 / 20,321,102 | 4,358 / 21,568 / 24,529,783 | 9,336 / 20,457 / 19,500,618 |
| Early direct | 1,084 / 8,033 / 20,038,562 | 4,358 / 24,185 / 23,064,806 | 9,336 / 26,611 / 17,113,174 |
| Natural direct | 1,084 / 8,620 / 20,110,847 | 4,372 / 31,892 / 24,449,327 | 9,336 / 28,246 / 18,284,306 |

The original panel has 521 output pairs. The guarded policy submits
165 earlier than the planned eviction and leaves all 40,141 page
grants intact. Early direct uses 39,627 grants. On the twelve
additional admitted proposals, the guarded policy leaves 628 calls
unchanged, increases views from 5,159 to 5,576 and reduces copying
from 12,213,737 to 12,047,538 bytes. On the nine vetoes it leaves
400 calls unchanged, increases views from 2,189 to 2,459 and reduces
copying from 6,045,089 to 5,938,764 bytes. These are counterfactual
placements.

| New trace | Frames | Requests | Views before → after | Staging bytes before → after |
|---|---:|---:|---:|---:|
| Small chains | 7,437 | 3,202 | 3,371 → 6,514 | 3,136,713 → 2,444,107 |
| Slot waves | 9,169 | 4,866 | 4,961 → 8,449 | 1,616,892 → 1,194,034 |
| Long mixed | 6,533 | 126 | 2,218 → 2,282 | 5,115,860 → 5,064,851 |
| Rare large | 8,306 | 1,144 | 10,810 → 10,446 | 9,735,551 → 8,410,182 |

The long mixed case saves less than 1% of staging. Short chains save
more bytes but almost double the views. A separate pressure signal is
needed before treating this policy as a general improvement.

## Failure at the submission boundary

The guard refused exactly two spans. The earlier skew case would
otherwise add one request. Copying a 384-byte suffix prevents that
increase. The independent [17-blocker adversary](../bench/vldb/packed_study/terminal_audit.py)
shortens the earlier stalled-prefix construction to 394 regular
frames. The last 512-byte payload continues a physical extent.
A separate view changes the long span from 64 to 65 views. Unguarded
and both immediate direct policies need 39 requests. The guard keeps
38 by copying that body while retaining direct submission of its entry.
Natural direct also adds one call on the previous burst trace and
three on skew. Releasing pages earlier can change later cuts or
physical adjacency, even if the first direct view seems safe.

## Reproduction

The policy and fresh generators are pinned at
`90e3b459e37d6e900dd36e9cdf1ec4dc6dfb2c58`. The replay source was
frozen at `d09cacf5eda82d5acfa44b7eaf9eafbb0c838672`. Python 3.14.5
on a shared Darwin arm64 machine generated the evidence.

```sh
p=bench/vldb/packed_study
python3 -B "$p/check_terminal.py" --verify bench/results/vldb-pos-terminal-v1/certificate.json.gz
python3 -B -m unittest discover -s "$p" -p 'test_terminal*.py'
```

The [ledger](../bench/vldb/packed_study/terminal_schedule.py) counts
physical page breaks and forecasts emissions. An independent pass uses
tagged payloads and directory entries, checks rank coverage, reconstructs
spans from byte-address intervals, and compares the gathered bytes and
calls for all 357 schedules. The tests also cover every permutation of
four records with two body widths and partial-page boundaries through
199 views. These checks exercise a model of synchronous submission.
They cannot establish correctness of retry handling in an implementation.

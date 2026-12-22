# Aligning a compressed read with one retained interval

For a fixed call budget, **six scalar grouping counts determine the
fewest vector descriptors**. The best partition on the 48 native
opening geometries needs 84 descriptors for 452 calls. The original
greedy layout used 113. Even choosing the better of forward and
reverse greedy independently for each opening still requires 106.

The effect is smaller on the reused WDBench directory. Among 54,870
paid-history openings the fixed-call minimum saves 488 descriptors,
under 1% of the initial 51,074. In 22,815 openings *every* possible
demand consistent with the evidence still needs a vector or at least
one more call to avoid an acquisition copy. This is the geometric
cost of the prescribed destinations. Timing, deployment and actual
routing are outside this [registered analysis](packed-alignment-protocol.md).

## Minimal descriptors from six counts

Assume positive frame widths, no split frames and an upper bound
on group length that fits every frame. Use a contiguous physical
posting, no gaps or rereads, complete returns in order and one held
interval `K` inside it. Write the posting as `L K R`, where either
outer region can be empty. The destinations are temporary bytes,
held bytes, then temporary bytes. A group covering one region uses
a scalar positional read. A group touching two or three nonempty
regions uses that many descriptors in one positional vector read.
A descriptor cannot name two disjoint destination regions. Count
neither a scalar descriptor nor padding. These are the assumptions
of the [native acquisition probe](packed-acquire-evaluation.md).

Let `N(X)` be the fewest groups for region `X` at the fixed cap,
with `N(∅) = 0`. Taking the longest feasible prefix is optimal.
Indeed any first group ends no later, and moving that cut forward
can only shorten the suffix. Reversing the argument proves greedy
from the other end also minimizes calls. Compute only

```text
l = N(L)       k = N(K)       r = N(R)
s = N(L K)     t = N(K R)     m = N(L K R).
```

Write `T = l + k + r`, `A = l + t` and `B = s + r`. These are
the minimum calls with both boundaries forced, the left forced or
the right forced. Cutting one group at a boundary adds at most one
call. Thus `m ≤ A,B ≤ m + 1` and `T ≤ m + 2`.

For a budget `b ≥ m` the following table is exhaustive, taking
the first matching condition.

| Condition | Minimum descriptors | Construction | Calls |
|---|---:|---|---:|
| `T ≤ b` | 0 | Group all three regions separately | `T` |
| `min(A,B) ≤ b` | 2 | Force the cheaper single boundary | `min(A,B)` |
| `m + 2 − l − r = 1` | 3 | Ordinary greedy | `m` |
| Otherwise | 4 | Ordinary greedy | `m` |

The first row is exactly scalar feasibility. In the second, no
scalar solution fits. Enforcing one boundary leaves only one possible
crossing and a single two-slice call. For the remaining cases both
single-boundary prices exceed the budget, hence `b = m`. **Every**
feasible partition must cross both boundaries. Subdividing at them
produces `m + 2` one-region groups even when one original call
contained the whole held interval.

The number of left pieces after subdivision must be exactly `l`.
Otherwise cut only the left boundary and regroup those pieces into
`l` calls. That saves at least one call and aligns the left boundary
within `m`, a contradiction. The same argument gives exactly `r`
right pieces. There are therefore `m + 2 − l − r` held pieces.
If there is one, both boundaries occur inside one group and require
three slices. With two or more, each is inside a different group
and together require four slices. There is no other choice among
call-optimal partitions in these cases.

The construction also minimizes the number of vector submissions
and, subject to descriptor optimality, the number of total submissions.
It requires six scalar counts, no array of candidate partitions, and
one pass through the chosen segment sequence. Each count can use
the existing offset directory and a binary search per greedy jump.
Computing these counts costs CPU. A descriptor saving alone offers
no guarantee this is profitable.

```mermaid
flowchart LR
    subgraph Fixed
        A[Whole posting] --> B[Greedy until cap]
        B --> C[Split each mixed group into slices]
    end
    subgraph Aligned
        D[Two destination boundaries] --> E[Six ordinary counts]
        E --> F{Affordable cuts}
        F -->|Both| G[Three independent regions]
        F -->|One| H[Cheaper forced boundary]
        F -->|Neither| I[Keep original groups]
        G --> J[Submit unchanged frame order]
        H --> J
        I --> J
    end
```

### Counterexamples

* Four unit frames with the first two retained, cap three. Forward
  and reverse greedy both cross the boundary. Two groups of two
  have the same call count and need no vector.
* Widths `1 | 2 | 1`, cap three, retaining the middle. Both
  boundaries can be aligned individually in two calls. Together
  they require three. The optimum at two calls uses two descriptors.
* Widths `2 | 1,1 | 2`, cap three. Both cuts must cross and the
  minimum is four descriptors even though the held interval fits
  one call. Widths `1 | 1 | 1` at the same cap need three descriptors
  within one call.

### Clipped demand

In the prior forced-scan model, the true demand `J` lies between the
compulsory extent `E` and full posting `U`. Both contain the lease.
Hold the original conservative cap and the **same** budget `b = N(U)`.
Trim any feasible partition to a smaller demand. Boundary groups
only shrink or disappear, and each surviving group touches a subset
of its earlier destinations. Neither calls nor descriptors increase.
Therefore the optima for `E` and `U` bracket every compatible demand.
This statement holds under the same cap or a larger funded cap for
trimmed groups when using the upper plan. The lower comparison assumes
the same cap.

Allowing the budget to change can invalidate this argument. In the
four-frame example, trim the final frame. At the new one-call minimum
the shorter demand needs two descriptors. At the old two-call budget
it still needs none.

## Experimental findings

The [original native probe](packed-acquire-evaluation.md) measured
the forward orientation. Other columns here are **computed from the
same frames**. Scalar direct at the original cuts used 511 opening
submissions. Regrouping at forced cuts reduces the minimum to 493,
still 41 more than the grouped budget. Exact alignment keeps 452
calls and lowers the number of vector submissions from 54 to 40.

| Cap B | Calls | Forward descriptors | Reverse | Better orientation per opening | Exact |
|---:|---:|---:|---:|---:|---:|
| 6,171 | 214 | 20 | 16 | 16 | 6 |
| 8,192 | 153 | 18 | 18 | 16 | 14 |
| 32,768 | 42 | 20 | 20 | 20 | 16 |
| 65,536 | 21 | 20 | 19 | 19 | 18 |
| 131,072 | 14 | 18 | 18 | 18 | 13 |
| 262,144 | 8 | 17 | 17 | 17 | 17 |

A larger test crosses the [prior histories](packed-history-evaluation.md)
without rerouting or adding calls. Repeated policy choices contribute
repeated openings. Unique quotes group by order, ring length, anonymous
event position, held width, opening and immediate-repeat prices.
Counts below refer to `U` at `N(U)`.

| Population | Fills | Forward | Better orientation | Exact | Improves both orientations |
|---|---:|---:|---:|---:|---:|
| Unique quotes | 5,684 | 9,232 | 9,200 | 9,044 | 78 |
| Charged no-gate control | 42,173 | 37,847 | 37,827 | 37,643 | 92 |
| Delayed acquisition | 12,697 | 13,227 | 13,197 | 12,943 | 127 |
| All choices | 54,870 | 51,074 | 51,024 | 50,586 | 219 |

All 29,590 fills with `T(U) ≤ N(U)` can use scalar direct reads
throughout. At the other extreme 22,815 have `T(E) > N(U)`.
The remaining 2,465 depend on the actual clip. Among delayed
admissions alone those counts are 6,229, 5,569 and 899 respectively.
Giving every fill one more call lowers the descriptor minimum to
52 across all choices. That sensitivity exceeds the registered
call budget and cannot certify an executable schedule.

## Independent verification

For each descriptor allowance from zero to four, maintain the
furthest reachable prefix after each call count. Consider the three
possible starting regions and each end region at or beyond it.
Truncate the previous best prefix to its latest feasible start in
the chosen region. For this fixed region pair, the descriptor cost
does not depend on the exact start. A later start cannot end earlier
at the same cap. One directory jump then suffices for that pair.
The resulting independent dynamic program supplied a second minimum
at each tested budget. A separate physical check verified every
chosen group boundary and destination count.

Enumeration of all 189,914 small instances at up to six frames
checked 3,716,335 legal partitions. Minimum descriptor values
0, 2, 3 and 4 occurred 84,440, 86,494, 11,813 and 7,167 times.
The exact solution improved both greedy directions in 23,363 cases.
All comparisons agreed. All 5,684 quote pairs and all 48 native
openings completed within the registered limits. This additional
solver used a single low-priority Python 3.14.5 process on shared
arm64 Darwin. It used immutable prior directory evidence and no
live store or VM. Source `8a82709f264ef1862aa7b581403fa4de6bbd9bb8`
was frozen before the directory transfer.

The [anonymous archive](../bench/results/vldb-packed-acquire/alignment.json.gz)
retains both clipping endpoints, six counts, both greedy prices and
the independent reachable call thresholds. Reproduction from main
checks those counters and the earlier source inputs.

```sh
p=bench/vldb/wdbench
a=bench/results/vldb-packed-acquire/alignment.json.gz
python3 -B "$p/alignment_exhaustive.py" > exhaustive.json
python3 -B "$p/alignment_replay.py" "$a" > alignment.json
shasum -a 256 "$a" exhaustive.json alignment.json
python3 -B -m unittest discover -s "$p" -p 'test_alignment*.py'
```

* Archive `0beb12630d3123263e8350f17da7d8c6bd1a08751ea6121545fe03d8938b86b9`
* Exhaustive report `444d58d83667676a1399b6608f09e91a73b43f1c71cc058a043f53aa0f2d734a`
* Transfer report `06d1ae5c81c7dac3bf7bf8b3bc6ebe76cd735521bb9c65debb7cc26109a45dc9`

Reconstructing private extents requires the
[original inputs](../bench/results/wd-native-routing/README.md).

```sh
python3 -B "$p/alignment_study.py" "$WDBENCH" "$WDSTORE" new-alignment.json.gz
python3 -B "$p/alignment_replay.py" new-alignment.json.gz > new-alignment.json
cmp alignment.json new-alignment.json
```

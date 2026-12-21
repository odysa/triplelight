# Delay an OPTIONAL seek until the next live root

An OPTIONAL point read that returns zero proves this posting
cannot extend the current binding. If another operator will
supply the next live root, the OPTIONAL side can postpone
repositioning. The [mandatory source](factor_source.md)
provides exactly that guarantee for joined components.

## Execution before and after

```mermaid
flowchart LR
    subgraph Before
        A[Known live key] --> B[Read degree after a match]
        B -->|positive| C[Keep degree]
        B -->|zero| D[Seek at this key]
        D --> E[Hold next ordering bound]
    end
    subgraph After
        F[Known live key] --> G[Read degree after a match]
        G -->|positive| H[Keep degree]
        G -->|zero| I[Record absence at this key]
        I --> J{Another live key?}
        J -->|yes| K[Seek at the new key]
        J -->|no| L[Finish]
    end
```

Enable `TL_OPTIONAL_MASS=defer`, independently of the
[mandatory source controls](factor_compressed.md). The same
[shape and bag rules](optional_mass.md) apply. Single mandatory
postings retain the existing [bounded point policy](factor_follow.md),
since those OPTIONAL streams can supply the next target
themselves. The guarantees below concern components with at
least two mandatory postings and the same live-key stream for
all three comparison arms. They require successful execution
including descriptor and head admission.

Use one head per distinct resolved directed OPTIONAL posting.
In first occurrence order, begin with a seek on odd positions
and a degree read on even positions. Guards, unresolved
predicates and aliases do not change that order. At every
later live key, read the degree directly if the previous live
key matched. A positive answer is consumed once with its
actual multiplicity. A zero answer establishes absence at
this key only. Mark this posting for a seek at the next live
key. A pending head on another posting cannot suppress this
seek. If any other posting matches now, process its correction
as usual, including the absence of this posting. Otherwise
revisit the OPTIONAL heads at the very next live key.

Thus every posting still supplies its exact degree or a
certified zero at every live key. A prior pending key certifies
absence only up to that key. Root weights, group padding,
alias multiplicities and checked arithmetic are unchanged.
A miss on the last live key needs no subsequent seek, even
when that key is the largest identifier. No new head or
witness vector is retained. The two counters record actual
initial degree reads and point misses on which repositioning
was deferred. The latter includes terminal misses.

## Probe bound

One probe is a scalar seek or count. Assume immutable sorted
postings. Write b for the common positive mandatory cost and
d for distinct live keys. Let m resolved repeatable occurrences
use q directed postings. There are g resolved unary guards,
charged at the z keys that need a repeated-degree correction.
For direct D, ordered W and delayed L, the following holds
whether b comes from scanning the mandatory join or from
the positive prefix totals of a successful intersection.

```text
2 L ≤ 3 min(D, W)
```

The d = 0 case is immediate. For d positive, fix one posting
and let X be its number of live matches. Let K and J be the
numbers of ordered and delayed seeks. Partition live keys
into intervals with the same first posting key at or above
the target. Include the interval with no such posting if
nonempty. Ordered seeks once per interval. Delayed seeks
at most once in each, since a seek retains the same head
until that key is consumed or passed. A point hit is either
initial or immediately follows a match. Its interval starts
at this very live key, ends there, and incurs no delayed
seek. If H points hit, then X ≤ J + H ≤ K. At least
one interval is required per alignment. A trailing interval
is additionally required unless the final key aligns.
Writing t for this last alignment bit, K ≥ X + 1 − t.

Let s indicate a point start and F count point misses. Each
such read occurs initially or after a distinct earlier live
match. Hence F ≤ X + s − t. The two posting work totals are

```text
Wᵢ = K + X
Lᵢ = J + X + F
2F ≤ X + K + 2s − 1.
```

The startup terms 2s − 1 sum to zero or minus one. Summing
and adding b + gz gives 2L ≤ 3W.

For comparison with direct, a posting at a live key costs
at most one probe unless a seek returns the target and
requires a degree. Every such pair forces a single point
read at the next live key if present. Thus at most
floor((d+1−s)/2) keys pay twice. The startup order limits
the total number of doubles to ceil(qd/2). This gives

```text
L ≤ b + qd + ceil(qd/2) + gz
D = b + (m+g)d.
```

Since b ≥ 1, q ≤ m and z ≤ d, this proves 2L ≤ 3D.
The common setup absorbs the possible half-probe rounding
loss for q and d both odd. A suffix bound without this
allowance would fail already at one matching key and one
posting. The component inequalities sum through a common
first zero. They do not bound time or physical decoder work.

### Sharpness and negative cases

The [array model](factor_defer.py) checks both prices on all
196,608 binary support assignments at the declared widths.
It prices each ordered posting using the number of distinct
lower-bound ranks. For the delayed policy it advances an
explicit head, charging a seek only if requested. The model
compares aligned keys and checks the price inequalities
before any native measurements. Probe losses against the
cheaper comparator are expected and retained.

* With one posting on alternating live keys and an additional
  posting key between each miss and the following match,
  the delayed policy can spend three probes per two live keys.
  Direct spends two. This approaches the bound as d grows.
* On a full universe of 2r+2 live keys, support at positions
  2, 4, …, 2r gives K = r+1, X = r, W(b) = b+2r+1 and
  D(b) = b+2r+2. The first seek lands on the second key.
  The delayed walk spends a point miss after each alignment
  and seeks at the next live key. Its cost is b+3r+1,
  approaching 3W(b)/2 despite the single-probe margin.
* If every active posting is absent, ordered may need only
  one terminal seek per posting. Delayed can add an initial
  point miss on half of them. Empty and single-key streams
  are included independently.

The [native tests](../../../crates/triplelight-exec/src/agg/count/mass/tests/algebra/probes/defer.rs)
include all ternary degree pairs on three live keys, repeated
and aliased postings, grouped absences, the last native ID,
one stale and one high pending head, every prefix of injected
storage and cancellation errors, and all eligible widths up
to fourteen optional spokes. The common reader tests also
cover interruption after output, refusal, duplicate delivered
keys, recovery, scratch limits and overflow.

## Matching lower bound under current-key access

Fix one resolved OPTIONAL posting, independent leaf and d
distinct ascending live keys. The consumer can know the entire
live sequence and d. At each key it must finish that contribution
before advancing. Its only observations of the OPTIONAL posting
are the exact degree at this key and the first supported key at
or above this key. Each observation costs one unit. There is no
additional support metadata or bound that determines a degree.
The algorithm is deterministic and must be exact for arbitrary
postings. Count only scalar probes and assume a fixed common
setup b, such as two prefix totals and an accepted mandatory
intersection. Place a permanent support key beyond the last live
key to keep the predicate resolved. Allow three distinct leaves
and room in the count domain for all degree choices below.

Construct a response sequence as follows. At a key whose
presence has not yet been fixed, answer a first degree request
with zero and a first seek with the key itself. A seek after a
zero returns the next live key, or the permanent key at the
end. That returned key is now present. A present key has degree
two. Repeated requests see the same responses. No seek skips
a future live key. At completion put precisely the returned
keys and the permanent key in the posting. This single fixed
posting reproduces the transcript, since each seek returned
either the current key or its immediate successor in the
declared sequence. Determinism reproduces all decisions.

Every live key requires a degree observation. At a known present
key, changing degree two to three preserves the support and
changes the answer. At an undecided key, all earlier replies
are compatible with absence or degree two, which give different
padded multiplicities. Every one of the s supported live keys
required a distinct seek because no first degree observation at
an undecided key returned positive. For consumer cost C,

```text
C ≥ b + d + s
D = b + d
W ≤ b + 2s + 1
2C ≥ 3 min(D, W) − (b + 1).
```

The last inequality follows by splitting at d = 2s+1. If d is
smaller use D, otherwise use the displayed upper bound on W.
For growing d and fixed b the best comparator grows on the
hard instances with s proportional to d. More generally, when
s remains small relative to d, the direct lower bound on C
alone makes the ratio exceed 3/2. Thus no deterministic
consumer in this model can guarantee a strictly smaller
asymptotic factor even with constant additive slack. This
statement uses scalable integer domains. The finite inequality
holds whenever the keys and counts fit. It does not cover
arbitrary point probes at future keys, summaries, randomization,
or physical reader costs.

The [transcript checker](factor_defer_adversary.py) verifies
[29,523 sequences](../../results/optional-defer/adversary.json)
for d from one to nine. At each rank it enumerates a degree
alone, degree then seek, or seek then degree. Removing redundant
repeated calls cannot raise cost. All replies replay on one
fixed posting and 401 sequences meet the finite inequality
with equality.

## Measured design

Retain the [twelve earlier controls](factor_source.md), add
the delayed policy on each of the same four root sources
and rotate all sixteen starting positions. Keep the original
graphs, source thresholds and fourteen cases. Append a
single-key intersection with two OPTIONAL postings and
a repeated sparse posting with independent variables.
The denominator is sixteen cases per scale, including two
ineligible controls. Alternate plain and traced starts.
The resulting 16,384 fresh worker processes serve 32,768
initial and repeated requests. Run a single low-priority
worker on a shared host. Keep all outcomes, including refused
posting admissions, tracing overhead and zero-byte ties.

Use the [scalar reducer](factor_compressed_check.py) to verify
the probe inequalities and all successful plans. Compare
lower medians over sixteen starts with direct, ordered, eager
point reads and the cheaper of direct and ordered for each
individual metric. This minimum is an after-the-fact comparator.
Keep the full earlier overlapping denominator in a separate
[replay check](factor_defer_report.py). Report projected frames,
posting bytes and whole-query index bytes separately.

## Observations from the synthetic run

Every one of the 32,768 requests returned the expected typed count.
The [archive](../../results/optional-defer/trials.jsonl.gz)
regenerates the [report](../../results/optional-defer/report.json)
and [matched comparisons](../../results/optional-defer/consumers.json).
The fourteen original cases across twelve earlier policies, two
scales and two phases give 672 overlapping observations. Each
reproduced the prior probe count, index bytes, index reads and
dictionary bytes. Two new cases and the fourth consumer enter
only the new comparison. The two ineligible controls remain
in the archive and outside the 14 eligible cases per scale.

The table sums probes across eligible cases. Repeated requests
reproduced the initial counts. The cursor control reproduced
scalar costs, and auto reproduced packed costs. The minimum
sums the cheaper of direct and ordered separately on each case.

| Roots | Source | Direct | Ordered | Eager | Delayed | Minimum |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 1,024 | Scalar | 36,895 | 40,068 | 34,504 | 34,497 | 33,919 |
| 1,024 | Packed | 15,476 | 18,649 | 13,085 | 13,078 | 12,500 |
| 16,384 | Scalar | 591,295 | 641,028 | 550,504 | 550,497 | 542,239 |
| 16,384 | Packed | 247,316 | 297,049 | 206,525 | 206,518 | 198,260 |

Delayed positioning used more probes than the minimum on 12
cases, tied on one and used fewer on one, at both scales. It
beat eager reads on four cases and tied on ten, saving seven
probes in total on each panel. The main benefit here is the
worst-case guarantee. On the large alternating case with packed
roots, delayed positioning used 49,153 probes versus 32,770 direct,
32,772 ordered and 49,156 eager, a ratio of 1.49994 against the
better fixed policy. On the large sparse case the 93 delayed
probes cost 27 more than ordered and 32,677 fewer than direct.
On the large duplicate-group case delay saved 16,367 probes
against either fixed comparator.

### Physical counters and limitations

The same source produced identical index bytes for all four
consumers on each case, phase and scale. Packed access succeeded
on eleven cases and declined three before output at each scale.
At 1,024 roots the initial packed source reduced index reads
from 203 to 172, increasing bytes from 103,913 to 136,789.
At 16,384 roots it reduced reads from 2,602 to 1,371, increasing
bytes from 1,164,906 to 1,241,486. The large packed projection
read 434,982 payload bytes with 355,840 masked and 9,216 decoded
rows. Initial dictionary bytes were 40,313 and 40,353 respectively
at the two scales. Repeated requests recorded zero index and
dictionary bytes across the eligible cases. Five process intervals
showed any disk reads, 24,576 bytes in total, with no page-ins.
The OS file cache was shared across starts.

On the large packed panel, median CPU times summed over the
fourteen cases were 37.88 ms for delay and 33.71 ms for the
per-case direct or ordered CPU minimum on first access. Repeats
gave 29.55 and 25.31 ms. The highest individual ratio on that
repeat panel was 1.719. The probe bound does not apply to CPU
time. Median traced to plain CPU ratios over the four scale
and phase panels ranged from 1.16 to 2.42. These process counters
come from a shared host. They support a check of instrumentation
cost only.

## Reproduction

Use the [same loader and probe setup](factor_race.md) with worker
revision `09689f67fdbb7281f0d06e391067beb90e9215e9`.
Use two separate empty output directories for replay and collection.

```sh
B=bench/vldb/wdbench
P=bench/results/optional-defer
python3 -B "$B/factor_defer.py" > "$OUT/reference.json"
python3 -B "$B/factor_defer_adversary.py" > "$OUT/adversary.json"
python3 -B "$B/factor_compressed_report.py" --defer "$P/trials.jsonl.gz" "$OUT/report.json"
python3 -B "$B/factor_defer_report.py" "$OUT/report.json" "$OUT/consumers.json"
for file in reference adversary report consumers
do
  cmp "$P/$file.json" "$OUT/$file.json"
done
python3 -B -m unittest discover -s "$B" -p test_factor_defer.py
nice -n 10 python3 -B "$B/factor_compressed.py" --defer "$NEW/trials.jsonl.gz" \
  "$LOADER" "$WORKER" "$(cat "$WORKER/revision")"
```

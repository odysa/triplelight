# When does a degree read save an OPTIONAL seek?

`TL_OPTIONAL_MASS=follow` adds one decision to the [ordered walk](factor_joined.md).
When a live mandatory key is known and a physical OPTIONAL head
needs to advance, the executor can count that key directly.
A positive count replaces a seek and a degree read with one read.
A zero count still needs the original seek to recover the next
candidate. The mode is opt-in. All earlier schedules remain available.

## Execution before and after

```mermaid
flowchart LR
    subgraph Before
        A[Live target] --> B[Seek lagging posting]
        B -->|same key| C[Read degree]
        B -->|higher or exhausted| D[Hold next position]
    end
    subgraph After
        E[Same target] --> F{Attempt point read?}
        F -->|yes| G[Read target degree]
        G -->|positive| H[Consume this degree]
        F -->|no| I[Original seek]
        G -->|zero| I
        I -->|same key| J[Read degree]
        J --> H
        I -->|higher or exhausted| K[Hold next position]
    end
```

The [recognizer and bag semantics](optional_mass.md) stay fixed.
In particular, directed posting aliases share physical access while
each occurrence contributes its own independent choices to its
group. A failed group keeps one copy of the mandatory binding.
The same checked operations accumulate the same corrections.
Storage failures and cancellation abort the query. A reserved head
can hold the positive degree immediately, using the same space.
The head and descriptor refusal rules are unchanged.

A successful point read proves the ordered seek would have returned
the exact target. The mandatory side holds this key, so the degree
is consumed immediately. Any later seek starts strictly above this
key, even for a cursor that skipped the physical seek. A zero point
read adds one count and leaves positioning to the ordinary seek.
Inducting over targets gives identical pending keys, turns, groups
and corrections through exhaustion or the largest representable key.

## Comparing complete schedules

One logical probe is a cursor or snapshot seek or count, including
a terminal seek. Use successful executions on the same immutable
graph, with the same spoke order and no head refusal. The metric
excludes dictionary access, scalar work and all work inside a probe.
Let D and E denote forced direct and exception work, W ordered
`joined` work and A `follow` work. Here n counts mandatory patterns,
d distinct live roots and g resolved unary OPTIONAL guards.
There are m resolved repeatable OPTIONAL occurrences among which
q directed postings are distinct. Unresolved terms incur no count.
For H successful and F unsuccessful point reads, the coupling gives

```text
seeks(A) + H = seeks(W)
counts(A) = counts(W) + F
A = W + F − H.
```

The plan reports `point_reads`, `point_hits` and external `credits`.
No state transfers across components. With no repeatable posting
or an empty mandatory side the optimization makes no attempt.
The component bounds sum through a common first zero.

### One mandatory posting

Begin with zero credit. Permit a point read when the balance is
positive. A hit adds one and a miss spends one. The walk can also
add C = M + K + Y units from three disjoint sources.

* M counts pending OPTIONAL posting keys overtaken by the
  mandatory cursor and discarded without a degree read.
* K counts the extra aligned physical postings beyond the first at
  each meeting strictly below the maximum identifier.
* Y counts meetings with a degree above one when the mandatory
  weight is known from a unary posting.

Thus F ≤ C + H. For the [single posting](factor_intersection.md)
and [merged posting](factor_union.md) comparisons, P counts OPTIONAL
roots, T terminal seeks and Z repeated roots, summed over occurrences.
The z live roots with some repeated degree require all g guards.
The forced exception work satisfies E ≥ 1 + 2P + T + Z + gz.

For m = 1, K = 0. Strict alternation bounds ordered seeks by
2(P + T), including the last candidate rule. There are at most
P − M OPTIONAL degree calls and at most Z − Y mandatory degree
calls. This yields W + C ≤ 1 + 2(P + T) + P + Z + gz ≤ 3E/2.

For m ≥ 2, OPTIONAL seeks are bounded by P + T and mandatory
seeks by 1 + P − K. Each successful union result serves as
one candidate even when multiple physical postings align.
If T = 0 all occurrences contain the maximum identifier. At least
one extra unit is saved there, because the maximum counts at most
once in the union and contributes no K. This also covers aliases
and a maximum never visited. The same degree bounds give

```text
A ≤ W + C ≤ 2 + 3P + T + Z + gz − 1[T = 0] ≤ 3E/2.
```

Against D there are at most q OPTIONAL counts per live key.
A miss and an aligned degree on that posting are mutually exclusive.
The single-posting last candidate can require one extra degree and
one unary membership lookup. In that case the run ends on the
OPTIONAL turn. With mandatory terminal bit t = 1 there are at most
2d ordered seeks. If t = 0 the mandatory cursor still has an
unvisited maximum and at most 2(d − 1) seeks occurred. Both extras
therefore fit the 2(d + t) allowance. With b indicating a binary
mandatory posting, the old comparison still holds

```text
D = 1 + (1 + m + b + g)d + t
A ≤ 1 + (1 + 2q + b + g)d + t                 for m ≥ 2
A ≤ max(1, (1 + 2q)/(1 + m)) D               for m ≥ 1.
```

Dense unit degrees on one posting with no other credit can leave
the walk identical to W, approaching 3D/2.

### Several mandatory postings

Try a point read exactly when the posting matched the immediately
preceding live root. Each attempt has a distinct earlier match.
Write X for the sum of live overlaps across the q physical postings.
Every miss also corresponds to a distinct gap. Thus F + H ≤ X
and F ≤ qd − X. The [ordered comparison](factor_joined.md)
gives W ≥ B + 2X, where mandatory work B ≥ nd. For d positive,

```text
A ≤ W + min(X, qd − X)
A/W ≤ 1 + min(X, qd − X)/(nd + 2X) ≤ 1 + q/(2(n + q)).
```

The maximum occurs at X = qd/2. Alternating present and absent
keys in every posting attain this limit as d grows. A miss seeks
past the absent key and holds the next present one. For dense
coincident postings with m = q, g = 0 and unary mandatory patterns,
A = D + q while W = D + qd. Every posting still incurs at most
one seek and one count per live key. Combining these statements
with W ≤ E gives

```text
A ≤ min(max(1, (n + 2q)/(n + m)) D, (1 + q/(2(n + q))) E).
```

This weakens the earlier comparison against E. Neither bound
predicts how many physical bytes a snapshot must read.

## Independent checks and diagnostic design

The [array model](factor_follow.py) checks the coupling and bounds
on [534,004 assignments](../../results/optional-follow/reference.json).
Single mandatory vectors include groups, aliasing, unary guards,
binary roots and a possible final maximum. Joined vectors isolate
the live support interaction using common work n(d + 1). Every
family contains both probe increases and reductions relative to W.

Keep the [previous 24 cases](factor_joined.md) and append a separate
domain for six dense, alternating and mixed cases. The two graphs
have 13,920 and 221,280 triples. Check the earlier graph prefix and
each old case's direct, exception and ordered probe totals. New
store bytes can differ because the graphs grow. Check each request
against the construction count and require the exact coupling
identities for every plan. Explicit mapping enumeration checks the
six additions at the smaller size.

Run direct, exceptions, joined and follow at four rotated starts.
Pair plain and traced workers and issue initial and repeated
requests. This yields 1,920 worker starts and 3,840 requests.
Retain all outcomes, including the two inactive controls at each
scale. Over the 28 active cases compare with W and the cheaper
forced method for each metric. Report lower medians over four
observations, preserving ties, losses, process CPU, transport,
tracing overhead, index and process I/O. Follow the [same limits
and collection protocol](factor_race.md) on a shared host with one
low-priority worker. Timing has diagnostic value only.

## Paired diagnostic

The [capture](../../results/optional-follow/trials.jsonl.gz)
contains 3,840 correct typed scalars over 1,920 starts. The
[reduced report](../../results/optional-follow/report.json)
retains both inactive controls. Those follow the forced exception
baseline exactly. Old probe totals matched for all 24 prior cases.

At both scales 24 of 28 active cases attempted point reads.
Compared with W, ten used fewer probes, four tied and fourteen
used more. Total probes fell because a few dense joins saved
many seeks. Against direct, nineteen cases used fewer, one tied
and eight used more. Against the better forced method, twelve
used fewer, one tied and fifteen used more.

| Roots | Direct | Exceptions | Ordered | Follow | Hits | Misses |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,024 | 96,385 | 155,681 | 55,598 | 46,531 | 11,260 | 2,193 |
| 16,384 | 1,540,225 | 2,467,361 | 869,678 | 722,371 | 180,220 | 32,913 |

On the larger graph the dense joined case saved 32,734 probes,
leaving 65,477 against 65,475 direct. With two independent uses
of the same dense posting the count fell from 65,539 to 49,156
probes. The alternating joined case instead paid 16,384 misses
and no hits. Its 81,925 probes against 65,541 ordered approach
the 1.25 bound for n = q = 2. The dense single posting with
degree one had no credit. It paid 49,154 probes against 32,770
under both forced methods.

At each scale and in every active case both ordered schedules
read identical index byte counts. Initial totals were 167,217
and 1,546,495 bytes. Every repeat read zero new index bytes.
On the large graph the worst initial ratio versus the smaller
forced byte count was 1.939. The OS attributed no disk reads
or page-ins. These observations concern the shared cache state.

Each cell below gives the lower median and maximum paired ratios
over 28 active cases using plain workers. The first two compare
with the ordered schedule and the third with the cheaper forced
method by CPU.

| Roots | Request | CPU vs W | Elapsed vs W | CPU vs cheaper forced |
| ---: | --- | ---: | ---: | ---: |
| 1,024 | Initial | 0.976 / 1.218 | 0.979 / 1.293 | 1.023 / 1.308 |
| 1,024 | Repeat | 0.934 / 1.931 | 0.930 / 1.899 | 1.046 / 1.872 |
| 16,384 | Initial | 0.985 / 1.403 | 1.011 / 1.425 | 1.012 / 1.509 |
| 16,384 | Repeat | 0.966 / 1.975 | 0.968 / 2.053 | 0.991 / 1.794 |

For the large single dense nonunit posting, 16,383 fewer logical
probes still cost 2,451,833 ns of repeat CPU against 1,557,417 ns
ordered. The ordinary paired cursor can reuse its position for the
degree call. A point read through the snapshot can pay a different
physical cost. Median transport CPU was 8,708 and 8,167 ns.
Median traced-to-plain CPU ratios over the 112 case and mode
pairs were 1.157 and 1.147 on small initial and repeat requests,
then 1.033 and 1.023 on the larger graph. The largest elapsed
tracing ratio was 3.113. These shared-host results justify
keeping the experiment separate from the default policy.

## Reproduction

Build `factor_probe` at `b5abbe41f6eb871dcf5391640e591e7d81d79e49`
using the [original recipe](factor_race.md). Replay the aggregate
from the evidence revision. Set `OUT` to an empty directory.

```sh
B=bench/vldb/wdbench
P=bench/results/optional-follow
python3 -B "$B/factor_follow.py" > "$OUT/reference.json"
cmp "$P/reference.json" "$OUT/reference.json"
python3 -B "$B/factor_race_report.py" --follow "$P/trials.jsonl.gz" "$OUT/report.json"
cmp "$P/report.json" "$OUT/report.json"
python3 -B -m unittest discover -s "$B" -p test_factor_follow.py
```

For a new shared-host diagnostic on Darwin use another empty
output directory. The loader, worker and measurement settings
follow the [same protocol](factor_race.md).

```sh
nice -n 10 python3 -B "$B/factor_race.py" --follow "$NEW/trials.jsonl.gz" \
  "$LOADER" "$WORKER" "$(cat "$WORKER/revision")"
python3 -B "$B/factor_race_report.py" --follow "$NEW/trials.jsonl.gz" "$NEW/report.json"
```

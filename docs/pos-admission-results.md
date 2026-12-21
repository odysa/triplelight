# Which pending output should leave the pool?

The [registered two-step score with singleton admission](pos-admission-protocol.md)
**increased forecast calls by 3.0% on the original 21 placements and
35.3% on four held-out synthetic traces**. It reduced calls on bursts
and skew. It failed under pressure from slots or unusually large
records. We keep the previous writer policy.

These are standalone forecasts. No code in the storage engine
changed. Every count includes the two file-end writes and actual
splits at 64 vector views. The [receipts](../bench/results/vldb-pos-admission-v1/)
contain raw worker output for all 564 schedules and each execution's
resource counters. Only the historical baseline has physical write
comparisons on the original panel.

```mermaid
flowchart TB
    subgraph Before
      P[Prefix needs pages or a new slot] --> X[Retire a largest prefix]
      X --> R[Retry]
    end
    subgraph After
      A[Same pressure event] --> W[Score all pending prefixes]
      W --> N{Fresh singleton eligible?}
      N -->|Yes| C[Also score the new continuation]
      N -->|No| S[Select highest score]
      C --> S
      S -->|Pending prefix| E[Retire its two spans and retry]
      S -->|Fresh singleton| D[Write it directly and preserve pending work]
      E --> L[Count requests and copied bytes]
      D --> L
    end
```

## Isolating the effects

The [score definitions](pos-admission-protocol.md#candidates-and-costs)
were frozen before generating the four transfer cases. Suffix 0
retains compulsory admission. Suffix 1 allows a fresh singleton to
bypass. `size0` is the earlier largest-prefix policy. `two1` is the
registered candidate. Each cell sums write calls over its panel.
The extra and vetoed placements are counterfactual. The scale case
is the existing synthetic 96-chain, 4,896,750-frame stress trace.

| Policy | 21 original | 12 extra | 9 vetoed | 4 held out | Scale |
|---|---:|---:|---:|---:|---:|
| size0 | 1,084 | 628 | 400 | 4,368 | 1,053,118 |
| size1 | 1,084 | 628 | 400 | 4,388 | 1,053,118 |
| next0 | 2,507 | 1,686 | 736 | 4,282 | 1,763,979 |
| next1 | 2,430 | 1,578 | 714 | 4,270 | 5,940,012 |
| area0 | 1,147 | 668 | 422 | 4,016 | 1,053,118 |
| area1 | 1,147 | 668 | 422 | 4,017 | 1,053,118 |
| step0 | 1,117 | 645 | 416 | 3,976 | 1,053,118 |
| step1 | 1,117 | 645 | 416 | 3,976 | 1,053,118 |
| two0 | 1,117 | 646 | 414 | 5,940 | 1,053,124 |
| two1 | 1,117 | 646 | 414 | 5,910 | 1,053,124 |
| future0 | 1,104 | 639 | 406 | 5,712 | 1,053,182 |
| future1 | 1,104 | 639 | 406 | 5,736 | 1,053,182 |

On the original panel `two1` improves three cases, ties eight and
worsens ten. All three wins come from SP². Only SP² unpriced improves
both calls and staging bytes. All 21 cases report zero singleton
bypasses for `two1`. The effect there comes entirely from eviction.
Enabling the second step reduces pairs from 537 to 535 but leaves
calls at 1,117 because vector fragmentation offsets the change.

| Control | Pairs | Staging bytes | Grants | Peak slots | Peak pages | Inspected | Second step |
|---|---:|---:|---:|---:|---:|---:|---:|
| Original size0 | 521 | 20,321,102 | 40,141 | 20 | 496 | 1,393 | 0 |
| Original two1 | 535 | 20,317,559 | 40,125 | 19 | 496 | 1,433 | 1,375 |
| Held out size0 | 2,175 | 24,539,373 | 50,353 | 96 | 496 | 128,195 | 0 |
| Held out two1 | 2,936 | 24,535,335 | 51,209 | 96 | 496 | 201,253 | 200,779 |
| Scale size0 | 526,558 | 2,683,414,068 | 5,423,290 | 96 | 496 | 45,603,365 | 0 |
| Scale two1 | 526,561 | 2,683,417,904 | 5,423,307 | 96 | 496 | 45,710,855 | 45,710,104 |

Grants are cumulative 512-byte pages. Inspected counts candidates
scored under pressure. Coverage of the second step counts candidates
for which a second continuation fits the whole arena. Neither count
measures CPU time. The original schedules have eight mandatory
oversize cuts apiece in aggregate. Pressure cuts rise from 157 to
171. The held-out policies each encounter one mandatory cut.
Pressure cuts rise from 1,952 to 2,685 and `two1` bypasses 28
additional singletons.

## Transfer and a diagnostic optimum

| Trace | size0 calls | step1 calls | two1 calls | two1 minus size0 staging bytes |
|---|---:|---:|---:|---:|
| Bursts | 790 | 653 | 651 | −63 |
| Slots | 2,494 | 2,208 | 4,026 | −3,975 |
| Outliers | 780 | 835 | 956 | 0 |
| Skew | 304 | 280 | 277 | 0 |

The single-step score is the best aggregate held-out result in this
table. This observation is retrospective. Future validation would
need new traces. The second continuation changes a current choice
by pricing a hypothetical later terminal, even when the next record
arrives soon. Its fixed-terminal split identity does not optimize the
future schedule. The slot result gives a diagnostic. Retaining an
adjacency costs one pending slot over its half-open time interval.
The [latest-finish exchange argument](pos-buffer-protocol.md)
gives a lower bound of 841 pairs if page capacity is relaxed. The
`next1` policy reaches **841 pairs and 1,684 calls** with a peak of
355 pages in this case. Hence it attains the minimum in this model
on that input.

Applying the same rule to the scale trace raises calls by a factor
of 5.64. It bypasses 2,796,153 fresh singletons and stages
1,151,097,564 bytes. The scale trace keeps presenting new chains
whose next event is later than those of the resident chains.
Discarding those new continuations avoids many copies but destroys
the consecutive output runs that would have amortized the calls.
A controller must distinguish sparse occupancy with slot exhaustion
from exhaustion of the page budget.

## Reproduction and caveats

The [protocol](pos-admission-protocol.md) and
[generators](../bench/vldb/packed_study/admission_inputs.py)
are pinned at `b0f0711769b9897a9c4bf83eca3b754c1bf9440d`.
The worker was frozen at `9823ae831b5b9879399a48ec77e0c1ec80f1eca3`.
Rebuild with rustc 1.100.0, edition 2024. Run the checks from the
repository root with Python 3.14.5. The release checker also accepts
the original plain JSON files.

```sh
set -eu
p=bench/vldb/packed_study
result=bench/results/vldb-pos-admission-v1
python3 -B "$p/check_admission.py" "$result" --verify "$result/summary.json.gz"
python3 -B -m unittest discover -s "$p" -p 'test_admission*.py'

out=$(mktemp -d)
rustc +1.100.0 --edition 2024 -O -D warnings "$p/buffer_replay.rs" -o "$out/replay"
for g in synthetic-v5 synthetic-v6 sp2-v6 citations-v6 ontology-v6 compact-v6
do
    python3 -B "$p/admission_replay.py" "$out/replay" "$out/$g.json" \
        --journal "bench/results/vldb-pos-journal-v1/$g"
done
for g in bursts slots outliers skew synthetic-96x512
do
    python3 -B "$p/admission_replay.py" "$out/replay" "$out/$g.json" --generator "$g"
done
python3 -B "$p/check_admission.py" "$out" --verify "$result/summary.json.gz"
```

The worker recomputes all 73 original journal verification records
per journal. The [independent Python model](../bench/vldb/packed_study/admission_model.py)
uses explicit rank ranges, arrival gaps and free-page sets. It matches
all sixteen counters for each of the 552 schedules on the six journals
and four transfer traces. On the large artificial trace we check the
input digest, the baseline against the previous release, the
[departure lower bounds](pos-departure-proof.md) and accounting
invariants for all twelve policies. There is no independent page-by-page
reconstruction of the eleven scale variants here.

The machine was a shared Darwin arm64 host. The worker covering all
twelve scale schedules recorded 90,963,968 bytes of peak RSS and
21.59 seconds elapsed, including the input pipe. This includes
simultaneous bookkeeping for alternative layouts. These are resource
receipts only. There are no throughput or cold-cache claims, no new
store builds and no WDBench results in this experiment.

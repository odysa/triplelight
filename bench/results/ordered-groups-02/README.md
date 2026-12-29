# Does grouped projection still help when execution order changes?

A dependency review asks which local packages can reach the supplier of each
changed dependency. Many events share a supplier. The engine can answer one
reachability question per distinct pair of endpoints, yet the caller needs a
separate row for **every matching event**, in lexical order. This experiment
tests how long the engine can keep that work grouped.

On 160 ordered queries, retaining groups through projection reduced total
request time against packing after expansion. In the embedded Rust API, the
grouped packed sort **F** used **37% less time** and the lexical mask **M**
used **51% less**. On HTTP the reductions were **13% for F** and **18–19%
for M**. These rounded figures span the first and repeat passes. HTTP includes
serialization and a loopback round trip.

We ran each request sequence twice with the four execution strategies in
opposite orders. Both candidates cleared the time, project, p99 and memory
criteria on both APIs and passes. The aggregate improvement coexists with
individual slowdowns, including a **20.43×** outlier.

![Time ratios across eight matched rosters. Both candidates clear all primary screens. The secondary comparison of M against F misses the HTTP time target on both passes.](ratios.svg)

## What the four strategies do

All four use the same grouped reachability producer. **A** expands matches
and sorts ordinary rows. **W** also expands first, then packs sort keys.
**F** encodes the active events and local packages once and assembles
packed keys from those groups. **M** orders the groups and emits the
matching pairs directly from a mask.

The [diagnostics](diagnostics.tsv) show what gets reused. A pass has
4,808,212 candidate slots, 1,769,228 endpoint pairs and 530,508 matching
pairs. F and M encode 80,776 group entries. All strategies must return
2,349,092 ordered rows. F/W tests group encoding before packed sorting.
M/W also changes how matches are ordered. Its gain includes both changes.

This is a fresh trial of a corrected implementation with stricter eligibility
and fallback handling. The [earlier exploratory trial](../ordered-groups-01/README.md)
informed the design. All timings and comparisons below come from this trial
alone. Both trials use the same public workload and ordered references. The two
trials do not isolate the effect of the implementation changes.

## Results by API and pass

Ratios are candidate time divided by W time. Smaller is better. Each cell
uses 16 blocks of 160 requests per strategy. Each primary screen requires
a geometric mean total below 0.90, each project below 1.05, and p99 and peak
RSS at most 1.05. A slower form has a median of the 16 within-block ratios
above one.

| Interface | Pass | F/W total | M/W total | F/W p99 | M/W p99 | Slower forms F / M out of 160 each |
|---|---|---:|---:|---:|---:|---:|
| Rust IDs | first | 0.631 | 0.493 | 0.544 | 0.413 | 1 / 1 |
| Rust IDs | repeat | 0.628 | 0.486 | 0.544 | 0.390 | 4 / 2 |
| HTTP | first | 0.871 | 0.807 | 0.841 | 0.749 | 23 / 9 |
| HTTP | repeat | 0.866 | 0.823 | 0.848 | 0.842 | 11 / 15 |

On repeat, W, F and M respectively delivered **822, 1,309 and 1,691**
Rust ID queries/s on the request clocks. HTTP reached **277, 320 and 337**.
Including setup, exports, validation and cleanup over both passes, M reached
330 queries/s for IDs and 222 for HTTP. The [latency table](latency.tsv)
also gives absolute p50, p95, p99 and maxima. Each [worker](workers.tsv)
covers two passes. Peak RSS ratios were 0.998 for both candidates on IDs,
0.935 for F and 0.931 for M on HTTP.

### Where the result weakens

- Both candidates beat W on total time in every primary block. All primary
  screens still passed when we omitted any [single block](blocks.tsv),
  [matched roster](rosters.tsv) or [roster and its mirror](mirrors.tsv).
  On the small `rg` project, first-pass HTTP total time increased by
  0.2% for F and 0.3% for M.
- Across the eight primary cells, **66 of 1,280** form comparisons had a
  [slower ordinary median](losses.tsv). To test sensitivity to arm order,
  we combined each same-roster reversal on the log scale. This gave
  [78 slower matched medians](matched-losses.tsv). Of the 1,280 comparisons,
  29 had slower medians in both order subsets and 28 also had slower matched
  medians. These criteria measure different things.
- The [change of median](centers.tsv) accounts for two fewer losses when
  switching from the arithmetic midpoint to the geometric midpoint of the
  same two central ratios, leaving 64. Pairing opposite orders then removed
  15 losses and added 29. Across all three summaries, 49 form comparisons
  consistently lost. Only one primary form lost on all eight roster
  pairs, `s-review-rg-03-add` for first-pass HTTP F/W. Its matched ratio was
  1.099. [Position summaries](order-effects.tsv) describe sensitivity without
  identifying its cause.
- No primary median exceeded 1.5, but **257 of 20,480** individual primary
  comparisons [exceeded that ratio](spikes.tsv). The largest was the first
  query in Rust block 6, `i-review-rg-01-drop`, at 8.068 ms for M against
  0.395 ms for W. The [net action losses](action-losses.tsv) retain time
  differences summed across the four spellings.
- [All 24 screens](screens.tsv) include the controls. M/F reduced HTTP time
  on both passes, but its 0.926 and 0.950 ratios missed the 0.90 criterion.
  Only F/W and M/W were co-primary.

## Reproduce the comparison

From this directory, use Python 3.12 or 3.14 with the standard library.
The replay runs offline and requires no database or measured binary.

```sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror replay.py --self-test
run=$(mktemp -d)
python3.14 -IBS -Werror replay.py --output "$run/tables"
```

Replay checks 5,120 diagnostic and 40,960 timed calls and rebuilds all
derived tables and the chart byte for byte. All 46,080 calls matched the
reference. None were missing, refused, incorrect or timed out. The optional
output includes the schedule, all wins, every slower observation and all
per-form center and order comparisons. The output directory must be new.

For a separate answer check, follow the [workload instructions](../ordered-groups-01/source/README.md)
using the [24 lockfile commitments](../ordered-groups-01/source/locks.tsv).
They include a Jena ARQ check and Rust and HTTP examples. Point `review` at
the generated directory containing `inputs` and run

```sh
python3.12 -IBS -Werror replay.py --source "$review" --self-test
```

This verifies the queries and graph, computes positive-length reachability
from the triples and reconstructs both the sorted terms and exact JSON bytes.
The [protocol](PROTOCOL.md) defines the clocks, estimands and receipt format.

**Scope.** One machine, one serial caller, one immutable disk store and
40 deliberately selected actions with four related spellings each. This
panel has unique all-IRI rows. It does not establish performance on duplicate
tuples, LIMIT, cold OS caches, concurrent service, billion-scale graphs or
other engines. These measurements do not establish general superiority or justify
changing defaults. A practical selection rule would need to predict reuse
before projection. The counters used here are observations after execution.

# Bounded replay for nonunit path weights

The [first unary factor panel](unary_factors.md) shows an expensive
case of output growth. In one wide diagnosis the difference between
1,187,285 surviving mappings and 1,193,507 copies led to two live
output allocations. This follow-up was designed after seeing those
measurements. The old panel remains frozen and all earlier settings
are available.

```mermaid
flowchart LR
  subgraph Before
    A[Weight each BGP candidate] --> B[Retain positive bindings]
    B --> C[Reserve one row per survivor]
    C --> D[Probe weights again and grow on excess]
    D --> E[Complete answer]
  end
  subgraph After
    F[Weight each BGP candidate] --> G[Retain positive bindings]
    F --> H[Save only weights above one]
    G --> I[Exact checked total]
    H -->|All entries admitted| J[Sort and deduplicate keys]
    J --> I
    H -->|Refusal| K[Discard all exceptions]
    K --> C
    I --> L[Reserve final rows once]
    L --> M[Replay every complete binding]
  end
```

## Admission and correctness

`TL_FACTOR_PATH=compact` admits the same shapes as `both`. The sparse
inverse access and scalar Boolean tests retain their previous paths.
Only the point evaluator of a bag expression can construct an
exception table. The program still uses a single active snapshot.
Existing open and returning path operators make their choices first.

Fix a key $x$ and its path multiplicity $w(x)$. All accesses to that
key in one evaluation produce the same multiplicity. Record a pair
$(x,w(x))$ whenever $w(x)>1$. An immediately repeated saved key can
be skipped. At the end of BGP evaluation, sort the records by key
and deduplicate. Repeated probes must never be added into the
recorded weight. Further occurrences arise from independent BGP
witnesses.

Each surviving mapping has a key which passed the producer's positive
test. This is true also when the producer tested a prefix once on
behalf of several later matches. In a complete exception table the
key is present with its exact weight or absent with weight one.
Indeed, a missing positive key with larger weight would have caused
an insertion during its successful test. Entries for prefixes with
no surviving extension are harmless. The subsequent scan sums the
weights over complete bindings with checked addition. A second scan
emits each binding consecutively at its own weight. The table is
independent of producer order. Projection, hidden sequence witnesses
and duplicates keep their original positions.

## Space and refusal

Let $B$ be the remaining query allowance when the table opens, or
infinite without a budget. Admit at most
$E=\min(131072,\lfloor B/256\rfloor)$ saved records before sorting.
Adjacent repetitions of the last saved key do not consume records.
An admitted pair on this 64-bit build is 16 bytes. Growing the vector
charges both capacities, and the final capacity stays charged even
when deduplication reduces the length. The proof table and point
memo are dropped before reserving the expanded answer.

If the next insertion exceeds the cap, growth is refused or a count
exceeds the host index range, discard every recorded pair and
continue with ordinary point replay. A partial table cannot prove
that a missing weight is one. A checked total or answer reservation
failure abandons the speculative route and returns the original
input to the ordinary evaluator. Interrupts and storage errors
propagate. No partially constructed answer is exposed.

For $R$ survivors and $e$ saved records, the complete index costs
$O(e\log(e+1)+R\log(e+1))$ comparisons in addition to output
copies. The worst input has many distinct nonunit keys, or a small
set of nonunit keys separated by one another. It can fill and discard
the table, spend extra space during selection and still recompute
every weight. No process-memory or latency guarantee follows from
the saved allocations.

## Follow-up design

Eight additional attempts on `c2rpqs/526` use the [original
protocol](unary_factors.md) with its wide 2,000,000-row, 256 MiB
result limits. The 96 MiB query allowance covers executor reservations.
The separate serialization buffer, checker and storage cache remain
outside it. Use fresh workers from one new binary and set
`TL_CRJ_SELECT=bound` for every query. At 1,024 MiB, run `both`,
`compact`, `compact`, `both`. Repeat at 96 MiB. The latter budget
lies between the prior double-allocation peak and the expected
single-allocation peak. This is a training test of a known failure
mechanism. Keep timeouts and memory failures. Check successful
outputs against both the independent single-blank HDT reference and
the complete original physical order hash. Use the same build command
as in the first panel and add `--compact` to its capture command.
The verifier detects the prior receipt checksum in the metadata.

## Adversarial and composition checks

* A 128-source fixture has one extra copy. The compact arm succeeds
  at 7,272 bytes, with 2,048 flat ID bytes, a 64-byte exception
  allocation and 129 rows of 40 bytes. At 7,271 bytes the attempt
  declines. Every delivered answer is compared in full order.
* Giving every source two witnesses fills the 127-entry allowance
  at 32 KiB. The next insertion invalidates the complete prefix.
  Point replay then produces all 256 rows. This case checks both
  settings of guarded BGP selection.
* A separate reservation consumes all but 127 available bytes after
  four entries. Growing to eight needs 128 further bytes while the
  old allocation remains live. Refusal releases the four entries.
  Another test checks a nonunit count larger than the host index
  range, overflowing totals and the output-byte product.
* Interrupts inside index construction and after 4,096 scanned
  survivors release every staged reservation. The existing one-shot
  storage faults remain fatal. A prior failure cannot be hidden by
  falling back and repeating the probe.
* One UNION query combines a returning walk with
  `TL_CRJ_CLOSED=packed`, an open repeated path with
  `TL_CRJ_OPEN=compact`, and a unary alternative with two nonunit
  keys. Its three branch counts are 1, 11 and 11. The test checks
  all three operator traces and the multiplicities of every projected
  subject in the 23-row bag.

## Separate boundary prediction

After the two 1,024 MiB compact confirmations and before opening
either tight cell, freeze a four-attempt boundary check. This
prediction uses three concurrent allocations from the first panel.

| Retained allocation | Slots | Bytes per slot | Bytes |
| --- | ---: | ---: | ---: |
| Flat survivor rows | 2,097,152 | 16 | 33,554,432 |
| Nonunit table | 8,192 | 16 | 131,072 |
| Complete output | 1,193,507 | 40 | 47,740,280 |
| Predicted peak | | | 81,425,784 |

At 78 MiB the allowance exceeds the prediction by 363,144 bytes.
At 77 MiB it falls short by 685,432 bytes. Predict full typed
and ordered success at 78 MiB, and a speculative decline followed
by a memory limit at 77 MiB. The latter depends on the fallback
behavior. Neither prediction follows solely from an output count.

Use the identical worker built from
`25d21badb6fbb4e7569128acaaca7cccdc5f6903` and the same wide limits.
Set `TL_FACTOR_PATH=compact` and hold `TL_CRJ_SELECT=bound` fixed.
Use a new private destination and replace the capture flag
`--compact` with `--boundary`. Pass the worker source revision as
`--revision`. Run in order 78, 77, 77, 78 MiB and retain all outcomes.
This check is conditional on having at least seven minutes left in
the assigned read window at launch. It is a separate training panel.

## Results

The [eight paired attempts](../../results/vldb-bound-selection/compact.jsonl)
use the worker built from `25d21bad`. The [four boundary
attempts](../../results/vldb-bound-selection/boundary.jsonl) add the
driver registration from `3c36b07d`. Both records carry the same
worker SHA-256 and original panel checksum. The boundary panel
started at 15:24:41 UTC on 21 December 2026, more than ten minutes
before the assigned window closed.

The ordinary weighted arm and the bounded arm each completed both
1,024 MiB attempts. Every compact completion uses the same 8,074
support keys and 115,858 logical support probes. Only 4,715 keys need
a weight above one. The table avoids 1,187,285 recomputed weights
and 2,332,352 terminal tests. The answer still includes every one
of the 6,222 extra copies. Each completed run records 2,387,014 rows
at materialized graph-pattern boundaries, two observations of the
same 1,193,507-row result.

| Quantity on a 1,024 MiB completion | Ordinary weighted | Compact |
| --- | ---: | ---: |
| Weight calls | 2,992,815 | 1,805,530 |
| Terminal tests | 5,880,804 | 3,548,452 |
| Surviving bindings | 1,187,285 | 1,187,285 |
| Final rows | 1,193,507 | 1,193,507 |
| Peak query reservations in bytes | 176,159,704 | 81,425,784 |

The decrease of 94,733,920 bytes is 53.8% of the ordinary weighted
peak. At 96 MiB both ordinary weighted attempts declined and then
hit the query limit. Both compact attempts completed. Lowering the
query limit left the successful compact ledger unchanged except
for the limit field.

Both 78 MiB attempts returned the full answer at exactly the
predicted 81,425,784-byte peak. Both 77 MiB attempts declined and
then hit the memory limit. The six compact completions across the
two panels have identical ledger fields except for the limit, and
identical operator counters. All eight successful responses across
the two panels agree with the independent single-blank bag check
and the original physical body hash. The reference comparison
checks typed multiset equality after normalizing the sole blank
label. The order comparison separately checks the SHA-256 of the
complete original worker bytes, before label normalization. There
is no external order oracle. All four failed attempts expose
no partial answer. No attempt spilled, leaked scratch or retained
a query reservation after return.

This check locates an adjacent integer-MiB boundary for the tested
implementation, input and representation. It does not locate an
exact single-byte admission threshold on the real graph. The local
triples, worker and results are the same between the two panels.
The query was selected in light of the previous measurements.
These observations cannot support a workload-wide success rate or
an elapsed-time claim.

### Checking the archived panels

```sh
python3 -B -m unittest bench.vldb.crj.test_unary_factors
for panel in unary compact boundary
do
    python3 -B -m bench.vldb.crj.unary_factors verify \
        "bench/results/vldb-bound-selection/$panel.jsonl" --hdt-answers "$HDT_ANSWERS"
done
```

Set `HDT_ANSWERS` to the independent full reference described in
[the original experiment](unary_factors.md). The tests also pin
both public receipt checksums and check all successful typed
answers against the recorded projection.

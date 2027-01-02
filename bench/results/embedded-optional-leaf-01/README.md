# Acquire the compressed leaf dictionary only at first use

A query can reserve the largest qualifying predicate dictionary and still
finish without constructing one. This experiment separates the traversal's
required memory from a single optional request at the first qualifying row.
The previous projection and its selection threshold are unchanged.

## 240 original multi-pattern requests

| Same binary and schedule at 16 MiB | Up front | At first use |
|---|---:|---:|
| Completions | 171 | 171 |
| Timeouts | 69 | 69 |
| Total request seconds | 179.901 | 180.259 |
| Completions/s | 0.9505 | 0.9486 |
| Mean request peak reservation in bytes | 201,016.73 | 94,749.35 |
| Largest reservation in bytes | 1,615,092 | 1,615,092 |
| Process peak RSS bytes | 241,926,144 | 241,319,936 |

79 requests had lower tracked peaks, 161 tied and none increased. The
52.9% reduction is an average of per-request reservation peaks. Process
memory and throughput were essentially flat. Both arms completed exactly
the same keys. All 171 paired successes agreed on row counts, additive bag
screens and ordered ID digests. This is one warm local embedded panel,
not a full WDBench or public-main comparison.

## When the optional dictionary does not fit

A separate reader build reduces the operator budget to 256 KiB. The four
previously selected requests ran with a 12 s deadline, tracing enabled.
These are diagnostics, not a timing comparison.

| Query | Dictionary off | Up front | At first use |
|---|---:|---:|---:|
| /385 | 967,563 | 967,563 | 967,563 |
| /282 | 819,685 | memory refusal | 819,685 |
| /283 | 973,570 | memory refusal | 973,570 |
| /122 | 733,805 | memory refusal | 733,805 |

The up-front policy declined the star traversal on three requests. General
execution then refused the required memory before any output. At first use
the same three requests stayed on the star path with zero dictionary slots
and only 384 extra tracked bytes each over the disabled control. Their
complete streams agree with that control. A separate 16 MiB trace confirms
that these same requests actually use dictionaries when capacity allows.
The logs record served values and slots, not the exact output row at which
optional space was requested. The four row counts and /283 lexical check
come from the [independent HDT audit](../embedded-band-leaf-01/).

## Invariants and limits

The original required grant must succeed before delivery. After filtering,
the first eligible predicate to accumulate 8,192 short-row values requests
its own key and band-offset arrays plus decoder state. The check happens
before the reader lease and before decoding the crossing row. A failed
optional request is sticky for this traversal. The ordinary rank decoder
handles that row and all subsequent rows without a restart. A successful
charge remains live through the traversal. No SPARQL solution is buffered
for replay by this policy.

The optional grant does not predict future allocations by other operators.
The 256 KiB result demonstrates four cases, not a guarantee of completion.
Do not enable this experimental path by default. The next test should vary
budgets around the grant threshold and check later allocation pressure.

See [the plan](plan.md), [report](report.txt) and [reproduction notes](reproduce.md).

## Direct comparison against disabled dictionaries

A separate [paired pass](integrated/report.txt) held the executable fixed
and compared off directly to first-use allocation. Completions rose from
169 to 172, total request time fell from 182.276 to 179.926 s, and throughput
rose from 0.9272 to 0.9560 completions/s. All 169 shared successes matched.
The gains were /282, /283 and /122. /385 slowed from 1,671 to 1,741 ms
without a dictionary. No control success was lost.

Mean peak reservation rose from 33,542 to 94,749 bytes versus off. It
increased on 120 requests, including those paying only for tracking.
RSS rose from 240,435,200 to 245,350,400 bytes. The 52.9% memory saving
above applies only to the comparison with up-front reservation. These are
two separate matched passes and must not be added together.

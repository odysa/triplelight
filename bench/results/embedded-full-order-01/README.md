# One reuse in 2,658 embedded WDBench requests

Keep the sparse guard cache off by default. On a 1,253,567,798-edge
Wikidata graph the two readers differed by one completion, with three
gains and two losses. None of those five requests hit the cache.
The one hit saved time locally. It does not explain the run-wide difference.

|Warm reader|Completed|Resource limit|Timeout|Invalid consumer|Completed/s|p50/95/99 ms on completions|Process peak bytes|
|---|---:|---:|---:|---:|---:|---|---:|
|both, no cached intersections|1,273|1,104|279|2|1.3258|15.856 / 884.344 / 1558.729|251,707,392|
|either, sparse intersections|1,274|1,105|277|2|1.3311|15.867 / 883.870 / 1546.076|266,698,752|

The [protocol](plan.md) uses a single alternating pass in the pinned
key-hash order. Both arms use the same private binary, split leaf
access and fixed-leaf probes. Only either adds sparse admission at
8,192 with either projection order. These are experimental configurations,
not a comparison against public main. The 2 s deadline includes ID
consumption. Throughput divides successes by summed request seconds
including failures in that arm. Quantiles are nearest rank. The timer
excludes process initialization, IPC between requests and the other
reader's work. Warm filesystem, separate fresh readers, no cache flush.
A single pair of runs cannot establish a speedup or attribute RSS differences.

## Where the budget went

The 16 MiB limit covers tracked operator storage. Each reader also has
a 128 MiB graph target. Neither number bounds process memory or final
result buffers. Peak reported spill was zero in both arms. The control
completed 244 nonempty requests with no tracked reservation. Among its
1,104 resource-limit responses, 852 also recorded zero peak, including
all 395 multiple-BGP refusals and all 40 single-BGP refusals. A denied
fit check can precede a successful reservation. The memory label means
a resource-limit error, not an OS kill.

The control used star batches on 239 requests, completing 166 with
73 timeouts and zero memory refusals. General fallback handled the
other 2,419. These groups have different query shapes. Comparing them
directly would confound eligibility with treatment.

## What transferred from the targeted panel

The [targeted study](../embedded-guard-pairs-01/) found reusable
intersections. Here four publications filled the cache, 39 attempts
found it full and only one request hit. The producer multiple_bgps/356
took 112.67 vs 122.21 ms. After 152 intervening requests, /345 took
50.27 vs 13.64 ms. The pair saved about 27 ms net. The later /354
and /344 did not hit. See [all events](report.txt), including the
failures and the individual changes in completion status.

## Answer checks and limitations

For 1,271 jointly completed requests, row counts, ordered numeric-column
ID SHA-256 and the additive row screen agreed. Both readers failed on
1,382 requests. A row screen is not a proof of bag equality. Readers
share an engine. [Independent checks](checks.txt) cover cardinalities
for successful single patterns via an HDT scan and compare completed
streams to 13 previously audited requests where available. The former
cannot detect replacement of one binding by another. Neither check
covers the entire corpus.

The original consumer rejected query-local scratch terms in paths/431
and paths/446. Both endpoints were absent in the HDT subject and object
dictionaries. A fixed end still contributes the zero-length binding
under [SPARQL 1.1](https://www.w3.org/TR/sparql11-query/#defn_evalPP_ZeroOrMorePath).
A separate diagnostic consumer serializes the scratch tag, lexical byte
length and term instead of comparing transient ordinals. Original invalid
responses remain in the table.

[Reproduction](reproduce.md) includes the exact source patches and scope
of the saved-data checks. The first build failed because the returned
digest lacked LowerHex. Explicit byte-wise hexadecimal encoding fixed it
before timing. All changes are opt-in research code. No HTTP, cold start,
ingestion or competitor conclusion follows from this experiment.

## Diagnostic sample

For each category and zero/nonzero tracked peak, select the first
three control memory errors where available. Add both invalid requests
and the first four nonempty control successes above 100,000 rows with
zero peak. Use fresh processes and keep the two-second deadline.
At 16 MiB all 24 refusals recurred. Sixteen reported zero refusal events
despite explicit limit errors. Direct BGP size checks can raise a limit
without passing through the reservation ledger. For example, /586 in
multiple_bgps reported 1,884,908,092,032 bytes requested with 16 MiB
available. This is a fit estimate, not an actual allocation.

At 64 MiB, 15 of the 24 still hit the limit, six timed out and three
completed. Both repaired path responses matched the independent one-row
fingerprints at both budgets. In checks.txt each diagnostic key is
(selection reason, outcome, any ledger refusal). In report.txt each
summary lists requests, status histogram, total request seconds,
completions/s, success percentiles in ms, peak reservation and peak
spill in bytes. Nine of 13 prior audited streams completed per reader
and agreed. Four timed out per reader. All 233 and 232 successful
single-pattern counts respectively matched the independent scan.

The [single-edge routing and memory accounting follow-up](followup.md)
uses fresh controls and retains the original 2,658 pairs unchanged.

The [output volume audit](products/) separates independent products
from connected joins, with derived COUNT results reported separately.

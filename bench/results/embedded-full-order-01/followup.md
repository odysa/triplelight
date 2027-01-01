# Which single edges should use a streamed projection?

This follow-up tests two independent changes on the private snapshot.
The accounting branch is based on the scratch-aware consumer. The two
routing branches also use that consumer, without the accounting change.
Neither branch changes the results of the original full pair.

## Unrestricted routing

[Protocol](singles/plan.md) and [subgroup totals](singles/cohort.txt).
Three persistent readers take turns with a rotating first position.
The deadline includes consuming IDs, and every unsuccessful request
stays in elapsed time. Absolute results from different passes are not paired.

|Mode|Completed / 280|Memory limit|Timeout|Seconds|Completed/s|Process peak bytes|
|---|---:|---:|---:|---:|---:|---:|
|Off|237|40|3|41.847|5.6635|238,862,336|
|Fixed endpoints|237|35|8|54.139|4.3776|239,124,480|
|Also open edges|240|3|37|111.349|2.1554|238,665,728|

Five previously refused requests completed, but /259 and /257 went
from completed to timeout. Thirty-two refusals became timeouts.
Although the fully streamed arm had a 20,368-byte tracked peak, the
control had a zero tracked peak. Final buffers and process memory
cannot be inferred from operator reservations.

The 193 fixed-endpoint cases contributed no additional completions.
On the 28 open-edge requests that completed in all three arms, total
time fell from 17.124 to 12.216 s and median time to first nonempty
batch fell from 159.355 to 0.934 ms. Across all 64 open-edge requests
the same comparison went from 24.813 to 80.626 s. The joint subset
hides the cost of failed work. Keep both policies disabled.
The cohort table records path class, arm, attempts, completions, total
seconds, joint count, joint seconds and joint nonempty median first
batch in ms. The observed eligibility split is retrospective.

## Refusal accounting

A direct BGP check compared bytes with remaining memory and raised a
limit without recording it. Parallel expansion also bypassed the ledger.
Use the budget's fit check in the first case. In the second, preserve
the availability snapshot used by the failed atomic update. A later
read could incorrectly reflect memory released by a different worker.
A fit check records no reservation and a failed check does not grant
or spend bytes.

[Replaying the same 30 requests](fit/report.txt) restored nonzero
refusal counts on 16 of 24 failures at 16 MiB and 11 of 15 at 64 MiB.
Every remaining memory error already had at least one such event.
Statuses matched and all successful streams agreed across builds.
This verifies diagnostic coverage on this sample. It does not establish
complete memory accounting. The initial test source edit truncated a
test module and failed to compile. Restoring the original test suffix
and adding the new cases yielded 872 passed, 15 ignored and no failures.

## Route by projected volume before delivering a batch

The [exploratory protocol](elastic/plan.md) uses a new off arm.
For a fully projected single edge with two independent variables and
one constant predicate, every edge gives exactly two 64-bit IDs.
Let B be remaining tracked bytes divided by 16, rounded down. Rescue
streams only if B < edges <= 2B. Window streams when edges <= 2B.
Other requests retain ordinary fallback. The tests check both integer
boundaries, large counts, decline before output and early stop.
The policy was designed after inspecting the first run. It needs a
held-out workload and repetitions before any default decision.

|Mode|Completed / 280|Memory limit|Timeout|Seconds|Completed/s|Process peak bytes|
|---|---:|---:|---:|---:|---:|---:|
|Off|236|40|4|42.771|5.5178|257,097,728|
|Rescue|239|33|8|53.153|4.4965|257,490,944|
|Window|240|33|7|48.259|4.9732|240,910,336|

Window retained every control success with the same ordered ID digest.
It recovered /228, /224, /65 and /98. Three other memory errors became
timeouts. Joint completion time fell from 34.734 to 29.101 seconds.
Total time grew by 5.488 seconds, including the extra output and the
three new timeouts. The successful p95 fell from 1,304.804 to 910.419
ms while p99 rose from 1,853.054 to 1,894.314 ms. The four additional
completions change the percentile population. The rescue arm lost /53
on ordinary fallback. Single-pass timings do not establish causality.
No arm demonstrated a simultaneous gain in throughput and completions.

[Full results](routing.txt) list the first pass and then the exploratory
pass. For each, check all successful counts against the independent HDT
scan and compare successful stream digests between arms. Every joint
completion had the same ordered digest. The HDT count cannot detect
substituted bindings. The control changes between passes illustrate
deadline sensitivity. See [replay instructions](followup-replay.md).

# Full original WDBench with deferred projection

One matched local embedded Rust run with 1,253,567,798 Wikidata edges.
Both arms use the same binary, the [physical row axis](../embedded-open-axis-01/)
and the prior projection window. Only the treatment enables the
[deferred dictionary](../embedded-band-projection-01/). This measures the
increment over that experimental control, not public main.

| All 2,658 original requests | Control | Deferred |
|---|---:|---:|
| Complete | 1,290 | 1,292 |
| Memory refusal | 1,099 | 1,100 |
| Timeout | 269 | 266 |
| Total seconds including failures | 944.223 | 929.615 |
| Completions/s | 1.3662 | 1.3898 |
| Successful p50 / p95 / p99 ms | 14.726 / 880.884 / 1587.494 | 14.762 / 804.086 / 1503.881 |
| Process peak RSS bytes | 363,659,264 | 358,449,152 |

## Where the time went

The 39 eligible single edges took 27.555 vs 13.335 seconds and completed
35 vs 39. The 14.220 seconds saved account for nearly all of the 14.608
seconds saved overall. Their maximum tracked reservation rose from 20,368
to 5,260,320 bytes. Both arms reached the 16 MiB operator limit elsewhere.
One RSS pair does not establish reduced memory use. Zero recorded spill
does not bound temporary disk usage.

The other 2,619 requests took 916.668 vs 916.280 seconds. They gained
multiple_bgps/385 and lost multiple_bgps/282, /283 and /122 at the deadline.
paths/608 changed from a timeout to a memory refusal. The arms agreed on
row count, bag screen and ordered ID digest on 1,287 shared successes.
Independent HDT counts covered 242 vs 246 successful single patterns.
The three gains /74, /122 and /103 match independently checked lexical
streams. /128 matches the earlier ordered ID stream and reference count.
Independent binding identity is incomplete for the full workload.

## Isolated deadline crossings

After the full run we replayed the five status changes outside the window.
Each key ran three times first and three times second in each arm using a
fresh pair of persistent readers. /385 and multiple_bgps/122 each completed
5/6 in both arms. /282 completed 6/6 in both. /283 completed 5/6 vs 4/6.
paths/608 timed out in every isolated attempt. All five treatment medians
were higher, including timeouts. Selection after the full run, deadline
censoring and cache history limit attribution. Keep /283 as a regression
candidate. This evidence does not justify a default change.

## Replay

Run `python3 -B check.py | diff -u report.txt -` here with pipefail enabled.
CI verifies the [full pairs](full.tsv), schedule, both reader logs, refusal
events, digest references and [isolated attempts](boundary.tsv). The
[report](report.txt) gives the first and second arms in control then deferred
order. Isolated lines end with the median in milliseconds across all attempts.
Success quantiles on the full roster compare different populations.

For an engine replay, follow the [deferred build instructions](../embedded-band-projection-01/reproduce.md)
using the private research reader base, measured deferred binary, pinned
graph, auxiliary files and launchers. Use the **complete** full.in from the
[integrated run](../embedded-integrated-01/reproduce.md). Prepare the driver
as below in a fresh directory after unpacking source.zip from the deferred
experiment. Export DEGREE_DIR and leave TRACE, DUMP and TIMEOUT unset.

~~~sh
sed "s/'off','map'/'off','defer'/" ab.py >dab.py
python3 -B dab.py full
python3 -B boundary.py boundary
~~~

Copy boundary.py from this directory before the second command. Its selection
is fixed to the original five changes for exact workload replay. The paired
drivers start two persistent processes on macOS with one request outstanding,
alternating first position. Two seconds including the ID consumer, startup
excluded, 128 MiB graph target per reader, warm OS cache. No cold run,
ingestion, HTTP or competitor comparison is included. Fresh results can
cross deadlines differently. The [plan](plan.md) records both stages.

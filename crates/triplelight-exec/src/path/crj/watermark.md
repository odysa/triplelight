# Funding opposite search steps with selected posting prefixes

Use a fresh worker with one of the following explicit TL_CRJ values.

| Selected side | Direct | Meeting |
| --- | --- | --- |
| Forward | union-watermark-forward | union-watermark-meeting-forward |
| Reverse | union-watermark-reverse | union-watermark-meeting-reverse |

The [rolling controls](race.md) still determine admission, pivot order,
single-goal checks, negative publication and duplicate replay. Each distinct
root receives fresh selected discovery state. The opposite cursor, negative
certificate and watermark directory belong to the batch.

## Posting rule

A cell is the selected vertex and the previous neighbor immediately before
a paid delivery. Each non-skipped posting starts at UNBOUND and advances
through strictly increasing neighbors of one immutable list. Every visit
pays a prefix. The union of previously paid prefixes is a prefix, so its
last predecessor is sufficient to classify the next cell. An absent record
denotes no visits. A record with predecessor UNBOUND includes the first
cell, even for an empty list. A real maximal neighbor can be followed by
a synthetic end event at predecessor u64::MAX without a seek.

Classify before either delivery. Every paid round advances the selected
cursor. A first touch also advances the shared opposite cursor. In those
rounds physical forward is always first. Complete both steps before checking
direct answers, exhaustion and optional intersection, in that order. A
repeat pays the selected event again and checks the same verdict rules
against the stationary opposite state. A skipped posting touches neither
table of paid cells nor the opposite cursor. Completed negative searches
may still publish following a final free skip.

A repeated selected delivery represents real work. Watermarks affect
scheduling only and provide no reachability evidence. Reusing the selected
directory, a different predicate, another batch or a changing goal cannot
carry this information to a new experiment. There is no eviction.

## Diagnostics and budget

For a successful admitted batch, watermark_entries counts selected posting
vertices with paid cells. watermark_misses counts distinct paid selected
cells. watermark_hits counts repeated deliveries. Thus rounds equals hits
plus misses, and events equals rounds plus misses. Edges plus list_ends
equals events. The table's logical capacity watermark_bytes counts 16 bytes
per reserved record and four per reserved hash slot. Both old and new
buffers are charged during growth. Refusal before admission starts no
round. A later abort can leave counters for an admitted but incomplete
round. Never infer success or timing from such a dispatch.

This adds four fixed scalar counters to Meter. The batch's mutually
exclusive scheduling state is an enum. These stack fields are outside
the heap reservation metric. No cursor, arrival, retained certificate or
prior tape layout changes. The trace is private v8 with the same skips as
v7, including paid round, pair, skipped vertex, earliest publisher and
pending flag. A validator can track explicit (vertex, predecessor) cells
to check the schedule independently. The two opposite directions use
separate cells even when their incident lists coincide.

Focused tests are under path::crj::tests::watermark. They exercise repeated
prefixes, direct ties, a stationary meeting, end markers, refusal, mixed
goals, duplicate bags and cancellation. The existing v7 comparator concerns
its own schedule. A v8 hit does not make the selected delivery free.

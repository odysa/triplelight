# Separate required output from intermediate amplification

All 681 original multiple_bgps requests were plain SELECT * patterns
accepted by the pinned grammar. Connect two atoms when they share a
variable, including variable predicates, then take transitive closure.
Named constants do not correlate variables. A fixed center can still
be useful for execution even when the variable components are disjoint.

|Variable components|Requests|Control completed|Resource limit|Timeout|
|---|---:|---:|---:|---:|
|One|260|171|15|74|
|More than one|421|27|380|14|

This accounts for 380 of 395 memory errors in this category. It does
not imply that every such failure is unavoidable. The original output
contract, deadline and operator budget all matter.

## Exact subset without product enumeration

For 227 requests every component is one fixed-predicate atom. Normalize
local variable names while preserving equality, deduplicate the 279
resulting atoms and count them independently on the pinned HDT. In a
basic graph pattern over a single graph, each binding on disjoint
variables is compatible with every binding on the other components.
Restriction to the separate domains inverts the union. Bag multiplicities
multiply. Consequently the total row count is the product of atom
counts, including zero and repeated factors. A repeated endpoint in a
single atom demands an actual self-loop.

The [output audit](report.txt) multiplies these counts by eight bytes
per projected ID and the number of variables. It measures payload for a
fully materialized dense ID array. A streaming visitor can bound working
memory independently of this volume. Compression, algebraic consumers
and different serialization formats have different costs.

* All 17 completed control responses in this subset matched the
  independent cardinality. Four timed out.
* All 206 memory errors in this subset correspond to more than 16 MiB
  of dense final IDs alone. Of these, 185 exceed 1 GiB, 72 exceed 1 TiB
  and 13 exceed 1 PiB.
* Request /586 has 78,537,828,096 rows. The dense payload is
  1,884,907,874,304 bytes. The earlier fit request included additional
  working space. Request /154 has 1,669,694,108,458,642,494,742,206
  rows. Even its cardinality needs more than 64 bits.

This explains why fast COUNT, first-page latency and full SELECT *
completion must be reported separately. It does not relax the original
deadline or remove requests from its denominator.

## Separate derived COUNT diagnostic

Replace only the final SELECT * with a single terminal COUNT(*).
This changes the task. No result below is an original WDBench
completion. The point is to isolate exact aggregate execution from
the output contract. Reconstruct the expected xsd:integer lexical
form from the independent product and compare the complete one-term
scratch digest. Every successful result agreed.

|Same new binary, separate readers|Correct / 227|Failure keys|Total request ms|
|---|---:|---|---:|
|Product option off|225|/154 storage, /270 memory|21.811|
|Existing wide product|226|/270 memory|24.455|
|Wide plus local self-loops|227|None|1,717.110|

The earlier binary had the same two failure sets. The storage label
on /154 comes from a returned error class. No finer diagnostic was
recorded for that request. The answer exceeds the u64 range and
fits in u128. On /270 the two independent factors are 7 self-loops
and 966,944 bindings. The new route scanned predicate batches,
compared subject and object IDs and returned 6,768,608 in 1,687.019 ms.
This one request dominates time, even though p99 was only 1.040 ms.
The off arm fails cheaply. This is evidence of improved coverage,
not a throughput win. The eight-byte reservation describes the
count result, excluding storage batches, graph caches and reader RSS.

The self-loop route requires a named predicate and a variable absent
from every other factor. Its variable is marked once. Another use
rejects the plan in either pattern order. Existing restrictions on
terminal aggregation and overflow remain. The tests cover two
independent loops, zero, ordinary leaves, shared variables in both
orders and a variable predicate. An initial test build passed a slice
to a fixture requiring an owned vector. After correcting the fixture
all four product tests, Clippy and the structure check passed.

[Saved results](derived.txt) give outcomes, summed request ms,
nearest-rank p50/95/99 successful latency in ms and peak process bytes.
The original binary ran wide then off. The new binary ran off, wide
then diagonal. Each mode used a fresh process with warm filesystem
caches and no concurrent timing. Fixed order and one run limit any
timing inference. See [reproduction](replay.md).

## Intersect role supports before checking a loop

The new optional reader operation walks the sorted subject and object
supports of a predicate with two compressed cursors. IRI and blank
keys use the same compact order on both sides. Literal keys follow the
subject domain. Advance the smaller key, or both on equality. A key
absent on either side cannot be a loop. An equal key is only a candidate.
Check the actual edge using both local ranks before counting it. Each
key occurs at most once in each support. This counts every loop exactly
once with two cursors and no materialized candidate set. The method
does at most the sum of the support lengths in cursor advances and
one edge-membership check per shared key. This does not bound I/O time.

In the same new binary, run fresh readers in batch, roles, roles,
batch order. All four passes completed all 227 derived aggregates
and all 908 term digests matched independent counts. Only /270
uses the new operation. No other query in this panel tests its speed.

|Pass|/270 ms|All 227 ms|Tracked peak for /270, bytes|Process peak bytes|
|---|---:|---:|---:|---:|
|Batch 0|1,660.119|1,684.394|8|244,350,976|
|Roles 0|129.338|157.761|632|243,499,008|
|Roles 1|138.365|162.137|632|243,122,176|
|Batch 1|1,687.926|1,715.129|8|241,942,528|

Paired ratios for /270 were 12.84 and 12.20. The reservation
increased for the role cursors. Storage batches on the baseline are
not included in that counter. RSS does not show a consistent win.
The comparison is exploratory, local, warm and limited to one
self-loop workload. The method remains opt-in. On a missing capability
or denied workspace the existing batch path is available before
any result is delivered. See the [four ledgers](roles/report.txt).

# Shared RDF indexes and paged joins

Two independent experiments reduce repeated index data and join work. Both are off by default.

* **Index storage.** SEG1 shares one packed relation per predicate across all six logical triple orders. It serves one immutable RDF 1.1 default graph on 64-bit Unix.
* **Join work.** Set `TL_FACTOR_PAGE` on V5 or SEG1 to skip groups of solutions before expanding a SPARQL page.

```mermaid
flowchart TB
  subgraph Before["Before · ordinary execution"]
    V["V5 dictionary and retained orders"] --> B["Scan or derive the requested order"]
    B --> J["Join bindings and project"]
    J --> L["Apply OFFSET and LIMIT"]
  end
  subgraph After["After · opt-in execution"]
    S["Dictionary and shared predicate frames"] --> A["Ordered scans, counts and rank reads"]
    V --> A
    A --> R["Skip whole runs by exact degree"]
    S --> W["Incoming pair · skip by weighted position"]
    R --> P["Emit the projected page"]
    W --> P
    A --> F["Other shapes use ordinary execution"]
  end
```

## Try a page on V5

Use the default N-Triples layout for this example. It needs no SEG1 image or
`incidence` feature. From the repository root, build the CLI with HTTP support
and create a snapshot in a fresh temporary directory. Keep this shell open.

```bash
set -eu
unset TL_SEGMENT_STORE TL_FACTOR_PAGE
demo=$(mktemp -d)
printf 'Working directory: %s\n' "$demo"
cargo build --locked --release --features server --bin triplelight --target-dir target
cat > "$demo/graph.nt" <<'NT'
<urn:ada> <urn:studies> <urn:rdf> .
<urn:ben> <urn:studies> <urn:rdf> .
<urn:book> <urn:covers> <urn:rdf> .
<urn:talk> <urn:covers> <urn:rdf> .
NT
target/release/triplelight build-disk "$demo/graph.nt" "$demo/v5"
target/release/triplelight verify "$demo/v5"
```

Two learners and two resources give four ways to join on the topic. Projecting
only `?topic` preserves all four occurrences. With `LIMIT 2 OFFSET 1` both
interfaces should return `urn:rdf` twice.

### Embedded Rust on V5

Create a small application outside the checkout. It opens the verified snapshot
directly. For updates, see the [embedded database guide](embedded/README.md).

```bash
cargo new --quiet --vcs none --bin "$demo/client"
cargo add --manifest-path "$demo/client/Cargo.toml" --path "$PWD"
cat > "$demo/client/src/main.rs" <<'RS'
use std::{env, error::Error};
use triplelight::exec::{query, results::serialize};
use triplelight::storage::DiskSnapshot;

fn main() -> Result<(), Box<dyn Error>> {
    let snapshot = DiskSnapshot::open(env::args_os().nth(1).ok_or("missing snapshot")?)?;
    let text = "SELECT ?topic WHERE {
        ?learner <urn:studies> ?topic . ?item <urn:covers> ?topic
    } LIMIT 2 OFFSET 1";
    println!("{}", serialize(&query(&snapshot, text)?).1);
    Ok(())
}
RS
cargo run --quiet --manifest-path "$demo/client/Cargo.toml" -- "$demo/v5"
TL_FACTOR_PAGE=rank TRIPLELIGHT_TRACE_PLAN=1 \
  cargo run --quiet --manifest-path "$demo/client/Cargo.toml" -- "$demo/v5"
```

The second run requests the page operator. Look for `strategy=factor-page`
and `page_mode=rank` on standard error. This example checks multiplicity.
A center-only projection can use counts without requesting inner leaf IDs.

### Read-only HTTP on V5

Stop any earlier example using port 7878. Start the server in the same shell.
Stop it with Ctrl+C. For ordinary execution, omit `TL_FACTOR_PAGE=rank` and restart the server.

```bash
TRIPLELIGHT_HOST=127.0.0.1 TL_FACTOR_PAGE=rank TRIPLELIGHT_TRACE_PLAN=1 \
  target/release/triplelight serve "$demo/v5" 7878 \
  --disk --no-stats --query-memory-mb=64 --query-timeout=10
```

In another terminal, submit the same query.

```bash
curl -fsS http://127.0.0.1:7878/sparql \
  -H 'Content-Type: application/sparql-query' \
  --data-binary 'SELECT ?topic WHERE {
    ?learner <urn:studies> ?topic . ?item <urn:covers> ?topic
  } LIMIT 2 OFFSET 1'
```

This example has a single projected value. If you need stable page boundaries
on other data, use a total `ORDER BY`. Ordering takes the ordinary execution path.

## What the image stores

S, P and O denote subject, predicate and object. V5 normally stores SPO, PSO, POS and OSP and derives SOP and OPS. A six-index build retains every order. SEG1 pairs the original `dictionary.unified` with a single `graph.seg`.

The [reader](../crates/triplelight-storage/src/incidence/relation.rs) finds a sorted directory via the `TLSEG001` footer. Each predicate has one `TLRECT02` frame of subject rows and object ordinals. Distinct objects, run ends and an inverse mapping expose the same rows in POS order. [Scans](../crates/triplelight-storage/src/incidence/access.rs) select one frame for a bound predicate, concatenate ranges when P is the next key, or merge streams across predicates otherwise.

On [one 1,253,567,798-triple conversion](../bench/results/incidence-billion-01/README.md), `graph.seg` used 6.385 bytes per triple versus 8.311 for the V5 PSO and POS files together, a **23.17% reduction**. Both sizes exclude the dictionary. The experiment verified these two orders byte for byte. Conversion from sorted PSO establishes no ingestion or query speedup.

A [subsequent full scan](../bench/results/incidence-six-01/README.md) checked all six orders from the same bytes. SPO, OSP, SOP and OPS matched live references. PSO and POS matched the lengths and digests of the earlier streams. This standalone reader held all 8,604 predicate frames in memory. Its peak RSS reached 8.01 GB, about 2.13 times that of streaming one predicate at a time on PSO and POS.

## Build directly from an HDT input

The [direct-build experiment](../bench/results/incidence-direct-01/README.md) starts with the pinned WDBench HDT. It rebuilds the dictionary and streams predicate-sorted triples to the segment writer. This path skips construction of the four V5 indexes. It keeps a 2.92 GB translation table during the build and sends 30.09 GB of sorted triples through a pipe. The graph and dictionary match the published conversion byte for byte.

The measured Mac build took 678.11 seconds for 1,253,567,798 triples. A separate check read all 8,604 predicate frames and verified both PSO and POS streams against the reference hashes. Use the [reproduction instructions](../bench/results/incidence-direct-01/REPRODUCE.md) for the exact source versions and the dataset-specific term mapping. The experimental importer targets that snapshot only. The Linux conversion below remains an independent route to the same image.

## Can the two navigation columns share more space?

In SEG1, a forward lookup reads the object ordinal at a slot. An inverse lookup
reads the slot of a given occurrence of an object. A single sequence of ordinals
contains both answers. Finding the inverse requires selecting the corresponding
occurrence. The [reversible sequence experiment](../bench/results/incidence-reversible-01/README.md)
tests the space cost of that choice.

On the same 1,253,567,798 triples, 8,271 of 8,604 predicates became smaller.
The encoder kept the old frame for 75 losses and 258 ties. The resulting file
uses 5,710,156,120 bytes, including rank directories, fallback frames and all
other numeric columns. Reopening that file reproduced both predicate-first
streams in full. The [layout and checks](../bench/results/incidence-reversible-01/METHODS.md)
explain how the stable partitions recover each order and where lookup can cost
more. This standalone file has its own format. The SEG1 instructions below
continue to use `graph.seg`.

### What information do two orders have in common?

Consider four subjects, each with one edge for the same predicate. In subject
order their objects are `b a | a c`. The bar marks a block boundary.
The first block contains one `a`, one `b` and no `c`. Those counts tell us
which block holds each occurrence in object order. They leave one question
open. Does `a` come first or second in the first block?

We can keep the labels in subject order and scan within a block to answer
the inverse. Or we can list the local positions in object order. Here the
positions are `1 0 | 0 1` when grouped by block and numbered from zero.
Recovering the labels then requires inverting each local permutation.
The [encoding](../bench/results/incidence-coarse-source-01/METHODS.md)
chooses per predicate and includes a short code for frequent objects.

The [measured file](../bench/results/incidence-coarse-01/README.md) occupies
4,814,939,928 bytes. That includes 699,635,800 bytes of histograms and
151,944,232 of samples. Adding the common dictionary once gives 6.303 bytes
per triple. Both full predicate-first scans matched the V5 commitments.
This conversion started with SEG1, so it gives no HDT build rate.

The [probe study](../bench/results/incidence-coarse-probes-01/README.md)
exposes the cost of finding a single answer. Both readers agreed with a
third implementation on all 1,154 probes in 62 frames. The new reader
requested more bytes in 1,115 cases. Its worst ratio was 598,021 bytes
against 702. The aggregate ratio of logical bytes was 22.93×. Counting
each 4 KiB page once per request gave a much narrower gap of 1.20×.
These counts do not measure device traffic or latency.

### What does a smaller relation make the reader do?

Suppose a predicate has edges in subject order and the reader asks for the
object at slot 7. In some frames the file stores the slots in object order.
Finding 7 can require reading a whole block. Other frames have a packed
label at slot 7, where the reader can load just the words around that slot.
A budget for the two cases should specify both the bytes stored and the
unit of work bounded.

| Change from the 4,814,939,928-byte base | Extra numeric bytes | What we checked |
|---|---:|---|
| [Fewer samples](../bench/results/incidence-strides-01/README.md) | −96,242,120 | 184 of 192 requests read more bytes and eight tied |
| [Direct reads of packed labels](../bench/results/incidence-labels-01/README.md) | 0 | 763 requests fell from 15,296,964 to 3,928,193 requested bytes |
| [Sampled grid lookup for those labels](../bench/results/incidence-labels-01/README.md) | +22,395,734 | Requested bytes were 1.50× the SEG control |
| [Adaptive inverse](../bench/results/incidence-inverse-01/README.md) | +192,675,000 | At most 14 checked residual fields to invert a position |
| [Weave inverse](../bench/results/incidence-inverse-01/README.md) | +198,513,992 | Same field bound with more cycle joins |

These are separate experiments. Reducing the samples in two predicates
produced a **4,718,697,808-byte stream**. Its 4,556,130-byte advantage over
V5 POS alone is small. We wrote the replacement frames, streamed
the other frames into a digest and verified both orders. The first run
exceeded a 2.50 GB memory limit. The split run stayed inside it.

Both [inversion procedures](../bench/results/incidence-inverse-source-01/README.md)
checked all 937,257,820 positions in the inverse frames. After finding a
position, recovering the object still requires a histogram and a label.
A field bound does not bound page cost relative to scanning. At a modeled page
size of 16 KiB, 37.78% of positions fall in blocks where the adaptive
procedure touches more residual pages than a scan stopping at its first match. The forward and hot-label probes
reuse earlier requests, so they measure the cost of revised reads on a
known workload. None of the three studies measures service latency.

### When does an output bound help?

A large join can exceed the response limit before the reader constructs
its first row. Once a lower bound on the bag exceeds 100,000 rows, the
[bounded worker](../bench/results/incidence-caps-source-01/README.md) can refuse
the query. This experiment counts a refusal as an incomplete response,
even when the lower bound is exact.

The [four sweeps](../bench/results/incidence-caps-01/README.md) assigned all
2,658 WDBench queries to both V5 and SEG, each in embedded ID and HTTP
mode. The workers attempted 3,989 of 10,632 positions. All 1,900 answers
matched the available reference records, including repeated observations
across interfaces. Three sweeps halted and 6,643 requests never ran.
Memory allocation failures coincided with errors in the process observer.
The [terminal records](../bench/results/incidence-caps-01/halts.tsv)
preserve both symptoms.

Only embedded V5 reached every position under both protocols. Its elapsed
time fell from 2,830 to 2,314 seconds, while the total exchange time for
common answers rose from 500 to 533 seconds. One previously delivered
answer timed out. Both builds ran on the same Linux boot. Worker and
collector changes prevent attribution to one optimization.

### What does it cost to compute the degree table during ingestion?

Once both sets of degrees are available, their frequencies determine the
row and column totals of a joint table. For example, 100 subjects with
outdegree seven account for 700 edges. Leave out the row accounting for
the most edges and subtract the other rows from each known column total.
For predicates with a single target degree the row totals already give
every cell.

The writer still processes every triple. Computing the table required
475,703,792 target-degree lookups and avoided 777,864,006 (62.05%).
The resulting 3,276,390 occupied cells matched the independent reverse
construction. Here the writer emits the fixed-width exchange file.
The smaller encodings below require another step.

| Slot | Joint table | Seconds | Million triples/s | Sampled process RSS, GB | Peak allocated output, GB |
|---|---|---:|---:|---:|---:|
| 0 | Off | 654.78 | 1.914 | 4.28 | 7.91 |
| 1 | On | 660.67 | 1.897 | 4.32 | 7.97 |
| 2 | On | 659.94 | 1.900 | 5.16 | 7.97 |
| 3 | Off | 651.77 | 1.923 | 4.72 | 7.91 |

All four HDT loads ran on the same M1 Max boot. Each includes the importer,
pipe, writer and flushes. The later checks are separate. The dictionary
plus numeric graph use 7,901,117,180 bytes. Keeping the table adds
52,559,916 bytes (0.665%). The peak allocation includes staged output.
No separate code file or scratch file was observed. Sampling can miss
short-lived files and memory peaks.

Mean elapsed time rose from 653.28 to 660.31 seconds (1.08%). At the
5.16 GB peak the importer and producer together used 5.16 GB while
the graph writer used 1.6 MB. The other peaks occurred while writing
the graph. Cache state was uncontrolled. There were only two pairs.
No other benchmark ran on the Mac. Short source edits and toy checks
continued, including a 0.5-second formatting pass during slot 3 and a
reported 0.6-second fixture check whose exact slot was unrecorded.

The [crossed records](../bench/results/incidence-joint-intake-01/README.md)
include both run orders. The [source and verification guide](../bench/results/incidence-joint-intake-source-01/README.md)
also retains two earlier build failures. Query timings for the separately
encoded tables use a different experiment.

### Can one stored record account for many join matches?

Take an edge s → o of predicate p. Extend it with one outgoing p edge
from s and one incoming p edge to o, each binding its own fresh variable.
If the two degrees are d and e, the edge contributes d × e bindings.
No binding has to be constructed to count them. With h edges in that degree
pair, one multiplication by h accounts for the group. The count retains
duplicates, including uses of the central triple in either extension.

On the same 8,604 predicates, 1,253,567,798 edges occupy 3,276,390 pairs.
A forward construction that also computes nine scores took 48.09 seconds
from an existing SEG. The reverse construction reproduced every cell and
score. A separate 0.33-second pass wrote both forms below.

| Source | Bytes | One count, ms | Nine scores together, ms |
|---|---:|---:|---:|
| Scan SEG | 8,004,449,712 | 33,544 | 50,807 |
| Extra sparse table | 6,320,794 | 19.50 | 44.55 |
| Extra table with per-predicate encoding | 6,082,083 | 19.48 | 70.25 |

These are mean internal sweep times after warm-up, over all predicates.
The adaptive encoding saved 3.78% of the extra bytes and lost both
nine-score trials. All nine fixed answers per predicate fit in 383,383
bytes as text. A table makes sense when the next scoring function can
change. Keep the graph for requests that need endpoint identities.

A narrow [original workload census and scalar controls](../bench/results/incidence-joint-controls-01/README.md)
found no whole two-sided case among 2,658 WDBench requests. The recognizer
excluded 1,728 inputs. All original requests ask for bindings. None of
the timings above measures a SPARQL endpoint.

See the [paired sweeps](../bench/results/incidence-joint-01/README.md),
[reproduction kit](../bench/results/incidence-joint-source-01/README.md)
and [fixed-list theorem](../bench/results/incidence-joint-switches-01/PROOF.md).
The theorem covers the harder case where two vertices of the same degree
supply different numbers of matches from another predicate.

### Should a join minimize the number of entries it reads?

Adjacent lists often occupy the same compressed page. Once the engine
requests that page, a second list on it costs no extra request. A short
list across a page boundary can cost two reads. We repeated the weighted
count below on the same 8,604 predicates. All seven trace plans and the
two timing rounds agreed with the independent counts.

| Plan | Entries visited | Requested adjacency bytes | First wall (s) | Reversed wall (s) |
|---|---:|---:|---:|---:|
| Original reader | 445,625,548 | 2,304,839,392 | 41.50 | 38.66 |
| Aligned reader, same plan | 445,625,548 | 2,315,698,176 | 43.92 | 39.60 |
| Aligned reader, same plan after pricing | 445,625,548 | 2,437,353,472 | 45.05 | 47.45 |
| Aligned reader, choose by page union | 587,495,878 | 2,167,832,576 | 39.65 | 40.14 |

The aligned reader requests file-aligned 4 KiB windows. A window counts
once per predicate, even if both the planner and the count use it. Totals
include 143,167,488 bytes of adjacency metadata in the last two arms,
of which 50,745,344 bytes also served execution. Header and degree
traffic is outside this counter. Physical disk traffic is unknown.

Compared with the second row, pricing changed the plan on 360 predicates
and saved 6.39% of requested bytes despite 31.84% more entries. It cost
more bytes for 431 predicates. Pricing alone took about 4.7 seconds per
sweep. Peak worker RSS rose from 123–125 MB to 153–158 MB. The direction
of the wall time difference changed with order. Cache state was uncontrolled.
A background Python source packet self-check reported 0.7 s on this Mac around the transition from trace to timing. Short source editing continued. No other native workload was scheduled in either window.

Every predicate had at most one interval with a positive residual cost.
This simplifies the choice to a comparison of the registered alternatives.
Several active intervals can share pages. The [page pricing analysis](../bench/results/incidence-page-pricing-01/README.md)
examines that coupling. See [reproduction code](../bench/results/incidence-page-source-01/README.md)
and [paired work and latency records](../bench/results/incidence-page-01/README.md)
for boundaries, timings and all adverse signs.

### Can a count avoid reading most of an index?

For each edge from x to y, count the choices of an object at x and a
subject at y. Either choice may reuse the central edge.

~~~sparql
SELECT (COUNT(*) AS ?n) WHERE {
  ?x <urn:p> ?u .
  ?x <urn:p> ?y .
  ?v <urn:p> ?y .
}
~~~

Each edge from x to y contributes outdegree(x) times indegree(y), including
cases where variables coincide. For fixed endpoint degrees the contribution
of a constant message on one side can be computed from the other side's
degrees. This leaves only the exceptions to read. A planner can also
use submatrices that are forced, almost empty or almost full.

We evaluated this count separately for each of 8,604 predicates in a
1,253,567,798-edge SEG graph on one Mac. Five kernels agreed with the
independent counts. Their sum is 1,992,292,179,814,548. The kernels emit
counts only. We never enumerate these bindings.

| Plan | List entries | Requested adjacency bytes | First wall (s) | Reverse block (s) |
|---|---:|---:|---:|---:|
| All forward | 1,253,567,798 | 3,126,846,904 | 43.13 | 37.32 |
| All inverse | 1,253,567,798 | 3,264,087,648 | 44.05 | 44.84 |
| One direction per predicate | 445,625,548 | 2,304,839,392 | 40.41 | 36.85 |
| One direction per interval | 445,625,548 | 2,304,839,392 | 40.85 | 47.15 |
| Allow both in an interval | 445,625,548 | 2,304,839,392 | 38.93 | 36.88 |

Omitting a single degree class in the cheaper direction saves 807,942,128
entries. Tight cuts remove another 122 across seven predicates. Allowing
both directions in one interval adds no saving here. Frame 1749 alone
accounts for 55.46% of the remaining entries.

The worker wall clock includes reading the degrees and applying a supplied
plan. The separate histogram worker took 10.45 seconds. The tape does not
time plan construction, so an end-to-end speedup remains unproven.
Requested bytes include refills
of the two adjacency streams, excluding headers and degrees. Against a
forward scan, 64.45% fewer entries translated to 26.29% fewer requested
bytes. The last plan was faster overall in both blocks, yet 160 predicates
spent longer in the measured phases both times. Two opposite orders cannot
establish a stable speed ranking or a tail-latency guarantee.

See the [source and oracle](../bench/results/incidence-margin-source-01/README.md)
and the [measured work and latency](../bench/results/incidence-margin-01/README.md).
The [static result](../bench/results/incidence-price-source-01/README.md)
applies when one set of complete lists at fixed additive prices must
determine the count for every binary relation with the given labeled
degrees. A second [adaptive example](../bench/results/incidence-adaptive-probes-01/README.md)
shows how a single response can identify the next relevant posting.
Even a fixed order can achieve the example's saving if it skips inferred
lists. These are distinct cost models.

### What does a smaller index cost to build?

We rebuilt the same 1,253,567,798 triples twice per configuration in
opposite orders on one Mac. Each build started with the same HDT file,
applied the same 55 substitutions and constructed the same dictionary.
The importer passed 2.918 GB of dictionary IDs to the next stage by
file or pipe. We timed construction and checked the output separately.

| Writer and input | First block (s) | Reverse block (s) | Peak work (GiB) | Graph (GB) |
|---|---:|---:|---:|---:|
| SEG, file | 678.14 | 658.49 | 13.05 | 8.004 |
| SEG, pipe | 681.10 | 692.15 | 10.33 | 8.004 |
| HELD, file | 676.85 | 675.78 | 10.91 | 5.710 |
| HELD, pipe | 664.82 | 673.55 | 8.19 | 5.710 |

Peak work includes the dictionary, final image and temporary files at the
same sample. Graph bytes exclude the 3.086 GB dictionary. The pipe saved
about 2.72 GiB of sampled work space with either writer. Against SEG with
a pipe, HELD with a pipe saved 16.28 and 18.60 seconds. With a file the
writers traded places. Cache state and background activity were uncontrolled.

The [experiment and verification protocol](../bench/results/incidence-intake-source-01/README.md)
explain why the SEG and HELD readback checks differ. The
[measurements and replay](../bench/results/incidence-intake-01/README.md)
retain process, RSS, temporary disk and sensitivity data for all eight slots.
These measurements cover a fixed HDT conversion. They do not predict
the cost of parsing arbitrary RDF or serving the resulting graph.

### Which predicate lists can the two directions share?

To enumerate triples for a fixed subject or object, the engine needs to
know which predicates to open. Define a role entry as a key and a predicate
observed together on that side. A subject can also occur as an object, but
it can use different predicates in the two roles.

| On 1,253,567,798 triples | Count |
|---|---:|
| Subject entries | 825,288,511 |
| Object entries | 369,686,747 |
| Distinct entries across both roles | 1,180,945,810 |
| Entries present in both roles | 14,029,448 |
| Endpoint keys present in both roles | 33,580,954 |

The [independent SEG and Coarse readers](../bench/results/incidence-support-source-01/README.md)
agreed on the three projection streams, including the two degrees in the
union stream. The [replay](../bench/results/incidence-support-01/README.md)
compares all 470 cumulative prefixes and all three final digests. It also
reconstructs the support storage models.

One shared directory with differential lists costs an estimated
1,626,430,554 bytes. Two independent adaptive maps cost 1,567,167,835
bytes. The data suggest another use for the sparse overlap. In a join
such as `?k ?p ?a . ?b ?p ?k`, only common entries can contribute.
Each contributes the product of its two degrees to COUNT. Returning the
bindings themselves still requires endpoint access. The model prices
support alone and supplies no query timings or physical order proofs.

### Does grouping inverse lookups by block save time?

A degree product count can skip unit corrections and still spend most of
its time looking up subject degrees. The inverse list is ordered by object.
Nearby entries can point into distant parts of the subject order. The
[staged reader](../bench/results/incidence-lanes-source-01/README.md)
buffers up to 2,048 corrections per block and drains them in order within
each block. With q blocks and buffer width W this costs 4qW bytes of
scratch. Across the two large frames it adds 3.10 GB of logical buffer
reads and writes before initialization. No hardware cache counters were
collected.
It changes the order of additions to an exact integer count. A query that
returns individual bindings would need its own output-order argument.

The [two timing schedules](../bench/results/incidence-lanes-01/README.md)
use the same 4,339 inverse frames and independent answers as the packed
experiment below. Each total sums four single-worker passes, with
process order reversed and first and repeat passes paired.

| Experiment | Reader | Total pass time, s |
|---|---|---:|
| Routing | Guard | 113.18 |
| Routing | Choose guard or packed by object density | 105.68 |
| Routing | Also stage 256 on two qualifying frames | 80.80 |
| Routing | Also stage 2,048 on those frames | 68.22 |
| Fixed backend | Packed | 112.01 |
| Fixed backend | Always stage 256 | 81.95 |
| Fixed backend | Always stage 2,048 | 68.87 |

The routing rule chose the guard for at most one distinct object per
four edges. The hybrid replaced it on frames with fewer than one object
per four edges, at least 2^26 edges and blocks of 2^18 positions. These parameters
were selected after observing the earlier packed experiment. On the two
qualifying predicates, switching to the staged reader also switches
backend. The second schedule isolates staging by holding the backend
fixed. Staging 2,048 reduced total pass time by 38.51%, yet increased
combined kernel time by 7.43% outside those two predicates. The aggregate
win therefore gives very little evidence about a new graph. No stored
index, SPARQL planner or default setting changes in this trial.

### What happens when the serving policy changes on the same graph?

We kept the 1,253,567,798-triple SEG graph and the binary for each
interface fixed. A used the ordinary SEG path. B added page and node
certificates, domain discovery and merge routing. Each of four sweeps
received the original 2,658 WDBench requests in the same order. The
receipt identifies the configured policy. It cannot establish which
join operator a particular query used.

| Interface | Attempts A / B | Answers A / B | Only A / only B on shared attempts | Extra answers after A stopped |
|---|---:|---:|---:|---:|
| Embedded IDs | 596 / 2,658 | 284 / 1,245 | 3 / 13 | 951 |
| HTTP | 107 / 1,706 | 53 / 793 | 2 / 2 | 740 |

All 2,375 delivered responses agreed with the independent references.
A worker halt left a suffix unissued in three sweeps. Each halt coincided
with a monitoring failure. See the [failure records](../bench/results/incidence-routes-01/README.md)
for the limits of that observation. Across the four sweeps, 5,565
positions received no attempt. Row limits, byte limits, timeouts and
errors remain separate among the 5,067 attempts.

| Both delivered | Pairs | Exchange p50 A → B, ms | p95, ms | p99, ms |
|---|---:|---:|---:|---:|
| Embedded IDs | 281 | 118.50 → 21.49 | 3,542.37 → 1,481.16 | 9,546.56 → 10,961.15 |
| HTTP | 51 | 142.44 → 52.79 | 3,246.11 → 1,456.55 | 3,759.80 → 4,679.96 |

Both settings answered the same number of shared HTTP attempts.
The requests `multiple_bgps/17` and `c2rpqs/130` lost their answers
in both interfaces. A third request, `paths/181`, timed out in B after
a verified answer in embedded A. HTTP A never reached that request.
This one serial trial cannot isolate the effects of individual switches,
and its p99 estimates rely on very few tail observations. The experimental
policy stays off by default. The [collector and worker reconstruction](../bench/results/incidence-routes-source-01/README.md)
and [independent replay](../bench/results/incidence-routes-01/README.md)
preserve both successful and failed requests.

### When can the reader evaluate a join inside a compressed block?

Consider a fixed predicate `p` and this query, with `p` replaced by its IRI.

~~~sparql
SELECT (COUNT(*) AS ?c) WHERE {
  ?x <p> ?a .
  ?x <p> ?y .
  ?b <p> ?y .
}
~~~

A middle edge (x,y) contributes outdegree(x) × indegree(y) bindings.
For example, two choices of a and three choices of b contribute six.
SPARQL permits the same edge to satisfy two or three patterns. The formula
also counts those bindings. It would give the wrong answer if the query
required distinct vertices.

In the [numeric worker](../bench/results/incidence-packed-source-01/README.md),
the subject order gives a weight to every position. A posting for y with
length d multiplies those weights by d. Start with the sum of all weights.
Each posting owes only the remaining d−1 copies. A singleton therefore
needs no inverse position. A block with one weight needs just its count.
When neither shortcut applies, the reader follows the local permutation.

For the 4,339 inverse frames, [four paired passes](../bench/results/incidence-packed-01/README.md)
compared the guarded reader with one that keeps decoded words and skips
runs using stored samples. Both evaluate exactly the same aggregate.
Modeled source fetches fell from 17.46 to 3.40 GB and the logical span
from 3.08 to 2.94 GB. The time sums were 111.54 and 110.54 seconds.
In the 105 predicates with at most one distinct object per four edges,
the optimized kernels took 5.66% longer. In the 3,814 with at least
nine per ten, the guarded kernels took 1.56 times as long.

These are generated aggregate requests on an authenticated image.
The study times numeric kernels with pre-read files. It excludes query
planning and serialization. Repeated counts for the same predicates
could also be cached cheaply. A useful test of the method must vary
the weights, preserve every output multiplicity and charge the cost
of obtaining the weights.

## How much do six physical orders cost?

A fully ordered scan can be reconstructed without storing a file for every
permutation. On WDBench `derived-55-v1`, we fixed the IDs of 1,253,567,798
triples and wrote and decoded each sorted V5 index in turn. The four native
files reproduced the earlier hashes. SOP and OPS together added 12.72 GB.

| Representation | Numeric bytes | Bytes/triple | Verified access |
| --- | ---: | ---: | --- |
| Six separate V5 orders | 36,084,579,527 | 28.786 | Six individual readbacks |
| Standard V5 with four orders | 23,365,420,672 | 18.639 | Four individual readbacks |
| PSO and POS files alone | 10,418,465,663 | 8.311 | Two individual readbacks |
| SEG1 | 8,004,449,712 | 6.385 | Six [ordered scans](../bench/results/incidence-six-01/README.md) |
| Reversible frames | 5,710,156,120 | 4.555 | Two [predicate-first scans](../bench/results/incidence-reversible-01/README.md) |

All sizes exclude the dictionary and separate manifests. The six-file total is
a sum of lengths, with one large file live at a time. The two-file row isolates
the cost of storing both directions even after giving up the other four orders.
SEG1 saves 23.17% against this smaller reference. Neither a scan fingerprint nor
a byte count measures the cost of seeking to a specific key. See the
[measurements](../bench/results/incidence-extents-01/README.md) and
[native reconstruction](../bench/results/incidence-extents-source-01/README.md).

## What happens on the unmodified workload?

With page selection disabled, the [full query ledger](../bench/results/incidence-wd-01/README.md)
covers 2,658 queries on each API and layout. The comparison used one experimental
build per API, with V5 in its four-order configuration. Of the 1,252 queries
delivered over HTTP by V5, SEG1 delivered 1,178 and hit the client deadline on
the other 74. The embedded SEG1 run stopped at request 137 with
`SIGABRT`. The ledger retains all 2,521 unissued positions. Among the 137
joint attempts, V5 returned 70 answers and SEG1 returned 69. Comparing the
two full-run embedded latency distributions would mix different query sets.

### Which requests reached the client deadline?

A path such as `<a> :p/:q*/:r <b>` has two implicit endpoints around `:q*`.
Even with fixed outer endpoints, a plan may face a zero-length
match between two unbound variables.

A [retrospective screen](../bench/results/incidence-discovery-01/README.md)
found 37 SEG1 HTTP cutoffs with a variable predicate. A further 100 involved
an open subpath allowing a zero-length match. The 137 exchanges accounted
for 63.57% of SEG1 HTTP exchange time. The screen also selected 24
requests that avoided the deadline. Syntax alone cannot establish
which variables were bound at runtime.

## Prepare a verified image

Set `IMAGE` to the directory containing both files. Verify their hashes against a trusted record from the same conversion and keep them immutable. Structural checks cannot detect a dictionary that gives valid IDs different meanings.

To reproduce the published image, follow the [Linux prerequisites](../bench/results/incidence-billion-01/METHODS.md). From the repository root, set `SOURCE` to the pinned stock checkout, `STORE` to the exact six-file V5 snapshot, and `WORK` to an empty directory outside both trees. Use canonical absolute paths. The collector builds offline and evicts input file pages, so use a dedicated machine.

```bash
set -euo pipefail
umask 077
export SOURCE STORE RUSTUP_TOOLCHAIN=1.100.0 PYTHON=python3.12
kits=bench/results
"$PYTHON" -IBS -Werror "$kits/incidence-history-01/restore.py" "$WORK/history"
sh "$kits/incidence-segments-01/build.sh" "$WORK/history/src13" "$WORK/writer"
export SEGMENT="$WORK/writer/src" RUN="$WORK/run"
bash "$kits/incidence-billion-01/collect.sh"
export IMAGE="$WORK/image"
mkdir "$IMAGE"
cp "$RUN/seg01/whole01/graph.seg" "$STORE/dictionary.unified" "$IMAGE/"
```

For that snapshot only, compare both files against the [image](../bench/results/incidence-billion-01/pins.json) and [dictionary](../bench/results/incidence-billion-01/feed/graph.json) commitments in a trusted checkout.

```bash
python3.12 -IBS - "$IMAGE" <<'PY'
from pathlib import Path
import hashlib, json, sys
base = Path("bench/results/incidence-billion-01")
graph = json.loads((base / "pins.json").read_text())["whole"]["image"]
terms = json.loads((base / "feed/graph.json").read_text())["files"]["dictionary.unified"]
for name, expected in [("graph.seg", graph), ("dictionary.unified", terms["sha256"])]:
    with (Path(sys.argv[1]) / name).open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != expected:
            raise SystemExit(f"Wrong snapshot file: {name}")
PY
```

For another graph, the [standalone writer](../bench/results/incidence-segments-01/README.md) accepts a strictly increasing stream of little-endian unsigned 64-bit PSO triples. Supply the row count and matching dictionary separately. Check both pipeline exits, compare PSO and POS against independent source traversals and retain both file digests. The supplied [V5 feed](../bench/results/incidence-billion-01/feed/README.md) targets the published snapshot. `build-disk` produces ordinary order files.

## Query over HTTP

From the repository root, start a read-only server with background statistics disabled for a fixed planner configuration.

```bash
cargo build --locked --release --features server,incidence --bin triplelight --target-dir target
TRIPLELIGHT_HOST=127.0.0.1 TL_SEGMENT_STORE=1 TL_FACTOR_PAGE=weighted \
  TRIPLELIGHT_TRACE_PLAN=1 target/release/triplelight serve "$IMAGE" 7878 \
  --disk --no-stats --query-memory-mb=128 --query-timeout=60
```

In another shell, request a page from two incoming edges sharing an object.

```bash
curl -fsS http://127.0.0.1:7878/sparql \
  -H 'Content-Type: application/sparql-query' \
  --data-binary 'PREFIX wdt: <http://www.wikidata.org/prop/direct/>
SELECT ?a ?b WHERE { ?a wdt:P106 ?c . ?b wdt:P279 ?c } LIMIT 20 OFFSET 1000'
```

Unset `TL_SEGMENT_STORE` to serve V5 from its own directory. Only `1` selects SEG1. The [server](../src/bin/server.rs) rejects other values, missing feature support, missing `--disk` and selection with `serve-store`. The `query` and `explain` commands ignore this variable. The [WDBench workers](../bench/vldb/wdbench/Cargo.toml) `wdbench-ids` and `wdbench-owned` honor it with their `incidence` feature.

## Query from Rust

Enable `features = ["incidence"]` on the `triplelight` dependency. Pass the verified directory as the first argument. Direct [IncidenceSnapshot::open](../crates/triplelight-storage/src/incidence/mod.rs) ignores `TL_SEGMENT_STORE`. Set `TL_FACTOR_PAGE` before launching the process to enable paging.

```rust
use std::{env, error::Error, time::Duration};
use triplelight::exec::{Interrupt, MemoryBudget, Options, QueryResult, query_with};
use triplelight::storage::IncidenceSnapshot;

fn main() -> Result<(), Box<dyn Error>> {
    let image = env::args_os().nth(1).ok_or("expected an image directory")?;
    let snapshot = IncidenceSnapshot::open(image)?;
    let budget = MemoryBudget::new(128 << 20);
    let stop = Interrupt::with_timeout(Duration::from_secs(60));
    let options = Options {
        memory_budget: Some(&budget),
        interrupt: Some(&stop),
        raw_ids: true,
        ..Options::default()
    };
    let query = "PREFIX wdt: <http://www.wikidata.org/prop/direct/>
                 SELECT ?a ?b WHERE { ?a wdt:P106 ?c . ?b wdt:P279 ?c }
                 LIMIT 20 OFFSET 1000";
    if let QueryResult::Ids(page) = query_with(&snapshot, query, &options)? {
        println!("{} solutions", page.len());
    }
    Ok(())
}
```

## Which joins qualify?

The [flat SELECT executor](../crates/triplelight-exec/src/bgp/flat/mod.rs) can fuse `Slice(Project(Bgp))` over the default graph with a finite `LIMIT` and optional `OFFSET`. Exactly two triple patterns must have known constant predicates and variable endpoints, with one shared variable and two distinct leaves. The predicates may be equal. Incoming, outgoing and mixed directions qualify. A nonempty projection may hide either leaf. Its width times `LIMIT` must fit 1,048,576 ID cells. Forced wide tables, graph views, filters, `DISTINCT`, `REDUCED`, sorting, aggregation and other algebra shapes use ordinary execution.

The [page operator](../crates/triplelight-exec/src/bgp/flat/page.rs) follows the planner's outer edge and physical order. A center-only projection uses ascending center IDs. For a consecutive run of three outer bindings and an inner degree of five, there are fifteen solutions. An offset of twelve skips two whole outer bindings and the first two inner matches of the third. Projection keeps duplicates, including when the distinguishing leaf is hidden. SPARQL gives no stable ordering guarantee without `ORDER BY`. Use an explicit total order for repeatable pagination across different plans.

| `TL_FACTOR_PAGE` | What the executor tries |
|---|---|
| `1` | Count runs and read the requested part of each adjacency from borrowed rows or a scan. |
| `rank` | Request up to two inner rank intervals per clipped run. V5 can skip intervening blocks. SEG1 indexes packed positions. |
| `adaptive` | Try a monotone inner merge for many short, center-ordered outer runs. Retire it on large groups or gaps and resume rank reads. |
| `profile` | Keep adaptive merging and memoize exact inner degrees for scattered centers. Only complete coverage certifies missing keys or total size. |
| `suffix` | Add a bounded attempt to restart near the end when complete coverage certifies at most 4,096 solutions remain after the offset. Verify the remaining weight before restarting. |
| `weighted` | For two incoming edges, use SEG1 to locate the page by cumulative inner degrees in PSO order. Excludes center-only projection. |
| `weighted-sparse` | Add a heap of matched positions when continuing the weighted page across sparse gaps. |

Unset or unknown values disable fusion. On an otherwise eligible page, unsupported weighted access falls back to rank reads, then to scans if necessary. A refused scratch reservation can trigger direct traversal. Fallback stays on the selected snapshot. Storage errors, invalid ranks or a provider declining after emitting IDs fail the query.

For a controlled comparison, keep the snapshot and planner fixed and run once with `TL_FACTOR_PAGE` unset. Compare projected rows including duplicates. Inspect the trace for `factor-page`, `page_mode`, `page_skipped` and `page_weighted` when applicable. A page count describes only the slice.

## Reuse a predicate posting across probes

A join can seek a root, count its neighbors and then visit the same list.
With a SEG1 snapshot, the experimental cursor keeps the already located
range in the probe. A missing key also supplies a lower bound for the next
request. The cursor holds a reference into the validated frame. It copies
no adjacency list.

Set `TL_SEGMENT_RUNS` **before opening the snapshot**. This applies to
`Snapshot::try_probe` on PSO and POS. Other orders, the ordinary
`Snapshot::probe` path and V5 keep their existing behavior. Callers
must accept the cursor's reported byte charge. Refusing that charge opens
no cursor.

| Setting | Work retained by a prepaid cursor |
| --- | --- |
| Unset | Existing probe |
| `reuse` | Current root range and certified gaps |
| `finger` | The same state plus a starting position for increasing keys |

`finger` searches forward with exponentially increasing steps and a
binary search inside the resulting interval. A decreasing request outside
a certified gap starts a new search. Changing the predicate cannot reuse
a range from an unrelated frame. Random probe order can lose the advantage
of sequential access. The worst case still involves a search for every
key. A full visit still emits every requested neighbor.

For a diagnostic run, `TL_SEGMENT_RUNS_TRACE=1` writes one line to
standard error when a new cursor is admitted. A line records the mode,
order and bytes. A cursor can serve many requests. The number of lines
does not measure the number of rows or the time saved.

```sh
cargo test --locked -p triplelight-storage --features incidence --lib incidence::tests::runs
```

The [paired measurements](../bench/results/incidence-runs-01/README.md)
cover two large OPTIONAL results on an experimental projector. Both timed
arms used the same projector. The ledger also includes all five refusals
on the ordinary evaluator. The cursor can benefit only plans that open it.

## When can the reader omit reverse positions?

[Join addresses](join-addresses.md) shows why a known join size, a known
position and a known binding require different evidence. It includes a
two-subject counterexample, a census of two Wikidata predicates and
offline checks. These experiments use the existing formats as references.

## Measured tradeoffs

In the [Linux paging experiment](factor-pages.md), SEG1 used 8.85 bytes per
triple with its dictionary and four-order V5 used 21.10. On the 13 bounded
pages, the first HTTP request had a median of 378.41 ms for SEG1 weighted
and 101.37 ms for V5 suffix. Same-process repeats had medians of 6.68 ms
and 14.40 ms respectively. Check first use, repeated access and worker
startup separately when deciding which path fits a service. The study used
[historical builds](../bench/results/factor-pages-source-01/README.md)
and one request at a time.

## Deployment limits

* The engine accepts a regular `graph.seg` up to 10,000,000,000 bytes, 1,300,000,000 triples and 100,000 predicates. Each frame is capped at 300,000,000 rows and 3 GiB. The standalone writer permits larger overall files.
* Open checks the directory. First access validates a whole packed predicate and caches it or its error for the snapshot lifetime. The 64 KiB buffer limits prefetch. `--cache-mb` affects dictionary caching but cannot evict frames. Broad scans or background statistics can retain every frame.
* The page cap covers 8 MiB of projected IDs. Allow separately for frames, dictionary, scratch, concurrent queries and serialization. Per-query budgets do not cap process RSS. Deadlines are cooperative and can overrun during I/O. Keep a process limit and retain V5 for rollback.
* A page operator checks for cancellation while waiting for its first predicate reads, while validating each new frame and during long traversals. The ordinary scan and count APIs can still block on a cold frame. A cancellation callback must not wait on storage operations. On the initializing thread a recursive cold read returns `WouldBlock`. Cancelling the loader leaves the frame available for a retry.

## Check your build

Run `cargo test --locked --workspace --features incidence,server` to exercise the reader, storage admission checks and the operator switch matrix. The [semantic replay](../bench/results/incidence-semantics-01/README.md) includes small graph fixtures, an independent numeric oracle, instructions for rerunning the pinned engine and negative tests for invalid receipts.

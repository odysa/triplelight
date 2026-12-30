# Measuring storage amplification across six RDF orders

On [all 1,253,567,798 triples](all.md) in WDBench `derived-55-v1`, the six persisted V5 orders sum to **36,084,579,527 bytes** (28.786 bytes per triple). The shared SEG image occupies **8,004,449,712 bytes** (6.385 bytes per triple). It uses 77.82% fewer numeric bytes and 71.69% fewer bytes with the common dictionary included once on each side. The closer predicate-first comparison saves 23.17% of numeric bytes.

Four new extents reproduce all four historical file lengths and SHA-256 digests. The two additional orders, SOP and OPS, contribute 12,719,158,855 measured bytes. All six full-size files were written and decoded **one at a time**. Only the [synthetic control](tiny.md) reopens the six files as one snapshot.

## What is counted

The experiment fixes the graph and the assignment of all numeric RDF IDs. It asks what storage is needed to provide the six **complete sorted numeric streams**. Different access paths can have different seek costs and preparation work. No query, ingestion or device-throughput comparison is implied.

* **Logical volume.** An exported record is three little-endian u64 IDs, in the requested order. On `derived-55-v1` one export contains 30,085,627,152 bytes. Six traversals produce 7,521,406,788 records or 180,513,762,912 bytes for either layout. This is the volume at the logical interface. It does not measure bytes read from storage.
* **Physical representation.** Sum the measured compressed regular-file lengths, including the header, block payload, directory and footer of every file. Count the single shared incidence image once. Divide each total by graph triples N, even for six permutations. One stored order emits N rows. In the historical whole-graph SEG image 1,623,254,545 memberships suffice to recover the streams. An incidence membership and a V5 triple are different units. Compare **bytes** between the formats.
* **File scope.** The main comparison excludes the common dictionary and wrappers on both sides. The second adds one identical dictionary per layout. The wrappers are listed separately. A detached directory mirror repeats bytes already inside a file, so it is excluded. Logical file lengths differ from allocated filesystem blocks, compressed source downloads, temporary disk peaks and resident memory.
* **Access scope.** Each V5 order stores a compressed sequence of numeric triples. SEG supplies PSO and POS from one predicate and can merge across predicates for the other four streams. Full-scan coverage alone gives no guarantee of equal random-access performance.

## Connecting the existing evidence

[Registered commitments](anchors.json) bind the historical artifacts. [The four-index reference](../incidence-billion-01/feed/graph.json) contains SPO, PSO, POS, OSP, a dictionary and a 170-byte manifest. Its six named files contain **four** indexes. [The previous stream checks](../incidence-six-01/data/streams.csv) reconstructed SOP from SPO and OPS from OSP by sorting tails per first key. They verified logical rows. The new physical control uses the stock V5 writer and native readback for all six orders, including SOP and OPS.

| Earlier file scope | Bytes | Bytes per graph triple |
|---|---:|---:|
| Shared incidence image G | 8,004,449,712 | 6.385335 |
| Predicate-first pair P | 10,418,465,663 | 8.311051 |
| Four archived numeric indexes F | 23,365,420,672 | 18.639136 |
| Common dictionary D | 3,086,177,252 | See inclusive totals in a completed receipt |

The whole graph has 1,253,567,798 triples. Each V5 file contains 4,896,750 directory entries of 36 bytes, a 24-byte header and a 32-byte footer. This costs 176,283,056 bytes per order. The six files have 1,057,698,336 such bytes in total. SEG has its own navigation cost. The [existing accounting](../incidence-billion-01/expected/storage.csv) includes 3,394,426,056 navigation bytes within the subject and object sides. Those bytes are already in G.

Let A be the sum of independently written SOP and OPS file lengths. The numeric difference decomposes as

~~~text
(F + A) − G = (P − G) + (F − P) + A
            = 2,414,015,951 + 12,946,955,009 + A bytes.
~~~

The first term is the matched predicate-first comparison. The second and third pay for extra physical orders beyond the first two. This is an accounting identity. It does not isolate the causal effect of a codec. Even for just the four archived files, subtracting **all** their framing and directories still leaves 14,655,838,736 bytes more than the full SEG image. A directory-only explanation cannot account for that difference. The thought experiment would leave V5 without the information needed to serve as an index.

On the tiny synthetic graph SEG takes 4,192 bytes, compared with 1,710 for the two predicate-first files. The six retained V5 indexes take 10,694 bytes. The two-order reversal matters. Neither fixture ratio can be extrapolated to the larger graph.

## Independent offline check

From this directory use Python 3.12 or 3.14, a POSIX shell, `cmp` and a SHA-256 utility.

~~~sh
PYTHON=python3.12 sh verify.sh
PYTHON=python3.14 sh verify.sh --history ..
~~~

The first command is self-contained. The second also binds the historical data to four separate files in the surrounding `bench/results` tree. The [test cases](test.py) include changed order and manifest hashes, a relabeled profile, unregistered metadata, extra fields, a dictionary counted on one side, directory double counting, a wrong denominator and an unsupported hybrid.

[seals.tsv](seals.tsv) gives the acquisition seal per profile, separately from the public package inventory. The [auditor](audit.py) reconstructs the exact six worker output lines from the registered stream hashes, sizes and footer identities. Both input and native readback must match the registered per-order hash and row count. The auditor checks the reconstructed lines against the original sealed stdout commitments, requires empty diagnostic channels and authenticates the registered inputs and recorded summary. It recomputes both V5 snapshot manifests in physical order. For the tiny profile it also checks the sealed six-file reopen transcript.

## Reproduction boundary

[The exporter](capture.py) accepts only the native full-six and synthetic profiles after a successful private replay. The public projection contains image and order digests, sizes, manifest inputs and the original inventory of **hashes**. It excludes raw triples, term IDs, last keys, block directories, dictionary content, machine paths and process metrics. The original receipt seal should be retained independently. The public audit certifies agreement among the recorded commitments and recomputes their arithmetic. It cannot prove execution from hashes, inspect missing payloads, verify every private process receipt or rule out a defect shared by the readers. Private replay checks the retained metadata and child outcomes. Repeating the physical readbacks requires an authorized copy of the registered source, the acquisition code and the native build.

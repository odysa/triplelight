# WDBench Oxigraph qualification

**The Oxigraph 0.5.14 control failed the graph check.** A read-only
diagnostic counted 1,253,528,126 triples against 1,253,567,798 expected.
Direct checks of 37,315 selected subject–predicate pairs accounted for
the **39,672-row deficit** through decimal spellings. Equal remaining
counts cannot establish graph or answer equivalence.

Both the 30-case gate and 2,658-case corpus were blocked before dispatch.
They had 14 and 1,080 strict reference slots respectively. The gate repeats
a subset of the corpus. No workload request was issued, so neither panel
has latency, throughput, timeout or completion-rate results. The failed
control also earns no ingestion or storage-efficiency comparison.

## Replay

From the repository root with Python 3.11 or newer, run

```sh
python3 -IB -W error bench/vldb/wdbench/peer_diagnostic.py \
  --sha256 0c73e8e4b1004a664c8c40f0f6df4112cee8008cdf8103d88c4ca23cce3a7e71
python3 -IB -W error bench/vldb/wdbench/test_http_peer_diagnostic.py
```

Replay checks the [record](receipts.json.gz), [source mapping](../../vldb/wdbench/variant.json)
and [workload roster](../wd-linux-full-01/roster.json). It regenerates
the [report](report.json) byte for byte without opening a database.
The decoded record has SHA-256
`47bd9d4b80955d505681c25218a6aee6d6787b59b98553f9f8963a5e0145e10c`.

## Load history

The input was the [WDBench HDT](https://doi.org/10.5281/zenodo.13741626)
under the [verified import's](../wd-linux-import-01/README.md)
`derived-55-v1` mapping. The full feed contained 55 substitutions in
56 triples. Preparation and both load attempts separately passed counts
on 4,000,000-row prefixes. The full attempts used strict N-Triples,
`--non-atomic`, four CPUs, four Rayon threads and a 12 GiB worker memory
limit with swap disabled.

| Observation | First full attempt | Fresh reload |
| --- | ---: | ---: |
| Line endings read by feeder | 783,001,235 | 1,253,567,798 |
| Bytes written to loader pipe | 100,626,382,848 | 155,529,732,903 |
| Loader interval including transfer, seconds | 2,815.110 | 4,477.339 |
| Loader child exit | 1 | 0 |
| Driver exit | 1 | 1 |
| File-tree samples | 547 | 871 |
| Maximum sampled allocated bytes | 139,668,484,096 | 231,644,983,296 |
| Largest observed filesystem free-space drop, bytes | 139,853,623,296 | 231,991,091,200 |

The first transfer ended in a broken pipe with 49,152 bytes read ahead.
The progress count does not establish committed rows or an engine limit.
Child stderr was discarded. A file-descriptor explanation remains
unconfirmed. The reload explicitly set a soft open-file limit of 65,536
and changed the disk growth guard from 256 to 232 GiB. Both attempts
retained a 40 GiB reserve. No disk stop fired.

Both loaders reached the cgroup peak of 12,884,901,888 bytes including
file cache, with zero recorded OOM events. Process peak RSS and I/O
bytes were unavailable. Sampling can miss short-lived and unlinked
files. Filesystem free space includes unrelated activity. Neither measure
isolates temporary disk usage. The reload inventory contained 2,285 files
totaling 171,287,683,015 logical bytes.

The reload delivered the complete input with matching stream digest.
Its verification session failed in the count step after 880.621 seconds
with a value error. No original numeric answer was retained. The mapped
witness check never completed. The first follow-up failed during setup
because the wrapper omitted its grace parameter. A corrected read-only
request returned HTTP 200 and the lower count above in 880.810 seconds.
Replay reconstructs the 148-byte integer response and checks its digest.
Store inventory comparisons cover file metadata, not every store byte.

## Decimal diagnosis

A read-only OSP census classified distinct literal objects. SPO found
122,786,280 typed rows in 108,771,019 pairs, excluding language-tagged
and string literals. After removing 101,688,713 singleton pairs, the
probe retained **all 7,082,306 pairs with multiple typed objects**. The
emitter replaced subjects and predicates with injective surrogates in
separate namespaces. A separate Oxigraph store loaded this probe.

| Serialized probe rows | Source | Native | Exact overlap |
| --- | ---: | ---: | ---: |
| Decimal | 20,269,561 | 20,229,889 | 4,766,589 |
| dateTime | 518,311 | 518,311 | 518,311 |
| WKT | 308,796 | 308,796 | 308,796 |
| MathML | 899 | 899 | 899 |
| Total | 21,097,567 | 21,057,895 | 5,594,595 |

A final query and the sorted dump agreed. The last loader progress
message was 27 higher. The comparator paired strictly sorted rows by
group and datatype. Decimal values were compared exactly under an ASCII
grammar. No decimal values were added or lost, and the native side had
one spelling per value. Of the 5,332,485 groups with spelling changes,
5,295,170 changed without losing rows. The other 37,315 groups contained
39,666 classes with two source spellings and three with three. Each
class of size *m* accounts for *m* − 1 missing rows.

The direct check used the original pairs on the full store. All 295
HTTP batches returned SPARQL results JSON with status 200 and a combined
10,514,870 body bytes. The private auditor reconstructed each request,
checked response digests and term shapes, rejected duplicate bindings
and compared spelling sets and finite decimal value sets. All 37,315
groups matched the surrogate spellings. None matched the original
spelling set. These targeted requests do not measure workload speed.

| Default graph | Source | Full control |
| --- | ---: | ---: |
| Selected decimal rows | 117,851 | 78,179 |
| All remaining rows | 1,253,449,947 | 1,253,449,947 |

The original pairs are distinct, so their decimal subsets are disjoint.
Subtracting their totals from the full counts gives equal residual
cardinality. This conclusion assumes the recorded mapping and store
association. Compensating differences and spelling changes remain
possible elsewhere, including other objects at the same pairs.

[RDF literal equality](https://www.w3.org/TR/rdf11-concepts/#section-Graph-Literal)
includes lexical form. Oxigraph [documents normalization](https://github.com/oxigraph/oxigraph/wiki/SPARQL/4077e0c514157dfe95f19ef7e004dc9ccfef25d0#literals-encoding).
Its [decimal parser](https://github.com/oxigraph/oxigraph/blob/7b54ff749c51baa729f7a733a2f02917823ff4a9/lib/oxsdatatypes/src/decimal.rs#L487-L558)
removes trailing fractional zeros and checks fixed-point range. The
[encoder](https://github.com/oxigraph/oxigraph/blob/7b54ff749c51baa729f7a733a2f02917823ff4a9/lib/oxigraph/src/storage/numeric_encoder.rs#L586-L655)
retains a lexical representation on native conversion failure. The
[loader](https://github.com/oxigraph/oxigraph/blob/7b54ff749c51baa729f7a733a2f02917823ff4a9/lib/oxigraph/src/storage/rocksdb.rs#L1480-L1540)
collects encoded triples in a set. This probe did not measure how often
the fixed-point representation was unavailable.

## Regeneration and disclosure

Custodians of the original small receipts can regenerate both files in
a new directory. Inputs in order are the preparation, first full load,
reload with count checks, surrogate probe and direct audit roots.

```sh
python3 -IB -W error bench/vldb/wdbench/peer_diagnostic_pack.py \
  "$PREP" "$FIRST" "$RETRY" "$PROBE" "$LOOKUP" "$NEW_OUTPUT"
```

The [generator](../../vldb/wdbench/peer_diagnostic_pack.py) checks
cumulative inventories, stage outcomes, sorted-stream commitments and
the linkage of 295 requests, bodies and metadata records. It reproduces
the reduced batch ledger from the worker index and compares its bytes
with the separate audit. It refuses export if the decoded record differs.
Compression can vary across libraries.

The public record preserves stage digests, resource counters, aggregate
outcomes and the reduced ledger. It omits raw RDF, identifiers, requests,
bindings, per-lookup digests, logs, host details and private paths. The
public replay checks commitments and accounting, including whether each
batch's losses are consistent with the class histogram. It cannot repeat
the private binding checks or authenticate the physical execution.

# How much of an RDF index is its frame directory?

On [1,253,567,798 mapped WDBench triples](billion/README.md), changing just the directory saved **385,256,902 bytes (1.46%)**. All four index orders and the dictionary remain available. Restoring the V5 directories reproduced every reference file byte for byte. Narrowing literal entries accounts for 96.60% of the saving. The cost of accessing a frame then depends on how much of the directory the reader must decode again.

| Question | Evidence | Scope |
| --- | --- | --- |
| How many bytes can the directory save? | [Six-file inventory and reconstruction](billion/files.tsv) | 21.1011 to 20.7937 logical bytes/triple on the mapped graph |
| What does a large build cost? | [Time, peak memory and temporary space](billion/README.md) | One compact import, 637,374 triples/s, 2.97 GB child maximum RSS and 38.44 GB sampled logical scratch peak. The cgroup reached the 12 GiB ceiling without an OOM kill. |
| Can a reader win back time by reusing a decoded range? | [Historical](historical/README.md) and [revision 5](revision5/README.md) paired trials | Embedded and HTTP on a separate million-triple fixture. The timing effects differed between trials. |
| Can I reconstruct the measured builds? | [Source and build instructions](source/README.md) and [development history](source/history/README.md) | Two measured patches and five intermediate variants. The format and reader remain experimental. |

The larger experiment has no paired ingestion control. Query timings below apply only to the synthetic fixture. They give no estimate of WDBench latency.

## Two independent Linux trials

[Historical prototype](historical/README.md) and [revision 5 replication](revision5/README.md) are **separate, standalone evidence packages**. Each has its own binary identities, 50 build and verification cases, 72 query sessions, 144 fresh workers, 4,608 response checks, complete paired timings and independent checksum manifest. The historical prototype had three reported structural lint findings. Use its measurements only for that prototype.

Both campaigns produced identical six-file inventories for each corresponding format on the same synthetic 1,000,717-triple graph. The offsets image fell from 7,338,025 to 7,017,361 logical bytes compared with stock. Narrow literal directories accounted for 92.7% of the 320,664 bytes saved. **Storage replicated. The timing results did not show a consistent win.**

| Within-campaign geometric mean time ratio | Historical | Revision 5 |
| --- | ---: | ---: |
| Build offsets/unset | 1.00257 | 1.04141 |
| Embedded first pass, reuse/offsets | 0.99231 | 0.97465 |
| Embedded repeat pass, reuse/offsets | 1.12729 | 0.97637 |
| HTTP first pass, reuse/offsets | 0.98805 | 1.01367 |
| HTTP repeat pass, reuse/offsets | 1.02188 | 0.95276 |

A ratio above one means slower. Three of the four query comparisons changed direction. Revision 5 HTTP p99 increased by 13.58% on the first pass and 7.77% on the repeat pass against the same offsets image without reuse. The two candidate binaries differ. These were separate campaigns in time. They provide no randomized head-to-head estimate for the revision. No observations are pooled.

## Replay the complete packet

From this directory in the repository, run `PYTHON=python3.12 bash verify.sh`. This checks both timing studies, their source receipts and the billion-triple build. The [full source check](source/README.md) also reconstructs the measured trees from Git history.

## Replay just the timing trials

From this directory, run Python 3.12 with the standard library. No TripleLight build, Java execution, network connection or original graph is needed.

```sh
python3.12 -IBS -Werror verify.py
python3.12 -IBS -Werror historical/tests.py
python3.12 -IBS -Werror revision5/tests.py
```

`verify.py` checks both manifests, verifies each dataset separately and checks for shared clean binaries, different candidate binaries, identical image inventories and disjoint session index hashes. It also rechecks each response payload against the same independently sealed Apache Jena ARQ 5.4.0 answers. The reference represents one ARQ run per full-scale query. Each standalone directory includes its own copy of the same ARQ evidence.

For one study, use its own `replay.py`. The optional `--table pairs` selector emits every matched comparison as TSV. See the [historical methods](historical/METHODS.md) or [revision 5 methods](revision5/METHODS.md) for cache scope, startup, memory, disk sampling, failures, raw-byte recovery and limitations.

| Standalone directory | SHA-256 of its `SHA256SUMS` |
| --- | --- |
| `historical` | `53c69497e6434b5152d00b3654bff33d4a5b898fa80099422bd95e4ee6c360d2` |
| `revision5` | `07c768e8f55c004c256abcff032e0453a9db255ebe44cd696f22bc94623e8c71` |

## Optional re-extraction for custodians of the original logs

`normalize.py` checks the private manifests, original per-job and per-worker outputs, every individual payload file and all five original timing tables. Its default operation is read-only. The optional `--output` creates a previously nonexistent standalone directory after checking the selected source against the matching sealed package. It preserves the archive's compressed representation and decimal spellings after verifying expanded bytes and independently recomputing the numbers.

```sh
python3.12 -IBS -Werror normalize.py historical "$HISTORICAL_RAW"
python3.12 -IBS -Werror normalize.py revision5 "$REVISION5_RAW" --output revision5-copy
```

Python callers can use `normalize.normalize(profile, source, output=None)` with the same profile names and path arguments.

The historical source root contains `discovery327`, `query328`, `results329b` and the first two directories' sibling `.sha` files. The revision 5 source root uses `replica330`, `repq330` and `repqresults330` with the same convention. The normalizer accepts only the pinned manifests. It never imports engine source or copies a private log tree. The private roots are unnecessary for every other command.

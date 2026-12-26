# SIP diagnostic replay

All **28 typed answers and 22 plan checks passed**. Both reviewer profiles admitted the grouped mask. **Full WatDiv produced no projected pair.** Only the selected diagnostic slice activated the projected reader. These results describe operator work. The packet contains no timings, query text, RDF terms, reviewer identities, diagnostic product lists, raw traces, host details or paths.

| Population | Answer slots | Plan slots | Scope |
|---|---:|---:|---|
| BSBM PC28500 | 12 | 6 | Two constructed reviewer profiles × IDs and HTTP × off, stream, bitmap. Plans exist only for HTTP. |
| WatDiv SF100 full | 8 | 8 | L3 and a derived triangle × off, closed, stream, bitmap |
| WatDiv selected slice | 8 | 8 | The same two queries and controls on an answer-preserving diagnostic subgraph |

The BSBM queries are derived grouped counts over all 10,102,032 triples. Their review-degree distributions match. A separate source oracle and two Jena bags cover both profiles. They are not official BSBM template results. The HTTP and IDs markers must agree. The grouped runs use a 1 GiB query budget and a 128 MiB cache, with typed range selection held fixed.

Full WatDiv uses 10,914,314 triples. The slice was selected to favor skippable postings and must stay separate. The private oracle counts directed friendship witnesses in the full graph, preserving duplicate projected users. L3 also has a pinned Jena answer. Both queries on both graphs must reproduce the full typed bags. The WatDiv probes use CLI queries and a 128 MiB cache. Their 1 GiB build setting does not establish a 1 GiB query cap.

## Recorded work

BSBM used the same two reviewer counts (512 and 503) and review counts (10,020 and 9,860) in both profiles. Both interfaces agreed on the following per-query counts. Each row describes one stream and bitmap comparison. The interface repetitions are not summed.

| Profile | Answer rows | Stream PSO key decodes | Bitmap PSO key decodes | Decodes avoided | Key frame bytes avoided |
|---|---:|---:|---:|---:|---:|
| Clustered | 2,722 | 1,114 | 80 | 1,034 | 558,657 |
| Dispersed | 2,713 | 1,114 | 704 | 410 | 221,427 |

All eight full WatDiv calls recorded no triangle seed event. The 1,093,515-triple slice recorded five such cases, one closed-reader fallback and two projected scans on the derived triangle. Across both graphs L3 returned 19 rows and the derived query returned 8,934 rows from 1,936 distinct users. The derived query preserves multiplicity.

| Slice triangle | POS blocks read | POS references read | OSP frames read | Decode calls |
|---|---:|---:|---:|---:|
| Stream | 209 | 207 | 414 | 416 |
| Bitmap | 177 | 176 | 352 | 353 |

On the slice, the bitmap skipped 31 POS references, avoiding 62 OSP frames. The 63 fewer decode calls include one fewer local POS decode. Recorded frame-byte reductions were 1,829 for POS and 32,906 for OSP. These counts exclude other operators and provide no full-graph savings estimate.

## Public replay

Use Python 3.10 or newer and the standard library. Keep `replay.py`, `test_replay.py`, `packet.json` and `summary.json` together. Supply `PIN` from the independently recorded packet SHA-256. Do not read the trusted digest from the files under review.

~~~bash
PIN=7bf5914bf01187c91a634fe43d2a977dac7661a0ca31a5b760e875e3311e7b03
python3 -I -B replay.py packet.json --sha256 "$PIN" --check summary.json
python3 -I -B test_replay.py . "$PIN" -v
~~~

Omit `--check` to print the exact reduction. Run `python3 -I -B test_replay.py -v` for the five synthetic checks alone. The release invocation also checks the actual packet. Public replay verifies the packet against the external commitment, requires the complete slot and evidence inventory, checks typed commitment equality and replays the scan accounting. It reconstructs the two historical review lines together and checks their exact original SHA-256.

| Frozen input | SHA-256 |
|---|---|
| Public packet | `7bf5914bf01187c91a634fe43d2a977dac7661a0ca31a5b760e875e3311e7b03` |
| Public reduction | `bc52843c7f3dcc029e29ba234fedb098a956208d09ae4b6ab6e74a3951c75a03` |
| BSBM private report | `1c1acf99cd5cc8d12e6f6e9285758264a5d61994cc31e54717335b6bf4890b3e` |
| WatDiv private report | `8da43340864798104b018d4d2eabb70f118bc4760062677466984d7c006eaf29` |
| Two-line private review | `578a11914b08b1edf3daccd3815d7180f319702d0e16172d5705ae4eb81070e1` |

## Interpreting the packet

- The packet records each checked typed bag as its multiplicity-sensitive row count and canonical digest. Raw-body hashes are separate. The private checker validates result variables, RDF types, multiplicities, Jena agreement and answer-producing trace records. Public replay compares their commitments. It cannot reconstruct omitted terms or independently re-execute a query.
- Each cell identifies its requested arm. WatDiv closed requests bitmap with the projected reader disabled. Stream and bitmap enable that reader. An execution marker can report a fallback, no attempt, a different scan or an admitted path. Off has no committed SIP choice. IDs have no plan sidecar. EXPLAIN and the original answer-producing event must agree. Inactive outcomes stay visible and receive no invented work savings.
- For paired BSBM admissions, the stream and bitmap arms must have matching mask charges, build cardinality, result sizes and PSO populations. The key decode delta counts opened key frames only. The grouped mask build scans 285,000 review rows separately. A zero-skip admission remains distinguishable from a missing admission.
- For paired WatDiv projected scans, the closed reader must decline with `blocks_unavailable`. Stream reads the whole compared population. The replay checks frame and byte conservation, POS references and OSP donor work. The decode count equals POS blocks read minus POS references read plus OSP frames read. The seed operator output counts eligible likes before later joins and projection. It can differ from the final bag size.
- A checked negative or null result can pass the audit. Fallback, absence of a seed event, no comparable pair and zero avoided work are distinct. Neither block counts nor nominal frame bytes measure physical storage traffic or end-to-end performance.

## Evidence limits

The receipt binds the original reports, the two-line audit, scripts, verification logs, three manifests, the first 16 bytes of each inspected index, query files, answer bodies, trace files, plan sidecars, the slice selection and Jena inputs. The BSBM source, full WatDiv source, selected graph and two worker digests are recorded commitments. The exporter does not reread whole stores, raw source graphs or worker executables. The public checker cannot establish raw-file contents, the provenance of a binary or the validity of the original collector from hashes alone. Rebuilding the projection requires the original holder materials.

Exit 0 means the full evidence passed. Exit 1 retains an unverified packet with all assigned slots, reported statuses when known and the missing-input inventory. It grants zero answer or plan credit. Do not publish such a packet as a completed run. Exit 2 rejects structural, byte or invocation errors.

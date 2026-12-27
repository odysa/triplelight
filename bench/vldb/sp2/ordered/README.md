# Ordered grouped counts on SP²Bench Q4

On eight grouped variants of Q4, this release records **524 processes and 4,192 successful calls**. It covers two graph sizes, two embedded Rust result modes and HTTP. All answers link to typed reference summaries. The experiment measures these grouped variants under a serial schedule. It covers neither the full SP²Bench suite nor concurrent load.

The closest test of the `mirror` setting compares it with `replay` in the **same TripleLight binary**. Across the 12 combinations of scale, mode and sweep, total request time for `replay` divided by `mirror` ranged from **1.147 to 1.577**. The mirror setting won every four-query block sum but lost 9 of 480 individual slots. The much larger fixed-to-mirror ratios also change the binary.

![Replay time divided by mirror time in two Rust modes and over HTTP](comparison.svg)

Replay reads a shared arm once and ranks it twice. Mirror uses one ranked list for both directions.
The figure compares settings requested in the timing runs. Each diamond includes work outside both request timers.
The [numeric table](#results-and-counterexamples) gives the request ratios. Run `python3 -IB chart.py` to verify the figure or
`python3 -IB chart.py --write` to regenerate it.

These measurements describe the pinned historical binaries. They precede the
[current admission checks](../group_counts.md#execution) for forced spills and empty prefixes.

## Replay the evidence

Run here with Python 3.11 or newer. Keep [answers.py](../answers.py), [group_counts.py](../group_counts.py) and [prepare.py](../prepare.py) one directory above. Offline replay uses the standard library. It starts no engines and needs no graph or answer files.

```sh
python3 -IB replay.py full01 \
  --sha256 a8da56c52ad7199df5040b1667012ff544a298a0ccf67b33e4b47dcb50022755 \
  --policy-sha256 e926e3db12c7b197b317f29d22d86f29e71b26bc768f339cff4a93f63eab53de \
  --release-sha256 84798f6c9cc4b99d2b1f5168fd06e738815ce1616bcfb10fe9407ee27839b104
python3 -IB test_authority.py
python3 -IB test_replay.py
python3 -IB test_evidence.py
```

The verifier checks the [index](full01/index.json), [policy](controls.json) and [release](full01/release.json) against the three pins. It reconstructs the process order, query assignments and expected launch commitments, checks all eight compressed ledgers and reproduces four tables byte for byte. The supplied pins identify this packet. Retain separately trusted copies when checking a new distribution.

| Evidence | Unit | Rows |
| --- | --- | ---: |
| [Process](full01/process.tsv) | Study, scale, mode and arm across both sweeps | 86 |
| [Service](full01/service.tsv) | Process stratum split by sweep | 172 |
| [Paired](full01/paired.tsv) | Matched baseline and arm within a sweep | 348 |
| [Per-query](full01/tails.tsv) | Same comparison restricted to one query | 1,392 |

[The companion report](evidence.py) repeats the checks and prints TSV. The first command adds means and whole-process ratios. The second shows each block and the service ratio after omitting that block. The last lists every slower slot in each reported direction. A call can appear in several comparisons.

```sh
python3 -IB evidence.py
python3 -IB evidence.py --blocks
python3 -IB evidence.py --losses
```

## What ran

The [query generator and oracle](../group_counts.py) group the ordered name pairs of Q4 by either `name1` or `name2`. For each group, `bag` counts all witness combinations, `partners` counts distinct other names, `keys` counts distinct journals and `mixed` returns all three counts. The oracle preserves repeated witnesses from different authors or articles and deduplicates partner names across journals. It checks group labels as strings and counts as typed integers. The two scale labels are generator targets. At 100k the references contain 8,007 groups for name1 and 8,006 for name2. At 1M they contain 78,350 and 78,344.

Each process receives the same four queries twice. Within a block all arms receive the same order. Across blocks the schedule rotates queries and balances arm position and adjacent predecessors. A first sweep can benefit from caches populated by earlier processes. The second sweep shares its process with the first.

| Study | Queries in each direction | Arms | Blocks per mode and scale | Processes | Slots |
| --- | --- | --- | ---: | ---: | ---: |
| Paired | mixed, partners | fixed, off, sparse, mirror | 4 | 96 | 768 |
| Cost | mixed, partners | direct, sparse, replay, dense, mirror | 10 | 300 | 2,400 |
| Scalar | bag, keys | main, fixed, off, sparse | 4 | 96 | 768 |
| Peer, HTTP only | mixed, partners | fixed, Oxigraph, sparse, mirror | 4 | 32 | 256 |

The [registry](controls.json) pins source revisions, executable hashes, request hashes, graph references and the peer store. `main` means the earlier revision `3fd098abc42227d8c89a8f573455ae0618d52cd9`. `fixed` means `d9e2043c97ae883f27e789860b1510f4f91d882c`. The remaining TripleLight arms use `4945bd15b95d5181cad801ac4555f12c3abe2c1a`. On this binary `off` leaves `TL_LT_GROUP` unset. Each named strategy requests the corresponding setting. In the scalar study `sparse` requests the bag or key sweep. That comparison cannot isolate sparse overlap correction.

The Rust `ids` and `owned` paths use `examples/embedded_bench`. HTTP uses the TripleLight server or Oxigraph 0.5.14. Collection requested four Rayon threads, a 128 MiB TripleLight cache, the default Oxigraph cache and a 64 MiB response cap. Local process limits were 180 s after spawn. Peer processes allowed 1,920 s, with a 115 s server timeout for Oxigraph. Only the peer study compares engines.

## Results and counterexamples

Each ratio below divides summed baseline request nanoseconds by summed arm nanoseconds over matched successes. **Above one favors the arm.** Each sweep contains 16 paired slots for a four-block study or 40 for cost. A pair of numbers gives first and repeat sweeps in that order. The studies are separate runs.

| Scale and mode | Paired fixed/mirror | Paired sparse/mirror | Cost replay/mirror | Scalar off/sparse |
| --- | ---: | ---: | ---: | ---: |
| 100k Rust IDs | 70.195 / 88.946 | 1.488 / 1.656 | 1.303 / 1.367 | 50.698 / 64.553 |
| 100k Rust owned | 52.296 / 67.641 | 1.385 / 1.473 | 1.269 / 1.305 | 44.696 / 56.506 |
| 100k HTTP | 33.547 / 45.071 | 1.244 / 1.337 | 1.147 / 1.188 | 29.331 / 42.312 |
| 1M Rust IDs | 127.920 / 148.296 | 1.590 / 1.741 | 1.510 / 1.577 | 81.491 / 91.671 |
| 1M Rust owned | 100.755 / 127.312 | 1.470 / 1.640 | 1.374 / 1.495 | 89.963 / 91.516 |
| 1M HTTP | 79.422 / 95.433 | 1.384 / 1.614 | 1.319 / 1.395 | 62.546 / 71.141 |

Request time uses the recorded `ns` field. Embedded drop time is separate. HTTP has no drop measurement. Process time covers both sweeps and work outside the request timers. For 100k Rust IDs, cost replay/mirror falls from 1.303 and 1.367 on requests to 1.009 on total process time. At 1M Rust owned, cost mirror peak RSS reached 302.6 MiB against 301.8 MiB for replay.

- In cost, seven of the nine mirror losses against replay occurred on 100k HTTP and two on 100k Rust IDs. The largest loss was 1.340 ms on the 100k HTTP repeat for `name2-partners`. Dense lost 218 of 480 slots to sparse and won 61 of 120 block sums.
- In paired, mirror lost one of 192 slots to sparse. The fixed/off ratio on 1M repeat HTTP was 0.996466 even though off won three block sums. Omitting block zero changes it to 1.006216.
- In scalar, one `name1-keys` request on 1M Rust owned took 6.863 s longer with off than fixed. That first sweep gave 0.886134 for fixed/off and a median block ratio of 0.993606. The receipts do not identify the cause.

### HTTP peer study

These are arithmetic means in milliseconds per request over 16 calls per arm and sweep. The ratios use unrounded totals. Oxigraph has 64 assigned calls across the two scales and two sweeps.

| Scale | Sweep | Oxigraph | Fixed | Sparse | Mirror | Oxigraph/mirror |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| 100k | First | 3,526.656 | 222.043 | 8.034 | 7.469 | 472.168 |
| 100k | Repeat | 3,530.467 | 206.282 | 5.945 | 4.455 | 792.454 |
| 1M | First | 49,885.729 | 3,412.925 | 58.454 | 41.969 | 1,188.625 |
| 1M | Repeat | 50,057.367 | 3,149.826 | 51.308 | 32.919 | 1,520.633 |

The corresponding Oxigraph/mirror ratios over entire process windows were 260.938 and 930.361 at 100k and 1M. The two engines use different stores and cache configurations. The comparison combines engine, plan, implementation and response costs. It does not measure a general engine ranking or a Rust-to-HTTP speedup.

## Limits of the records

- The [service table](full01/service.tsv) records 1,312 successful slots for each Rust mode and 1,568 for HTTP. No timeout, absent, route, wrong-answer, HTTP-error or other error slots were recorded. For incomplete groups the verifier retains assigned slots and suppresses the issued count because one process timeout can label several slots. Pairing then uses only shared successes and reports unmatched counts.
- The reported median uses ratios of block sums. Percentiles use nearest rank on successful calls. In groups of 16 or 40 observations p99 equals the maximum. These are repeated measurements on one collection cohort. They provide little evidence about rare events.
- The verifier checks opaque launch commitments and body-digest links to row counts and typed summaries. The equality digest for the collection environment is retained. Private commands, graph data and response bodies are absent. Public replay cannot independently regrade those bodies, establish graph equivalence across stores, or show that a requested strategy activated. The timed sessions were untraced.

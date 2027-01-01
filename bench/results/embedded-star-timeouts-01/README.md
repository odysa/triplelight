# What remains after removing dictionary decoding?

The three outstanding two-second failures in [the 1646 panel](../embedded-star-groups-03/README.md)
remain failures. Even the ID-only consumer took 7.3–11.7 seconds in a
separate relaxed run. All three are derived GROUP BY queries on the
same 1,253,567,798-triple Wikidata store. The measurements are local
embedded Rust on Apple M1 Max. They say nothing about network overhead.

| BGP | Groups | Bag count | ID only s | With IRI decode s | Decoder busy s | Top sampled ID-only leaf |
|---|---:|---:|---:|---:|---:|---|
| 151 | 6,443,894 | 15,860,639 | 7.664 | 8.991 | 2.924 | Tree::locate |
| 435 | 2,756,957 | 2,828,922 | 7.305 | 7.750 | 2.042 | Bits::select_impl |
| 144 | 2,521,439 | 4,127,114 | 11.653 | 12.242 | 2.165 | Bits::select_impl |

Process maximum RSS was 240,353,280 bytes with IDs and 242,171,904
with decoding. Tracked query reservations peaked at 45,544 and 61,928
bytes respectively. No spill. Both consumers parse count strings and
hash ordered ID/count pairs. ID timing includes these costs. Decoder
work overlaps execution so subtracting its busy time would double count.
One observation per mode, alternating order, uncontrolled filesystem
cache. Do not estimate a causal decoder cost from these differences.

## Replay and limits

Run `python3 -B bench/results/embedded-star-timeouts-01/check.py`.
The checker validates all six duration rows and three profiled rows
against previously audited group counts, total multiplicities and ordered
ID digests. It also checks the previous three timeouts. It cannot
independently recompute RDF answers from these files.

Rebuilding needs the private 1646 research checkout at
`ef509bf964c476213a7c7d62b74a8a8d6692cb27`, panel harness, side inputs
and graph. Use 1646's pages.rs with the deadline set to 60 seconds in
all modes. build.sha256 lists the release binary then the consumer source
hash. Retain 1646's adaptive route, chunk pivot, lazy pipeline, 1024
memo slots, 1024 ID batches, eight Rayon threads, 128 MiB cache and
1 MiB tracked query budget. Feed 151, 435, 144 to separate resident
ID and decode processes serially in duration.tsv order. The stderr
files include the graph identity and full process counters.

For profile.tsv repeat only the ID consumer in a fresh process.
Start macOS sample one second into each query for four seconds at
2 ms intervals. samples.tsv retains the top twelve collapsed leaf
counts per query. The sampling clock and thread scheduling affect
these counts. They prioritize investigation, without attributing all
elapsed time to any one leaf. Next compare frequency and locality of
rank/select lookups per bridge endpoint before changing cache sizes.

## Word selection ablation

The sampled select implementation first finds a rank block, then a
64-bit word, then the requested bit. On the same executable, isolate
the last step by varying TL_PICK between off (binary subdivision) and
byte (byte population prefix sums and a table lookup). Both arms keep
TL_PIVOT=chunk. The former is labeled ids-chunk-1024 and the latter
ids-byte-1024. Neither enables the separate one-shot select change.
Use two persistent processes and alternate which goes first by query.
Reverse that order on pass two. Do not compare with the earlier duration
run as a control. Check pick.tsv for each individual attempt.

The byte path was faster in all six paired observations. Total time
was 29.409 → 27.789 s on pass one and 26.062 → 24.266 s on pass two.
Across both passes elapsed time fell 3.93% on 151, 5.38% on 435 and
8.29% on 144. All twelve results have the audited digests with identical
tracked peak reservations per query and zero spill. All still took more
than six seconds. This small, hotspot-selected panel does not support
default enablement or broad speedup claims.

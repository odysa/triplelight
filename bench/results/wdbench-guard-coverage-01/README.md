# WDBench verification coverage on Linux

**The guarded policy added 11 verified answers on each interface and lost none.** In the full panel, stock (N) matched 1,236 of 2,658 requests and the guard (V) matched 1,247. The same eleven requests gained on both embedded Rust IDs and loopback HTTP. Each went from a query memory refusal to a complete match.

The frozen V3 reference combined several sources and covered 1,249 requests. Two reference answers exceeded the 100,000-row limit. The guard matched all 1,247 row-eligible references under these conditions. Another 1,409 requests had no primary reference. Sixteen of them returned complete typed answers in all four sweeps. Even unanimous agreement on those answers earns no verification credit. The other 1,393 requests without references remained incomplete.

A separate retrospective comparison used prior mapped-HDT evaluations of the sixteen unverified requests. All 64 comparisons agreed on row count, typed multiset digest and number of isolated blank labels. Each request contributes four comparisons, one per policy and interface. These checks reuse historical result records. They leave every V3 grade unchanged and do not establish fresh Jena execution. The aggregate tables omit the per-request digests needed to reproduce this comparison.

The eleven gains coincide with a panel chosen from earlier stock memory failures. That selection preceded this run, which used a frozen roster and a prespecified bundle on one revision. The targeted subset gives no held-out estimate, component ablation or latency result.

## Denominators

Each entry below is **per interface**. Each panel ran once for each of two policies on each interface. The gate and diagnostic revisit requests from the full panel. Only the four untraced full sweeps count towards primary coverage.

| Panel | Positions | V3 | Within row cap | Policy | Matched | Unverified | Incomplete |
|---|---:|---:|---:|---|---:|---:|---:|
| Gate | 30 | 14 | 14 | N | 13 | 0 | 17 |
| Gate | 30 | 14 | 14 | V | 14 | 0 | 16 |
| Diagnostic | 82 | 49 | 48 | N | 37 | 7 | 38 |
| Diagnostic | 82 | 49 | 48 | V | 48 | 7 | 27 |
| Full | 2,658 | 1,249 | 1,247 | N | 1,236 | 16 | 1,406 |
| Full | 2,658 | 1,249 | 1,247 | V | 1,247 | 16 | 1,395 |

All 11,080 assignments have a recorded outcome. The three panels contributed 120, 328 and 10,632 assignments respectively. The 30-position gate took the first six requests per family. Both policies matched the thirteen ordinary controls. N took the allowed memory refusal on the remaining reference. V matched its empty answer. The full matched answers totalled 9,338,171 rows for N and 9,357,275 for V per interface.

## What changed in the full panel

| Stock N to guard V | IDs | HTTP |
|---|---:|---:|
| Memory limit to match | 11 | 11 |
| Memory limit to row cap | 2 | 0 |
| Memory limit to byte cap | 0 | 2 |
| Memory limit to timeout | 0 | 1 |
| Timeout to memory limit | 1 | 0 |
| Timeout to row cap | 2 | 0 |
| Timeout to byte cap | 0 | 1 |
| Unchanged label | 2,642 | 2,643 |

A changed refusal gives no answer credit. Embedded execution can count IDs before serializing. HTTP can hit the byte limit before a row count is available. The two interfaces recorded different outcome labels on 530 positions under N and 533 under V. These differences alone do not establish contradictory answers.

A match requires a complete response with the exact V3 count and canonical typed multiset. Repeated bindings count. The `isolated-v1` convention canonicalizes blank labels by the multiset of rows incident on each label. Bindings with more than one distinct blank label are outside its scope. Three full-panel requests remained `unsupported_bnode` in all four sweeps. The checker treats this as incomplete.

The private review compared final count evidence, including counts disclosed by some capped responses, completed metered chains and typed answers. It also checked repeated typed commitments and isolated blank counts. A truncated body or abandoned staged buffer supplies no final count. Full sweeps exposed counts on 1,915 positions, including 1,911 with repeated count evidence. They supplied repeated typed bags on 1,263 positions. Across panels, 101 positions supplied count evidence and 68 supplied typed bags in multiple phases. There were no observed count or typed disputes, unknown storage-error counts, or mismatched complete answers. These checks leave unobserved answers unresolved.

## What the traces establish

The separate diagnostic used an earlier screen of 72 requests plus ten historical reachability requests. Both settings enabled `TRIPLELIGHT_TRACE_PLAN=1`. Only V also enabled a temporary `TL_CRJ_LOG` sink. The projected trace fields agreed across interfaces on all 82 positions under each setting.

N recorded no metered chain. Under V, 38 requests carried an anchored-chain plan marker. Each of the 37 requests in the predeclared compiled cohort had one metered paid-pivot attempt. A plan marker alone cannot certify completion. Both positive controls passed the registered output-count and work checks. The table separates meter outcomes from final query grades per interface.

| Paid-pivot outcome | Attempts | Final match | Final unverified | Final incomplete |
|---|---:|---:|---:|---:|
| Complete | 13 | 9 | 4 | 0 |
| Work limit | 14 | 3 | 3 | 8 |
| Row limit | 10 | 0 | 0 | 10 |

The work ceiling is 67,108,864 units per attempt and the staging ceiling is 100,000 rows. A stopped attempt emits no rows. Six work stops still led to complete final answers, three with reference credit. The diagnostic also recorded 16 meeting batches on 13 requests under V, with nine eligible, four fixed and three unbound. No meeting fallback or anchor handoff was recorded. Plan counts, empty-proof outcomes and aggregate chain counters are in `facts.json`. Diagnostic activation cannot establish what executed in the untraced sweeps.

The holder rechecked all 328 diagnostic observations against the requested physical modes and plan counts. Neither policy recorded an anchor-product event or marker. N recorded no disjoint proofs or corresponding markers. Each V interface recorded one empty-star proof and one exhausted loop-guard proof, each paired with its plan. The aggregate checker now rejects a stock disjoint marker even if the reported proof count remains zero. This amendment leaves the data tables and computed summary unchanged. Per-request pairing requires the restricted records.

## Conditions and comparison boundary

The source was frozen at TripleLight #762. One release build supplied a fixed executable per interface, reused for both settings. All twelve sessions ran on one Linux x86-64 boot, with Rust 1.100.0, an eight-CPU affinity set, four Rayon threads, statistics disabled and one client. The mapped `derived-55-v1` snapshot held 1,253,567,798 triples. The run observed zero resident file pages across the six store files before each sweep. Subsequent requests could warm the cache.

The order was gate, diagnostic, full. Within each panel it was N IDs, V IDs, V HTTP, N HTTP, each starting a fresh worker. N omitted all ten settings in `facts.json` under `profile.V`. V requested them together, covering paid-pivot chains, anchor products, automatic sideways information passing, reachability choices, path factoring and disjoint proofs. Requested controls do not establish that each operator ran. No single switch receives causal credit.

The cache allowance was 6 GiB, the query budget 1 GiB, the worker cgroup limit 12 GiB and the enclosing service limit 13 GiB. Swap was disabled. Workers had 300 seconds to start. Each query had 60 seconds plus 2 seconds of grace and caps of 100,000 rows and 32 MiB. A query can exceed its internal budget even when the operating system has free memory. The ID worker reached the cgroup ceiling in both diagnostic and both full sweeps. There were no cgroup OOM events or kills. `sessions.tsv` reports the largest worker cgroup peak per sweep rounded up to MiB, including charged file pages, and summed kernel `memory.events.max` counts. The kernel can record multiple events while handling one query.

Across all sessions 1,106 HTTP byte-cap stops and twelve final shutdowns account for 1,118 worker segments. Every worker segment ended with signal 15. All twelve supervising services exited with status zero. Failed assignments remain in their original positions. No session clocks are released.

## Disclosure limits

These are exact counts. Six of the 26 joint cells contain one position each, one in the gate, one in the diagnostic and four in the full panel. All eleven selected positions occupy the same joint cell, so knowing that a request was selected reveals its four outcome labels. Other logs could also link particular requests to outcomes. Removing request identifiers and text does not guarantee anonymity. The tables use neither cell suppression nor added noise. Confidential or commercial workloads need a separate disclosure review before sharing comparable evidence.

## Replaying the aggregate

Use Python 3.12 and its standard library in this directory. Check `SHA256SUMS` against an independently retained release digest first.

```sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror replay.py
python3.12 -IBS -Werror test_replay.py -v
```

`joint.tsv` groups positions by their four observed labels within each panel. A complete result is labeled by grade. Otherwise the label is the terminal status. `selected` gives the number from the previously chosen eleven within each full-panel cell. It is unused in the admission panels. The table groups the two policies of each interface side by side. `sessions.tsv` follows actual sweep order.

For each interface, take gains as V matches outside the N match set and losses in reverse. Then intersect the two gain sets or the two loss sets. Subtracting the sets of dual-interface matches can misclassify one-sided changes. The tests include distinct joint tables with identical per-interface margins.

`replay.py --emit` recomputes `summary.json` without reading that summary. The default command also requires byte equality. The private holder checked the source, build, registration, complete capture, primary reference and independent review before redaction. Public replay reproduces the arithmetic and checks consistency of the supplied aggregates. It cannot authenticate the underlying graph, rerun the requests, regrade answer terms or independently recover membership and trace identities.

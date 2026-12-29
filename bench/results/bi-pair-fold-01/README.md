# When does it pay to cache a join between two predicates?

On the larger generated graph, the existing cache rejected one of the two columns needed for a repeated report. A snapshot-local projection of their intersection cut the time for the **first six Q3 requests by a factor of 3.08–3.55** against the same binary with projection disabled. On the smaller graph, both ordinary columns fit their encodings. Building the pair **slowed all eight matched blocks** there and took extra memory. Leave the experiment disabled.

**Strict correctness failed.** All 768 timed Q3 answers matched. All 80 scale-11 Q4 replies, including stock and diagnostics, missed the frozen Jena answer. The registered gate permits the separate Q3 comparison on this specific historical failure. It excludes scale-11 Q4, whole-workload and process memory ratios. This packet contains an experimental source delta and results for review. It changes no runtime defaults.

![First six Q3 calls by scale, startup condition and API. The scale-1 pair loses and the scale-11 pair wins.](scale.svg)

## What changed

Q3 compares two review counts per product, divides them and returns the ten highest ratios with a product IRI tie-breaker. Query-specific date filters can share the work of finding the product and date attached to each review. The projection stores the **matching subjects' key and value contributions**. It can serve new filter windows without storing result rows or rejoining subjects.

```mermaid
flowchart TB
    subgraph Before
        A[Two date filters] --> B[Request both ordinary columns]
        B --> C[Aligned columns or dense or sparse fallback]
        C --> D[HAVING and ordinary ranking]
    end
    subgraph After
        E[Same filters and ordinary column requests] --> F{Opted in with eligible total IRI order}
        F -->|No| G[Ordinary execution]
        F -->|Yes| H{Complete pair admitted or resident}
        H -->|First touch or decline| G
        H -->|Yes| I[Sum two filter bits per local code by key]
        I --> J[HAVING and score evaluation]
        J --> K{Prefix requested and lexical proof succeeds}
        K -->|No| L[Ordinary ranking]
        K -->|Yes| M[Select the proved IRI prefix]
    end
```

| Arm | Executable | `TL_PAIR_FOLD` | Treatment |
|---|---|---|---|
| S | Stock | absent | #795 engine |
| O | Patched | absent | Ordinary path in the changed binary |
| J | Patched | `projection` | Pair with ordinary ranking |
| P | Patched | `prefix` | Pair with an optional shortcut for IRI order |

S/O measures changes to the unselected path, including binary layout. O/J isolates projection in the same binary. J/P isolates the extra prefix option conditional on projection. S/J and S/P compare with the stock engine. No comparison combines API clocks.

The builder merges two complete predicate ranges in predicate–subject–object order, checking strict subject order on both sides, including unmatched tails. If both are partial functions, each matching subject contributes exactly once. Distinct subjects sharing a product and date remain separate. A repeated subject, out-of-range key, excessive local dictionary or exhausted allowance declines the optimization. An I/O failure propagates. Both filters have their own bit for each local value, so overlap contributes to both counts. Each count fits 32 bits under the intersection bound.

There is one pair slot per snapshot and a separate second-touch policy. The pair uses spare capacity and ordinary admissions can reclaim it when unpinned. Each bucket holds 16-bit codes with at most 4,096 local values. The builder supports up to 1,048,576 dense key positions. It also needs transient staging and scan storage. A query with an explicit work-memory budget bypasses the pair. No persisted index or answer cache is added.

For a key-only order or a single primary score term across all surviving groups, P can select from ordered IRI keys. The ID order of encoded terms can differ from lexical IRI order when one name prefixes another. The shortcut checks surviving groups and handles these prefixes, falling back on insufficient proof. Score-only slices and unranked queries cannot use the pair. Two ambiguous tie slices previously changed first encounter order in an earlier prototype. Preserving their ordinary encounter order here is a stronger regression check than SPARQL requires.

## Paired results

The registered primary measure adds the first six Q3 calls at scale 11. It includes first-touch fallback and construction on request two and excludes startup. Each ratio below is the geometric mean of two within-block ratios. Above one favors the denominator. See the [block losses, startup, repeats and absolute RSS](RESULTS.md) and [all 936 eligible comparisons](effects.tsv).

| Start | Scale 1 O/J | Scale 11 O/J | Scale 11 S/J | Scale 11 J/P |
|---|---:|---:|---:|---:|
| Embedded IDs, fresh | 0.876 | 3.550 | 3.534 | 0.978 |
| Embedded IDs, reopen | 0.869 | 3.508 | 3.421 | 0.997 |
| HTTP, fresh | 0.813 | 3.356 | 3.405 | 0.975 |
| HTTP, reopen | 0.861 | 3.082 | 3.125 | 1.018 |

* **Construction and reuse.** Diagnostic replicas show a dense fallback on the first call. At scale 11 the product column was rejected for encoding and the date column admitted. O kept the dense route. J and P built the pair on the second request and hit on later ones. O/J for the first HTTP call on reopen was 0.851. Through two calls, scale-11 O/J was 1.254–1.501 across the four panels. Adding startup to six calls reduced the range to 1.655–3.420. At scale 1, even the median of calls 3–6 favored the ordinary columns in every O/J block.
* **Prefix selection.** Scale-11 J/P for the median of calls 3–6 was 1.148–1.222. Over the initial six requests P lost four of eight matched blocks against J. Scale 1 used ordinary ranking in both arms for Q3. A successful warm shortcut is insufficient evidence for selecting P automatically.
* **Memory.** Scale 1 added 3,552,772 bytes for 1,600,000 pair entries. Scale 11 added 38,752,772 bytes for 17,600,000. The charged total including ordinary columns at admission was 16,995,476 and 109,155,468 bytes respectively. These are diagnostic cache charges. Whole-process peak RSS includes staging, mapped pages, startup and both control queries. Scale-1 O/J RSS ratios were 0.973–0.982. At scale 11 fresh embedded peaks spanned 1,956.91–2,286.27 MiB for O and 2,274.73–2,275.09 MiB for J. The worker table retains each absolute measurement.
* **Scale also changes score diversity.** Review round `t` for product `p` has month `1 + (p + (80000 × scale + 5)t) mod 12`. At scale 1 all 80,000 products qualify and 6,667 share the highest score. At scale 11 only 293,333 of 880,000 qualify, all with ratio 1.0. The generator independently identifies the tenth and eleventh products. The size comparison mixes column eligibility, filter selectivity and ties. These two points cannot establish a general size threshold.

## Answer accounting

| Stage | Processes | Assigned | Exact | Historical Q4 failures | Missing |
|---|---:|---:|---:|---:|---:|
| Traced replicas and guards | 24 | 384 | 368 | 16 | 0 |
| Uninstrumented timing | 64 | 1,024 | 960 | 64 | 0 |
| Total | 88 | 1,408 | 1,328 | 80 | 0 |

The three named queries use saved Jena responses, with an in-memory model at scale 1 and TDB2 at scale 11. The comparison preserves row order, variable names, term types, lexical forms, multiplicity and missing bindings. Q3 also has a generator-derived check. The separate scale-1 guard covers an overlapping window, score ties, errors, an unbound score, key-only order and OFFSET, with generator-derived references. There is no independent Jena claim for those variants.

Scale-11 Q4 has different terms **and** a different order. The top result for Feature30 is `524.7661` against `524.77765` in the reference. Feature10 and Feature0 also exchange places. Every arm reproduced the same [historical response](source/driver/prior-q4.json). The cause is unresolved here. All wrong clocks remain visible in the [call ledger](calls.tsv). A different wrong hash, mixed Q4 outcomes, another miss, unverified slot, missing diagnostic route or failed process invalidates the comparisons.

## Limits and replay

These two generated BI fixtures contain 9,207,080 and 101,277,080 triples. They differ from the captured BSBM Explore workload. Each block has serial repeated requests on a single Mac boot with background activity and uncontrolled OS page residency. There are only two matched observations per API, opening and scale. Traces come from separate processes. The experiment leaves concurrency, memory-constrained use, general query mixes, ingestion and larger graphs open. A sensible next test would choose the pair only after observing the ordinary column rejection and charge any decision overhead.

```sh
python3.12 -IBS -Werror verify.py --tests
```

The command verifies the packet including its failures and re-creates all public tables and the diagram in memory. A successful replay preserves the failed strict gate. [Protocol, source reconstitution and fresh-run instructions](METHOD.md) distinguish the archived acquisition kit from the measured revision. [Workers](workers.tsv) and [sanitized session records](evidence/sessions.jsonl) retain all starts, clocks, route records and answer identities.

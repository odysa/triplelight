# Wave 66. Evaluate string predicates on borrowed terms

The 12 generated lexical filters took **279.497 → 138.046 ms over HTTP** and **272.476 → 132.366 ms in owned Rust** with four Rayon workers. Every query in this group was faster in all three interfaces in that run. One worker showed a small regression for repeated values.

## Execution and correctness

A unary FILTER with a constant string argument only needs an acceptance decision. Recognize `STRSTARTS`, `STRENDS` and `CONTAINS` over a variable or `STR(?v)`, with optional negations. Compile the predicate once, borrow each dictionary value and keep only rows that pass. The grouped evaluator can use the same test on group keys. Other expressions retain scalar evaluation. Scratch terms and unbound positions follow the ordinary term rules.

```mermaid
flowchart LR
  subgraph Before
    A[Flat solutions or groups] --> B[Resolve owned terms]
    B --> C[Construct STR and boolean terms]
    C --> D[Effective boolean value]
  end
  subgraph After
    E[Filter or group test] --> F{Recognized constant string test}
    F -->|Yes| G[Compare borrowed lexical form]
    F -->|No| H[Scalar evaluation]
    G --> I[Type and tag compatibility]
    H --> I
    I --> J[Acceptance or scalar result]
  end
```

An argument type error must still fail a negated filter. A plain needle works with any string literal. A language-tagged needle requires the same tag, including matching base direction when present. The previous scalar implementation missed that direction check. All five two-argument string operations, including `STRBEFORE` and `STRAFTER`, now share the [SPARQL 1.2 argument compatibility rules](https://www.w3.org/TR/sparql12-query/#func-arg-compatibility). Direction tests run separately with `rdf-12` enabled. The benchmark uses the default RDF model.

## Paired measurements

One GCP n2-highmem-4, Rust 1.100.0, same Linux boot, statistics on, 6,144 MiB cache. Compare `0ef6c225` and `1900bad6` in ABBA order for each interface. Warm each query twice per process, then take seven timed observations for the first two groups and thirteen for slices. Each cell sums the per-query means of two process medians in milliseconds. Counts in parentheses show how many query means decreased. The HTTP clock includes the entire response. Owned Rust returns decoded terms and embedded IDs leave the answers encoded. The two starts per binary give limited evidence about small effects.

| Group | Workers | HTTP | Owned Rust | Embedded IDs |
|---|---:|---:|---:|---:|
| Lexical | 1 | 276.677 → 138.475 (11/12) | 272.883 → 131.610 (12/12) | 272.817 → 132.891 (12/12) |
| Lexical | 4 | 279.497 → 138.046 (12/12) | 272.476 → 132.366 (12/12) | 272.860 → 134.948 (12/12) |
| Group filters | 1 | 269.802 → 140.803 (8/8) | 271.972 → 136.009 (8/8) | 269.738 → 136.113 (7/8) |
| Group filters | 4 | 261.920 → 133.594 (8/8) | 268.563 → 137.362 (7/8) | 267.232 → 133.372 (8/8) |
| Group slices | 4 | 74.750 → 67.645 (18/18) | 54.393 → 53.137 (15/18) | 54.090 → 53.117 (15/18) |

`repeat` uses only 32 distinct strings. At one worker its HTTP time rose from 1.966 to 2.190 ms. With four workers the owned `bound` control rose from 2.604 to 2.670 ms. The four-worker `fallback` expression includes `LCASE` and stays on the scalar path. Its HTTP time moved from 29.481 to 26.286 ms. Treat that movement as a control when interpreting small differences.

The [earlier experiment](../bench/results/vldb-wave66/pilot/) measured `d599b502` and `b72d5224` before the argument fix and integration. It produced a similar four-worker lexical result of 280.635 → 140.616 ms over HTTP. Its slice controls went from 52.070 to 54.119 ms in owned Rust and from 52.463 to 54.357 ms in IDs, opposite to the later movement. Keep the experiments separate.

## Reproduce and check

[Raw reports](../bench/results/vldb-wave66/) contain every timed sample, warmup, executable SHA-256, store manifest hash, query hash and typed answer digest. [The generator](../bench/vldb/lexical.py) enumerates expected counts independently on 327,680 triples, with IRIs, Unicode, language tags, noncanonical integer spellings and repeated values. The eight group filters use the independent [month and ranking oracle](../bench/vldb/group_oracle.py). The 18 slice controls match the earlier [Wave 52](perf-vldb-wave52.md) results.

```sh
w=bench/vldb
r=bench/results/vldb-wave66
p=bench/results/vldb-wave52
for d in "$r" "$r/pilot"; do
    for t in 1 4; do
        python3 "$w/path_membership.py" verify "$d" "$d/modes-$t.json"
        python3 "$w/mode_summary.py" synthetic:grouped-filters "$d/filters-$t.json" \
            --reference "$p/descending-keyed-filters.json"
    done
    python3 "$w/group_oracle.py" "$d/filters-1.json" "$d/filters-4.json"
    python3 "$w/mode_summary.py" synthetic:grouped-slices "$d/slices.json" \
        --reference "$p/iribase-descending-slices.json"
done
```

Build [both release pairs](../bench/vldb/README.md#compare-http-and-embedded-rust) into separate directories. For the main comparison use a fresh `work` directory and the synthetic four-order BSBM store for the two group suites.

```sh
python3 "$w/lexical.py" "$work" --binary "$A/triplelight"
for t in 1 4; do
    export RAYON_NUM_THREADS=$t
    python3 "$w/modes.py" "$work/queries" "$work/store" "$work/modes-$t.json" \
        --baseline "$A" --release "$B" --runs 7
    python3 "$w/modes.py" synthetic:grouped-filters "$base" "$work/filters-$t.json" \
        --baseline "$A" --release "$B" --runs 7
done
python3 "$w/modes.py" synthetic:grouped-slices "$base" "$work/slices.json" \
    --baseline "$A" --release "$B" --runs 13
```

The scalar differential covers 144 combinations including embedded newlines, empty needles and double negation. The pinned W3C SPARQL 1.1 run retained 352 passes out of 353. The remaining case is the existing `cast-decimal` lexical difference. The RDFS run retained 31 passes and five recorded differences.

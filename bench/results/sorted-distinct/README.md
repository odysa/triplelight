# CPU distinct counts over in-memory index tails

The baseline (A) is e3378ca35c0987aa126ade2473a316f2163196d0 with the same embedded benchmark driver. B adds the sorted-tail reduction. Both use release builds with the server feature on an Apple M1 Max. The six queries share one generated 5,308,423-triple in-memory graph. Each predicate has a different pair count. Subjects repeat up to seven times and each predicate has seven distinct objects.

Each API starts eight processes in ABBABAAB order. Every process runs 24 passes over all six queries. The first four passes warm the engine. Each cell pools 80 timed samples from four processes. Times are in milliseconds, p50 is the median and p95 uses nearest rank. A ratio above one favors B. The driver checks every typed integer against the generator, including warmups.

Embedded times include Database::query_json. HTTP times include a localhost POST and reading the complete JSON response over a fresh connection. The driver waits for statistics before timing and checks answers after timing. The shared development machine had concurrent activity. Treat these measurements as local diagnostics. They cover single-client in-memory queries only.

## Reproduce

From the candidate checkout, use a clean baseline checkout at the revision above. Copy the example there so the embedded clients match.

```sh
cp examples/distinct_bench.rs "$BASE/examples/"
(cd "$BASE" && cargo build --locked --release --features server --bin triplelight --example distinct_bench)
cargo build --locked --release --features server --bin triplelight --example distinct_bench
python3 bench/vldb/sorted_distinct.py "$BASE/target/release" target/release target/distinct.json
```

## Results

[Samples, queries and binary hashes](m1-max.json)

| API | Pairs | Variable | Main p50 | CPU p50 | Ratio A/B | Main p95 | CPU p95 |
|---|---:|---|---:|---:|---:|---:|---:|
| embedded | 65,537 | ?s | 0.0475 | 0.0349 | 1.36× | 0.0578 | 0.0418 |
| embedded | 65,537 | ?o | 0.0346 | 0.0203 | 1.71× | 0.0395 | 0.0253 |
| embedded | 1,048,579 | ?s | 0.3685 | 0.3718 | 0.99× | 0.3987 | 0.4030 |
| embedded | 1,048,579 | ?o | 0.3772 | 0.0387 | 9.75× | 0.4162 | 0.0467 |
| embedded | 4,194,307 | ?s | 1.4519 | 1.4529 | 1.00× | 1.5965 | 1.5656 |
| embedded | 4,194,307 | ?o | 1.4422 | 0.0447 | 32.29× | 1.6178 | 0.0556 |
| http | 65,537 | ?s | 0.5163 | 0.3615 | 1.43× | 2.6084 | 0.4607 |
| http | 65,537 | ?o | 0.4213 | 0.3596 | 1.17× | 2.2612 | 0.4500 |
| http | 1,048,579 | ?s | 0.8110 | 0.7195 | 1.13× | 2.2343 | 0.8365 |
| http | 1,048,579 | ?o | 0.9009 | 0.4239 | 2.13× | 2.8131 | 0.5635 |
| http | 4,194,307 | ?s | 1.8662 | 1.6607 | 1.12× | 4.5679 | 1.8614 |
| http | 4,194,307 | ?o | 1.8596 | 0.4497 | 4.14× | 4.2129 | 0.5515 |

Long object runs benefited most. On the largest predicate the median improved 32.29× embedded and 4.14× over HTTP. The two larger embedded subject medians changed by less than 1% in the slower direction. The first baseline HTTP process was slower across all queries, so the HTTP tail differences in particular may reflect machine load.

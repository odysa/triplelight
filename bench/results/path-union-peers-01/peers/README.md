# Positive-return property paths on HTTP and embedded Rust

**The adaptive path reduced total time in all eight matched comparisons with the disabled build. Six of the 88 individual comparisons regressed, all over HTTP.** This exploratory experiment covers eleven selected synthetic queries on two tiny graphs. The configurations differ in startup, caching and execution. Results apply to this workload and host.

![Serial service rates for TripleLight stock, disabled and adaptive, and Oxigraph, on two graphs and two passes](throughput.svg)

## What the ratios measure

O is Oxigraph 0.5.14. S is stock TripleLight. U and A use the same patched executable with `TL_PATH_UNION` absent or set to `adaptive`. A tests for positive cycles on the intersection of the selected predicates' subject and object domains. For example, `?x (:p|:q)+ ?x` asks which vertices can return to themselves by a nonempty walk. The timed set selects this specific shape.

Each column divides the first configuration's time by the second's. We sum eleven queries per matched block, then take the geometric mean of twelve ratios. Above one favors the denominator. O/A was the primary comparison. **U/A** better isolates the opt-in change. S/U is the sham control for changes between executables.

| Graph | Interface | Pass | O/A | O/S | O/U | S/A | U/A | S/U |
|---|---|---|---:|---:|---:|---:|---:|---:|
| Small | HTTP | First | 6.088 | 4.174 | 4.089 | 1.458 | 1.489 | 0.980 |
| Small | HTTP | Repeat | 6.520 | 4.459 | 4.921 | 1.462 | 1.325 | 1.104 |
| Small | Owned Rust | First | 43.176 | 10.041 | 9.966 | 4.300 | 4.332 | 0.992 |
| Small | Owned Rust | Repeat | 81.457 | 11.337 | 11.253 | 7.185 | 7.238 | 0.993 |
| Expanded | HTTP | First | 26.576 | 9.664 | 9.574 | 2.750 | 2.776 | 0.991 |
| Expanded | HTTP | Repeat | 34.137 | 10.103 | 10.570 | 3.379 | 3.230 | 1.046 |
| Expanded | Owned Rust | First | 98.958 | 12.711 | 12.670 | 7.785 | 7.810 | 0.997 |
| Expanded | Owned Rust | Repeat | 150.548 | 13.817 | 13.995 | 10.896 | 10.757 | 1.013 |

The largest O/A ratio, 150.548 on expanded Rust repeats, combines an O/U ratio of 13.995 with a U/A ratio of 10.757. Equal weight per query label gives O/A of 49.269. The choice of weighting matters. On small HTTP repeats, S/U alone was 1.104 and the worst U/A regression was `blank_mixed` at 0.944. See [block totals](blocks.tsv), [contrasts](contrasts.tsv) and [all labels](labels.tsv).

![All 88 paired comparisons of the adaptive switch to the disabled executable, with six regressions in orange](increment.svg)

## Checks and limitations

All **4,224 timed answers** matched archived strict Jena ARQ results, respecting bags and any required order. Separate smoke and diagnostic calls also tested ordered results, blank nodes, fallbacks and unordered slices. The latter allowed 96 legal alternatives to Jena's choice. Both stopped pilots remain in [coverage](coverage.tsv). Only the third registration supplied timings.

The graphs have 835 and 6,547 triples. The same Mac ran one client at a time with background activity from `fseventsd` and `WindowServer`. Each pass began with a check. File caches were uncontrolled. These observations cannot establish cold-cache performance, broad engine rankings or an effect on production workloads.

## Reproduce offline

Verify the manifest against a trusted copy first. CPython 3.12 or 3.14 with its standard library suffices.

```sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror test_replay.py
python3.12 -IBS -Werror verify.py
```

[Methods and evidence](METHODS.md) describe the private registration, stopped pilots, clocks and redaction. Inspect [latency and QPS](latency.tsv), [worker lifetimes and RSS](workers.tsv) and [setup](setup.tsv).

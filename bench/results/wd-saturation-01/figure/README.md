# Sat8 primary timing comparison

![Paired ratios of cumulative to saturated full-width reserve. Embedded means are 0.97052 cold and 0.97220 repeat. HTTP means are 0.99756 and 0.99734. Omitting query 143 reverses both HTTP directions.](sat8-primary.svg)

## Reproduction

Use the reviewed eight-arm release and Python 3.12 with the standard library. Set `RELEASE` to the directory containing `sat_schema.py`, `check.sh` and `data/sessions.jsonl`. Run from this figure directory.

```sh
(cd "$RELEASE" && ./check.sh)
python3.12 -IBS -Werror sat_figure.py "$RELEASE" sat8-primary.svg --check
python3.12 -IBS -Werror sat_figure.py "$RELEASE" regenerated.svg
cmp sat8-primary.svg regenerated.svg
```

The generator verifies the pinned schema and session digests, requires complete reference matches and checks the annotations against the data. It writes only a new file or compares bytes with `--check`. The SVG contains ratios and study labels. It has no external assets, raw timings or machine identifiers. Release checks verify recorded grades and cannot independently reconstruct the underlying answers.

## Reading the plot

All 2,560 timed requests across eight arms matched their V3 typed bag references. Each of the 32 points compares the same ten selected queries in one block, interface and start condition. Divide the sum for cumulative integer reserve (arm 4) by the sum for saturated full-width reserve (arm 5). The geometric mean gives each of the eight blocks equal weight. Ratios above one favor arm 5. The all-arm intersection and the two-arm intersection coincide.

Embedded `ids_ns` covers parsing through ID visitation before typed export. HTTP `http_ns` covers the request through response. Each cold process starts after observing zero pages resident in six store files. Later requests can reuse pages. The immediate repeat launches another process without eviction. Neither treatment fixes cache state for each query.

The full result retains the one primary pair exceeding the strict 1.5× threshold in either direction. Arm 4 took 1.531× arm 5 on c2rpqs/234 in HTTP repeat, block 1. Each sensitivity row excludes the named query from both arms in every block, then recomputes the ratios. Removing /234 tests the whole query. Removing /143 changes both HTTP directions. Neither replaces the primary comparison.

Physical positions of the cold and repeat pairs were disjoint between arms despite balanced within-interface slots. The differences are descriptive. They do not establish a policy effect, support changing a default, or generalize to the full WDBench corpus.

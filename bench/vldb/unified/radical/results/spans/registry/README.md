# Shared positive demands

The standalone [reverse oracle](../../../study/fixtures/registry.rs) is
frozen in `d823003afe86f379b7a2e7a8157925687cff6ada`. All triple
coordinates, weights and distances are integers. Parsing IDs through
a floating point type can silently change a term.

| Packet | Input rows | Predicate rows | Positive pairs | Weight |
|---|---:|---:|---:|---:|
| [10M](10m-adaptive.json) | 10,000,000 | 4,000,000 | 289 | 1,504 |
| [Citations](pilot-citations.json) | 352,807 | 352,807 | 245 | 1,306 |
| [GO-basic](pilot-ontology.json) | 71,496 | 57,456 | 20 | 97 |

Take headerless sorted SPO triples of little-endian u64 terms.
Deduplicate adjacent equal rows. Use the first SPO row's predicate
unless an explicit predicate is supplied. Keep n matching rows in
SPO order. For zero-based i from 0 through 15, sample the row at
floor(i × n / 16). Its subject contributes a left occurrence with weight
1+(i mod 3). Its object contributes a right occurrence with weight
1+(i mod 5). Repeat each side's first occurrence once, then sort each
side independently by (ID, weight). Never collapse repeated IDs.
There are 17 entries per side, total mass 32 × 47 = 1,504.

An entry in `distance[i][j]` is zero for no positive path or the
minimum positive length from `left[i][0]` to `right[j][0]`.
The flattened schedule has offset 17i+j, with i outermost. A diagonal
requires a real edge or cycle. The aggregate weights each positive
pair by the product of its two occurrence weights once. The oracle
uses reverse BFS on predecessor IDs and counts first arrivals before
suppressing already expanded nodes. The [forward oracle](../../../study/fixtures/witness.rs)
independently starts at each source. Its ordered proof ledgers agree
on predicate, edge count, positive pairs and weight.

## Input SHA-256 values

```text
6b78433760f3a1c8aa79f958fe34fc5f1925a1bfa1629299a4f57c17e5c56a8d  10m-adaptive
14de55904eca82e8a19ae33e36ebccad2ed065ad2cd2486c8a8ee0a61699b5b2  pilot-ontology
b6f7c27db363f9d190d9a806a1bc421b60b206ca18c9f036b4ee601786014e4a  pilot-citations
```

## Replay

```sh
cd bench/vldb/unified/radical
rustc +1.100.0 --edition=2021 -O -D warnings study/fixtures/registry.rs -o "$OUT/registry"
for graph in 10m-adaptive pilot-citations pilot-ontology; do
  "$OUT/registry" "$SOURCE/l4-$graph/rows.bin" > "$OUT/$graph.json"
  cmp "results/spans/registry/$graph.json" "$OUT/$graph.json"
done
```

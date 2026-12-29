# Independent answer checks for adaptive path alternatives

This packet checks the sealed ten-profile `union-return-348-v1` matrix. The preflight covers **8,760 assigned calls in 408 scheduled workers**. These are plans. Native results require a separate capture replay. The scripts use only Python's standard library and run no Java, Rust, server or network operation.

## Scope

| Profiles | Triples per graph | Cases each | Assigned per profile | Reference |
|---|---:|---:|---:|---|
| small | 835 | 27 | 3,492 | SCC and archived strict ARQ |
| expanded | 6,547 | 27 | 3,492 | SCC and archived strict ARQ |
| control32, pressure32 | 49,161 | 18 | 216 | SCC and archived strict ARQ |
| control40, pressure40 | 61,449 | 18 | 216 | SCC |
| boundary64, boundary2, boundary1 | 98,569 | 19 | 228 | SCC and path witnesses |
| guard1 | 106,507 | 19 | 228 | SCC and path witnesses |

`suite.py` and `profiles.tsv` are exact copies of the frozen generator and matrix. Their hashes and ten plan hashes are pinned. The independent evaluator reads the serialized triples and checks each expected answer, order policy, candidate count and path shape. It specializes to the pinned unary templates.

The three packets in `arq/` are unchanged copies of the earlier strict Jena 5.4.0 registration 02, whose manifest SHA-256 is `11c8d03494618d4e1f9519ad63d8bb7c74b5ac2c02e51a3698d3159361f7fa17`. The archived 32,768-candidate control and pressure packets are byte-identical. One copy suffices. Matching requires the full graph, bundle and every query digest, a clean strict ledger and raw response commitments. This supplies 72 distinct historical ARQ executions across 90 profile-case positions. There is no ARQ coverage by extrapolation, even for unchanged queries on larger graphs.

## Method and witnesses

A closed walk uses only vertices with incoming and outgoing edges. Intersect those supports, form the induced forward and reverse adjacency lists, and perform iterative Kosaraju passes with explicit finish markers. A vertex has a positive return exactly when its strongly connected component has at least two vertices or it has a self-loop. This part uses linear work and space in the selected graph. It relies on neither lexical edge monotonicity nor the generator's per-root search. The sequence control uses a two-state product graph for `a | (b/b)`. Constants use a reverse flood from actual predecessors. The model never materializes reachable pairs on a long chain.

The four boundary templates per graph have the same selected triple count, 98,431 at depth 256 and 102,400 at depth 8,194. Their sole answer is the isolated positive self-loop at `z-rank-0`. Replacing `w-c → w-d` with `w-b → w-d` adds only `w-b` to the candidate domain. Its other incident edge is `w-a → w-b`. The loop remains last in the sorted candidate domain, with one-based ranks 65,535 and 65,536. This changes the adaptive rank width from two bytes to four.

The gzip TSVs in `paths/` list actual terms and the next predicate for paths of 2, 256 and 8,194 candidate vertices. The verifier checks each arc and label. For the matching upper bound it removes the isolated loop, drains all remaining vertices by indegree and propagates the longest chain ending at each. This gives a graph property. Actual stack growth and refusal require worker evidence. The array bounds in `preflight.json` assume exactly `n` retained IDs. With rank size `r` the ID and mark payload is `(8 + 3r)n` bytes. A fully provisioned search adds `4rn` bytes. If growth beyond 8,192 entries retains the old allocation, at least 8,192 + 8,193 pairs overlap. At 65,535 narrow ranks this costs at least 1,048,570 bytes including IDs and marks. Six bytes remain under 1 MiB before other charges.

The typed validator distinguishes IRIs from blank nodes. Unordered unary results compare named term multiplicities and the incidence multiplicities of anonymous terms under a per-response bijection. Ordered sequences rename blanks by first appearance. The blank join retains a repeated binding. ORDER BY requires the explicit sequence. LIMIT 2 OFFSET 1 without ORDER BY permits any ordered pair of distinct terms from the five full answers. The stricter native contract requires first matching predicate arm and ascending source order within the arm. In the matched packets Jena returns `[a,v]` for both slices while the registered native sequences are `[m,u]` and `[u,v]`. Slice legality and direct agreement are counted separately.

## Offline replay

Use CPython 3.12 or 3.14 from this folder. Compare the manifest to its trusted digest first.

```sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror tests.py -v
python3.12 -IBS -Werror check.py | cmp - preflight.json
```

The tests include all 512 three-vertex directed graphs, all 256 two-node binary relation pairs, nonlexical path order, malformed typed terms, out-of-order calls, changed row counts, body substitution, assignment drift, historical input mismatch, raw log and rank-field mutations. Simulated rows used in tests are outside the measurement evidence.

For the original registration let `ROOT` contain `registration01`, `reg01.sha` and, after acquisition, `trial01`. The registration check needs only the first two. Run the remaining commands after all workers have stopped. Use fresh output locations outside the kit.

```sh
PIN=f694e44069aa2f2060b3bb78f3481a8a711448d5724fa2ad1b1df736d1885acb
set -- --registration "$ROOT/registration01" --index "$ROOT/reg01.sha" --index-sha256 "$PIN"
python3.12 -IBS -Werror check.py "$@" | cmp - preflight.json
python3.12 -IBS -Werror captures.py "$@" --trial "$ROOT/trial01" \
  --export "$NEW_ARCHIVE" > "$NEW_REPORT"
python3.12 -IBS -Werror captures.py --archive "$NEW_ARCHIVE" | cmp - "$NEW_REPORT"
```

The raw reader binds plans, worker order, binary paths, arm settings, requested memory, sample and log hashes, complete response bytes, status, embedded row count and the producer's answer claim. Rank diagnostics are checked against the graph witnesses. A one-pass incomplete candidate count is a lower bound. The archive stores the ordered calls, synthetic response bodies in base64, worker commitments and boundary event fields. Its replay checks registration pins and every assigned outcome. The archive cannot recover omitted process details. Retain separate producer checks for activation, timing, process safety and resource accounting.

A nonzero exit signals malformed evidence or an inadmissible result. `admission` permits recorded pressure memory refusals. `all_correct` requires zero exceptions. Blocked requests stay in coverage. A refused request contributes no answer. Compare APIs, arms and passes separately in `by_group`. The checker computes no timing ratios.

# Independent answer checks for compressed candidate membership

This packet checks the sealed ten-profile `union-return-354-v1` matrix. The preflight covers **17,892 assigned calls in 828 scheduled workers**. These are plans. Native results require a separate capture replay. The scripts use only Python's standard library and run no Java, Rust, server or network operation.

## Scope

| Profiles | Triples per graph | Cases each | Assigned per profile | Reference |
|---|---:|---:|---:|---|
| small | 835 | 27 | 7,614 | SCC and archived strict ARQ |
| expanded | 6,547 | 27 | 7,614 | SCC and archived strict ARQ |
| control32, pressure32 | 49,161 | 18 | 324 | SCC and archived strict ARQ |
| control40, pressure40 | 61,449 | 18 | 324 | SCC |
| boundary64, boundary2, boundary1 | 98,569 | 19 | 342 | SCC and path witnesses |
| guard1 | 106,507 | 19 | 342 | SCC and path witnesses |

`suite.py` and `profiles.tsv` are exact copies of the frozen generator and matrix. Their hashes are pinned here. The matrix seal supplied by the operator commits to the binaries, producer kit and ten plan hashes. The independent evaluator reads the serialized triples and checks each expected answer, order policy, candidate count and path shape. It specializes to the pinned unary templates.

The three packets in `arq/` are unchanged copies of the earlier strict Jena 5.4.0 registration 02, whose manifest SHA-256 is `11c8d03494618d4e1f9519ad63d8bb7c74b5ac2c02e51a3698d3159361f7fa17`. The archived 32,768-candidate control and pressure packets are byte-identical. One copy suffices. Matching requires the full graph, bundle and every query digest, a clean strict ledger and raw response commitments. This supplies 72 distinct historical ARQ executions across 90 profile-case positions. There is no ARQ coverage by extrapolation, even for unchanged queries on larger graphs.

## Method and witnesses

A closed walk uses only vertices with incoming and outgoing edges. Intersect those supports, form the induced forward and reverse adjacency lists, and perform iterative Kosaraju passes with explicit finish markers. A vertex has a positive return exactly when its strongly connected component has at least two vertices or it has a self-loop. This part uses linear work and space in the selected graph. It relies on neither lexical edge monotonicity nor the generator's per-root search. The sequence control uses a two-state product graph for `a | (b/b)`. Constants use a reverse flood from actual predecessors. The model never materializes reachable pairs on a long chain.

The four boundary templates per graph have the same selected triple count, 98,431 at depth 256 and 102,400 at depth 8,194. Their sole answer is the isolated positive self-loop at `z-rank-0`. Replacing `w-c → w-d` with `w-b → w-d` adds only `w-b` to the candidate domain. Its other incident edge is `w-a → w-b`. The loop remains last in the sorted candidate domain, with one-based ranks 65,535 and 65,536. This changes the adaptive rank width from two bytes to four.

The gzip TSVs in `paths/` list actual terms and the next predicate for paths of 2, 256 and 8,194 candidate vertices. The verifier checks each arc and label. For the matching upper bound it removes the isolated loop, drains all remaining vertices by indegree and propagates the longest chain ending at each. This gives a graph property. Actual stack growth and refusal require worker evidence. For adaptive ranks only, the array bounds in `preflight.json` assume exactly `n` retained IDs. With rank size `r` the ID and mark payload is `(8 + 3r)n` bytes. A fully provisioned search adds `4rn` bytes. If growth beyond 8,192 entries retains the old allocation, at least 8,192 + 8,193 pairs overlap. At 65,535 narrow ranks this costs at least 1,048,570 bytes including IDs and marks. Six bytes remain under 1 MiB before other charges.

The typed validator distinguishes IRIs from blank nodes. Unordered unary results compare named term multiplicities and the incidence multiplicities of anonymous terms under a per-response bijection. Ordered sequences rename blanks by first appearance. The blank join retains a repeated binding. ORDER BY requires the explicit sequence. LIMIT 2 OFFSET 1 without ORDER BY permits any ordered pair of distinct terms from the five full answers. The stricter native contract requires first matching predicate arm and ascending source order within the arm. In the matched packets Jena returns `[a,v]` for both slices while the registered native sequences are `[m,u]` and `[u,v]`. Slice legality and direct agreement are counted separately.

## Assignment and memory checks

Both embedded IDs and HTTP run stock S, unchanged selector U in the patched binary, packed P, compact C, single B, adaptive A, plain L, bits I and span T. Only the two ordinary profiles have timing blocks. Each of 18 blocks includes all nine fresh processes per API with 11 first and 11 repeat requests per process. The Williams design puts each arm twice in each position and each ordered adjacent pair twice per API. Adjacent block pairs reverse arm and query order. The remaining profiles contribute only diagnostics. Together these give 14,256 timing assignments and 3,636 diagnostic assignments.

The raw reader checks process arguments, settings, sample and log digests, trace boundaries, complete responses, row counts and the producer's verdicts. It requires exact diagnostic field types and compares domain and search probes across compatible accepted kernels. It rejects markers in timed passes. A one-pass incomplete domain gives only a candidate lower bound.

For L, I and T, an admitted search retains four bytes per rank, the fresh hierarchy H and the stack reservation peak, together Q. Each nonempty hierarchy level costs eight bytes per group of at most 64 entries, recursively to one word. L omits the hierarchy. A depth witness constrains the overlap of the previous stack and new 12-byte frames during growth. For T, the LP64 directory doubles and each 40-byte slot covers up to 129 candidates. The checker bounds retained IDs I and construction peak P including directory overlap. With staged output W, the reported component peak must equal `max(P, I+Q, I+H+W)` and fit the query budget. This checks selected component charges only. Actual process memory, backend caches and elapsed time need separate measurements.

## Offline replay

Use CPython 3.12 or 3.14 from this folder. Compare the packet manifest to its trusted digest first. Run the following checks without a registration.

```sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror tests.py -v
python3.12 -IBS -Werror check.py | cmp - preflight.json
```

Tests include all 512 three-vertex digraphs, 256 pairs of two-node relations, blank terms, illegal calls, tampered responses and traces, registration drift, pressure refusals, fallback success and a torn sample file. Generated mock calls provide no performance evidence.

Set WORK to the matrix root and SEAL to the digest printed by the producer's freeze command. Check the actual enrollment before acquisition.

```sh
set -- --index "$WORK/registration.json" --index-sha256 "$SEAL"
python3.12 -IBS -Werror check.py "$@" --registration "$WORK" | cmp - preflight.json
```

After workers stop, use the same shell arguments and fresh output paths outside the kit. Retain the complete raw matrix, archive, reports, exit statuses and digest. Carry the trusted registration index and archive digest separately for offline replay.

```sh
python3.12 -IBS -Werror captures.py "$@" --registration "$WORK" --trial "$WORK" \
  --export "$ARCHIVE" > "$RAW_REPORT"
APIN=$(shasum -a 256 "$ARCHIVE/SHA256SUMS" | cut -d' ' -f1)
python3.12 -IBS -Werror captures.py "$@" --archive "$ARCHIVE" \
  --archive-sha256 "$APIN" > "$REPLAY_REPORT"
cmp "$RAW_REPORT" "$REPLAY_REPORT"
```

A nonzero status signals malformed evidence or a failed admission. Fatal profile corruption may prevent an archive seal. In that case retain the original files and inspect the profile error. Replay checks the ordered answer projection and worker commitments. Only raw replay reads process launches, logs and sample files. Keep the producer's independent timing and worker safety checks.

A private decline may still produce a correct fallback. `pressure` lists diagnostic pressure calls and declines, while `exceptions` lists every unmatched assignment. Admission allows explicit memory refusals exclusively on pressure-policy calls. HTTP requires 503 plus the captured memory error body, and the embedded helper must report the memory status without an answer. A refusal earns no correctness credit. `all_correct` requires zero exceptions. Unsealed prefixes are unverified, and undispatched calls stay blocked in coverage. Compare arms, APIs and passes separately in `by_group`. The checker computes no timing ratios.

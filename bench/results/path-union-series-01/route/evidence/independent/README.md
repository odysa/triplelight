# Independent answer checks for passive and surveyed predicate routing

This packet checks the sealed ten-profile `union-return-358-v1` matrix. The preflight covers **8,760 assigned calls in 408 scheduled workers**. An independently registered adversary adds **2,400 calls in 156 workers**. These are plans. Native results require a separate capture replay. The scripts use only Python's standard library and run no Java, Rust, server or network operation.

## Scope

| Profiles | Triples per graph | Cases each | Assigned per profile | Reference |
|---|---:|---:|---:|---|
| small | 835 | 27 | 3,492 | SCC and archived strict ARQ |
| expanded | 6,547 | 27 | 3,492 | SCC and archived strict ARQ |
| control32, pressure32 | 49,161 | 18 | 216 | SCC and archived strict ARQ |
| control40, pressure40 | 61,449 | 18 | 216 | SCC |
| boundary64, boundary2, boundary1 | 98,569 | 19 | 228 | SCC and path witnesses |
| guard1 | 106,507 | 19 | 228 | SCC and path witnesses |

`suite.py` and `profiles.tsv` are exact copies of the frozen generator and matrix. Their hashes are pinned here. The matrix seal supplied by the operator commits to the binaries, producer kit and ten plan hashes. The independent evaluator reads the serialized triples and checks each expected answer, order policy, candidate count and path shape. It specializes to the pinned unary templates.

The three packets in `arq/` are unchanged copies of the earlier strict Jena 5.4.0 registration 02, whose manifest SHA-256 is `11c8d03494618d4e1f9519ad63d8bb7c74b5ac2c02e51a3698d3159361f7fa17`. The archived 32,768-candidate control and pressure packets are byte-identical. One copy suffices. Matching requires the full graph, bundle and every query digest, a clean strict ledger and raw response commitments. This supplies 72 distinct historical ARQ executions across 90 profile-case positions. There is no ARQ coverage by extrapolation, even for unchanged queries on larger graphs.

## Method and witnesses

A closed walk uses only vertices with incoming and outgoing edges. Intersect those supports, form the induced forward and reverse adjacency lists, and perform iterative Kosaraju passes with explicit finish markers. A vertex has a positive return exactly when its strongly connected component has at least two vertices or it has a self-loop. This part uses linear work and space in the selected graph. It relies on neither lexical edge monotonicity nor the generator's per-root search. The sequence control uses a two-state product graph for `a | (b/b)`. Constants use a reverse flood from actual predecessors. The model never materializes reachable pairs on a long chain.

The four boundary templates per graph have the same selected triple count, 98,431 at depth 256 and 102,400 at depth 8,194. Their sole answer is the isolated positive self-loop at `z-rank-0`. Replacing `w-c → w-d` with `w-b → w-d` adds only `w-b` to the candidate domain. Its other incident edge is `w-a → w-b`. The loop remains last in the sorted candidate domain, with one-based ranks 65,535 and 65,536. These legacy rank boundaries remain useful for checking stack reservations.

The gzip TSVs in `paths/` list actual terms and the next predicate for paths of 2, 256 and 8,194 candidate vertices. The verifier checks each arc and label. For the matching upper bound it removes the isolated loop, drains all remaining vertices by indegree and propagates the longest chain ending at each. This gives a graph property. Actual stack growth and refusal require worker evidence.

The typed validator distinguishes IRIs from blank nodes. Unordered unary results compare named term multiplicities and the incidence multiplicities of anonymous terms under a per-response bijection. Ordered sequences rename blanks by first appearance. The blank join retains a repeated binding. ORDER BY requires the explicit sequence. LIMIT 2 OFFSET 1 without ORDER BY permits any ordered pair of distinct terms from the five full answers. The stricter native contract requires first matching predicate arm and ascending source order within the arm. In the matched packets Jena returns `[a,v]` for both slices while the registered native sequences are `[m,u]` and `[u,v]`. Slice legality and direct agreement are counted separately.

## Probe predictions

[check.py](check.py) reconstructs the ordinary matrix and the separate paired-cycle graph. Both require the source commitments for cumulative patch `f8112c6ccbf735fa41fae1d8c6d9125ab820ae5e3ec99be5b9e6c4334a421b33`. Keep the registrations separate.

HTTP and embedded IDs each run six arms. S uses stock, U the patched binary without a selector, I raw IDs with bits, T compressed IDs with bits, R passive routing and V eager survey. The 12 timed blocks use six cyclic shifts interleaved with their mirrors. Each arm occupies each position twice and each directed adjacent pair occurs twice per API. The ordinary matrix has 6,336 timed requests for 11 queries at two scales, plus 2,424 diagnostics. The adversary has 2,304 timed requests for eight queries, plus 96 diagnostics. Only diagnostic processes enable markers.

[predict.py](predict.py) models the two-arm fixtures independently of the native counters. The model uses the external builder's sorted N-Triples dictionary including predicates and high bits for term kinds. Four lower-bound streams reproduce the candidate intersection. An exhausted or strictly greater opposite cursor rules out that arm for a subject hit. A stale lower cursor gives no such proof. V refreshes a stale cursor and checks the classification against actual outgoing labels, including edges to noncandidate sinks.

The model represents certified positions explicitly. Blocks of up to 35 candidates retain every known position. For larger blocks the model enumerates consecutive and striped groups, a prefix, a suffix and four residue classes. A group qualifies only if every member has the same singleton sign. Selection uses the largest set with deterministic tie order. This avoids reusing the packed decoder. A recursive lowlink traversal on the bounded two-label fixtures counts baseline successor calls and first-arm exact stops per source. The deep four-label fixtures bypass binary routing and use the iterative SCC proof and equal-probe checks.

Each accepted two-arm event must match predicted fill, adjacency and ordering seeks, plus any routing fields. A directed lookup saves at most one adjacency seek. It saves zero when T already stops after a first-arm exact hit. R preserves T's fill count. Each survey seek can displace at most one later fill probe.

```text
edge_saved   = T.edge_seeks - X.edge_seeks
unsaved      = X.directed - edge_saved
fill_shifted = T.fill_seeks - X.fill_seeks
net_saved    = edge_saved + fill_shifted - X.survey_seeks
```

The replay's `effects` list compares R or V to T for one case and API, requiring both accepted and matched. Positive, zero and negative net savings are labeled gain, tie and loss. Check `admission` and `route_errors` first. A probe is one logical storage seek. Fewer seeks alone do not imply lower latency or less physical I/O.

### Paired-cycle adversary

[signs.py](signs.py) reconstructs 129 disjoint two-cycles for each of four label patterns. Each pattern has 258 answers and two 129-ID blocks. The pure pattern adds one disjoint source-to-sink arc to resolve the other predicate. Swapping the predicates preserves ordered answers. Every pair issues two initial successor lookups. Each pair except the last also issues two terminal misses, giving 514 lookups. Only an odd-ranked source with a first-arm edge can stop early at its predecessor. The model checks this closed form against its traversal.

The values below are predictions from [adversary.json](adversary.json), conditional on successful search.

| Pattern | T adjacency | R directed | R net saved | V directed | V survey | V net saved |
|---|---:|---:|---:|---:|---:|---:|
| alt | 1028 | 257 | 257 | 514 | 128 | 514 |
| alt_swapped | 899 | 257 | 257 | 514 | 129 | 385 |
| pure | 899 | 514 | 385 | 514 | 0 | 385 |
| pure_swapped | 1028 | 514 | 514 | 514 | 0 | 514 |
| overlap | 899 | 0 | 0 | 0 | 257 | −257 |
| overlap_swapped | 899 | 0 | 0 | 0 | 257 | −257 |
| period3 | 985 | 89 | 89 | 224 | 85 | 205 |
| period3_swapped | 942 | 44 | 44 | 224 | 86 | 187 |

## Memory and outcomes

LP64 directory slots cost 40 bytes. Each block stores its base and packs up to 128 deviations from consecutive IDs. The maximum deviation occurs at the end. The model computes exact two-label retained and peak ID payloads from ranks, including simultaneous old and new directory or scratch allocations. A search retains four bytes per candidate plus the fresh hierarchy and stack peak. After search, only the ID column and fresh hierarchy overlap the staged output. T, R and V must agree on these heap charges and on ordering probes. These figures exclude cursors, other operator charges and allocator overhead. Measure RSS separately.

An incomplete domain count is only a lower bound. A private decline produces zero staged rows and can still yield a correct fallback. A memory refusal receives zero answer credit. The `admission` flag permits recorded pressure-policy memory refusals. `all_correct` requires every registered answer. An HTTP refusal needs captured 503 response bytes and a memory prefix. An embedded refusal requires the helper's memory status without a row count. Unsealed prefixes stay unverified and blocked calls stay in coverage. Preserve all raw files even when corruption prevents a complete archive.

## Offline replay

Use CPython 3.12 or 3.14 from this folder. Compare the manifest to its trusted digest first.

```sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror tests.py -v
python3.12 -IBS -Werror check.py | cmp - preflight.json
python3.12 -IBS -Werror check.py --adversary | cmp - adversary.json
```

Use one WORK and its independently retained freeze SEAL at a time. For the main study use `set --` and `EXPECTED=preflight.json`. For the separate study use `set -- --adversary` and `EXPECTED=adversary.json`. Check the enrollment before acquisition.

```sh
set -- "$@" --index "$WORK/registration.json" --index-sha256 "$SEAL"
python3.12 -IBS -Werror check.py "$@" --registration "$WORK" | cmp - "$EXPECTED"
```

After workers stop, use the same arguments and fresh output paths. Preserve both exit statuses. Replay requires the trusted registration index and archive manifest digest.

```sh
python3.12 -IBS -Werror captures.py "$@" --registration "$WORK" --trial "$WORK" \
  --export "$ARCHIVE" > "$RAW_REPORT"
APIN=$(shasum -a 256 "$ARCHIVE/SHA256SUMS" | cut -d' ' -f1)
python3.12 -IBS -Werror captures.py "$@" --archive "$ARCHIVE" \
  --archive-sha256 "$APIN" > "$REPLAY_REPORT"
cmp "$RAW_REPORT" "$REPLAY_REPORT"
```

Raw replay checks plans, arguments, selectors, budgets, sample and log digests, trace positions, bodies and producer verdicts. Archive replay uses a sealed projection of those calls and worker commitments. Keep the controller's separate process, resource and timing checks. Historical ARQ coverage is limited to the four exact profile matches above. The adversary uses the independent graph and count oracles. Fabricated calls in tests provide no benchmark evidence.

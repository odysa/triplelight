
# Single-pass union candidates and adaptive cycle search

This packet prepares a six-arm synthetic experiment under the revised `union-return-348-v1` event contract. It contains no native results. Keep the original pilot and strict registrations unchanged. Graphs use `https://example.org/union/` IRIs. The small, expanded and 32,768-candidate graphs and case bundles match the strict rerun byte for byte. The ordinary twelve-block query order uses the original seed. Hardware, binary and schedule differences preclude pairing wall times across studies.

## Design

| Arm | Executable | `TL_PATH_UNION` | Purpose |
|---|---|---|---|
| S | stock | absent | Production comparison |
| U | patched | absent | Sham for code and build effects |
| P | patched | packed | Two-pass collection and wide successor search |
| C | patched | compact | Two-pass collection with a smaller search that gives up successor skips |
| B | patched | single | One-pass collection with P's wide search |
| A | patched | adaptive | One pass, narrow ranks when possible and joint stack growth when needed |

The primary comparison is U over A in each API, graph and pass, with S over A reported beside it. P over B isolates single-pass collection plus its admission and capacity policy. B over A on the ample ordinary profiles mostly exercises rank width. P over C and C over A keep the earlier space and probe trade-off visible. Report S over U, all other contrasts, every failure and the worst case, even if the aggregate improves. A change in collection also changes growth and copying. The controls do not isolate every implementation detail. There is no default-enablement threshold.

The [matrix](profiles.tsv) contains ten prespecified profiles. Each receives twelve fresh diagnostic processes, one per API and arm. Only diagnostics set `TL_PATH_UNION_TRACE=1`. Two complete Williams cycles give twelve matched timed blocks for small and expanded. The Rust orders in each cycle are `SUAPBC UPSCAB PCUBSA CBPAUS BACSPU ASBUCP`. HTTP reverses the row in each block. Every arm occupies each position once and every ordered adjacent pair occurs once per API per cycle. The leading API alternates by block. All arms use the same deterministic query permutation in each block. Adjacent block pairs have reversed permutations. Each worker runs a first traversal then repeats that same order.

Each ordinary profile has 324 diagnostic and 3,168 measured calls. Each of four pressure profiles has 216 diagnostic calls. Each of four rank and guard profiles has 228 diagnostic calls. The full matrix assigns 8,760 calls in 408 processes. Pressure and boundary profiles cannot request timing blocks.

## Run and replay

Use CPython 3.12 or 3.14 on Linux or macOS with an idle host, a single client and an existing empty private `WORK`. `STOCK` and `PATCH` must each contain a server-enabled `triplelight` plus the standalone `wdbench-ids` binary from `bench/vldb/wdbench`. Use matching release flags. Stock is `c70db09a0247c7dffbc7c144d10b157cda04bc6e`. The treatment adds the adaptive implementation over the forward-union tree `c2cdb6f6cce0640a64c6f1d85e9572f6e62c505e`. The treatment is identified by the fourteen updated paths in `SOURCE.sha256`. The binary patch from stock has SHA-256 `05573452ced3cd065b3780d58262ea912f0858f72ece0c9ba7dd761c07795069`. The patch adds a preallocation check for private cursor bodies, holds the overlapping stack charges before allocation and stops a scan at the first prefix known to be too large. The full logical census is required for accepted attempts. Shared backend pages and pinned postings are outside private cursor reservations. Preserve both source identities, patches, toolchain, flags and build logs separately. The worker and framing helpers in `support/` retain their upstream license.

From this directory, run offline checks first. The second command refers to the patched checkout.

```sh
KIT="$PWD"
shasum -a 256 -c SHA256SUMS
(cd "$PATCH_SOURCE" && shasum -a 256 -c "$KIT/SOURCE.sha256")
python3.12 -IBS -Werror tests.py -v
python3.12 -IBS -Werror check_inputs.py
```

Freeze all inputs and record the printed pins outside the run directory before measurement. The last shell variable consumes the unused columns of each TSV line. Use absolute directories.

```sh
{
    read -r header
    while read -r name scale pressure depth memory cycles rest
    do
        d="$WORK/$name"
        mkdir "$d" || exit 1
        python3.12 -IBS -Werror runner.py freeze --stock-bin "$STOCK" --patch-bin "$PATCH" \
            --out "$d/plan" --scale "$scale" --pressure "$pressure" --boundary-depth "$depth" \
            --memory-mib "$memory" --cycles "$cycles" > "$d/pin" || exit 1
        printf '%s  %s\n' "$(cat "$d/pin")" "$name"
    done
} < profiles.tsv
```

Run the matrix once in order. Use the second pass for offline replay after acquisition. Preserve all partial outputs and exit codes. Any infrastructure correction needs a separately labelled registration. Do not silently retry or replace profiles.

```sh
for step in run report
do
    {
        read -r header
        while read -r name rest
        do
            d="$WORK/$name"
            set -- --plan "$d/plan" --pin "$(cat "$d/pin")" --output "$d/run"
            rc=0
            if test "$step" = run
            then
                python3.12 -IBS -Werror runner.py run "$@" > "$d/run.log" 2> "$d/run.err" || rc=$?
            else
                python3.12 -IBS -Werror report.py "$@" > "$d/report.json" 2> "$d/report.err" || rc=$?
            fi
            printf '%s\n' "$rc" > "$d/$step.rc"
        done
    } < profiles.tsv
done
```

For individual registrations, `--scale 1` or `--scale 8` defaults to two cycles. `--pressure 32768`, `--pressure 40960` and `--boundary-depth 256` default to diagnostics only. The guard requires `--boundary-depth 8194 --memory-mib 1`. `--pressure` and `--boundary-depth` are mutually exclusive.

## Graph model and answer checking

The ordinary panel has eleven active shapes, including swapped and repeated arms, blanks, an empty candidate domain, cross-label cycles with spurs, a skewed hub, an acyclic chain, a dense component and an eight-arm return. The expanded graph repeats disconnected families eight times. Sixteen extra diagnostics include a ninth resolved label, duplicates and missing labels, identity, inverse and sequence arms, constants, repeated bindings, a join with duplicate blanks, selective filtering and slices. The timing panels use exactly these 835- and 6,547-triple graphs.

An independent search begins at each start's outgoing neighbors and collects positive returns. It is checked against transitive closure on all 512 directed three-vertex graphs. Separate controls evaluate identity, constants, inverse arcs, sequences, filters and binding multiplicity. The checker decodes every complete unary answer, requires the projected column and checks typed multiplicities, including one blank-node bijection per response. Blank multiplicities suffice in this unary grammar. Ordered cases use first-occurrence renaming. The extra order check uses first outgoing arm and ascending subject ID for each arm, including branches to sinks. This is a stock compatibility requirement. SPARQL permits other unsorted orders.

The pressure graphs use independent three-edge chains with two candidate midpoints each. One extra self-loop makes positive controls with the first or last arm containing that return. The two sizes have 32,768 and 40,960 base candidates before the extra self-loop. Run the identical graph at 64 and 1 MiB. With exact arrays the latter size needs 1,474,560 bytes for P or B, 1,146,880 for C and 901,120 for fully provisioned narrow A. Other live charges and the collection high-water mark still matter.

The boundary graph starts with 32,767 independent chains. Rewiring one acyclic edge creates an extra candidate without changing selected triple count. The same last-ranked self-loop is the sole answer on both sides of 65,535 to 65,536. A second choice changes sink edges into chain connectors. Four queries cross rank width with candidate-path depth 2 or 256 on the same graph. All have four resolved labels and identical first-step cardinality. The 64, 2 and 1 MiB registrations use this exact graph. They test full provision, limited wide stacks and the narrow admission boundary respectively. A depth-256 traversal that grows by doubling must admit at least 384 overlapping stack pairs at the last growth.

The low-budget guard extends depth to 8,194. It uses a DAG and one isolated self-loop. At 65,535 ranks, even the smallest growth beyond 8,192 live entries needs 16,385 old and new stack pairs together. The narrow ID and mark arrays plus those pairs require 1,048,570 bytes before the input row, arm handles and cursor boxes. Only six bytes remain out of 1 MiB. Check for a refusal during descent and verify no leaked prefix. At 65,536 candidates, the minimum wide payload already exceeds that budget. In the inspected ordinary path, all selected first-step pairs are buffered before unbound closure. Their 16-byte payload alone exceeds 1 MiB. The guard therefore fixes the engine budget at 1 MiB. Avoid unbounded all-pairs evaluation of this deep case in other engines.

Every non-loop pressure or boundary edge strictly advances in lexical order. Any closed walk must stay at one vertex. The oracle checks this invariant while identifying self-loops in linear work. [check_inputs.py](check_inputs.py) independently streams the sorted triples, computes longest paths in topological order, verifies both exact candidate counts, validates the final self-loop and checks equal selected edge counts. The model never materializes reachable pairs on the long chain.

## Trace and memory audit

P and C retain their original trace grammar and report requested SCC bytes, including on refusal. B and A always append `id_capacity=I rank_bytes=R stack_capacity=K domain_complete=D` in this order, including on empty answers and declines. The former three-field suffix is rejected. A successful one-pass search has zero count seeks. Its fill seeks must match the original endpoint census. The report checks accepted markers within each API and case for identical domain probes, candidate counts, row counts and order probes. P, B and A also require the same edge seeks. C may have a different edge count. Diagnostics enforce the registered shape rules. No timed call may emit a marker. Planner-dependent control shapes may use their original fallback.

For n candidates, I retained ID slots, R bytes per rank and K peak charged stack pairs, B and A report SCC payload R(3n + 4K). The audited search payload is 8I plus the SCC bytes. K includes overlapping reservations during growth and can exceed traversal depth. B always uses four-byte ranks and full stacks. A switches from two to four bytes after 65,535. The checker admits only bounded narrow ID slack. With exact IDs, full provision costs 36n for P and B, 28n for C and 22n for narrow A. Limited A with exact IDs costs 14n + 8K or 20n + 16K. The 24n transient ID growth bound is a separate upper bound. It is neither an observed peak nor an extra simultaneous charge during search.

For B and A, `domain_complete=0` means the scan stopped at the retention limit plus one, during failed ID growth or before the scan could finish. The reported count is a lower bound even if it happens to equal the model's final count. It cannot exceed that count. The retained ID capacity cannot exceed the observed count. Only a decline with no search reservation, edge probes, ordering probes or committed rows is legal in this state. `domain_complete=1` requires the exact final count even on refusal.

B and A record R, K and SCC bytes only after a successful reservation. A refused initial charge leaves all three zero. A successful marks-only charge can have positive R and zero K. The peak includes old and new stack storage immediately upon an overlap charge, even if reallocation then fails. Charged array bytes must fit the budget on declines as well as successes. The report's `interpretation` field distinguishes exact counts from lower bounds, requested SCC bytes from peak charges, and real search reservations from absent charges. Raw counters remain available. Only accepted events receive the full `payload` estimate. Process RSS includes startup, cache and allocator effects. No array formula includes output materialization, other operators, cursors or the allocator.

## Failure and measurement rules

The stock CLI builds a bare four-order snapshot with external sorting and one loader. A separate process verifies it. Both APIs open the same snapshot. Capture checks its digests and the pinned executables before and after. Readiness checks the exact triple count. Use the same boot and preserve machine details. Fresh workers can see warm file pages. The first pass is a worker traversal without cache eviction. The repeat uses the same worker and query order.

The engine timeout is 10 seconds, the exchange guard adds three, and the cache target is 32 MiB. Caps remain 100,000 rows and 33,554,432 bytes. One client runs serially. Rayon uses one thread. The HTTP server uses its normal worker count with statistics disabled. Activations are diagnostic evidence. Per-request receipts preserve the result status and complete successful body by digest. An unexpected preflight result or probe mismatch blocks the whole timing phase. A broken exchange stops the worker and leaves the rest of its assignments blocked. No retries are hidden.

Explicit memory limits and declines are permitted outcomes only on the special pressure-labelled queries. A memory-limit response remains a failed answer in coverage. An accepted fallback must independently match its full answer. Inspect `coverage`, `failures` and `comparison_errors` even when `valid` is true. The latter denotes protocol completion with admissible outcomes. Neither pressure nor boundary results receive speed ratios.

`report.py` separates API, pass, arm and clock. `ids_ns` stops before answer export. `http_ns` covers one fresh POST through body drain. Observer wall time includes the worker exchange and answer export, excluding subsequent validation, archiving and process startup. Quantiles use nearest rank. Serial QPS divides successful calls by summed service seconds. For each of fifteen comparisons and both clocks, divide the first arm's block total by the second's matched total, then take the geometric mean. Above one favors the second arm. Preserve individual block values, per-case estimates, sham, worst regressions and RSS. The experiment supports mechanism checks on these selected shapes, without inference to larger workloads.

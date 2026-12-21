# Releasing traversal state before fan replay

A repeated-predicate fan uses two edge patterns with the same center.
For center $c$ with $k_c$ neighbors, the producer enumerates $k_c^2$
ordered demands, including identities. The [prefix scheme](crj-fan-prefix-proof.md)
can avoid matching repeated prefixes twice. A retained tape still grows
with the number of centers. The output and live traversal indexes compete
for the same query budget. Here the immutable PSO index replaces that tape.

```mermaid
flowchart LR
  subgraph Before
    A[PSO groups] --> B[Prefix directory and center tape]
    B --> C[CRJ and verdict table]
    C --> D[Replay retained groups into output]
    B --> D
  end
  subgraph After
    P[PSO groups] --> Q[Register ordered distinct pairs]
    Q --> R[Drop directory and finish CRJ]
    R --> S[Extract minority and drop solver]
    S --> T[Probe minority and emit]
    P -->|same snapshot again| T
  end
```

## Contract and proof

Enable `TL_CRJ_FACTOR=fan-rescan` to share prefixes during registration
or `fan-rescan-all` to visit the entire local product. Choose the solver
with `TL_CRJ`. Ordinary execution is unchanged. Both options work with
meeting proofs and staged schedules. Output is private until both passes
succeed. The active snapshot, predicate, binding, path orientation and
group order are fixed across both scans. Reading two successive versions
of a mutable index would invalidate this algorithm.

Let $D$ be the set of distinct ordered pairs presented by the fan. Every
member receives an exact Boolean verdict before replay. For shared
registration the already-registered square of a repeated prefix is the
only square omitted. The earlier prefix proves all of its pairs belong
to $D$. All pairs outside that square are inserted as usual. Neither
registration scheme suppresses repeated output witnesses.

Choose the most frequent verdict $b$ on $D$, breaking ties toward false.
Store just $E=\{p\in D:v(p)\ne b\}$ keyed in the producer's orientation.
For each pair of each center, the second scan emits precisely when
$b \mathbin{\mathrm{xor}} [p\in E]$. Since the scan regenerates only
members of $D$, this equals $v(p)$ for **every occurrence**. Inverse
paths transpose the keys once when constructing the exception set. Thus
ordered bag equality follows, even with duplicate projections, repeated
centers with identical neighbor lists, and positive self-reachability.
An absent key on any other stream would have no such interpretation.

There are at most $\lfloor|D|/2\rfloor$ exceptions. Building them
coexists with the solver. Replay uses the charged exception table,
one group buffer and the separately charged output. A private diagnostic
trace can extend conservative reservations. A rejected group, unresolved
verdict, overflow or failed reservation abandons speculative output.
Cancellation and storage errors propagate. The final row-count check
detects a truncated pass. Equal sizes alone would not prove equal inputs.

The additional scan reads the predicate again and can perform
$\sum_c k_c^2$ membership checks. A solver with few edge visits can
still spend most of its time in replay. The empty-positive case skips
these membership checks. A single large fan, a cold index or a large
answer can eliminate the benefit.

## Embedded pressure sweep

All 102 [records](../bench/results/crj-fan-prefix/rescan1.json) are
fresh-process Rust ID attempts on `c2rpqs/143` only. The expanded panel
allows one million rows and 512 MiB of serialized answers. The standard
WDBench campaign keeps its own answer limits. Results below are memory
and semantic checks on a shared development host. They establish no
latency improvement. The 1,253,567,798-triple snapshot, query identity and
independent HDT results are the same as in the prefix experiment.

| Solver | Fan policy | Lowest successful tested MiB | CRJ peak bytes at 1,024 MiB |
| --- | --- | ---: | ---: |
| meeting | `1` | 96 | 32,243,712 |
| meeting | online | 96 | 49,020,928 |
| meeting | prefix | 96 | 65,798,144 |
| sink4 | off | 1,024 | 765,538,720 |
| sink4 | prefix | 96 | 67,221,096 |
| meeting | rescan | 48 | 49,020,928 |
| meeting | rescan-all | 36 | 32,243,712 |
| sink4 | rescan | 36 | 35,651,584 |
| sink4 | rescan-all | 36 | 33,666,664 |
| solo4 | rescan | 36 | 35,651,584 |
| bid4-4 | rescan | 40 | 41,006,888 |
| cycle-priced4 | rescan | 40 | 41,007,048 |

The shared budgets were 48, 64, 96, 128 and 1,024 MiB. The seven
second-pass arms also ran at 24, 28, 32, 36, 40 and 44 MiB. The table
gives tested points only. At 48 and 64 MiB every second-pass arm returned
the independent answer while all five controls reached the memory limit.
The isolated peak for meeting with prefix sharing is identical for online
and rescan. Changing what remains live **during output** matters.
Sharing itself costs memory. With meeting, retaining the prefix directory
in the first phase moved the lowest passing test from 36 to 48 MiB.

Across all attempts 64 completed, 32 reported partial dispatches before
refusal, and six refused without a dispatch receipt. All 64 successful
runs matched 709,993 typed rows and the same ordered response digest.
The solver-specific event, edge, item and round counters match the
independent predictions. The first pass contains 6,468,378 centers and
15,207,731 logical ordered occurrences, with 413,014 distinct pairs.
Only 8,707 have a positive verdict. All second-pass tables retain 327,680
bytes and zero tape bytes. Sharing kept 445,515 prefix nodes in phase
one and saved 12,391,906 attempted registrations. Those savings do not
apply to the second scan.

## Reproduction

The measured worker is pinned at
[6ac5a5d0](https://github.com/odysa/triplelight/commit/6ac5a5d0d63def7e661173ceea36631e683c4466).
Use `cargo +1.100.0 build --release --locked --bin wdbench-ids` in its
`bench/vldb/wdbench` directory. Use this revision of the ledger and the
source and store paths from the prefix experiment. Keep private graph
identifiers and traces outside the repository.

```sh
python3 -B -m unittest discover -s bench/vldb/crj -p 'test_fan_prefix*.py'
python3 -B -m bench.vldb.crj.fan_prefix_ledger rescan1
umask 077
python3 -B -m bench.vldb.crj.fan_prefix_ledger rescan1 \
  --project "$BINARY" "$PRIVATE/rescan1" --capture "$SOURCE" "$STORE" \
  > "$PRIVATE/rescan1.json"
```

Omit `--capture` to project an existing set of private records. Binary
and private input hashes vary across builds and executions. Compare
answers, memory outcomes and physical work independently. The ledger
rejects partial answers and any missing scheduled budget.

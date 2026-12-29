# Ordered projection with lists or masks

## Scope and controls

This is a separate follow-up to [the public ordered projection study](../ordered-groups-02/README.md)
from PR #781. It reuses the graph, selectors, reference answers and ordered
body commitments. It introduces a new direct-output implementation,
replaces the earlier ordinary sort arm with that control, and uses a new
schedule. Every contrast here uses the same release within each API.

The [workload generator](../ordered-groups-01/source/README.md) describes
24 public package lockfiles. The 258,028 triples encode 20 adjacent
release transitions, each with drop and add actions. For each action,
an event binds a supplier y and the query asks which local packages x
can reach y by a positive-length path. The result orders all matching
tuples by action, event, x and y. A supplier can occur in many events.
The 40 selected actions use four spellings apiece. For a predicate P and
its stored transpose Q, the spellings are t for `?x P+ ?y`, i for
`?y ^P+ ?x`, r for `?x ^Q+ ?y` and s for `?y Q+ ?x`.
The strict-source sensitivity excludes Rust transitions 04 and 05
because of ambiguity in the underlying package sources. The primary
calculation always includes those transitions.

All workers set `TL_BRIDGE=bits-few`, `TL_ORDERED_PROJECT=1`,
`TL_EXPORT_PIPE=1`, `RAYON_NUM_THREADS=1`, `BENCH_CACHE_MIB=128`
and `LANG=C`. The HTTP server used a disk snapshot with a 128 MiB
configured cache. Other experimental runtime switches were unset.

| Arm | TL_GROUP_PROJECT | Ordering and output |
|---|---|---|
| W | Unset | Expand matching rows, pack sort keys, then sort |
| F | 1 | Encode groups once, assemble packed product keys, then sort |
| M | mask | Sort factors and emit matches from a lexical mask |
| L | list | Sort factors and emit matches from sorted lists of inner positions |

The new [patch](list.patch) changes no default. M and L retain the
same physical incidence words, active group encoding, eligibility
checks and final emitter. They both require at most 128 active inner
occurrences. In L, the implementation walks the sorted inner occurrences
for each outer group. It appends an ordinal exactly when the original
incidence word contains the selected bit. Increasing ordinals enumerate
the positions in the order used by M. Two equal projected values can
have distinct ordinals. A tied outer prefix must agree on both the
complete outer key and the selected positions. If a check declines,
the experimental operation can fall back. Traced decline disqualifies
this fixed-panel trial.

Let G be the outer ordinal span and B the number of active inner
occurrences. L can perform up to G × B membership tests. It reserves
four bytes per offset for G + 1 offsets and at most min(N, G × B) bytes
for the positions, where N is the output row count. M requests 16G
bytes for its lexical masks. These are payload bounds. They exclude
allocator overhead, shared producer storage, scratch and the output
vector. Whole-process peak RSS cannot isolate either allocation.

The optional model check in [adjacency.py](adjacency.py) enumerates
265 binary three-by-three incidence relations with no empty row or
column. Both orientations and all inner sequences of length three or
four covering the three groups give 22,260 cases. It compares list
construction with explicit expansion, checks insufficient capacity
and compares 66,780 pairs of rows. Six sparse-ordinal cases exercise the
127, 128 and 129 boundaries. This checks the model on supplied incidence.
It provides no general proof of the Rust implementation.

## Source provenance

Use public checkout `76f65594c748b46f2fdf55487949f77fc8361a87`.
The measured base was `7b538c542b58ecae5a6b8ae88df9b0b2d93d40b2`.
Local Git verification found the same tree
`02340679b3ada4d109ed55afbccf7c9e74d211b8` at that base and the public
squash merge. The experiment applied the five-file list patch to that
tree. Both [original](originals.sha256) and [patched](patched.sha256)
digest tables also cover the unchanged Rust timing harnesses
`bench/vldb/passes.rs` and `examples/embedded_bench.rs`.

Run these commands from this evidence directory, with `tree` set
to a separate pristine checkout of that public revision. The second
command checks source bytes in memory. The subshell modifies only
that checkout. Keep generated outputs outside the source inputs.

~~~sh
packet=$(pwd)
python3 -IBS -Werror replay.py --code "$tree"
(
  cd "$tree"
  shasum -a 256 -c "$packet/originals.sha256"
  patch -p1 -F 0 < "$packet/list.patch"
  shasum -a 256 -c "$packet/patched.sha256"
)
python3 -IBS -Werror replay.py --code "$tree"
~~~

The release used Rust 1.100.0 and cached dependencies. Set `target` to a
fresh absolute output directory outside the checkout. To build the same
programs, run

~~~sh
(
  cd "$tree"
  export CARGO_TARGET_DIR="$target" CARGO_NET_OFFLINE=true
  export CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0 CARGO_INCREMENTAL=0
  export RUST_TEST_THREADS=2 CARGO_BUILD_JOBS=3 RAYON_NUM_THREADS=1
  export RUSTUP_TOOLCHAIN=1.100.0
  cargo +1.100.0 build --release --locked --features server \
    --bin triplelight --example embedded_bench
)
~~~

The [code check](provenance.py) reconstructs the recorded source fingerprint
from 612 files. It includes the Cargo files, toolchain file, passes harness,
and files under src, examples, crates and vendor. For the public checkout,
the patch is first applied in memory. For a patched tree it is reversed and
reapplied. The fingerprint is SHA-256 over a compact sorted JSON map of
relative file names to SHA-256 hex digests, with no trailing newline.

| Recorded artifact | SHA-256 |
|---|---|
| Release inputs before compilation and at enrollment | `03eb4e6f3668ba003ee6678772b29010b46eb21496ecf7aa191f1310a6baba33` |
| Embedded benchmark executable | `34c43c1517f7a04114c1d86657d422a8a0b49a49f255a2e0220caaa9ecb541b9` |
| Server executable | `28b83e713d769e97f55f5eb44ade8eeeaadac618a0e96bb10304e865df55b42d` |
| Private experiment plan | `9f0fd1c2057a4b0b1bf730de2d50b9c01f49f23b7d9223fea4d34e6f2f9d63ea` |
| Jena ARQ 5.4.0 ordered status table | `34c4c66235145391a1dcd4c95181c93b7b451e8fd936718df8e72a7d7ca4dd1b` |

Private build checks recorded 761 executor tests passing, 15 ignored,
no test failures, and successful Clippy and structural checks. Workspace
format checking returned nonzero. The normalized base and patched
formatting differences were byte-identical. The evidence replay does
not run those build checks.

## Collection and assignment

One serial caller used one arm64 macOS host and Python 3.12.12.
Each worker had a fresh process and a separate copy of the immutable
[disk store](../ordered-groups-01/source/observed-store.sha256). It ran
160 requests, then the same 160 in the same order. OS pages were not
evicted. The first pass can benefit from earlier queries, related
spellings and filesystem caching.

The private controller checked host and boot identity, source archive,
binaries, immutable inputs, plan, collector and independent judge across
enrollment, diagnostic and timed phases. The controller required a fresh
independent replay of the complete diagnostic before dispatching timed
workers. A missing or incorrect response,
fallback in the diagnostic, marker leakage into timed execution, worker
overlap, input drift or timeout would invalidate scoring. There were
no such outcomes in the [recorded assignments](coverage.tsv).

The diagnostic uses action order and spelling order t, i, r, s. It runs
W, F, M, L in turn with IDs then HTTP for each. Every activation must
show the Bits Few producer. W and F also require the packed ordered
marker. F adds grouped packing. M and L require their distinct direct
group markers. Counters must agree across APIs, passes and forms after
accounting for path orientation. W and F showed zero scatter count
differences. The [diagnostics](diagnostics.tsv) agree with the earlier
public geometry. Each pass has 4,808,212 candidate mappings, 1,769,228
endpoint pairs, 530,508 matching pairs, 713,440 diagnostic edge visits,
2,349,092 answer rows and 462,782,164 response bytes. Each grouped arm
encodes 80,776 entries. Direct arms have 8,344 inner occurrences.

| Timed blocks | First interface | Rust IDs | HTTP |
|---|---|---|---|
| 0, 1 | IDs | WFLM, MLFW | MLFW, WFLM |
| 2, 3 | HTTP | FMWL, LWMF | LWMF, FMWL |
| 4, 5 | HTTP | MLFW, WFLM | WFLM, MLFW |
| 6, 7 | IDs | LWMF, FMWL | FMWL, LWMF |

Adjacent blocks use the same request list and reverse both arm orders.
For block b, set j to the integer quotient of b divided by two. Sort
action labels by SHA-256 of the ASCII string `query190|` followed by
the label. For the action at zero-based index i, use spelling row
(i + j) mod 4 from tisr, irts, rsit, stri. Rotate the resulting list
left by 40j entries. Every request occurs twice per quarter and spelling
slot. Every arm occupies each position twice per interface. Each directed
adjacency appears twice inside those four-arm sequences, once under
each leading interface. Cross-interface transitions are separate.

A reversal cancels a common linear trend on log times within its pair.
L and M occupy disjoint positions within each pair. Changing position
effects, carryover or drift can still affect the comparison. The same
actions, forms and rosters recur. These observations do not provide
independent replications of the workload distribution.

## Clocks and compact receipts

- Embedded Rust measures query execution through full ID traversal.
  JSON serialization, framing, validation and destruction are outside the
  request clock. Native destruction has a separate measurement.
- HTTP measures a new loopback connection and a pre-encoded form POST
  through the last byte of the response. Encoding happens before timing.
  Validation and connection close follow the last byte. Each
  response required HTTP 200 and SPARQL Results JSON.
- Worker wall time includes snapshot copying, process launch, statistics,
  both passes, export, checking and cleanup. Peak RSS is the engine
  process maximum in bytes returned by wait4 across both passes. It
  includes activity outside request timing.
- The request alarm was 150 seconds, HTTP socket timeout 120 seconds,
  server readiness limit 60 seconds and worker limit 1,800 seconds.

[workers.tsv](workers.tsv) lists eight diagnostic and 64 timed workers.
Each run number identifies a worker. Timed launch offsets are relative to
the first timed dispatch. Native exit 0 and planned HTTP shutdown by
SIGTERM, recorded as −15, are expected. A dash means absent. Diagnostic
clocks are deliberately excluded.

[responses.tsv.gz](responses.tsv.gz) is a gzip-compressed ASCII table with
one row per assignment. The first 2,560 rows carry diagnostic counters.
The next 20,480 rows contain every request clock and no trace fields.
The timed calls committed 300,683,776 output rows and 59,236,116,992
serialized bytes. The embedded clock excludes serialization.
Pass and index are zero-based. For timed records, `ns` is request duration,
`drop_ns` is native cleanup or zero for HTTP, and `offset_ns` is the start
relative to that worker's request clock origin. These offsets do not
align clocks between processes. Using `--output` expands both digests
and joins each request to its arm, pass, API and block.

The trace columns use space-separated fields. The bridge vector records
inverse flag, batch count, candidate slots, source and target counts,
endpoint product, reversal flag, matching cells, rows, edge visits, setup
count and traversal blocks. Packed sort records rows, runs, key count,
distinct count, varying fields and scatter passes. Group projection
records method, rows, matches and encoded entries. Direct projections
also include inner occurrences and runs. Runs equal rows on this panel.

The compact `typed_id` and `wire_id` are independent zero-based lookups in
[answers.tsv](answers.tsv). That table matches the [published reference](../ordered-groups-02/answers.tsv)
byte for byte. It records ordered all-IRI term hashes, lengths and body
hashes. Each call must carry both correct codes for its assigned action.
The first occurrence of an action in a diagnostic worker used a literal
check. In a timed worker the first used a pinned reference. Remaining
occurrences reused the qualified answer commitment. Validation was
outside the request clock.

The portable grader checks the complete assignment, routes, counters,
nonoverlapping clocks, ordered term commitments and response digests.
The optional graph check reuses the published proof code to reconstruct
positive-length reachability and exact serialized reference bytes from
the supplied graph. The release omits original response bodies, executables,
machine logs and private enrollment records. A public replay cannot
reinspect a missing raw body, attest compiler provenance, prove host
exclusivity or observe activation on individual untraced calls. Traced
work counts come from the separate diagnostic.

## Estimands and decision

For each interface and pass, pair arms within a block. Compare total
nanoseconds for 160 requests. Apply the same rule to each project and
the 36-action strict-source subset. For block p50, p95 and p99, use
nearest ranks 80, 152 and 159 of 160 independently in each arm. The two
arms can have different requests at a given rank. The absolute latency
table instead reports ranks over all 1,280 calls in each arm and pass.
Serial throughput divides request count by summed request time. Worker
throughput uses both passes and elapsed worker time.

Use the geometric mean of eight candidate/control ratios. L/M must pass
all four API and pass combinations. Each total must be strictly below
0.90, each project strictly below 1.05, and p99 and peak RSS at most 1.05.
The code compares products of exact fractions against powers of the
limits. Six-place displays do not decide outcomes. The five secondary
contrasts use the same thresholds for description only.

[Blocks](blocks.tsv) retain both times and per-block ratios.
[Rosters](rosters.tsv) give each reversal pair's geometric mean and the
screen excluding that entire pair. The reciprocal 20/21 to 21/20 band
is descriptive. It neither decides a screen nor establishes equivalence.

For each request, the ordinary median averages the middle two of eight
ratios. The matched estimate uses the four opposite-order products.
If their middle two are A and B, the median on a log scale corresponds
to the fourth root of AB. A loss therefore requires AB above 1, and
a loss over 50% requires AB above 81/16. The loss table includes
requests losing under either center. Action losses sum the four
spellings across all eight blocks. Positive `excess_ns` means the
candidate took longer. The optional output retains every request and
action, including ties and wins.

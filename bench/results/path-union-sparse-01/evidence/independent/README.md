# How much of the active DFS stack needs an inverse?

This packet checks the six-arm sparse membership study. It contains
predictions, reference answers and offline verification code. No native
outcome follows from a prediction. A **private decline** means that the
specialized operator returned control to the executor. Only a complete
typed response can establish a successful fallback. An API memory refusal
earns no answer credit.

## A tight bound for unresolved vertices

Let `n` be the number of candidate ranks, `D` the peak number of DFS frames,
`M` the number of vertices with nonempty return walks on the entire selected
graph, and `A` the peak size of the unresolved stack. Count `M` before any
outer join, projection or slice.

**A ≤ min(n, D + max(0, M − 1)).** A returned vertex still on the unresolved
stack has a lowlink to an older unresolved vertex. If the older one has
also returned, follow its witness to a still older one. A witness cannot
have been finalized independently because closing its suffix would also
have removed the later vertex. Discovery times strictly decrease, so this
chain reaches a live DFS frame. That older frame is an ancestor. Its tree
path to the returned vertex, followed by the witness chain, is a nonempty
return. Every unresolved vertex outside the DFS path therefore contributes
to `M`. Whenever any exist, at least one vertex on the path also contributes.
This proves the bound at each instant.

For tightness, connect a root to 63 leaves and each leaf back to the root.
Visit a final acyclic leaf after those 63 return. The peak has 65 unresolved
vertices but just two frames, with 64 cyclic vertices. A plain chain has
no cycle and attains `A = D`. These examples explain why an inverse of only
the *current path* is insufficient. A stack of 16,384 slots would suffice
for `M = 235` and depth at most 16,150 if all other reservations fit.
This is a conditional capacity result, with no measured depth assumed.

The inverse has one 16-bit head per 64 ranks. Lookup checks the full rank
after masking its self-loop flag. Each rank opens once, so at most 64
occupants can be examined. Returning a DFS frame does not free the entry.
Closing a component pops its suffix newest first, restoring each old head.
The [packed model](model.py) checks those operations against an
[absolute-timestamp traversal](sparse.py) and direct finite walks. Tests
cover all 531 directed graphs through three vertices at three bucket widths,
exact and one-short capacities and five larger cases. The independent
traversal predicts peak comparisons from discovery order and current bucket
membership without following linked slots.

## The 1 MiB conditions

Let `F` be the number of bytes in one 64-way fresh bitmap. Repeatedly take
the ceiling of the previous count divided by 64 until reaching one word.
Multiply the sum by eight. An empty domain costs zero. For K, two bitmaps
and the heads cost `B = 2F + 2 ceil(n/64)`. A live slot reserves four bytes
for its rank, two for its link and eight for a frame. The all-ones 16-bit
sentinel leaves at most 65,535 slots. With retained ID bytes `I`, simultaneous
outside charges `E` and budget `L`, the largest admissible capacity is

```text
max(0, min(n, 65535, floor((L - I - E - B) / 14)))
```

For nonempty domains with no affordable slot, the initial one-slot charge
must fail. A search that has already opened vertices can exhaust its slots
later. The trace supplies capacity through `stack_bytes / 14`. It does not
supply `E`. If capacity is below both ceilings, the verifier infers a
14-integer interval for `E` intersected with nonnegative charges. At a ceiling
it can only bound it above. It checks the maximum charged component over
ID creation, search and output, counting only one retained bitmap during
output. Caller memory, probes, allocator behavior, RSS and API-level work
are separate.

### Five diagnostic challenges

[Exact symbolic predictions](bounds.json) assume the stated LP64 layouts.
All challenge candidate IDs are consecutive, so the span column needs
only directory slots of 40 bytes. The two cap masks have the same domain
and answer. One link changes the last push. The two wide masks have the
same domain and answer but different chain lengths. The star keeps every
returned leaf unresolved until the root closes.

| Case | Ranks | Needed A | D | Max K slots before E | Largest E for K search | T and V search floor |
|---|---:|---:|---:|---:|---:|---:|
| cap65535 | 65,536 | 65,535 | 65,535 | 65,535 | 91,902 B | 1,339,512 B |
| cap65536 | 65,536 | 65,536 | 65,536 | 65,535 | impossible | 1,339,528 B |
| wide64 | 179,616 | 64 | 64 | 65,386 | 914,514 B | 824,224 B |
| wide40960 | 179,616 | 40,960 | 40,960 | 65,386 | 341,970 B | 1,478,560 B |
| star64 | 64 | 64 | 2 | 64 | 1,047,622 B | 584 B |

Direct membership needs at least `I + 4n + F + 4A + 12D` bytes on these
fixtures. Capacity growth can demand more. This lower bound proves the
direct search cannot complete under 1 MiB on both cap cases or wide40960.
A successful fallback remains possible. For K the four chain cases have
only forward edges and one self-loop, so no other inverse walk is needed.
At capacity `c` a chain too long to open must report both peaks `c`,
`stack_full=1`, no staged output and no bucket walk. A completed star must
report 64 bucket comparisons at peak, 64 active slots and depth two.
For `b = 64`, the K star root issues `b` adjacency seeks. Its first edge
needs two arm probes and the other `b − 2` edges stop on the first arm.
Each leaf needs two probes to reach the root and all but the last require
two more for a terminal miss. The total is `5b − 6 = 314` seeks.

The [challenge checker](challenges.py) regenerates the complete sorted
serialization stripe by stripe. It derives the unique possible return from
monotonicity on each chain and the 64 star returns from the two-edge
witnesses. Each graph joins the same public case contract. The full digest
is fixed at registration. The small tests use a separate 62-triple analog
and symbolic full-size counters without creating the large graph.

## Answer and outcome checks

The ordinary ten-profile matrix assigns 8,760 requests across 408 workers.
A separate challenge registration assigns 60 diagnostic calls across
12 workers on one 184,852-triple graph. Both HTTP and embedded Rust IDs run
S stock, U patched with selector unset, I direct membership with raw IDs,
T direct membership with compressed IDs, V surveyed routing and K the sparse
inverse. Only diagnostic workers enable trace markers. Twelve rotated and
mirrored blocks cover the small and expanded profiles. Pressure and
challenge checks are diagnostic only.

[The answer oracle](truth.py) computes positive returns on the induced
candidate graph with iterative Kosaraju, including singleton loops. The
sequence control uses a two-state product. No long-chain transitive pairs
are materialized. For ordinary boundaries the checker validates each arc
of the path witnesses and an independent longest-path bound after excluding
the isolated loop. Two-arm cases also carry [logical probe predictions](predict.py).
The sparse trace checks distinguish candidate counts, live stack peaks,
bucket walks and the allocated capacity.

Archived strict Jena 5.4.0 packets apply only to exact graph, case-bundle
and query matches for small, expanded and the identical control32 and
pressure32 inputs. The 90 profile-case references represent 72 distinct
historical executions. The larger graphs and new challenges have no Jena
coverage. Returned IRIs and blank terms are distinguished, including
repeated anonymous bindings. The two unordered slices permit any two
distinct full answers, while the stronger native regression contract
requires a particular arm and source order. Slice legality and native
sequence equality are checked separately.

In [capture replay](captures.py), `admission` permits a verified memory
refusal on designated pressure cases. `all_correct` requires every assigned
answer to match. A 503 must carry the memory error body to count as a memory
refusal. IDs need the helper's corresponding status with no row count.
`diagnostic_outcomes` separates accepted matches, declines with a matched
fallback, refusals and errors. `stack_full` counts the fates of actual
stack-exhaustion markers. Missing or unsealed workers stay blocked or
unverified. `effects` includes matched, accepted diagnostics only, with
signed differences in logical probes. They establish no latency benefit.

## Offline commands

Run from this directory with standard-library Python 3.12 or 3.14.
The short checks require no private inputs and open no endpoint.

```sh
python3.12 -IBS -Werror tests.py
python3.12 -IBS -Werror model.py
python3.12 -IBS -Werror check.py --bounds
```

For the full inputs, pass the trusted index digest saved at registration.
Run once per registration, adding `--adversary` for the five challenges.
The optional `--bound-kit` verifies the bound producer files directly.
The index, worker files, exports and generated reports belong in the
custodian's private workspace.

```sh
python3.12 -IBS -Werror check.py --registration "$WORK" \
  --index "$WORK/registration.json" --index-sha256 "$PIN" \
  --bound-kit "$KIT" > "$PREFLIGHT"
python3.12 -IBS -Werror captures.py --registration "$WORK" --trial "$WORK" \
  --index "$WORK/registration.json" --index-sha256 "$PIN" \
  --bound-kit "$KIT" --export "$NEW_ARCHIVE" > "$REPORT"
```

The exporter requires a fresh directory. Retain the SHA-256 of its
`SHA256SUMS` separately. A later replay substitutes `--archive "$ARCHIVE"
--archive-sha256 "$ARCHIVE_PIN"` for `--trial` and omits `--export`.
Without a registration directory, archive replay regenerates synthetic
inputs and still needs the index and trusted digest. It does not independently
recheck launches or recover missing raw evidence. Keep original failed runs.

[Origins](origins.json) records predecessor hashes for the synthetic suite,
strict reference packets, path witnesses and adapted validators. The sparse
linked model extends the earlier three-vertex model. The
[producer template](producer-template.sha256) binds all harness inputs
before the operator supplies the two final source manifests. The registered
kit must replace exactly those two placeholders. A verified registration
checks commitments, without establishing that a binary was built from a
particular checkout.

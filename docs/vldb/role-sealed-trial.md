# Store the certificate separately from its traversal

This registration fixes the worker before the 46-image run. The independent
[forecast](https://github.com/odysa/triplelight/tree/0db74a311fb4f8d6bd371abe8887483ef15a5983)
and two completion products preceded the Rust tests. The tests now include
both products. Treat those as regression checks of a prediction.

```mermaid
flowchart LR
  subgraph Control
    A[Directed map] --> B[Key and inline cursor]
    B --> C[Traversal retained until final use]
  end
  subgraph Sealed
    D[Directed map] --> E[Key and terminal bits]
    E --> F[Optional traversal]
    F --> G[Last charged list end and empty queue]
    G --> H[Release discovery and body]
    E --> I[Exact future verdicts]
  end
```

The sealed arm applies through 128 distinct owners per axis. Above that
width retain the existing hash fallback. Preserve both steps of each
paid round, literal cuts, discovery, positive meetings, suffix credits
and identity obligations. Use positions and retirement, without support
trimming, prepayment, early half steps or deferred opening. After the
final end pay one record per key plus one per positive rank. On failure
keep only the refusal and measurements. Never credit a partial mass.

## Comparisons

* Pair Sealed with the [borrowed control](role-borrowed-trial.md)
  for both path forms and all 24 slots per image. Run Forward, Reverse,
  Paired and Meeting, each with Marks, Stream, Cells, Coalesced, Group
  and Raw. Preserve every refusal, unmatched slot and changed probe
  count. Compare weighted answers, steps, work and register counters.
  Hash order can vary the number of Meeting probes.
* Rebuild the two registered completion products on role and joint
  images and run Raw Meeting. For each control and candidate compare its
  exact predicted cap, that cap less one, and 2,048 records. Publish
  all 24 verdicts. Failure at the insufficient grant is required.
* Also compare both arms on the 12 hub widths in both layouts and on
  both one-way schedules. Keep these 96 requests separate.

The `terminal` ledger prices occupied key and cursor pairs plus live
boxes. The combined peaks add only discovery tables and selected factor
buffers. Sample actual usable capacity after each pivot and retirement.
Each pivot inserts at most one root per side, so the final capacities
can be applied to openings in order without consulting a borrowed map.
Charge both old and new pair arrays in a separate growth model. Report
differences from the idealized forecast, including any tombstone effects.
None of these models prices allocator metadata, auxiliary child buffers
or elapsed time.

## Worker and inputs

Use Rust 1.100.0 on aarch64 Darwin in locked release mode with feature
`fiber`. The source tag below is a revision. The remaining entries are
SHA-256 digests of the archived evidence or driver.

```text
d90c8c1396d560fdddc05a2c38f34688811ae254  worker revision
f6d0eacfdaab2d302693339129e1805c7cd783a18b03390be0acd08cef5bf114  source
2c6b37b061b692cf953481c7806515a000538ed7bcb241a0d90a6c03702a28f7  launch
528356431db50555d9c6d42266de8e035c842d4cc7f52979b7580d170a6f1404  roles.py
6577595c546cbdf92565be1b6d1c66997bd2c3eb83a2253f0a657955a6d94bc6  resources.py
61778908a4c80bdd4c79f5e5f8848031905035d739379b2b43cd00c23bb5970d  schedule
0af18840ab9ffd49fb0a107cd1f0c3667e509b228590ab0b0c7acff02d0f4760  terminal.json
baf961818d45c02eb7c96466b60e25c0d1e8c108e888bdfdab1da3fe043636c3  terminal-cases.json
```

## Replay of the capacity and width supplements

The fixture generator is frozen at
[14727a91](https://github.com/odysa/triplelight/tree/14727a91c36164e9d159062fcaa2cd8efa79f42c).
Run these commands from the repository root with the generator present.
In an isolated copy of the trial branch, set `FORECAST` to a checkout
of that revision. Set `WORKER` to the absolute path of the pinned worker.
Use a new output directory. The drivers keep the requests, outputs and
unexpected refusals.

```sh
out=$(mktemp -d)
trial=bench/vldb/unified/trial
(cd "${FORECAST:-.}" && python3 -B -m docs.vldb.role_terminal_cases "$out/products") > "$out/terminal-case-prices.json"
python3 -B "$trial/terminal_check.py" "$WORKER" "$out/products" "$out/records"
python3 -B "$trial/implicit_check.py" "$WORKER" "$out/width" --sealed
```

Both orientations of the empty product completed at 34,564 records
inline and 1,925 with release. The positive product needed 34,303 and
1,921 respectively. Both controls and both candidates refused each
one-record shortfall without returning a mass. Only the released arm
completed at 2,048. All 24 outcomes agree with the predictions.
All 96 hub requests returned `2n²` at their declared width, including
the hash fallback at 129. These constructed products test the end of
a traversal. They do not establish how often a workload reaches it,
or that a separate allocation pays for itself in time or resident bytes.

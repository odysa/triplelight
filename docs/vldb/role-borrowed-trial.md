# Can a live row retain the only deadline?

This fixes the [source](https://github.com/odysa/triplelight/commit/c4facd55db5d9224d4b84c502e6739bdecdc8cbf)
and [independent forecast](https://github.com/odysa/triplelight/commit/eb9bebfbf4bab9e037943a1355f2698d6fb6a8a9)
before measuring the borrowed guard. Use the [previous protocol](role-implicit-trial.md)
on all 46 frozen inputs, both path semantics, four schedules, and six projections.
Keep each of the 2,208 requests, the 420 second deadline, every refusal and every
failed comparison. The only requested change is `--guard borrowed`.

```mermaid
flowchart LR
  subgraph Before
    A[Two masks and last ID] --> B[Recent rank test]
    C[Pending alias or head plus lookahead] --> D[Resume list]
  end
  subgraph After
    E[Two masks] --> F[Recent rank test]
    G[Saved row with last ID] --> F
    G --> H[Resume pending span and recover lookahead]
  end
```

The last issued ID survives the pause following a terminal alias, even
if the list has no remaining alias or owner. A missing lookahead reuses
this ID. A present one is strictly greater. No literal ID is reserved.
Clear recent bits before discarding the list. The public count entry
point excludes trimming and early half steps for this guard. Discard
a failed query in full.

Compare answer mass, pivots, events, probes, register charges, live
table bytes and simultaneous peaks against the preceding implicit
implementation and the independent price packet. The price ledger
counts selection, direct registers and discovery payloads. It excludes
the body of each row. Keep the Rust layout check separate to avoid
counting the same bytes twice. On aarch64 Darwin with Rust 1.100.0
the actual register shrank by eight bytes through rank count 128,
and the enclosing cursor by sixteen, including the change to the row.
The hash fallback retains its original representation. These are
type sizes. No allocator or elapsed-time conclusion follows.

## Width controls

Run `python3 -B bench/vldb/unified/trial/implicit_check.py WORKER FRESH_DIRECTORY --borrowed`
after registration. Use both orders, both images and all twelve widths
from the previous control. Pair Implicit and Borrowed on all non-clock,
non-layout fields. Preserve all 96 requests separately from the panel.

| Component | SHA-256 |
|---|---|
| Worker | `fa7e4480b0c53d6ea34923d3b2dfcae368579858e20930c018a2bdd75d3b6c57` |
| Role driver | `b17d3ebd418f57799bfd01179586b1f4a9da2e4412c8dd4faa698e5b33651bef` |
| Schedule | `db1afcb76425c1779fbebfc0e7002ea71d8e8d37aea65f3b2d7032fdbe3750a4` |
| Forecast | `ef824921cf682db27087a25ab0b0142cbce178aba0aef49f04d3d8a4d7a586e8` |

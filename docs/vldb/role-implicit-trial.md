# A lower bound stored on unseen owners

The [worker](https://github.com/odysa/triplelight/commit/973cb44a69d03efcf5f754e8e216c7eca057ed6d)
and [independent forecast](https://github.com/odysa/triplelight/commit/e41353b916dab43a899fc87ddb4b8d7f88e639e9)
precede measurement. Follow the [prior protocol](role-small-trial.md) on all
46 inputs with `--guard implicit`. Keep star and plus, every projection,
all four schedules and every refusal in the fixed denominator of 2,208
attempts. The per-request deadline is 420 seconds.

```mermaid
flowchart LR
  subgraph Before
    S[Previous, recent, last literal and a cursor] --> A[Ordered probe]
  end
  subgraph After
    F[Reached, flags and last literal] --> B[Complement of union]
    B --> P[Same ordered probe]
    P --> C[Stage next flags from old reached bits]
    C --> D{Payment fits}
    D -->|yes| E[Publish registers]
    D -->|no| R[Refuse with old registers]
  end
```

Compare against Finger and Small using the same active identity evidence,
folding, exact weighted answers, probe and event ledgers. Predictions
cover occupied and capacity peaks at simultaneous cuts. The larger
positive factor chooses the size before promotion. The expected direct
register holds 16 B through rank count 32, 24 B through 64 and 40 B
through 128. Above that the prior hash fallback and charges apply.
An alias advances the literal deadline without moving the search cut.
See the [invariant](https://github.com/odysa/triplelight/blob/76732f2454eab25a803370e05517cbf861e9bade/docs/vldb/role-finger-state.md).
The price excludes allocator metadata and enclosing cursor padding.
There is no runtime comparison.

## Fixed supplemental controls

Use `bench/vldb/unified/trial/implicit_check.py WORKER FRESH_DIRECTORY`
after registration. Test 7, 16, 17, 31, 32, 33, 63, 64, 65, 127, 128
and 129 owners in each factor. A single hub connects two disjoint
sets with a self loop at every terminal. Forward and reverse evaluation
must both credit every ordered pair exactly once at weight two. Pair
Small and Implicit across role and joint images, ignoring only clock
and layout-dependent prices. Keep the 96 answers separate from the
registered panel. Preserve all failed checks.

| Component | SHA-256 |
|---|---|
| Worker | `1fb6774a409e128df36cf36ba620167e45c45586e15ac9ea1a8849cf072c878a` |
| Role driver | `8f464b34e5d1e416a44bdd167f55439e801cd7b020fcad8c5579e2538558b865` |
| Schedule | `b0791c0713f96fd066319fa8ebcf0d0b39e7812192b7f4e26d9ff62dc5a801a4` |
| Forecast | `b763badef193554761f9d135ce83c2f81abd7ed1941be5edb68a968976e5532c` |

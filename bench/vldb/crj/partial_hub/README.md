# Partial negative reuse checks

This diagnostic requires an experimental `wdbench-ids` with `TL_CRJ=partial-forward`
and `partial-reverse`. Use one binary for all arms. Instrumented requests
carry no latency claim.

```mermaid
flowchart LR
  subgraph Existing
    V[Two bound variables] --> D[Directional BFS or paired]
    V --> R[Whole remaining frontier covered]
    C[Syntactic constant] --> M[Fixed endpoint route]
  end
  subgraph Diagnostic
    V --> S[One opposite goal throughout]
    S --> E[First exhausted negative root]
    E --> K[Skip a covered posting]
    K --> B[Continue every uncovered branch]
    B --> T[Compare independent typed bag]
  end
```

From the repository root use Python 3.10 or later. Set `TL` to the CLI
and `IDS` to the candidate embedded worker. Use new paths.

```sh
p=bench.vldb.crj.partial_hub
python3 -B -m unittest "$p.test_partial"
python3 -B -m "$p" generate "$OUT.nt"
"$TL" build-disk "$OUT.nt" "$OUT.store" --build-external --parallel-load=1 --build-memory-mb=256
python3 -B -m "$p" probe "$OUT.proof.json" --ids "$IDS" --store "$OUT.store" --nt "$OUT.nt" --trace
```

The 13 families run in both directions. Reverse uses swapped endpoints and
an inverse path. The oracle computes reachability from the target on the
transpose and restores each projected VALUES occurrence, including repeated
witnesses. The NT input repeats a triple, which contributes only one RDF edge.
The worker's opening count must match the distinct count. The file digest and
store manifest are recorded separately. The count alone cannot establish that
the store came from the supplied NT.

For `gates`, n roots each see the same hub with h terminal children and
a private three-edge arm. Plain directional BFS costs n(2h+9) events,
partial BFS costs 2h+1+8n. The first exhausted negative seeds the certificate.
Every remaining root still has private work when it skips the hub.
`entire` also allows the earlier residual policy to close a whole frontier.
`pending` requires a positive after a skip, even with several paths to
the same target. Other controls include nearly shared lists, duplicate rows,
positive gates, cycles, a nonempty self-return, zero length, divergent goals,
a negative between positives and constant syntax. No fixed-endpoint selection,
whole-frontier seal or fallback contributes a partial activation. A case can
match its reference without an activation.

The optional trace checks the v3 schedule, paid neighbor and list-end
charges, FIFO discoveries, repeated posting consistency, prior certificate
ownership, pending flags, direct arrivals and termination. It checks a
trusted transcript, without opening physical postings. Raw traces and plan
text stay temporary. A hash is retained. No ordinary prefix optimality ratio
applies when the certificate changes admissible evidence.

For a two-column star diagonal, the checker requires an independent
`goal_active` value. The synthetic oracle derives it from subject and object
positions in the fixture. A predicate-only IRI and an absent term both fail
the identity test. A known link alone cannot establish the sign. The current
`reflexive` fixture has an active goal in both directions. Other datasets need
their own active-domain evidence.

## Separate refusal and real controls

```sh
python3 -B -m "$p" generate "$BIG.nt" --n 128 --h 256
"$TL" build-disk "$BIG.nt" "$BIG.store" --build-external --parallel-load=1 --build-memory-mb=256
python3 -B -m "$p" probe "$BIG.json" --ids "$IDS" --store "$BIG.store" --nt "$BIG.nt" \
  --n 128 --h 256 --only gates pending --caps 64 1 --require-budget
python3 -B -m "$p" probe "$WDOUT" --ids "$IDS" --store "$WDSTORE" --wd "$WDBENCH" --caps 1024 96
```

Build the embedded worker with `--features runtime-probe` for the pressure
panel. The `--require-budget` switch enforces one valid reservation ledger
per request. Missing, inconsistent or saturated records fail the check.
The worker clears inherited policy settings including `TL_CRJ_FRAME`.
Reservations do not measure RSS.

The pressure panel can refuse, fall back, or complete. A `memory_limit`
has no typed answer. A `capacity_fallback` can return a correct bag while
leaving the requested operator's work incomplete. The `pressure` entries
record case, cap in MiB, arm and reason. Either outcome keeps `clean` false.
Each accepted directional arm still has to meet its own `gates` formula.
`gate_accounting` means an accepted arm contradicted that formula.
Check both accepted arms before comparing work. A missing marker, missing
required trace, invalid proof or unverified budget remains a separate issue.

The 13 real controls use the ten historical independent
HDT bags plus three pinned Jena controls from bound selection. These are
diagnostic, with no promise of homogeneous goals. The graph is the historical
mapped disk base. Only aggregate dispatch and request evidence are retained.
A real path with no matching candidate marker remains unconfirmed. The
historical limits here are one million rows and 512 MiB, distinct from W1.

Each cell starts a new worker. The output retains every status, including
capacity fallback, worker exit and timeout. Exit 1 preserves failures and
diagnostic issues. A clean report checks agreement and applicable synthetic
controls. Inspect `activations` and per-sample dispatches separately, including
the absence of accepted batches. No production switch is changed.

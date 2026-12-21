# Positive returns on the original worker

The [seed forecast](role-seed.md) covers 156 workload cases
and 48 stress cases per choice. None has a **first** positive
return to the seed's expansion class through another term.
The [simulator tests](test_role_seed.py) cover that condition.
This supplemental registration fixes the physical worker,
inputs, prices and both sides of every admission boundary
before invoking the physical reader on these inputs.

```mermaid
flowchart TB
    subgraph before["Earlier check"]
        W[Workloads and pressure cases] --> F[Independent prices]
        F --> T[Physical search]
    end
    subgraph after["Additional controls"]
        E[Four tiny graphs] --> P[Registered prices]
        E --> I[Separate and joint images]
        P --> H[At peak and one below]
        I --> H
        H --> R[Keep all attempts]
    end
```

Use worker `950a19fccfe770682009708ed74fa3f70d207843` from
the main seed trial. The [plan](../../bench/results/role-prefix-panels/seed-alias-plan.json)
fixes its SHA-256 and the graph hashes. The source is
[role_seed_alias.py](role_seed_alias.py). Reproduce the plan with

```sh
python3 -B -m docs.vldb.role_seed_alias | cmp - bench/results/role-prefix-panels/seed-alias-plan.json
```

## Predictions

Each graph has one predicate, labelled 0. Use positive-length
closure, two occurrences of $s$ with weights 2 and 3, and one
occurrence of $t$ with weight 7. Hence the answer is 35 if a
walk exists and zero otherwise. The forward and reverse searches
start once each and each delivers one event. There are no
prepaid suffixes. The entries below give the predicted logical
peaks for Minimum with delayed map insertion and again with
delayed record charging. The reader uses separate roles with
the Marks projection.

| Case | Edges | $s,t$ | First return through another term | Count | Seed | Late |
|---|---|---|---|---:|---:|---:|
| outgoing | $0\to1,1\to1$ | 0,1 | Forward | 35 | 13 | 12 |
| incoming | $1\to0,1\to1$ | 1,0 | Reverse | 35 | 13 | 12 |
| dead | $0\to1$ | 1,0 | Neither | 0 | 10 | 10 |
| loop | $0\to0$ | 0,0 | Neither | 35 | 14 | 14 |

In the first two cases one cursor reaches ID 1 even though
its seed's class has leader 0. In Raw or in the joint refinement,
neither seed class returns on these two graphs. For the dead
seeds the first and only event on either cursor is a list end.
An absent role still requires its empty record. Raw treats the
two vertices as ordinary keys and the late version saves two
records. The loop requires both positive returns.

## Decision rule

Build separate and joint images. Within each image cross six
projections and all fourteen strategies in the registered order.
Six G11 controls precede the eight G12 treatments. Use both the
predicted cap and one record less, in that order. Keep every
request and output, including any failed launch. The 1,344
assigned attempts comprise 672 predicted successes and 672
predicted refusals. For a successful query check the exact
weighted mass, record peak, occupied and usable table bytes,
events per direction, starts and stable traversal counters. For
a refusal require a query-budget error and no mass. Record all
exceptions. Treat these as semantic and accounting controls.
The cases cannot measure throughput or operator coverage.


## Physical results

The plan was visible on the pin branch at `97fa6f04` by
19:30:27 UTC on 21 December. The physical collection started
at 19:30:36 UTC. A private copy of the same binary produced
eight images and all 1,344 responses. The compressed
[receipts](../../bench/results/role-prefix-panels/seed-alias-results.json.gz)
include every request and the exact output text, diagnostic
clocks, exit code and standard error from each invocation.
The [verifier](role_alias_physical.py) checks the file digest,
assignment order, build properties, settings and outcomes.
It never invokes the production verdict checker.

| Case | Correct | At a cap one below | Refused before reverse start |
|---|---:|---:|---:|
| Outgoing | 168 | 168 refused | 0 |
| Incoming | 168 | 168 refused | 0 |
| Dead | 168 | 168 refused | 168 |
| Loop | 168 | 168 refused | 27 |

All successful results met their exact record and table-byte
predictions. For each build and projection, traversal counters
other than the record peak matched across all fourteen methods.
The two directional cases each include 70 successes with a
predicted return through a different term. That count is five
non-Raw projections of the separate partition times fourteen
methods. The worker exposes table updates and per-direction
event counts. It does not expose a per-event ID log.

The verifier initially expected both starts even on a failed
call. A query can reach its limit before starting the second
search. The final check still requires both starts on success.
On refusal it checks a feasible prefix of starts and events, a
peak at most the assigned limit, a query-budget error and no
partial result. No observation was replaced.

```sh
python3 -B -m docs.vldb.role_alias_physical
python3 -B -m unittest docs.vldb.test_role_alias_physical
python3 -B -m docs.vldb.role_alias_physical --collect "$G12" /tmp/fresh-alias.json.gz
```

The last command creates a new file with the registered worker
and verifies its contents. The archive bytes can differ because
they preserve per-invocation clocks.

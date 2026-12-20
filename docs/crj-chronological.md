# Which earlier reachability answers are worth consulting?

On the ten WDBench batches that entered this operator, several extra
proof rules saved graph visits. Simply advancing an additional search at
each opportunity *increased* work. A cheap check for impossible lookups
removed most verdict-table probes. The useful comparison depends on
which witnesses the competing algorithms are allowed to use.

Every policy below is opt-in. Set `TL_CRJ` for one fresh process. The
[protocol](../crates/triplelight-exec/src/path/crj/protocol.rs)
lists the names. With the variable absent, these searches are disabled.
The fixed input order, direction and nullability of the path, graph,
predicate and all answer multiplicities stay unchanged. Work on a new
batch starts with empty directories.

```mermaid
flowchart LR
  subgraph Before
    P[Pending pair] --> M[Principal cursor pair]
    M --> B[Meeting or passive relay]
    B --> V[Final answers]
  end
  subgraph After
    Q[Pending pair] --> S[Choose one proof policy]
    S --> H[Paced helper]
    S --> F[Unexpanded vertices]
    S --> C[Seed contacts]
    H --> D[Directional cursors and arrivals]
    F --> D
    C --> D
    A[Earlier final answers] --> F
    A --> C
    D --> R[Check proof or resume]
    R -->|Final| A
    R -->|Pending| S
  end
```

## Three different changes

1. A principal cursor's first discovery other than its own seed can
   serve as an intermediate root. Count exposures at the **helper**
   across pivots. Take one step every `d` eligible exposures. This
   prevents starvation by a stream of short demands. The
   [implementation](../crates/triplelight-exec/src/path/crj/search/assist.rs)
   shares the ordinary cursor and visited directory. A helper that
   reached the goal proves a positive. Failure to reach it proves
   nothing about the principal's other branches.
2. At a boundary inspect a bounded number of pending exits. One proved
   positive suffices. To exclude the goal every pending exit needs a
   negative proof. Truncating the scan cannot certify full coverage.
   The cited variants also consult earlier final verdicts. Skip the
   lookup if the necessary role has never opened. Every earlier
   committed demand in this policy has opened its two roles. This
   argument would be invalid for a table containing unresolved future
   demands.
3. [Seed windows](../crates/triplelight-exec/src/path/crj/search/spokes.rs)
   freeze the first one or four distinct non-self neighbors in each
   direction. They support a different proof language. A known path
   between a forward neighbor and a reverse neighbor connects the
   original endpoints. One-sided proofs use just one such edge. A
   negative needs a complete cut. In particular, a two-sided negative
   needs two complete lists, all cross-pairs proved false and the short
   paths already ruled out. Missing or in-progress proofs are unknown.
   A deeper BFS discovery cannot replace a member of the initial list.

The scheduler charges directories, arrivals, verdicts, helper phases and
cut metadata through the same query reservation. Constant-width windows
are on the stack. Per-root metadata serves one policy at a time. If
growth fails, the filter discards speculation before changing the input.
A cursor event is a delivered edge or an end-of-list token. Additional
CPU work, including scanning cached arrivals and hash probes, can change
even when this count stays fixed.

## Separating effects

The following are sums over the same ten inputs on a 1,253,567,798-triple
snapshot. The [worker and simulation ledgers](crj-posting-oracle.md#comparing-passive-paced-and-guarded-workers-on-the-frozen-ten)
identify source revisions. These are work comparisons using locally
executed embedded Rust workers. They cannot establish HTTP latency,
wall-clock speedup, effects on the whole corpus or external validity.

| Policy | Events | Delivered edges | Observation |
|---|---:|---:|---|
| `meeting` | 666,578 | 413,589 | Principal baseline |
| `relay-meeting` | 481,670 | 290,800 | Passive reuse |
| `assist-meeting` | 704,846 | 430,430 | 85,540 auxiliary steps |
| `assist-quarter` | 681,608 | 420,548 | 33,874 auxiliary steps |
| `frontier4` | 391,204 | 229,824 | Four pending exits |
| `guarded` | 345,052 | 199,281 | Also advance the helper |
| `guarded-cited` | 342,247 | 197,502 | Also consult earlier verdicts |
| `seed-cross4` | 665,586 | 413,015 | Only joint tests |
| `seed-axis4` | 572,218 | 345,034 | Only one-sided tests |
| `spokes4` | 571,764 | 344,761 | Both seed tests |

- [Pacing and guard checks](crj-posting-oracle.md#comparing-passive-paced-and-guarded-workers-on-the-frozen-ten)
  cover 160 runs. Unconditional assistance lost to ordinary meeting.
  Guarded assistance did better on aggregate despite its extra steps.
- [Opening filter](crj-posting-oracle.md#checking-the-unopened-root-filter-separately)
  covers another 30 runs. Across three citation policies verdict-table
  lookups fell from 1,337,945 to 98,417. Every predicted miss disappeared
  and all earlier hits and graph-event counts were preserved.
- [Seed witnesses](crj-posting-oracle.md#measured-chronological-schedules-and-exact-cuts)
  cover 30 runs with 20 exact fixed-order optima. The
  [independent ablation](crj-posting-oracle.md#isolating-joint-versus-one-sided-citations)
  adds 70 runs including repeated controls. Adding the joint test to
  width-four one-sided tests saved just 454 events, 450 on a single
  query. The theoretical separation on adversarial graphs therefore
  gives little reason to pay that overhead universally.

All these worker records matched independent HDT typed answer bags. The
cohort selection conditions on entering the original operator. Repeated
controls are repeated measurements of the same queries. The separate
[full-corpus evaluation](crj-corpus-meeting.md) retains every missing
answer and refusal for the original meeting policy.

## Choosing a valid denominator

[Fixed assistance](crj-posting-oracle.md#one-fixed-auxiliary-per-direction)
has a finite work bound against both the ordinary and first-contact
optima. Neither contains arbitrary multi-hop relay. The ordinary
directional optimum totals 409,593 events. `guarded-cited` uses fewer
events because it has additional witnesses. Calling that ratio a
competitive result against an optimum for its own model would be wrong.

For fixed-order seed contacts a prior pair's final sign is available
before the next demand. Each pair therefore induces an independent
monotone obligation on its two prefix lengths. A directed cut solves the
resulting [exact offline problem](crj-posting-oracle.md#exact-optimum-and-paired-guarantee).
The width-four result is 571,764 events against 352,586 optimal deliveries,
about 1.62 times the optimum. Permitting reordering changes which signs
are available, and requires a different comparator. The
[order-independent argument](crj-posting-oracle.md#blind-scheduling-across-demand-orders)
explains that distinction and the possible penalty on cycles.

The [long proof and reproduction notes](crj-posting-oracle.md) contain
the verification commands, exact finite cases, hardness qualifications
and negative controls. The executor remains experimental.

# Residual certificates and posting reuse on ten WDBench queries

Relay reduced delivery counts relative to ordinary meeting on nine
queries and tied on one. The choice between relay and shared posting
reuse depended on one query. Removing `c2rpqs/143` reversed the winner
on total deliveries. Pricing seeks explicitly explains why a smaller
delivery count need not imply cheaper traversal.

## What was measured

The [ledger](../bench/results/crj-posting-relay/ledger.json.gz) covers
eight embedded Rust policies on **one binary**, with all ten frozen
queries in each policy. Each of the 80 results agreed with its
[independent HDT typed bag](../bench/results/crj-reference/independent-v1.json).
Each arm returned 732,075 solution rows across the ten queries.
All 80 eligible batches completed without fallback or restart. Each
arm also had a 257-row fixed-endpoint batch on `c2rpqs/125` with no
traversal. The private log checker requires that batch and reconciles
the ordered dispatch stream with the attempt records.

`paired` advances both sides, and `meeting` can also finish at an
intersection. At a traversal boundary, `closure` can exclude a goal if
the only pending expansion lies in a previously closed set that omits
the goal. `relay` adds a lookup at an opened root. It can compose two
known nonempty paths, or use an exhausted continuation to exclude the
goal. The change affects both positive and negative decisions.
`seal-meeting` and `arena-seal-meeting` instead share posting purchases
with a negative certificate. The arena changes storage for adjacency
data. No combined relay and shared posting arm was in this capture.

```mermaid
flowchart LR
  subgraph Before
    F[Five worker builds] --> C[Checked posting crossover]
  end
  subgraph After
    C --> B[Check four repeated policies]
    H[Independent typed bags] --> B
    R[One worker with eight policies] --> B
    B --> A[Paired and meeting contrasts]
    B --> L[Omit each query in turn]
    B --> M[Charge limits and seek prices]
  end
```

The [verifier](../bench/vldb/crj/posting_relay.py) replays the
[previous comparison](crj-posting-crossover.md) and matches all projected
counters including charged peak bytes for paired, meeting, seal and
arena-seal on the original builds. The new input and scratch fields are
checked separately. All policies agree on the cardinalities of input
rows, distinct pairs and both endpoint sets. The four new residual
policies have independent answer checks and meter identities. These
checks do not independently reconstruct their traversal order or prove
every certificate.

## Work and CRJ accounting

| Policy | Events | Edges | Seeks | Sealed | Relayed | Max charged bytes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| paired | 668,034 | 414,635 | 668,034 | — | — | 764,115,768 |
| closure-paired | 610,014 | 376,069 | 610,014 | 15,834 | 0 | 762,936,120 |
| relay-paired | 481,972 | 290,975 | 481,972 | 31,192 | 558 | 760,970,040 |
| meeting | 666,578 | 413,589 | 666,578 | — | — | 764,115,768 |
| closure-meeting | 606,908 | 373,931 | 606,908 | 15,769 | 0 | 762,936,120 |
| relay-meeting | 481,670 | 290,800 | 481,670 | 31,180 | 187 | 760,970,040 |
| seal-meeting | 571,694 | 322,721 | 70,890 | 27,942 | — | 762,805,048 |
| arena-seal-meeting | 571,694 | 322,721 | 70,890 | 27,942 | — | 762,018,616 |

Events include exhaustion markers. Edges count deliveries of neighbors,
including repeated deliveries. Seeks count calls to the index. One seek
need not cause a disk read. In the six unshared arms each seek
corresponded to one event. For both sharing arms, 500,804 of 571,694
events came from reuse. In every active batch there were two seeks per
round and no count probes. The paired and meeting contrasts showed the
same pattern. Closure cut events for nine queries, and relay cut them
further on eight. The two relay ties with closure were `/234` and `/124`.
Attributing every saved event to one of the 187 positive relays would
ignore the changed negative decisions and the later cursor state.

## Exact price and budget sensitivity

For a fixed trace let \(C(p)=E+pS\), with \(E\) events and \(S\) seeks.
A seek has extra price \(p\ge0\) in delivery units. For each pair of
alternatives \(a,b\), \(a\) costs no more precisely when
\(p(S_a-S_b)\le E_b-E_a\). Intersection over rivals yields a closed
interval, possibly empty or unbounded. The
[report](../bench/results/crj-posting-relay/report.json) prices sums
and individual traces separately, preserving ties. A null interval
means no feasible price. A null upper endpoint means no finite upper
bound. The paired comparison lacks a sharing arm. Among its three
alternatives relay-paired is minimal on every query for every price.

Among the five meeting arms the two seal variants tie at every price.
Their sum ties relay at

\[
 p = \frac{571694-481670}{481670-70890}
   = \frac{22506}{102695}\simeq0.21915.
\]

Relay wins the sum below that price. Both seal variants win above it.
At \(p=1\), their cost is 642,584 against 963,340 for relay.
The per-query result is more concentrated.

* All five arms tie on `/234` at every price.
* On `/123`, relay beats seal below \(3/188\).
* On `/143`, relay beats seal below \(30317/133408\).
* On the remaining seven queries seal beats relay for every price.

At each breakpoint the corresponding policies tie. A single seal
policy is minimal on **every** query only from \(30317/133408\)
upward. Relay never achieves that property. Omitting `/143` leaves
12,073 events and 2,444 seeks for seal against 13,000 of each for
relay. Seal then wins the sum even at zero seek price. Omitting any
other single query places the aggregate crossover between 0.2191
and 0.2208. This is a sensitivity analysis of the ten fixed queries.
It carries no sampling or statistical independence assumption.

For a byte limit \(B\), a trace for query \(q\) passes the accounting
test when its recorded charge \(m_{q,a}\le B\). A fixed arm passes
for the cohort when \(\max_q m_{q,a}\le B\). Feasibility changes only
at observed charges, so evaluating those breakpoints suffices. The
report also tests each feasible fixed arm against rivals that fit an
individual query even when they exceed the cap elsewhere.

For \(760970040\le B<762018616\) only relay-meeting fits every query
among the meeting traces. It loses on some individual queries to
locally feasible alternatives for every seek price. At 762,018,616
bytes arena-seal becomes feasible throughout. Staged input alone
accounts for 729,971,088 bytes on `/143`. All charges are internal CRJ
measurements, including that input and traversal scratch. A smaller
configured budget could change allocation, scheduling or fallback.
These are retrospective constraints, with no guarantee of successful
execution under a different cap.

## Reproduction and limits

```sh
c=bench/vldb/crj
r=bench/results/crj-posting-relay
python3 -B "$c/posting_relay.py" report "$r/ledger.json.gz" --verify "$r/report.json"
python3 -B -m unittest discover -s "$c" -p 'test_posting_*.py'
python3 -B -m unittest bench.vldb.crj.postings.test_receipts
```

To recapture, build `wdbench-ids` in release mode from revision
`b09ac5f90380ad13d1e87045fc55317ba410835f` with the Cargo manifest
`bench/vldb/wdbench/Cargo.toml`. Place the executable under the name
`ids-relay1` in the worker directory. Use a new private directory and a
new ledger file with the original WDBench checkout and 1,253,567,798
triple store. The capture verifies the graph manifest and query hashes,
records the binary digest, and checks the prior work counters on repeat
policies. A fresh receipt allows different peak charges and records no
assertion about the build revision. The `pack` command takes the same
arguments for the original private logs and requires the pinned binary.

```sh
python3 -B "$c/posting_relay.py" capture --source "$source" --store "$store" \
    --workers "$workers" --private "$private" "$ledger"
python3 -B "$c/posting_relay.py" report "$ledger"
```

There were two Rayon threads, 1,024 MiB each of cache and query memory,
a 60 s deadline with 2 s grace and limits of 512 MiB and one million
result rows. These local probes have no same-boot or cache-state
controls. They omit timings, process RSS, scheduler overhead, network
costs and output materialization from the price model. They establish
neither a speedup nor an offline competitive ratio. They cover ten
queries and cannot estimate full-corpus performance.

The [same-boot ablation](crj-passive-relay.md) isolates closed-region
reuse, relay and posting storage in HTTP and embedded Rust.

# What should a dependency query cost when you reverse it?

A library changes. Which local packages depend on its suppliers, directly or indirectly? A developer can start from a package. A review tool can start from a supplier. They need the same answers. Making them test both directions before deploying a query would push part of the optimizer's job onto the user.

The study asks whether the database can absorb that choice **without making the easier formulation expensive**. We rebuilt 30 dependency graphs from public version history. The review questions are constructed from changes to those graphs. They describe potential reviews, with no claim about production traffic.

## One question, two paths

Both queries bind a request ID, a local package and a supplier first. Replace only the path inside the same graph.

```sparql
# Direct
?x <urn:tl:predicate:165>+ ?y .
# The alternative, with exactly the same solutions
?y ^<urn:tl:predicate:165>+ ?x .
```

Each matching ticket survives once even if there are several paths. If two changes ask about the same package and supplier, their two different tickets must both survive. The runner checks actual terms and multiplicities, including empty answers.

```mermaid
flowchart LR
  L[Two lockfile states] --> E[Changes to dependency edges]
  E --> T[Review tickets]
  T --> F[Package to supplier]
  T --> I[Supplier back to package]
  F --> Q{Execution strategy}
  I --> Q
  Q --> N[Complete closure per distinct pair]
  Q --> M[Retain both searches and stop on a proof]
  N --> V[Check ordered typed answers]
  M --> V
  V --> A[Report each interface separately]
```

## What happened

The [first experiment](first/) passed only **2 of 9** primary comparisons. That failure motivated a separate [spelling experiment](spelling/) on the same history, adding controls and changing the schedule. Both studies used the source tree released at [21bdaff](https://github.com/odysa/triplelight/commit/21bdaff90aadda0d3c76e6be420c0e9c1ad6a151). The two studies are related and must not be pooled.

The table covers the 37 active review panels with ticket bindings in the same order. A direct/inverse value of two means that the direct spelling took twice as long. Entries are geometric means of eight paired block ratios of summed time. Meeting shares search progress across the tickets, stopping on direct hits, interior meetings or exhaustion. Stock is the default. Lower values are preferable in the time comparison. The spelling target is close to one.

| Interface | Pass | Stock direct/inverse | Meeting direct/inverse | Meeting/stock, both forms | Primary cell |
|---|---|---:|---:|---:|---|
| Rust IDs | First | 1.899 | 0.965 | 0.619 | Pass |
| Rust IDs | Repeat | 2.069 | 0.999 | 0.612 | Pass |
| HTTP | First | 1.182 | 0.971 | 0.854 | Pass |
| HTTP | Repeat | 1.199 | 1.103 | 0.942 | Fail |

**Joint decision failed.** All four cells required a lower total, a lower held-out spelling ratio and a direct/inverse ratio between 1/1.05 and 1.05. One 10.404 ms HTTP call accounted for 57.6% of that block's direct repeat time. Its cause is unknown. It remains in every primary total. The [follow-up sensitivity analysis](sensitivity/) also shows why a selector trained on other blocks could look better because of that delay. Across both spellings on HTTP repeat, meeting took [5.9% longer than simpler paired search](sensitivity/). See [the full controls](spelling/tables/throughput.tsv) for a separate comparison on all six forms and all three families.

On repeat Rust IDs, both versions were within 10% of the default spelling chosen on other blocks in 124/148 matched cases under meeting and 0/148 under stock. That check takes the slower form within each held pair of blocks. The corresponding HTTP counts were 122/148 and 27/148. Repeated cases within this history are correlated. These counts do not estimate reliability in a new project.

The [stock diagnostic](stock/) helps explain the asymmetry. Both formulations made 1,021 closure calls for 1,388 review slots and returned 739 answers. The direct closures produced 58,291 intermediate endpoints. The inverse closures produced 6,379. The different volumes were observed separately from timing. Across all 79 active panels inverse also lost one case, with 21 endpoints instead of 2.

## Can a planner know when a rewrite is safe?

The following claims concern complete, retained logical searches with a fixed event order and a check after **both** sides advance. They exclude application latency, early termination, allocation, cache eviction and fallback.

* **Before seeing the graph**, preserving each endpoint's partner order preserves work. A single disagreement permits graphs on which either chosen order approaches twice the other's cost. [Proof and checks](order/)
* **After seeing one complete history**, even observing all vertex degrees can leave almost a factor of four between the costs of the same new order on two compatible graphs. The within-graph bound remains two. [Construction and observation limits](order/uncertainty/)
* **For a particular rewrite**, simulate with only the available prefix on each role. The numbers of paired and single steps give both a certified price interval and a bound on the number of further events needed to learn the exact cost. [Checker and proof](order/pricing/)

On 79 panels, a retrospective selector with access to prior row replies switched orders for meeting on 25 panels. The model needed 3,030 paired rounds instead of 3,205. All selected changes had a certified lower work total and all were verified against independent full traversals. That comparison excludes the cost of collecting receipts, evaluating proposals and replaying outcomes. A planner should compare those costs before using the technique online. No setting changes here.

## What the evidence can support

* The first study retained 30,336/30,336 successful calls across 64 sessions. The spelling study retained 121,344/121,344 across 128 sessions. In each study there were no timeouts, out-of-memory failures, other errors or wrong answers. All 145 candidate panels remain listed. There were 79 nonempty panels, including 37 reviews, 14 alternate questions and 28 monitors. The other 66 had no tickets.
* Each interface used a separate worker on one Apple M1 Max with 10 logical CPUs, 64 GiB memory, a 128 MiB cache setting and one Rayon thread. A fresh process with a store copy is not a cold filesystem. The first pass can reuse pages. The same worker repeats the same order. No concurrent-load or billion-scale inference follows.
* Rust measures query execution and ID consumption before formatting and destruction. Serial loopback HTTP measures from connection construction through the last response byte. Correctness checks are outside both clocks. The [methods](methods/) and [generator](generator/) describe exact within-study differences, references and storage.
* Replaying recorded data checks assignment, timing arithmetic, verdicts and fingerprints of typed answer inventories. To compare individual response bodies again, acquire a fresh run. The release omits bodies, private paths and machine identifiers.

## A second acquisition

A [fresh run of both studies](repeat/) checked the same 151,680 calls. Both embedded cells passed the direction test again. First-pass HTTP missed the held-out criterion this time. Neither acquisition met all four cells. The two runs stay separate.

## Reproduce

Run `bash check.sh` from this directory, or use its path from the repository root. The check needs Python 3.12 or newer and standard shell tools. Set `PYTHON` to select the interpreter. No database or network is needed. For new engine runs use [the acquisition instructions](methods/). Retain every observation and keep replacement runs separate.

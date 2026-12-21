# TripleLight: Eliminating Redundancy in RDF Storage and Query Execution

One systems paper asks how much work an RDF database can avoid by sharing
the same ordered relations across construction, joins, aggregation and
traversal. Competitive Reachability Joins (CRJ) are a physical operator
in that system. Their comparator prices traversal events, one part of
end-to-end cost.

* [The manuscript](paper.md) ties all three components to one
  [worked query](example/weighted.rq). The [novelty matrix](novelty.md)
  compares the proposed contributions with their closest antecedents.
* [The replay analysis](chasing.md) gives a reduction to positive
  body chasing and a separate deterministic rounding argument.
* [The architecture](architecture.md) follows a weighted path count
  through the planned interfaces and records what already executes.
  The Level 4 experiment asks whether one edge payload can serve both
  directions and six ordered views. Its three independent architecture
  proposals are hypotheses awaiting comparable measurements.
* [Directory bounds](navigation.md) separate queries answered from a
  fixed summary from queries that decide whether to continue after
  probing the graph. The [finite check](navigation.py) tests both.
  A [general rate bound](directory-rate.md) prices the directory.
  The [joint bound](directory-joint.md) prices the rest of the
  store at this rate and gives the first-order one-bit tradeoff.
  A [finite modal code](directory-modal.md) attains the exact
  payload minimum on a family of ternary blocks. A
  [packed storage study](directory-shifts.md) counts metadata
  and public tables in finite implementations.
* [The experiment ledger](experiments.md) regenerates the measured
  denominators, the storage frontier and conditional space budgets
  from checked campaign reports.
* [The roadmap](roadmap.md) registers comparisons, admission rules,
  research targets and open engineering work.
* [The current proofs](../crj-theory.md) give the certificate model,
  the exact offline cut and exhaustive tests. [Bounded replay](../crj-eviction.md)
  changes the comparator to an ordered sequence with a live-event cap.
* [The independent comparison](../perf-vldb-wave75.md) separates
  mapped-graph and original-HDT answers. [The multi-engine study](../perf-vldb-wave50.md)
  includes the failed answer gate as well as the timings.

## What the current evidence supports

The published WDBench control executes 1,211 complete requests out of
2,658 under the standard limits. Only ten queries reached the first
bound-pair operator. Reducing work on this subset cannot by itself
explain improvements across the corpus. The storage campaigns also
show that a smaller store can make a query slower. These observations
motivate reporting the cost of each representation change along the
same physical plan.

The unified comparison is in progress. Data from earlier prototypes
remain tied to their measured revisions. A control called `main` in
a historical table always names its frozen binary. See the relevant
campaign manifest before making a cross-version comparison.

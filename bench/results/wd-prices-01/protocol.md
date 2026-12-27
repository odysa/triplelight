# Pricing trial design and limits

The design compares requested search policies on a WDBench subsample chosen for
bound-pair paths. The graph has 1,253,567,798 triples. All labels below describe
the registered design. The synthetic fixtures in the tests exercise accounting
and input validation only.

## What can the experiment isolate?

| Control | Candidate | Question |
|---|---|---|
| stock | main-meeting | How does requesting meeting search affect the parent? |
| main-meeting | meeting | How sensitive is the same request to the revision? |
| paired or meeting | corresponding calibrated0 arm | What changes when grouped shared reads and the clock enter together? |
| calibrated0 | corresponding endpoint | How does the endpoint price compare with linear bids? |
| calibrated0 | corresponding calibrated | How does the common subadditive price compare with linear bids? |
| endpoint | corresponding calibrated | How sensitive is performance to these two price rules? |

The primary comparison uses the meeting suffix with calibrated0 as control and
calibrated as candidate. Both request the same immutable posting cache and
retained traversals. The other suffix permits direct arrivals and exhaustion
without adding a meeting witness. The [driver notes](../../vldb/wdbench/paired_subset.md)
define the bids. The prices count logical events. They do not predict latency.

Two release builds use Rust 1.100.0. The parent is
`79e7b86f2c1feaf0c79bf08b768fbf0185da5e50`. The trial revision
`547d1e13a9db819641ef6d512199f1c6fc7bcafc` has the same Git tree as
`f683b141c25580754183717d3f161dcef63cd12b`. The trial driver is fixed throughout.
Stock omits `--crj`. Main-meeting requests `--crj meeting` on the parent.
All other arms use their label as the argument on the trial. The CLI uses the
server feature and the embedded worker uses its default features. No trace is
collected during these clocks. A completed call establishes an outcome under a
requested policy. Confirming activation, declines or edge counts requires a
separate diagnostic. Scheduler cost cannot be inferred from session overhead.

## Order, workload and limits

The 12 arms in order are stock, main-meeting, forward, heuristic, paired,
meeting, calibrated0-paired, calibrated0-meeting, endpoint-paired,
endpoint-meeting, calibrated-paired and calibrated-meeting. Number blocks and
positions from zero. Add the block number modulo 12 to each element of
`0 1 11 2 10 3 9 4 8 5 7 6` to obtain embedded order. For HTTP reverse the
vector first and add three more. Interleave these two orders in each block,
starting with embedded on even blocks and HTTP on odd blocks. Every ordered
neighbor pair occurs once in each marginal order. Cross-interface activity,
file-cache carryover and the fixed query order can influence later requests.
This deterministic design cannot rule out those effects.

Each assignment starts with zero resident pages observed across the six store
files, followed by a fresh process without intervening eviction. Cold refers to
the pre-start measurement. Repeat can inherit file pages. Neither label guarantees
a particular cache state at query time. Each session issues ten queries in order,
with case numbers 234, 129, 133, 125, 126, 143, 124, 132, 127 and 123 in the
`c2rpqs` group. The full count is 12 blocks × 12 arms × 2 interfaces × 2 cache
conditions × 10 requests. Each of the four panels therefore has 1,440 attempts.

The Linux protocol requires a single boot with serial sessions, four Rayon
threads, a 1 GiB query budget, a 6 GiB engine cache, a 12 GiB worker cgroup
with swap disabled and group OOM handling. Startup has a 300 s limit.
Each query has a 60 s deadline with 2 s of exchange grace. Response limits
are 1,000,000 rows and 536,870,912 bytes. A worker failure may force a restart.
An attempt is never substituted. A missing session, call or reference blocks
this paired analysis. Keep the partial run separately in that event.

## What is retained?

`sessions.jsonl` contains the graded observations in physical order. Each
session has ten samples, one or more workers, residency measurements, clocks,
exit status and agreement flags. All numeric times are integer durations in ns.

* `ids_ns` measures the embedded Rust operation through visiting the result ID
  slices. It includes parsing, planning and evaluation. Subsequent typed export
  and transfer are outside that clock. `http_ns` measures a fresh loopback
  connection through the final read of the POST response. `wall_ns` spans
  the supervisor exchange. A missing primary time remains absent.
* `elapsed_ns` brackets the entire driver invocation, including startup, checks,
  failures and shutdown. `bracket_ns` spans the end of the earlier residency
  observation to the beginning of the later one. It strictly contains the driver
  interval. Verified throughput divides the count of matches by summed seconds
  across all 12 sessions of an arm in a panel. The report shows both denominators.
  The machine report's `verified_qps` uses the driver clock. The outer rate uses
  `total_bracket_ns`. These are sequential rates under the recorded schedule.
* `before` and `after` give resident pages of MANIFEST, dictionary, OSP, POS,
  PSO and SPO, in that order. `before_ns` and `after_ns` measure these checks.
  `gap_ns` measures the interval since the preceding after-check within a block.
  It is null on the first session. `advice` identifies pre-start eviction.
* `start` is the one-based worker ordinal in a session. Cgroup peaks include
  file pages and represent worker lifetimes. A negative exit may reflect normal
  teardown. Worker reasons and counter deltas distinguish observed OOM kills.
* The V3 check compares count and typed-bag digest under isolated blank-node
  handling. The reference for /234 comes from Jena. The other nine come from
  the earlier HDT-only evaluation. The fixed expected counts in order are 9,
  189, 234, 209, 21,220, 709,993, 0, 198, 10 and 13. A mismatch is a completed
  answer that disagrees. All other failures are incomplete. `peer.ids` compares
  HTTP to embedded in the same treatment. `peer.cold` compares repeat to cold.
  Equal wrong answers can agree with each other.
* The public checks verify the fixed roster, observed page counts, temporal
  constraints, worker associations, reference lengths, permitted vocabulary,
  pairing, table bytes and pinned report. They trust the private regrader's
  assignment of typed grades. Authenticating binaries or the host, checking
  graph identity and independently regrading responses requires the original
  inputs. The projection omits individual response hashes, terms, query text,
  absolute timestamps and machine identities.

## Which comparisons are defined?

`report.md` displays nearest-rank p50, p95, p99 and maxima over each arm’s
verified calls. The complete rebuilt JSON additionally separates all exchange
walls, all status-ok primary clocks and clocks on common queries. No deadline
or resource refusal substitutes for a completed latency.

`arms.tsv` gives the full status histogram, missing and zero primary counts,
both throughput denominators, verified latency quantiles, all-attempt exchange
walls and peak charges for each arm. The status histogram includes all attempts.
`status_ok` includes any completed disagreements, so use `verified` for the
numerator of both rates. `max_events` sums worker memory pressure events.

`contrasts.tsv` has three rows per ordered comparison within a panel, 792 rows
in all. Each pair appears once in roster order, with control first. The first
columns describe all 120 attempted pairs and repeat across the three scopes.
`both`, `control_only`, `candidate_only` and `neither` partition these by V3
matches. `available_slower` and `available_faster` count threshold crossings
on all `both` calls. `focal_both` counts available matched /143 calls out of 12.
Scope columns apply only to the complete queries defined in the README.
An empty scope has zero calls and no defined ratios. Within each block,
divide the sum of control latencies by the sum of candidate latencies.
The geometric mean and median treat the 12 blocks equally. Omit-one ranges
describe sensitivity to one missing block. They are descriptive diagnostics.
No inferential significance claim is made across the 264 comparisons.

`cases.tsv` gives every query's two matched sums and individual slower and faster
crossing counts, including incomplete series. A slower crossing requires twice
the candidate time to exceed three times control. Faster uses the reverse test.
Exactly 1.5× is inside the boundary. `on_sums` uses the same rule on the two
sums over paired successes. Zero clocks remain in the sums and distributions.
A positive clock against zero can cross the integer test but has no finite
factor relative to zero. `zero_crossings` flags these events. A zero denominator
gives an undefined block ratio. Any nonpositive or missing ratio suppresses the
geometric mean, median and omit-one summaries. Ratio strings have nine decimal
places in the machine tables. Human-readable numbers are rounded separately.

`failures.tsv` retains every attempt without a match, its original status, any
available clock and both the observed and final worker exits. NA means absent.
The optional `tails.tsv` records every individual threshold crossing with both
clocks, query, block and cohort membership. The optional `report.json` retains
all paired transitions, clock distributions and omission values. Neither table
pools clocks across interfaces or cache treatments. The panel does not estimate
performance on all 2,658 WDBench queries.

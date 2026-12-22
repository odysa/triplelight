# WDBench HDT cache-state intervention

[Model, proof and architecture](../../../../docs/vldb/injection/intervention/README.md) ·
[Work interval study](../hydration/README.md) ·
[First HDT attempts](../../wd-cardinality-paths/README.md)

### Registration

Use the same derived 55-difference RDF graph, raw HDT and FOQ index,
32 checksum-pinned library artifacts, JDK and selected text digests as the earlier
HDT path capture. The earlier corpus includes the failed 768 MiB run
and the 1,280 MiB diagnostic. Use the latter's graph, interpreter,
heap and **all 558 attempts** as the fixed schedule. The selected texts
comprise 481 distinct original SELECTs.

| Arm | Ordered commands | Per command | Cumulative evaluation cap | JVM ceiling |
| --- | ---: | --- | --- | ---: |
| BASE | 330 primary, 77 repeats, 151 secondary | 4, 20, 4 s | 1,360, 1,450, 1,550 s by phase | 1,700 s |
| REPLAY | same 558, with prescribed stops | 60 s watchdog | 1,700 s watchdog | 1,820 s |
| LIVE_BASE | 58 selected historical positives | 4 s | 120 s | 155 s |
| LIVE_HINT | same 58 with earlier hints | 4 s | 120 s | 155 s |

Charge every ordinal whether or not it produces an answer. Phase caps count
time inside attempt evaluation, including a refused prefix. The two
watchdogs in REPLAY guard the experiment independently of scheduled
interruptions. The process ceiling includes startup, all SELECT parsing,
index mapping, hash snapshots and measurement. A timed-out process leaves a
partial trace. No untimed warmup requests are permitted.

BASE and REPLAY must both finish, match their declarations and pass
the 24 typed-control length checks before LIVE_BASE can start.
Launch the two live arms only when ≥365 s remain at the decision point.
Otherwise record `deferred` and permit one separate slot linked to the
deferred receipt. A partial start is terminal for that arm. Preserve
interruptions and unpaired commands explicitly. No additional rescue run
is permitted by this registration.

Use one low-priority process at a time on the shared Mac. Each interpreter
gets one active processor, serial GC, 1,280 MiB heap, and 2,097,152 result
slots. Require over 15,850,000 KiB free. Retain process user and system CPU,
peak RSS, page faults, all Java stderr digests, acquisition stage durations
and per-command evaluation and inspection durations. Input hashing and
reverse-index validation are included once per session, timed apart from
query execution. Charge every setup and planning step. After each attempt
record every cache slot, route and dictionary state by digest. Raw RDF terms,
SELECT text, private outlines and stores remain external.

### Predeclared checks

* Keep exact mappings for every old rank and success, including both
  attempts if a historically failed primary now completes. Keep all status
  transitions against the historical epoch. No numeric mismatch with a
  previous complete answer or contradiction of an established row limit
  is admissible.
* Compute hints from previously verified components before reading the
  current baseline outcome. REPLAY chooses only successful positive,
  matched, non-control commands. It preserves all unsuccessful counters
  through recorded stops. A forced stop must never count as an independently
  timed trial.
* Evaluate the work interval per command and in total. Account separately
  for reduced graph work, changes in eligibility, the cost of checks,
  and any elapsed regressions. Interpret live measurements as a separate
  diagnostic on the 58 historical selections, published with both
  denominators and prior outcomes.

### Reproduction

Use the pinned checkout, JDK, HDT and library directories specified by
the [source capture](../../wd-cardinality-paths/README.md). At the repo root,
set `D` to a fresh private directory, `W` to WDBench, `T` to the Java tool
directory containing `lib/`, `H` to the raw HDT and `I` to the directory
containing `reverse.foq`. Supply a timezone-aware stop time in `STOP` for
a reserved local slot. Set restrictive permissions and use separate working
directories for every attempt.

```sh
umask 077
P=docs.vldb.injection.intervention
R=bench/results/wd-product-probes/intervention
python3 -B -m unittest "$P.test_intervention"
python3 -B -m "$P.fixtures" "$T" "$D/toy" > "$D/toy.json"
cmp "$D/toy.json" "$R/fixtures.json"
python3 -B -m "$P.register" "$W" "$T" "$D/build" --verify > "$D/plan.json"
cmp "$D/plan.json" "$R/registration.json"
nice -n 10 python3 -B -m "$P.run" "$W" "$T" "$H" "$I" "$D/experiment" --stop "$STOP"
python3 -B -m "$P.report" "$D/experiment"
python3 -B -m "$P.report" "$D/experiment" --regenerate "$W" "$T" "$D/check"
```

The first report checks ledger consistency and verified lengths from the
anonymous traces. The second also recovers and hashes every input command,
flat-seed choice and predicted interval from the licensed source. For a
deferred live pair, use a fresh output directory and add
`--followup "$D/experiment"` to `run`. Pass that new directory and
`--parent "$D/experiment"` to `report`.

For an interrupted session use `python3 -B -m "$P.partial" "$D/experiment"`.
Add `--followup` on a spillover directory. It lists every retained prefix,
unissued tail, unfinished final line and unpaired live row. Its counts cannot
serve as a successful receipt.

### Output contract

* Each raw arm starts with `H`, five graph cardinalities, mode, parse,
  graph setup, interpreter setup, first empty-state check (nanoseconds)
  and the empty-state digest.
* `V` rows contain attempt number, phase, query rank, status, full size
  or dash, searches, visits, traversals, discoveries, peak live queue,
  cache requests, hits, writes, deadline checks, evaluation nanoseconds,
  state-check nanoseconds and image digest.
* `E` closes a complete series with row count, evaluation nanoseconds,
  total inspection nanoseconds including the initial image, and loop
  nanoseconds including output. `events.jsonl` records the launcher and
  process measurements. The summaries report nearest-rank p50, p95 and
  p99 evaluation durations independently for all attempts and for complete
  answers, including each first attempt. These descriptive diagnostics
  exclude separate digest time. `proposal.json` records predicted per-attempt
  intervals. `receipt.json` binds their hashes and the registration.
* The generated graph tests include a deadline immediately after a cache
  insertion, a subsequent warm hit, multiple additive branches, mixed
  nested traversals, inverse edges, missing terms, language tags and
  numerically equal lexical variants. Explicitly reject a nested
  replacement, a stale value, zero and the wrong number of hints.

The synthetic preflight covers 109 complete answers plus one prescribed
stop. All four arm signatures remained identical when the first
cache-equality smoke test was tightened to the actual work intervals.
The tighter check fixed 100 of 102 replacement costs exactly. The sum
was 161 graph operations inside [161, 169]. Only 12 replacements saved
positive work. These are generated controls.

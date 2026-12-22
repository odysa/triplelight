# A matched follow-up on the 100M relation

This registration uses the frozen [first scale study](scale.md). It is a
post hoc diagnosis of high fanout. Eight additional anchors are selected
before the next timed launch. They come from the same Wikidata projection.
They do not form an independent graph sample. No result here changes
production defaults.

```mermaid
flowchart LR
 subgraph Earlier
  S[100M SPO] --> L[11 layouts]
  L --> M[697 mixed and 58 broad]
 end
 subgraph Followup
  I[Same input] --> B[Six fresh builders per start]
  I --> Q[Independent fanout oracle]
  P[One saved succinct image] --> D[Six reader settings]
  B --> V[Ordered proof before timing]
  D --> V
  Q --> V
  V --> T[Verified cold and warm file starts]
 end
```

## Design and hypotheses

The [plan](rescue_plan.py) fixes two starts in reverse arm order. A
single new release binary links all candidate readers and the A control.
A second archived binary provides the original D reader. The plan binds
the archived Linux boot, 100M sorted unique 24-byte SPO file, exact mixed
packet, independent sorted broad answers and image identities. The
source is a systematic SPO projection from 1,253,567,798 triples. IDs
and the external dictionary remain common. No process in this panel
answers SPARQL.

* **A** constructs the production relation afresh. Only matched timings
  enter comparisons. The first study provides hypotheses and input pins.
* **D** reads one 591,775,560-byte TLSUCC03 image. Both span and fixed
  builds on both earlier starts produced the same SHA-256. The archived
  binary and the new build run first with the prior D-fixed switches.
  This measures the effect of the new binary under fixed settings.
  Then hold the new bulk path fixed and cross paid reverse postings
  with the monotone sweep switch at 131,072. The working grant for
  the bulk path is 1,792 MiB. Test each switch alone and both together
  against neither. Report the interaction for each metric as
  `both − paid − queue + neither`, within each start and cache state
  when all four measurements exist. Do not assign a build time to D.
* **E** holds Anchors constant. First compare the ordinary constructor
  and the Fit constructor over independent cold starts. Both must match
  the 1,063,658,912-byte anchor image from each prior build.
  Separate reopen processes compare Current and Combined visits
  on byte-identical images. The 16 MiB grant is for sweep scratch.
  Report heap operations, refused allocations and fallbacks from the
  proof process. Total memory includes other live structures and is
  measured separately. No charge is removed from either builder.
* **F** runs the [three axial policies](../radical/study/fixtures/axial-scale.md)
  in the specified relative order. They share a fully charged page
  decoder. Test whether one chosen axis approaches the size of the
  unrestricted selection. Keep the fixed posting policy as a control.
  The separate archived grammar used a different format. Its prior
  missed deadline does not give a paired speed ratio.

## Workload and acceptance

Run mixed, broad and fanout in independent processes in that order.
In each panel require an ordered SHA-256 proof of every slot before its
cold and warm timings. Check row count, fold and scalar again on each
timed process. Reverse the broad requests on the second start.
A proof timeout prevents only its timings. The other panels still run
if the image passed construction verification. Keep every fully flushed
answer before interruption separate from completion.

1. Retain **all 697** mixed requests. Report latency percentiles and
   sum of times, then isolate slots 430, 478, 540 and 612 with 2,975,397
   results each. Show the other 693 slots and a separate sensitivity
   retaining each distinct request once. These are different subsets.
2. Retain **all 58** broad requests. Their 180 s per process bound is
   unchanged. Use 360 s for each other process, with 24 GiB address
   space. Verify file page residency immediately before each timed
   start. No conclusions about device caches follow.
3. [Fanout](fanout.py) samples 256 row positions without replacement
   with Python seed 507103. Drop duplicate PO keys and the 16 distinct prior
   anchors. Sort remaining keys by posting length, then by PO. Take
   eight equally spaced ranks, rounding down, and add the old hub.
   Each key gets 36 probes, for **324** slots. Compare matched POS and
   OPS counts, exact and successor seeks, and 1, 64 and 4,096 result
   windows at three offsets. Include enumeration and cardinality of
   intersections with another key and with the same key in the other
   order. The oracle reads raw SPO rows and merges subject sequences.

The denominator is 24 attempts, 12 new builds, 25,896 proof slots and
51,792 timing slots. Attribute each missed timing to its failed
prerequisite. Never reward early termination. Report opening cost and
end-to-end throughput separately from per-operation timing. Report
user and system time, peak process RSS, sampled temporary files for
builds, faults and block counts. Two mirrored starts permit no precise
population tail estimate. A fast microbenchmark alone cannot justify
changing a default.

## Frozen implementation

Use the [measurement commit](https://github.com/odysa/triplelight/tree/19a82bab155ec1dbbf70749f7cddd524b17f7b8f)
for the candidate binary and drivers. It predates the independent
changes to the reachability command on the integration branch.
They share a release binary and the service under test here never
invokes that command. The [plan](../../../results/unified-recovery-01/protocol.json)
has SHA-256 `37e61cf7b996958b275c5008b2647937021fe06a8a030a48bc182ad02d5ff6cb`.
The reference binary must match
`2d4b759c2ebb4cd8ec99d1887452657f07819709493891c6859e350872540cba`.
The 2,400,000,000-byte SPO input must match
`722baf6b505e0d254ddd8a7bb37527e0cc46cc83adea6928734679b9511b381c`.
To verify registration without the data, change into the trial
directory on either revision and run the following.

```sh
python3 -B -c 'from rescue_plan import design
import json
print(json.dumps(design(), sort_keys=True, separators=(",",":")))' |
  cmp - ../../../results/unified-recovery-01/protocol.json
```

## Reproduction

Use the full retained primary study root as `ARCHIVE` and its release
binary as `LEGACY`. The public compact receipts suffice for checking
the plans and replay. New measurements require the input and image.
Build the trial with Rust 1.100.0, release profile, lockfile and fiber
feature as in the original. On the registered Linux host, use an
empty output directory. Leave the measurements and partial files in
place if the measurement command returns nonzero.

```sh
cargo +1.100.0 build --locked --release --features fiber
python3 -B rescue_run.py plan "$OUT" "$ARCHIVE"
python3 -B rescue_run.py prepare "$OUT" "$ARCHIVE" --binary "$BIN" --legacy "$LEGACY"
python3 -B rescue_run.py measure "$OUT" "$ARCHIVE" --binary "$BIN" --legacy "$LEGACY"
python3 -B rescue_run.py replay "$OUT" "$ARCHIVE"
```

The host wrapper separately checks the registered source revision and
file hashes. The plan is sealed before any candidate runs. The Linux
release identity is recorded before construction. Verified reproducible
scratch images can be released only after checking their logs. Keep
the archived control image and failed images.

# Reciprocal POS and OSP layout study

The [design and proofs](../../../docs/pos-reciprocal.md) define two
projection directions with native-only targets and mutually exclusive
choices. The [results](../../results/system-yago-v9/README.md) preserve
the initial bounded search and a separate follow-up on its uncertain
gap ranks. Every comparison is an offline calculation over measured
frame lengths. There is no claim of a working reverse on-disk format
or measured query speedup.

## Verify all published placements

Run from the repository root using one Python 3.14 process at a time.
These commands require no data download or Rust compilation. The
complete model replay can take several minutes on a laptop.

```sh
suite=bench/vldb/yago_duplex
evidence=bench/results/system-yago-v9
python3 -B -m unittest discover -s "$suite"
python3 -B -m unittest discover -s bench/vldb/yago_demand
python3 -B "$suite/duplex_exhaust.py"
python3 -B "$suite/duplex_report.py" "$evidence"
python3 -B "$suite/duplex_certify.py" "$evidence"
python3 -B "$suite/duplex_calls.py" "$evidence"
```

To confirm the shared interval recurrences also preserve the earlier
one-way study, replay its [original audit](../yago_demand/README.md).

## Regenerate the physical input

Use the same two YAGO projections, packet directory and SP²Bench
adaptive A store as the [one-way replay](../yago_demand/README.md#reconstruct-the-anonymous-inputs).
Use a fresh output directory. Keep the SP²Bench A files read-only.

```sh
python3 -B "$suite/duplex_profiles.py" \
  "$YAGO_WORK/panel" "$packets" "$WORK/A" "$WORK/reverse.json"
python3 -B "$suite/duplex_report.py" "$evidence" --compare "$WORK/reverse.json"
python3 -B "$suite/duplex_report.py" "$WORK/rebuilt" --pack "$WORK/reverse.json"
python3 -B "$suite/duplex_certify.py" "$WORK/rebuilt" --pack
python3 -B "$suite/duplex_calls.py" "$WORK/rebuilt" --pack
cmp "$WORK/rebuilt/summary.csv" "$evidence/summary.csv"
cmp "$WORK/rebuilt/certificates.csv" "$evidence/certificates.csv"
cmp "$WORK/rebuilt/calls.json" "$evidence/calls.json"
```

Both complete native relations are reconstructed in order. Stable
sorting OSP by predicate gives POS. An inverse permutation gives
the exact POS source rank for every OSP row. A target frame is eligible
exactly when the source rank sequence is consecutive in order.
Independently replace every eligible frame on **one** side by the
corresponding other-side rows, rotate back, compare every triple and
hash the full resulting order. Repeat with sides exchanged. The mixed
placement verifier checks that no required source is itself projected.
Consequently each selected substitution is identical to the verified
one-way substitution. The original V8 widths, permissions and checksums
are required, including all six A file hashes. This checks integer row
identity and logical eligibility. A binary format implementation would
still require independent descriptor, integrity and crash tests.

## Request schedule

Use separate requests in each role. Charge each full overlapping
frame once within one request, with no cross-request retention. The
following schedules are analytical probes of the same physical inputs.

| Shape | POS | OSP |
|---|---|---|
| `scan` | One complete stream | One complete stream |
| `family` | Every predicate once | Every object once |
| `prefix` | Every $(p,o)$ once | Every $(o,s)$ once |
| `packet` | The 24 OPS slots from the pinned positive suite | Its 24 SOP slots |

The YAGO packet maps `id-024` through `id-047` from fixed $(o,p)$
to POS and `id-048` through `id-071` from fixed $(s,o)$ to OSP.
Within a slot take the ordered union of both posting intervals.
Enumeration and COUNT have the same request geometry but remain
separate visits. The other 58 slots are outside this projection
study. SP²Bench has no mapped packet. No access trace is inferred.

Every graph and shape takes four symmetric settings, crossing 100
and 1000 visits per thousand with 64 and 256 byte-equivalents per
call. At the 64-byte price add the asymmetric weights $(100,1000)$
and $(1000,100)$. Add one zero-demand, 64-byte storage-only control
per graph. This gives 69 scenarios. Demand weights vary the read
term only. They do not describe warm-cache rates.

## Services and controls

Each cell compares six services, two unidirectional optima for each
service and the best legal mixed assignment or a certified interval.
The two roles retain their logical physical order. The hypothetical
reverse descriptor uses the same 22-byte charge as the forward one.

| Service | Admissible operation |
|---|---|
| `separate` | Charge one native read per requested projection |
| `fresh` | Allow the strict POS links only, rereading donors between batches |
| `strict` | Retain one verified incoming donor across attached strict batches |
| `adjacent` | Allow either role to rotate complete authenticated consecutive donor runs and carry one donor |
| `typed` | Permit arbitrary within-request donor reuse and gap overreads that contain no projections |
| `raw` | Permit a read to cross an uninterpreted projected gap using its actual shorter length |

The strict POS condition is unchanged from the one-way study. Its
analogous OSP condition cannot hold on these inputs. An OSP $(o,s)$
frame of 256 distinct rows needs 256 different predicates and each
graph has fewer. The hypothetical adjacent algorithm instead reads
and checks both full donor blocks, rotates all rows and filters
after reconstruction. Its candidate links require complete frames,
the same nonzero skip, exact physical overlap, contiguous target
ranks and an unbroken selected and requested span. It may use the
same 16-descriptor and 12,342-byte caps. CPU, integrity overhead and
scratch space for such a reverse kernel remain unmeasured.

## Receipts and failures

* `profile.json.gz` binds the complete row-stream hashes and reverse
  request intervals to the checked [V8 profile](../../results/system-yago-v8/profile.json.gz).
* `scores.json.gz` contains every method's choices, costs, layouts and
  branch histories. `ledger` maps hashes to sorted rank lists in POS,
  OSP order. `mixed` identifies a verified legal joint placement.
  `separate` identifies two independently optimized alternatives.
  Their union can be illegal. `collisions` counts all cross-role
  intersections in this proposed union. A choice hash is SHA-256
  over the canonical JSON encoding of its two lists.
* `summary.csv` has 414 comparisons. Weights are per thousand.
  `call` is in whole byte-equivalents. `pos_bytes` and `osp_bytes`
  are whole stored bytes saved. The gain and gap columns use
  thousandths of a byte-equivalent. `lift` is gain above the better
  one-way policy. `read_gain` subtracts storage savings. `strict_gain`
  rescores the same mixed placement under strict carry. All these
  gains omit extra primary splits.
* `primary_gain` adds a feasible primary schedule and compares it to
  the same two ordered all-inline streams under the 249,802-byte cap.
  It covers the three grouped services. The initial mutable-gap
  search allows 31 conditional cuts and retains each remaining gap.
  This budget counts actual conditional cuts, excluding the initial
  native-only control. Blank CSV positions mean inapplicable.
* `certificates.json.gz` and `certificates.csv` preserve the
  complementary credit bound separately. `first_lower` and `first_upper`
  retain the original search interval. `credit_bound` and `credit_witness`
  give a second bound and feasible witness when a disputed root gap
  exists. `best_gain` and `gap_after` give the combined certificate.
  Empty credit entries mean the initial root had no disputed width.
  Both sources of uncertainty remain visible even when resolved.
* `calls.json` is the separate all-subset analysis. Divide `scaled` by
  `scale` to obtain the certified bound in byte-equivalents. The
  `payload` section records the strict and unrestricted minimum
  donor ratios and witness paths. The `threshold` fraction concerns
  the equal primary cap argument.
  `reserved` compares a 262,144-byte inline primary cap to a
  249,802-byte grouped cap, reserving 12,342 bytes of donor staging.
  `adversarial` lists every positive-payload adjacent interval for
  which a constructed primary request saves a call. Ranks are zero
  based and request endpoints are half-open. For each interval,
  retain the shortest qualifying request and number of qualifying
  start positions. These are synthetic accesses to measured frames.

The [enumerator](duplex_exhaust.py) checks all directed substitutions,
conflicts and continuation paths on small row permutations.
For its objective tests it enumerates legal placement pairs and,
independently for each request, every donor superset and possible
bounded partition. Both the original and alternative root bounds
are checked on these small layouts. The [test suite](test_duplex.py)
also includes an explicit non-submodularity witness and a forced
negative-margin branch.

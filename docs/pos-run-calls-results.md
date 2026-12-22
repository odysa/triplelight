# Bounded donor batches cannot protect both calls and bytes

On the [1,253,567,798-row journal](pos-wd-holdout.md), grouping
up to 16 POS references in one eligible OSP read still permits
**zero** storage savings if a complete sweep must avoid both
extra calls and extra requested bytes for every terminal reset.
The result holds at equal primary caps of 262,144 B and 249,802 B.
At the larger cap, call neutrality alone leaves a maximum
**upper bound** of 56,817 B. The actual offsets and row skips
needed to attain any positive saving are absent from the journal.

This is a retrospective [physical bound](pos-run-calls-protocol.md)
on a V5 snapshot. It covers independent references and successful
bounded constant-key chains in logical order. Each donor call lies
within one primary read, transfers at most 12,342 B, and may reuse
the previous verified donor within the same key. Only the terminal
POS frame may survive between keys. The model excludes gaps,
different orderings, dictionary or projected-rank caches, skipped
descriptor reads and less than full authentication of donors.
It makes no latency or throughput claim.

## Results at both caps

| Quantity | 262,144 B | 249,802 B |
|---|---:|---:|
| Inline calls with separate starts | 369,687,854 | 369,687,920 |
| Inline calls with full terminal retention | 3,224,507 | 3,224,573 |
| Keys exceeding one inline read | 290 | 303 |
| Keys with slack for at least one donor call | 11 | 7 |
| Keys with slack for two donor calls | 0 | 0 |
| Multi-rank intervals surviving width and byte-cap tests | 5,431,955 | 5,459,252 |
| Intervals that could eliminate a primary call with separate starts | 104,604 | 12,953 |
| Intervals that could eliminate one with retention | 184,316 | 22,704 |
| Intervals meeting both call tests | 97,416 | 12,952 |
| Keys covered by those intervals | 8 | 5 |
| Intervals that could also avoid extra bytes | 0 | 0 |
| Call-only storage ceiling B | 56,817 | 45,222 |

The intervals heavily overlap and include impossible physical
neighbors. Only **two** intervals per cap passed the necessary
byte test even before considering the call requirement. Neither
could pay for its donor call in both modes. The [singleton
test](pos-sweep-results.md) excludes every isolated descriptor
at both caps.

The [one-call proof](pos-run-calls-proof.md) first allows the
most favorable legal carry in bounding the storage displaced by
a donor call. The same number of width-compatible intervals at
each cap survive the carried and fresh lower limits. Once the
slack calculation restricts every key to at most one call, only
a fresh start is possible. This excludes a further benefit
from carrying a previously validated donor across primary
reads for this strict requirement.

**Aggregate consequence.** The registered test first protected
bytes per key. A stronger conclusion follows here. Every
call-neutral selection must consist of single-key intervals
meeting both call tests, since no singleton qualifies. Each
touched key therefore requires **strictly more** donor bytes
than its displaced payload. Its selected interval is present
whether the preceding POS boundary is held or reset. Untouched
keys have identical requested bytes. Any nonempty call-neutral
selection thus increases total requested bytes even if losses
on individual keys could be offset elsewhere.

**Different primary caps.** Reserving 12,342 B only on the
shared side would start it 66 calls behind the larger-cap
inline comparator at either endpoint. The grouped-call
expansion proof rules out recovering that deficit in this
model. Both main comparisons instead reserve equal space
for the two sides.

## Scope and checks

Physical adjacency, exact OSP skip, the overlap signature and
full lane checks can remove candidates from the relaxation.
A deterministic primary partition can also split an otherwise
eligible batch. The call-only ceilings therefore provide no
attainment claim. This study concerns the [successful bounded
service](pos-demand-cut.md#1-units-and-permissions) used in the
earlier small-graph analysis. It does not posit a new file
format or infer which speculative paths a live reader takes.
The [separately priced optima](pos-coupled-call-results.md)
require one donor request per reference and permit trading
extra calls for fewer bytes. They do not solve the priced
problem with coalesced donors.

The [receipt](../bench/results/vldb-pos-wd-v1/run-calls.json)
retains the public synthetic V5 control alongside both main
panels. That control has three active keys and no positive
repayment capacity at either cap. The five V6 controls do
not share the required regular V5 widths. On the main source
the two prefix arrays occupy 2,330,032 B. A low-priority
Python 3.14.5 process on shared Darwin arm64 used 105,529,344 B
peak RSS, 50.35 s elapsed and 50.06 user seconds for the audit.

```sh
p=bench/vldb/packed_study
python3 -B "$p/run_calls_check.py"
PYTHONPATH="$p" python3 -B -m unittest test_run_calls test_run_calls_receipts
```

These commands replay the public control and check the
commitments and arithmetic. Generated tests compare the
width equations with direct enumeration of all possible
first donors on 1,000 chains, including corrupted sums.
Other tests enumerate layouts and both starts in 100 small
instances. They include an interval that can pay for a
request where singletons cannot, a one-byte cap change and
a separate case with unresolved multiple-call capacity.

To derive the main counts anew from the [original private
journal](pos-wd-holdout.md#reproduction-and-retention), use
worker `401a90b8a24c9503b9e033f1de612e56dd3e897b` or its
identical files in this release.

```sh
r=$(mktemp -d)
nice -n 19 python3 -B "$p/run_calls_worker.py" "$s/journal/frames.gz" "$r/run-calls.json"
python3 -B "$p/run_calls_check.py" --compare "$r/run-calls.json"
```

# Most available primary credits cannot support a priced placement

At 256 B per request, even a reader permitted to coalesce
eligible OSP donors and carry verified boundary donors can
save at most **56,705 B** of stored POS on this 1.25B-row
snapshot at the matched 256 KiB primary cap. This tightens
the [original 2,355,845 B ceiling](pos-run-price-results.md)
by a factor of 41.5. The new ceiling equals 0.00125% of the
4,546,970,882 B inline body. At 64 B per request the
corresponding ceiling falls to **7,147,736 B**.

Both limits require no aggregate read-cost increase under
**every** terminal POS reset pattern during a complete sorted
sweep of all nonempty predicate-object keys. Read cost is
requested bytes plus the stated price per call. Keep the
[22 B descriptor, donor integrity and successful-group
assumptions](pos-run-price-protocol.md). In particular, each
group serves at most 16 contiguous eligible references and
requires at most 12,342 newly read donor bytes. Both sides
use the same primary cap. The smaller cap reserves these
12,342 B from 256 KiB.

## Storage ceilings in bytes

| Primary cap B | Call price B | Donor service | All primary credit | Required volume | Required overflow | Linked endpoints |
|---:|---:|---|---:|---:|---:|---:|
| 262,144 | 64 | Independent | 3,988,265 | 3,789,212 | 3,788,851 | 3,788,851 |
| 262,144 | 64 | Fresh groups | 6,718,157 | 6,159,544 | 6,159,466 | 6,159,466 |
| 262,144 | 64 | Carry | 7,989,173 | 7,147,918 | 7,147,736 | 7,147,736 |
| 262,144 | 256 | Independent | 445,567 | 3,611 | 2,810 | 2,810 |
| 262,144 | 256 | Fresh groups | 2,316,767 | 53,896 | 53,133 | 53,133 |
| 262,144 | 256 | Carry | 2,355,845 | 57,250 | 56,705 | 56,705 |
| 249,802 | 64 | Independent | 3,996,927 | 3,787,949 | 3,787,949 | 3,787,949 |
| 249,802 | 64 | Fresh groups | 6,742,733 | 6,154,880 | 6,154,880 | 6,154,880 |
| 249,802 | 64 | Carry | 8,026,037 | 7,144,147 | 7,144,147 | 7,144,147 |
| 249,802 | 256 | Independent | 464,773 | 1,439 | 1,439 | 1,439 |
| 249,802 | 256 | Fresh groups | 2,415,071 | 28,974 | 28,974 | 28,974 |
| 249,802 | 256 | Carry | 2,454,149 | 33,672 | 33,672 | 33,672 |

The [earlier exact independent optima](pos-coupled-call-results.md)
of 3,788,250 B and 1,093 B apply at 262,144 B and supply feasible
lower bounds for both grouped arms there. At 249,802 B the
separate donor witnesses that require no primary credit remain
feasible at 3,787,718 B and 1,093 B. No executable gain from
grouping is established. The [zero-price result](pos-run-price-results.md)
remains unchanged because no call savings are priced.

## What changed the bounds

The [proof](pos-run-contact-proof.md) prices the displacement
necessary to cross a primary cut using lower-slope donor
scores on the **same key**. In each primary geometry, 131 keys
can earn any primary credit under the fixed reset by selecting
all available offers. At slope 24 and call price 256 B, only
nine keys at the larger cap and six at the smaller cap retain
any positive upper credit for the carried model after pricing
overflow. These counts concern the relaxed objective. They
do not identify actual selected keys.

The pooled volume test accounts for most of the improvement.
Across both caps, identical geometries were reused between call
prices. Only two of 1,134 tested cut counts required strictly
more displacement under exact minimum partition overflow, with
599 B total additional displacement required over those tests.
The mixed endpoint calculation changed **none** of the 48
arm and slope credits. There were no shared endpoints between
priced keys, and accounting for the other mixed choices failed
to reduce any credit. A generated control in the proof shows
that shared choices matter on other inputs.

This result is a physical design bound on a fixed source. It
leaves the [hidden-width relaxation](pos-run-price-proof.md)
in place. The exact displacement needed from legal private
offers may exceed the minimum partition overflow. Ignoring
that difference and ignoring most actual primary boundaries
in donor grouping are both favorable to the reader. The
study does not predict CPU cost or elapsed query latency.

## Validation and reproduction

The [receipt](../bench/results/vldb-pos-wd-v1/run-contact.json)
contains the public synthetic V5 control and aggregate price
credits on the [same private journal](pos-wd-holdout.md).
It covers 142 distinct priced intervals, 568,920 private
ranks, 262 primary profiles and 59,454,200 possible rank and
deficit pairs before skipping impossible short prefixes.
The largest priced interval has 145,627 ranks. One low-priority
Python 3.14.5 process on shared Darwin arm64 recorded 83.71 s
elapsed, 81.31 user seconds and 104,611,840 B peak RSS.

```sh
p=bench/vldb/packed_study
python3 -B "$p/run_contact_check.py"
PYTHONPATH="$p" python3 -B -m unittest test_run_contact test_run_contact_receipts
```

Generated controls independently partition 600 inputs, enumerate
mixed endpoint assignments on 100 chains and check physical
placement scores on 100 small cases with known donor widths.
The public checks also retain every earlier price envelope,
including the original memory refusal. To derive the private
aggregates again, use the measured worker `33eaa1debd70df2a07457a1355a5435802947ad5`
and the [original journal](pos-wd-holdout.md#reproduction-and-retention).
The release spells out the endpoint savings in the same recurrence.

```sh
r=$(mktemp -d)
nice -n 19 python3 -B "$p/run_contact_worker.py" "$s/journal/frames.gz" "$r/contact.json"
python3 -B "$p/run_contact_check.py" --compare "$r/contact.json"
```

### Independent rerun of the revised worker

Ruff flagged the endpoint variable `l` in the measured source (E741).
The release names the two savings and their selected sum. A fresh
pass over the full private journal completed, then the original
`--compare` gate rejected it as `unregistered worker`. The changed
`run_contact.py` hash was the only difference in the nine source
commitments. [This separate capture](../bench/results/vldb-pos-wd-v1/run-contact-replay.json)
preserves that rejected run. Its control and main panels agree in
every field with the original. Resource counters differ. The primary
validator must still reject it.

For the measured run use the source at
`33eaa1debd70df2a07457a1355a5435802947ad5` and the original
`run_contact_check.py --compare` command above. For the revised
code use the commands below. The second check binds its own
worker digest and compares against the original validated panels.
This check was added after observing the refusal.

```sh
python3 -B "$p/run_contact_replay.py"
nice -n 19 python3 -B "$p/run_contact_worker.py" "$s/journal/frames.gz" "$r/revised.json"
python3 -B "$p/run_contact_replay.py" "$r/revised.json"
```
